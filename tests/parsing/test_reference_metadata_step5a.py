"""Step 5A metadata extraction tests using real DOCX/PDF extraction paths."""

from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from docx import Document

from backend.document_processing import process_document
from backend.parsing import (CitationStyle, FieldStatus, ReferenceParseStatus,
                               ReferenceRegionStatus, SourceType, dumps, loads,
                               validate_parsing_result)
from backend.parsing.docx_extractor import extract_docx
from backend.parsing.pdf_extractor import extract_pdf
from backend.parsing.reference_entry_segmenter import build_reference_parsing_result
from backend.parsing.reference_metadata_parser import parse_reference_metadata


def _docx(lines):
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def _pdf(lines):
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for index, line in enumerate(lines):
        page.insert_text((40, 70 + index * 32), line, fontsize=11)
    data = document.tobytes()
    document.close()
    return data


def _process(lines, style=CitationStyle.APA7, fmt="docx"):
    data = _docx(lines) if fmt == "docx" else _pdf(lines)
    return process_document(data, f"sample.{fmt}", style, "metadata-test")


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_apa_journal_metadata_and_roundtrip(fmt):
    result = _process(["References", "Lee, A., & Tan, B. (2022a). A useful study. "
                       "Journal of Tests, 12(3), 45-52. https://doi.org/10.1234/example"], fmt=fmt)
    assert len(result.reference_entries) == 1
    parsed = result.reference_entries[0].parsed_reference
    assert [author.value for author in parsed.authors] == ["Lee, A.", "Tan, B."]
    assert parsed.publication_year.value == "2022"
    assert parsed.year_suffix.value == "a"
    assert parsed.work_title.value == "A useful study"
    assert parsed.journal_title.value == "Journal of Tests"
    assert parsed.volume.value == "12"
    assert parsed.issue.value == "3"
    assert parsed.page_range.value == "45-52"
    assert parsed.doi.value == "10.1234/example"
    assert parsed.source_type is SourceType.JOURNAL_ARTICLE
    assert loads(dumps(result)) == result


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_apa_corporate_undated_and_particles(fmt):
    result = _process(["References",
                       "dos Santos, E. A. (2024). A paper. Journal One, 2, 1-3.",
                       "Recite. (n.d.-b). Product tour. https://recite.example/tour",
                       "World Health Organization (2024). Global report. World Health Organization."], fmt=fmt)
    assert len(result.reference_entries) == 3
    first, second, third = [entry.parsed_reference for entry in result.reference_entries]
    assert first.authors[0].value == "dos Santos, E. A."
    assert second.authors[0].value == "Recite"
    assert second.publication_date.value == "n.d.-b"
    assert second.publication_year.field_status is FieldStatus.ABSENT
    assert second.year_suffix.value == "b"
    assert third.authors[0].value == "World Health Organization"
    assert third.publication_year.value == "2024"
    assert all(entry.parsed_reference.raw_text == entry.raw_text for entry in result.reference_entries)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_ieee_numbered_journal_and_year_disambiguation(fmt):
    result = _process(["References", '[15] A. Lee and B. Tan, "First work," '
                       "Journal of Tests, vol. 12, no. 3, pp. 45-52, 2023, doi: 10.1234/example."],
                      CitationStyle.IEEE, fmt)
    assert len(result.reference_entries) == 1
    parsed = result.reference_entries[0].parsed_reference
    assert parsed.reference_number == 15
    assert [author.value for author in parsed.authors] == ["A. Lee", "B. Tan"]
    assert parsed.work_title.value == "First work"
    assert parsed.journal_title.value == "Journal of Tests"
    assert parsed.volume.value == "12"
    assert parsed.issue.value == "3"
    assert parsed.page_range.value == "45-52"
    assert parsed.publication_year.value == "2023"
    assert parsed.doi.value == "10.1234/example"
    validate_parsing_result(result)


