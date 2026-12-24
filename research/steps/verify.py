"""Checking claims: protection against invented quotes and unfounded conclusions."""

import logging
from typing import Literal

from pydantic import BaseModel, ConfigDict

from research.clients.llm import LLMClient
from research.prompts import load_prompt
from research.schemas import (
    Claim,
    ConsistencyIssue,
    EvidenceItem,
    RemovedStatement,
    Report,
    ReportStatement,
    Source,
)
from research.steps.consistency import claims_no_data, drop_false_gaps, find_conflicts
from research.steps.context import describe_claim, describe_source
from research.steps.evidence import ask_for_every_field
from research.steps.report import SECTIONS
from research.text import (
    contains_quote,
    isolate_page,
    normalize,
    numbers_supported,
    quote_context,
)

logger = logging.getLogger(__name__)

# A very short quote would be found on almost any page and proves nothing.
MIN_QUOTE_CHARS = 20
# A separate step has already checked the context; this is a second, shorter check.
VERIFY_CONTEXT_CHARS = 300


def verify_quotes(claims: list[Claim], sources: list[Source]) -> list[Claim]:
    """Keep only claims whose quote is in the source text word for word.

    Ordinary code checks this without a model: it cannot "imagine" a match. Differences in
    spaces, in the style of quotation marks and dashes, and in markup do not count.
    """
    pages = {source.id: normalize(source.text) for source in sources}

    def in_quote(values: list[str], quote: str) -> list[str]:
        return [value for value in values if contains_quote(normalize(quote), value)]

    return [
        claim.model_copy(
            update={
                "quote_verified": True,
                # A mismatch in numbers does not delete a claim but flags it.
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
    model_config = ConfigDict(json_schema_extra=ask_for_every_field)

    number: int
    verdict: Literal["supported", "partial", "unsupported"]
    comment: str
    counter_claim_ids: list[str] = []  # collected claims that contradict the conclusion


class VerificationDraft(BaseModel):
    verdicts: list[VerdictDraft]


def verify_findings(report: Report, llm: LLMClient, model: str) -> Report:
    """Check that quotes support the report's conclusions in meaning and in context.

    A genuine quote does not prove a conclusion yet. Only fully confirmed ones stay; a conclusion
    the model gave no answer for is removed too. The model sees every collected claim, so it can
    also refute a false "not enough data".
    """
    gaps, issues = drop_false_gaps(report)
    report = report.model_copy(
        update={"analysis": report.analysis.model_copy(update={"gaps": gaps})}
    )
    items = {item.id: item for item in report.analysis.evidence_map}
    statements = [item for name in SECTIONS for item in getattr(report, name)]
    if not statements:
        return report.model_copy(update={"verified": True, "consistency_issues": issues})

    listed = "\n".join(
        f"{number}. [{item.kind}; {', '.join(item.evidence_ids)}] {item.text}"
        for number, item in enumerate(statements, 1)
    )
    answer = llm.ask(
        step="verify",
        model=model,
        system=load_prompt("verify"),
        prompt=isolate_page(
            f"Тема: {report.plan.research_topic}",
            f"{describe_claims(report)}\n\nКАРТА ДОКАЗАТЕЛЬСТВ\n{describe_map(report)}\n\n"
            f"ВЫВОДЫ\n{listed}",
        ),
        output_type=VerificationDraft,
    )
    # If there are two different answers for one conclusion, the stricter one applies.
    strictness = ["supported", "partial", "unsupported"]
    verdicts: dict[int, VerdictDraft] = {}
    for verdict in answer.verdicts:
        known = verdicts.get(verdict.number)
        if known is None or strictness.index(verdict.verdict) > strictness.index(known.verdict):
            verdicts[verdict.number] = verdict

    collected = {claim.id for claim in report.claims}
    kept: dict[str, list[ReportStatement]] = {name: [] for name in SECTIONS}
    removed = list(report.removed)
    number = 0
    for name in SECTIONS:
        for item in getattr(report, name):
            number += 1
            verdict = verdicts.get(number)
            conflict = find_conflicts(item, items)
            counter = [i for i in verdict.counter_claim_ids if i in collected] if verdict else []
            if conflict is None and counter and verdict.verdict != "supported" \
                    and claims_no_data(item.text):
                conflict = ConsistencyIssue(text=item.text, claim_ids=counter, found_by="model")
            if conflict:
                issues.append(conflict)
            if verdict and verdict.verdict == "supported" and conflict is None:
                kept[name].append(item)
                continue
            removed.append(RemovedStatement(
                text=item.text, reason=_reason(verdict, conflict), evidence_ids=item.evidence_ids))
    logger.info("Выводов прошло проверку: %d из %d, противоречий с картой: %d",
                len(statements) - len(removed) + len(report.removed), len(statements), len(issues))
    return report.model_copy(update={
        **kept, "removed": removed, "consistency_issues": issues, "verified": True,
    })


def _reason(verdict: VerdictDraft | None, conflict: ConsistencyIssue | None) -> str:
    if conflict:
        note = f" {verdict.comment}" if verdict and verdict.comment else ""
        return f"спорит с собранными данными ({', '.join(conflict.claim_ids)}).{note}"
    return f"проверка: {verdict.comment or verdict.verdict}" if verdict else "не проверен"


def describe_claims(report: Report) -> str:
    """All collected claims with quotes, nearby text and source details.

    Each is shown once and the map refers to its number. Nearby text is given for claims that
    something rests on; the others are needed to find what was missed.
    """
    used = {
        ref.claim_id for item in report.analysis.evidence_map
        for ref in [*item.supporting_sources, *item.contradicting_sources, *item.partial_sources]
    }
    parts = []
    for source in report.sources:
        claims = [claim for claim in report.claims if claim.source_id == source.id]
        if claims:
            parts.append(describe_source(source))
            parts += [
                describe_claim(claim, quote_context(source.text, claim.quote, VERIFY_CONTEXT_CHARS))
                if claim.id in used
                else f"{claim.id} [{claim.type}] {claim.statement}\nЦИТАТА: «{claim.quote}»"
                for claim in claims
            ]
    return "\n\n".join(parts)


def describe_map(report: Report) -> str:
    return "\n".join(_describe_links(item) for item in report.analysis.evidence_map)


def _describe_links(item: EvidenceItem) -> str:
    def numbers(refs) -> str:
        return ", ".join(ref.claim_id for ref in refs)

    line = f"{item.id} [{item.claim_type}; {item.evidence_strength}] {item.claim}"
    together = " (только вместе)" if item.joint else ""
    line += f" | за: {numbers(item.supporting_sources) or 'нет'}{together}"
    if item.contradicting_sources:
        line += f" | против: {numbers(item.contradicting_sources)}"
    if item.partial_sources:
        line += f" | частично: {numbers(item.partial_sources)}"
    return line
