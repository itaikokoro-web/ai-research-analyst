"""History: saved reports."""

import streamlit as st

from research.errors import InputError
from research.storage import report_ids
from ui.data import load_summary, repeat
from ui.text import plain, t, texts

PER_PAGE = 10

with st.container(key="hero"):
    st.title(t("История исследований"), anchor=False)

st.space("small")
with st.container():
    reports, broken = [], 0
    for report_id in report_ids():
        try:
            reports.append(load_summary(report_id))
        except InputError:
            broken += 1

    if broken:
        st.caption(t("Не удалось прочитать файлов: {count}.", count=broken))
    if not reports:
        st.info(t("Здесь появятся отчёты завершённых исследований."))
        if st.button(t("Новое исследование"), type="primary", icon=":material/add:"):
            st.switch_page("app_pages/home.py")
        st.stop()

    words = st.text_input(t("Поиск по теме"), icon=":material/search:", placeholder=t("Например: рынок"))
    found = [r for r in reports if words.strip().casefold() in r["topic"].casefold()]
    st.caption(t("Отчётов: {count}", count=len(found)))

    pages = max(1, -(-len(found) // PER_PAGE))
    page = st.pagination(pages) if pages > 1 else 1
    for item in found[(page - 1) * PER_PAGE : page * PER_PAGE]:
        with st.container(key=f"row_{item['id']}", horizontal=True, vertical_alignment="center"):
            info = st.container(gap="xsmall", width="stretch")
            info.subheader(plain(item["topic"]), anchor=False)
            details = [
                texts().date(item["created_at"].astimezone(), time=True),
                texts().assumption(item["scope"]),
                t("источников: {count}", count=item["sources"]),
                t("утверждений: {count}", count=item["claims"]),
            ]
            if item["cost_usd"] is not None:
                details.append(f"${item['cost_usd']:.2f}")
            info.caption(plain(" · ".join(details)))
            with st.container(horizontal=True, width="content"):
                if st.button(t("Открыть отчёт"), key=f"open_{item['id']}", icon=":material/description:"):
                    st.switch_page("app_pages/report.py", query_params={"id": item["id"]})
                if st.button(t("Повторить"), key=f"repeat_{item['id']}", type="tertiary",
                             icon=":material/replay:"):
                    repeat(item["options"])
