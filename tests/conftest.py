from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def docx(tmp_path: Path) -> Path:
    import docx

    doc = docx.Document()
    doc.add_heading("Quarterly report", level=1)
    p = doc.add_paragraph("Leading and trailing  ")
    p.add_run(" spaces matter").bold = True
    doc.add_table(rows=2, cols=2).cell(0, 0).text = "cell"
    path = tmp_path / "report.docx"
    doc.save(path)
    return path


@pytest.fixture
def xlsx(tmp_path: Path) -> Path:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "  padded  "
    ws["B2"] = 42
    ws["C3"] = "=B2*2"
    path = tmp_path / "book.xlsx"
    wb.save(path)
    return path


@pytest.fixture
def pptx(tmp_path: Path) -> Path:
    import pptx

    prs = pptx.Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Hello"
    slide.placeholders[1].text = "World"
    path = tmp_path / "deck.pptx"
    prs.save(path)
    return path
