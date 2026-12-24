"""Главная: тема, параметры и запуск."""

from datetime import date

import streamlit as st

from research.errors import ResearchError
from research.jobs import current_job, start_job
from research.options import DEPTHS, period_choices
from research.schemas import ResearchOptions
from research.storage import report_ids
from research.validation import MAX_TOPIC_LENGTH
from ui.data import find_specimen
from ui.render import show_quotes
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


saved = report_ids()
specimen = find_specimen(saved[0]) if saved else None

with st.container(key="top"):
    intro, number = st.columns([2, 1]) if specimen else (st.container(), None)
with intro, st.container(key="hero", height="stretch"):
    st.title("Ответ, который можно проверить до последней цитаты", anchor=False)
    with st.container(key="lede"):
        st.markdown("Задайте вопрос. Программа найдёт источники, сверит их между собой "
                    "и соберёт отчёт.")
if specimen:
    with number, st.container(key="number", height="stretch"):
        st.metric("Утверждений с цитатами в последнем отчёте", specimen["claims"])

main, side = st.columns([7, 5]) if specimen else (st.container(), None)
with main:
    if missing:
        st.warning(f"Впишите в файл .env: {', '.join(missing)}. До этого запуск невозможен.",
                   title="Не заполнены ключи")
    if running:
        st.info(plain(running.options.topic), title="Уже идёт исследование")
        if st.button("Посмотреть ход", icon=":material/pending:"):
            st.switch_page("app_pages/research.py", query_params={"job": running.id})
    elif state.pop("repeated", False):
        st.caption("Параметры подставлены из прошлого исследования. Их можно изменить.")

    with st.container(border=True, key="form"):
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
            "Start Research", key="start", type="primary", icon=":material/play_arrow:", width="stretch",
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

# Настоящая цитата из последнего отчёта: видно, что получится в итоге.
if specimen:
    with side, st.container(key="quote", height="stretch"):
        show_quotes([specimen["quote"]], specimen["urls"], "")
        with st.container():
            st.caption("На неё опирается вывод:")
            st.markdown(plain(specimen["text"]))
            if st.button("Открыть отчёт", icon=":material/arrow_forward:", icon_position="right"):
                st.switch_page("app_pages/report.py", query_params={"id": saved[0]})
