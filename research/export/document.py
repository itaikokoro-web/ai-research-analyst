"""Report content: 11 sections of simple blocks, not tied to a format.

Everything except the text of conclusions comes from the research data. The model writes no
addresses, dates or quotes at this step.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import urlparse

from research.i18n import SOURCE, Texts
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
    level: int = 1  # 1 is a report section, 2 is a subsection


@dataclass
class Paragraph:
    text: str
    muted: bool = False


@dataclass
class Bullets:
    items: list[str]


@dataclass
class Statement:
    """A conclusion with the notes it must never be shown without."""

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
    label: str = ""  # "For" or "Against"; translated when shown


@dataclass
class Table:
    header: list[str]
    rows: list[list[str]]
    widths: list[int]  # shares of the width
    strength_column: int | None = None  # which column to highlight with colour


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
    facts: list[tuple[str, str]]  # lines on the title page
    notice: str | None
    blocks: list[Block] = field(default_factory=list)
    language: str = SOURCE


def build_document(report: Report, language: str = SOURCE) -> Document:
    plan, t = report.plan, Texts(language)
    document = Document(
        title=plan.research_topic,
        language=language,
        date=t.date(report.created_at),
        facts=[
            (t("География"), t.assumption(plan.scope.geography)),
            (t("Период"), t.assumption(plan.scope.time_period)),
            (t("Отрасль"), t.assumption(plan.scope.industry)),
            (t("Источников"), str(len(report.sources))),
        ],
        notice=t.note(report.notice) if report.notice else None,
    )
    for number, (title, build) in enumerate(_SECTIONS.values(), 1):
        document.blocks.append(Heading(f"{number}. {t(title)}"))
        document.blocks.extend(build(report, t))
    return document


def build_section(report: Report, name: str, language: str = SOURCE) -> list[Block]:
    """One section without its heading: the interface shows them separately."""
    return _SECTIONS[name][1](report, Texts(language))


def source_number(source_id: str) -> int:
    return int(source_id[1:])


def site_name(url: str) -> str:
    """https://www.oecd.org/x → oecd.org: shown next to a quote as a link to its page."""
    return (urlparse(url).hostname or url).removeprefix("www.")


# --- Sections ---


def _summary(report: Report, t: Texts) -> list[Block]:
    items = report.analysis.evidence_map
    strengths = Counter(item.evidence_strength for item in items)
    disputed = sum(bool(item.contradicting_sources) for item in items)
    return [
        *_statements(report.summary, t),
        Heading(t("Доказательная база"), 2),
        Table(
            [t("Показатель"), t("Значение")],
            [
                [t("Изучено источников"), str(len(report.sources))],
                [t("Утверждений с проверенной цитатой"), str(len(report.claims))],
                [t("Сопоставлено утверждений и гипотез"), str(len(items))],
                [t("Доказательность: высокая / средняя / низкая / данных недостаточно"),
                 " / ".join(str(strengths[key]) for key in STRENGTH_NAMES)],
                [t("Из них с противоречивыми данными"), str(disputed)],
            ],
            [75, 25],
        ),
    ]


def _objective(report: Report, t: Texts) -> list[Block]:
    plan = report.plan
    return [
        Paragraph(t("Исследовать тему «{topic}» и ответить на вопросы ниже.",
                    topic=plan.research_topic)),
        Table(
            ["№", t("Направление"), t("Вопрос")],
            [[q.id, q.direction, q.text] for q in plan.research_questions],
            [8, 25, 67],
        ),
        Heading(t("Проверяемые гипотезы"), 2),
        Table(
            ["№", t("Гипотеза"), t("Какие данные нужны")],
            [[f"H{number}", item.hypothesis, item.metric]
             for number, item in enumerate(plan.key_metrics, 1)],
            [8, 46, 46],
        ),
    ]


