"""Claude and Tavily clients. The network is replaced with stubs: the tests are free."""

import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
import requests
from pydantic import BaseModel
from tavily import errors as tavily_errors

from research.clients.llm import LLMClient, calculate_cost
from research.clients.web_search import WebSearchClient
from research.config import Settings
from research.errors import BudgetExceededError, ConfigError, LLMError, SearchError


class Answer(BaseModel):
    value: int


def make_llm(handler, max_cost_usd=0.50):
    """The real SDK, but the handler function answers instead of the internet."""
    sdk = anthropic.Anthropic(
        api_key="test",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    return LLMClient(Settings(max_cost_usd=max_cost_usd), client=sdk)


def claude_reply(text, stop_reason="end_turn"):
    return httpx2.Response(
        200,
        json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-5-6",
            "content": [
                {"type": "thinking", "thinking": "", "signature": "x"},
                {"type": "text", "text": text},
            ],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 1000, "output_tokens": 100},
        },
    )


def ask(llm):
    return llm.ask(
        step="test", model="claude-sonnet-5-6", system="s", prompt="p", output_type=Answer
    )


def test_answer_is_parsed_and_cost_recorded():
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return claude_reply('{"value": 7}')

    llm = make_llm(handler)
    assert ask(llm).value == 7
    assert sent["output_config"]["format"]["schema"]["required"] == ["value"]
    assert llm.total_cost_usd == pytest.approx(0.003)


@pytest.mark.parametrize(
    "text, stop_reason",
    [('{"val', "max_tokens"), ("", "refusal"), ('{"value": "abc"}', "end_turn")],
)
def test_unusable_answer_is_an_error_but_still_paid(text, stop_reason):
    llm = make_llm(lambda request: claude_reply(text, stop_reason))
    with pytest.raises(LLMError):
        ask(llm)
    assert llm.total_cost_usd > 0


def test_bad_format_is_retried_once():
    replies = [claude_reply('{"value": "abc"}'), claude_reply('{"value": 7}')]
    llm = make_llm(lambda request: replies.pop(0))
    assert ask(llm).value == 7
    assert len(llm.calls) == 2  # both attempts are paid for

    llm = make_llm(lambda request: claude_reply("", "schema_enforcement_failed"))
    with pytest.raises(LLMError):
        ask(llm)
    assert len(llm.calls) == 2

    llm = make_llm(lambda request: claude_reply("", "refusal"))
    with pytest.raises(LLMError):
        ask(llm)
    assert len(llm.calls) == 1  # a refusal is not retried


def test_budget_stops_the_next_call():
    llm = make_llm(lambda request: claude_reply('{"value": 7}'), max_cost_usd=0.001)
    ask(llm)
    with pytest.raises(BudgetExceededError):
        ask(llm)
    assert len(llm.calls) == 1


@pytest.mark.parametrize("status, expected", [(401, "ключ"), (429, "лимит"), (500, "500")])
def test_claude_http_errors_are_explained(status, expected):
    body = {"type": "error", "error": {"type": "api_error", "message": "boom"}}
    llm = make_llm(lambda request: httpx2.Response(status, json=body))
    with pytest.raises(LLMError, match=expected):
        ask(llm)


def test_claude_connection_error_is_explained():
    def handler(request):
        raise httpx2.ConnectError("no network")

    with pytest.raises(LLMError, match="связи"):
        ask(make_llm(handler))


def test_long_haiku_prompt_costs_more():
    assert calculate_cost("claude-haiku-5-5", 100_000, 0) == pytest.approx(0.01)
    assert calculate_cost("claude-haiku-5-5", 200_000, 0) == pytest.approx(0.10)


def test_clients_require_keys():
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        LLMClient(Settings())
    with pytest.raises(ConfigError, match="TAVILY_API_KEY"):
        WebSearchClient(Settings())


def test_search_results_keep_unknown_dates_and_missing_text():
    response = {
        "results": [
            {
                "url": "https://example.com/a",
                "title": "A",
                "content": "кратко",
                "raw_content": "полный текст",
                "published_date": "Fri, 02 Jan 2026 08:54:05 GMT",
            },
            {"url": "https://example.com/b", "content": "кратко", "raw_content": None},
            {"title": "без адреса"},
        ],
        "usage": {"credits": 1},
    }
    fake = SimpleNamespace(search=lambda query, **options: response)
    client = WebSearchClient(Settings(), client=fake)
    first, second = client.search("тема")
    assert client.credits_used == 1
    assert (first.text, first.published_date) == ("полный текст", "2026-01-02")
    assert (second.title, second.text, second.published_date) == (second.url, None, None)


def test_unreadable_pages_are_absent_from_full_texts():
    response = {"results": [{"url": "a", "raw_content": "текст"}, {"url": "b", "raw_content": ""}],
                "failed_results": [{"url": "c"}], "usage": {"credits": 1}}
    fake = SimpleNamespace(extract=lambda urls, **options: response)
    client = WebSearchClient(Settings(), client=fake)
    assert client.fetch_texts(["a", "b", "c"]) .keys() == {"a"}


@pytest.mark.parametrize(
    "error, expected",
    [
        (tavily_errors.InvalidAPIKeyError("x"), "ключ"),
        (tavily_errors.UsageLimitExceededError("x"), "лимит"),
        (tavily_errors.TimeoutError(60), "недоступен"),
        (requests.ConnectionError("x"), "недоступен"),
    ],
)
def test_search_errors_are_explained(error, expected):
    def search(query, **options):
        raise error

    fake = SimpleNamespace(search=search)
    with pytest.raises(SearchError, match=expected):
        WebSearchClient(Settings(), client=fake).search("тема")
