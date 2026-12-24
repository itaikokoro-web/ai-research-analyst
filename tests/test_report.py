"""The report: what enters it, what is dropped, and how it looks in Markdown and PDF."""

import json
import re

import pytest

from research.export import export_report
from research.export.document import Heading, Reference, Statement, build_document
from research.export.markdown import to_markdown
from research.schemas import Claim, ResearchPlan, Source
from research.steps.evidence import MappingDraft, analyze_evidence
from research.steps.report import ReportDraft, build_report
from research.steps.verify import VerificationDraft, verify_findings
from scripts.build_example import DATA, NOW, RecordedAnswers, build_example
from tests.helpers import FakeLLM

EXAMPLE = json.loads(DATA.read_text(encoding="utf-8"))
SECTIONS = [
    "Executive Summary", "Research Objective", "Research Methodology", "Key Findings",
    "Market / Topic Overview", "Evidence Analysis", "Contradictions and Conflicting Data",
    "Risks and Limitations", "Future Outlook", "Final Conclusions", "Sources and References",
]


@pytest.fixture(scope="module")
def example():
    return build_example()


def draft_report(*statements):
    """A report where the model wrote only these conclusions in the key_findings section."""
    sources = [Source(**item) for item in EXAMPLE["sources"]]
    claims = [Claim(**item, quote_verified=True, numbers_verified=True)
              for item in EXAMPLE["claims"]]
    plan = ResearchPlan(**EXAMPLE["plan"])
    empty = {name: [] for name in ("summary", "overview", "outlook", "conclusions")}
    draft = ReportDraft(
        key_findings=[dict(text=t, kind=k, evidence_ids=ids) for t, k, ids in statements], **empty
    )
    answers = {MappingDraft: MappingDraft(**EXAMPLE["mapping"]), ReportDraft: draft}
    llm = FakeLLM(lambda request: answers[request["output_type"]])
    analysis = analyze_evidence(claims, sources, plan, llm, "m", NOW.date())
    return build_report(plan, analysis, claims, sources, llm, "m", NOW)


# --- What may enter the report ---


@pytest.mark.parametrize(
    "text, kind, ids, reason",
    [
        ("Вывод без опоры.", "fact", [], "ни одного доказательства"),
        ("Вывод с чужим номером.", "fact", ["E1", "E99"], "несуществующее"),
        ("Крупные используют чаще: 85%.", "fact", ["E2"], "чисел"),
        ("Рабочих мест стало меньше.", "fact", ["H2"], "нет подтверждающих"),
        ("Большинство будет к 2035 году.", "forecast", ["H3"], "чисел"),
    ],
)
def test_unsupported_statement_is_removed(text, kind, ids, reason):
    report = draft_report((text, kind, ids))
    assert report.key_findings == []
    assert [item.text for item in report.removed] == [text]
    assert reason in report.removed[0].reason


@pytest.mark.parametrize(
    "kind, ids, expected",
    [
        ("fact", ["E2"], "fact"),
        ("fact", ["E6"], "forecast"),  # a forecast cannot be presented as a fact
        ("fact", ["E2", "E6"], "forecast"),
        ("forecast", ["E2"], "analysis"),  # the source said nothing about the future
        ("analysis", ["E2"], "analysis"),
    ],
)
def test_kind_is_corrected_by_the_evidence(kind, ids, expected):
    [statement] = draft_report(("Вывод.", kind, ids)).key_findings
    assert statement.kind == expected


def test_sources_strength_and_objections_come_from_the_evidence():
    [statement] = draft_report(("Доля спорная, крупные впереди.", "analysis", ["E1", "E2"])).key_findings
    assert statement.source_ids == ["S1", "S2", "S7"]
    assert statement.contradicting_ids == ["S3"]
    assert statement.strength == "low"  # by the weakest evidence


def test_nothing_to_write_about_means_no_paid_request():
    def fail(request):
        raise AssertionError("лишний платный запрос")

    plan = ResearchPlan(**EXAMPLE["plan"])
    analysis = analyze_evidence([], [], plan, FakeLLM(fail), "m")
    report = verify_findings(build_report(plan, analysis, [], [], FakeLLM(fail), "m"), FakeLLM(fail), "m")
    assert report.verified
    text = to_markdown(build_document(report))
    assert text.count("Собранных данных недостаточно") >= 4


