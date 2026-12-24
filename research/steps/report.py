"""Report generation: evidence map → conclusions that refer to it.

The model writes short conclusions and names evidence numbers. Code checks the numbers, type
and figures, and fills in the sources itself. The other sections are built without a model,
see research/export/document.py.
"""

import logging
from datetime import datetime, timezone

from pydantic import BaseModel

from research.clients.llm import LLMClient
from research.i18n import answer_language
from research.prompts import load_prompt
from research.schemas import (
    Claim,
    EvidenceAnalysis,
    EvidenceItem,
    RemovedStatement,
    Report,
    ReportStatement,
    ResearchPlan,
    Source,
    StatementKind,
)
from research.text import isolate_page, numbers_supported

logger = logging.getLogger(__name__)

SECTIONS = ("summary", "key_findings", "overview", "outlook", "conclusions")
_LEVELS = ["insufficient", "low", "medium", "high"]


class StatementDraft(BaseModel):
    text: str
    kind: StatementKind
    evidence_ids: list[str]


class ReportDraft(BaseModel):
    summary: list[StatementDraft]
    key_findings: list[StatementDraft]
    overview: list[StatementDraft]
    outlook: list[StatementDraft]
    conclusions: list[StatementDraft]


def build_report(
    plan: ResearchPlan,
    analysis: EvidenceAnalysis,
    claims: list[Claim],
    sources: list[Source],
    llm: LLMClient,
    model: str,
    now: datetime | None = None,
) -> Report:
    """Build the report. `verify_findings` must still check it."""
    draft = ReportDraft(summary=[], key_findings=[], overview=[], outlook=[], conclusions=[])
    # If the sources confirmed nothing, there is nothing to write: no paid request is needed.
    if any(item.supporting_sources or item.partial_sources for item in analysis.evidence_map):
        draft = llm.ask(
            step="report",
            model=model,
            system=load_prompt("report"),
            prompt=_build_prompt(plan, analysis, sources, claims),
            output_type=ReportDraft,
        )

    items = {item.id: item for item in analysis.evidence_map}
    checked = _checked_text(claims, sources)
    questions = " ; ".join(question.text for question in plan.research_questions)
    about = f"{plan.research_topic} ; {plan.scope.time_period} ; {questions}"
    accepted: dict[str, list[ReportStatement]] = {name: [] for name in SECTIONS}
    removed = []
    for name in SECTIONS:
        for statement in getattr(draft, name):
            result = _check(statement, items, about, checked)
            if isinstance(result, str):
                logger.warning("Вывод отклонён: %s", result)
                removed.append(RemovedStatement(
                    text=statement.text, reason=result, evidence_ids=statement.evidence_ids))
            else:
                accepted[name].append(result)
    return Report(
        plan=plan,
        created_at=now or datetime.now(timezone.utc),
        analysis=analysis,
        claims=claims,
        sources=sources,
        removed=removed,
        **accepted,
    )


def _check(
    draft: StatementDraft, items: dict[str, EvidenceItem], about: str, checked: dict[str, str]
) -> ReportStatement | str:
    """A finished conclusion, or the reason it will not enter the report."""
    ids = list(dict.fromkeys(draft.evidence_ids))
    if not ids or not draft.text.strip():
        return "не указано ни одного доказательства"
    if any(number not in items for number in ids):
        return "ссылка на несуществующее доказательство"

    used = [items[number] for number in ids]
    # A "partly confirmed" conclusion rests on partial data, so it needs references as well.
    supporting = [ref for item in used for ref in item.supporting_sources or item.partial_sources]
    contradicting = [ref for item in used for ref in item.contradicting_sources]
    kind = _safe_kind(draft.kind, used)
    if kind != "analysis" and any(not item.supporting_sources for item in used):
        return "у доказательства нет подтверждающих источников"

    # A hypothesis comes from the plan, not from a source, so its numbers are allowed only in an
    # analytical conclusion about the hypothesis itself. Numbers from the topic, period and
    # questions are part of the task, not findings: "2019–2026".
    refs = supporting + contradicting
    known = [about, *(ref.quote for ref in refs), *(checked.get(ref.claim_id, "") for ref in refs)]
    if kind == "analysis":
        known += [item.claim for item in used]
    if not numbers_supported(draft.text, " ; ".join(known)):
        return "чисел из вывода нет в цитатах"

    return ReportStatement(
        text=" ".join(draft.text.split()),
        kind=kind,
        evidence_ids=ids,
        source_ids=list(dict.fromkeys(ref.source_id for ref in supporting)),
        contradicting_ids=list(dict.fromkeys(ref.source_id for ref in contradicting)),
        # A conclusion is no more reliable than its weakest evidence.
        strength=min((item.evidence_strength for item in used), key=_LEVELS.index),
    )


