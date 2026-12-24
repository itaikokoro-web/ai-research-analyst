"""Проверка утверждений: защита от выдуманных цитат и необоснованных выводов."""

import logging
from typing import Literal

from pydantic import BaseModel

from research.clients.llm import LLMClient
from research.prompts import load_prompt
from research.schemas import Claim, RemovedStatement, Report, ReportStatement, Source
from research.steps.report import SECTIONS, describe_item
from research.text import contains_quote, isolate_page, normalize, numbers_supported

logger = logging.getLogger(__name__)

# Слишком короткая цитата нашлась бы почти на любой странице и ничего не доказывает.
MIN_QUOTE_CHARS = 20


def verify_quotes(claims: list[Claim], sources: list[Source]) -> list[Claim]:
    """Оставить только утверждения, чья цитата дословно есть в тексте источника.

    Проверяет обычный код без модели: он не может «додумать» совпадение.
    Различия в пробелах, виде кавычек и тире и в разметке не считаются.
    """
    pages = {source.id: normalize(source.text) for source in sources}

    def in_quote(values: list[str], quote: str) -> list[str]:
        return [value for value in values if contains_quote(normalize(quote), value)]

    return [
        claim.model_copy(
            update={
                "quote_verified": True,
                # Расхождение чисел не удаляет утверждение, а помечает его.
                "numbers_verified": numbers_supported(claim.statement, claim.quote),
                "figures": in_quote(claim.figures, claim.quote),
                "dates": in_quote(claim.dates, claim.quote),
                "organizations": in_quote(claim.organizations, claim.quote),
            }
        )
        for claim in claims
        if len(claim.quote.strip()) >= MIN_QUOTE_CHARS
        and contains_quote(pages.get(claim.source_id, ""), claim.quote)
    ]


class VerdictDraft(BaseModel):
    number: int
    verdict: Literal["supported", "partial", "unsupported"]
    comment: str


class VerificationDraft(BaseModel):
    verdicts: list[VerdictDraft]


def verify_findings(report: Report, llm: LLMClient, model: str) -> Report:
    """Проверить, что цитаты по смыслу подтверждают выводы отчёта.

    Настоящая цитата ещё не доказывает вывод. Остаются только полностью подтверждённые;
    вывод, на который модель не ответила, тоже снимается.
    """
    items = {item.id: item for item in report.analysis.evidence_map}
    statements = [item for name in SECTIONS for item in getattr(report, name)]
    if not statements:
        return report.model_copy(update={"verified": True})

    # Одинаковые наборы доказательств повторяются, поэтому карту передаём один раз.
    used = dict.fromkeys(number for item in statements for number in item.evidence_ids)
    evidence = "\n\n".join(describe_item(items[number], report.sources) for number in used)
    listed = "\n".join(
        f"{number}. [{item.kind}; {', '.join(item.evidence_ids)}] {item.text}"
        for number, item in enumerate(statements, 1)
    )
    answer = llm.ask(
        step="verify",
        model=model,
        system=load_prompt("verify"),
        prompt=isolate_page("Доказательства", f"{evidence}\n\nВыводы:\n{listed}"),
        output_type=VerificationDraft,
    )
    # Если на один вывод два разных ответа, действует более строгий.
    strictness = ["supported", "partial", "unsupported"]
    verdicts: dict[int, VerdictDraft] = {}
    for verdict in answer.verdicts:
        known = verdicts.get(verdict.number)
        if known is None or strictness.index(verdict.verdict) > strictness.index(known.verdict):
            verdicts[verdict.number] = verdict

    kept: dict[str, list[ReportStatement]] = {name: [] for name in SECTIONS}
    removed = list(report.removed)
    number = 0
    for name in SECTIONS:
        for item in getattr(report, name):
            number += 1
            verdict = verdicts.get(number)
            if verdict and verdict.verdict == "supported":
                kept[name].append(item)
                continue
            reason = f"проверка: {verdict.comment or verdict.verdict}" if verdict else "не проверен"
            removed.append(RemovedStatement(
                text=item.text, reason=reason, evidence_ids=item.evidence_ids))
    logger.info("Выводов прошло проверку: %d из %d", len(statements) - len(removed)
                + len(report.removed), len(statements))
    return report.model_copy(update={**kept, "removed": removed, "verified": True})
