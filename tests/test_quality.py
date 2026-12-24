"""Regression of problems from AUDIT_REPORT.md: P1 false "not confirmed", P2 context, P3 levels.

So that a test does not repeat its own answer, there are three kinds of checks:
- answers of real models recorded on 24 December 2026 (fixtures/recorded/) run through the code;
- the request body sent to the API really has the instruction, the quote and the nearby text;
- rules without a model: the same data gives the same level.
How the models themselves behave is checked by test_live.py, which is paid.
"""

import json
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from research.clients.llm import LLMClient
from research.config import Settings
from research.errors import LLMError
from research.export.document import build_document
from research.export.markdown import to_markdown
from research.progress import Progress
from research.prompts import load_prompt
from research.rules import effective_reliability, is_settled, rate_strength, weigh_claim
from research.schemas import Claim, Report, ResearchPlan, Source, SourceQuality
from research.steps.assess import QualityDraft, assess_sources
from research.steps.consistency import claims_no_data
from research.steps.context import ContextDraft, check_context
from research.steps.evidence import (
    HypothesisDraft,
    MappingDraft,
    RecheckDraft,
    analyze_evidence,
    recheck_unconfirmed,
)
from research.steps.extract import extract_claims
from research.steps.report import ReportDraft, build_report
from research.steps.verify import VerificationDraft, verify_findings
from research.text import numbers_supported, quote_context
from scripts.build_example import build_example
from tests.helpers import FakeLLM, make_plan, make_source

FIXTURES = Path(__file__).parent / "fixtures"
RECORDED = FIXTURES / "recorded"
TODAY = date(2026, 12, 24)
NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)
CONTEXT_CASES = json.loads((FIXTURES / "context_scenarios.json").read_text(encoding="utf-8"))


def by_type(**answers):
    """An answer by kind of request; remembers the requests themselves."""
    llm = FakeLLM(None)
    llm.requests = []

    def answer(request):
        llm.requests.append(request)
        return answers[request["step"]]

    llm.answer = answer
    return llm


def official(**changes):
    values = dict(source_type="official", is_primary=True, publisher=None,
                  publisher_reputation="recognized", author=None, evidence_quote="Article 5",
                  commercial_interest=False, relevance="high")
    return SourceQuality(**(values | changes))


def claim(number=1, source=1, **fields):
    values = dict(id=f"C{number}", source_id=f"S{source}", question_id="Q1",
                  statement=f"утверждение {number}", quote=f"quote number {number} on the page",
                  type="fact", quote_verified=True, numbers_verified=True, context_verified=True,
                  basis="study")
    return Claim(**(values | fields))


# ---------------------------------------------------------------- P1: four false refusals


# Hypotheses that reports wrongly called "not enough data", and the quotes with the answer.
FALSE_REFUSALS = {
    "E02": ("H4", ["have slowed retail demand"]),
    "M01": ("H2", ["25–49.9 nmol/L", "≥50 nmol/L"]),
    "E03": ("H2", ["2022", "2025"]),
    "G02": ("H1", ["24.6", "0.07"]),
}


def replay(case):
    """Run the answers given by the real Sonnet through the code."""
    data = json.loads((RECORDED / f"{case}.json").read_text(encoding="utf-8"))
    plan = ResearchPlan(**data["plan"])
    sources = [Source(**item) for item in data["sources"]]
    claims = [Claim(**item) for item in data["claims"]]
    llm = by_type(evidence=MappingDraft(**data["answers"]["evidence"]),
                  recheck=RecheckDraft(**data["answers"]["recheck"]))
    first = analyze_evidence(claims, sources, plan, llm, "m", TODAY)
    return recheck_unconfirmed(first, claims, sources, plan, llm, "m", TODAY), claims, llm


