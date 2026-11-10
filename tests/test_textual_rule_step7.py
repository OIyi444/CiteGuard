"""Step 7 checks through actual DOCX/PDF extraction, with original-text evidence."""

from io import BytesIO
from dataclasses import replace

import pymupdf
import pytest
from docx import Document

from backend.document_processing import process_document
from backend.citation_reference_matching import match_citations
from backend.parsing import (CitationStyle, ExtractionStatus, ReferenceRegionStatus,
                             SegmentationStatus, SourceSpan)
from backend.textual_rule_checking import RuleFindingState, check_textual_rules


def _document(lines, style, fmt):
    if fmt == "docx":
        document = Document()
        for line in lines:
            document.add_paragraph(line)
        stream = BytesIO()
        document.save(stream)
        data = stream.getvalue()
    else:
        document = pymupdf.open()
        page = document.new_page(width=1300, height=900)
        for index, line in enumerate(lines):
            page.insert_text((40, 70 + index * 35), line, fontsize=10)
        data = document.tobytes()
        document.close()
    return process_document(data, f"step7.{fmt}", style, f"step7-{fmt}")


def _check(lines, style, fmt):
    parsed = _document(lines, style, fmt)
    return parsed, check_textual_rules(parsed, match_citations(parsed))


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_apa_two_author_connectors_and_source_spans(fmt):
    lines = ["Prior work (Lee and Tan, 2022) supports this.",
             "Lee & Tan (2022) found similar results.",
             "Other work (Lee & Tan, 2022) agrees.",
             "Lee and Tan (2022) confirmed it.", "References",
             "Lee, A., & Tan, B. (2022). First work. Journal of Tests, 8(2), 12-19."]
    parsed, result = _check(lines, CitationStyle.APA7, fmt)
    findings = [item for item in result.findings if item.rule_id.startswith("APA-CIT")]
    assert [item.rule_id for item in findings] == ["APA-CIT-01", "APA-CIT-02"]
    assert all(item.state is RuleFindingState.CONFIRMED for item in findings)
    assert all(item.citation_ids and item.source_spans for item in findings)
    blocks = {block.block_id: block for block in parsed.text_blocks}
    assert all(all(isinstance(span, SourceSpan) and
                   blocks[span.block_id].raw_text[span.start_offset:span.end_offset]
                   for span in item.source_spans) for item in findings)


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_ieee_range_notation_only_on_recognised_citations(fmt):
    parsed, result = _check(["Prior studies [1]-[3] support this.",
                             "Other studies [1], [2], [3] agree.",
                             "Please see Section [1] for details."], CitationStyle.IEEE, fmt)
    findings = [item for item in result.findings if item.rule_id == "IEEE-CIT-01"]
    assert len(findings) == 1
    assert findings[0].state is RuleFindingState.CONFIRMED
    assert len(findings[0].citation_ids) == 3
    assert len(findings[0].source_spans) > 0


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_ieee_grouped_numbers_use_separate_brackets(fmt):
    _, result = _check(["Prior work [1, 2] supports this.",
                        "Other work [1], [2] agrees."], CitationStyle.IEEE, fmt)
    findings = [item for item in result.findings if item.rule_id == "IEEE-CIT-03"]
    assert len(findings) == 1
    assert len(findings[0].citation_ids) == 2


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_apa_journal_date_separator_and_normal_entry(fmt):
    lines = ["Prior work (Lee, 2022) supports this.", "References",
             "Lee, A. (2022) First work. Journal of Tests, 8(2), 12-19.",
             "Tan, B. (2023). Second work. Journal of Tests, 9(2), 20-29."]
    parsed, result = _check(lines, CitationStyle.APA7, fmt)
    findings = [item for item in result.findings if item.rule_id == "APA-REF-01"]
    assert len(findings) == 1
    assert findings[0].reference_ids == (parsed.reference_entries[0].reference_id,)
    assert findings[0].source_spans
    assert "(2022) First" in findings[0].raw_text


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_ieee_journal_terminal_period_and_url_exception(fmt):
    lines = ["Prior work [1] supports this.", "References",
             '[1] A. Lee, "First work," Journal of Tests, vol. 8, no. 2, pp. 12-19, 2022',
             '[2] B. Tan, "Second work," Journal of Tests, vol. 9, no. 2, pp. 20-29, 2023.',
             '[3] C. Lim, "Third work," Journal of Tests, vol. 10, no. 2, pp. 30-39, 2024. https://example.org/3']
    parsed, result = _check(lines, CitationStyle.IEEE, fmt)
    findings = [item for item in result.findings if item.rule_id == "IEEE-REF-01"]
    assert len(findings) == 1
    assert findings[0].reference_ids == (parsed.reference_entries[0].reference_id,)
    assert findings[0].source_spans


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_ieee_bare_doi_requires_period_but_doi_url_does_not(fmt):
    lines = ["Prior work [1] supports this.", "References",
             '[1] A. Lee, "First work," Journal of Tests, vol. 8, no. 2, pp. 12-19, 2022, doi: 10.1234/first',
             '[2] B. Tan, "Second work," Journal of Tests, vol. 9, no. 2, pp. 20-29, 2023, doi: 10.1234/second.',
             '[3] C. Lim, "Third work," Journal of Tests, vol. 10, no. 2, pp. 30-39, 2024. https://doi.org/10.1234/third']
    parsed, result = _check(lines, CitationStyle.IEEE, fmt)
    assert all(entry.parsed_reference.doi is not None for entry in parsed.reference_entries)
    findings = [item for item in result.findings if item.rule_id == "IEEE-REF-01"]
    assert [item.reference_ids for item in findings] == [(parsed.reference_entries[0].reference_id,)]
    assert findings[0].state is RuleFindingState.CONFIRMED
    assert findings[0].source_spans


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_ieee_earlier_url_does_not_hide_missing_period_after_bare_doi(fmt):
    lines = ["Prior work [1] supports this.", "References",
             '[1] A. Lee, "First work," Journal of Tests, vol. 8, no. 2, pp. 12-19, 2022. '
             'https://example.org/article doi: 10.1234/first']
    parsed, result = _check(lines, CitationStyle.IEEE, fmt)
    assert parsed.reference_entries[0].parsed_reference.url is not None
    findings = [item for item in result.findings if item.rule_id == "IEEE-REF-01"]
    assert len(findings) == 1
    assert findings[0].reference_ids == (parsed.reference_entries[0].reference_id,)


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_ieee_journal_year_follows_page_range_when_both_are_sourced(fmt):
    lines = ["Prior work [1] supports this.", "References",
             '[1] A. Lee, "First work," Journal of Tests, vol. 8, no. 2, 2022, pp. 12-19.',
             '[2] B. Tan, "Second work," Journal of Tests, vol. 9, no. 2, pp. 20-29, 2023.',
             '[3] C. Lim, "Third work," Journal of Tests, vol. 10, no. 2, 2024, Art. no. 31001.']
    parsed, result = _check(lines, CitationStyle.IEEE, fmt)
    assert len(parsed.reference_entries) == 3
    assert all(entry.parsed_reference.source_type.value == "JOURNAL_ARTICLE"
               for entry in parsed.reference_entries)
    findings = [item for item in result.findings if item.rule_id == "IEEE-REF-04"]
    assert [item.reference_ids for item in findings] == [(parsed.reference_entries[0].reference_id,)]
    assert findings[0].state is RuleFindingState.CONFIRMED
    assert findings[0].source_spans


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_ieee_journal_order_uses_source_blocks_for_wrapped_entry(fmt):
    lines = ["Prior work [1] supports this.", "References",
             '[1] A. Lee, "First work," Journal of Tests, vol. 8, no. 2, 2022,',
             'pp. 12-19.']
    parsed, result = _check(lines, CitationStyle.IEEE, fmt)
    assert len(parsed.reference_entries) == 1
    entry = parsed.reference_entries[0]
    assert len(entry.source_spans) >= 2
    assert entry.parsed_reference.publication_year.source_spans[0].block_id != \
           entry.parsed_reference.page_range.source_spans[0].block_id
    findings = [item for item in result.findings if item.rule_id == "IEEE-REF-04"]
    assert len(findings) == 1
    assert findings[0].reference_ids == (entry.reference_id,)


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_ieee_conference_series_with_volume_is_not_a_journal_order_violation(fmt):
    parsed, result = _check([
        "Prior work [1] supports this.", "References",
        '[1] I. Goodfellow et al., “Generative adversarial nets,” Advances in Neural '
        'Information Processing Systems (NeurIPS), vol. 27, Dec. 2014, pp. 2672–2680.',
    ], CitationStyle.IEEE, fmt)
    assert len(parsed.reference_entries) == 1
    assert parsed.reference_entries[0].parsed_reference.source_type.value != "JOURNAL_ARTICLE"
    assert not [item for item in result.findings if item.rule_id == "IEEE-REF-04"]


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_ieee_uncertain_and_malformed_journal_sources_do_not_claim_field_order(fmt):
    parsed, result = _check([
        "Prior work [1], [2] supports this.", "References",
        '[1] A. Lee, "Research notes," Research Notes, 2022, pp. 12-19.',
        '[2] B. Tan, "Journal study," Journal of Tests, vol. 8, 2023, pages 20-29.',
    ], CitationStyle.IEEE, fmt)
    assert len(parsed.reference_entries) == 2
    assert not [item for item in result.findings if item.rule_id == "IEEE-REF-04"]


