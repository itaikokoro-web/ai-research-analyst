"""Результаты исследования."""

from collections import Counter

import pandas as pd
import streamlit as st

from research.errors import InputError
from research.export.document import (
    RELIABILITY_NAMES,
    STRENGTH_NAMES,
    TYPE_NAMES,
    format_date,
    source_number,
    with_numbers,
)
from research.schemas import Report
from research.storage import report_file
from ui.charts import level_bars
from ui.data import load_report, options_of, repeat
from ui.render import show_quotes, show_section, strength_badge
from ui.text import duration, link, plain

SOURCE_TYPES = {
    "official": "Официальный", "academic": "Научный", "analyst": "Аналитика", "media": "СМИ",
    "company": "Компания", "blog": "Блог", "other": "Другое",
}
TEXT_WIDTH = 760  # строки длиннее трудно читать
TITLE_WIDTH = 1080


def show_header(report: Report, report_id: str) -> None:
    plan, run = report.plan, report.run
    st.title(plain(plan.research_topic), anchor=False, width=TITLE_WIDTH)
    details = [f"{report.created_at.astimezone():%d.%m.%Y %H:%M}", plan.scope.geography,
               plan.scope.time_period]
    if run:
        details += [duration(run.seconds), f"${run.cost_usd:.2f}"]
    st.caption(plain(" · ".join(details)))

    with st.container(horizontal=True):
        for name, extension, mime in (("PDF", "pdf", "application/pdf"),
                                      ("Markdown", "md", "text/markdown")):
            data = report_file(report_id, extension)
            st.download_button(
                name, data or b"", f"research_{report_id}.{extension}", mime,
                icon=":material/download:", disabled=data is None, on_click="ignore",
                help=None if data else "Файл не создан, причина записана в logs/app.log.",
            )
        if st.button("Повторить исследование", icon=":material/replay:"):
            repeat(options_of(report))


def show_warnings(report: Report) -> None:
    run = report.run
    if report.notice:
        st.warning(plain(report.notice))
    if run and run.warnings:
        st.warning("\n".join(f"- {plain(w)}" for w in run.warnings), title="Данных не хватает")


def show_numbers(report: Report) -> None:
    items = report.analysis.evidence_map
    solid = sum(item.evidence_strength in ("high", "medium") for item in items)
    with st.grid(4, min_column_width=140):
        st.metric("Источников", len(report.sources))
        st.metric("Утверждений", len(report.claims),
                  help="Извлечены из источников, у каждого есть проверенная цитата.")
        st.metric("Подтверждено", f"{solid} из {len(items)}",
                  help="Сколько сопоставленных утверждений и гипотез имеют высокую или среднюю "
                       "доказательность.")
        st.metric("Спорных", sum(bool(i.contradicting_sources) for i in items),
                  help="Источники говорят и за, и против.")


def show_evidence(report: Report) -> None:
    directions = {q.id: q.direction for q in report.plan.research_questions}
    items = report.analysis.evidence_map
    if not items:
        st.info("Источники не дали утверждений, которые можно сопоставить.")
        return

    counts = Counter((directions.get(i.question_id, "Гипотезы"), i.evidence_strength) for i in items)
    groups = [g for g in [*directions.values(), "Гипотезы"] if any(k[0] == g for k in counts)]
    st.subheader("Насколько подтверждены направления", anchor=False)
    level_bars(
        pd.DataFrame([
            {"Группа": group} | {n: counts[group, key] for key, n in STRENGTH_NAMES.items()}
            for group in dict.fromkeys(groups)
        ]),
        list(STRENGTH_NAMES.values()),
        alt="Число утверждений по направлениям и уровню доказательности. Те же данные в таблице",
    )

    st.subheader("Утверждения и доказательства", anchor=False)
    levels = st.pills("Доказательность", list(STRENGTH_NAMES), selection_mode="multi",
                      format_func=STRENGTH_NAMES.get)
    disputed = st.toggle("Только спорные")
    shown = [i for i in items if (not levels or i.evidence_strength in levels)
             and (not disputed or i.contradicting_sources)]
    if not shown:
        st.info("Под такой фильтр ничего не подходит.")
        return
    table = pd.DataFrame([
        {
            "№": item.id,
            "Утверждение": item.claim,
            "Направление": directions.get(item.question_id, "Гипотеза"),
            "Тип": TYPE_NAMES[item.claim_type],
            "Доказательность": STRENGTH_NAMES[item.evidence_strength],
            "За": len(item.supporting_sources),
            "Против": len(item.contradicting_sources),
        }
        for item in shown
    ])
    st.caption("Нажмите на строку, чтобы увидеть цитаты под таблицей.")
    event = st.dataframe(
        table, hide_index=True, on_select="rerun", selection_mode="single-cell",
        height=min(400, 38 + 35 * len(shown)), alt="Утверждения и уровень их доказательности",
        # Другой фильтр — другая таблица: старый выбор к ней не относится.
        key=f"evidence_{'-'.join(levels)}_{disputed}",
        column_config={"Утверждение": st.column_config.TextColumn(width="large")},
    )
    cells = event.selection.cells
    item = shown[cells[0][0] if cells else 0]
    urls = {source_number(s.id): s.url for s in report.sources}
    with st.container(border=True):
        st.markdown(f"**{item.id}\\.** {plain(item.claim)}")
        st.markdown(f":gray-badge[{TYPE_NAMES[item.claim_type]}] "
                    f"{strength_badge(item.evidence_strength)}")
        st.caption(plain(with_numbers(item.explanation)))
        show_quotes(item.supporting_sources, urls, "За")
        show_quotes(item.contradicting_sources, urls, "Против")


