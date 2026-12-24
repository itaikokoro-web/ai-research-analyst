"""Build the sample report from made-up data: no internet, keys or cost.

python -m scripts.build_example      creates examples/report.* (English) and examples/report.uk.*

The sources and numbers are fictional, .example addresses do not exist. The model's answers
are recorded in advance, but the checks, evidence levels and layout are real.
"""

import json
import sys
from datetime import datetime, timezone

from research.config import PROJECT_ROOT
from research.export import export_report
from research.i18n import SOURCE
from research.schemas import Claim, Report, ResearchPlan, Source
from research.steps.evidence import MappingDraft, analyze_evidence
from research.steps.report import ReportDraft, build_report
from research.steps.verify import VerificationDraft, verify_findings, verify_quotes

DATA = PROJECT_ROOT / "tests" / "fixtures" / "report_example.json"
NOTICE = ("Пример на учебных данных. Источники, организации и числа вымышлены: "
          "используйте отчёт только как образец оформления.")
# A fixed date: the sample does not change from run to run.
NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


class RecordedAnswers:
    """Stands in for the model: a recorded answer for each step."""

    def __init__(self, data: dict):
        self.data = data

    def ask(self, *, output_type, **request):
        if output_type is MappingDraft:
            return MappingDraft(**self.data["mapping"])
        if output_type is ReportDraft:
            return ReportDraft(**self.data["draft"])
        count = sum(len(section) for section in self.data["draft"].values())
        return VerificationDraft(verdicts=[
            {"number": n, "verdict": "supported", "comment": ""} for n in range(1, count + 1)
        ])


def build_example(language: str = SOURCE) -> Report:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    if language != SOURCE:
        # Sources and quotes are shared; the plan, claims and conclusions are translated.
        texts = json.loads(DATA.with_suffix(f".{language}.json").read_text(encoding="utf-8"))
        data |= {"plan": texts["plan"], "draft": texts["draft"]}
        for claim in data["claims"]:
            claim["statement"] = texts["statements"][claim["id"]]
    plan = ResearchPlan(**data["plan"])
    sources = [Source(**item) for item in data["sources"]]
    claims = verify_quotes([Claim(**item) for item in data["claims"]], sources)
    llm = RecordedAnswers(data)
    analysis = analyze_evidence(claims, sources, plan, llm, "запись", NOW.date())
    report = build_report(plan, analysis, claims, sources, llm, "запись", NOW)
    return verify_findings(report, llm, "запись").model_copy(update={"notice": NOTICE})


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    for language, name in (("en", "report"), ("uk", "report.uk")):
        report = build_example(language)
        for path in export_report(report, PROJECT_ROOT / "examples", name, language):
            print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
