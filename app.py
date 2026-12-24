"""Пользовательский интерфейс. Запуск: python -m streamlit run app.py

Здесь только общая рамка: настройки и меню. Страницы лежат в app_pages/, вся логика
исследования — в пакете research.
"""

import streamlit as st

from research.config import load_settings
from research.errors import ConfigError
from research.jobs import current_job
from research.logging_setup import setup_logging
from ui.style import apply_style

st.set_page_config(page_icon=":material/query_stats:", layout="wide")
apply_style()

page = st.navigation(
    [
        st.Page("app_pages/home.py", title="Новое исследование", icon=":material/add:",
                url_path="new", default=True, help="Выбрать тему и запустить исследование."),
        # Пока ничего не запущено, вести на эту страницу незачем.
        st.Page("app_pages/research.py", title="Ход исследования", icon=":material/pending:",
                url_path="research", visibility="visible" if current_job() else "hidden",
                help="Текущий этап, найденные источники и предупреждения."),
        st.Page("app_pages/history.py", title="История", icon=":material/history:",
                url_path="history", help="Прошлые исследования и их отчёты."),
        st.Page("app_pages/report.py", title="Отчёт", icon=":material/description:",
                url_path="report", visibility="hidden", help="Результаты одного исследования."),
    ],
    position="top",
)

try:
    st.session_state.settings = load_settings()
except ConfigError as error:
    st.error(str(error), title="Ошибка в настройках")
    st.stop()

setup_logging(st.session_state.settings.log_level)
page.run()
