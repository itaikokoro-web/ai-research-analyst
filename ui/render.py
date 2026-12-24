"""Содержание отчёта → элементы Streamlit.

Те же блоки, из которых собираются Markdown и PDF, поэтому текст везде одинаков.
"""

import pandas as pd
import streamlit as st

from research.export.document import (
    STRENGTH_NAMES,
    Block,
    Bullets,
    Heading,
    Paragraph,
    Quote,
    Reference,
    Statement,
    Table,
    build_section,
    source_number,
)
from research.schemas import Report, SourceRef
from ui.text import link, plain

STRENGTH_COLORS = {"high": "green", "medium": "blue", "low": "orange", "insufficient": "gray"}


def show_section(report: Report, name: str, limit: int | None = None) -> None:
    """Показать раздел. `limit` — только первые блоки."""
    urls = {source_number(s.id): s.url for s in report.sources}
    quotes = {
        item.id: (item.supporting_sources, item.contradicting_sources)
        for item in report.analysis.evidence_map
    }
    for index, block in enumerate(build_section(report, name)[:limit]):
        _show(block, urls, quotes, key=f"{name}_{index}")


def strength_badge(strength: str) -> str:
    name = STRENGTH_NAMES[strength]
    label = name if strength == "insufficient" else f"доказательность {name}"
    return f":{STRENGTH_COLORS[strength]}-badge[{label}]"


def show_quotes(refs: list[SourceRef], urls: dict[int, str], label: str) -> None:
    for ref in refs:
        _quote(ref.quote, source_number(ref.source_id), urls, label)


def _show(block: Block, urls: dict[int, str], quotes: dict, key: str) -> None:
    match block:
        case Heading():
            st.subheader(plain(block.text), anchor=False)
        case Paragraph(muted=True):
            st.caption(plain(block.text))
        case Paragraph():
            st.markdown(plain(block.text))
        case Bullets():
            st.markdown("\n".join(f"- {plain(item)}" for item in block.items))
        case Statement():
            _statement(block, urls, quotes, key)
        case Quote():
            _quote(block.text, block.source, urls, block.label)
        case Table():
            _table(block)
        case Reference():
            st.markdown(f"**[{block.number}]** {link(block.title, block.url)}")
            for line in block.details:
                st.caption(plain(line))


def _statement(item: Statement, urls: dict[int, str], quotes: dict, key: str) -> None:
    with st.container(gap="xsmall"):
        st.markdown(plain(item.text))
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            notes = [f":gray-badge[{item.kind}]", strength_badge(item.strength)]
            if item.contradicting:
                notes.append(":red-badge[есть возражения]")
            st.markdown(" ".join(notes), width="content")
            cited = " ".join(_citation(n, urls) for n in item.sources)
            if item.contradicting:
                cited += " · против: " + " ".join(_citation(n, urls) for n in item.contradicting)
            st.markdown(f"Источники: {cited}", width="content")
            with st.popover("Цитаты", type="tertiary", size="small", key=f"quotes_{key}"):
                for number in item.evidence_ids:
                    supporting, contradicting = quotes[number]
                    show_quotes(supporting, urls, "За")
                    show_quotes(contradicting, urls, "Против")
        st.space("xsmall")


def _quote(text: str, number: int, urls: dict[int, str], label: str) -> None:
    prefix = f"**{label}.** " if label else ""
    st.markdown(f"> {prefix}«{plain(text)}» {_citation(number, urls)}")


def _citation(number: int, urls: dict[int, str]) -> str:
    return link(f"[{number}]", urls[number])


def _table(table: Table) -> None:
    # st.table, а не st.dataframe: здесь длинный текст, который должен переноситься.
    rows = [[plain(cell.replace("\u00ad", "")) for cell in row] for row in table.rows]
    st.table(
        pd.DataFrame(rows, columns=table.header), hide_index=True, border="horizontal",
        alt=f"Таблица: {', '.join(table.header)}",
    )
