"""Source rating: rules and protection against invented signs."""

from datetime import date, timedelta

import pytest

from research.errors import LLMError
from research.steps.assess import QualityDraft, assess_sources, rate
from tests.helpers import FakeLLM, make_plan, make_source

FRESH = (date.today() - timedelta(days=30)).isoformat()
OLD = "2015-01-01"
TEXT = "By Jane Roe. The survey covered 1,200 firms in 2026. Published by Eurostat."


def draft(**changes):
    """A flawless source; tests spoil individual signs."""
    values = dict(source_type="official", is_primary=True, publisher="Eurostat",
                  publisher_reputation="recognized", author="Jane Roe",
                  evidence_quote="The survey covered 1,200 firms in 2026.",
                  commercial_interest=False, relevance="high")
    return QualityDraft(**(values | changes))


def assess(answer, **source_fields):
    source = make_source(text=TEXT, **({"published_date": FRESH} | source_fields))
    return assess_sources([source], make_plan("a"), FakeLLM(lambda request: answer), "model")[0]


def test_perfect_source_is_high_with_a_reason():
    source = assess(draft())
    assert source.reliability == "high"
    assert "первичный источник" in source.reliability_reason
    assert "против" not in source.reliability_reason


@pytest.mark.parametrize(
    "changes, date_, level",
    [
        ({"author": None}, FRESH, "high"),
        ({}, None, "high"),  # the date is unknown, but the rest is there
        ({"author": None}, None, "medium"),
        ({"author": None}, OLD, "medium"),
        ({"is_primary": False}, FRESH, "medium"),
        ({"publisher_reputation": "unknown"}, FRESH, "medium"),
        ({"commercial_interest": True}, FRESH, "medium"),
        ({"relevance": "partial"}, FRESH, "medium"),
        ({"evidence_quote": None}, FRESH, "low"),
        ({"relevance": "none"}, FRESH, "low"),
        ({"publisher_reputation": "questionable"}, FRESH, "low"),
        # A scholarly work without a known author and date beats the same report by a company.
        ({"source_type": "academic", "publisher_reputation": "unknown", "author": None},
         None, "medium"),
        ({"source_type": "analyst", "publisher_reputation": "unknown", "author": None},
         None, "low"),
        # A seller's blog that retells someone else's report.
        ({"is_primary": False, "publisher_reputation": "unknown", "commercial_interest": True},
         FRESH, "low"),
        # A well-known publisher with evidence but nothing else is not enough.
        ({"is_primary": False, "author": None}, None, "low"),
    ],
)
def test_level_depends_on_all_signs(changes, date_, level):
    assert assess(draft(**changes), published_date=date_).reliability == level


def test_domain_alone_proves_nothing():
    answer = draft(is_primary=False, author=None, evidence_quote=None)
    source = assess(answer, url="https://ec.europa.eu/x", site="ec.europa.eu", published_date=None)
    assert source.reliability == "low"


def test_invented_author_publisher_and_evidence_are_removed():
    source = assess(draft(author="John Smith", publisher="Reuters",
                          evidence_quote="The survey covered 5,000 firms."))
    quality = source.quality
    assert (quality.author, quality.publisher, quality.evidence_quote) == (None, None, None)
    assert source.reliability == "low"


@pytest.mark.parametrize(
    "date_, text", [(None, "дата неизвестна"), ("весна 2025", "дата неизвестна"), (OLD, "старше")]
)
def test_unknown_date_is_named_not_guessed(date_, text):
    quality = assess(draft()).quality
    assert text in rate(quality, date_)[1]


def test_failed_assessment_leaves_the_source_unrated():
    def fail(request):
        raise LLMError("сбой")

    source = make_source()
    assert assess_sources([source], make_plan("a"), FakeLLM(fail), "model") == [source]
    assert source.reliability is None


def test_long_page_is_shortened_and_isolated():
    prompts = []

    def answer(request):
        prompts.append(request["prompt"])
        return draft()

    source = make_source(text="начало " + "x" * 40_000 + " конец")
    assess_sources([source], make_plan("a"), FakeLLM(answer), "model")
    assert len(prompts[0]) < 17_000
    assert "начало" in prompts[0] and "конец" in prompts[0] and "<page_" in prompts[0]
