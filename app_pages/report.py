"""Results of a research run."""

from collections import Counter
from functools import partial

import pandas as pd
import streamlit as st

from research.errors import InputError
from research.export.document import (
    RELIABILITY_NAMES,
    STRENGTH_NAMES,
    TYPE_NAMES,
    source_number,
    with_numbers,
)
from research.schemas import Report
from ui.charts import GROUP, level_bars
from ui.data import export_file, load_report, options_of, repeat
from ui.render import AGAINST, FOR, PARTLY, show_quotes, show_section, strength_badge
from ui.text import duration, language, link, plain, t, texts

SOURCE_TYPES = {
    "official": "Официальный", "academic": "Научный", "analyst": "Аналитика", "media": "СМИ",
    "company": "Компания", "blog": "Блог", "other": "Другое",
}
TEXT_WIDTH = 760  # longer lines are hard to read
TITLE_WIDTH = 1080


def show_header(report: Report, report_id: str) -> None:
    plan, run = report.plan, report.run
    st.title(plain(plan.research_topic), anchor=False, width=TITLE_WIDTH)
    details = [texts().date(report.created_at.astimezone(), time=True),
               texts().assumption(plan.scope.geography), texts().assumption(plan.scope.time_period)]
    if run:
        details += [duration(run.seconds), f"${run.cost_usd:.2f}"]
    st.caption(plain(" · ".join(details)))

    with st.container(horizontal=True):
        for name, extension, mime in (("PDF", "pdf", "application/pdf"),
                                      ("Markdown", "md", "text/markdown")):
            st.download_button(
                name, partial(export_file, report_id, extension, language()),
                f"research_{report_id}.{extension}", mime,
                icon=":material/download:", on_click="ignore",
            )
        if st.button(t("Повторить исследование"), icon=":material/replay:"):
            repeat(options_of(report))


def show_warnings(report: Report) -> None:
    run = report.run
    if report.notice:
        st.warning(plain(texts().note(report.notice)))
    if run and run.warnings:
        st.warning("\n".join(f"- {plain(texts().note(w))}" for w in run.warnings), title=t("Данных не хватает"))


def show_numbers(report: Report) -> None:
    items = report.analysis.evidence_map
    solid = sum(item.evidence_strength in ("high", "medium") for item in items)
    with st.grid(4, min_column_width=140):
        st.metric(t("Источников"), len(report.sources))
        st.metric(t("Утверждений"), len(report.claims),
                  help=t("Извлечены из источников, у каждого есть проверенная цитата."))
        st.metric(t("Подтверждено"), t("{solid} из {total}", solid=solid, total=len(items)),
                  help=t("Сколько сопоставленных утверждений и гипотез имеют высокую или среднюю "
                         "доказательность."))
        st.metric(t("Спорных"), sum(bool(i.contradicting_sources) for i in items),
                  help=t("Источники говорят и за, и против."))


def show_evidence(report: Report) -> None:
    directions = {q.id: q.direction for q in report.plan.research_questions}
    items = report.analysis.evidence_map
    if not items:
        st.info(t("Источники не дали утверждений, которые можно сопоставить."))
        return

    names = {key: t(name) for key, name in STRENGTH_NAMES.items()}
    counts = Counter((directions.get(i.question_id, t("Гипотезы")), i.evidence_strength) for i in items)
    groups = [g for g in [*directions.values(), t("Гипотезы")] if any(k[0] == g for k in counts)]
    st.subheader(t("Насколько подтверждены направления"), anchor=False)
    level_bars(
        pd.DataFrame([
            {GROUP: group} | {n: counts[group, key] for key, n in names.items()}
            for group in dict.fromkeys(groups)
        ]),
        list(names.values()),
        alt=t("Число утверждений по направлениям и уровню доказательности. Те же данные в таблице"),
    )

    st.subheader(t("Утверждения и доказательства"), anchor=False)
    levels = st.pills(t("Доказательность"), list(STRENGTH_NAMES), selection_mode="multi",
                      format_func=names.get)
    disputed = st.toggle(t("Только спорные"))
    shown = [i for i in items if (not levels or i.evidence_strength in levels)
             and (not disputed or i.contradicting_sources)]
    if not shown:
        st.info(t("Под такой фильтр ничего не подходит."))
        return
    table = pd.DataFrame([
        {
            "№": item.id,
            t("Утверждение"): item.claim,
            t("Направление"): directions.get(item.question_id, t("Гипотеза")),
            t("Тип"): t(TYPE_NAMES[item.claim_type]),
            t("Доказательность"): names[item.evidence_strength],
            t("За"): len(item.supporting_sources),
            t("Против"): len(item.contradicting_sources),
        }
        for item in shown
    ])
    st.caption(t("Нажмите на строку, чтобы увидеть цитаты под таблицей."))
    event = st.dataframe(
        table, hide_index=True, on_select="rerun", selection_mode="single-cell",
        height=min(400, 38 + 35 * len(shown)), alt=t("Утверждения и уровень их доказательности"),
        # Another filter means another table: the old selection does not apply to it.
        key=f"evidence_{'-'.join(levels)}_{disputed}",
        column_config={t("Утверждение"): st.column_config.TextColumn(width="large")},
    )
    cells = event.selection.cells
    item = shown[cells[0][0] if cells else 0]
    urls = {source_number(s.id): s.url for s in report.sources}
    with st.container(border=True):
        st.markdown(f"**{item.id}\\.** {plain(item.claim)}")
        st.markdown(f":gray-badge[{t(TYPE_NAMES[item.claim_type])}] "
                    f"{strength_badge(item.evidence_strength)}")
        st.caption(plain(with_numbers(texts().note(item.explanation))))
        show_quotes(item.supporting_sources, urls, FOR)
        show_quotes(item.contradicting_sources, urls, AGAINST)
        show_quotes(item.partial_sources, urls, PARTLY)


