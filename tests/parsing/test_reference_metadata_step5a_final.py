"""Adversarial Step 5A corrections through actual DOCX and PDF extraction."""

from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from docx import Document

from backend.document_processing import process_document
from backend.parsing import (CitationStyle, ReferenceParseStatus, SourceType,
                               validate_parsing_result)


def _process(fmt, style, reference):
    if fmt == "docx":
        document = Document()
        document.add_paragraph("References")
        document.add_paragraph(reference)
        stream = BytesIO()
        document.save(stream)
        payload = stream.getvalue()
    else:
        document = pymupdf.open()
        page = document.new_page(width=1200, height=800)
        page.insert_text((40, 70), "References", fontsize=10)
        page.insert_text((40, 100), reference, fontsize=10)
        payload = document.tobytes()
        document.close()
    result = process_document(payload, f"sample.{fmt}", style, "step5a-final")
    validate_parsing_result(result)
    assert len(result.reference_entries) == 1
    entry = result.reference_entries[0]
    assert entry.raw_text == reference
    return result, entry.parsed_reference


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
@pytest.mark.parametrize("journal", ["IEEE Trans. Comput.", "IEEE Trans. Inf. Theory"])
def test_ieee_abbreviated_journal_with_source_provenance(fmt, journal):
    result, parsed = _process(fmt, CitationStyle.IEEE,
                              f'[1] A. Lee, "A test," {journal}, vol. 8, no. 2, pp. 12-19, 2022.')
    assert parsed.journal_title.value == journal
    assert parsed.volume.value == "8"
    assert parsed.issue.value == "2"
    assert parsed.page_range.value == "12-19"
    assert parsed.publication_year.value == "2022"
    assert parsed.source_type is SourceType.JOURNAL_ARTICLE
    blocks = {block.block_id: block for block in result.text_blocks}
    assert "".join(blocks[span.block_id].raw_text[span.start_offset:span.end_offset]
                   for span in parsed.journal_title.source_spans) == journal


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
@pytest.mark.parametrize("container", ["Proc. IEEE Int. Conf. Comput.",
                                            "Editorial note. Appendix",
                                            "Editorial Note. Appendix"])
def test_ieee_periods_do_not_force_journal_classification(fmt, container):
    _, parsed = _process(fmt, CitationStyle.IEEE,
                         f'[1] A. Lee, "A test," {container}, vol. 8, no. 2, pp. 12-19, 2022.')
    assert parsed.journal_title is None
    assert parsed.source_type is not SourceType.JOURNAL_ARTICLE


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_ieee_publication_year_precedes_access_date(fmt):
    _, parsed = _process(fmt, CitationStyle.IEEE,
                         '[1] A. Lee, "A test," IEEE Transactions on Computing, '
                         'vol. 8, no. 2, pp. 12-19, 2022. Accessed: Jan. 10, 2025.')
    assert parsed.publication_year.value == "2022"
    assert parsed.page_range.value == "12-19"


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_ieee_access_title_label_volume_pages_and_url_do_not_supply_year(fmt):
    _, parsed = _process(fmt, CitationStyle.IEEE,
                         '[2024] A. Lee, "2021 review," IEEE Trans. Comput., '
                         'vol. 2023, no. 2, pp. 2020-2022. Accessed: Jan. 10, 2025. '
                         'https://example.org/2026')
    assert parsed.reference_number == 2024
    assert parsed.work_title.value == "2021 review"
    assert parsed.volume.value == "2023"
    assert parsed.page_range.value == "2020-2022"
    assert parsed.publication_year is None


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_ieee_retrieval_date_and_doi_components_do_not_supply_year(fmt):
    _, parsed = _process(fmt, CitationStyle.IEEE,
                         '[1] A. Lee, "A test," IEEE Trans. Comput., vol. 8, '
                         'pp. 12-19. Retrieved Jan. 10, 2025. doi: 10.1234/2026.')
    assert parsed.publication_year is None
    assert parsed.doi.value == "10.1234/2026"


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_ieee_competing_publication_years_remain_unresolved(fmt):
    _, parsed = _process(fmt, CitationStyle.IEEE,
                         '[1] A. Lee, "A test," IEEE Trans. Comput., '
                         'vol. 8, pp. 12-19, 2022, 2023.')
    assert parsed.publication_year is None
    assert parsed.parse_status is ReferenceParseStatus.PARTIAL


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
@pytest.mark.parametrize("title", ["U.S. reference problems", "Ph.D. research methods"])
def test_apa_internal_abbreviation_stays_in_title(fmt, title):
    result, parsed = _process(fmt, CitationStyle.APA7,
                              f"Lee, A. (2022). {title}. Journal of Tests, 12(2), 45-50.")
    assert parsed.work_title.value == title
    assert parsed.journal_title.value == "Journal of Tests"
    assert parsed.volume.value == "12"
    blocks = {block.block_id: block for block in result.text_blocks}
    assert "".join(blocks[span.block_id].raw_text[span.start_offset:span.end_offset]
                   for span in parsed.work_title.source_spans) == title


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_apa_abbreviation_can_be_complete_title_before_journal(fmt):
    _, parsed = _process(fmt, CitationStyle.APA7,
                         "Lee, A. (2022). U.S. Journal of Tests, 12(2), 45-50.")
    assert parsed.work_title.value == "U.S"
    assert parsed.journal_title.value == "Journal of Tests"


def test_real_chapter2_representative_metadata_and_entry_boundaries():
    path = Path(__file__).parents[1] / "fixtures" / "phase2" / "CiteGuard_Chapter_2_V6.docx"
    original = Document(path)
    heading = next(index for index, paragraph in enumerate(original.paragraphs)
                   if paragraph.text.strip().casefold() == "references")
    paragraphs = [(index, paragraph.text.strip())
                  for index, paragraph in enumerate(original.paragraphs)
                  if index > heading and paragraph.text.strip()]
    result = process_document(path.read_bytes(), path.name, CitationStyle.APA7, "step5a-real-final")
    validate_parsing_result(result)
    assert len(paragraphs) == len(result.reference_entries) == 29
    blocks = {block.block_id: block for block in result.text_blocks}
    for (paragraph_index, raw), entry in zip(paragraphs, result.reference_entries, strict=True):
        assert entry.raw_text == raw
        assert len(entry.source_spans) == 1
        span = entry.source_spans[0]
        assert blocks[span.block_id].source_location.paragraph_index == paragraph_index
        assert blocks[span.block_id].raw_text[span.start_offset:span.end_offset] == raw
    by_start = {entry.raw_text.split(" (", 1)[0]: entry.parsed_reference
                for entry in result.reference_entries}
    assert by_start["dos Santos, E. A., Peroni, S., & Mucheroni, M. L."].authors[0].value == "dos Santos, E. A."
    assert by_start["HumanFlow."].publication_date.value == "2026, August 15"
    assert by_start["Recite."].year_suffix.value == "b"
    assert by_start["ScholarBits."].year_suffix.value == "b"
    assert by_start["Divecha, C. A., Tullu, M. S., & Karande, S."].doi.value.startswith("10.")
