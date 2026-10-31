"""Synthetic Step 3 cases; none are independently annotated Ground Truth."""

from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from docx import Document

from citeguard.parsing import (
    CharacterOrigin, CitationStyle, ContractValidationError, Diagnostic, DiagnosticSeverity, DocumentExtractionResult,
    DocumentFormat, DocumentInfo, ExtractionStatus, ReferenceRegion,
    ReferenceRegionStatus, SegmentationStatus, SourceSpan, OffsetMap, dumps, loads,
    validate_parsing_result,
)
from citeguard.parsing.docx_extractor import extract_docx
from citeguard.parsing.pdf_extractor import extract_pdf
from citeguard.parsing.reference_section_detector import detect_reference_section
from citeguard.parsing.reference_entry_segmenter import (
    build_reference_parsing_result, segment_reference_entries, validate_step3_result,
)


def docx(lines, style=CitationStyle.APA7):
    document = Document()
    for text in lines:
        if isinstance(text, tuple):
            document.add_heading(text[0], level=1)
        else:
            document.add_paragraph(text)
    stream = BytesIO()
    document.save(stream)
    return extract_docx(stream.getvalue(), document_id="step3-doc", filename="sample.docx",
                        citation_style=style)


def pdf(pages, style=CitationStyle.APA7):
    document = pymupdf.open()
    for lines in pages:
        page = document.new_page(width=600, height=800)
        for index, line in enumerate(lines):
            page.insert_text((40, 80 + 25 * index), line, fontsize=12)
    payload = document.tobytes()
    document.close()
    return extract_pdf(payload, document_id="step3-pdf", filename="sample.pdf",
                       citation_style=style)


def run(extraction):
    result = build_reference_parsing_result(extraction)
    validate_parsing_result(result)
    return result


def entry_texts(result):
    return [entry.raw_text for entry in result.reference_entries]


def assert_provenance(result):
    blocks = {block.block_id: block for block in result.text_blocks}
    region = result.reference_region
    coverage = {}
    for span in region.source_spans:
        coverage.setdefault(span.block_id, []).append((span.start_offset, span.end_offset))
    for entry in result.reference_entries:
        for span in entry.source_spans:
            assert any(a <= span.start_offset and span.end_offset <= b
                       for a, b in coverage[span.block_id])
            assert blocks[span.block_id].raw_text[span.start_offset:span.end_offset].strip()


@pytest.mark.parametrize("factory,style,lines,expected", [
    (docx, CitationStyle.APA7,
     ["Introduction", ("References",), "Lee, A. (2022). First work.",
      "Tan, B. (2023). Second work."], 2),
    (lambda x, s: pdf([x], s), CitationStyle.APA7,
     ["Introduction", "References", "Lee, A. (2022). First work.",
      "Tan, B. (2023). Second work."], 2),
    (docx, CitationStyle.IEEE,
     ["Introduction", ("REFERENCES",), '[1] A. Lee, "First work," Journal, 2022.',
      '[2] B. Tan, "Second work," Journal, 2023.'], 2),
    (lambda x, s: pdf([x], s), CitationStyle.IEEE,
     ["Introduction", "REFERENCES", '[1] A. Lee, "First work," Journal, 2022.',
      '[2] B. Tan, "Second work," Journal, 2023.'], 2),
])
def test_s3_t01_to_t04_standard_formats(factory, style, lines, expected):
    result = run(factory(lines, style))
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert result.reference_region.heading_text.strip().lower() == "references"
    assert len(result.reference_entries) == expected
    assert [entry.entry_index for entry in result.reference_entries] == [0, 1]
    assert [entry.reference_number for entry in result.reference_entries] == (
        [None, None] if style is CitationStyle.APA7 else [1, 2])
    assert all(entry.parsed_reference is None for entry in result.reference_entries)
    assert_provenance(result)


def test_s3_t05_toc_false_heading_excluded():
    result = run(docx(["Table of Contents", "Chapter 1 ........ 1",
                       "References ........ 45", "Introduction", "Body text.",
                       ("References",), "Lee, A. (2022). Actual work."]))
    assert result.reference_region.heading_block_id == result.text_blocks[5].block_id
    assert entry_texts(result) == ["Lee, A. (2022). Actual work."]