@pytest.mark.parametrize("case", FALSE_REFUSALS)
def test_former_false_refusal_is_now_supported(case):
    hypothesis, expected_quotes = FALSE_REFUSALS[case]
    analysis, claims, _ = replay(case)
    item = next(i for i in analysis.evidence_map if i.id == hypothesis)
    assert item.evidence_strength != "insufficient", item.explanation
    quotes = " ".join(ref.quote for ref in item.supporting_sources)
    for words in expected_quotes:
        assert words in quotes
    # The link is transparent: every quote is among the collected claims, and the gap is gone.
    collected = {c.id: c.quote for c in claims}
    assert all(collected[ref.claim_id] == ref.quote for ref in item.supporting_sources)
    assert not any(gap.startswith(f"{hypothesis}:") for gap in analysis.gaps)


@pytest.mark.parametrize("case", FALSE_REFUSALS)
def test_recheck_sees_every_collected_claim(case):
    _, claims, llm = replay(case)
    request = next(r for r in llm.requests if r["step"] == "recheck")
    assert request["system"] == load_prompt("recheck")
    for item in claims:
        assert f"{item.id} [" in request["prompt"]
        assert item.quote in request["prompt"]


def test_real_gaps_stay_gaps():
    """The cure is no worse than the disease: where there is no data, the report still says so."""
    analysis, _, _ = replay("E03")
    item = next(i for i in analysis.evidence_map if i.id == "H3")
    assert item.evidence_strength == "insufficient" and not item.supporting_sources
    assert any(gap.startswith("H3: недостаточно данных") for gap in analysis.gaps)


# ---------------------------------------------------------------- P1: several quotes


def analyze(claims, hypothesis=None, recheck=None, levels=("medium",) * 5, main=()):
    sources = [make_source(f"S{n}", title=f"Страница {n}", reliability=level)
               for n, level in enumerate(levels, 1)]
    empty = dict(hypothesis_id="H1", claim_type="fact", supporting_claim_ids=[], contradicting=[])
    groups = [dict(main_claim_id=i, supporting_claim_ids=[], contradicting=[]) for i in main]
    draft = MappingDraft(groups=groups, same_origin=[],
                         hypotheses=[HypothesisDraft(**(empty | (hypothesis or {})))])
    llm = by_type(evidence=draft, recheck=recheck)
    plan = make_plan("a")
    analysis = analyze_evidence(claims, sources, plan, llm, "m", TODAY)
    if recheck:
        analysis = recheck_unconfirmed(analysis, claims, sources, plan, llm, "m", TODAY)
    return analysis, llm


def answer(status, **ids):
    empty = dict(supporting_claim_ids=[], together_claim_ids=[], partial_claim_ids=[],
                 contradicting_claim_ids=[])
    return RecheckDraft(answers=[dict(item_id="H1", status=status, **(empty | ids))])


def test_two_quotes_prove_together_what_neither_proves_alone():
    analysis, _ = analyze([claim(1, 1), claim(2, 2)], {"together_claim_ids": ["C1", "C2"]},
                          levels=("high", "medium"))
    [item] = analysis.evidence_map
    assert item.joint
    assert [ref.claim_id for ref in item.supporting_sources] == ["C1", "C2"]
    # One chain, not two independent confirmations: the weakest link sets the level.
    assert item.evidence_strength == "low"
    assert "сопоставления нескольких цитат: S1, S2" in item.explanation


def test_joint_evidence_is_as_strong_as_its_weakest_link():
    strong, _ = analyze([claim(1, 1), claim(2, 2)], {"together_claim_ids": ["C1", "C2"]},
                        levels=("high", "high"))
    weak, _ = analyze([claim(1, 1), claim(2, 2)], {"together_claim_ids": ["C1", "C2"]},
                      levels=("high", "low"))
    assert strong.evidence_map[0].evidence_strength == "medium"
    assert weak.evidence_map[0].evidence_strength == "low"


def test_broken_chain_proves_nothing():
    claims = [claim(1, 1), claim(2, 2, type="opinion")]
    analysis, _ = analyze(claims, {"together_claim_ids": ["C1", "C2"]})
    [item] = analysis.evidence_map
    assert item.evidence_strength == "insufficient" and not item.supporting_sources


def test_several_sources_confirm_directly():
    analysis, _ = analyze([claim(1, 1), claim(2, 2)], {"supporting_claim_ids": ["C1", "C2"]},
                          levels=("high", "medium"))
    assert analysis.evidence_map[0].evidence_strength == "high"
    assert not analysis.evidence_map[0].joint


