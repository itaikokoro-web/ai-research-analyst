"""Report content → Streamlit elements.

The same blocks that Markdown and PDF are built from, so the text is identical everywhere.
"""

import re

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
    site_name,
    source_number,
)
from research.schemas import Report, SourceRef
from ui.text import language, link, plain, t, texts

# Sides of a quote. These are keys: they are translated when shown.
FOR, AGAINST, PARTLY = "За", "Против", "Частично"
STRENGTH_COLORS = {"high": "green", "medium": "blue", "low": "orange", "insufficient": "gray"}


def show_section(
    report: Report, name: str, limit: int | None = None, margin_quotes: bool = False
) -> None:
    """Show a section. `limit`: only the first blocks, `margin_quotes`: quotes in the margin."""
    urls = {source_number(s.id): s.url for s in report.sources}
    quotes = {
        item.id: (item.supporting_sources, item.contradicting_sources, item.partial_sources)
        for item in report.analysis.evidence_map
    }
    for index, block in enumerate(build_section(report, name, language())[:limit]):
        key = f"{name}_{index}"
        if margin_quotes and isinstance(block, Statement):
            _with_margin(block, urls, quotes, key)
        else:
            _show(block, urls, quotes, key)


def pick_quote(refs: list[SourceRef]) -> SourceRef | None:
    """A short coherent quote: neither a scrap of a table nor a long paragraph."""
    fitting = [ref for ref in refs if 70 <= len(ref.quote) <= 260 and "|" not in ref.quote]
    return min(fitting, key=lambda ref: len(ref.quote), default=None)


def strength_badge(strength: str) -> str:
    name = t(STRENGTH_NAMES[strength])
    label = name if strength == "insufficient" else t("доказательность {name}", name=name)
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


def _with_margin(item: Statement, urls: dict[int, str], quotes: dict, key: str) -> None:
    with st.container(key=f"card_{key}"):
        text, margin = st.columns([7, 4], gap="large")
    with text:
        _statement(item, urls, quotes, key)
    # On a phone the stylesheet hides the margin: there a button opens the quotes.
    with margin, st.container(key=f"margin_{key}"):
        for label, quote in margin_quotes_for([quotes[number][:2] for number in item.evidence_ids]):
            show_quotes([quote], urls, label)


def margin_quotes_for(
    evidence: list[tuple[list[SourceRef], list[SourceRef]]],
) -> list[tuple[str, SourceRef]]:
    """Labels and quotes for the margin.

    If sources disagree, both sides of one statement are needed: with different evidence the same
    quote may be both for and against.
    """
    for supporting, contradicting in evidence:
        pair = pick_quote(supporting), pick_quote(contradicting)
        if all(pair):
            return [(FOR, pair[0]), (AGAINST, pair[1])]
    if any(contradicting for _, contradicting in evidence):
        # one side of a dispute would distort the picture; both are under the "Quotes" button
        return []
    quote = pick_quote([ref for supporting, _ in evidence for ref in supporting])
    return [("", quote)] if quote else []


def _statement(item: Statement, urls: dict[int, str], quotes: dict, key: str) -> None:
    with st.container(gap="xsmall", key=f"lead_{key}"):
        st.markdown(plain(item.text))
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            notes = [f":gray-badge[{item.kind}]", strength_badge(item.strength)]
            if item.contradicting:
                notes.append(":red-badge[" + t("есть возражения") + "]")
            st.markdown(" ".join(notes), width="content")
            cited = " ".join(_citation(n, urls) for n in item.sources)
            if item.contradicting:
                cited += f" · {t('против')}: " + " ".join(_citation(n, urls) for n in item.contradicting)
            st.markdown(t("Источники: {cited}", cited=cited), width="content")
            with st.popover(t("Цитаты"), type="tertiary", size="small", key=f"quotes_{key}"):
                for number in item.evidence_ids:
                    supporting, contradicting, partial = quotes[number]
                    show_quotes(supporting, urls, FOR)
                    show_quotes(contradicting, urls, AGAINST)
                    show_quotes(partial, urls, PARTLY)
        st.space("xsmall")


def _quote(text: str, number: int, urls: dict[int, str], label: str) -> None:
    # The background of a quote shows its side: blue is for, peach is against.
    color = "red" if label == AGAINST else "yellow"
    prefix = f"**{t(label)}.** " if label else ""
    text = re.sub(r"\*\*|__", "", text)  # markup of the source page, not the author's words
    st.markdown(f"> {prefix}:{color}-background[{texts().quote(plain(text))}] "
                f"{link(site_name(urls[number]), urls[number])}")


def _citation(number: int, urls: dict[int, str]) -> str:
    return link(f"[{number}]", urls[number])


def _table(table: Table) -> None:
    # st.table rather than st.dataframe: the text here is long and must wrap.
    rows = [[plain(cell.replace("\u00ad", "")) for cell in row] for row in table.rows]
    st.table(
        pd.DataFrame(rows, columns=table.header), hide_index=True, border="horizontal",
        alt=t("Таблица: {names}", names=", ".join(table.header)),
    )
