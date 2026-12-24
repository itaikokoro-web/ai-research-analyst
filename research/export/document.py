"""Содержание отчёта: 11 разделов из простых блоков, без привязки к формату.

Всё, кроме текста выводов, берётся из базы исследования. Адреса, даты и цитаты
модель на этом шаге не пишет.
"""

import re
from collections import Counter
from dataclasses import dataclass, field

from research.rules import OUTDATED_AFTER_YEARS
from research.schemas import EvidenceItem, Report, ReportStatement, Source, SourceRef

KIND_NAMES = {"fact": "Факт", "forecast": "Прогноз", "analysis": "Аналитический вывод"}
TYPE_NAMES = {"fact": "факт", "forecast": "прогноз", "opinion": "мнение"}
STRENGTH_NAMES = {
    "high": "высокая", "medium": "средняя", "low": "низкая", "insufficient": "данных недостаточно",
}
RELIABILITY_NAMES = {"high": "высокая", "medium": "средняя", "low": "низкая", None: "не оценена"}
DIFFERENCE_NAMES = {
    "period": "разный период", "geography": "разная география",
    "definition": "разные определения или показатели", "method": "разная методика",
}
NO_DATA = "Собранных данных недостаточно, чтобы сделать подтверждённые выводы для этого раздела."


@dataclass
class Heading:
    text: str
    level: int = 1  # 1 — раздел отчёта, 2 — подраздел


@dataclass
class Paragraph:
    text: str
    muted: bool = False


@dataclass
class Bullets:
    items: list[str]


@dataclass
class Statement:
    """Вывод вместе с пометками, без которых его показывать нельзя."""

    text: str
    kind: str
    strength: str
    evidence_ids: list[str]
    sources: list[int]
    contradicting: list[int]


@dataclass
class Quote:
    text: str
    source: int
    label: str = ""


@dataclass
class Table:
    header: list[str]
    rows: list[list[str]]
    widths: list[int]  # доли ширины
    strength_column: int | None = None  # какую колонку выделить цветом


@dataclass
class Reference:
    number: int
    title: str
    url: str
    details: list[str]


Block = Heading | Paragraph | Bullets | Statement | Quote | Table | Reference


@dataclass
class Document:
    title: str
    date: str
    facts: list[tuple[str, str]]  # строки на титульной странице
    notice: str | None
    blocks: list[Block] = field(default_factory=list)


def build_document(report: Report) -> Document:
    plan = report.plan
    document = Document(
        title=plan.research_topic,
        date=f"{report.created_at:%d.%m.%Y}",
        facts=[
            ("География", plan.scope.geography),
            ("Период", plan.scope.time_period),
            ("Отрасль", plan.scope.industry),
            ("Источников", str(len(report.sources))),
        ],
        notice=report.notice,
    )
    for number, (title, build) in enumerate(_SECTIONS.values(), 1):
        document.blocks.append(Heading(f"{number}. {title}"))
        document.blocks.extend(build(report))
    return document


def build_section(report: Report, name: str) -> list[Block]:
    """Один раздел без заголовка: интерфейс показывает их по отдельности."""
    return _SECTIONS[name][1](report)


def source_number(source_id: str) -> int:
    return int(source_id[1:])


# --- Разделы ---


def _summary(report: Report) -> list[Block]:
    items = report.analysis.evidence_map
    strengths = Counter(item.evidence_strength for item in items)
    disputed = sum(bool(item.contradicting_sources) for item in items)
    return [
        *_statements(report.summary),
        Heading("Доказательная база", 2),
        Table(
            ["Показатель", "Значение"],
            [
                ["Изучено источников", str(len(report.sources))],
                ["Утверждений с проверенной цитатой", str(len(report.claims))],
                ["Сопоставлено утверждений и гипотез", str(len(items))],
                ["Доказательность: высокая / средняя / низкая / данных недостаточно",
                 " / ".join(str(strengths[key]) for key in STRENGTH_NAMES)],
                ["Из них с противоречивыми данными", str(disputed)],
            ],
            [75, 25],
        ),
    ]


