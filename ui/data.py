"""Reading saved reports and going on to repeat a run."""

import re
import tempfile
from pathlib import Path

import streamlit as st

from research import storage
from research.errors import ExportError, InputError
from research.export import export_report
from research.export.document import source_number
from research.schemas import Report, ResearchOptions
from ui.render import pick_quote


# A saved report never changes, so the cache needs no expiry.
@st.cache_data(max_entries=20, show_spinner=False)
def load_report(report_id: str) -> Report:
    return storage.load_report(report_id)


@st.cache_data(max_entries=500, show_spinner=False)
def load_summary(report_id: str) -> dict:
    """A history row: without page texts, so that the list opens quickly."""
    report = storage.load_report(report_id)
    return {
        "id": report_id,
        "topic": report.plan.research_topic,
        "created_at": report.created_at,
        "options": options_of(report),
        "scope": f"{report.plan.scope.geography} · {report.plan.scope.time_period}",
        "sources": len(report.sources),
        "claims": len(report.claims),
        "cost_usd": report.run.cost_usd if report.run else None,
    }


@st.cache_data(max_entries=20, show_spinner=False)
def find_specimen(report_id: str) -> dict | None:
    """A conclusion with a short supporting quote to show on the home page."""
    try:
        report = storage.load_report(report_id)
    except InputError:
        return None
    items = {item.id: item for item in report.analysis.evidence_map}
    for statement in [*report.key_findings, *report.summary]:
        if statement.contradicting_ids:
            continue  # a disputed conclusion with one quote would look more convincing than it is
        quote = pick_quote([ref for number in statement.evidence_ids
                            for ref in items[number].supporting_sources])
        if quote:
            return {"claims": len(report.claims), "text": statement.text, "quote": quote,
                    "urls": {source_number(s.id): s.url for s in report.sources}}
    return None


@st.cache_data(max_entries=500, show_spinner=False)
def report_language(report_id: str) -> str | None:
    """Language of the conclusions. Older reports do not name it, so look at the letters."""
    try:
        report = storage.load_report(report_id)
    except InputError:
        return None
    if report.plan.language:
        return report.plan.language
    text = " ".join(item.text for item in [*report.summary, *report.key_findings]).lower()
    if not re.search("[а-яіїєґ]", text):
        return "en"
    return "uk" if len(re.findall("[іїєґ]", text)) > len(re.findall("[ыэъё]", text)) else "ru"


def export_file(report_id: str, extension: str, language: str) -> bytes:
    """Report file in the interface language. Created on click: PDF layout takes seconds."""
    with tempfile.TemporaryDirectory() as folder:
        try:
            export_report(storage.load_report(report_id), Path(folder), "report", language)
        except ExportError:
            if extension == "pdf":
                raise  # Markdown is created first and does not depend on a layout failure
        return (Path(folder) / f"report.{extension}").read_bytes()


def options_of(report: Report) -> ResearchOptions:
    """Options for a repeat. For reports from the terminal only the topic is known."""
    return report.run.options if report.run else ResearchOptions(topic=report.plan.research_topic)


def repeat(options: ResearchOptions) -> None:
    """Open the form with the same options. A run costs money, so the user presses the button."""
    st.session_state.prefill = options
    st.switch_page("app_pages/home.py")
