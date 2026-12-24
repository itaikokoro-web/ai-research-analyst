"""Shared test helpers: a plan, a fake Tavily and a fake model."""

from datetime import datetime, timezone

from research.cache import JsonCache
from research.clients.web_search import WebSearchClient
from research.config import Settings
from research.schemas import ResearchPlan, Source
from research.search_engine import SearchEngine


def make_plan(*queries):
    numbers = range(1, len(queries) + 1)
    return ResearchPlan(
        research_topic="Тема",
        scope={"geography": "ЕС", "time_period": "2026", "industry": "IT"},
        research_questions=[
            {"id": f"Q{i}", "direction": "Спрос", "text": f"Вопрос {i}"} for i in numbers
        ],
        search_queries=[{"question_id": f"Q{i}", "query": q} for i, q in zip(numbers, queries)],
        preferred_source_types=["статистика"],
        key_metrics=[{"hypothesis": "Рынок растёт", "metric": "объём, евро"}],
        potential_biases=["реклама"],
    )


def make_source(number="S1", text="Текст страницы", **fields):
    values = dict(url=f"https://{number}.com/", site=f"{number}.com", title="Заголовок",
                  accessed_at=datetime.now(timezone.utc))
    return Source(id=number, text=text, **(values | fields))


def item(url, text=None, **fields):
    """One page in the form Tavily returns it."""
    # The text depends on the address so that pages do not count as reprints.
    values = {"url": url, "title": "t", "content": "кратко", "raw_content": text or f"{url} " * 100}
    return values | fields


class FakeTavily:
    """Mock API answers: a dictionary "query → pages or error". Counts the calls."""

    def __init__(self, answers, full_texts=None):
        self.answers = answers
        self.full_texts = full_texts or {}
        self.searched = []
        self.extracted = []
        self.domains = {}  # query → sites the search is limited to

    def search(self, query, **options):
        self.searched.append(query)
        self.domains[query] = options.get("include_domains")
        answer = self.answers[query]
        if isinstance(answer, Exception):
            raise answer
        return {"results": answer[: options["max_results"]], "usage": {"credits": 1}}

    def extract(self, urls, **options):
        self.extracted.append(list(urls))
        if isinstance(self.full_texts, Exception):
            raise self.full_texts
        found = [
            {"url": url, "raw_content": self.full_texts[url]}
            for url in urls if url in self.full_texts
        ]
        return {"results": found, "usage": {"credits": 1}}


def make_engine(tavily, folder, days=7):
    return SearchEngine(WebSearchClient(Settings(), client=tavily), JsonCache(folder, days))


class FakeLLM:
    """A function answers instead of the model; it receives the request parameters."""

    def __init__(self, answer):
        self.answer = answer

    def ask(self, **request):
        return self.answer(request)
