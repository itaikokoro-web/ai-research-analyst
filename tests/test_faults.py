"""Failures of the outside world: network, strange answers, damaged files.

The real Anthropic and Tavily libraries run, only the network is replaced. Any failure must
end with a ResearchError that has a text for the user, or with one page skipped.
"""

import json

import httpx2
import pytest
import requests
from tavily import TavilyClient

from research import storage
from research.clients.web_search import WebSearchClient
from research.config import Settings
from research.errors import InputError, LLMError, ResearchError, SearchError
from research.pipeline import run_research
from research.search_engine import load_search
from scripts.build_example import build_example
from tests.helpers import FakeLLM, FakeTavily, item, make_engine, make_plan
from tests.test_clients import ask, claude_reply, make_llm


class Network(requests.adapters.BaseAdapter):
    """Instead of the internet: a function of the request address answers."""

    def __init__(self, answer):
        super().__init__()
        self.answer = answer
        self.count = 0

    def send(self, request, **options):
        self.count += 1
        answer = self.answer(request)
        if isinstance(answer, Exception):
            raise answer
        response = requests.Response()
        response.status_code, body = answer
        response._content = body.encode()
        response.request, response.url = request, request.url
        return response

    def close(self):
        pass


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr("research.clients.web_search.RETRY_DELAY_SECONDS", 0)


def tavily(answer):
    session = requests.Session()
    network = Network(answer)
    session.mount("https://", network)
    client = TavilyClient(api_key="test", session=session)
    return WebSearchClient(Settings(), client=client), network


def reply(*results, **fields):
    return 200, json.dumps({"results": list(results), "usage": {"credits": 1}} | fields)


# --- Tavily ---

@pytest.mark.parametrize("answer", [
    (401, "{}"), (403, "{}"), (429, "{}"), (432, "{}"), (400, "{}"), (404, "нет"),
    (500, "<html>"), (503, ""),
    (200, "<html>не JSON</html>"), (200, ""), (200, "[]"), (200, "null"),
    (200, '{"results": null}'), (200, '{"results": "строка"}'), (200, '{"results": [null]}'),
    requests.ConnectionError(), requests.ReadTimeout(), requests.exceptions.SSLError(),
])
def test_broken_search_answer_never_crashes(answer):
    client, _ = tavily(lambda request: answer)
    try:
        assert client.search("запрос") == []
    except SearchError as error:
        assert str(error)
    try:
        assert client.fetch_texts(["https://a.com"]) == {}
    except SearchError as error:
        assert str(error)


@pytest.mark.parametrize("bad", [
    {"url": None}, {"url": ""}, {"url": "javascript:alert(1)"}, {"url": "http://[broken"},
    {"url": "https://"}, {"title": "нет адреса"}, {"url": 5},
])
def test_one_bad_address_does_not_lose_the_others(bad):
    good = {"url": "https://a.com/1", "title": None, "content": None, "raw_content": None,
            "published_date": "когда-то"}
    client, _ = tavily(lambda request: reply(bad, good))
    results = client.search("запрос")
    assert [(r.url, r.title, r.text) for r in results] == [("https://a.com/1", "https://a.com/1", None)]


def test_credits_survive_a_strange_usage_block():
    client, _ = tavily(lambda request: reply(usage={"credits": None}))
    assert client.search("запрос") == []
    assert client.credits_used == 0


def test_all_pages_unavailable_is_explained(tmp_path):
    tavily_api = FakeTavily({"a": [item("https://a.com", "мало")], "b": requests.ConnectionError()})
    engine = make_engine(tavily_api, tmp_path)
    with pytest.raises(SearchError, match="доступным текстом"):
        run_research(make_plan("a", "b"), Settings(), FakeLLM(None), engine)


# --- Claude ---

def body(**changes):
    message = json.loads(claude_reply('{"value": 1}').content)
    return httpx2.Response(200, json=message | changes)


@pytest.mark.parametrize("response", [
    body(content=[]),
    body(content=[{"type": "text", "text": ""}]),
    body(content=[{"type": "text", "text": '{"value": 1'}]),
    body(content=[{"type": "text", "text": '{"value": "много"}'}]),
    body(content=[{"type": "text", "text": "```json\n{}\n```"}]),
    body(stop_reason="refusal"), body(stop_reason="max_tokens"), body(stop_reason="новая причина"),
    body(stop_reason="schema_enforcement_failed"),
    httpx2.Response(200, text="<html>шлюз</html>", headers={"content-type": "text/html"}),
    httpx2.Response(200, text="{обрыв", headers={"content-type": "application/json"}),
    httpx2.Response(400, json={"error": {"type": "invalid_request_error",
                                         "message": "Your credit balance is too low"}}),
    httpx2.Response(401, json={}), httpx2.Response(403, json={}), httpx2.Response(404, text=""),
    httpx2.Response(413, text="большой"), httpx2.Response(429, json={}),
    httpx2.Response(500, text="<html>"), httpx2.Response(529, json={}),
])
def test_broken_claude_answer_never_crashes(response):
    with pytest.raises(LLMError) as caught:
        ask(make_llm(lambda request: response))
    assert str(caught.value)


def test_empty_balance_is_explained_in_plain_words():
    answer = httpx2.Response(400, json={"error": {
        "type": "invalid_request_error", "message": "Your credit balance is too low to access"}})
    with pytest.raises(LLMError, match="закончились деньги"):
        ask(make_llm(lambda request: answer))


@pytest.mark.parametrize("error", [
    httpx2.ReadTimeout("t"), httpx2.ConnectError("c"), httpx2.RemoteProtocolError("p"),
])
def test_lost_connection_to_claude_is_explained(error):
    def fail(request):
        raise error

    with pytest.raises(LLMError, match="связи"):
        ask(make_llm(fail))


# --- Files ---

@pytest.mark.parametrize("content", [b"", b"{", b"[]", b"null", b"\xff\xfe\x00", b'{"plan": 1}'])
def test_damaged_files_are_explained(monkeypatch, tmp_path, content):
    monkeypatch.setattr(storage, "REPORTS_FOLDER", tmp_path)
    path = tmp_path / "2026-01-01.json"
    path.write_bytes(content)
    with pytest.raises(InputError):
        storage.load_report("2026-01-01")
    with pytest.raises(InputError):
        storage.load_run(path)
    with pytest.raises(InputError):
        load_search(path)


def test_damaged_cache_is_asked_again(tmp_path):
    api = FakeTavily({"a": [item("https://a.com")]})
    engine = make_engine(api, tmp_path)
    queries = make_plan("a").search_queries
    engine.search(queries)
    for path in tmp_path.glob("*.json"):
        entry = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(entry | {"data": [{"url": 1}]}), encoding="utf-8")
    assert len(engine.search(queries).results) == 1


def test_disk_failure_is_explained(monkeypatch, tmp_path):
    busy = tmp_path / "файл"
    busy.write_text("не папка", encoding="utf-8")
    monkeypatch.setattr(storage, "REPORTS_FOLDER", busy)
    with pytest.raises(ResearchError):
        storage.save_report(build_example())
