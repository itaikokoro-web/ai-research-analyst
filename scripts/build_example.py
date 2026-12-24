"""Собрать пример отчёта из учебных данных: без интернета, ключей и расходов.

python -m scripts.build_example      создаст examples/report.md и examples/report.pdf

Источники и числа вымышлены, адреса .example не существуют. Ответы модели записаны
заранее, но проверки, уровни доказательности и оформление настоящие.
"""

import json
import sys
from datetime import datetime, timezone

from research.config import PROJECT_ROOT
from research.export import export_report
from research.schemas import Claim, Report, ResearchPlan, Source
from research.steps.evidence import MappingDraft, analyze_evidence
from research.steps.report import ReportDraft, build_report
from research.steps.verify import VerificationDraft, verify_findings, verify_quotes

DATA = PROJECT_ROOT / "tests" / "fixtures" / "report_example.json"
NOTICE = ("Пример на учебных данных. Источники, организации и числа вымышлены: "
          "используйте отчёт только как образец оформления.")
# Постоянная дата: пример не меняется от запуска к запуску.
NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


class RecordedAnswers:
    """Вместо модели: заранее записанный ответ для каждого шага."""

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


def build_example() -> Report:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    plan = ResearchPlan(**data["plan"])
    sources = [Source(**item) for item in data["sources"]]
    claims = verify_quotes([Claim(**item) for item in data["claims"]], sources)
    llm = RecordedAnswers(data)
    analysis = analyze_evidence(claims, sources, plan, llm, "запись", NOW.date())
    report = build_report(plan, analysis, claims, sources, llm, "запись", NOW)
    return verify_findings(report, llm, "запись").model_copy(update={"notice": NOTICE})


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    for path in export_report(build_example(), PROJECT_ROOT / "examples", "report"):
        print(f"Создан {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
