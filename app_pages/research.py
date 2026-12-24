"""Ход исследования: этап, счётчики, предупреждения."""

import streamlit as st

from research.jobs import Job, current_job, get_job
from research.progress import STAGES
from ui.data import repeat
from ui.text import describe_options, duration, plain

REFRESH_SECONDS = 2


def show_stages(job: Job) -> None:
    names = list(STAGES)
    current = names.index(job.progress.stage or names[0])
    done = len(names) if job.status == "done" else current
    if job.is_running:
        text = f"Этап {current + 1} из {len(names)}: {STAGES[names[current]]}"
        st.progress(done / len(names), text=text)
    for index, name in enumerate(names):
        if index < done:
            line = f":green[:material/check_circle:] {STAGES[name]}"
        elif index > current:
            line = f":gray[:material/radio_button_unchecked: {STAGES[name]}]"
        elif job.is_running:
            line = f":primary[:material/pending:] **{STAGES[name]}** — выполняется"
        else:
            line = f":red[:material/cancel:] **{STAGES[name]}** — прервано"
        st.markdown(line)


def show_counts(job: Job) -> None:
    progress = job.progress
    values = [
        ("Найдено страниц", progress.pages_found, "Без дублей, до отбора."),
        ("Отобрано источников", progress.sources, "Страницы, которые программа читает целиком."),
        ("Утверждений", progress.claims,
         "Проанализированные утверждения, цитаты которых найдены в источнике."),
    ]
    with st.container(key="numbers"), st.grid(4, min_column_width=140):
        for label, value, hint in values:
            st.metric(label, "—" if value is None else value, help=hint)
        st.metric("Расходы Claude", f"${job.llm.total_cost_usd:.3f}")


def show_plan(job: Job) -> None:
    plan = job.progress.plan
    if plan is None:
        return
    with st.expander("План исследования", icon=":material/checklist:"):
        st.caption(plain(f"{plan.scope.geography} · {plan.scope.time_period} · "
                         f"{plan.scope.industry}"))
        for question in plan.research_questions:
            st.markdown(f"**{plain(question.direction)}\\.** {plain(question.text)}")


@st.fragment(run_every=REFRESH_SECONDS)
def follow(job: Job) -> None:
    if not job.is_running:
        st.rerun()  # вся страница: показать итог и убрать автообновление
    show(job)


def show(job: Job) -> None:
    show_counts(job)
    stages, notes = st.columns([3, 2])
    with stages, st.container(key="stages", height="stretch"):
        st.subheader("Этапы", anchor=False)
        show_stages(job)
    with notes, st.container(key="notes", height="stretch"):
        st.subheader("Предупреждения", anchor=False)
        for message in list(job.progress.warnings):
            st.warning(plain(message))
        if not job.progress.warnings:
            st.caption("Пока нет. Здесь появятся сообщения о нехватке данных."
                       if job.is_running else "Предупреждений не было.")
    show_plan(job)


# Из меню страница открывается без номера в адресе, поэтому помним, за чем следили.
job = (
    get_job(st.query_params.get("job")) or current_job()
    or get_job(st.session_state.get("following"))
)
if job is None:
    with st.container(key="hero"):
        st.title("Ход исследования", anchor=False)
    st.info("Сейчас ничего не выполняется. Готовые отчёты лежат в истории.")
    if st.button("Новое исследование", type="primary"):
        st.switch_page("app_pages/home.py")
    st.stop()

# Следили за выполнением, и оно закончилось: сразу открываем результат.
if job.status == "done" and st.session_state.get("following") == job.id:
    del st.session_state.following
    st.switch_page("app_pages/report.py", query_params={"id": job.report_id})

with st.container(key="hero"):
    st.title(plain(job.options.topic), anchor=False)
    st.caption(plain(describe_options(job.options)))
    if job.is_running:
        st.session_state.following = job.id
        stopping = job.progress.stop.is_set()
        if st.button("Останавливается…" if stopping else "Остановить",
                     icon=":material/stop_circle:", disabled=stopping,
                     help="Уже отправленные запросы завершатся и будут оплачены."):
            job.stop()
            st.rerun()

if job.is_running:
    follow(job)
else:
    spent = f"Время: {duration(job.seconds)}, расходы: \\${job.llm.total_cost_usd:.3f}."
    if job.status == "done":
        st.success(spent, title="Исследование завершено")
        if st.button("Открыть отчёт", type="primary", icon=":material/description:"):
            st.switch_page("app_pages/report.py", query_params={"id": job.report_id})
    elif job.status == "stopped":
        st.info(spent, title="Исследование остановлено")
    else:
        st.error(f"{plain(job.error)} {spent}", title="Исследование не завершено")
        if job.suggestions:
            st.markdown("Можно сформулировать так:")
        for index, text in enumerate(job.suggestions):
            if st.button(plain(text), key=f"suggestion_{index}", icon=":material/edit:"):
                repeat(job.options.model_copy(update={"topic": text}))
    if st.button("Повторить исследование", icon=":material/replay:"):
        repeat(job.options)
    show(job)
