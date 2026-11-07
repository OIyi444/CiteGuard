"""Step 4 citation detection through real extraction and Schema 1.0."""

from dataclasses import replace
from io import BytesIO

import pymupdf
import pytest
from docx import Document

from backend.parsing import (CitationDetectionStatus, CitationStyle, ExtractionStatus,
                               ReferenceRegion, ReferenceRegionStatus, SourceSpan,
                               dumps, loads, validate_parsing_result)
from backend.parsing.docx_extractor import extract_docx
from backend.parsing.pdf_extractor import extract_pdf
from backend.parsing.reference_entry_segmenter import build_reference_parsing_result
from backend.parsing.citation_detector import detect_citations


def docx(lines, style=CitationStyle.APA7, split_run=False):
    document = Document()
    for line in lines:
        paragraph = document.add_paragraph()
        if split_run and "(2022)" in line:
            before, after = line.split("(2022)", 1)
            paragraph.add_run(before)
            paragraph.add_run("(20")
            paragraph.add_run("22)")
            paragraph.add_run(after)
        else:
            paragraph.add_run(line)
    stream = BytesIO()
    document.save(stream)
    return extract_docx(stream.getvalue(), document_id="step4-docx", filename="sample.docx",
                        citation_style=style)


def pdf(pages, style=CitationStyle.APA7, separate_blocks=False):
    document = pymupdf.open()
    for lines in pages:
        page = document.new_page(width=600, height=800)
        for index, line in enumerate(lines):
            page.insert_text((40, 80 + index * (35 if separate_blocks else 25)),
                             line, fontsize=12)
    payload = document.tobytes()
    document.close()
    return extract_pdf(payload, document_id="step4-pdf", filename="sample.pdf",
                       citation_style=style)


def run(extraction):
    result = detect_citations(build_reference_parsing_result(extraction))
    validate_parsing_result(result)
    assert loads(dumps(result)) == result
    return result


def texts(result):
    return [group.raw_text for group in result.citation_groups]


def assert_source(result):
    blocks = {block.block_id: block for block in result.text_blocks}
    for group in result.citation_groups:
        original = " ".join(blocks[span.block_id].raw_text[span.start_offset:span.end_offset]
                            for span in group.source_spans)
        assert " ".join(original.split()) == " ".join(group.raw_text.split())
        assert group.detection_status is CitationDetectionStatus.RECOGNISED
    for occurrence in result.citation_occurrences:
        assert occurrence.source_spans
        assert occurrence.citation_group_id in {group.citation_group_id
                                                for group in result.citation_groups}


def test_apa_parenthetical_multiple_sources_suffix_locator_and_repetition():
    result = run(docx(["Prior work (Smith, 2022a; Lee & Tan, 2023, pp. 4–5) agrees.",
                       "Again (Smith, 2022a)."] ))
    assert texts(result) == ["(Smith, 2022a; Lee & Tan, 2023, pp. 4–5)",
                             "(Smith, 2022a)"]
    assert [(item.author_expression, item.publication_year, item.year_suffix,
             item.source_locator) for item in result.citation_occurrences] == [
                 ("Smith", "2022", "a", None),
                 ("Lee & Tan", "2023", None, "pp. 4–5"),
                 ("Smith", "2022", "a", None)]
    assert result.citation_occurrences[1].parsed_authors == ("Lee", "Tan")
    assert result.citation_groups[0].group_type == "multi-source"
    assert_source(result)


def test_apa_narrative_unicode_particles_corporate_and_shared_years():
    result = run(docx(["Öztürk (2022) and dos Santos and Lee (2023) agree.",
                       "World Health Organization (2024) reports this.",
                       "Smith et al. (2020a) and (García-López, 2021) concur.",
                       "Several works (O’Neil, 2020, 2022) support it."]))
    assert texts(result) == ["Öztürk (2022)", "dos Santos and Lee (2023)",
                             "World Health Organization (2024)",
                             "Smith et al. (2020a)", "(García-López, 2021)",
                             "(O’Neil, 2020, 2022)"]
    assert [item.publication_year for item in result.citation_occurrences] == [
        "2022", "2023", "2024", "2020", "2021", "2020", "2022"]
    assert result.citation_occurrences[2].parsed_authors == ("World Health Organization",)
    assert_source(result)