def test_recheck_finds_missed_support_and_keeps_objections():
    found = answer("confirmed", supporting_claim_ids=["C1"], contradicting_claim_ids=["C2"])
    analysis, _ = analyze([claim(1, 1), claim(2, 2)], recheck=found)
    [item] = analysis.evidence_map
    assert [ref.claim_id for ref in item.supporting_sources] == ["C1"]
    assert [ref.claim_id for ref in item.contradicting_sources] == ["C2"]
    assert item.evidence_strength == "low"
    assert analysis.gaps == []


def test_partial_support_is_not_called_absence_or_proof():
    # The model contradicts itself: "partly", yet the claim is listed as full support.
    partly = answer("partly", supporting_claim_ids=["C1"], partial_claim_ids=["C2"])
    analysis, _ = analyze([claim(1, 1), claim(2, 2)], recheck=partly)
    [item] = analysis.evidence_map
    assert item.evidence_strength == "insufficient" and not item.supporting_sources
    assert {ref.claim_id for ref in item.partial_sources} == {"C1", "C2"}
    assert analysis.gaps == ["H1: подтверждено лишь частично (S2, S1): «Рынок растёт»"]


def test_refuted_absent_and_invented_answers():
    refuted, _ = analyze([claim(1, 1)], recheck=answer("refuted", contradicting_claim_ids=["C1"]))
    assert "источники говорят обратное (S1)" in refuted.gaps[0]
    absent, _ = analyze([claim(1, 1)], recheck=answer("absent"))
    assert "недостаточно данных" in absent.gaps[0]
    invented, _ = analyze([claim(1, 1)], recheck=answer("confirmed", supporting_claim_ids=["C77"]))
    assert invented.evidence_map[0].evidence_strength == "insufficient"


def test_opinion_that_fits_a_hypothesis_is_shown_but_proves_nothing():
    analysis, _ = analyze([claim(1, 1, type="opinion")], {"supporting_claim_ids": ["C1"]})
    [item] = analysis.evidence_map
    assert item.evidence_strength == "insufficient"
    assert [ref.claim_id for ref in item.partial_sources] == ["C1"]


def test_recheck_is_not_paid_for_when_nothing_is_missing():
    analysis, llm = analyze([claim(1, 1)], {"supporting_claim_ids": ["C1"]})
    plan = make_plan("a")
    sources = [make_source("S1", reliability="medium")]
    assert recheck_unconfirmed(analysis, [claim(1, 1)], sources, plan, llm, "m") == analysis
    assert [r["step"] for r in llm.requests] == ["evidence"]


# ---------------------------------------------------------------- P2: quote context


def context_claim(case):
    source = make_source("S1", text=case["page"], title="Article", url="https://a.example/page",
                         published_date="2026-05-01", reliability="medium")
    return source, Claim(id="C1", source_id="S1", question_id="Q1", statement=case["statement"],
                         quote=case["quote"], type="fact", quote_verified=True,
                         numbers_verified=True)


@pytest.mark.parametrize("case", CONTEXT_CASES, ids=lambda case: case["name"])
def test_context_verdict_of_the_real_model_is_applied(case):
    """Haiku's answer is recorded; this checks that the code handles it properly."""
    recorded = json.loads((RECORDED / "context.json").read_text(encoding="utf-8"))[case["name"]]
    source, item = context_claim(case)
    accepted, rejected = check_context(
        [item], [source], FakeLLM(lambda r: ContextDraft(**recorded)), "m")
    if case["expected"] == "misleading":
        assert accepted == []
        assert rejected[0].context_verified is False and rejected[0].context_note
    else:
        assert rejected == [] and accepted[0].context_verified is True
        assert bool(accepted[0].context_note) is (case["expected"] == "incomplete")


def verdict(**changes):
    values = dict(claim_id="C1", verdict="confirmed", issue="none", comment="",
                  claim_type="fact", basis="study")
    return ContextDraft(verdicts=[values | changes])