def test_exact_references_heading_inside_toc_is_excluded():
    result = run(docx(["Table of Contents", "References", "Chapter 2 ........ 5",
                       "Introduction", "Body text.", ("5.0 References",),
                       "Lee, A. (2022). Actual work."]))
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert result.reference_region.heading_text == "5.0 References"
    assert result.reference_region.heading_block_id == result.text_blocks[5].block_id


def test_heading_original_surrounding_whitespace_is_preserved():
    result = run(docx(["  REFERENCES  ", "Lee, A. (2022). Work."]))
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert result.reference_region.heading_text == "  REFERENCES  "


def test_s3_t06_appendix_ends_region():
    result = run(docx([("References",), "Lee, A. (2022). Work.",
                       ("Appendix A",), "Appendix content."]))
    assert entry_texts(result) == ["Lee, A. (2022). Work."]
    assert result.text_blocks[2].block_id not in {s.block_id for s in result.reference_region.source_spans}


def test_docx_other_major_heading_ends_reference_region():
    result = run(docx([("References",), "Lee, A. (2022). Work.",
                       ("Recommendations",), "Recommendation text."]))
    assert entry_texts(result) == ["Lee, A. (2022). Work."]
    assert result.text_blocks[2].block_id not in {s.block_id for s in result.reference_region.source_spans}


def test_pdf_appendix_heading_with_subtitle_ends_reference_region():
    result = run(pdf([["References", "Lee, A. (2022). Main work.",
                       "Appendix A: Survey", "Appendix response text."]]))
    assert entry_texts(result) == ["Lee, A. (2022). Main work."]
    assert result.text_blocks[2].block_id not in {s.block_id for s in result.reference_region.source_spans}


def test_s3_t07_apa_pdf_lines_one_entry():
    result = run(pdf([["References", "Lee, A. (2022). A long article title",
                       "continues in Journal Name, 12(3), 5-9.",
                       "https://doi.org/10.1234/example"]]))
    assert len(result.reference_entries) == 1
    assert "continues in Journal" in result.reference_entries[0].raw_text
    assert "https://doi.org" in result.reference_entries[0].raw_text
    assert len(result.reference_entries[0].source_spans) >= 2


def test_pdf_heading_and_entry_lines_in_one_text_block():
    source = pdf([["placeholder"]])
    raw = "References\nLee, A. (2022). One work."
    old = source.text_blocks[0]
    block = replace(old, raw_text=raw, analysis_text=raw,
                    offset_map=OffsetMap(tuple(CharacterOrigin((SourceSpan(old.block_id, i, i + 1),))
                                               for i in range(len(raw)))))
    source = replace(source, text_blocks=(block,))
    result = run(source)
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert entry_texts(result) == ["Lee, A. (2022). One work."]
    assert result.reference_region.heading_block_id == result.reference_entries[0].source_spans[0].block_id
    assert result.reference_entries[0].source_spans[0].start_offset > 0


def test_s3_t08_ieee_cross_page_entry():
    result = run(pdf([["References", '[1] A. Lee, "Long title,"'],
                      ["Journal Name, vol. 2, 2022.", '[2] B. Tan, "Other," 2023.']],
                     CitationStyle.IEEE))
    assert [entry.reference_number for entry in result.reference_entries] == [1, 2]
    first = result.reference_entries[0]
    blocks = {b.block_id: b for b in result.text_blocks}
    assert {blocks[s.block_id].source_location.page_number for s in first.source_spans} == {1, 2}
    assert "Journal Name" in first.raw_text


