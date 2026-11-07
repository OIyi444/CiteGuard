"""Targeted Step 4 review regressions through real DOCX/PDF extraction."""

import pytest

from backend.parsing import CitationDetectionStatus, CitationStyle
from test_citation_step4 import docx, pdf, run, texts


def extracted(lines, style, file_type):
    return docx(lines, style) if file_type == "docx" else pdf([lines], style)


@pytest.mark.parametrize("file_type", ["docx", "pdf"])
def test_narrative_citation_followed_by_sentence_is_not_a_reference(file_type):
    result = run(extracted(["Smith (2022). The results support the theory."],
                           CitationStyle.APA7, file_type))
    assert texts(result) == ["Smith (2022)"]
    occurrence = result.citation_occurrences[0]
    assert occurrence.citation_form == "narrative"
    assert (occurrence.author_expression, occurrence.publication_year) == ("Smith", "2022")
    span = result.citation_groups[0].source_spans[0]
    block = next(block for block in result.text_blocks if block.block_id == span.block_id)
    assert block.raw_text[span.start_offset:span.end_offset] == "Smith (2022)"


@pytest.mark.parametrize("file_type", ["docx", "pdf"])
def test_corporate_narrative_followed_by_sentence_remains_detectable(file_type):
    result = run(extracted(["World Health Organization (2024). The authors report a trend."],
                           CitationStyle.APA7, file_type))
    assert texts(result) == ["World Health Organization (2024)"]


@pytest.mark.parametrize("file_type", ["docx", "pdf"])
def test_unheaded_bibliography_entries_are_not_narrative_citations(file_type):
    result = run(extracted(["Smith, A. (2022). First work.",
                            "World Health Organization (2024). Global report.",
                            "Smith (2022). First work.",
                            "World Health Organization (2024). The Global Report."],
                           CitationStyle.APA7, file_type))
    assert result.citation_groups == result.citation_occurrences == ()


@pytest.mark.parametrize("file_type", ["docx", "pdf"])
def test_section_label_is_not_a_confirmed_ieee_citation(file_type):
    result = run(extracted(["Please see Section [1] for details."],
                           CitationStyle.IEEE, file_type))
    assert result.citation_groups == result.citation_occurrences == ()


@pytest.mark.parametrize("file_type", ["docx", "pdf"])
def test_numbered_figure_source_remains_ambiguous_with_provenance(file_type):
    result = run(extracted(["Figure 2 [1] shows the design."],
                           CitationStyle.IEEE, file_type))
    assert texts(result) == ["[1]"]
    group, occurrence = result.citation_groups[0], result.citation_occurrences[0]
    assert group.detection_status is CitationDetectionStatus.AMBIGUOUS
    assert occurrence.detection_status is CitationDetectionStatus.AMBIGUOUS
    assert occurrence.reference_number == 1
    assert group.diagnostic_ids and occurrence.diagnostic_ids
    span = group.source_spans[0]
    block = next(block for block in result.text_blocks if block.block_id == span.block_id)
    assert block.raw_text[span.start_offset:span.end_offset] == "[1]"


@pytest.mark.parametrize("file_type", ["docx", "pdf"])
def test_ordinary_ieee_citation_stays_recognised(file_type):
    result = run(extracted(["Prior work [1] supports this."],
                           CitationStyle.IEEE, file_type))
    assert texts(result) == ["[1]"]
    assert result.citation_groups[0].detection_status is CitationDetectionStatus.RECOGNISED


@pytest.mark.parametrize("file_type", ["docx", "pdf"])
def test_undated_suffixes_keep_author_suffix_and_source(file_type):
    result = run(extracted(["(Smith, n.d.-a) and (Smith, n.d.-b) differ."],
                           CitationStyle.APA7, file_type))
    assert texts(result) == ["(Smith, n.d.-a)", "(Smith, n.d.-b)"]
    assert [(item.author_expression, item.publication_year, item.year_suffix)
            for item in result.citation_occurrences] == [
                ("Smith", None, "a"), ("Smith", None, "b")]
    blocks = {block.block_id: block for block in result.text_blocks}
    for group in result.citation_groups:
        span = group.source_spans[0]
        assert blocks[span.block_id].raw_text[span.start_offset:span.end_offset] == group.raw_text


@pytest.mark.parametrize("file_type", ["docx", "pdf"])
def test_unsupported_undated_suffix_has_candidate_diagnostic(file_type):
    result = run(extracted(["The work (Smith, n.d.-aa) is unclear."],
                           CitationStyle.APA7, file_type))
    assert result.citation_groups == result.citation_occurrences == ()
    assert any(item.code == "CITATION_CANDIDATE_UNRESOLVED"
               for item in result.diagnostics)


def test_narrative_undated_suffix_and_ieee_grouped_forms_remain_supported():
    apa = run(docx(["Smith (n.d.-a) discusses this."]))
    assert texts(apa) == ["Smith (n.d.-a)"]
    assert apa.citation_occurrences[0].year_suffix == "a"
    ieee = run(docx(["Prior work [1, 2] and [3]–[5] agrees."], CitationStyle.IEEE))
    assert texts(ieee) == ["[1, 2]", "[3]–[5]"]
    assert [item.reference_number for item in ieee.citation_occurrences] == [1, 2, 3, 4, 5]
