"""Экспорт отчёта. Содержание одно (`document.py`), форматы разные."""

from pathlib import Path

from research.export.document import build_document
from research.export.markdown import to_markdown
from research.export.pdf import save_pdf
from research.schemas import Report


def export_report(report: Report, folder: Path, name: str) -> tuple[Path, Path]:
    """Сохранить отчёт в Markdown и PDF. Возвращает пути к файлам."""
    if not report.verified:
        raise ValueError("Сначала проверьте выводы отчёта: verify_findings")
    folder.mkdir(parents=True, exist_ok=True)
    document = build_document(report)
    markdown, pdf = folder / f"{name}.md", folder / f"{name}.pdf"
    markdown.write_text(to_markdown(document), encoding="utf-8", newline="\n")
    save_pdf(document, pdf)
    return markdown, pdf
