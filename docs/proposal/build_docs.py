"""Builds proposal.docx (and proposal.pdf through Word) from proposal.md.

Run from anywhere:  py docs/proposal/build_docs.py
Needs:  pip install pypandoc_binary python-docx   (pandoc ships inside pypandoc_binary)
PDF:    uses Microsoft Word through PowerShell; skipped with a message if Word is missing.
"""

from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import pypandoc
from docx import Document
from docx.enum.section import WD_ORIENT  # noqa: F401  (kept for readers changing layout)
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "proposal.md"
DOCX = HERE / "proposal.docx"
PDF = HERE / "proposal.pdf"

NAVY = RGBColor(0x1F, 0x38, 0x64)
FONT = "Times New Roman"
BODY_PT = 11
TABLE_PT = 9.5
TEXT_WIDTH_CM = 16.6  # A4 minus 2.2 cm margins


def set_cell_shading(cell, hex_fill: str) -> None:
    props = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), hex_fill)
    props.append(shading)


def set_table_borders(table, colour: str = "A6B3C9") -> None:
    props = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "4")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), colour)
        borders.append(element)
    props.append(borders)


def set_fixed_layout(table) -> None:
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    table._tbl.tblPr.append(layout)


def style_runs(paragraph, size: float, bold: bool | None = None, colour: RGBColor | None = None) -> None:
    for run in paragraph.runs:
        run.font.name = FONT
        run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        run.font.size = Pt(size)
        if bold is not None:
            run.font.bold = bold
        if colour is not None:
            run.font.color.rgb = colour


def column_widths(table) -> list[float]:
    """Width per column in cm, from the text length in each column (sqrt keeps short columns readable)."""
    columns = len(table.columns)
    lengths = [0.0] * columns
    longest_word = [0] * columns
    for row in table.rows:
        for index, cell in enumerate(row.cells[:columns]):
            text = cell.text.strip()
            lengths[index] = max(lengths[index], len(text))
            longest_word[index] = max([longest_word[index], *(len(word) for word in text.split())])
    # A column is never narrower than its longest word (about 0.2 cm per character at 9.5 pt).
    weights = [max(math.sqrt(length), 2.2) for length in lengths]
    total = sum(weights)
    minimum = [0.2 * word + 0.3 for word in longest_word]
    widths = [max(TEXT_WIDTH_CM * w / total, m) for w, m in zip(weights, minimum)]
    scale = TEXT_WIDTH_CM / sum(widths)
    return [w * scale for w in widths]


def style_table(table) -> None:
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(table)
    set_fixed_layout(table)
    widths = column_widths(table)
    for row_index, row in enumerate(table.rows):
        for col_index, cell in enumerate(row.cells):
            cell.width = Cm(widths[min(col_index, len(widths) - 1)])
            if row_index == 0:
                set_cell_shading(cell, "1F3864")
            elif row_index % 2 == 0:
                set_cell_shading(cell, "F3F5F9")
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(1)
                paragraph.paragraph_format.space_after = Pt(1)
                style_runs(
                    paragraph,
                    TABLE_PT,
                    bold=True if row_index == 0 else None,
                    colour=RGBColor(0xFF, 0xFF, 0xFF) if row_index == 0 else None,
                )


def add_footer(section) -> None:
    paragraph = section.footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("AI-4009 Generative AI  |  Recall Proposal (Pure Product)  |  Page ")
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            field = OxmlElement("w:fldChar")
            field.set(qn("w:fldCharType"), kind)
            page_run = paragraph.add_run()
            page_run._r.append(field)
        else:
            instruction = OxmlElement("w:instrText")
            instruction.set(qn("xml:space"), "preserve")
            instruction.text = text
            page_run = paragraph.add_run()
            page_run._r.append(instruction)
    for r in paragraph.runs:
        r.font.name = FONT
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)


def build_docx() -> None:
    pypandoc.convert_file(
        str(SOURCE),
        "docx",
        outputfile=str(DOCX),
        extra_args=[f"--resource-path={HERE}", "--wrap=none"],
    )
    document = Document(str(DOCX))

    for section in document.sections:
        section.page_height, section.page_width = Cm(29.7), Cm(21.0)
        section.left_margin = section.right_margin = Cm(2.2)
        section.top_margin = section.bottom_margin = Cm(2.0)
        add_footer(section)

    for name in ("Normal", "Body Text", "First Paragraph", "Compact"):
        if name in [s.name for s in document.styles]:
            style = document.styles[name]
            style.font.name = FONT
            style.font.size = Pt(BODY_PT)
    for name, size in (("Heading 1", 16), ("Heading 2", 14), ("Heading 3", 12)):
        style = document.styles[name]
        style.font.name = FONT
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

    paragraphs = document.paragraphs
    # Title block: two university lines, the H1 title and the product title line.
    for index, paragraph in enumerate(paragraphs[:4]):
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if index < 2:
            style_runs(paragraph, 11)
        elif index == 2:
            style_runs(paragraph, 20, bold=True, colour=RGBColor(0x11, 0x18, 0x27))
        else:
            style_runs(paragraph, 14)

    for paragraph in paragraphs[4:]:
        style_name = paragraph.style.name
        text = paragraph.text.strip()
        if style_name.startswith("Heading"):
            style_runs(paragraph, {"Heading 1": 16, "Heading 2": 14}.get(style_name, 12), bold=True,
                       colour=RGBColor(0x11, 0x18, 0x27))
            paragraph.paragraph_format.space_before = Pt(12)
            paragraph.paragraph_format.space_after = Pt(4)
            paragraph.paragraph_format.keep_with_next = True
        elif style_name in ("Image Caption", "Caption"):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            style_runs(paragraph, 9.5)
            for run in paragraph.runs:
                run.font.italic = False
            if paragraph.runs:
                paragraph.runs[0].font.bold = False
        elif style_name == "Captioned Figure" or paragraph._p.xpath(".//w:drawing"):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.keep_with_next = True
        elif text.startswith("Table ") and paragraph.runs and paragraph.runs[0].bold:
            style_runs(paragraph, 10)
            paragraph.paragraph_format.keep_with_next = True
            paragraph.paragraph_format.space_before = Pt(6)
            paragraph.paragraph_format.space_after = Pt(2)
        else:
            style_runs(paragraph, BODY_PT)
            # References carry long URLs, which look stretched when justified.
            is_reference = text[:1] == "[" and text[1:2].isdigit()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT if is_reference else WD_ALIGN_PARAGRAPH.JUSTIFY
            paragraph.paragraph_format.space_after = Pt(5)
            paragraph.paragraph_format.line_spacing = 1.1

    for table in document.tables:
        style_table(table)

    document.save(str(DOCX))
    print(f"wrote {DOCX.relative_to(HERE.parent.parent)}")


def build_pdf() -> None:
    script = (
        "$ErrorActionPreference='Stop';"
        "$w=New-Object -ComObject Word.Application;$w.Visible=$false;"
        f"$d=$w.Documents.Open('{DOCX}',$false,$true);"
        "$d.Fields.Update()|Out-Null;"
        f"$d.SaveAs2('{PDF}',17);$d.Close($false);$w.Quit()"
    )
    result = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True)
    if result.returncode != 0:
        print("PDF skipped, Word could not export it:\n" + result.stderr.strip())
        return
    print(f"wrote {PDF.relative_to(HERE.parent.parent)}")


if __name__ == "__main__":
    build_docx()
    if "--no-pdf" not in sys.argv:
        build_pdf()
