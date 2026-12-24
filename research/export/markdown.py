"""Document → Markdown."""

import re

from research.export.document import (
    Bullets,
    Document,
    Heading,
    Paragraph,
    Quote,
    Reference,
    Statement,
    Table,
    site_name,
    statement_notes,
)
from research.i18n import Texts


def to_markdown(document: Document) -> str:
    urls = {b.number: b.url for b in document.blocks if isinstance(b, Reference)}
    t = Texts(document.language)
    parts = [f"# {_escape(document.title)}", f"{t('Аналитический отчёт')} · {document.date}"]
    if document.notice:
        parts.append(f"> **{_escape(document.notice)}**")
    parts.append("\n".join(f"- **{name}:** {_escape(value)}" for name, value in document.facts))

    sections = [b.text for b in document.blocks if isinstance(b, Heading) and b.level == 1]
    parts.append(f"**{t('Содержание')}**\n\n" + "\n".join(f"- {_escape(title)}" for title in sections))
    parts += [_render(block, urls, t) for block in document.blocks]
    return "\n\n".join(parts) + "\n"


def _render(block, urls: dict[int, str], t: Texts) -> str:
    match block:
        case Heading():
            return f"{'#' * (block.level + 1)} {_escape(block.text)}"
        case Paragraph():
            return f"*{_escape(block.text)}*" if block.muted else _escape(block.text)
        case Bullets():
            return "\n".join(f"- {_escape(item)}" for item in block.items)
        case Statement():
            links = " ".join(_citation(number, urls) for number in block.sources)
            text = f"{_escape(block.text)} {links}".rstrip()
            if block.contradicting:
                against = " ".join(_citation(number, urls) for number in block.contradicting)
                text += f" ({t('против')}: {against})"
            return f"- {text}<br>\n  <sub>{_escape(statement_notes(block, t.language))}</sub>"
        case Quote():
            label = f"**{t(block.label)}:** " if block.label else ""
            return f"> {label}{t.quote(_escape(block.text))} {_site(block.source, urls)}"
        case Table():
            lines = [block.header, ["---"] * len(block.header), *block.rows]
            return "\n".join(
                "| " + " | ".join(cell if line is lines[1] else _cell(cell) for cell in line) + " |"
                for line in lines
            )
        case Reference():
            details = "<br>\n".join(_escape(line) for line in block.details)
            return f"**[{block.number}]** [{_escape(block.title)}]({_url(block.url)})<br>\n{details}"
    raise TypeError(f"Неизвестный блок: {type(block).__name__}")


def _citation(number: int, urls: dict[int, str]) -> str:
    return f"[\\[{number}\\]]({_url(urls[number])})"


def _site(number: int, urls: dict[int, str]) -> str:
    return f"[{_escape(site_name(urls[number]))}]({_url(urls[number])})"


def _url(url: str) -> str:
    """Brackets and spaces in an address would break the link."""
    for char, code in ((" ", "%20"), ("(", "%28"), (")", "%29"), ("<", "%3C"), (">", "%3E")):
        url = url.replace(char, code)
    return url


def _cell(text: str) -> str:
    return "<br>".join(_escape(line) for line in text.replace("\u00ad", "").split("\n"))


def _escape(text: str) -> str:
    """Text from pages must not become markup: a link, an image or a tag."""
    text = " ".join(text.split())
    text = re.sub(r"([\\`*_\[\]|~])", r"\\\1", text).replace("&", "&amp;")
    return text.replace("<", "&lt;").replace(">", "&gt;")
