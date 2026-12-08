"""Unit tests for semantic and table-aware document chunking."""

import pytest

from app.config import settings
from app.services.chunking import ChunkingService, DocumentChunk, split_markdown_table
from app.services.extractors import PageContent

pytestmark = pytest.mark.unit

SIMPLE_TEXT = """
SAFETY PROTOCOL FOR UNDERGROUND MINING

1. VENTILATION

All underground coal mines must maintain adequate ventilation. Workers should
ensure that air velocity meets MSHA requirements. Methane levels must be
monitored continuously throughout the shift.

2. PERSONAL PROTECTIVE EQUIPMENT

All personnel entering underground areas must wear approved hard hats with
headlamps, self-rescuer devices, and steel-toed safety boots. PPE inspections
must be performed daily before each shift begins.
"""


def _make_table(n_rows: int, label: str = "[Table 1 on page 5]") -> str:
    rows = [f"| {h} ft | {36 + h} in | 4.0 ft | Resin |" for h in range(n_rows)]
    return (
        f"{label}\n"
        "| Mining Height | Bolt Length | Spacing | Support |\n"
        "| --- | --- | --- | --- |\n" + "\n".join(rows)
    )


def _chunk(text: str, page: int = 5):
    pages = [PageContent(page_number=page, text=text, char_start=0, char_end=len(text))]
    return ChunkingService().chunk_document(full_text=text, pages=pages)


def test_chunk_document_structure_pages_and_sections():
    chunker = ChunkingService(chunk_size=100, chunk_overlap=20, min_chunk_words=5)
    half = len(SIMPLE_TEXT) // 2
    pages = [
        PageContent(
            page_number=1, text=SIMPLE_TEXT[:half], char_start=0, char_end=half
        ),
        PageContent(
            page_number=2,
            text=SIMPLE_TEXT[half:],
            char_start=half,
            char_end=len(SIMPLE_TEXT),
        ),
    ]
    chunks = chunker.chunk_document(SIMPLE_TEXT, pages)
    assert chunks
    for c in chunks:
        assert isinstance(c, DocumentChunk)
        assert c.chunk_index >= 0 and c.text.strip()
        assert all(isinstance(p, int) and p >= 1 for p in c.page_numbers)


def test_chunk_empty_whitespace_and_no_pages_fallback():
    chunker = ChunkingService(chunk_size=100, chunk_overlap=20, min_chunk_words=5)
    assert chunker.chunk_document("", []) == []
    assert chunker.chunk_document("   \n\n\t   ", []) == []

    chunks = chunker.chunk_document(SIMPLE_TEXT, [])
    assert chunks and all(c.page_numbers == [1] for c in chunks)


def test_large_document_respects_max_chunk_chars():
    prose = " ".join(
        f"Ventilation requirement number {i} applies to all sections."
        for i in range(120)
    )
    table = "| A | B |\n| --- | --- |\n" + "\n".join(
        f"| {h} | {h * 2} |" for h in range(200)
    )
    chunks = _chunk(f"{prose}\n\n{table}")
    assert 1 < len(chunks) < 100
    assert all(len(c.text) <= settings.MAX_CHUNK_CHARS for c in chunks)


def test_large_table_splits_with_repeated_headers_and_caption():
    caption = "Roof bolt patterns shall conform to the schedule below."
    chunks = _chunk(f"{caption}\n\n{_make_table(400)}")
    assert len(chunks) > 1
    assert caption in chunks[0].text
    assert sum(c.text.count("| Resin |") for c in chunks) == 400
    for c in chunks:
        assert len(c.text) <= settings.MAX_CHUNK_CHARS
        assert "| Mining Height | Bolt Length | Spacing | Support |" in c.text
        assert "| --- | --- | --- | --- |" in c.text


def test_repeated_identical_sentences_advance_offsets():
    repeated = "The mine foreman shall record the reading. " * 200
    pages = [
        PageContent(page_number=1, text=repeated[:2000], char_start=0, char_end=2000),
        PageContent(
            page_number=2,
            text=repeated[2000:],
            char_start=2000,
            char_end=len(repeated),
        ),
    ]
    chunks = ChunkingService().chunk_document(full_text=repeated, pages=pages)
    starts = [c.char_start for c in chunks]
    assert len(chunks) > 1
    assert starts == sorted(starts)
    assert len(set(starts)) > 1


def test_split_markdown_table_direct_and_wide_row():
    small = _make_table(5)
    assert split_markdown_table(small, max_chars=10_000) == [small.strip()]
    assert split_markdown_table("", 1000) == []

    parts = split_markdown_table(_make_table(500), max_chars=2000)
    assert len(parts) > 1 and all(len(p) <= 2000 for p in parts)

    wide = "| " + "x" * 3000 + " |"
    wide_parts = split_markdown_table(f"| A |\n| --- |\n{wide}", max_chars=500)
    assert any("x" * 3000 in p for p in wide_parts)
