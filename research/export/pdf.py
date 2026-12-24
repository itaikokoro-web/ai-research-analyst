"""Document → PDF."""

import logging
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import TableBordersLayout
from fpdf.errors import FPDFException
from fpdf.fonts import FontFace

from research.errors import ExportError
from research.export.document import (
    STRENGTH_NAMES,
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

# Built-in PDF fonts have no Cyrillic, so a system font is used. Each set: regular, bold, italic.
_FONT_SETS = [
    [Path("C:/Windows/Fonts") / name for name in ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf")],
    [Path("C:/Windows/Fonts") / name for name in ("arial.ttf", "arialbd.ttf", "ariali.ttf")],
    [Path("/System/Library/Fonts/Supplemental") / name
     for name in ("Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf")],
    [Path("/usr/share/fonts/truetype/dejavu") / name
     for name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf")],
    [Path("/usr/share/fonts/truetype/liberation") / name for name in
     ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf")],
]

_INK, _MUTED, _ACCENT = (31, 41, 55), (100, 110, 125), (23, 78, 122)
_LINE, _PANEL, _WARNING = (214, 220, 228), (242, 245, 249), (166, 60, 28)
_STRENGTH_COLORS = {
    "high": (22, 110, 70), "medium": (23, 78, 122), "low": (160, 88, 10), "insufficient": _MUTED,
}


# A table row cannot be taller than a page. The full text is in the Markdown file.
_MAX_CELL_CHARS = 700


def save_pdf(document: Document, path: Path) -> None:
    pdf = _ReportPDF(document)
    try:
        pdf.build()
        pdf.output(str(path))
    except (ValueError, FPDFException) as error:
        # The report is already paid for: a layout failure must not cancel it.
        raise ExportError(f"Не удалось сверстать PDF: {error}") from error


class _ReportPDF(FPDF):
    def __init__(self, document: Document):
        super().__init__(format="A4")
        self.document = document
        self._urls = {b.number: b.url for b in document.blocks if isinstance(b, Reference)}
        self.t = Texts(document.language)
        self._strength_colors = {
            self.t(name): _STRENGTH_COLORS[key] for key, name in STRENGTH_NAMES.items()
        }
        fonts = next((s for s in _FONT_SETS if all(path.exists() for path in s)), None)
        if fonts is None:
            raise ExportError(
                "Не найден шрифт с кириллицей для PDF. Установите DejaVu Sans; "
                "отчёт в Markdown от шрифта не зависит."
            )
        for style, font in zip(("", "B", "I"), fonts):
            self.add_font("Report", style, font)
        # Warnings about rare characters must not clutter the output.
        logging.getLogger("fontTools").setLevel(logging.ERROR)
        self.set_margins(20, 20, 20)
        self.set_auto_page_break(True, margin=20)
        self.set_title(document.title)
        self.set_creator("AI Research Analyst")
        self.set_lang(document.language)

    def header(self) -> None:
        if self.page_no() == 1:
            return
        self._font(8, color=_MUTED)
        title = self.document.title
        while self.get_string_width(title) > self.epw - 30:
            title = title[:-2].rstrip() + "…" if not title.endswith("…") else title[:-2] + "…"
        self.set_y(10)
        self.cell(0, 5, title)
        self.set_draw_color(*_LINE)
        self.line(self.l_margin, 16, self.w - self.r_margin, 16)
        self.set_y(20)

    def footer(self) -> None:
        self.set_y(-14)
        self._font(8, color=_MUTED)
        self.cell(0, 5, f"AI Research Analyst · {self.document.date}")
        self.set_x(self.l_margin)
        self.cell(0, 5, str(self.page_no()), align="R")

    def build(self) -> None:
        self.add_page()
        self._cover()
        for block in self.document.blocks:
            self._draw(block)

    def _cover(self) -> None:
        self.set_fill_color(*_ACCENT)
        self.rect(0, 0, self.w, 6, style="F")
        self.set_y(32)
        self._font(10, "B", _ACCENT)
        self.cell(0, 6, self.t("АНАЛИТИЧЕСКИЙ ОТЧЁТ"), new_x="LMARGIN", new_y="NEXT")
        self.ln(3)
        self._font(23, "B")
        self.multi_cell(0, 10.5, self.document.title, align="L", new_x="LMARGIN", new_y="NEXT")
        self.ln(3)
        self._font(10, color=_MUTED)
        self.cell(0, 6, self.document.date, new_x="LMARGIN", new_y="NEXT")
        self.ln(5)
        if self.document.notice:
            self.set_fill_color(253, 243, 236)
            self._font(9.5, "B", _WARNING)
            self.multi_cell(0, 5.5, self.document.notice, fill=True, padding=3, align="L",
                            new_x="LMARGIN", new_y="NEXT")
            self.ln(5)
        for name, value in self.document.facts:
            self._font(9.5, color=_MUTED)
            self.cell(30, 6, name)
            self._font(9.5)
            self.multi_cell(0, 6, value, align="L", new_x="LMARGIN", new_y="NEXT")
        self.ln(8)
        self._font(12, "B", _ACCENT)
        self.cell(0, 7, self.t("Содержание"), new_x="LMARGIN", new_y="NEXT")
        self.ln(1)
        self.insert_toc_placeholder(_draw_contents, pages=1)

    # --- Blocks ---

    def _draw(self, block) -> None:
        match block:
            case Heading():
                self._heading(block)
            case Paragraph():
                self._font(9 if block.muted else 10, color=_MUTED if block.muted else _INK)
                self.multi_cell(0, 5.4, _clean(block.text), align="L",
                                new_x="LMARGIN", new_y="NEXT")
                self.ln(2.5)
            case Bullets():
                for text in block.items:
                    self._bullet(text)
                self.ln(1.5)
            case Statement():
                self._statement(block)
            case Quote():
                self._quote(block)
            case Table():
                self._table(block)
            case Reference():
                self._reference(block)
            case _:
                raise TypeError(f"Неизвестный блок: {type(block).__name__}")

    def _heading(self, block: Heading) -> None:
        # A heading must not be left alone at the bottom of a page.
        self._keep_together(72 if block.level == 1 else 50)
        text = _clean(block.text)
        if block.level == 1:
            self.ln(5)
            self.start_section(text)
            self._font(15, "B", _ACCENT)
            self.multi_cell(0, 7.5, text, align="L", new_x="LMARGIN", new_y="NEXT")
            self.set_draw_color(*_ACCENT)
            self.line(self.l_margin, self.get_y() + 1, self.l_margin + 22, self.get_y() + 1)
            self.ln(5)
        else:
            self.ln(2)
            self._font(11, "B")
            self.multi_cell(0, 5.8, text, align="L", new_x="LMARGIN", new_y="NEXT")
            self.ln(1.5)

    def _bullet(self, text: str) -> None:
        self._font(10)
        self._keep_together(11)
        self.set_x(self.l_margin + 1)
        self.cell(4, 5.4, "•")
        self.multi_cell(self.epw - 5, 5.4, _clean(text), align="L", new_x="LMARGIN", new_y="NEXT")
        self.ln(1)

    def _statement(self, block: Statement) -> None:
        self._keep_together(26)
        color = _STRENGTH_COLORS[block.strength]
        top, page = self.get_y(), self.page
        margin = self.l_margin
        self.set_left_margin(margin + 5)
        self.set_x(margin + 5)
        self._font(10.5)
        self.write(5.6, _clean(block.text))
        self._citations(block.sources)
        if block.contradicting:
            self._font(9, color=_WARNING)
            self.write(5.6, f"  {self.t('против')}:")
            self._citations(block.contradicting, _WARNING)
        self.ln(5.8)
        self._font(8.5, color=color)
        self.multi_cell(0, 4.6, statement_notes(block, self.t.language), align="L", new_x="LMARGIN", new_y="NEXT")
        # The bar on the left shows the level. A conclusion that moved to a new page has none.
        if self.page == page:
            self.set_fill_color(*color)
            self.rect(margin, top + 0.6, 1.1, self.get_y() - top - 1, style="F")
        self.set_left_margin(margin)
        self.set_x(margin)
        self.ln(3.6)

    def _citations(self, numbers: list[int], color=_ACCENT) -> None:
        self._font(9, "B", color)
        # The link leads to the record with this number in the list of sources.
        for number in numbers:
            self.write(5.6, f" [{number}]", link=f"#source-{number}")

    def _quote(self, block: Quote) -> None:
        self._keep_together(16)
        margin = self.l_margin
        self.set_left_margin(margin + 5)
        self.set_x(margin + 5)
        if block.label:
            self._font(9.5, "B", _WARNING if block.label == "Против" else _INK)
            self.write(5.2, f"{self.t(block.label)}: ")
        self._font(9.5, "I")
        self.write(5.2, self.t.quote(_clean(block.text)))
        url = self._urls[block.source]
        self._font(9, "B", _ACCENT)
        self.write(5.2, f" {site_name(url)}", link=url)
        self.set_left_margin(margin)
        self.set_x(margin)
        self.ln(7.5)

    def _table(self, block: Table) -> None:
        self._font(8.5)
        self.set_draw_color(*_LINE)
        # Otherwise the cells would take the colour left over from the previous block.
        self.set_fill_color(255, 255, 255)
        head = FontFace(emphasis="BOLD", color=_ACCENT, fill_color=_PANEL)
        with self.table(
            col_widths=block.widths, headings_style=head, line_height=4.5, padding=1.6,
            text_align="LEFT", v_align="TOP", borders_layout=TableBordersLayout.HORIZONTAL_LINES,
        ) as table:
            table.row([_clean(cell) for cell in block.header])
            for cells in block.rows:
                row = table.row()
                for index, cell in enumerate(cells):
                    style = None
                    if index == block.strength_column:
                        style = FontFace(emphasis="BOLD", color=self._strength_colors[cell])
                    if len(cell) > _MAX_CELL_CHARS:
                        cell = f"{cell[:_MAX_CELL_CHARS]}…"
                    row.cell(_clean(cell, keep_lines=True), style=style)
        self.ln(4)

    def _reference(self, block: Reference) -> None:
        self._keep_together(24)
        self.set_link(name=f"source-{block.number}", y=self.get_y(), page=self.page)
        margin = self.l_margin
        self._font(9.5, "B", _ACCENT)
        self.cell(10, 5, f"[{block.number}]")
        self.set_left_margin(margin + 10)
        self._font(9.5, "B")
        self.multi_cell(0, 5, _clean(block.title), align="L", new_x="LMARGIN", new_y="NEXT")
        self._font(8.5, color=_MUTED)
        for line in block.details:
            self.multi_cell(0, 4.5, _clean(line), align="L", new_x="LMARGIN", new_y="NEXT")
        self._font(8.5, color=_ACCENT)
        self.multi_cell(0, 4.5, block.url, align="L", link=block.url, wrapmode="CHAR",
                        new_x="LMARGIN", new_y="NEXT")
        self.set_left_margin(margin)
        self.set_x(margin)
        self.ln(3)

    # --- Small helpers ---

    def _font(self, size: float, style: str = "", color=_INK) -> None:
        self.set_font("Report", style, size)
        self.set_text_color(*color)

    def _keep_together(self, height: float) -> None:
        if self.will_page_break(height):
            self.add_page()


def _draw_contents(pdf: _ReportPDF, outline) -> None:
    pdf.set_x(pdf.l_margin)
    for section in outline:
        pdf._font(10)
        link = pdf.add_link(page=section.page_number)
        page = str(section.page_number)
        pdf.cell(pdf.epw - 10, 7, section.name, link=link)
        pdf.cell(10, 7, page, align="R", link=link, new_x="LMARGIN", new_y="NEXT")


def _clean(text: str, keep_lines: bool = False) -> str:
    lines = [" ".join(line.split()) for line in text.split("\n")]
    return ("\n" if keep_lines else " ").join(lines)