def check(answer_, **fields):
    source, item = context_claim(CONTEXT_CASES[0] | {"page": "Before 2022. " + CONTEXT_CASES[0]["quote"]})
    return check_context([item.model_copy(update=fields)], [source], FakeLLM(lambda r: answer_), "m")


def test_failed_context_check_keeps_the_claim_but_makes_it_weak():
    source, item = context_claim(CONTEXT_CASES[0])

    def fail(request):
        raise LLMError("сбой")

    accepted, rejected = check_context([item], [source], FakeLLM(fail), "m")
    assert accepted == [item] and rejected == []
    assert accepted[0].context_verified is None


def test_model_cannot_promote_an_opinion_to_a_fact():
    [kept], _ = check(verdict(claim_type="fact", basis="retelling"), type="opinion")
    assert kept.type == "estimate"  # a statement wrongly called an opinion
    [kept], _ = check(verdict(claim_type="fact", basis="opinion"), type="opinion")
    assert kept.type == "opinion"
    [kept], _ = check(verdict(claim_type="opinion"), type="fact")
    assert kept.type == "opinion"


def test_invented_number_in_a_note_is_dropped():
    [kept], _ = check(verdict(verdict="incomplete", comment="данные за 2022 год"))
    assert kept.context_note == "данные за 2022 год"
    [kept], _ = check(verdict(verdict="incomplete", comment="данные за 1999 год"))
    assert kept.context_note is None


def test_number_next_to_the_quote_counts_as_verified():
    [kept], _ = check(verdict(), statement="В 2022 году было так.", numbers_verified=False)
    assert kept.numbers_verified
    [kept], _ = check(verdict(), statement="В 1999 году было так.", numbers_verified=False)
    assert not kept.numbers_verified


def test_context_is_taken_from_both_sides():
    page = "слово " * 200 + "ЭТО НЕВЕРНО: the ban reduced scores. Опровергнуто. " + "слово " * 200
    before, after = quote_context(page, "the ban reduced scores.")
    assert before.endswith("ЭТО НЕВЕРНО:") and after.startswith("Опровергнуто.")
    assert 300 <= len(before) <= 500 and 300 <= len(after) <= 500
    assert quote_context("нет такой цитаты", "the ban reduced scores") is None


# ---------------------------------------------------------------- What goes to the API


def sent_through_the_sdk(step, answer_):
    """Run a step with the real library; return the request body that went to the network."""
    bodies = []

    def respond(request):
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, json={
            "id": "m", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
            "content": [{"type": "text", "text": json.dumps(answer_)}],
            "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        })

    client = anthropic.Anthropic(
        api_key="test", max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(respond)))
    step(LLMClient(Settings(), client=client))
    [body] = bodies
    return body["system"], body["messages"][0]["content"], body


def test_context_request_carries_everything_the_model_needs():
    case = next(c for c in CONTEXT_CASES if c["name"] == "retracted_study")
    source, item = context_claim(case)
    source = source.model_copy(update={"quality": official(author="Jane Roe")})
    system, prompt, body = sent_through_the_sdk(
        lambda llm: check_context([item], [source], llm, "claude-haiku-5-5"),
        verdict().model_dump(mode="json"))
    assert system == load_prompt("context")
    for words in ("отрицание", "условие", "исключение", "группу", "время", "статистику", "отзыв"):
        assert words in system
    for text in (case["quote"], case["statement"], "retracted the paper in 2021", "[fact]",
                 "https://a.example/page", "2026-05-01", "Jane Roe", "official"):
        assert text in prompt
    fields = body["output_config"]["format"]["schema"]["$defs"]["ContextVerdict"]["required"]
    assert {"verdict", "issue", "basis", "claim_type"} <= set(fields)


def example_report(**changes):
    return build_example().model_copy(update=changes)


