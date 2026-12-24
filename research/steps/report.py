"""Генерация отчёта: карта доказательств → выводы со ссылками на неё.

Модель пишет короткие выводы и называет номера доказательств. Код проверяет номера, тип
и числа, а источники подставляет сам. Остальные разделы отчёта собираются без модели,
см. research/export/document.py.
"""

import logging
from datetime import datetime, timezone

from pydantic import BaseModel

from research.clients.llm import LLMClient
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
    """Собрать отчёт. Его ещё должна проверить `verify_findings`."""
    draft = ReportDraft(summary=[], key_findings=[], overview=[], outlook=[], conclusions=[])
    # Если источники ничего не подтвердили, писать не о чем: платный запрос не нужен.
    if any(item.supporting_sources for item in analysis.evidence_map):
        draft = llm.ask(
            step="report",
            model=model,
            system=load_prompt("report"),
            prompt=_build_prompt(plan, analysis, sources),
            output_type=ReportDraft,
        )

    items = {item.id: item for item in analysis.evidence_map}
    years = {source.id: str(source.published_date or "")[:4] for source in sources}
    accepted: dict[str, list[ReportStatement]] = {name: [] for name in SECTIONS}
    removed = []
    for name in SECTIONS:
        for statement in getattr(draft, name):
            result = _check(statement, items, plan.research_topic, years)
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
    draft: StatementDraft, items: dict[str, EvidenceItem], topic: str, years: dict[str, str]
) -> ReportStatement | str:
    """Готовый вывод либо причина, по которой он в отчёт не попадёт."""
    ids = list(dict.fromkeys(draft.evidence_ids))
    if not ids or not draft.text.strip():
        return "не указано ни одного доказательства"
    if any(number not in items for number in ids):
        return "ссылка на несуществующее доказательство"

    used = [items[number] for number in ids]
    supporting = [ref for item in used for ref in item.supporting_sources]
    contradicting = [ref for item in used for ref in item.contradicting_sources]
    kind = _safe_kind(draft.kind, used)
    if kind != "analysis" and any(not item.supporting_sources for item in used):
        return "у доказательства нет подтверждающих источников"

    # Гипотеза — текст из плана, а не из источника, поэтому числа из неё допустимы
    # только в аналитическом выводе о самой гипотезе.
    # Числа из темы — часть её названия: «диабет 2 типа».
    known = [topic, *(ref.quote for ref in supporting + contradicting)]
    # Год публикации модель видит рядом с цитатой: «в метаанализе 2013 года».
    known += [years[ref.source_id] for ref in supporting + contradicting]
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
        # Вывод не надёжнее самого слабого из своих доказательств.
        strength=min((item.evidence_strength for item in used), key=_LEVELS.index),
    )


def _safe_kind(kind: StatementKind, used: list[EvidenceItem]) -> StatementKind:
    """Не дать прогнозу или мнению выглядеть фактом."""
    types = {item.claim_type for item in used}
    if kind == "analysis" or "opinion" in types:
        return "analysis"
    if "forecast" in types:
        return "forecast"
    return "fact" if kind == "fact" else "analysis"


def _build_prompt(plan: ResearchPlan, analysis: EvidenceAnalysis, sources: list[Source]) -> str:
    questions = "\n".join(f"{item.id}. {item.text}" for item in plan.research_questions)
    card = "\n\n".join(describe_item(item, sources) for item in analysis.evidence_map)
    gaps = "\n".join(analysis.gaps) or "нет"
    return (
        f"Тема: {plan.research_topic}\nГеография: {plan.scope.geography}\n"
        f"Период: {plan.scope.time_period}\n\nВопросы:\n{questions}\n\n"
        f"{isolate_page('Карта доказательств', f'{card}\n\nПробелы:\n{gaps}')}"
    )


def describe_item(item: EvidenceItem, sources: list[Source]) -> str:
    """Одно доказательство для модели: утверждение, уровень и цитаты обеих сторон."""
    by_id = {source.id: source for source in sources}
    origin = f"вопрос {item.question_id}" if item.question_id else "гипотеза плана"
    lines = [f"{item.id} [{origin}; {item.claim_type}; {item.evidence_strength}] {item.claim}"]
    for sign, refs in (("За", item.supporting_sources), ("Против", item.contradicting_sources)):
        for ref in refs:
            source = by_id[ref.source_id]
            date = source.published_date or "дата неизвестна"
            lines.append(f"{sign} ({source.site}, {date}): {ref.quote}")
    if not item.supporting_sources:
        lines.append("Подтверждающих цитат нет.")
    return "\n".join(lines)
