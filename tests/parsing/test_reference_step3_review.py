"""Review regressions using the real Step 1/2 extraction paths."""

from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from docx import Document

from citeguard.parsing import (CitationStyle, ReferenceRegionStatus,
                               SegmentationStatus, dumps, loads)
from citeguard.parsing.docx_extractor import extract_docx
from citeguard.parsing.pdf_extractor import extract_pdf
from citeguard.parsing.reference_entry_segmenter import build_reference_parsing_result
from test_reference_step3 import assert_provenance, docx, pdf, run


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
def test_unicode_apa_author_starts_separate_reference(source):
    lines = ["References", "Lee, A. (2022). First work.",
             "Öztürk, A. (2023). Second work."]
    extracted = docx([(lines[0],), *lines[1:]]) if source == "DOCX" else pdf([lines])
    result = run(extracted)
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert [entry.raw_text for entry in result.reference_entries] == lines[1:]
    assert [entry.entry_index for entry in result.reference_entries] == [0, 1]
    assert_provenance(result)


def test_long_apa_author_list_starts_new_docx_reference():
    names = ", ".join(f"Author{i}, A." for i in range(18))
    second = f"{names}, & Öztürk, B. (2023). Long-list work."
    assert len(second.split("(2023)")[0]) > 100
    result = run(docx([("References",), "Lee, A. (2022). First work.", second]))
    assert [entry.raw_text for entry in result.reference_entries] == [
        "Lee, A. (2022). First work.", second]
    assert_provenance(result)


def test_unicode_apa_author_starts_second_entry_in_one_docx_paragraph():
    result = run(docx([("References",),
                       "Lee, A. (2022). First work. Öztürk, A. (2023). Second work."]))
    assert [entry.raw_text for entry in result.reference_entries] == [
        "Lee, A. (2022). First work.", "Öztürk, A. (2023). Second work."]
    assert result.reference_entries[0].source_spans[0].block_id == result.reference_entries[1].source_spans[0].block_id


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
def test_wrapped_apa_author_date_is_separate_but_ambiguous(source):
    lines = ["References", "Lee, A. (2022). First work.",
             "Öztürk, A., & Smith, B.", "(2023). Second work."]
    extracted = docx([(lines[0],), *lines[1:]]) if source == "DOCX" else pdf([lines])
    result = run(extracted)
    assert len(result.reference_entries) == 2
    assert result.reference_entries[0].raw_text == lines[1]
    assert result.reference_entries[1].raw_text == f"{lines[2]} {lines[3]}"
    assert result.reference_entries[1].segmentation_status is SegmentationStatus.AMBIGUOUS
    assert_provenance(result)


def test_pdf_author_list_wraps_before_final_author_and_date():
    result = run(pdf([["References", "Lee, A. (2022). First work.",
                       "Öztürk, A., &", "Smith, B. (2023). Second work."]]))
    assert len(result.reference_entries) == 2
    assert result.reference_entries[1].raw_text == "Öztürk, A., & Smith, B. (2023). Second work."
    assert result.reference_entries[1].segmentation_status is SegmentationStatus.AMBIGUOUS
    assert len(result.reference_entries[1].source_spans) == 2
    assert_provenance(result)


def test_pdf_unicode_publication_continuation_does_not_create_new_entry():
    result = run(pdf([["References", "Lee, A. (2022). First work.",
                       "Österreich Journal, 12(2), 1-4."]]))
    assert len(result.reference_entries) == 1
    assert "Österreich Journal" in result.reference_entries[0].raw_text
    assert_provenance(result)


def test_pdf_isolated_reference_word_inside_record_is_not_competing_heading():
    document = pymupdf.open()
    first = document.new_page(width=600, height=800)
    first.insert_text((40, 80), "References")
    first.insert_text((40, 120), "Lee, A. (2022). First work.")
    second = document.new_page(width=600, height=800)
    second.insert_text((40, 100), "15).\nReference\nchecker.")
    second.insert_text((330, 100), "Other table column text.")
    second.insert_text((40, 220), "Tan, B. (2023). Second work.")
    second.insert_text((40, 260), "Kim, C. (2024). Third work.")
    data = document.tobytes()
    document.close()
    extracted = extract_pdf(data, document_id="split-word", filename="split-word.pdf",
                            citation_style=CitationStyle.APA7)
    result = run(extracted)
    assert result.reference_region.heading_block_id is not None
    blocks = {block.block_id: block for block in extracted.text_blocks}
    assert blocks[result.reference_region.heading_block_id].source_location.page_number == 1
    assert not any(diag.code == "COMPETING_REFERENCE_SECTIONS" for diag in result.diagnostics)
    assert result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS


def test_docx_table_cell_reference_word_is_not_competing_heading():
    document = Document()
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Reference"
    table.cell(0, 1).text = "Lee, A. (2022). Table example."
    document.add_heading("References", level=1)
    document.add_paragraph("Tan, B. (2023). Actual work.")
    stream = BytesIO()
    document.save(stream)
    extracted = extract_docx(stream.getvalue(), document_id="table-heading",
                             filename="table-heading.docx", citation_style=CitationStyle.APA7)
    result = run(extracted)
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert [entry.raw_text for entry in result.reference_entries] == ["Tan, B. (2023). Actual work."]
    assert result.reference_region.heading_block_id == extracted.text_blocks[2].block_id


def test_two_genuine_pdf_reference_sections_remain_ambiguous():
    result = run(pdf([["References", "Lee, A. (2022). First work.",
                       "6.0 Conclusion", "Summary."],
                      ["References", "Tan, B. (2023). Second work."]]))
    assert result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS
    assert result.reference_entries == ()
    assert any(d.code == "COMPETING_REFERENCE_SECTIONS" for d in result.diagnostics)


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
def test_numbered_conclusion_stops_reference_region(source):
    lines = ["References", "Lee, A. (2022). One work.",
             "6.0 Conclusion", "This chapter summarises key findings."]
    extracted = docx([(lines[0],), *lines[1:]]) if source == "DOCX" else pdf([lines])
    result = run(extracted)
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert [entry.raw_text for entry in result.reference_entries] == [lines[1]]
    assert extracted.text_blocks[2].block_id not in {
        span.block_id for span in result.reference_region.source_spans}
    assert_provenance(result)


def test_bibliographic_numbering_is_not_major_section_end():
    result = run(pdf([["References", "Lee, A. (2022). One work.",
                       "6.0 Conclusion of the study, pages 1-2."]]))
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert len(result.reference_entries) == 1
    assert "6.0 Conclusion of the study" in result.reference_entries[0].raw_text


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
def test_short_toc_does_not_hide_actual_reference_heading(source):
    lines = ["Table of Contents", "References ........ 2",
             "References", "Lee, A. (2022). Actual work."]
    extracted = docx([(lines[0],), *lines[1:]]) if source == "DOCX" else pdf([lines])
    result = run(extracted)
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert result.reference_region.heading_block_id == extracted.text_blocks[2].block_id
    assert [entry.raw_text for entry in result.reference_entries] == [lines[3]]
    assert_provenance(result)
    assert loads(dumps(result)) == result


@pytest.mark.parametrize("first_entry", [
    "Öztürk, A. (2023). Actual work.",
    ", ".join(f"Author{i}, A." for i in range(18)) + ", & Öztürk, B. (2023). Long work.",
])
def test_short_toc_with_unicode_or_long_apa_first_entry(first_entry):
    result = run(docx([("Table of Contents",), "References ........ 2",
                       ("References",), first_entry]))
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert [entry.raw_text for entry in result.reference_entries] == [first_entry]
    assert_provenance(result)


def test_short_toc_exact_reference_entry_without_real_list_is_not_found():
    result = run(docx([("Table of Contents",), "References",
                       "Chapter 2 ........ 5", "Introduction", "Body text."]))
    assert result.reference_region.status is ReferenceRegionStatus.CONFIRMED_ABSENT
    assert result.reference_entries == ()


@pytest.mark.parametrize("filename,status,count", [
    ("unicode_apa.docx", ReferenceRegionStatus.FOUND, 2),
    ("long_authors.docx", ReferenceRegionStatus.FOUND, 2),
    ("wrapped_apa.pdf", ReferenceRegionStatus.FOUND, 2),
    ("numbered_boundary.pdf", ReferenceRegionStatus.FOUND, 1),
    ("short_toc.docx", ReferenceRegionStatus.FOUND, 1),
    ("short_toc.pdf", ReferenceRegionStatus.FOUND, 1),
    ("isolated_reference_table.pdf", ReferenceRegionStatus.AMBIGUOUS, 0),
])
def test_saved_review_fixture_handoff(filename, status, count):
    path = Path(__file__).resolve().parents[1] / "fixtures" / "step3_review" / filename
    data = path.read_bytes()
    extractor = extract_docx if filename.endswith(".docx") else extract_pdf
    source = extractor(data, document_id=filename, filename=filename,
                       citation_style=CitationStyle.APA7)
    result = run(source)
    assert result.reference_region.status is status
    assert len(result.reference_entries) == count
    if count:
        assert_provenance(result)