def show_sources(report: Report) -> None:
    sources = report.sources
    kinds = {s.id: SOURCE_TYPES[s.quality.source_type] if s.quality else "Не оценён"
             for s in sources}
    counts = Counter((kinds[s.id], s.reliability) for s in sources)
    st.subheader("Надёжность по типам источников", anchor=False)
    level_bars(
        pd.DataFrame([
            {"Группа": kind} | {n: counts[kind, key] for key, n in RELIABILITY_NAMES.items()}
            for kind, _ in Counter(kinds.values()).most_common()
        ]),
        list(RELIABILITY_NAMES.values()),
        alt="Число источников по типу и надёжности. Те же данные в таблице",
    )
    st.subheader("Список источников", anchor=False)
    st.caption("Нажмите на строку, чтобы увидеть оценку источника под таблицей.")
    event = st.dataframe(
        pd.DataFrame([
            {
                "№": source_number(s.id),
                "Источник": s.title,
                "Страница": s.url,
                "Тип": kinds[s.id],
                "Надёжность": RELIABILITY_NAMES[s.reliability],
                "Дата": format_date(s.published_date) if s.published_date else "не указана",
            }
            for s in sources
        ]),
        hide_index=True, on_select="rerun", selection_mode="single-cell", key="sources",
        alt="Источники, их тип, надёжность и дата",
        column_config={
            "Источник": st.column_config.TextColumn(width="large"),
            "Страница": st.column_config.LinkColumn(
                display_text=r"https?://(?:www\.)?([^/]+)", width="medium"),
        },
    )
    if not sources:
        return
    cells = event.selection.cells
    source = sources[cells[0][0] if cells else 0]
    with st.container(border=True):
        st.markdown(f"**{source_number(source.id)}\\.** {link(source.title, source.url)}")
        st.markdown(f"Надёжность {RELIABILITY_NAMES[source.reliability]}\\. "
                    f"{plain(with_numbers(source.reliability_reason))}")
        notes = [f"просмотрено {source.accessed_at.astimezone():%d.%m.%Y}"]
        if source.quality:
            notes = [n for n in (source.quality.author, source.quality.publisher) if n] + notes
        if source.truncated:
            notes.append("прочитано не полностью")
        st.caption(plain(" · ".join(notes)))


report_id = st.query_params.get("id", "")
try:
    report = load_report(report_id)
except InputError as error:
    st.error(str(error))
    if st.button("Открыть историю", icon=":material/history:"):
        st.switch_page("app_pages/history.py")
    st.stop()

with st.container(key="hero"):
    show_header(report, report_id)
with st.container(key="numbers"):
    show_numbers(report)
show_warnings(report)

findings, evidence, sources, contradictions, limits, overview = st.tabs([
    "Выводы", "Evidence Mapping", "Источники", "Противоречия", "Ограничения", "Обзор и прогнозы",
])
with findings:
    st.header("Executive Summary", anchor=False)
    # Таблица с числами из этого раздела уже показана карточками выше.
    show_section(report, "summary", limit=-2, margin_quotes=True)
    st.header("Key Findings", anchor=False)
    show_section(report, "key_findings", margin_quotes=True)
    st.header("Финальные выводы", anchor=False)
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
    st.header("Обзор темы", anchor=False)
    show_section(report, "overview")
    st.header("Прогнозы", anchor=False)
    show_section(report, "outlook")