@pytest.mark.parametrize("line", [
    "World Health Organization. (2021). Global report.",
    "A practical guide. (2020). Publisher.",
    "Lee, A. (n.d.). Undated work.",
    "Lee A 2022. Incorrect punctuation but retained.",
    "Lee, A. (2022). Work. https://doi.org/10.1234/example",
    "Incomplete reference without a date or title",
])
def test_s3_t09_to_t12_apa_variants_and_incomplete(line):
    result = run(docx([("References",), line]))
    assert len(result.reference_entries) == 1
    assert result.reference_entries[0].raw_text == line
    assert_provenance(result)


def test_s3_t13_ieee_missing_number_retained_as_ambiguous():
    result = run(docx([("References",), '[1] A. Lee, "First," 2022.',
                       'B. Tan, "Second," 2023.', '[3] C. Ng, "Third," 2024.'], CitationStyle.IEEE))
    assert len(result.reference_entries) == 3
    assert [e.reference_number for e in result.reference_entries] == [1, None, 3]
    assert result.reference_entries[1].segmentation_status is SegmentationStatus.AMBIGUOUS


def test_s3_t14_ieee_repeats_gaps_out_of_order():
    result = run(docx([("References",), '[1] A. Lee, "One," 2022.',
                       '[3] B. Tan, "Two," 2023.', '[3] C. Ng, "Three," 2024.',
                       '[7] D. Kay, "Four," 2025.', '[2] E. Lim, "Five," 2026.'],
                      CitationStyle.IEEE))
    assert [e.reference_number for e in result.reference_entries] == [1, 3, 3, 7, 2]
    assert all(e.segmentation_status is SegmentationStatus.CONFIDENT for e in result.reference_entries)


def test_s3_t15_multiple_apa_entries_one_paragraph():
    result = run(docx([("References",),
                       "Lee, A. (2022). First work. Tan, B. (2023). Second work."]))
    assert entry_texts(result) == ["Lee, A. (2022). First work.",
                                   "Tan, B. (2023). Second work."]
    assert result.reference_entries[0].source_spans[0].block_id == result.reference_entries[1].source_spans[0].block_id


def test_s3_t16_one_apa_entry_multiple_docx_paragraphs():
    result = run(docx([("References",), "Lee, A. (2022). A long title",
                       "continued in Journal Name, 12(2), 1-4."]))
    assert len(result.reference_entries) == 1
    assert len(result.reference_entries[0].source_spans) == 2
    assert "continued in Journal" in result.reference_entries[0].raw_text


def test_apa_capitalized_publication_continuation_is_not_new_entry():
    result = run(docx([("References",), "Lee, A. (2022). Article title.",
                       "Journal of Research, 12(2), 1-4."]))
    assert len(result.reference_entries) == 1
    assert "Journal of Research" in result.reference_entries[0].raw_text


def test_short_one_entry_reference_list_is_retained():
    result = run(docx([("References",), "[1] A."], CitationStyle.IEEE))
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert entry_texts(result) == ["[1] A."]
    assert result.reference_entries[0].reference_number == 1


def test_ieee_inline_bracket_number_in_reference_text_is_not_a_new_entry():
    result = run(docx([("References",), "[1] A. Lee, Title. [3] appears in the title text."],
                      CitationStyle.IEEE))
    assert len(result.reference_entries) == 1
    assert result.reference_entries[0].reference_number == 1


def test_s3_t17_absence_requires_success():
    result = run(docx(["Introduction", "Body text."]))
    assert result.reference_region.status is ReferenceRegionStatus.CONFIRMED_ABSENT
    assert result.reference_entries == ()
    assert result.reference_region.evidence


def test_s3_t18_competing_regions_ambiguous():
    result = run(docx([("References",), "Lee, A. (2022). Work.",
                       ("Chapter 6",), ("References",), "Tan, B. (2023). Other work."]))
    assert result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS
    assert result.reference_entries == ()
    assert any(d.code == "COMPETING_REFERENCE_SECTIONS" for d in result.diagnostics)


