"""Прогнать набор запросов через настоящий конвейер. ПЛАТНО.

python -m evals.run_cases --limit 4.00     не начинать новые запросы после $4.00

Готовые запросы пропускаются, поэтому прерванный прогон можно продолжить той же командой.
Полные результаты лежат в data/evals/cases/ и в Git не попадают: в них тексты страниц.
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from threading import Lock

from research.clients.llm import LLMClient
from research.config import PROJECT_ROOT, Settings, load_settings
from research.errors import ResearchError, TopicError
from research.export import export_report
from research.options import DEPTHS
from research.pipeline import prepare_plan, run_research
from research.progress import Progress
from research.schemas import ResearchOptions
from research.search_engine import SearchEngine

DATASET = Path(__file__).parent / "dataset.json"
FOLDER = PROJECT_ROOT / "data" / "evals" / "cases"
PARALLEL = 3


def load_dataset() -> list[dict]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


def run_case(case: dict, settings: Settings) -> dict:
    llm, engine, progress = LLMClient(settings), SearchEngine.from_settings(settings), Progress()
    started = time.monotonic()
    result = {"case": case["id"], "status": "report", "message": "", "suggestions": []}
    report = None
    try:
        plan = prepare_plan(ResearchOptions(topic=case["topic"], depth="quick"), settings, llm)
        result["queries"] = len(plan.search_queries)
        report = run_research(plan, settings, llm, engine, progress, DEPTHS["quick"])
        export_report(report, FOLDER, case["id"])
    except TopicError as error:
        result |= {"status": "clarify", "message": str(error), "suggestions": error.suggestions}
    except ResearchError as error:
        result |= {"status": "error", "message": f"{type(error).__name__}: {error}"}
    except Exception as error:  # сбой тоже результат оценки, а не повод её остановить
        result |= {"status": "crash", "message": f"{type(error).__name__}: {error}"}
    return result | {
        "seconds": round(time.monotonic() - started, 1),
        "cost_usd": llm.total_cost_usd,
        "calls": [asdict(call) for call in llm.calls],
        "credits": engine.credits_used,
        "warnings": progress.warnings,
        "report": report.model_dump(mode="json") if report else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=float, required=True, help="предел расходов в долларах")
    parser.add_argument("--only", nargs="*", help="номера запросов")
    options = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    settings = load_settings()
    FOLDER.mkdir(parents=True, exist_ok=True)
    spent, lock = 0.0, Lock()

    def work(case: dict) -> None:
        nonlocal spent
        path = FOLDER / f"{case['id']}.json"
        # Прерванный запрос (например, кончились деньги на счёте) запускается заново.
        if path.exists() and json.loads(path.read_text("utf-8"))["status"] in ("report", "clarify"):
            return
        # Уже идущие запросы доработают, поэтому итог может превысить предел на 2–3 цены.
        if spent >= options.limit:
            print(f"{case['id']}: пропущен, достигнут предел", flush=True)
            return
        result = run_case(case, settings)
        path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        with lock:
            spent += result["cost_usd"]
            print(f"{case['id']} {result['status']:8} ${result['cost_usd']:.3f} "
                  f"{result['seconds']:.0f} с {result['message'][:90]}", flush=True)

    cases = [c for c in load_dataset() if not options.only or c["id"] in options.only]
    with ThreadPoolExecutor(PARALLEL) as pool:
        list(pool.map(work, cases))
    print(f"Потрачено: ${spent:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