def test_verifier_request_has_quotes_context_metadata_and_the_whole_map():
    report = example_report()
    hidden = claim(99, 1, statement="Нигде не использованное утверждение.", quote="unused quote")
    report = report.model_copy(update={"claims": [*report.claims, hidden]})
    system, prompt, body = sent_through_the_sdk(
        lambda llm: verify_findings(report, llm, "claude-sonnet-5-6"), {"verdicts": []})
    assert system == load_prompt("verify") and "counter_claim_ids" in system
    sources = {s.id: s for s in report.sources}
    used = {r.claim_id for i in report.analysis.evidence_map
            for r in [*i.supporting_sources, *i.contradicting_sources]}
    for item in report.claims:
        assert item.quote in prompt and item.statement in prompt
    for item in (c for c in report.claims if c.id in used and c.id != "C99"):
        source = sources[item.source_id]
        assert source.url in prompt and source.title in prompt
        before, after = quote_context(source.text, item.quote, 300)
        assert f"До цитаты: {before or '(начало страницы)'}" in prompt
        assert f"После цитаты: {after or '(конец страницы)'}" in prompt
    assert "Нигде не использованное утверждение." in prompt  # including what did not enter the map
    for item in report.analysis.evidence_map:
        assert f"{item.id} [{item.claim_type}; {item.evidence_strength}]" in prompt
    schema = body["output_config"]["format"]["schema"]["$defs"]["VerdictDraft"]
    assert "counter_claim_ids" in schema["required"]


def test_evidence_and_extraction_requests_use_their_own_instructions():
    mapping = {"groups": [], "hypotheses": [], "same_origin": []}
    noted = claim(1, 1, context_note="только подростки")
    source = make_source("S1", text="Уникальный текст страницы.", reliability="medium")
    system, prompt, body = sent_through_the_sdk(
        lambda llm: analyze_evidence([noted], [source], make_plan("a"), llm, "claude-sonnet-5-6"),
        mapping)
    assert system == load_prompt("evidence") and "together_claim_ids" in system
    assert noted.quote in prompt and "только подростки" in prompt
    schema = body["output_config"]["format"]["schema"]["$defs"]["HypothesisDraft"]
    assert {"together_claim_ids", "partial_claim_ids"} <= set(schema["required"])

    system, prompt, _ = sent_through_the_sdk(
        lambda llm: extract_claims([source], make_plan("a"), llm, "claude-haiku-5-5"),
        {"claims": [], "methodology_quote": None, "limitation_quotes": []})
    assert system == load_prompt("extract") and "Уникальный текст страницы." in prompt


# ---------------------------------------------------------------- P3: two different concepts


def test_official_text_settles_what_the_document_says():
    law = make_source("S1", reliability="medium", quality=official())
    rule = claim(basis="document")
    assert is_settled(rule, law)
    assert weigh_claim(rule, law) == ("high", "официальный первоисточник о содержании своего документа")
    assert rate_strength("fact", ["high"], [], False, settled=True) == "high"
    # A serious objection matters more than the document's status.
    assert rate_strength("fact", ["high"], ["medium"], False, settled=True) == "low"


@pytest.mark.parametrize(("claim_changes", "quality_changes", "reliability"), [
    ({"basis": "study"}, {}, "high"),  # an agency on the effects of a law, not on its text
    ({"context_verified": None}, {}, "high"),
    ({"type": "forecast"}, {}, "high"),
    ({}, {"is_primary": False}, "medium"),  # a retelling on an official site
    ({}, {"publisher_reputation": "unknown"}, "medium"),  # the type of site alone is not enough
    ({}, {"source_type": "blog"}, "high"),
    ({}, {}, "low"),
])
def test_domain_type_alone_never_settles_anything(claim_changes, quality_changes, reliability):
    source = make_source("S1", reliability=reliability, quality=official(**quality_changes))
    assert not is_settled(claim(**({"basis": "document"} | claim_changes)), source)


