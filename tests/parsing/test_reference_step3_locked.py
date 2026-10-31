"""Regression cases for organisation authors missing the APA period before date."""

import pytest
import pymupdf

from citeguard.parsing import CitationStyle, ReferenceRegionStatus, SegmentationStatus
from citeguard.parsing.pdf_extractor import extract_pdf
from test_reference_step3 import assert_provenance, docx, pdf, run


def extracted(source, lines):
    return docx([("References",), *lines]) if source == "DOCX" else pdf([["References", *lines]])


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
@pytest.mark.parametrize("organisation", ["World Health Organization", "United Nations"])
def test_missing_period_organisation_is_separate_ambiguous_reference(source, organisation):
    first = "Lee, A. (2022). First work."
    second = f"{organisation} (2024). Global report."
    result = run(extracted(source, [first, second]))
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert [entry.raw_text for entry in result.reference_entries] == [first, second]
    assert result.reference_entries[0].segmentation_status is SegmentationStatus.CONFIDENT
    assert result.reference_entries[1].segmentation_status is SegmentationStatus.AMBIGUOUS
    assert result.reference_entries[0].source_spans[0].block_id != result.reference_entries[1].source_spans[0].block_id
    assert any(d.code == "AMBIGUOUS_ENTRY_BOUNDARY" for d in result.diagnostics)
    assert_provenance(result)


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
@pytest.mark.parametrize("organisation", ["World Health Organization", "United Nations"])
def test_missing_period_organisation_continues_unfinished_entry(source, organisation):
    lines = ["Lee, A. (2022). Analysis of",
             f"{organisation} (2024). Global report."]
    result = run(extracted(source, lines))
    assert [entry.raw_text for entry in result.reference_entries] == [" ".join(lines)]
    assert result.reference_entries[0].segmentation_status is SegmentationStatus.AMBIGUOUS
    assert_provenance(result)


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
def test_organisation_mention_without_bibliographic_date_punctuation_is_continuation(source):
    lines = ["Lee, A. (2022). First work.",
             "United Nations (2024) figures are discussed in this report."]
    result = run(extracted(source, lines))
    assert [entry.raw_text for entry in result.reference_entries] == [" ".join(lines)]
    assert_provenance(result)


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
def test_missing_period_candidate_within_one_original_block_is_not_split(source):
    first = "Lee, A. (2022). First work."
    second = "World Health Organization (2024). Global report."
    if source == "DOCX":
        extraction = docx([("References",), first + "\n" + second])
    else:
        document = pymupdf.open()
        page = document.new_page(width=600, height=800)
        page.insert_text((40, 80), "References")
        page.insert_text((40, 120), first + "\n" + second)
        extraction = extract_pdf(document.tobytes(), document_id="same-block",
                                 filename="same-block.pdf", citation_style=CitationStyle.APA7)
        document.close()
    result = run(extraction)
    assert len(result.reference_entries) == 1
    assert result.reference_entries[0].raw_text == first + " " + second
    assert result.reference_entries[0].segmentation_status is SegmentationStatus.AMBIGUOUS
    assert len({span.block_id for span in result.reference_entries[0].source_spans}) == 1
    assert_provenance(result)
