"""Главная: тема, параметры и запуск."""

from datetime import date

import streamlit as st

from research.errors import ResearchError
from research.jobs import current_job, start_job
from research.options import DEPTHS, period_choices
from research.schemas import ResearchOptions
from research.validation import MAX_TOPIC_LENGTH
from ui.text import plain

AUTO = "Определить по теме"
GEOGRAPHIES = ["Весь мир", "Европейский союз", "Европа", "США", "Азия", "Латинская Америка"]

state = st.session_state
# Повтор исследования или подсказка планировщика: заполняем форму до её показа.
if options := state.pop("prefill", None):
    state.topic = options.topic
    state.depth = options.depth
    state.geography = options.geography or AUTO
    state.period = options.period or AUTO
    state.repeated = True

running = current_job()
missing = state.settings.missing_keys()

with st.container(horizontal_alignment="center"), st.container(width=760):
    st.space("medium")
    st.title("AI Research Analyst", anchor=False)
    st.markdown("Находит источники, сверяет их между собой и собирает отчёт, "
                "где у каждого вывода есть цитата.")

    if missing:
        st.warning(f"Впишите в файл .env: {', '.join(missing)}. До этого запуск невозможен.",
                   title="Не заполнены ключи")
    if running:
        st.info(plain(running.options.topic), title="Уже идёт исследование")
        if st.button("Посмотреть ход", icon=":material/pending:"):
            st.switch_page("app_pages/research.py", query_params={"job": running.id})
    elif state.pop("repeated", False):
        st.caption("Параметры подставлены из прошлого исследования. Их можно изменить.")

    with st.container(border=True):
        st.text_area(
            "Тема исследования", key="topic", persist_state="session", max_chars=MAX_TOPIC_LENGTH,
            placeholder="Насколько перспективен рынок AI-агентов в Европе в ближайшие 3–5 лет?",
            help="Лучше всего работает конкретный вопрос.",
        )
        st.segmented_control(
            "Глубина исследования", list(DEPTHS), default=None if "depth" in state else "standard",
            required=True, key="depth", persist_state="session",
            format_func=lambda depth: DEPTHS[depth].name,
        )
        limits = DEPTHS[state.depth]
        st.caption(f"До {limits.max_sources} источников, примерно \\${limits.cost_usd:.2f} "
                   f"и до {limits.credits} бесплатных кредитов Tavily.")

        geography, period = st.columns(2)
        geography.selectbox(
            "География", [AUTO, *GEOGRAPHIES], key="geography", persist_state="session",
            accept_new_options=True, placeholder="Выберите или впишите",
            help="Можно вписать свою страну или регион.",
        )
        period.selectbox(
            "Период", [AUTO, *period_choices(date.today())], key="period",
            persist_state="session", accept_new_options=True, placeholder="Выберите или впишите",
            help="Можно вписать свои годы.",
        )
        started = st.button(
            "Start Research", type="primary", icon=":material/play_arrow:", width="stretch",
            disabled=bool(missing or running),
        )

    if started:
        chosen = ResearchOptions(
            topic=state.topic or "",
            depth=state.depth,
            geography=None if state.geography in (None, AUTO) else state.geography,
            period=None if state.period in (None, AUTO) else state.period,
        )
        try:
            job = start_job(chosen, state.settings)
        except ResearchError as error:
            st.error(plain(str(error)))
        else:
            st.switch_page("app_pages/research.py", query_params={"job": job.id})
