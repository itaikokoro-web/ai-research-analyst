"""Подготовка текста к показу."""

import re

from research.options import DEPTHS
from research.schemas import ResearchOptions


def plain(text: str) -> str:
    """Чужой текст не должен стать разметкой: ссылкой, картинкой, формулой или значком."""
    text = re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~$:])", r"\\\1", " ".join(text.split()))
    return text.replace("&", "&amp;")


def link(label: str, url: str) -> str:
    """Ссылка на страницу. Адрес приходит из поиска, поэтому разрешены только http и https."""
    if not re.match(r"https?://", url, re.IGNORECASE):
        return plain(label)
    for char, code in ((" ", "%20"), ("(", "%28"), (")", "%29"), ("<", "%3C"), (">", "%3E")):
        url = url.replace(char, code)
    return f"[{plain(label)}]({url})"


def describe_options(options: ResearchOptions) -> str:
    return " · ".join([
        options.geography or "география по теме",
        options.period or "период по теме",
        f"{DEPTHS[options.depth].name.lower()} исследование",
    ])


def duration(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} мин {rest:02d} с" if minutes else f"{rest} с"