@pytest.mark.parametrize(("changes", "expected", "reason"), [
    ({}, "high", None),
    # a news item does not replace the original source
    ({"basis": "retelling"}, "medium", "пересказ"),
    ({"basis": "opinion"}, "low", "мнение"),
    ({"numbers_verified": False}, "low", "чисел"),  # the tests did not notice this before
    ({"context_verified": None}, "low", "контекст"),
    ({"context_note": "только подростки"}, "medium", "оговорка"),
    ({"basis": None, "context_verified": None}, "high", None),  # reports from an earlier version
])
def test_strong_source_does_not_make_every_claim_strong(changes, expected, reason):
    source = make_source("S1", reliability="high")
    level, why = weigh_claim(claim(**changes), source)
    assert level == expected == effective_reliability(claim(**changes), source)
    assert (why is None) if reason is None else (reason in why)


def test_blog_is_judged_by_its_signs_not_by_being_a_blog():
    text = "By Jane Roe. We tested 40 batteries ourselves in 2026."
    draft = QualityDraft(source_type="blog", is_primary=True, publisher=None,
                         publisher_reputation="unknown", author="Jane Roe",
                         evidence_quote="We tested 40 batteries ourselves in 2026.",
                         commercial_interest=False, relevance="high")

    def rate(**changes):
        source = make_source(text=text, published_date="2026-12-01")
        return assess_sources([source], make_plan("a"),
                              FakeLLM(lambda r: draft.model_copy(update=changes)), "m")[0]

    assert rate().reliability == "medium"
    assert rate(evidence_quote=None).reliability == "low"


def test_reasons_of_the_level_are_explained():
    analysis, _ = analyze([claim(1, 1, basis="retelling", context_note="только подростки")],
                          {"supporting_claim_ids": ["C1"]}, levels=("high",))
    text = analysis.evidence_map[0].explanation
    assert "пересказ чужих данных" in text and "Оговорка на странице S1: только подростки" in text


# ---------------------------------------------------------------- Report consistency


def report_with(text, claims, hypothesis, main=()):
    analysis, _ = analyze(claims, hypothesis, main=main)
    sources = [make_source(f"S{n}", text=" ".join(c.quote for c in claims), reliability="medium")
               for n in range(1, 4)]
    draft = ReportDraft(summary=[dict(text=text, kind="analysis", evidence_ids=["H1"])],
                        key_findings=[], overview=[], outlook=[], conclusions=[])
    return build_report(make_plan("a"), analysis, claims, sources,
                        by_type(report=draft), "m", NOW)


def verify(report, **answer_):
    values = dict(number=1, verdict="supported", comment="") | answer_
    return verify_findings(report, by_type(verify=VerificationDraft(verdicts=[values])), "m")


def test_code_catches_a_denial_of_supported_evidence_even_if_the_model_agrees():
    report = report_with("Данных недостаточно, чтобы говорить о росте.", [claim(1, 1)],
                         {"supporting_claim_ids": ["C1"]})
    checked = verify(report)
    assert checked.summary == []
    [issue] = checked.consistency_issues
    assert (issue.found_by, issue.claim_ids) == ("code", ["C1"])
    assert "спорит с собранными данными (C1)" in checked.removed[0].reason


def test_model_catches_a_denial_when_the_answer_is_elsewhere():
    report = report_with("Источники этого не подтверждают.", [claim(1, 1), claim(2, 2)], None,
                         main=["C1"])
    checked = verify(report, verdict="unsupported", counter_claim_ids=["C2", "C404"])
    assert checked.summary == []
    [issue] = checked.consistency_issues
    assert (issue.found_by, issue.claim_ids) == ("model", ["C2"])  # the invented number is dropped


def test_honest_absence_of_data_survives():
    report = report_with("Источники этого не подтверждают.", [claim(1, 1)], None, main=["C1"])
    checked = verify(report)
    assert [s.text for s in checked.summary] == ["Источники этого не подтверждают."]
    assert checked.consistency_issues == []


def test_gap_that_contradicts_the_map_is_removed():
    report = report_with("Рынок растёт.", [claim(1, 1)], {"supporting_claim_ids": ["C1"]})
    report.analysis.gaps.append("H1: недостаточно данных для утверждения «Рынок растёт»")
    checked = verify(report)
    assert checked.analysis.gaps == []
    assert checked.consistency_issues[0].found_by == "code"


