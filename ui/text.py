"""Preparing text for display."""

import os
import re

import streamlit as st

from research.i18n import LANGUAGES, SOURCE, Texts
from research.options import DEPTHS
from research.schemas import ResearchOptions


def language() -> str:
    """The user's choice, then APP_LANGUAGE, then the browser language; otherwise English."""
    if chosen := st.session_state.get("language"):
        return chosen
    forced = os.environ.get("APP_LANGUAGE", "").strip().lower()
    if forced in (*LANGUAGES, SOURCE):
        return forced
    return "uk" if (st.context.locale or "").lower().startswith("uk") else "en"


def texts() -> Texts:
    return Texts(language())


def t(source: str, **values) -> str:
    return texts()(source, **values)


def plain(text: str) -> str:
    """Foreign text must not become markup: a link, an image, a formula or an icon."""
    text = re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~$:])", r"\\\1", " ".join(text.split()))
    return text.replace("&", "&amp;")


def link(label: str, url: str) -> str:
    """Link to a page. The address comes from search, so only http and https are allowed."""
    if not re.match(r"https?://", url, re.IGNORECASE):
        return plain(label)
    for char, code in ((" ", "%20"), ("(", "%28"), (")", "%29"), ("<", "%3C"), (">", "%3E")):
        url = url.replace(char, code)
    return f"[{plain(label)}]({url})"


def describe_options(options: ResearchOptions) -> str:
    return " · ".join([
        options.geography or t("география по теме"),
        options.period or t("период по теме"),
        t(f"{DEPTHS[options.depth].name.lower()} исследование"),
    ])


def duration(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    if minutes:
        return t("{minutes} мин {seconds} с", minutes=minutes, seconds=f"{rest:02d}")
    return t("{seconds} с", seconds=rest)
