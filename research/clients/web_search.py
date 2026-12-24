"""Поиск информации: единственное место, где вызывается Tavily."""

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

MAX_URLS_PER_FETCH = 20  # ограничение Tavily
RETRY_DELAY_SECONDS = 1


class WebSearchClient:
    def __init__(self, settings: Settings, client: TavilyClient | None = None):
        # Параметр client нужен тестам: они подставляют заглушку вместо сети.
        if client is None:
            if not settings.tavily_api_key:
                raise ConfigError("Не задан TAVILY_API_KEY. Добавьте его в файл .env.")
            client = TavilyClient(api_key=settings.tavily_api_key)
        self._client = client
        self.credits_used = 0
        self._lock = threading.Lock()  # запросы идут параллельно, счётчик общий

    def search(
        self, query: str, max_results: int = 5, domains: list[str] | None = None
    ) -> list[SearchResult]:
        """Найти страницы по запросу, при необходимости только на сайтах `domains`.

        Базовый поиск стоит 1 кредит Tavily.

        Текст страниц здесь неполный: Tavily отдаёт примерно первые 10 тыс. символов.
        """
        response = self._call(
            self._client.search,
            query,
            search_depth="basic",
            max_results=max_results,
            include_domains=domains or None,
            include_raw_content="markdown",
            include_published_date=True,  # бета-функция: дата есть не всегда
        )
        now = datetime.now(timezone.utc)
        found = (_read_result(item, now) for item in response["results"])
        results = [result for result in found if result]
        logger.info("Tavily: найдено страниц: %d", len(results))
        return results

    def fetch_texts(self, urls: list[str]) -> dict[str, PageText]:
        """Получить полные тексты страниц (до MAX_URLS_PER_FETCH адресов). 1 кредит за 5 страниц.

        Страниц, которые не удалось прочитать, в ответе не будет.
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
        """Выполнить запрос, учесть кредиты и перевести ошибки в понятные сообщения."""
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
        # У Tavily свой класс таймаута; прочие сетевые сбои приходят из requests.
        except (tavily_errors.TimeoutError, requests.RequestException) as error:
            logger.error("Сбой связи с Tavily: %s", type(error).__name__)
            raise SearchError("Tavily недоступен. Проверьте интернет и повторите.") from error
        except (AttributeError, TypeError, ValueError):
            # Библиотека сама спотыкается, если вместо словаря пришло что-то другое.
            response = None

        # Ответ пришёл из внешнего мира: форму проверяем до того, как на неё полагаться.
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
    """Повторить один раз при временном сбое. Неверный ключ и лимит не повторяем."""
    try:
        return send()
    except (tavily_errors.TimeoutError, requests.RequestException) as error:
        logger.info("Tavily: временный сбой, повтор: %s", type(error).__name__)
        time.sleep(RETRY_DELAY_SECONDS)
        return send()


def _read_result(item: dict, now: datetime) -> SearchResult | None:
    """Одна страница выдачи. None, если запись испорчена: остальные из-за неё не теряем."""
    try:
        parts = urlsplit(item.get("url"))
        # Ссылки вида javascript: и адреса без сайта показывать нельзя.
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
    """«Fri, 27 Nov 2026 08:54:05 GMT» → «2026-11-27». Другой формат не меняем."""
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except ValueError:
        return value
