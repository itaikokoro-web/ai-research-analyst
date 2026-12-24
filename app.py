"""User interface. Start with: python -m streamlit run app.py

Only the common frame is here: settings and menu. Pages live in app_pages/, and all research
logic is in the research package.
"""

import streamlit as st

from research.config import load_settings
from research.errors import ConfigError
from research.jobs import current_job
from research.logging_setup import setup_logging
from ui.style import apply_style, language_switch
from ui.text import t, texts

st.set_page_config(page_icon=":material/query_stats:", layout="wide")
apply_style()
language_switch()

page = st.navigation(
    [
        st.Page("app_pages/home.py", title=t("Новое исследование"), icon=":material/add:",
                url_path="new", default=True, help=t("Выбрать тему и запустить исследование.")),
        # While nothing is running, there is no reason to lead to this page.
        st.Page("app_pages/research.py", title=t("Ход исследования"), icon=":material/pending:",
                url_path="research", visibility="visible" if current_job() else "hidden",
                help=t("Текущий этап, найденные источники и предупреждения.")),
        st.Page("app_pages/history.py", title=t("История"), icon=":material/history:",
                url_path="history", help=t("Прошлые исследования и их отчёты.")),
        st.Page("app_pages/report.py", title=t("Отчёт"), icon=":material/description:",
                url_path="report", visibility="hidden", help=t("Результаты одного исследования.")),
    ],
    position="top",
)

try:
    st.session_state.settings = load_settings()
except ConfigError as error:
    st.error(texts().note(str(error)), title=t("Ошибка в настройках"))
    st.stop()

setup_logging(st.session_state.settings.log_level)
page.run()