def test_missing_fields_are_not_invented_and_similar_entries_stay_separate():
    result = _process(["References", "Lee, A. (2022a). First work.",
                       "Lee, A. (2022b). Second work.",
                       "A practical guide to citations. (2020). Example Press."])
    assert len(result.reference_entries) == 3
    first, second, title_first = [entry.parsed_reference for entry in result.reference_entries]
    assert first.year_suffix.value == "a" and second.year_suffix.value == "b"
    assert first.work_title.value == "First work" and second.work_title.value == "Second work"
    assert title_first.authors == ()
    assert title_first.work_title.value == "A practical guide to citations"
    assert title_first.publication_year.value == "2020"
    assert all(parsed.doi is None for parsed in (first, second, title_first))
    incomplete = _process(["References", "Lee, A. (2022). Work. Journal of Tests."])
    partial = incomplete.reference_entries[0].parsed_reference
    assert partial.volume is None and partial.page_range is None
    assert partial.parse_status is ReferenceParseStatus.PARTIAL


def test_unparseable_entry_is_explicitly_unresolved():
    result = _process(["References", "Unparseable reference fragment."])
    assert len(result.reference_entries) == 1
    parsed = result.reference_entries[0].parsed_reference
    assert parsed.authors == () and parsed.publication_year is None
    assert parsed.parse_status is ReferenceParseStatus.UNRESOLVED
    assert parsed.diagnostic_ids


def test_retrieval_date_and_proceedings_are_not_journals():
    result = _process(["References",
                       "Recite. (n.d.-a). Features and product tour. Retrieved October 4, 2026, from https://recite.example/tour",
                       "Lee, A. (2022). A conference paper. CEUR Workshop Proceedings, 3989, 38-52."])
    web, conference = [entry.parsed_reference for entry in result.reference_entries]
    assert web.journal_title is None and web.volume is None
    assert web.source_type is SourceType.WEBPAGE
    assert conference.journal_title is None
    assert conference.source_type is SourceType.CONFERENCE_PAPER


def test_ieee_label_and_url_numbers_are_not_publication_year():
    result = _process(["References",
                       '[2024] A. Lee, "Undated work," Journal of Tests, vol. 2, https://example.org/archive/2023.'],
                      CitationStyle.IEEE)
    parsed = result.reference_entries[0].parsed_reference
    assert parsed.reference_number == 2024
    assert parsed.publication_year is None
    assert parsed.url.value == "https://example.org/archive/2023"


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_wrapped_metadata_uses_each_source_block(fmt):
    result = _process(["References", "Lee, A. (2022). A wrapped article title",
                       "continues. Journal of Tests, 12(3), 45-52."], fmt=fmt)
    assert len(result.reference_entries) == 1
    entry = result.reference_entries[0]
    parsed = entry.parsed_reference
    assert parsed.work_title.value == "A wrapped article title continues"
    assert len(parsed.work_title.source_spans) == 2
    assert len({span.block_id for span in parsed.work_title.source_spans}) == 2
    validate_parsing_result(result)


def test_real_chapter2_preserves_all_29_entries_and_provenance():
    path = Path(__file__).parents[1] / "fixtures" / "phase2" / "CiteGuard_Chapter_2_V6.docx"
    extraction = extract_docx(path.read_bytes(), document_id="chapter2-metadata", filename=path.name,
                              citation_style=CitationStyle.APA7)
    before = build_reference_parsing_result(extraction)
    after = parse_reference_metadata(before)
    assert len(before.reference_entries) == len(after.reference_entries) == 29
    assert [(entry.reference_id, entry.entry_index, entry.raw_text, entry.source_spans)
            for entry in before.reference_entries] == [
                (entry.reference_id, entry.entry_index, entry.raw_text, entry.source_spans)
                for entry in after.reference_entries]
    assert all(entry.parsed_reference is not None for entry in after.reference_entries)
    assert [entry.parsed_reference.authors[0].value for entry in after.reference_entries
            if entry.raw_text.startswith(("HumanFlow.", "Recite.", "ScholarBits."))] == [
                "HumanFlow", "Recite", "Recite", "ScholarBits", "ScholarBits"]
    validate_parsing_result(after)


def test_partial_interim_pdf_retains_source_backed_reference_metadata():
    path = Path(__file__).parents[1] / "fixtures" / "phase2" / "Interim_Report_Ambiguous.pdf"
    result = process_document(path.read_bytes(), path.name, CitationStyle.APA7, "interim-metadata")
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert len(result.reference_entries) == 31
    assert any(entry.segmentation_status.value == "AMBIGUOUS" for entry in result.reference_entries)
    assert all(entry.parsed_reference is not None for entry in result.reference_entries)
    validate_parsing_result(result)
