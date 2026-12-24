"""Source selection and claim extraction. No network."""

import re

import pytest

from research.errors import BudgetExceededError, LLMError, SearchError
from research.steps.extract import ExtractionDraft, extract_claims
from research.steps.sources import MAX_SOURCES, MAX_TEXT_CHARS, collect_sources
from tests.helpers import FakeLLM, FakeTavily, item, make_engine, make_plan, make_source


# --- Sources ---

def collect(folder, pages, full_texts=None):
    engine = make_engine(FakeTavily({"a": pages}, full_texts), folder)
    found = engine.search(make_plan("a").search_queries, per_query=20)
    return collect_sources(found, engine)


def test_empty_pages_and_crowded_sites_are_skipped(tmp_path):
    sources = collect(tmp_path, [
        item("https://www.one.com/x"),
        item("https://one.com/y"),
        item("https://one.com/z"),  # the third from one site
        item("https://two.com/", text="Enable JavaScript"),
        item("https://four.com/"),
    ])
    assert [(source.id, source.url) for source in sources] == [
        ("S1", "https://www.one.com/x"), ("S2", "https://one.com/y"), ("S3", "https://four.com/"),
    ]


def test_number_of_sources_is_limited(tmp_path):
    assert len(collect(tmp_path, [item(f"https://a{i}.com/") for i in range(20)])) == MAX_SOURCES


def test_long_page_is_cut_and_marked(tmp_path):
    long = {"https://a.com/": "слово " * MAX_TEXT_CHARS}
    source = collect(tmp_path, [item("https://a.com/")], long)[0]
    assert len(source.text) == MAX_TEXT_CHARS
    assert source.truncated


def test_full_text_replaces_the_beginning_given_by_search(tmp_path):
    start = item("https://a.com/", text="слово " * 2000)
    source = collect(tmp_path / "1", [start], {"https://a.com/": "слово " * 3000})[0]
    assert len(source.text) > 15_000
    assert not source.truncated

    # The full text could not be fetched: work with the beginning and flag it.
    source = collect(tmp_path / "2", [start])[0]
    assert len(source.text) > 10_000
    assert source.truncated


def test_no_readable_pages_is_explained(tmp_path):
    with pytest.raises(SearchError, match="Не нашлось"):
        collect(tmp_path, [])


# --- Extraction ---

def claim(question_id="Q1", quote="цитата"):
    return dict(question_id=question_id, quote=quote, statement="утверждение", type="fact",
                data_period=None, original_source=None, figures=[], dates=[], organizations=[])


def extraction(*claims, method=None, limits=()):
    return ExtractionDraft(claims=list(claims), methodology_quote=method,
                           limitation_quotes=list(limits))


@pytest.fixture
def two_sources():
    return [make_source("S1", "https://a.com/ текст"), make_source("S2", "https://b.com/ текст")]


def test_claims_get_numbers_and_unknown_questions_are_dropped(two_sources):
    llm = FakeLLM(lambda request: extraction(claim(), claim("Q99")))
    claims, _ = extract_claims(two_sources, make_plan("a"), llm, "model")
    assert [(c.id, c.source_id) for c in claims] == [("C1", "S1"), ("C2", "S2")]
    assert not claims[0].quote_verified


def test_page_text_is_isolated_with_an_unpredictable_tag(two_sources):
    prompts = []

    def answer(request):
        prompts.append(request["prompt"])
        assert "https://" not in request["system"]
        return extraction()

    assert extract_claims(two_sources, make_plan("a"), FakeLLM(answer), "model")[0] == []
    tags = {re.search(r"<(page_\w{16})>.*</\1>", prompt, re.S).group(1) for prompt in prompts}
    assert len(tags) == 2


def test_method_and_limits_are_kept_only_if_they_are_on_the_page():
    source = make_source(text="We surveyed 500 firms. The sample excludes small firms.")
    answer = extraction(method="We surveyed 500 firms.",
                        limits=["The sample excludes small firms.", "Выдуманное ограничение"])
    _, [noted] = extract_claims([source], make_plan("a"), FakeLLM(lambda r: answer), "model")
    assert noted.methodology_quote == "We surveyed 500 firms."
    assert noted.limitation_quotes == ["The sample excludes small firms."]

    answer = extraction(method="We surveyed 900 firms.")
    _, [noted] = extract_claims([source], make_plan("a"), FakeLLM(lambda r: answer), "model")
    assert noted.methodology_quote is None


def test_model_is_told_when_the_page_is_incomplete():
    prompts = []

    def answer(request):
        prompts.append(request["prompt"])
        return extraction()

    sources = [make_source("S1", truncated=True), make_source("S2")]
    extract_claims(sources, make_plan("a"), FakeLLM(answer), "model")
    assert sorted("не полностью" in prompt for prompt in prompts) == [False, True]


def test_failed_page_is_skipped_but_total_failure_is_reported(two_sources):
    def fail_on_a(request):
        if "https://a.com/" in request["prompt"]:
            raise LLMError("сбой")
        return extraction(claim())

    claims, sources = extract_claims(two_sources, make_plan("a"), FakeLLM(fail_on_a), "model")
    assert sources == two_sources
    assert [c.source_id for c in claims] == ["S2"]

    def fail(request):
        raise LLMError("сбой")

    with pytest.raises(LLMError):
        extract_claims(two_sources, make_plan("a"), FakeLLM(fail), "model")


def test_budget_limit_stops_extraction(two_sources):
    def answer(request):
        raise BudgetExceededError("лимит")

    with pytest.raises(BudgetExceededError):
        extract_claims(two_sources, make_plan("a"), FakeLLM(answer), "model")
