"""Unit tests for document extractors using real files and fixtures."""

import os
from unittest.mock import patch

import docx
import pytest
from PIL import Image
from pypdf import PdfWriter

from app.services.extractors import (
    DocxExtractor,
    ImageExtractor,
    PDFExtractor,
    PlainTextExtractor,
    get_extractor,
)
from app.services.pdf_layout import table_to_markdown

pytestmark = pytest.mark.unit

FIXTURE_PDF = os.path.join(
    os.path.dirname(__file__), "..", "fixtures", "roof_control_table.pdf"
)


def test_get_extractor_dispatch():
    cases = [
        ("application/pdf", PDFExtractor),
        (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            DocxExtractor,
        ),
        ("application/msword", DocxExtractor),
        ("image/png", ImageExtractor),
        ("image/jpeg", ImageExtractor),
        ("text/plain", PlainTextExtractor),
        ("unknown/binary", PlainTextExtractor),
    ]
    for mime, expected_cls in cases:
        assert isinstance(get_extractor(mime), expected_cls)


def test_plain_text_strips_utf8_and_bom(tmp_path):
    content = "Regulation 101: Check ventilation daily.\nMethane limit < 1.0%."
    for encoding in ("utf-8", "utf-8-sig"):
        path = tmp_path / f"sample_{encoding}.txt"
        path.write_text(content, encoding=encoding)
        doc = PlainTextExtractor().extract(str(path))
        assert doc.full_text == content
        assert not doc.full_text.startswith("\ufeff")
        assert doc.total_pages == 1


def test_real_docx_extraction(tmp_path):
    path = tmp_path / "circular.docx"
    document = docx.Document()
    document.add_paragraph("DGMS Safety Circular 2025")
    document.add_paragraph("All underground operators must wear self-rescuers.")
    document.save(str(path))

    extracted = DocxExtractor().extract(str(path))
    assert "DGMS Safety Circular 2025" in extracted.full_text
    assert "self-rescuers" in extracted.full_text
    assert extracted.total_pages == 1


def test_real_image_extraction_and_ocr_boundary(tmp_path, monkeypatch):
    img_path = tmp_path / "scan.png"
    Image.new("RGB", (64, 32), color="white").save(str(img_path))

    extractor = ImageExtractor()
    monkeypatch.setattr("app.config.settings.ENABLE_OCR", False)
    disabled = extractor.extract(str(img_path))
    assert disabled.full_text == ""
    assert disabled.metadata["ocr_pages"] == 0

    # pytesseract wraps the external tesseract binary; stub only that boundary.
    monkeypatch.setattr("app.config.settings.ENABLE_OCR", True)
    with patch("pytesseract.image_to_string", return_value="Scanned Safety Checklist"):
        enabled = extractor.extract(str(img_path))
    assert enabled.full_text == "Scanned Safety Checklist"
    assert enabled.metadata["ocr_pages"] == 1


def test_real_blank_pdf_and_fixture_table_extraction(tmp_path, monkeypatch):
    pytest.importorskip("pdfplumber")
    monkeypatch.setattr("app.config.settings.ENABLE_OCR", False)

    blank_pdf = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with open(blank_pdf, "wb") as f:
        writer.write(f)

    blank_doc = PDFExtractor().extract(str(blank_pdf))
    assert blank_doc.total_pages == 1
    assert blank_doc.full_text.strip() == ""
    assert blank_doc.metadata["ocr_pages"] == 0

    if os.path.exists(FIXTURE_PDF):
        fixture_doc = PDFExtractor().extract(FIXTURE_PDF)
        assert (
            "| Mining Height | Bolt Length | Spacing | Support Type |"
            in fixture_doc.full_text
        )
        assert "| 6 to 8 ft | 60 in | 3.5 ft | Mechanical |" in fixture_doc.full_text
        assert fixture_doc.metadata["tables_extracted"] == 1


def test_table_to_markdown_formatting_and_escaping():
    md = table_to_markdown(
        [
            ["Item", "Details | Notes", "Extra"],
            ["Shovel", "line1\nline2"],
            ["", "", ""],
            ["6 to 8 ft", None, "60 in"],
        ]
    )
    lines = md.splitlines()
    assert lines[0] == "| Item | Details \\| Notes | Extra |"
    assert lines[1] == "| --- | --- | --- |"
    assert "line1 line2" in lines[2]
    assert "| 6 to 8 ft |  | 60 in |" in lines[3]
    assert "None" not in md
    assert table_to_markdown([]) == ""
