"""Search Engine: поисковые запросы → список найденных страниц.

Объединяет результаты нескольких запросов, убирает дубли, считает расходы и хранит
ответы Tavily в кеше. Сам запрос в сеть выполняет clients/web_search.py.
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
MIN_RESULTS = 5  # если страниц меньше, предупреждаем пользователя
PARALLEL_REQUESTS = 4

# https://docs.tavily.com/documentation/api-credits, проверено 24.12.2026.
# Первые 1000 кредитов в месяц бесплатны, эта цена действует только сверх них.
USD_PER_CREDIT = 0.008

_RESULTS = TypeAdapter(list[SearchResult])

TRACKING_PARAMETERS = ("utm_", "gclid", "fbclid", "yclid")


class SavedSearch(BaseModel):
    """Содержимое файла с результатами: их можно использовать без нового поиска."""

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
        """Выполнить все запросы. Сбой одного не останавливает остальные."""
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
        """Получить полные тексты. Страниц, которые прочитать не удалось, в ответе нет."""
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
                # Лучше работать с началом страниц, чем потерять оплаченный поиск.
                logger.warning("Полные тексты не получены: %s", error)
                break
            for url, page in fetched.items():
                self._cache.set(f"page|{url}", page.model_dump(mode="json"))
                texts[url] = page
        return texts

    def _search_one(
        self, item: SearchQuery, per_query: int
    ) -> tuple[list[SearchResult], bool] | SearchError:
        """Результаты и признак «взято из кеша» либо ошибка."""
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
        # Пустой ответ не сохраняем: возможно, это временный сбой.
        if results:
            self._cache.set(key, [result.model_dump(mode="json") for result in results])
        return results, False


def save_search(plan: ResearchPlan, report: SearchReport, folder: Path | None = None) -> Path:
    """Сохранить план и результаты поиска в JSON."""
    folder = folder or DATA_FOLDER / "searches"
    folder.mkdir(parents=True, exist_ok=True)
    # Микросекунды в имени: два поиска в одну секунду не перезапишут друг друга.
    path = folder / f"{datetime.now():%Y-%m-%d_%H-%M-%S-%f}.json"
    data = SavedSearch(plan=plan, search=report).model_dump(mode="json")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_search(path: Path) -> SavedSearch:
    """Прочитать сохранённый поиск. Обращений к API не будет."""
    try:
        return SavedSearch.model_validate_json(Path(path).read_text(encoding="utf-8"))
    except OSError as error:
        raise InputError(f"Не удалось открыть файл поиска: {path}") from error
    except ValueError as error:  # и чужой формат, и нечитаемые символы
        raise InputError(f"Файл не похож на сохранённый поиск: {path}") from error


def _merge(found: list[list[SearchResult]]) -> list[SearchResult]:
    """Объединить выдачи без дублей.

    Порядок: первые результаты всех запросов, затем вторые и так далее. Иначе места
    заняли бы первые запросы, а последние вопросы остались без источников.
    """
    unique: dict[str, SearchResult] = {}
    url_by_text: dict[str, str] = {}
    for result in chain.from_iterable(zip_longest(*found)):
        if result is None:
            continue
        key = _url_key(result.url)
        text = clean_page(result.text or "")
        if len(text) >= 500:
            # Одинаковый текст на разных сайтах — перепечатка, а не второй источник.
            key = url_by_text.setdefault(text, key)
        if key in unique:
            same = unique[key]
            same.question_ids = sorted({*same.question_ids, *result.question_ids})
        else:
            unique[key] = result
    return list(unique.values())


def _url_key(url: str) -> str:
    """Адрес без рекламных меток и якоря: по нему видно, что страница та же."""
    parts = urlsplit(url)
    query = [
        (name, value)
        for name, value in parse_qsl(parts.query)
        if not name.lower().startswith(TRACKING_PARAMETERS)
    ]
    host = (parts.hostname or "").removeprefix("www.")
    return f"{host}{parts.path.rstrip('/')}?{urlencode(query)}"


def _find_gaps(queries: list[SearchQuery], results: list[SearchResult], failed: int) -> list[str]:
    """Объяснить, чего не хватает в результатах."""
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
