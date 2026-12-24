"""Оценка качества источников: признаки находит модель, уровень считает код."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from pydantic import BaseModel

from research.clients.llm import LLMClient
from research.errors import LLMError
from research.prompts import load_prompt
from research.schemas import (
    Relevance,
    Reliability,
    Reputation,
    ResearchPlan,
    Source,
    SourceQuality,
    SourceType,
)
from research.text import contains_quote, isolate_page, normalize

logger = logging.getLogger(__name__)

PARALLEL_REQUESTS = 5
FRESH_YEARS = 3
# Автор и методика обычно в начале или в конце, поэтому середину длинных страниц не читаем.
HEAD_CHARS, TAIL_CHARS = 12_000, 3_000


class QualityDraft(BaseModel):
    source_type: SourceType
    is_primary: bool
    publisher: str | None
    publisher_reputation: Reputation
    author: str | None
    evidence_quote: str | None
    commercial_interest: bool
    relevance: Relevance


def assess_sources(
    sources: list[Source], plan: ResearchPlan, llm: LLMClient, model: str
) -> list[Source]:
    """Добавить каждому источнику признаки качества и уровень надёжности.

    Если оценить страницу не удалось, уровень остаётся None: «не оценено» честнее,
    чем уровень наугад.
    """
    system = load_prompt("assess")

    def assess(source: Source) -> Source:
        try:
            draft = llm.ask(
                step="assess",
                model=model,
                system=system,
                prompt=_build_prompt(source, plan),
                output_type=QualityDraft,
            )
        except LLMError as error:
            logger.warning("Источник %s не оценён: %s", source.id, error)
            return source
        quality = _verify(draft, source)
        level, reason = rate(quality, source.published_date)
        return source.model_copy(
            update={"quality": quality, "reliability": level, "reliability_reason": reason}
        )

    with ThreadPoolExecutor(max_workers=PARALLEL_REQUESTS) as pool:
        return list(pool.map(assess, sources))


def _build_prompt(source: Source, plan: ResearchPlan) -> str:
    text = source.text
    if len(text) > HEAD_CHARS + TAIL_CHARS:
        text = f"{text[:HEAD_CHARS]}\n[середина страницы пропущена]\n{text[-TAIL_CHARS:]}"
    questions = "\n".join(f"- {question.text}" for question in plan.research_questions)
    return (
        f"Тема: {plan.research_topic}\n"
        f"География: {plan.scope.geography}\nПериод: {plan.scope.time_period}\n\n"
        f"Вопросы:\n{questions}\n\nАдрес страницы: {source.url}\n\n"
        f"{isolate_page(source.title, text)}"
    )


def _verify(draft: QualityDraft, source: Source) -> SourceQuality:
    """Оставить автора, издателя и доказательство, только если они есть на странице."""
    page = normalize(f"{source.title}\n{source.text}")

    def confirmed(value: str | None) -> str | None:
        return value if value and contains_quote(page, value) else None

    return SourceQuality(
        **draft.model_dump(exclude={"publisher", "author", "evidence_quote"}),
        publisher=confirmed(draft.publisher),
        author=confirmed(draft.author),
        evidence_quote=confirmed(draft.evidence_quote),
    )


def rate(quality: SourceQuality, published_date: str | None) -> tuple[Reliability, str]:
    """Уровень надёжности и его объяснение по открытым правилам.

    Известный издатель — лишь один из признаков: сам по себе он не даёт даже
    среднего уровня.
    """
    fresh = _is_fresh(published_date)
    recognized = quality.publisher_reputation == "recognized"
    evidence = quality.evidence_quote is not None

    signs = [
        (quality.is_primary, "первичный источник", "пересказывает чужие данные"),
        (recognized, "известный издатель", "издатель малоизвестен"),
        (quality.author is not None, "указан автор", "автор не указан"),
        (fresh is True, "свежая публикация",
         "дата неизвестна" if fresh is None else f"старше {FRESH_YEARS} лет"),
        (evidence, "видно, чем подтверждены данные", "не видно, чем подтверждены данные"),
    ]
    good = [text for ok, text, _ in signs if ok]
    bad = [text for ok, _, text in signs if not ok]
    if quality.commercial_interest:
        bad.append("коммерческая заинтересованность")
    if quality.publisher_reputation == "questionable":
        bad.append("признаки ненадёжности")
    if quality.relevance == "partial":
        bad.append("отвечает на вопросы лишь частично")
    if quality.relevance == "none":
        bad.append("не относится к теме")

    named_or_fresh = quality.author is not None or fresh is True
    # Собственные данные ведомства или научная работа весомее собственных данных компании.
    institutional = quality.is_primary and quality.source_type in ("official", "academic")
    supporting = sum(
        [quality.is_primary, institutional, recognized, quality.author is not None, fresh is True]
    )
    # Продавец пересказывает чужие данные: выбирает то, что помогает продать.
    biased_retelling = quality.commercial_interest and not (quality.is_primary or recognized)
    if quality.relevance == "none" or quality.publisher_reputation == "questionable":
        level = "low"
    elif not evidence or supporting < 2 or biased_retelling:
        level = "low"
    elif (
        quality.is_primary
        and recognized
        and named_or_fresh
        and quality.relevance == "high"
        and not quality.commercial_interest
    ):
        level = "high"
    else:
        level = "medium"
    reason = "; ".join(
        part for part in (
            f"за: {', '.join(good)}" if good else "",
            f"против: {', '.join(bad)}" if bad else "",
        ) if part
    )
    return level, reason


def _is_fresh(published_date: str | None) -> bool | None:
    """None, если дата неизвестна или записана непонятно."""
    try:
        published = date.fromisoformat((published_date or "")[:10])
    except ValueError:
        return None
    return (date.today() - published).days <= FRESH_YEARS * 365
