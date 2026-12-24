"""Search engine on mock Tavily answers: no network, no cost."""

import json
import logging
from datetime import datetime, timedelta, timezone

import pytest
import requests
from tavily import errors as tavily_errors

from research.errors import InputError, SearchError
from research.schemas import SearchQuery
from research.search_engine import load_search, save_search
from tests.helpers import FakeTavily, item, make_engine, make_plan


def run(tavily, folder, *queries, days=7, **options):
    return make_engine(tavily, folder, days).search(make_plan(*queries).search_queries, **options)


def test_results_have_all_fields_and_nothing_is_invented(tmp_path):
    tavily = FakeTavily({"a": [
        item("https://www.one.com/x", title="Отчёт", published_date="Tue, 11 Mar 2025 17:00:00 GMT"),
        item("https://two.com/y", published_date=None),
        item("https://three.com/z", published_date="весна 2025"),
        item("javascript:alert(1)"),
        item("https:///без-домена"),
        item(None),
    ]})
    results = run(tavily, tmp_path, "a", per_query=6).results
    assert [r.url for r in results] == [
        "https://www.one.com/x", "https://two.com/y", "https://three.com/z",
    ]
    first = results[0]
    assert (first.title, first.site, first.snippet) == ("Отчёт", "one.com", "кратко")
    # An unknown date stays null, an unclear one does not become exact.
    assert [r.published_date for r in results] == ["2025-03-11", None, "весна 2025"]


def test_duplicates_are_merged_and_remember_their_questions(tmp_path):
    copy = "Одинаковый текст пресс-релиза. " * 30
    tavily = FakeTavily({
        "a": [item("https://www.one.com/x?utm_source=ad"), item("https://two.com/", copy)],
        "b": [
            item("https://one.com/x/#part"),  # the same page
            item("https://three.com/", copy),  # a reprint
            item("https://one.com/x?id=2"),  # another parameter means another page
        ],
    })
    results = run(tavily, tmp_path, "a", "b").results
    assert [(r.url, r.question_ids) for r in results] == [
        ("https://www.one.com/x?utm_source=ad", ["Q1", "Q2"]),
        ("https://two.com/", ["Q1", "Q2"]),
        ("https://one.com/x?id=2", ["Q2"]),
    ]


def test_number_of_results_is_limited_fairly(tmp_path):
    tavily = FakeTavily({q: [item(f"https://{q}{i}.com/") for i in range(9)] for q in "abc"})
    results = run(tavily, tmp_path, "a", "b", "c", per_query=4, max_results=7).results
    assert [r.site for r in results] == [
        "a0.com", "b0.com", "c0.com", "a1.com", "b1.com", "c1.com", "a2.com",
    ]


def test_repeated_search_uses_cache(tmp_path):
    tavily = FakeTavily({"AI agents": [item("https://a.com/")], "ai  AGENTS": []})
    first = run(tavily, tmp_path, "AI agents")
    second = run(tavily, tmp_path, "ai  AGENTS")  # case and spaces do not matter
    assert tavily.searched == ["AI agents"]
    assert (first.credits_used, first.queries_from_cache) == (1, 0)
    assert (second.credits_used, second.queries_from_cache) == (0, 1)
    # The access date is the real one, not the time the cache was read.
    assert second.results == first.results


def test_official_sites_are_passed_to_the_api_and_cached_separately(tmp_path):
    tavily = FakeTavily({"a": [item("https://a.com/")]})
    engine = make_engine(tavily, tmp_path)
    everywhere = SearchQuery(question_id="Q1", query="a")
    official = SearchQuery(question_id="Q1", query="a", domains=["oecd.org"])

    engine.search([everywhere])
    assert tavily.domains["a"] is None
    engine.search([official])  # the same text but another search: the cache does not fit
    assert tavily.domains["a"] == ["oecd.org"]
    engine.search([official])
    assert len(tavily.searched) == 2