@pytest.mark.parametrize("line", [
    "The year (2022) was unusual.", "See Figure 2 (2022) for context.",
    "This (Smith 2022) is incomplete.", "The range (2020–2022) is reported.",
    "The Results (2022) section follows.",
])
def test_apa_non_citation_and_malformed_text_is_not_confirmed(line):
    result = run(docx([line]))
    assert result.citation_groups == result.citation_occurrences == ()


def test_malformed_apa_candidate_is_diagnostic_only():
    result = run(docx(["This resembles a citation (Smith 2022)."] ))
    assert result.citation_groups == result.citation_occurrences == ()
    assert any(item.code == "CITATION_CANDIDATE_UNRESOLVED" for item in result.diagnostics)


def test_year_after_page_locator_is_not_silently_parsed():
    result = run(docx(["The evidence (Smith, 2020, p. 5, 2022) is unclear."]))
    assert result.citation_groups == result.citation_occurrences == ()
    assert any(item.code == "CITATION_CANDIDATE_UNRESOLVED" for item in result.diagnostics)


def test_unheaded_bibliography_line_is_not_a_narrative_citation():
    result = run(docx(["World Health Organization (2024). Global report."]))
    assert result.citation_groups == result.citation_occurrences == ()


def test_apa_docx_run_boundary_and_multiline_with_exact_offsets():
    result = run(docx(["According to Smith (2022), the result stands.",
                       "Evidence (Lee,\n2023) supports it."], split_run=True))
    assert texts(result) == ["Smith (2022)", "(Lee,\n2023)"]
    assert_source(result)


def test_apa_organisational_and_undated_parenthetical_citations():
    result = run(docx(["The guidance (World Health Organization, 2024) and "
                       "review (O'Neil, n.d.) agree."]))
    assert texts(result) == ["(World Health Organization, 2024)", "(O'Neil, n.d.)"]
    assert result.citation_occurrences[0].parsed_authors == ("World Health Organization",)
    assert result.citation_occurrences[1].publication_year is None


def test_apa_long_multi_source_group_is_not_truncated():
    sources = [f"Author{index}, 2022" for index in range(20)]
    citation = "(" + "; ".join(sources) + ")"
    result = run(docx(["Several studies " + citation + " agree."]))
    assert texts(result) == [citation]
    assert len(result.citation_occurrences) == 20


def test_ieee_grouped_and_ranges_preserve_numbers_and_source():
    result = run(docx(["Prior work [1] and [2], [4] agrees.",
                       "Later studies [1, 2, 5] and [6]–[8] agree."], CitationStyle.IEEE))
    assert texts(result) == ["[1]", "[2], [4]", "[1, 2, 5]", "[6]–[8]"]
    assert [item.reference_number for item in result.citation_occurrences] == [
        1, 2, 4, 1, 2, 5, 6, 7, 8]
    assert [item.raw_text for item in result.citation_occurrences[:3]] == [
        "[1]", "[2]", "[4]"]
    assert_source(result)


@pytest.mark.parametrize("citation", ["[1–3]", "[1]-[3]"])
def test_ieee_small_ranges_expand_with_range_provenance(citation):
    result = run(docx(["Prior work " + citation + " agrees."], CitationStyle.IEEE))
    assert texts(result) == [citation]
    assert [item.reference_number for item in result.citation_occurrences] == [1, 2, 3]
    assert all(item.source_spans == result.citation_groups[0].source_spans
               for item in result.citation_occurrences)


@pytest.mark.parametrize("line", [
    "[1] Introduction to the method", "The vector x[1] is defined.",
    "For x = [1], the result is clear.", "Figure [1] shows the design.",
    "The array [1, 2, 3] contains three values.",
    "The vector x ∈ [1, 2] is valid.",
    "Prior work [9]–[2] is unclear.", "Prior work [1]–[50] is unclear.",
])
def test_ieee_non_citation_and_unbounded_ranges_are_not_confirmed(line):
    result = run(docx([line], CitationStyle.IEEE))
    assert result.citation_groups == result.citation_occurrences == ()