def _objective(report: Report) -> list[Block]:
    plan = report.plan
    return [
        Paragraph(f"Исследовать тему «{plan.research_topic}» и ответить на вопросы ниже."),
        Table(
            ["№", "Направление", "Вопрос"],
            [[q.id, q.direction, q.text] for q in plan.research_questions],
            [8, 25, 67],
        ),
        Heading("Проверяемые гипотезы", 2),
        Table(
            ["№", "Гипотеза", "Какие данные нужны"],
            [[f"H{number}", item.hypothesis, item.metric]
             for number, item in enumerate(plan.key_metrics, 1)],
            [8, 46, 46],
        ),
    ]


def _methodology(report: Report) -> list[Block]:
    levels = Counter(source.reliability for source in report.sources)
    rated = ", ".join(
        f"{RELIABILITY_NAMES[level]} — {levels[level]}"
        for level in ("high", "medium", "low", None) if levels[level]
    )
    return [
        Bullets([
            "Поиск. По каждому вопросу выполнены поисковые запросы, для части вопросов отдельно "
            f"проверены официальные и научные сайты. Отобрано источников: {len(report.sources)}.",
            "Оценка источников. Учтены первичность данных, издатель, автор, дата и коммерческая "
            f"заинтересованность. Надёжность источников: {rated or 'нет данных'}.",
            "Извлечение. Из страниц взяты утверждения с дословными цитатами. Программа сверила "
            f"каждую цитату с текстом страницы. Осталось утверждений: {len(report.claims)}.",
            "Сопоставление. Утверждения разных источников сгруппированы: что подтверждает друг "
            "друга, а что противоречит. Пересказы одних данных считаются одним источником.",
            "Проверка отчёта. Каждый вывод сверен с цитатами, на которые он опирается. "
            f"Снято выводов: {len(report.removed)}.",
        ]),
        Heading("Как читать пометки", 2),
        Table(
            ["Пометка", "Что означает"],
            [
                ["Факт", "Прямо сказано в источниках о прошлом или настоящем"],
                ["Прогноз", "Ожидание источника о будущем, а не свершившееся событие"],
                ["Аналитический вывод", "Сделан при подготовке отчёта из сопоставления данных"],
                ["Доказательность высокая",
                 "Не меньше двух независимых надёжных источников, хотя бы один с высокой "
                 "надёжностью, серьёзных возражений нет"],
                ["Доказательность средняя",
                 "Один источник с высокой надёжностью или два независимых со средней"],
                ["Доказательность низкая",
                 "Источник один или слабый, данные устарели либо другой источник возражает"],
                ["Данных недостаточно", "Ни одна проверенная цитата этого не подтверждает"],
            ],
            [30, 70],
        ),
        Paragraph("Числа в квадратных скобках — номера источников из раздела 11, обозначения "
                  "E и H — строки таблиц в разделе 6.", muted=True),
    ]


def _key_findings(report: Report) -> list[Block]:
    return _statements(report.key_findings)


def _overview(report: Report) -> list[Block]:
    """Обзор по направлениям плана. Направление задаёт первое доказательство вывода."""
    if not report.overview:
        return [Paragraph(NO_DATA)]
    questions = {item.id: item.question_id for item in report.analysis.evidence_map}
    groups: dict[str | None, list[ReportStatement]] = {}
    for statement in report.overview:
        found = [questions[i] for i in statement.evidence_ids if questions.get(i)]
        groups.setdefault(found[0] if found else None, []).append(statement)

    blocks: list[Block] = []
    for question in report.plan.research_questions:
        if question.id in groups:
            blocks += [Heading(question.direction, 2), *_statements(groups[question.id])]
    if None in groups:
        blocks += [Heading("Проверка гипотез", 2), *_statements(groups[None])]
    return blocks


