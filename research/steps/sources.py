"""Source processing: pages found → selected sources with full text."""

import logging

from research.errors import SearchError
from research.schemas import PageText, SearchReport, SearchResult, Source
from research.search_engine import SearchEngine
from research.text import clean_page

logger = logging.getLogger(__name__)

MAX_SOURCES = 15
MAX_PER_SITE = 2
MIN_TEXT_CHARS = 500  # anything shorter is usually a stub: "enable JavaScript", "sign in"
SEARCH_TEXT_CHARS = 10_000  # beyond this the search cuts the text without warning
MAX_TEXT_CHARS = 40_000  # protection against the cost of very long pages


def collect_sources(
    found: SearchReport, engine: SearchEngine, max_sources: int = MAX_SOURCES
) -> list[Source]:
    """Select pages, get their full text and assign numbers S1, S2...

    The search engine has already removed duplicates. Here code skips pages without text and
    limits the number of pages per site.
    """
    selected = _select(found.results, max_sources)
    if not selected:
        raise SearchError("Не нашлось страниц с доступным текстом. Попробуйте изменить тему.")
    full_texts = engine.fetch_texts([result.url for result in selected])
    return [
        _build_source(f"S{number}", result, full_texts.get(result.url))
        for number, result in enumerate(selected, 1)
    ]


def _select(results: list[SearchResult], max_sources: int) -> list[SearchResult]:
    selected: list[SearchResult] = []
    per_site: dict[str, int] = {}
    without_text = 0
    for result in results:
        if len(selected) == max_sources:
            break
        if len(clean_page(result.text or "")) < MIN_TEXT_CHARS:
            without_text += 1
        elif per_site.get(result.site, 0) < MAX_PER_SITE:
            per_site[result.site] = per_site.get(result.site, 0) + 1
            selected.append(result)
    if without_text:
        logger.warning("Пропущено страниц без текста: %d", without_text)
    return selected


def _build_source(number: str, result: SearchResult, full: PageText | None) -> Source:
    raw_text, read_at = result.text or "", result.retrieved_at
    truncated = len(raw_text) >= SEARCH_TEXT_CHARS
    # Sometimes a stub comes instead of the full text: take the longer version.
    if full and len(full.text) >= len(raw_text):
        raw_text, read_at, truncated = full.text, full.retrieved_at, False
    text = clean_page(raw_text)
    return Source(
        id=number,
        url=result.url,
        site=result.site,
        title=clean_page(result.title),
        # Quotes are checked against the same text the model will see.
        text=text[:MAX_TEXT_CHARS],
        truncated=truncated or len(text) > MAX_TEXT_CHARS,
        accessed_at=read_at,
        published_date=result.published_date,
    )
