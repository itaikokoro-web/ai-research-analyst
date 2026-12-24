"""Check a quote together with the text around it.

A verbatim quote proves nothing yet: "it is not true that" may stand in front of it. So the
model sees the text before and after the quote and decides whether the page says the same as
the claim. Code makes sure a claim's type only becomes more cautious: a fact may turn into
an opinion, but an opinion never into a fact, at most into an "estimate".
"""

import logging
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
from typing import Literal

from pydantic import BaseModel

from research.clients.llm import LLMClient
from research.errors import LLMError
from research.i18n import answer_language
from research.prompts import load_prompt
from research.schemas import Claim, ClaimBasis, ClaimType, Source
from research.text import isolate_page, numbers_supported, quote_context

logger = logging.getLogger(__name__)

PARALLEL_REQUESTS = 5
# From established to tentative.
_CAUTION: list[ClaimType] = ["fact", "estimate", "forecast", "opinion"]


class ContextVerdict(BaseModel):
    claim_id: str
    verdict: Literal["confirmed", "incomplete", "misleading"]
    issue: Literal["none", "negation", "condition", "limitation", "exception", "group", "period",
                   "statistic", "opinion", "retracted", "other"]
    comment: str
    claim_type: ClaimType
    basis: ClaimBasis


class ContextDraft(BaseModel):
    verdicts: list[ContextVerdict]


def check_context(
    claims: list[Claim], sources: list[Source], llm: LLMClient, model: str,
    language: str | None = None,
) -> tuple[list[Claim], list[Claim]]:
    """Split claims into accepted ones and those taken out of context.

    If a source could not be checked, its claims keep context_verified=None, and the evidence
    rules will not raise them above the low level.
    """
    by_id = {source.id: source for source in sources}
    contexts = {
        claim.id: found for claim in claims
        if claim.source_id in by_id
        and (found := quote_context(by_id[claim.source_id].text, claim.quote))
    }
    ready = [claim for claim in claims if claim.id in contexts]
    groups = [(by_id[source_id], list(group))
              for source_id, group in groupby(ready, key=lambda claim: claim.source_id)]
    system = load_prompt("context")

    def ask(job: tuple[Source, list[Claim]]) -> list[ContextVerdict]:
        source, group = job
        try:
            return llm.ask(
                step="context", model=model, system=system,
                prompt=_build_prompt(source, group, contexts, language), output_type=ContextDraft,
            ).verdicts
        except LLMError as error:
            logger.warning("Контекст цитат источника %s не проверен: %s", source.id, error)
            return []

    if not groups:
        return claims, []
    with ThreadPoolExecutor(max_workers=PARALLEL_REQUESTS) as pool:
        answers = [verdict for answer in pool.map(ask, groups) for verdict in answer]
    # If there are two different answers for one claim, the stricter one applies.
    strictness = ["confirmed", "incomplete", "misleading"]
    verdicts: dict[str, ContextVerdict] = {}
    for verdict in sorted(answers, key=lambda item: strictness.index(item.verdict)):
        verdicts[verdict.claim_id] = verdict

    accepted, rejected = [], []
    for claim in claims:
        verdict = verdicts.get(claim.id)
        if verdict is None:
            accepted.append(claim)
        elif verdict.verdict == "misleading":
            logger.info("Утверждение %s вырвано из контекста: %s", claim.id, verdict.issue)
            rejected.append(claim.model_copy(update={
                "context_verified": False, "context_note": verdict.comment or verdict.issue,
            }))
        else:
            accepted.append(_apply(claim, verdict, contexts[claim.id]))
    return accepted, rejected


def _apply(claim: Claim, verdict: ContextVerdict, context: tuple[str, str]) -> Claim:
    nearby = f"{context[0]} {claim.quote} {context[1]}"
    note = " ".join(verdict.comment.split()) if verdict.verdict == "incomplete" else ""
    if note and not numbers_supported(note, nearby):
        # A caveat with a number that is not nearby may itself be invented.
        logger.warning("Утверждение %s: числа оговорки нет рядом с цитатой", claim.id)
        note = ""
    return claim.model_copy(update={
        "context_verified": True,
        "context_note": note or None,
        "basis": verdict.basis,
        "type": _choose_type(claim, verdict),
        # A year or sample size is often in the next sentence: the checked context confirms it.
        "numbers_verified": claim.numbers_verified or numbers_supported(claim.statement, nearby),
    })


def _choose_type(claim: Claim, verdict: ContextVerdict) -> ClaimType:
    """The more cautious of two types. The exception is a mistaken "opinion".

    Extraction sometimes calls a statement such as "a price premium slowed demand" an opinion, and
    then it no longer supports anything. If the context shows that it describes reality, we treat
    it as a rough estimate, but not as a fact.
    """
    if claim.type == "opinion" and verdict.basis != "opinion" \
            and verdict.claim_type in ("fact", "estimate"):
        return "estimate"
    return max(claim.type, verdict.claim_type, key=_CAUTION.index)


def _build_prompt(
    source: Source, claims: list[Claim], contexts: dict[str, tuple[str, str]],
    language: str | None = None,
) -> str:
    text = "\n\n".join(describe_claim(claim, contexts[claim.id]) for claim in claims)
    page = isolate_page(describe_source(source), text)
    return f"{page}\n\nПоле comment: {answer_language(language)}" if language else page


def describe_source(source: Source) -> str:
    """Everything known about the source, for the checking model."""
    quality = source.quality
    details = [f"Источник {source.id}: {source.title}", f"Адрес: {source.url}",
               f"Дата публикации: {source.published_date or 'неизвестна'}"]
    if quality:
        details.append(f"Тип: {quality.source_type}, "
                       f"{'первичный' if quality.is_primary else 'не первичный'}, "
                       f"издатель: {quality.publisher or 'не назван'}, "
                       f"автор: {quality.author or 'не назван'}")
    details.append(f"Надёжность: {source.reliability or 'не оценена'}")
    if source.truncated:
        details.append("Страница прочитана не полностью")
    return "\n".join(details)


def describe_claim(claim: Claim, context: tuple[str, str] | None) -> str:
    """The claim, the quote and the text around it."""
    before, after = context or ("", "")
    lines = [f"{claim.id} [{claim.type}] {claim.statement}"]
    if claim.context_note:
        lines.append(f"Оговорка: {claim.context_note}")
    lines += [
        f"До цитаты: {before or '(начало страницы)' if context else '(текст недоступен)'}",
        f"ЦИТАТА: «{claim.quote}»",
        f"После цитаты: {after or '(конец страницы)' if context else '(текст недоступен)'}",
    ]
    return "\n".join(lines)