def _methodology(report: Report, t: Texts) -> list[Block]:
    levels = Counter(source.reliability for source in report.sources)
    rated = ", ".join(
        f"{t(RELIABILITY_NAMES[level])} — {levels[level]}"
        for level in ("high", "medium", "low", None) if levels[level]
    )
    return [
        Bullets([
            t("Поиск. По каждому вопросу выполнены поисковые запросы, для части вопросов отдельно "
              "проверены официальные и научные сайты. Отобрано источников: {count}.",
              count=len(report.sources)),
            t("Оценка источников. Учтены первичность данных, издатель, автор, дата и коммерческая "
              "заинтересованность. Надёжность источников: {rated}.",
              rated=rated or t("нет данных")),
            t("Извлечение. Из страниц взяты утверждения с дословными цитатами. Программа сверила "
              "каждую цитату с текстом страницы, а AI-модель проверила цитату вместе с соседним "
              "текстом. Осталось утверждений: {count}.", count=len(report.claims)),
            t("Сопоставление. Утверждения разных источников сгруппированы: что подтверждает друг "
              "друга, а что противоречит. Пересказы одних данных считаются одним источником."),
            t("Проверка отчёта. AI-модель сверила каждый вывод с цитатами, а слова «не подтверждено» "
              "— со всеми собранными данными. Снято выводов: {count}.", count=len(report.removed)),
        ]),
        Heading(t("Как читать пометки"), 2),
        Table(
            [t("Пометка"), t("Что означает")],
            [
                [t("Факт"), t("Прямо сказано в источниках о прошлом или настоящем")],
                [t("Прогноз"), t("Ожидание источника о будущем, а не свершившееся событие")],
                [t("Аналитический вывод"), t("Сделан при подготовке отчёта из сопоставления данных")],
                [t("Доказательность высокая"),
                 t("Не меньше двух независимых надёжных источников, хотя бы один с высокой "
                   "надёжностью, либо официальный текст самого документа; серьёзных возражений нет")],
                [t("Доказательность средняя"),
                 t("Один источник с высокой надёжностью или два независимых со средней")],
                [t("Доказательность низкая"),
                 t("Источник один или слабый, данные устарели либо другой источник возражает")],
                [t("Данных недостаточно"), t("Ни одна проверенная цитата этого не подтверждает")],
            ],
            [30, 70],
        ),
        Paragraph(t("Числа в квадратных скобках — номера источников из раздела 11, обозначения "
                    "E и H — строки таблиц в разделе 6."), muted=True),
    ]


def _key_findings(report: Report, t: Texts) -> list[Block]:
    return _statements(report.key_findings, t)


def _overview(report: Report, t: Texts) -> list[Block]:
    """Overview by area of the plan. A conclusion's first evidence decides its area."""
    if not report.overview:
        return [Paragraph(t(NO_DATA))]
    questions = {item.id: item.question_id for item in report.analysis.evidence_map}
    groups: dict[str | None, list[ReportStatement]] = {}
    for statement in report.overview:
        found = [questions[i] for i in statement.evidence_ids if questions.get(i)]
        groups.setdefault(found[0] if found else None, []).append(statement)

    blocks: list[Block] = []
    for question in report.plan.research_questions:
        if question.id in groups:
            blocks += [Heading(question.direction, 2), *_statements(groups[question.id], t)]
    if None in groups:
        blocks += [Heading(t("Проверка гипотез"), 2), *_statements(groups[None], t)]
    return blocks


def _evidence(report: Report, t: Texts) -> list[Block]:
    items = report.analysis.evidence_map
    blocks: list[Block] = []
    for title, group in (
        ("Утверждения из источников", [i for i in items if i.question_id]),
        ("Гипотезы исследования", [i for i in items if not i.question_id]),
    ):
        if group:
            blocks += [
                Heading(t(title), 2),
                Table(
                    ["№", t("Утверждение и обоснование уровня"), t("Тип"), t("Доказа\u00adтельность"), t("Источники")],
                    [_evidence_row(item, t) for item in group],
                    [8, 53, 12, 15, 12],
                    strength_column=3,
                ),
            ]
    return blocks or [Paragraph(t(NO_DATA))]


def _evidence_row(item: EvidenceItem, t: Texts) -> list[str]:
    # The level already has its own column, so the first sentence is removed.
    reason = t.note(item.explanation.split(". ", 1)[-1])
    sources = [f"{t('за')}: {_numbers(item.supporting_sources) or t('нет')}"]
    if item.contradicting_sources:
        sources.append(f"{t('против')}: {_numbers(item.contradicting_sources)}")
    if item.partial_sources:
        sources.append(f"{t('частично')}: {_numbers(item.partial_sources)}")
    return [
        item.id, f"{item.claim}\n{with_numbers(reason)}", t(TYPE_NAMES[item.claim_type]),
        t(STRENGTH_NAMES[item.evidence_strength]), "\n".join(sources),
    ]


def _contradictions(report: Report, t: Texts) -> list[Block]:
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
        blocks.append(Paragraph(t("Оценка: доказательность — {name}. По собранным "
                                  "данным нельзя установить, какая сторона права.",
                                  name=t(STRENGTH_NAMES[item.evidence_strength]))))
    if not disputed:
        blocks.append(Paragraph(t(
            "Среди сопоставленных утверждений прямых противоречий не найдено. Это не означает, "
            "что их нет в источниках, которые не вошли в исследование."
        )))
    if analysis.differences:
        blocks += [
            Heading(t("Расхождения, которые объясняются разными измерениями"), 2),
            Table(
                ["№", t("Утверждение"), t("Источники"), t("Причина")],
                [
                    [d.evidence_id, items[d.evidence_id].claim,
                     f" {t('и')} ".join(f"[{source_number(i)}]" for i in d.source_ids),
                     t(DIFFERENCE_NAMES[d.kind])]
                    for d in analysis.differences
                ],
                [8, 52, 15, 25],
            ),
        ]
    return blocks


