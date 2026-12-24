"""Evidence Analysis на заранее подготовленных данных (fixtures/evidence_scenarios.json).

В каждом сценарии заданы страницы, утверждения и ответ модели. Проверяем не модель, а то,
какой уровень доказательности и какое объяснение выводит из этого программа.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from research.rules import data_year, independent_groups, is_outdated, rate_strength
from research.schemas import Claim, SourceQuality
from research.steps.evidence import MappingDraft, analyze_evidence
from research.steps.verify import verify_quotes
from tests.helpers import FakeLLM, make_plan, make_source

TODAY = date(2026, 12, 24)  # постоянная дата: через год тесты дадут тот же результат
SCENARIOS = json.loads(
    (Path(__file__).parent / "fixtures" / "evidence_scenarios.json").read_text(encoding="utf-8")
)


def build_source(data):
    data = dict(data)
    quality = SourceQuality(
        source_type=data.pop("source_type"), is_primary=True, publisher=data.pop("publisher"),
        publisher_reputation="recognized", author=None, evidence_quote=None,
        commercial_interest=False, relevance="high",
    )
    number = data.pop("id")
    return make_source(number, title=f"Страница {number}", quality=quality,
                       url=f"https://{data['site']}/{number}", **data)


def build_claim(**data):
    return Claim(**({"question_id": "Q1", "type": "fact"} | data))


def analyze(scenario):
    sources = [build_source(data) for data in scenario["sources"]]
    claims = [build_claim(**data) for data in scenario["claims"]]
    verified = verify_quotes(claims, sources)
    assert len(verified) == len(claims), "ошибка в тестовых данных: цитаты нет на странице"
    answer = MappingDraft(**scenario["answer"])
    return analyze_evidence(verified, sources, make_plan("a"), FakeLLM(lambda r: answer),
                            "model", TODAY)


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario(name):
    scenario = SCENARIOS[name]
    expected = scenario["expected"]
    item = analyze(scenario).evidence_map[0]

    assert item.evidence_strength == expected["strength"], item.explanation
    assert item.claim_type == expected["type"]
    assert [ref.source_id for ref in item.supporting_sources] == expected["supporting"]
    assert [ref.source_id for ref in item.contradicting_sources] == expected["contradicting"]
    for words in expected["words"]:
        assert words in item.explanation

    # Всё показанное взято из базы: адреса и цитаты совпадают с исходными данными.
    urls = {data["id"]: f"https://{data['site']}/{data['id']}" for data in scenario["sources"]}
    quotes = {data["id"]: data["quote"] for data in scenario["claims"]}
    for ref in [*item.supporting_sources, *item.contradicting_sources]:
        assert ref.url == urls[ref.source_id]
        assert ref.quote == quotes[ref.claim_id]


def test_relations_between_sources():
    relations = analyze(SCENARIOS["sources_contradict"]).relations
    assert [(r.source_ids, r.kind, r.independent) for r in relations] == [
        (("S1", "S2"), "agree", True),
        (("S1", "S3"), "contradict", True),
        (("S2", "S3"), "contradict", True),
    ]
    retold = analyze(SCENARIOS["retellings_of_one_report"]).relations
    assert {r.source_ids: r.independent for r in retold}[("S1", "S2")] is False


def test_outdated_differences_and_gaps_are_listed():
    analysis = analyze(SCENARIOS["different_period_is_not_a_contradiction"])
    assert [(o.claim_id, o.year) for o in analysis.outdated] == [("C2", 2019)]
    assert [(d.source_ids, d.kind) for d in analysis.differences] == [(("S1", "S2"), "period")]
    # Гипотезу плана модель не упомянула: она не пропадает, а попадает в пробелы.
    assert any(gap.startswith("H1: недостаточно данных") for gap in analysis.gaps)


def with_methods(*methods):
    scenario = json.loads(json.dumps(SCENARIOS["sources_contradict"]))
    scenario["answer"]["groups"][0]["contradicting"][0]["reason"] = "method"
    for source, method in zip(scenario["sources"], methods):
        source["methodology_quote"] = method
    return analyze(scenario)


def test_difference_of_methods_needs_known_methods():
    analysis = with_methods("Survey of 500 firms", None, "Tax records")
    assert [d.kind for d in analysis.differences] == ["method"]
    assert analysis.evidence_map[0].contradicting_sources  # результаты всё равно расходятся
    # Методика одной стороны неизвестна: объяснять ею расхождение нельзя.
    assert with_methods("Survey of 500 firms", None, None).differences == []


def test_without_claims_the_model_is_not_asked():
    def fail(request):
        raise AssertionError("лишний платный запрос")

    unverified = build_claim(id="C1", source_id="S1", statement="s", quote="q")
    source = make_source(truncated=True)
    analysis = analyze_evidence([unverified], [source], make_plan("a"), FakeLLM(fail), "m", TODAY)
    assert [item.evidence_strength for item in analysis.evidence_map] == ["insufficient"]
    assert any(gap.startswith("Q1") for gap in analysis.gaps)
    assert any("Прочитаны не полностью: S1" in note for note in analysis.limitations)
    assert any("определила модель" in note for note in analysis.limitations)


def test_claim_on_both_sides_proves_nothing():
    scenario = json.loads(json.dumps(SCENARIOS["independent_sources_agree"]))
    scenario["answer"]["groups"][0]["contradicting"] = [{"claim_id": "C2", "reason": "genuine"}]
    item = analyze(scenario).evidence_map[0]
    assert [ref.source_id for ref in item.supporting_sources] == ["S1"]
    assert item.contradicting_sources == []


def test_source_that_contradicts_itself_is_named():
    scenario = json.loads(json.dumps(SCENARIOS["sources_contradict"]))
    scenario["claims"][2]["source_id"] = "S1"
    scenario["sources"][0]["text"] += " " + scenario["claims"][2]["quote"]
    analysis = analyze(scenario)
    assert "несовместимые данные сам: S1" in analysis.evidence_map[0].explanation
    assert all(r.source_ids[0] != r.source_ids[1] for r in analysis.relations)


@pytest.mark.parametrize(
    "claim_type, support, against, outdated, expected",
    [
        ("fact", ["high", "medium"], [], False, "high"),
        ("fact", ["high", "low"], [], False, "medium"),
        ("fact", ["medium", "medium"], [], False, "medium"),
        ("fact", ["medium"], [], False, "low"),
        ("fact", ["low"] * 5, [], False, "low"),  # количество слабых не заменяет качество
        ("fact", ["high", "high"], ["low"], False, "medium"),
        ("fact", ["high", "high"], ["medium"], False, "low"),
        ("fact", ["high", "high"], [], True, "medium"),
        ("fact", ["high"], ["low"], True, "low"),
        ("forecast", ["high", "high"], [], False, "medium"),
        ("opinion", ["high", "high"], [], False, "low"),
        ("fact", [], ["high"], False, "insufficient"),
    ],
)
def test_strength_rules(claim_type, support, against, outdated, expected):
    assert rate_strength(claim_type, support, against, outdated) == expected


def groups(first, second, **claims):
    sources = {"S1": build_source(first), "S2": build_source(second)}
    a = build_claim(id="C1", source_id="S1", statement="s", quote="a", **claims.get("a", {}))
    b = build_claim(id="C2", source_id="S2", statement="s", quote="b", **claims.get("b", {}))
    return len(independent_groups([a, b], sources, []))


def raw(number, site, type_="company", publisher=None):
    return {"id": number, "site": site, "source_type": type_, "publisher": publisher}


def test_independence_of_sources():
    assert groups(raw("S1", "a.com"), raw("S2", "b.com")) == 2
    assert groups(raw("S1", "idc.com"), raw("S2", "my.idc.com")) == 1
    assert groups(raw("S1", "arxiv.org", "academic"), raw("S2", "arxiv.org", "academic")) == 2
    # Блог пересказывает данные ведомства, которое тоже есть среди источников.
    assert groups(raw("S1", "a.com", publisher="Eurostat"), raw("S2", "b.com"),
                  b={"original_source": "eurostat"}) == 1
    assert groups(raw("S1", "a.com"), raw("S2", "b.com"),
                  a={"original_source": "Gartner"}, b={"original_source": "Gartner"}) == 1


@pytest.mark.parametrize(
    "type_, period, published, outdated",
    [
        ("fact", "2015–2023", None, False),
        ("fact", "2022", "2026-01-01", True),  # свежая статья со старыми данными
        ("fact", None, "2020-01-01", True),
        ("fact", None, None, False),  # возраст неизвестен: не угадываем
        ("forecast", "2030", "2026-01-01", False),
        ("forecast", "2030", "2020-01-01", True),
        ("forecast", "2025", "2024-01-01", True),  # срок прогноза прошёл
    ],
)
def test_outdated_rules(type_, period, published, outdated):
    claim = build_claim(id="C1", source_id="S1", statement="s", quote="q", type=type_,
                        data_period=period)
    source = make_source(published_date=published)
    assert is_outdated(claim, source, 2026) is outdated
    if period is None and published is None:
        assert data_year(claim, source) is None