def test_unsupported_ieee_range_is_diagnostic_only():
    result = run(docx(["Prior work [9]–[2] is unclear."], CitationStyle.IEEE))
    assert result.citation_groups == result.citation_occurrences == ()
    assert any(item.code == "CITATION_CANDIDATE_UNRESOLVED" for item in result.diagnostics)


def test_found_reference_content_and_heading_are_excluded():
    result = run(docx(["Main claim (Smith, 2022).", "References",
                       "Smith, A. (2022). Study with (Lee, 2021)."] ))
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert texts(result) == ["(Smith, 2022)"]


def test_ambiguous_reference_boundary_suppresses_unsafe_content():
    extraction = docx(["Main claim (Smith, 2022).", "References",
                       "Smith, A. (2022). Study with (Lee, 2021)."])
    step3 = build_reference_parsing_result(extraction)
    uncertain = replace(step3, reference_region=ReferenceRegion(
        ReferenceRegionStatus.AMBIGUOUS, heading_text="References",
        heading_block_id=step3.reference_region.heading_block_id), reference_entries=())
    result = detect_citations(uncertain)
    validate_parsing_result(result)
    assert texts(result) == ["(Smith, 2022)"]
    assert any(item.code == "CITATION_REGION_UNCERTAIN" for item in result.diagnostics)


def test_pdf_citations_do_not_cross_pages_or_uncertain_order():
    result = run(pdf([["Evidence (Smith, 2022) agrees.", "Incomplete (Lee,"],
                      ["2023) appears on another page."]]))
    assert texts(result) == ["(Smith, 2022)"]


def test_pdf_safe_adjacent_blocks_reconstruct_apa_citation():
    result = run(pdf([["Evidence (Smith,", "2022) supports it."]], separate_blocks=True))
    assert len(result.citation_groups) == 1
    assert result.citation_groups[0].raw_text == "(Smith, 2022)"
    assert len(result.citation_groups[0].source_spans) == 2
    assert_source(result)


def test_pdf_safe_adjacent_blocks_reconstruct_ieee_group():
    result = run(pdf([["Evidence [1,", "2] supports it."]], CitationStyle.IEEE,
                     separate_blocks=True))
    assert [item.reference_number for item in result.citation_occurrences] == [1, 2]
    assert len(result.citation_groups[0].source_spans) == 2
    assert_source(result)


def test_pdf_distant_blocks_do_not_reconstruct_citation():
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((40, 80), "Evidence (Smith,")
    page.insert_text((40, 200), "2022) is separate text.")
    payload = document.tobytes()
    document.close()
    result = run(extract_pdf(payload, document_id="distant", filename="sample.pdf",
                             citation_style=CitationStyle.APA7))
    assert result.citation_groups == result.citation_occurrences == ()


def test_partial_docx_keeps_citations_from_reliable_text():
    extraction = docx(["Evidence (Smith, 2022) supports this."])
    result = run(replace(extraction, extraction_status=ExtractionStatus.PARTIAL))
    assert texts(result) == ["(Smith, 2022)"]
    assert any(item.code == "CITATION_EXTRACTION_PARTIAL" for item in result.diagnostics)


def test_uncertain_pdf_block_is_not_confirmed():
    extraction = pdf([["Evidence (Smith, 2022) supports it."]])
    block = replace(extraction.text_blocks[0], quality_flags=("READING_ORDER_UNCERTAIN",))
    result = run(replace(extraction, text_blocks=(block,),
                         extraction_status=ExtractionStatus.PARTIAL))
    assert result.citation_groups == result.citation_occurrences == ()
    assert any(item.code == "CITATION_EXTRACTION_PARTIAL" for item in result.diagnostics)


def test_ieee_reference_numbers_are_excluded_from_pdf_body():
    result = run(pdf([["Prior evidence [1] supports this.", "References",
                       "[1] A. Lee, First work, 2022."]], CitationStyle.IEEE))
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert texts(result) == ["[1]"]


def test_failed_extraction_produces_no_actionable_citations():
    extraction = docx(["Evidence (Smith, 2022) exists."])
    failed = replace(extraction, extraction_status=ExtractionStatus.FAILED, text_blocks=())
    result = run(failed)
    assert result.citation_groups == result.citation_occurrences == ()
