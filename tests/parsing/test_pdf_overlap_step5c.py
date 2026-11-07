"""Real and generated PDF regression cases for local overlap uncertainty."""

from pathlib import Path

import pymupdf

from backend.document_processing import process_document
from backend.parsing import CitationStyle, validate_parsing_result


ROOT = Path(__file__).resolve().parents[2]
MANUAL = ROOT / "tools" / "manual_test"


def _process(filename):
    path = MANUAL / filename
    result = process_document(path.read_bytes(), path.name, CitationStyle.IEEE,
                              f"overlap-{filename}")
    validate_parsing_result(result)
    return result


def _pdf(lines):
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for x, y, text in lines:
        page.insert_text((x, y), text, fontsize=11)
    data = document.tobytes()
    document.close()
    return data


def _check_occurrence_sources(result):
    blocks = {block.block_id: block for block in result.text_blocks}
    for occurrence in result.citation_occurrences:
        assert occurrence.source_spans
        assert all(span.block_id in blocks and
                   0 <= span.start_offset < span.end_offset <= len(blocks[span.block_id].raw_text)
                   for span in occurrence.source_spans)
        assert "".join(blocks[span.block_id].raw_text[span.start_offset:span.end_offset]
                       for span in occurrence.source_spans) == occurrence.raw_text


def test_example_01_pdf_recovers_all_eighteen_occurrences_in_its_longer_body():
    docx = _process("example 01.docx")
    pdf = _process("example 01.pdf")
    assert len(docx.reference_entries) == len(pdf.reference_entries) == 4
    assert len(docx.citation_occurrences) == 8
    assert len(pdf.citation_occurrences) == 18
    assert [item.reference_number for item in pdf.citation_occurrences[:8]] == [
        1, 1, 2, 2, 3, 3, 4, 4]
    assert not any(item.code == "OVERLAPPING_TEXT" for item in pdf.diagnostics)
    _check_occurrence_sources(pdf)


def test_example_14_pdf_recovers_citations_and_keeps_two_image_diagnostics():
    result = _process("example 14.pdf")
    assert len(result.reference_entries) == 4
    assert len(result.citation_groups) == 13
    assert len(result.citation_occurrences) == 15
    assert sum(item.code == "IMAGE_SKIPPED" for item in result.diagnostics) == 2
    assert not any(item.code == "OVERLAPPING_TEXT" for item in result.diagnostics)
    _check_occurrence_sources(result)


def test_harmless_adjacent_title_boxes_do_not_suppress_body_citation():
    data = _pdf([(40, 80, "Distributed Edge Intelligence"),
                 (40, 94, "and Network Security"),
                 (40, 150, "Prior work [1] supports this."),
                 (40, 200, "References"),
                 (40, 225, '[1] A. Lee, "First work," Journal of Tests, 2022.')])
    result = process_document(data, "title.pdf", CitationStyle.IEEE, "harmless-title")
    assert not any(item.code == "OVERLAPPING_TEXT" for item in result.diagnostics)
    assert [item.reference_number for item in result.citation_occurrences] == [1]


def test_genuine_overlap_flags_only_conflicting_blocks_and_keeps_safe_in_block_citation():
    data = _pdf([(40, 80, "Overlay one [1]"),
                 (45, 80, "Overlay two"),
                 (40, 150, "Prior work [1] supports this."),
                 (40, 200, "References"),
                 (40, 225, '[1] A. Lee, "First work," Journal of Tests, 2022.')])
    result = process_document(data, "overlap.pdf", CitationStyle.IEEE, "genuine-overlap")
    assert any(item.code == "OVERLAPPING_TEXT" for item in result.diagnostics)
    unsafe = [block for block in result.text_blocks if "Overlay" in block.raw_text]
    safe = next(block for block in result.text_blocks if "Prior work" in block.raw_text)
    assert unsafe and all("OVERLAPPING_TEXT" in block.quality_flags for block in unsafe)
    assert "OVERLAPPING_TEXT" not in safe.quality_flags
    assert [item.reference_number for item in result.citation_occurrences] == [1]
    _check_occurrence_sources(result)


def test_true_overlap_page_does_not_reconstruct_cross_block_citation():
    data = _pdf([(40, 60, "Overlay one"),
                 (45, 60, "Overlay two"),
                 (40, 150, "Prior work [1,"),
                 (40, 170, "2] supports this."),
                 (40, 230, "Independent work [3] supports this."),
                 (40, 280, "References"),
                 (40, 305, '[1] A. Lee, "First work," Journal of Tests, 2022.'),
                 (40, 330, '[2] B. Tan, "Second work," Journal of Tests, 2023.'),
                 (40, 355, '[3] C. Lim, "Third work," Journal of Tests, 2024.')])
    result = process_document(data, "overlap-cross.pdf", CitationStyle.IEEE,
                              "overlap-cross")
    assert any(item.code == "OVERLAPPING_TEXT" for item in result.diagnostics)
    assert [item.reference_number for item in result.citation_occurrences] == [3]


def test_multicolumn_reading_order_remains_uncertain():
    data = _pdf([(40, 100, "Prior work [1] supports this."),
                 (340, 100, "Other work [2] supports this."),
                 (40, 200, "Left lower text"),
                 (340, 200, "Right lower text")])
    result = process_document(data, "columns.pdf", CitationStyle.IEEE, "columns")
    assert any(item.code == "READING_ORDER_UNCERTAIN" for item in result.diagnostics)
    assert all("READING_ORDER_UNCERTAIN" in block.quality_flags
               for block in result.text_blocks)
    assert result.citation_occurrences == ()
