"""Research progress: stage, counters, warnings."""

import streamlit as st

from research.jobs import Job, current_job, get_job
from research.progress import STAGES
from ui.data import repeat
from ui.text import describe_options, duration, plain, t, texts

REFRESH_SECONDS = 2


def show_stages(job: Job) -> None:
    names = list(STAGES)
    current = names.index(job.progress.stage or names[0])
    done = len(names) if job.status == "done" else current
    if job.is_running:
        text = t("Этап {number} из {count}: {name}", number=current + 1, count=len(names),
                 name=t(STAGES[names[current]]))
        st.progress(done / len(names), text=text)
    for index, name in enumerate(names):
        stage = t(STAGES[name])
        if index < done:
            line = f":green[:material/check_circle:] {stage}"
        elif index > current:
            line = f":gray[:material/radio_button_unchecked: {stage}]"
        elif job.is_running:
            line = f":primary[:material/pending:] **{stage}** — {t('выполняется')}"
        else:
            line = f":red[:material/cancel:] **{stage}** — {t('прервано')}"
        st.markdown(line)


def show_counts(job: Job) -> None:
    progress = job.progress
    values = [
        (t("Найдено страниц"), progress.pages_found, t("Без дублей, до отбора.")),
        (t("Отобрано источников"), progress.sources, t("Страницы, которые программа читает целиком.")),
        (t("Утверждений"), progress.claims,
         t("Проанализированные утверждения, цитаты которых найдены в источнике.")),
    ]
    with st.container(key="numbers"), st.grid(4, min_column_width=140):
        for label, value, hint in values:
            st.metric(label, "—" if value is None else value, help=hint)
        st.metric(t("Расходы Claude"), f"${job.llm.total_cost_usd:.3f}")


def show_plan(job: Job) -> None:
    plan = job.progress.plan
    if plan is None:
        return
    with st.expander(t("План исследования"), icon=":material/checklist:"):
        scope = plan.scope
        st.caption(plain(texts().assumption(
            f"{scope.geography} · {scope.time_period} · {scope.industry}")))
        for question in plan.research_questions:
            st.markdown(f"**{plain(question.direction)}\\.** {plain(question.text)}")


@st.fragment(run_every=REFRESH_SECONDS)
def follow(job: Job) -> None:
    if not job.is_running:
        st.rerun()  # the whole page: show the outcome and stop refreshing
    show(job)


def show(job: Job) -> None:
    show_counts(job)
    stages, notes = st.columns([3, 2])
    with stages, st.container(key="stages", height="stretch"):
        st.subheader(t("Этапы"), anchor=False)
        show_stages(job)
    with notes, st.container(key="notes", height="stretch"):
        st.subheader(t("Предупреждения"), anchor=False)
        for message in list(job.progress.warnings):
            st.warning(plain(texts().note(message)))
        if not job.progress.warnings:
            st.caption(t("Пока нет. Здесь появятся сообщения о нехватке данных.")
                       if job.is_running else t("Предупреждений не было."))
    show_plan(job)


# The menu opens this page without an ID in the address, so remember which run was watched.
job = (
    get_job(st.query_params.get("job")) or current_job()
    or get_job(st.session_state.get("following"))
)
if job is None:
    with st.container(key="hero"):
        st.title(t("Ход исследования"), anchor=False)
    st.info(t("Сейчас ничего не выполняется. Готовые отчёты лежат в истории."))
    if st.button(t("Новое исследование"), type="primary"):
        st.switch_page("app_pages/home.py")
    st.stop()

# The run being watched has finished: open the result at once.
if job.status == "done" and st.session_state.get("following") == job.id:
    del st.session_state.following
    st.switch_page("app_pages/report.py", query_params={"id": job.report_id})

with st.container(key="hero"):
    st.title(plain(job.options.topic), anchor=False)
    st.caption(plain(describe_options(job.options)))
    if job.is_running:
        st.session_state.following = job.id
        stopping = job.progress.stop.is_set()
        if st.button(t("Останавливается…") if stopping else t("Остановить"),
                     icon=":material/stop_circle:", disabled=stopping,
                     help=t("Уже отправленные запросы завершатся и будут оплачены.")):
            job.stop()
            st.rerun()

if job.is_running:
    follow(job)
else:
    spent = t("Время: {time}, расходы: {cost}.", time=duration(job.seconds),
              cost=f"\\${job.llm.total_cost_usd:.3f}")
    if job.status == "done":
        st.success(spent, title=t("Исследование завершено"))
        if st.button(t("Открыть отчёт"), type="primary", icon=":material/description:"):
            st.switch_page("app_pages/report.py", query_params={"id": job.report_id})
    elif job.status == "stopped":
        st.info(spent, title=t("Исследование остановлено"))
    else:
        st.error(f"{plain(texts().note(job.error))} {spent}", title=t("Исследование не завершено"))
        if job.suggestions:
            st.markdown(t("Можно сформулировать так:"))
        for index, text in enumerate(job.suggestions):
            if st.button(plain(text), key=f"suggestion_{index}", icon=":material/edit:"):
                repeat(job.options.model_copy(update={"topic": text}))
    if st.button(t("Повторить исследование"), icon=":material/replay:"):
        repeat(job.options)
    show(job)