def check(report, *verdicts):
    answer = VerificationDraft(
        verdicts=[dict(number=n, verdict=v, comment="нет причины") for n, v in verdicts]
    )
    return verify_findings(report, FakeLLM(lambda r: answer), "m")


def test_only_fully_supported_statements_survive_the_check():
    report = draft_report(*[(f"Вывод {word}.", "analysis", ["E2"]) for word in "абвг"])
    checked = check(report, (1, "supported"), (2, "partial"), (3, "unsupported"))
    assert [item.text for item in checked.key_findings] == ["Вывод а."]
    assert [item.reason for item in checked.removed] == [
        "проверка: нет причины", "проверка: нет причины", "не проверен",
    ]


def test_stricter_of_two_verdicts_wins():
    report = draft_report(("Вывод.", "analysis", ["E2"]))
    assert check(report, (1, "unsupported"), (1, "supported")).key_findings == []


def test_unchecked_report_cannot_be_exported(tmp_path):
    with pytest.raises(ValueError):
        export_report(draft_report(), tmp_path, "report")
    assert list(tmp_path.iterdir()) == []


# --- The sample and the formats ---


def test_example_loses_nothing_in_the_checks(example):
    assert example.removed == []
    assert len(example.claims) == len(EXAMPLE["claims"])


def test_all_sections_are_present_and_ordered(example):
    titles = [b.text for b in build_document(example).blocks if isinstance(b, Heading) and b.level == 1]
    assert [title.split(" — ")[0] for title in titles] == [
        f"{number}. {name}" for number, name in enumerate(SECTIONS, 1)
    ]


def test_every_factual_statement_has_a_source(example):
    blocks = build_document(example).blocks
    known = {b.number for b in blocks if isinstance(b, Reference)}
    statements = [b for b in blocks if isinstance(b, Statement)]
    assert statements
    for item in statements:
        assert item.sources or item.kind == "Аналитический вывод"
        assert set(item.sources + item.contradicting) <= known


def test_markdown_links_only_to_collected_sources(example):
    text = to_markdown(build_document(example))
    links = set(re.findall(r"\]\((\S+?)\)", text))
    assert links == {source["url"] for source in EXAMPLE["sources"]}


def test_markdown_shows_contradictions_dates_and_kinds(example):
    text = to_markdown(build_document(example))
    section = text.split("## 7. ")[1].split("## 8. ")[0]
    assert "32% used AI agents" in section and "Only 15% of EU companies" in section
    assert "разный период" in section
    assert "15.09.2026" in text and "дата не указана" in text
    for kind in ("Факт", "Прогноз", "Аналитический вывод"):
        assert f"<sub>{kind} ·" in text
    assert "вымышлены" in text


def test_page_text_cannot_become_markup(example):
    evil = "x](https://evil.example) <script>alert(1)</script> | ![i](https://evil.example/p)"
    sources = [example.sources[0].model_copy(update={"title": evil}), *example.sources[1:]]
    text = to_markdown(build_document(example.model_copy(update={"sources": sources})))
    assert "<script>" not in text
    # No unescaped bracket opens someone else's link.
    assert re.search(r"(?<!\\)\]\(https://evil", text) is None


def test_export_creates_both_files(example, tmp_path):
    markdown, pdf = export_report(example, tmp_path / "new", "report")
    assert markdown.read_text(encoding="utf-8").startswith("# Использование")
    data = pdf.read_bytes()
    assert data.startswith(b"%PDF") and data.rstrip().endswith(b"%%EOF")
    # Every source is available through a real link.
    for source in EXAMPLE["sources"]:
        assert source["url"].encode() in data


def test_publication_year_may_be_named_but_not_invented(example):
    item = next(i for i in example.analysis.evidence_map if i.supporting_sources
                and i.claim_type == "fact")
    source = next(s for s in example.sources if s.id == item.supporting_sources[0].source_id)
    year = str(source.published_date)[:4]

    def write(text):
        answer = {name: [] for name in ("summary", "key_findings", "overview", "outlook",
                                        "conclusions")}
        answer["summary"] = [{"text": text, "kind": "analysis", "evidence_ids": [item.id]}]
        return build_report(example.plan, example.analysis, example.claims, example.sources,
                            FakeLLM(lambda request: ReportDraft(**answer)), "model")

    assert write(f"Так сообщает публикация {year} года.").summary
    rejected = write("Так сообщает публикация 1907 года.")
    assert not rejected.summary
    assert rejected.removed[0].evidence_ids == [item.id]