def test_s3_t19_uncertain_pdf_order_retained_with_warning():
    source = pdf([["References", '[1] A. Lee, "First," 2022.',
                   '[2] B. Tan, "Second," 2023.']], CitationStyle.IEEE)
    blocks = tuple(replace(block, quality_flags=("READING_ORDER_UNCERTAIN",))
                   for block in source.text_blocks)
    source = replace(source, extraction_status=ExtractionStatus.PARTIAL, text_blocks=blocks,
                     diagnostics=(Diagnostic("pdf-warn", "pdf_extraction", DiagnosticSeverity.WARNING,
                                             "READING_ORDER_UNCERTAIN", "Order uncertain."),))
    result = run(source)
    assert result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS
    assert result.reference_entries == ()
    assert result.reference_region.diagnostic_ids


def test_actual_two_column_pdf_diagnostic_blocks_confident_region():
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((40, 60), "References")
    page.insert_text((40, 140), "[1] A. Lee, First work, 2022.")
    page.insert_text((320, 140), "[2] B. Tan, Second work, 2023.")
    source = extract_pdf(document.tobytes(), document_id="cols", filename="cols.pdf",
                         citation_style=CitationStyle.IEEE)
    document.close()
    assert any(d.code == "READING_ORDER_UNCERTAIN" for d in source.diagnostics)
    result = run(source)
    assert result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS
    assert result.reference_entries == ()


def test_s3_t20_appendix_only_references_not_main():
    result = run(docx(["Introduction", ("Appendix A",),
                       ("References",), "Lee, A. (2022). Appendix source."]))
    assert result.reference_region.status is ReferenceRegionStatus.CONFIRMED_ABSENT
    assert result.reference_entries == ()


def test_failed_extraction_remains_ambiguous():
    source = DocumentExtractionResult(DocumentInfo("bad", "bad.docx", DocumentFormat.DOCX,
                                                    CitationStyle.APA7, None), ExtractionStatus.FAILED, ())
    result = run(source)
    assert result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS
    assert result.reference_entries == ()


def test_partial_extraction_away_from_references_can_continue():
    source = docx(["Introduction", ("References",), "Lee, A. (2022). Work."])
    source = replace(source, extraction_status=ExtractionStatus.PARTIAL,
                     diagnostics=(Diagnostic("x", "docx_extraction", DiagnosticSeverity.WARNING,
                                             "HEADER_FOOTER_OMITTED", "Header omitted."),))
    result = run(source)
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert len(result.reference_entries) == 1


def test_partial_pdf_image_only_page_before_reference_region_can_continue():
    source = pdf([["Cover page"], ["References", "Lee, A. (2022). Work."]])
    source = replace(source, extraction_status=ExtractionStatus.PARTIAL,
                     diagnostics=(Diagnostic("missing-page", "pdf_extraction", DiagnosticSeverity.WARNING,
                                             "IMAGE_ONLY_PAGE", "Physical page 1 has no selectable text."),))
    result = run(source)
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert entry_texts(result) == ["Lee, A. (2022). Work."]


def test_partial_extraction_inside_reference_region_is_ambiguous():
    source = docx([("References",), "Lee, A. (2022). Work."])
    blocks = tuple(replace(block, quality_flags=("UNSUPPORTED_INLINE_CONTENT",))
                   if block.raw_text.startswith("Lee") else block for block in source.text_blocks)
    source = replace(source, extraction_status=ExtractionStatus.PARTIAL, text_blocks=blocks)
    result = run(source)
    assert result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS
    assert result.reference_entries == ()


def test_heading_without_entries_is_not_absence():
    result = run(docx([("References",), ("Appendix A",), "Appendix text."]))
    assert result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS
    assert result.reference_entries == ()


def test_heading_followed_only_by_page_header_is_ambiguous():
    result = run(pdf([["References"], ["CiteGuard report", "2"]]))
    assert result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS
    assert result.reference_entries == ()
    assert any(d.code == "NO_SEGMENTABLE_REFERENCE_ENTRIES" for d in result.diagnostics)


def test_identical_entries_preserve_distinct_source_locations():
    result = run(docx([("References",), "Lee, A. (2022). Same.", "Lee, A. (2022). Same."]))
    assert len(result.reference_entries) == 2
    assert result.reference_entries[0].source_spans != result.reference_entries[1].source_spans


