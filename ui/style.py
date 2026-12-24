"""Appearance that cannot be set in .streamlit/config.toml."""

from pathlib import Path

import streamlit as st

from research.i18n import LANGUAGES
from ui.text import language, t

_ASSETS = Path(__file__).parent / "assets"
_COLORS = {
    "light": {"page": "#F5F2FA", "tile": "#FFFFFF", "ink": "#1D1833", "soft": "#4A4366",
              "lilac": "#D3CCFF", "lilac-end": "#FFD3BA", "peach": "#FFD3BA", "blue": "#CBE6FF",
              "strong": "#1D1833", "on-strong": "#FFFFFF", "strong-hover": "#3A3163",
              "glass": "rgb(255 255 255 / .55)"},
    "dark": {"page": "#14111F", "tile": "#1F1B2E", "ink": "#F3F0FB", "soft": "#CBC4E0",
             "lilac": "#3D3570", "lilac-end": "#6B4552", "peach": "#6A4639", "blue": "#26435F",
             "strong": "#D3CCFF", "on-strong": "#1D1833", "strong-hover": "#E6E1FF",
             "glass": "rgb(255 255 255 / .12)"},
}


def apply_style() -> None:
    theme = "dark" if st.context.theme.type == "dark" else "light"
    colors = "".join(f"--{name}:{value};" for name, value in _COLORS[theme].items())
    # Only our own files: text from pages and models never gets here.
    css = (_ASSETS / "style.css").read_text(encoding="utf-8")
    st.html(f"<style>:root{{{colors}}}\n{css}</style>")
    st.logo(_ASSETS / f"logo-{theme}.svg", size="large")


def language_switch() -> None:
    """Language switch in the header. style.css sets its place: class st-key-language_bar."""
    if language() not in LANGUAGES:
        return  # APP_LANGUAGE=ru: the source texts, nothing to choose
    with st.container(key="language_bar", width="content"):
        st.segmented_control(
            t("Язык"), list(LANGUAGES), key="language", required=True, persist_state="session",
            default=None if "language" in st.session_state else language(),
            format_func={"en": "EN", "uk": "УКР"}.get, label_visibility="collapsed", size="small",
        )