def test_unrecognised_text_and_unreliable_region_do_not_create_confirmed_findings():
    parsed, result = _check(["A mathematical interval [1-3] was measured.",
                             "References",
                             "Lee, A. (2022). First work."], CitationStyle.APA7, "docx")
    assert not result.findings
    assert result.document_id == parsed.document.document_id
    assert result.input_schema_version == parsed.schema_version


def test_repeated_citation_findings_keep_separate_ids_and_are_deterministic():
    parsed = _document(["Prior work (Lee and Tan, 2022) supports this.",
                        "More work (Lee and Tan, 2022) agrees."], CitationStyle.APA7, "docx")
    matching = match_citations(parsed)
    first = check_textual_rules(parsed, matching)
    assert first == check_textual_rules(parsed, matching)
    assert [item.finding_id for item in first.findings] == ["trf000001", "trf000002"]
    assert first.findings[0].citation_ids != first.findings[1].citation_ids


def test_partial_extraction_keeps_safe_local_evidence_but_skips_unsafe_block():
    parsed = _document(["Prior work (Lee and Tan, 2022) supports this.",
                        "Other work (Kim and Lim, 2023) agrees."], CitationStyle.APA7, "docx")
    partial = replace(parsed, extraction_status=ExtractionStatus.PARTIAL)
    assert len(check_textual_rules(partial, match_citations(partial)).findings) == 2
    unsafe = replace(partial.text_blocks[0], quality_flags=("READING_ORDER_UNCERTAIN",))
    marked = replace(partial, text_blocks=(unsafe, *partial.text_blocks[1:]))
    findings = check_textual_rules(marked, match_citations(marked)).findings
    assert len(findings) == 1
    assert "Kim and Lim" in findings[0].raw_text


def test_ambiguous_reference_boundary_downgrades_journal_finding():
    parsed = _document(["Prior work (Lee, 2022) supports this.", "References",
                        "Lee, A. (2022) First work. Journal of Tests, 8(2), 12-19."],
                       CitationStyle.APA7, "docx")
    ambiguous_entry = replace(parsed.reference_entries[0],
                              segmentation_status=SegmentationStatus.AMBIGUOUS)
    ambiguous_region = replace(parsed.reference_region,
                               status=ReferenceRegionStatus.AMBIGUOUS)
    marked = replace(parsed, reference_entries=(ambiguous_entry,),
                     reference_region=ambiguous_region)
    findings = check_textual_rules(marked, match_citations(marked)).findings
    assert len(findings) == 1
    assert findings[0].state is RuleFindingState.REVIEW_REQUIRED


def test_possible_organisation_author_is_never_confirmed_as_two_people():
    _, result = _check(["Prior work (Research and Development, 2022) supports this.",
                        "References",
                        "Research and Development. (2022). Organisation report."],
                       CitationStyle.APA7, "docx")
    assert all(item.state is RuleFindingState.REVIEW_REQUIRED
               for item in result.findings if item.rule_id == "APA-CIT-01")
