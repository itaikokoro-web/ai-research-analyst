"""Чтение сохранённых отчётов и переход к повтору исследования."""

import streamlit as st

from research import storage
from research.schemas import Report, ResearchOptions


# Отчёт после сохранения не меняется, поэтому кешу не нужен срок.
@st.cache_data(max_entries=20, show_spinner=False)
def load_report(report_id: str) -> Report:
    return storage.load_report(report_id)


@st.cache_data(max_entries=500, show_spinner=False)
def load_summary(report_id: str) -> dict:
    """Строка истории: без текстов страниц, чтобы список открывался быстро."""
    report = storage.load_report(report_id)
    return {
        "id": report_id,
        "topic": report.plan.research_topic,
        "created_at": report.created_at,
        "options": options_of(report),
        "scope": f"{report.plan.scope.geography} · {report.plan.scope.time_period}",
        "sources": len(report.sources),
        "claims": len(report.claims),
        "cost_usd": report.run.cost_usd if report.run else None,
    }


def options_of(report: Report) -> ResearchOptions:
    """Параметры для повтора. У отчётов из терминала известна только тема."""
    return report.run.options if report.run else ResearchOptions(topic=report.plan.research_topic)


def repeat(options: ResearchOptions) -> None:
    """Открыть форму с теми же параметрами. Запуск платный, поэтому его жмёт пользователь."""
    st.session_state.prefill = options
    st.switch_page("app_pages/home.py")
