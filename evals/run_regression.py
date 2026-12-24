"""Repeat research on pages saved earlier. PAID, about $0.25 per question.

python -m evals.run_regression E02 M01 E03 G02 --out v11

There is no search: pages come from data/evals/cases/, so the result can be compared with
the earlier one. Model answers are saved next to it; the recordings in tests/ come from them.
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
from types import SimpleNamespace

from evals.run_cases import FOLDER
from research.clients.llm import LLMClient
from research.config import load_settings
from research.options import DEPTHS
from research.pipeline import run_research
from research.progress import Progress
from research.schemas import PageText, Report, SearchResult


class RecordingLLM(LLMClient):
    """The real client, which also remembers the answers."""

    def __init__(self, settings):
        super().__init__(settings)
        self.answers = []

    def ask(self, **request):
        answer = super().ask(**request)
        self.answers.append({"step": request["step"], "prompt": request["prompt"],
                             "answer": answer.model_dump(mode="json")})
        return answer


def saved_pages(report: Report) -> SimpleNamespace:
    """Stands in for the search engine: the same pages as last time."""
    now = datetime.now(timezone.utc)
    results = [
        SearchResult(url=s.url, site=s.site, title=s.title, snippet="", text=s.text,
                     published_date=s.published_date, retrieved_at=s.accessed_at)
        for s in report.sources
    ]
    texts = {s.url: PageText(text=s.text, retrieved_at=s.accessed_at or now)
             for s in report.sources}
    return SimpleNamespace(
        search=lambda queries, max_results: SimpleNamespace(results=results, warnings=[]),
        fetch_texts=lambda urls: texts, credits_used=0,
    )


def rerun(case_id: str, folder) -> str:
    before = Report(**json.loads((FOLDER / f"{case_id}.json").read_text("utf-8"))["report"])
    llm, started = RecordingLLM(load_settings()), time.monotonic()
    report = run_research(before.plan, load_settings(), llm, saved_pages(before), Progress(),
                          DEPTHS["quick"])
    result = {
        "case": case_id, "seconds": round(time.monotonic() - started, 1),
        "cost_usd": llm.total_cost_usd, "calls": [asdict(call) for call in llm.calls],
        "report": report.model_dump(mode="json"), "answers": llm.answers,
    }
    (folder / f"{case_id}.json").write_text(json.dumps(result, ensure_ascii=False), "utf-8")
    return f"{case_id} ${llm.total_cost_usd:.3f} {result['seconds']:.0f} с"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="+")
    parser.add_argument("--out", default="v11")
    options = parser.parse_args()
    folder = FOLDER.parent / options.out
    folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        for line in pool.map(lambda case: rerun(case, folder), options.cases):
            print(line, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