@pytest.mark.parametrize(("text", "expected"), [
    ("Собранные источники не подтверждают, что рынок растёт.", True),
    ("Данных недостаточно.", True),
    ("The collected sources do not confirm this.", True),
    ("Приём витамина не снизил риск инфекций.", False),  # a negative result is a result
    ("Доля выросла на 5%.", False),
])
def test_absence_of_data_differs_from_a_negative_result(text, expected):
    assert claims_no_data(text) is expected


def test_partial_evidence_is_cited_and_shown_in_the_report():
    report = report_with("Подтверждена только часть.", [claim(1, 1)], {"partial_claim_ids": ["C1"]})
    assert report.summary[0].source_ids == ["S1"]
    text = to_markdown(build_document(verify(report)))
    assert "частично: \\[1\\]" in text or "частично: [1]" in text
    assert "подтверждено лишь частично" in text


# ---------------------------------------------------------------- Numbers and compatibility


@pytest.mark.parametrize(("statement", "expected"), [
    ("У людей без диабета 2 типа вес снизился на 14,9%", True),
    ("Among people without type 2 diabetes weight fell by 14.9%", True),
    ("У людей без диабета 2 типа вес снизился на 15%", False),
])
def test_disease_type_is_not_a_figure(statement, expected):
    assert numbers_supported(statement, "patients without T2DM lost 14.9%") is expected


def test_checked_nearby_number_does_not_remove_a_correct_conclusion():
    near = claim(1, 1, statement="За 104 недели вес снизился на 15,2%.", quote="fell by 15.2% overall")
    good = report_with("За 104 недели вес снизился на 15,2%.", [near], {"supporting_claim_ids": ["C1"]})
    assert good.summary
    unchecked = near.model_copy(update={"numbers_verified": False})
    bad = report_with("За 104 недели вес снизился на 15,2%.", [unchecked],
                      {"supporting_claim_ids": ["C1"]})
    assert not bad.summary


def test_reports_of_the_previous_version_still_open():
    data = json.loads(build_example().model_dump_json())
    data.pop("consistency_issues")
    data["analysis"].pop("same_origin")
    for item in data["analysis"]["evidence_map"]:
        item.pop("joint"), item.pop("partial_sources")
    for item in data["claims"]:
        item.pop("context_verified"), item.pop("context_note"), item.pop("basis")
    old = Report(**data)
    assert old.consistency_issues == [] and not old.analysis.evidence_map[0].joint
    assert to_markdown(build_document(old))


def test_pipeline_passes_only_checked_claims_and_reports_dropped_ones(monkeypatch):
    from research import pipeline

    good, bad = claim(1, 1), claim(2, 1)
    unread = claim(3, 1, context_verified=None)
    source = make_source("S1", text="page", reliability="medium")
    monkeypatch.setattr(pipeline, "find_sources", lambda *a, **k: [source])
    monkeypatch.setattr(pipeline, "extract_claims", lambda *a: ([good, bad, unread], [source]))
    monkeypatch.setattr(pipeline, "verify_quotes", lambda claims, sources: claims)
    monkeypatch.setattr(pipeline, "check_context", lambda claims, *a: (
        [good, unread], [bad.model_copy(update={"context_verified": False})]))
    monkeypatch.setattr(pipeline, "save_run", lambda *a: None)
    llm = by_type(
        evidence=MappingDraft(groups=[dict(main_claim_id="C1", supporting_claim_ids=[],
                                           contradicting=[])], hypotheses=[], same_origin=[]),
        recheck=RecheckDraft(answers=[]),
        report=ReportDraft(summary=[], key_findings=[], overview=[], outlook=[], conclusions=[]))
    llm.total_cost_usd = 0.0
    progress = Progress()
    report = pipeline.run_research(make_plan("a"), Settings(), llm, SimpleNamespace(), progress)
    assert [r["step"] for r in llm.requests] == ["evidence", "recheck", "report"]
    assert all("C2 [" not in r["prompt"] for r in llm.requests)
    assert any("вырванных из контекста страницы: 1" in n for n in report.analysis.limitations)
    assert any("соседним текстом страницы цитат: 1" in w for w in progress.warnings)
