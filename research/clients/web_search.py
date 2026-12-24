"""Web search: the only place where Tavily is called."""

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import requests
from tavily import TavilyClient
from tavily import errors as tavily_errors

from research.config import Settings
from research.errors import ConfigError, SearchError
from research.schemas import PageText, SearchResult

logger = logging.getLogger(__name__)

MAX_URLS_PER_FETCH = 20  # Tavily's limit
RETRY_DELAY_SECONDS = 1


class WebSearchClient:
    def __init__(self, settings: Settings, client: TavilyClient | None = None):
        # Tests need the client parameter: they pass a stub instead of the network.
        if client is None:
            if not settings.tavily_api_key:
                raise ConfigError("Не задан TAVILY_API_KEY. Добавьте его в файл .env.")
            client = TavilyClient(api_key=settings.tavily_api_key)
        self._client = client
        self.credits_used = 0
        self._lock = threading.Lock()  # requests run in parallel, the counter is shared

    def search(
        self, query: str, max_results: int = 5, domains: list[str] | None = None
    ) -> list[SearchResult]:
        """Find pages for a query, if needed only on the `domains` sites.

        A basic search costs 1 Tavily credit.

        The page text here is incomplete: Tavily returns roughly the first 10,000 characters.
        """
        response = self._call(
            self._client.search,
            query,
            search_depth="basic",
            max_results=max_results,
            include_domains=domains or None,
            include_raw_content="markdown",
            include_published_date=True,  # beta feature: the date is not always there
        )
        now = datetime.now(timezone.utc)
        found = (_read_result(item, now) for item in response["results"])
        results = [result for result in found if result]
        logger.info("Tavily: найдено страниц: %d", len(results))
        return results

    def fetch_texts(self, urls: list[str]) -> dict[str, PageText]:
        """Get the full text of pages (up to MAX_URLS_PER_FETCH addresses). 1 credit per 5 pages.

        Pages that could not be read are missing from the answer.
        """
        response = self._call(
            self._client.extract, urls, extract_depth="basic", format="markdown"
        )
        now = datetime.now(timezone.utc)
        texts = {
            item["url"]: PageText(text=item["raw_content"], retrieved_at=now)
            for item in response["results"]
            if isinstance(item.get("url"), str) and isinstance(item.get("raw_content"), str)
            and item["raw_content"]
        }
        logger.info("Tavily: получено полных текстов: %d из %d", len(texts), len(urls))
        return texts

    def _call(self, method: Callable[..., dict], *args, **options) -> dict:
        """Make a request, count the credits and turn errors into clear messages."""
        try:
            response = _with_retry(lambda: method(*args, include_usage=True, **options))
        except tavily_errors.InvalidAPIKeyError as error:
            raise SearchError("Tavily отклонил ключ. Проверьте TAVILY_API_KEY.") from error
        except (tavily_errors.UsageLimitExceededError, tavily_errors.ForbiddenError) as error:
            logger.error("Tavily отказал: %s", error)
            raise SearchError(
                "Tavily отказал в запросе: вероятно, исчерпан лимит. Проверьте кредиты."
            ) from error
        except tavily_errors.BadRequestError as error:
            logger.error("Tavily не принял запрос: %s", error)
            raise SearchError("Tavily не принял запрос.") from error
        # Tavily has its own timeout class; other network failures come from requests.
        except (tavily_errors.TimeoutError, requests.RequestException) as error:
            logger.error("Сбой связи с Tavily: %s", type(error).__name__)
            raise SearchError("Tavily недоступен. Проверьте интернет и повторите.") from error
        except (AttributeError, TypeError, ValueError):
            # The library itself fails if something other than a dictionary arrives.
            response = None

        # The answer comes from outside: check its shape before relying on it.
        results = response.get("results") if isinstance(response, dict) else None
        if not isinstance(results, list):
            logger.error("Tavily вернул данные в неожиданном формате")
            raise SearchError("Tavily вернул данные в неожиданном формате. Повторите позже.")
        usage = response.get("usage")
        credits = usage.get("credits") if isinstance(usage, dict) else None
        with self._lock:
            self.credits_used += credits if isinstance(credits, (int, float)) else 0
        return {"results": [item for item in results if isinstance(item, dict)]}


def _with_retry(send: Callable[[], dict]) -> dict:
    """Retry once after a temporary failure. A wrong key or a limit is not retried."""
    try:
        return send()
    except (tavily_errors.TimeoutError, requests.RequestException) as error:
        logger.info("Tavily: временный сбой, повтор: %s", type(error).__name__)
        time.sleep(RETRY_DELAY_SECONDS)
        return send()


def _read_result(item: dict, now: datetime) -> SearchResult | None:
    """One search result. None if the record is broken: the others are not lost because of it."""
    try:
        parts = urlsplit(item.get("url"))
        # Links such as javascript: and addresses without a site must not be shown.
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return None
        return SearchResult(
            url=item["url"],
            site=parts.hostname.removeprefix("www."),
            retrieved_at=now,
            title=item.get("title") or item["url"],
            snippet=item.get("content") or "",
            text=item.get("raw_content"),
            published_date=_iso_date(item.get("published_date")),
        )
    except (ValueError, TypeError, AttributeError):
        logger.warning("Tavily: испорченная запись в выдаче пропущена")
        return None


def _iso_date(value: str | None) -> str | None:
    """"Fri, 27 Nov 2026 08:54:05 GMT" → "2026-11-27". Other formats are left alone."""
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except ValueError:
        return value