def _evidence(report: Report) -> list[Block]:
    items = report.analysis.evidence_map
    blocks: list[Block] = []
    for title, group in (
        ("Утверждения из источников", [i for i in items if i.question_id]),
        ("Гипотезы исследования", [i for i in items if not i.question_id]),
    ):
        if group:
            blocks += [
                Heading(title, 2),
                Table(
                    ["№", "Утверждение и обоснование уровня", "Тип", "Доказа\u00adтельность", "Источники"],
                    [_evidence_row(item) for item in group],
                    [8, 53, 12, 15, 12],
                    strength_column=3,
                ),
            ]
    return blocks or [Paragraph(NO_DATA)]


def _evidence_row(item: EvidenceItem) -> list[str]:
    # Уровень уже стоит в отдельной колонке, поэтому первое предложение убираем.
    reason = item.explanation.split(". ", 1)[-1]
    sources = [f"за: {_numbers(item.supporting_sources) or 'нет'}"]
    if item.contradicting_sources:
        sources.append(f"против: {_numbers(item.contradicting_sources)}")
    return [
        item.id, f"{item.claim}\n{with_numbers(reason)}", TYPE_NAMES[item.claim_type],
        STRENGTH_NAMES[item.evidence_strength], "\n".join(sources),
    ]


def _contradictions(report: Report) -> list[Block]:
    analysis = report.analysis
    items = {item.id: item for item in analysis.evidence_map}
    disputed = [item for item in items.values() if item.contradicting_sources]
    blocks: list[Block] = []
    for item in disputed:
        blocks.append(Heading(f"{item.id}. {item.claim}", 2))
        blocks += [Quote(r.quote, source_number(r.source_id), "За") for r in item.supporting_sources]
        blocks += [
            Quote(r.quote, source_number(r.source_id), "Против") for r in item.contradicting_sources
        ]
        blocks.append(Paragraph(f"Оценка: доказательность — {STRENGTH_NAMES[item.evidence_strength]}. "
                                "По собранным данным нельзя установить, какая сторона права."))
    if not disputed:
        blocks.append(Paragraph(
            "Среди сопоставленных утверждений прямых противоречий не найдено. Это не означает, "
            "что их нет в источниках, которые не вошли в исследование."
        ))
    if analysis.differences:
        blocks += [
            Heading("Расхождения, которые объясняются разными измерениями", 2),
            Table(
                ["№", "Утверждение", "Источники", "Причина"],
                [
                    [d.evidence_id, items[d.evidence_id].claim,
                     " и ".join(f"[{source_number(i)}]" for i in d.source_ids),
                     DIFFERENCE_NAMES[d.kind]]
                    for d in analysis.differences
                ],
                [8, 52, 15, 25],
            ),
        ]
    return blocks


def _limitations(report: Report) -> list[Block]:
    analysis = report.analysis
    notes = [with_numbers(note) for note in analysis.limitations]
    notes.append("Отчёт составлен автоматически и не заменяет заключение специалиста.")
    if report.removed:
        notes.append("При проверке сняты выводы, которые не полностью подтверждались цитатами: "
                     f"{len(report.removed)}.")
    blocks: list[Block] = [Heading("Ограничения анализа", 2), Bullets(notes)]
    if analysis.gaps:
        blocks += [Heading("На что источники не ответили", 2), Bullets(analysis.gaps)]
    if analysis.outdated:
        claims = {claim.id: claim for claim in report.claims}
        blocks += [
            Heading("Устаревшие данные", 2),
            Paragraph(f"Данные старше {OUTDATED_AFTER_YEARS} лет или прогнозы, срок которых прошёл."),
            Table(
                ["Год", "Утверждение", "Источник"],
                [[str(o.year or "не указан"), claims[o.claim_id].statement,
                  f"[{source_number(o.source_id)}]"] for o in analysis.outdated],
                [14, 72, 14],
            ),
        ]
    quoted = [(s, quote) for s in report.sources for quote in s.limitation_quotes]
    if quoted:
        blocks.append(Heading("Ограничения, которые называют сами авторы", 2))
        blocks += [Quote(quote, source_number(source.id)) for source, quote in quoted]
    return blocks + [
        Heading("Возможные искажения, отмеченные при планировании", 2),
        Bullets(report.plan.potential_biases),
    ]