def test_header_and_page_number_not_entries():
    result = run(pdf([["References", '[1] A. Lee, "First," 2022.'],
                      ["CiteGuard report", "2", '[2] B. Tan, "Second," 2023.']],
                     CitationStyle.IEEE))
    assert [e.reference_number for e in result.reference_entries] == [1, 2]
    assert all("CiteGuard report" not in e.raw_text for e in result.reference_entries)


def test_roman_printed_page_number_is_not_an_entry():
    result = run(pdf([["References", "viii", "[1] A. Lee, First work, 2022."]],
                     CitationStyle.IEEE))
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert entry_texts(result) == ["[1] A. Lee, First work, 2022."]
    assert all("viii" not in entry.raw_text for entry in result.reference_entries)
    assert result.text_blocks[1].block_id not in {s.block_id for s in result.reference_region.source_spans}


def test_segmenter_rejects_source_outside_region():
    result = run(docx([("References",), "Lee, A. (2022). Work.",
                       ("Appendix A",), "Lee, A. (2022). Appendix work."]))
    forged = replace(result.reference_entries[0], raw_text="Lee, A. (2022). Appendix work.",
                     source_spans=(SourceSpan(result.text_blocks[3].block_id, 0,
                                              len(result.text_blocks[3].raw_text)),))
    with pytest.raises(ContractValidationError, match="outside ReferenceRegion"):
        validate_step3_result(replace(result, reference_entries=(forged,)))


def test_segmenter_rejects_invalid_region_source_span():
    source = docx([("References",), "Lee, A. (2022). Work."])
    region = ReferenceRegion(ReferenceRegionStatus.FOUND, "References", source.text_blocks[0].block_id,
                             (SourceSpan("missing", 0, 5),), ("supported",))
    with pytest.raises(ContractValidationError, match="invalid SourceSpan"):
        segment_reference_entries(source, region)


def test_step3_validator_accepts_entry_spanning_two_blocks_inside_region():
    result = run(docx([("References",), "Lee, A. (2022). Long title",
                       "continued in Journal Name, 12(2), 1-4."]))
    assert len(result.reference_entries[0].source_spans) == 2
    validate_step3_result(result)


def test_determinism_and_schema_round_trip():
    source = docx([("References",), "Lee, A. (2022). Work."])
    first = run(source)
    second = run(source)
    assert first == second
    assert loads(dumps(first)) == first


@pytest.mark.parametrize("filename,style,status,count", [
    ("apa_standard.docx", CitationStyle.APA7, ReferenceRegionStatus.FOUND, 2),
    ("apa_standard.pdf", CitationStyle.APA7, ReferenceRegionStatus.FOUND, 2),
    ("ieee_standard.docx", CitationStyle.IEEE, ReferenceRegionStatus.FOUND, 2),
    ("ieee_standard.pdf", CitationStyle.IEEE, ReferenceRegionStatus.FOUND, 2),
    ("toc_and_appendix.docx", CitationStyle.APA7, ReferenceRegionStatus.FOUND, 1),
    ("ambiguous_sections.docx", CitationStyle.APA7, ReferenceRegionStatus.AMBIGUOUS, 0),
    ("incomplete_entries.docx", CitationStyle.APA7, ReferenceRegionStatus.FOUND, 2),
    ("cross_page_ieee.pdf", CitationStyle.IEEE, ReferenceRegionStatus.FOUND, 2),
    ("two_column_uncertain.pdf", CitationStyle.IEEE, ReferenceRegionStatus.AMBIGUOUS, 0),
])
def test_reproducible_fixture_handoff(filename, style, status, count):
    path = Path(__file__).resolve().parents[1] / "fixtures" / "step3" / filename
    data = path.read_bytes()
    source = (extract_docx(data, document_id=filename, filename=filename, citation_style=style)
              if filename.endswith(".docx") else
              extract_pdf(data, document_id=filename, filename=filename, citation_style=style))
    result = run(source)
    assert result.reference_region.status is status
    assert len(result.reference_entries) == count
    if count:
        assert_provenance(result)
