"""Search engine: queries → a list of pages found.

Merges the results of several queries, removes duplicates, counts the cost and keeps Tavily's
answers in a cache. The network request itself is made by clients/web_search.py.
"""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from itertools import chain, zip_longest
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

from pydantic import BaseModel, TypeAdapter, ValidationError

from research.cache import JsonCache
from research.clients.web_search import MAX_URLS_PER_FETCH, WebSearchClient
from research.config import PROJECT_ROOT, Settings
from research.errors import InputError, SearchError
from research.schemas import PageText, ResearchPlan, SearchQuery, SearchReport, SearchResult
from research.text import clean_page

logger = logging.getLogger(__name__)

DATA_FOLDER = PROJECT_ROOT / "data"
RESULTS_PER_QUERY = 5
MAX_RESULTS = 30
MIN_RESULTS = 5  # with fewer pages, warn the user
PARALLEL_REQUESTS = 4

# https://docs.tavily.com/documentation/api-credits, checked on 24 December 2026. The first 1,000
# credits a month are free, this price applies only above them.
USD_PER_CREDIT = 0.008

_RESULTS = TypeAdapter(list[SearchResult])

TRACKING_PARAMETERS = ("utm_", "gclid", "fbclid", "yclid")


class SavedSearch(BaseModel):
    """Contents of a results file: they can be used without a new search."""

    plan: ResearchPlan
    search: SearchReport


class SearchEngine:
    def __init__(self, client: WebSearchClient, cache: JsonCache):
        self._client = client
        self._cache = cache

    @classmethod
    def from_settings(cls, settings: Settings) -> "SearchEngine":
        cache = JsonCache(DATA_FOLDER / "cache", settings.search_cache_days)
        return cls(WebSearchClient(settings), cache)

    @property
    def credits_used(self) -> int:
        return self._client.credits_used

    def search(
        self,
        queries: list[SearchQuery],
        per_query: int = RESULTS_PER_QUERY,
        max_results: int = MAX_RESULTS,
    ) -> SearchReport:
        """Run all queries. A failure of one does not stop the others."""
        credits_before = self.credits_used
        with ThreadPoolExecutor(max_workers=PARALLEL_REQUESTS) as pool:
            answers = list(pool.map(lambda item: self._search_one(item, per_query), queries))

        errors = [answer for answer in answers if isinstance(answer, SearchError)]
        if errors and len(errors) == len(queries):
            raise errors[0]

        found = []
        for item, answer in zip(queries, answers):
            if not isinstance(answer, SearchError):
                results, _ = answer
                found.append(
                    [r.model_copy(update={"question_ids": [item.question_id]}) for r in results]
                )
        results = _merge(found)[:max_results]

        from_cache = sum(1 for a in answers if not isinstance(a, SearchError) and a[1])
        credits = self.credits_used - credits_before
        report = SearchReport(
            searched_at=datetime.now(timezone.utc),
            results=results,
            queries_total=len(queries),
            queries_from_cache=from_cache,
            queries_failed=len(errors),
            credits_used=credits,
            max_cost_usd=credits * USD_PER_CREDIT,
            warnings=_find_gaps(queries, results, len(errors)),
        )
        logger.info(
            "Поиск: запросов=%d из кеша=%d с ошибкой=%d страниц=%d кредитов=%d "
            "(до $%.3f сверх бесплатного лимита)",
            len(queries), from_cache, len(errors), len(results), credits, report.max_cost_usd,
        )
        for warning in report.warnings:
            logger.warning("Поиск: %s", warning)
        return report

    def fetch_texts(self, urls: list[str]) -> dict[str, PageText]:
        """Get full texts. Pages that could not be read are missing from the answer."""
        texts = {}
        for url in urls:
            if cached := self._cache.get(f"page|{url}"):
                try:
                    texts[url] = PageText.model_validate(cached)
                except ValidationError:
                    logger.warning("Повреждённая страница в кеше: запрашиваем заново")

        missing = [url for url in urls if url not in texts]
        for start in range(0, len(missing), MAX_URLS_PER_FETCH):
            try:
                fetched = self._client.fetch_texts(missing[start : start + MAX_URLS_PER_FETCH])
            except SearchError as error:
                # Better to work with the beginning of pages than to lose a search already paid for.
                logger.warning("Полные тексты не получены: %s", error)
                break
            for url, page in fetched.items():
                self._cache.set(f"page|{url}", page.model_dump(mode="json"))
                texts[url] = page
        return texts

    def _search_one(
        self, item: SearchQuery, per_query: int
    ) -> tuple[list[SearchResult], bool] | SearchError:
        """Results and a "from cache" flag, or an error."""
        words = " ".join(item.query.casefold().split())
        key = f"search|{per_query}|{','.join(sorted(item.domains))}|{words}"
        if cached := self._cache.get(key):
            try:
                return _RESULTS.validate_python(cached), True
            except ValidationError:
                logger.warning("Повреждённый поиск в кеше: запрашиваем заново")
        try:
            results = self._client.search(item.query, per_query, item.domains)
        except SearchError as error:
            logger.warning("Поисковый запрос не выполнен: %s", error)
            return error
        # An empty answer is not saved: it may be a temporary failure.
        if results:
            self._cache.set(key, [result.model_dump(mode="json") for result in results])
        return results, False