def _limitations(report: Report, t: Texts) -> list[Block]:
    analysis = report.analysis
    notes = [with_numbers(t.note(note)) for note in analysis.limitations]
    notes.append(t("Отчёт составлен автоматически и не заменяет заключение специалиста."))
    if report.removed:
        notes.append(t("При проверке сняты выводы, которые не полностью подтверждались цитатами: "
                       "{count}.", count=len(report.removed)))
    blocks: list[Block] = [Heading(t("Ограничения анализа"), 2), Bullets(notes)]
    if analysis.gaps:
        blocks += [Heading(t("На что источники не ответили"), 2), Bullets([with_numbers(t.note(gap)) for gap in analysis.gaps])]
    if analysis.outdated:
        claims = {claim.id: claim for claim in report.claims}
        blocks += [
            Heading(t("Устаревшие данные"), 2),
            Paragraph(t("Данные старше {years} лет или прогнозы, срок которых прошёл.",
                        years=OUTDATED_AFTER_YEARS)),
            Table(
                [t("Год"), t("Утверждение"), t("Источник")],
                [[str(o.year or t("не указан")), claims[o.claim_id].statement,
                  f"[{source_number(o.source_id)}]"] for o in analysis.outdated],
                [14, 72, 14],
            ),
        ]
    quoted = [(s, quote) for s in report.sources for quote in s.limitation_quotes]
    if quoted:
        blocks.append(Heading(t("Ограничения, которые называют сами авторы"), 2))
        blocks += [Quote(quote, source_number(source.id)) for source, quote in quoted]
    return blocks + [
        Heading(t("Возможные искажения, отмеченные при планировании"), 2),
        Bullets(report.plan.potential_biases),
    ]


def _outlook(report: Report, t: Texts) -> list[Block]:
    note = Paragraph(t("Прогнозы — ожидания авторов источников, а не установленные факты."),
                     muted=True)
    return [note, *_statements(report.outlook, t)]


def _conclusions(report: Report, t: Texts) -> list[Block]:
    return _statements(report.conclusions, t)


def _sources(report: Report, t: Texts) -> list[Block]:
    statements = [
        *report.summary, *report.key_findings, *report.overview, *report.outlook, *report.conclusions
    ]
    cited = {i for s in statements for i in [*s.source_ids, *s.contradicting_ids]}
    return [
        Paragraph(t("Дата источника — оценка поисковой системы: это публикация или последнее "
                    "обновление страницы."), muted=True),
        *(_reference(source, source.id in cited, t) for source in report.sources),
    ]


def _reference(source: Source, is_cited: bool, t: Texts) -> Reference:
    quality = source.quality
    names = [quality.author, quality.publisher] if quality else []
    dated = t.iso_date(source.published_date) if source.published_date else t("дата не указана")
    details = [
        " · ".join([*(name.rstrip(".") for name in names if name), source.site, dated,
                   t("просмотрено {day}", day=t.date(source.accessed_at))]),
        t("Надёжность {name}", name=t(RELIABILITY_NAMES[source.reliability]))
        + (f" ({t.reasons(source.reliability_reason)})" if source.reliability_reason else ""),
    ]
    if source.truncated:
        details.append(t("Прочитано не полностью"))
    if not is_cited:
        details.append(t("Изучен, но в выводах не использован"))
    return Reference(source_number(source.id), source.title, source.url, details)


# Order of sections in the report.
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


# --- Small helpers ---


def _statements(statements: list[ReportStatement], t: Texts) -> list[Block]:
    if not statements:
        return [Paragraph(t(NO_DATA))]
    return [
        Statement(
            text=item.text,
            kind=t(KIND_NAMES[item.kind]),
            strength=item.strength,
            evidence_ids=item.evidence_ids,
            sources=sorted(source_number(i) for i in item.source_ids),
            contradicting=sorted(source_number(i) for i in item.contradicting_ids),
        )
        for item in statements
    ]


def statement_notes(item: Statement, language: str = SOURCE) -> str:
    """"Fact · evidence: medium · E4"."""
    t = Texts(language)
    level = t(STRENGTH_NAMES[item.strength])
    if item.strength != "insufficient":
        level = t("доказательность {name}", name=level)
    notes = [item.kind, level, ", ".join(item.evidence_ids)]
    if item.contradicting:
        notes.append(t("есть противоречащие данные"))
    return " · ".join(notes)


def _numbers(refs: list[SourceRef]) -> str:
    return " ".join(f"[{n}]" for n in dict.fromkeys(source_number(r.source_id) for r in refs))


def with_numbers(text: str) -> str:
    """Internal numbers such as S4 are shown to the reader as [4]."""
    return re.sub(r"\bS(\d+)\b", r"[\1]", text)


def format_date(value: str) -> str:
    """2026-05-01 → 01.05.2026. An unknown format is shown as it is."""
    parts = value[:10].split("-")
    return ".".join(reversed(parts)) if len(parts) == 3 else value
