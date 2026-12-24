"""Home page: topic, options and launch."""

from datetime import date

import streamlit as st

from research.errors import ResearchError
from research.jobs import current_job, start_job
from research.options import DEPTHS, period_choices
from research.schemas import ResearchOptions
from research.storage import report_ids
from research.validation import MAX_TOPIC_LENGTH
from ui.data import find_specimen, report_language
from ui.render import show_quotes
from ui.text import language, plain, t, texts

AUTO = "Определить по теме"
GEOGRAPHIES = ["Весь мир", "Европейский союз", "Европа", "США", "Азия", "Латинская Америка"]

state = st.session_state
# A repeated run or a suggestion from the planner: fill in the form before it is shown.
if options := state.pop("prefill", None):
    state.topic = options.topic
    state.depth = options.depth
    state.geography = options.geography or AUTO
    state.period = options.period or AUTO
    state.repeated = True

running = current_job()
missing = state.settings.missing_keys()
label = texts()  # the language is fixed here: options and their selected values are shown alike


saved = report_ids()
# The latest report in the language of the site; older ones may be written in another.
shown = next((n for n in saved[:20] if report_language(n) == language()), saved[0] if saved else None)
specimen = find_specimen(shown) if shown else None

with st.container(key="top"):
    intro, number = st.columns([2, 1]) if specimen else (st.container(), None)
with intro, st.container(key="hero", height="stretch"):
    st.title(t("Ответ, который можно проверить до последней цитаты"), anchor=False)
    with st.container(key="lede"):
        st.markdown(t("Задайте вопрос. Программа найдёт источники, сверит их между собой "
                      "и соберёт отчёт."))
if specimen:
    with number, st.container(key="number", height="stretch"):
        st.metric(t("Утверждений с цитатами в последнем отчёте"), specimen["claims"])

main, side = st.columns([7, 5]) if specimen else (st.container(), None)
with main:
    if missing:
        st.warning(t("Впишите в файл .env: {keys}. До этого запуск невозможен.",
                     keys=", ".join(missing)),
                   title=t("Не заполнены ключи"))
    if running:
        st.info(plain(running.options.topic), title=t("Уже идёт исследование"))
        if st.button(t("Посмотреть ход"), icon=":material/pending:"):
            st.switch_page("app_pages/research.py", query_params={"job": running.id})
    elif state.pop("repeated", False):
        st.caption(t("Параметры подставлены из прошлого исследования. Их можно изменить."))

    with st.container(border=True, key="form"):
        st.text_area(
            t("Тема исследования"), key="topic", persist_state="session", max_chars=MAX_TOPIC_LENGTH,
            placeholder=t("Насколько перспективен рынок AI-агентов в Европе в ближайшие 3–5 лет?"),
            help=t("Лучше всего работает конкретный вопрос."),
        )
        st.segmented_control(
            t("Глубина исследования"), list(DEPTHS), default=None if "depth" in state else "standard",
            required=True, key="depth", persist_state="session",
            format_func=lambda depth: label(DEPTHS[depth].name),
        )
        limits = DEPTHS[state.depth]
        st.caption(t("До {sources} источников, примерно \\${cost} и до {credits} бесплатных "
                     "кредитов Tavily.", sources=limits.max_sources,
                     cost=f"{limits.cost_usd:.2f}", credits=limits.credits))

        geography, period = st.columns(2)
        geography.selectbox(
            t("География"), [AUTO, *GEOGRAPHIES], key="geography", persist_state="session",
            format_func=label,
            accept_new_options=True, placeholder=t("Выберите или впишите"),
            help=t("Можно вписать свою страну или регион."),
        )
        period.selectbox(
            t("Период"), [AUTO, *period_choices(date.today())], key="period",
            persist_state="session", format_func=label, accept_new_options=True,
            placeholder=t("Выберите или впишите"),
            help=t("Можно вписать свои годы."),
        )
        started = st.button(
            t("Start Research"), key="start", type="primary", icon=":material/play_arrow:", width="stretch",
            disabled=bool(missing or running),
        )

    if started:
        chosen = ResearchOptions(
            topic=state.topic or "",
            depth=state.depth,
            geography=None if state.geography in (None, AUTO) else t(state.geography),
            period=None if state.period in (None, AUTO) else state.period,
            language=language(),  # the answer follows the site, not the question
        )
        try:
            job = start_job(chosen, state.settings)
        except ResearchError as error:
            st.error(plain(texts().note(str(error))))
        else:
            st.switch_page("app_pages/research.py", query_params={"job": job.id})

# A real quote from the latest report shows what the result looks like.
if specimen:
    with side, st.container(key="quote", height="stretch"):
        show_quotes([specimen["quote"]], specimen["urls"], "")
        with st.container():
            st.caption(t("На неё опирается вывод:"))
            st.markdown(plain(specimen["text"]))
            if st.button(t("Открыть отчёт"), icon=":material/arrow_forward:", icon_position="right"):
                st.switch_page("app_pages/report.py", query_params={"id": shown})
