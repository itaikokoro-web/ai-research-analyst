"""Документ → Markdown."""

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
    statement_notes,
)


def to_markdown(document: Document) -> str:
    urls = {b.number: b.url for b in document.blocks if isinstance(b, Reference)}
    parts = [f"# {_escape(document.title)}", f"Аналитический отчёт · {document.date}"]
    if document.notice:
        parts.append(f"> **{_escape(document.notice)}**")
    parts.append("\n".join(f"- **{name}:** {_escape(value)}" for name, value in document.facts))

    sections = [b.text for b in document.blocks if isinstance(b, Heading) and b.level == 1]
    parts.append("**Содержание**\n\n" + "\n".join(f"- {_escape(title)}" for title in sections))
    parts += [_render(block, urls) for block in document.blocks]
    return "\n\n".join(parts) + "\n"


def _render(block, urls: dict[int, str]) -> str:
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
                text += f" (против: {against})"
            return f"- {text}<br>\n  <sub>{_escape(statement_notes(block))}</sub>"
        case Quote():
            label = f"**{block.label}:** " if block.label else ""
            return f"> {label}«{_escape(block.text)}» {_citation(block.source, urls)}"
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


def _url(url: str) -> str:
    """Скобки и пробелы в адресе оборвали бы ссылку."""
    for char, code in ((" ", "%20"), ("(", "%28"), (")", "%29"), ("<", "%3C"), (">", "%3E")):
        url = url.replace(char, code)
    return url


def _cell(text: str) -> str:
    return "<br>".join(_escape(line) for line in text.replace("\u00ad", "").split("\n"))


def _escape(text: str) -> str:
    """Текст со страниц не должен стать разметкой: ссылкой, картинкой или тегом."""
    text = " ".join(text.split())
    text = re.sub(r"([\\`*_\[\]|~])", r"\\\1", text).replace("&", "&amp;")
    return text.replace("<", "&lt;").replace(">", "&gt;")
