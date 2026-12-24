"""Внешний вид, который нельзя задать в .streamlit/config.toml."""

from pathlib import Path

import streamlit as st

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
    # Только наши собственные файлы: текст страниц и моделей сюда не попадает.
    css = (_ASSETS / "style.css").read_text(encoding="utf-8")
    st.html(f"<style>:root{{{colors}}}\n{css}</style>")
    st.logo(_ASSETS / f"logo-{theme}.svg", size="large")