def test_cache_expires_can_be_disabled_and_survives_damage(tmp_path):
    tavily = FakeTavily({"a": [item("https://a.com/")]})
    run(tavily, tmp_path, "a")
    file = next(tmp_path.glob("*.json"))

    entry = json.loads(file.read_text(encoding="utf-8"))
    entry["saved_at"] = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    file.write_text(json.dumps(entry), encoding="utf-8")
    run(tavily, tmp_path, "a")
    assert len(tavily.searched) == 2

    file.write_text("{оборвано", encoding="utf-8")
    run(tavily, tmp_path, "a")
    assert len(tavily.searched) == 3

    run(tavily, tmp_path, "a", days=0)
    assert len(tavily.searched) == 4


def test_empty_answer_is_reported_but_not_cached(tmp_path):
    tavily = FakeTavily({"a": [item("https://a.com/")], "b": []})
    report = run(tavily, tmp_path, "a", "b")
    assert any("мало страниц: 1" in warning for warning in report.warnings)
    assert any("Q2" in warning for warning in report.warnings)
    run(tavily, tmp_path, "a", "b")
    assert sorted(tavily.searched) == ["a", "b", "b"]


def test_enough_results_give_no_warnings(tmp_path):
    tavily = FakeTavily({"a": [item(f"https://a{i}.com/") for i in range(5)]})
    assert run(tavily, tmp_path, "a").warnings == []


def test_failed_query_is_retried_then_skipped(tmp_path):
    tavily = FakeTavily({"a": tavily_errors.TimeoutError(60), "b": [item("https://b.com/")]})
    report = run(tavily, tmp_path, "a", "b")
    assert tavily.searched.count("a") == 2
    assert (len(report.results), report.queries_failed) == (1, 1)
    assert "Не выполнено запросов: 1 из 2." in report.warnings


def test_total_failure_is_an_error_and_bad_key_is_not_retried(tmp_path):
    tavily = FakeTavily({"a": tavily_errors.InvalidAPIKeyError("x")})
    with pytest.raises(SearchError, match="ключ"):
        run(tavily, tmp_path, "a")
    assert tavily.searched == ["a"]


def test_requests_and_cost_are_logged(tmp_path, caplog, monkeypatch):
    monkeypatch.setattr(logging.getLogger("research"), "propagate", True)
    tavily = FakeTavily({"a": [item("https://a.com/")], "b": [item("https://b.com/")]})
    with caplog.at_level(logging.INFO, logger="research"):
        report = run(tavily, tmp_path, "a", "b")
    assert report.max_cost_usd == pytest.approx(0.016)
    assert "запросов=2 из кеша=0 с ошибкой=0 страниц=2 кредитов=2" in caplog.text


def test_saved_search_is_reused_without_the_api(tmp_path):
    plan = make_plan("a")
    report = run(FakeTavily({"a": [item("https://a.com/")]}), tmp_path / "cache", "a")
    path = save_search(plan, report, tmp_path / "searches")

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["search"]["results"][0]["published_date"] is None
    saved = load_search(path)
    assert (saved.plan, saved.search) == (plan, report)


def test_wrong_search_file_is_explained(tmp_path):
    with pytest.raises(InputError, match="открыть"):
        load_search(tmp_path / "нет.json")
    (tmp_path / "x.json").write_text("{}", encoding="utf-8")
    with pytest.raises(InputError, match="не похож"):
        load_search(tmp_path / "x.json")


def test_full_texts_are_cached_and_fetched_in_portions(tmp_path):
    urls = [f"https://a{i}.com/" for i in range(25)]
    tavily = FakeTavily({}, {url: "полный текст" for url in urls[:24]})
    engine = make_engine(tavily, tmp_path)
    assert len(engine.fetch_texts(urls)) == 24
    assert [len(portion) for portion in tavily.extracted] == [20, 5]
    assert len(engine.fetch_texts(urls)) == 24
    assert tavily.extracted[2:] == [[urls[24]]]  # only the missing one is requested again


def test_failed_texts_do_not_lose_cached_ones(tmp_path):
    make_engine(FakeTavily({}, {"https://a.com/": "текст"}), tmp_path).fetch_texts(["https://a.com/"])
    broken = FakeTavily({}, requests.ConnectionError("x"))
    texts = make_engine(broken, tmp_path).fetch_texts(["https://a.com/", "https://b.com/"])
    assert list(texts) == ["https://a.com/"]
