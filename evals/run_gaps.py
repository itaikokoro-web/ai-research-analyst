"""Check the false "not confirmed" on earlier claims. PAID, about $0.08 per question.

python -m evals.run_gaps E02 M01 E03 G02 --record

Extraction takes slightly different claims each time, so the earlier ones from
data/evals/cases/ are used here: only the comparison has changed. With --record the model
answers are saved to tests/fixtures/recorded/ and then checked by free tests.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor

from evals.run_cases import FOLDER
from evals.run_regression import RecordingLLM
from research.config import PROJECT_ROOT, load_settings
from research.schemas import Report
from research.steps.context import check_context
from research.steps.evidence import analyze_evidence, recheck_unconfirmed

RECORDED = PROJECT_ROOT / "tests" / "fixtures" / "recorded"


def run(case_id: str, record: bool) -> str:
    old = Report(**json.loads((FOLDER / f"{case_id}.json").read_text("utf-8"))["report"])
    settings = load_settings()
    llm = RecordingLLM(settings)
    claims, rejected = check_context(old.claims, old.sources, llm, settings.extraction_model)
    context_calls = len(llm.answers)
    first = analyze_evidence(claims, old.sources, old.plan, llm, settings.analysis_model)
    final = recheck_unconfirmed(first, claims, old.sources, old.plan, llm, settings.analysis_model)
    if record:
        RECORDED.mkdir(parents=True, exist_ok=True)
        # Page texts stay out of the repository: the comparison needs only quotes.
        sources = [s.model_copy(update={"text": "", "limitation_quotes": []}) for s in old.sources]
        data = {
            "case": case_id, "model": settings.analysis_model,
            "plan": old.plan.model_dump(mode="json"),
            "sources": [s.model_dump(mode="json") for s in sources],
            "claims": [c.model_dump(mode="json") for c in claims],
            "answers": {a["step"]: a["answer"] for a in llm.answers[context_calls:]},
        }
        (RECORDED / f"{case_id}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    lines = [f"## {case_id} ${llm.total_cost_usd:.3f}, вырвано из контекста: "
             f"{[(c.id, c.context_note) for c in rejected]}"]
    before = {i.id: i for i in old.analysis.evidence_map}
    middle = {i.id: i for i in first.evidence_map}
    for item in final.evidence_map:
        if item.question_id is None:
            was = before[item.id]
            lines.append(
                f"  {item.id} было {was.evidence_strength}, первый проход "
                f"{middle[item.id].evidence_strength}, стало {item.evidence_strength}"
                f"{' (вместе)' if item.joint else ''}: за {[r.claim_id for r in item.supporting_sources]}"
                f" против {[r.claim_id for r in item.contradicting_sources]}"
                f" частично {[r.claim_id for r in item.partial_sources]} | {item.claim}")
    return "\n".join(lines)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="+")
    parser.add_argument("--record", action="store_true")
    options = parser.parse_args()
    with ThreadPoolExecutor(2) as pool:
        for text in pool.map(lambda case: run(case, options.record), options.cases):
            print(text, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