def _outlook(report: Report) -> list[Block]:
    note = Paragraph("Прогнозы — ожидания авторов источников, а не установленные факты.", muted=True)
    return [note, *_statements(report.outlook)]


def _conclusions(report: Report) -> list[Block]:
    return _statements(report.conclusions)


def _sources(report: Report) -> list[Block]:
    statements = [
        *report.summary, *report.key_findings, *report.overview, *report.outlook, *report.conclusions
    ]
    cited = {i for s in statements for i in [*s.source_ids, *s.contradicting_ids]}
    return [
        Paragraph("Дата источника — оценка поисковой системы: это публикация или последнее "
                  "обновление страницы.", muted=True),
        *(_reference(source, source.id in cited) for source in report.sources),
    ]


def _reference(source: Source, is_cited: bool) -> Reference:
    quality = source.quality
    names = [quality.author, quality.publisher] if quality else []
    dated = format_date(source.published_date) if source.published_date else "дата не указана"
    details = [
        " · ".join([*(name.rstrip(".") for name in names if name), source.site, dated,
                   f"просмотрено {source.accessed_at:%d.%m.%Y}"]),
        f"Надёжность {RELIABILITY_NAMES[source.reliability]}"
        + (f" ({source.reliability_reason})" if source.reliability_reason else ""),
    ]
    if source.truncated:
        details.append("Прочитано не полностью")
    if not is_cited:
        details.append("Изучен, но в выводах не использован")
    return Reference(source_number(source.id), source.title, source.url, details)


# Порядок разделов в отчёте.
_SECTIONS = {
    "summary": ("Executive Summary — Краткое резюме", _summary),
    "objective": ("Research Objective — Цель исследования", _objective),
    "methodology": ("Research Methodology — Методология", _methodology),
    "key_findings": ("Key Findings — Ключевые результаты", _key_findings),
    "overview": ("Market / Topic Overview — Обзор темы", _overview),
    "evidence": ("Evidence Analysis — Анализ доказательств", _evidence),
    "contradictions": ("Contradictions and Conflicting Data — Противоречия", _contradictions),
    "limitations": ("Risks and Limitations — Риски и ограничения", _limitations),
    "outlook": ("Future Outlook — Прогнозы", _outlook),
    "conclusions": ("Final Conclusions — Итоговые выводы", _conclusions),
    "sources": ("Sources and References — Источники", _sources),
}


# --- Мелочи ---


def _statements(statements: list[ReportStatement]) -> list[Block]:
    if not statements:
        return [Paragraph(NO_DATA)]
    return [
        Statement(
            text=item.text,
            kind=KIND_NAMES[item.kind],
            strength=item.strength,
            evidence_ids=item.evidence_ids,
            sources=sorted(source_number(i) for i in item.source_ids),
            contradicting=sorted(source_number(i) for i in item.contradicting_ids),
        )
        for item in statements
    ]


def statement_notes(item: Statement) -> str:
    """«Факт · доказательность средняя · E4»."""
    level = STRENGTH_NAMES[item.strength]
    if item.strength != "insufficient":
        level = f"доказательность {level}"
    notes = [item.kind, level, ", ".join(item.evidence_ids)]
    if item.contradicting:
        notes.append("есть противоречащие данные")
    return " · ".join(notes)


def _numbers(refs: list[SourceRef]) -> str:
    return " ".join(f"[{n}]" for n in dict.fromkeys(source_number(r.source_id) for r in refs))


def with_numbers(text: str) -> str:
    """Внутренние номера S4 читателю показываем как [4]."""
    return re.sub(r"\bS(\d+)\b", r"[\1]", text)


def format_date(value: str) -> str:
    """2026-05-01 → 01.05.2026. Незнакомую запись показываем как есть."""
    parts = value[:10].split("-")
    return ".".join(reversed(parts)) if len(parts) == 3 else value
