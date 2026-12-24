"""Report export. One content (`document.py`), different formats."""

from pathlib import Path

from research.export.document import build_document
from research.export.markdown import to_markdown
from research.export.pdf import save_pdf
from research.i18n import SOURCE
from research.schemas import Report


def export_report(
    report: Report, folder: Path, name: str, language: str = SOURCE
) -> tuple[Path, Path]:
    """Save the report as Markdown and PDF. Returns the paths of the files."""
    if not report.verified:
        raise ValueError("Сначала проверьте выводы отчёта: verify_findings")
    folder.mkdir(parents=True, exist_ok=True)
    document = build_document(report, language)
    markdown, pdf = folder / f"{name}.md", folder / f"{name}.pdf"
    markdown.write_text(to_markdown(document), encoding="utf-8", newline="\n")
    save_pdf(document, pdf)
    return markdown, pdf