def show_sources(report: Report) -> None:
    sources = report.sources
    kinds = {s.id: t(SOURCE_TYPES[s.quality.source_type]) if s.quality else t("Не оценён")
             for s in sources}
    names = {key: t(name) for key, name in RELIABILITY_NAMES.items()}
    counts = Counter((kinds[s.id], s.reliability) for s in sources)
    st.subheader(t("Надёжность по типам источников"), anchor=False)
    level_bars(
        pd.DataFrame([
            {GROUP: kind} | {n: counts[kind, key] for key, n in names.items()}
            for kind, _ in Counter(kinds.values()).most_common()
        ]),
        list(names.values()),
        alt=t("Число источников по типу и надёжности. Те же данные в таблице"),
    )
    st.subheader(t("Список источников"), anchor=False)
    st.caption(t("Нажмите на строку, чтобы увидеть оценку источника под таблицей."))
    event = st.dataframe(
        pd.DataFrame([
            {
                "№": source_number(s.id),
                t("Источник"): s.title,
                t("Страница"): s.url,
                t("Тип"): kinds[s.id],
                t("Надёжность"): names[s.reliability],
                t("Дата"): texts().iso_date(s.published_date) if s.published_date else t("не указана"),
            }
            for s in sources
        ]),
        hide_index=True, on_select="rerun", selection_mode="single-cell", key="sources",
        alt=t("Источники, их тип, надёжность и дата"),
        column_config={
            t("Источник"): st.column_config.TextColumn(width="large"),
            t("Страница"): st.column_config.LinkColumn(
                display_text=r"https?://(?:www\.)?([^/]+)", width="medium"),
        },
    )
    if not sources:
        return
    cells = event.selection.cells
    source = sources[cells[0][0] if cells else 0]
    with st.container(border=True):
        st.markdown(f"**{source_number(source.id)}\\.** {link(source.title, source.url)}")
        st.markdown(f"{t('Надёжность {name}', name=names[source.reliability])}\\. "
                    f"{plain(texts().reasons(source.reliability_reason))}")
        notes = [t("просмотрено {day}", day=texts().date(source.accessed_at.astimezone()))]
        if source.quality:
            notes = [n for n in (source.quality.author, source.quality.publisher) if n] + notes
        if source.truncated:
            notes.append(t("прочитано не полностью"))
        st.caption(plain(" · ".join(notes)))


report_id = st.query_params.get("id", "")
try:
    report = load_report(report_id)
except InputError as error:
    st.error(texts().note(str(error)))
    if st.button(t("Открыть историю"), icon=":material/history:"):
        st.switch_page("app_pages/history.py")
    st.stop()

with st.container(key="hero"):
    show_header(report, report_id)
with st.container(key="numbers"):
    show_numbers(report)
show_warnings(report)

findings, evidence, sources, contradictions, limits, overview = st.tabs([
    t("Выводы"), t("Evidence Mapping"), t("Источники"), t("Противоречия"), t("Ограничения"), t("Обзор и прогнозы"),
])
with findings:
    st.header(t("Executive Summary"), anchor=False)
    # The table of numbers from this section is already shown as tiles above.
    show_section(report, "summary", limit=-2, margin_quotes=True)
    st.header(t("Key Findings"), anchor=False)
    show_section(report, "key_findings", margin_quotes=True)
    st.header(t("Финальные выводы"), anchor=False)
    show_section(report, "conclusions", margin_quotes=True)
with evidence:
    show_evidence(report)
with sources:
    show_sources(report)
with contradictions, st.container(width=TEXT_WIDTH):
    show_section(report, "contradictions")
with limits, st.container(width=TEXT_WIDTH):
    show_section(report, "limitations")
with overview, st.container(width=TEXT_WIDTH):
    st.header(t("Обзор темы"), anchor=False)
    show_section(report, "overview")
    st.header(t("Прогнозы"), anchor=False)
    show_section(report, "outlook")