def _checked_text(claims: list[Claim], sources: list[Source]) -> dict[str, str]:
    """What else, besides the quote, has been matched with the page: claim number → text.

    A year, sample size or study number is often next to the quote rather than in it. verify_quotes
    and check_context have matched them, so a conclusion is not removed for this again.
    """
    by_id = {source.id: source for source in sources}
    result = {}
    for claim in claims:
        source = by_id.get(claim.source_id)
        # The model sees the publication year next to the quote: "in a 2013 meta-analysis".
        parts = [str(source.published_date or "")[:4], source.title] if source else []
        if claim.numbers_verified:
            parts.append(claim.statement)
        result[claim.id] = " ; ".join([*parts, claim.context_note or ""])
    return result


def _safe_kind(kind: StatementKind, used: list[EvidenceItem]) -> StatementKind:
    """Do not let a forecast or an opinion look like a fact."""
    types = {item.claim_type for item in used}
    if kind == "analysis" or "opinion" in types:
        return "analysis"
    if "forecast" in types:
        return "forecast"
    return "fact" if kind == "fact" else "analysis"


def _build_prompt(
    plan: ResearchPlan, analysis: EvidenceAnalysis, sources: list[Source], claims: list[Claim]
) -> str:
    questions = "\n".join(f"{item.id}. {item.text}" for item in plan.research_questions)
    notes = {claim.id: claim.context_note for claim in claims if claim.context_note}
    card = "\n\n".join(describe_item(item, sources, notes) for item in analysis.evidence_map)
    gaps = "\n".join(analysis.gaps) or "нет"
    return (
        f"Тема: {plan.research_topic}\nГеография: {plan.scope.geography}\n"
        f"Период: {plan.scope.time_period}\n\nВопросы:\n{questions}\n\n"
        f"{isolate_page('Карта доказательств', f'{card}\n\nПробелы:\n{gaps}')}"
        + (f"\n\n{answer_language(plan.language)}" if plan.language else "")
    )


def describe_item(
    item: EvidenceItem, sources: list[Source], notes: dict[str, str] | None = None
) -> str:
    """One piece of evidence for the model: the statement, its level and quotes from both sides.

    `notes` holds caveats from the pages: claim number → what it leaves out.
    """
    by_id = {source.id: source for source in sources}
    origin = f"вопрос {item.question_id}" if item.question_id else "гипотеза плана"
    lines = [f"{item.id} [{origin}; {item.claim_type}; {item.evidence_strength}] {item.claim}"]
    if item.joint:
        lines.append("Следует только из всех цитат «За» вместе:")
    for sign, refs in (("За", item.supporting_sources), ("Против", item.contradicting_sources),
                       ("Частично", item.partial_sources)):
        for ref in refs:
            source = by_id[ref.source_id]
            date = source.published_date or "дата неизвестна"
            lines.append(f"{sign} ({source.site}, {date}): {ref.quote}")
            if note := (notes or {}).get(ref.claim_id):
                lines.append(f"  Оговорка на странице: {note}")
    if not item.supporting_sources:
        lines.append("Подтверждающих цитат нет.")
    return "\n".join(lines)