def save_search(plan: ResearchPlan, report: SearchReport, folder: Path | None = None) -> Path:
    """Save the plan and the search results as JSON."""
    folder = folder or DATA_FOLDER / "searches"
    folder.mkdir(parents=True, exist_ok=True)
    # Microseconds in the name: two searches in one second will not overwrite each other.
    path = folder / f"{datetime.now():%Y-%m-%d_%H-%M-%S-%f}.json"
    data = SavedSearch(plan=plan, search=report).model_dump(mode="json")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_search(path: Path) -> SavedSearch:
    """Read a saved search. No API calls are made."""
    try:
        return SavedSearch.model_validate_json(Path(path).read_text(encoding="utf-8"))
    except OSError as error:
        raise InputError(f"Не удалось открыть файл поиска: {path}") from error
    except ValueError as error:  # both a foreign format and unreadable characters
        raise InputError(f"Файл не похож на сохранённый поиск: {path}") from error


def _merge(found: list[list[SearchResult]]) -> list[SearchResult]:
    """Merge search results without duplicates.

    Order: the first results of all queries, then the second ones, and so on. Otherwise the first
    queries would take all the places and the last questions would be left without sources.
    """
    unique: dict[str, SearchResult] = {}
    url_by_text: dict[str, str] = {}
    for result in chain.from_iterable(zip_longest(*found)):
        if result is None:
            continue
        key = _url_key(result.url)
        text = clean_page(result.text or "")
        if len(text) >= 500:
            # The same text on different sites is a reprint, not a second source.
            key = url_by_text.setdefault(text, key)
        if key in unique:
            same = unique[key]
            same.question_ids = sorted({*same.question_ids, *result.question_ids})
        else:
            unique[key] = result
    return list(unique.values())


def _url_key(url: str) -> str:
    """Address without tracking tags and anchor: shows that the page is the same."""
    parts = urlsplit(url)
    query = [
        (name, value)
        for name, value in parse_qsl(parts.query)
        if not name.lower().startswith(TRACKING_PARAMETERS)
    ]
    host = (parts.hostname or "").removeprefix("www.")
    return f"{host}{parts.path.rstrip('/')}?{urlencode(query)}"


def _find_gaps(queries: list[SearchQuery], results: list[SearchResult], failed: int) -> list[str]:
    """Explain what is missing from the results."""
    warnings = []
    if failed:
        warnings.append(f"Не выполнено запросов: {failed} из {len(queries)}.")
    if len(results) < MIN_RESULTS:
        warnings.append(f"Найдено мало страниц: {len(results)}. Выводы будут ненадёжными.")
    covered = {number for result in results for number in result.question_ids}
    empty = [n for n in dict.fromkeys(q.question_id for q in queries) if n not in covered]
    if empty:
        warnings.append(f"Нет результатов для вопросов: {', '.join(empty)}.")
    return warnings
