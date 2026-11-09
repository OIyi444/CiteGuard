"""Step 5C consistency findings through real DOCX and PDF extraction."""

from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from docx import Document

from backend.citation_reference_matching import MatchStatus, match_citations
from backend.citation_reference_consistency import (
    FindingState, IssueType, check_consistency,
)
from backend.document_processing import process_document
from backend.parsing import CitationStyle, ExtractionStatus, ReferenceRegionStatus, dumps


def _document(lines, fmt):
    if fmt == "docx":
        document = Document()
        for line in lines:
            document.add_paragraph(line)
        output = BytesIO()
        document.save(output)
        return output.getvalue()
    document = pymupdf.open()
    page = document.new_page(width=1200, height=900)
    for index, line in enumerate(lines):
        page.insert_text((40, 70 + index * 30), line, fontsize=10)
    output = document.tobytes()
    document.close()
    return output


def _run(style, body, references, fmt):
    lines = [body, "References", *references]
    result = process_document(_document(lines, fmt), f"consistency.{fmt}",
                              CitationStyle(style), f"step5c-{fmt}")
    return result, match_citations(result)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_confirmed_missing_and_uncited_preserve_source_evidence(fmt):
    result, matching = _run("APA7", "Prior work (Lee, 2023) supports this.",
                            ["Tan, B. (2022). Different work."], fmt)
    findings = check_consistency(result, matching).findings
    assert [(item.issue_type, item.state) for item in findings] == [
        (IssueType.MISSING_REFERENCE, FindingState.CONFIRMED),
        (IssueType.UNCITED_REFERENCE, FindingState.CONFIRMED),
    ]
    assert findings[0].citation_ids == (result.citation_occurrences[0].citation_id,)
    assert findings[0].source_spans == result.citation_occurrences[0].source_spans
    assert findings[1].reference_ids == (result.reference_entries[0].reference_id,)
    assert findings[1].source_spans == result.reference_entries[0].source_spans


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_conflicting_year_is_review_item_with_candidate_not_confirmed_missing(fmt):
    result, matching = _run("APA7", "Prior work (Lee, 2023) supports this.",
                            ["Lee, A. (2022). First work."], fmt)
    findings = check_consistency(result, matching).findings
    assert findings[0].issue_type is IssueType.CITATION_REFERENCE_UNCERTAIN
    assert findings[0].state is FindingState.REVIEW_REQUIRED
    assert findings[0].reference_ids == (result.reference_entries[0].reference_id,)
    assert "2023" in " ".join(findings[0].evidence)
    assert "2022" in " ".join(findings[0].evidence)
    assert all(item.state is not FindingState.CONFIRMED for item in findings)
    assert not any(item.issue_type is IssueType.UNCITED_REFERENCE
                   and result.reference_entries[0].reference_id in item.reference_ids
                   for item in findings)


@pytest.mark.parametrize("filename,expected_occurrences", [
    ("example 03.docx", 8), ("example 03.pdf", 22),
])
def test_real_repeated_ieee_missing_numbers_keep_every_occurrence(filename, expected_occurrences):
    path = Path(__file__).parents[2] / "tools" / "manual_test" / filename
    result = process_document(path.read_bytes(), path.name, CitationStyle.IEEE,
                              "step5c-repeated-ieee")
    findings = check_consistency(result, match_citations(result)).findings
    missing = [item for item in findings if item.issue_type is IssueType.MISSING_REFERENCE]
    assert len(result.citation_occurrences) == expected_occurrences
    assert len(missing) == 4
    by_id = {item.citation_id: item for item in result.citation_occurrences}
    assert [by_id[item.citation_ids[0]].reference_number for item in missing] == [1, 2, 3, 4]
    all_ids = [citation_id for item in missing for citation_id in item.citation_ids]
    assert sorted(all_ids) == sorted(item.citation_id for item in result.citation_occurrences)
    for item in missing:
        assert len(item.citation_ids) >= 2
        assert item.state is FindingState.CONFIRMED
        assert item.source_spans == tuple(span for citation_id in item.citation_ids
                                          for span in by_id[citation_id].source_spans)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_repeated_apa_missing_key_keeps_both_citation_ids(fmt):
    result, matching = _run("APA7", "(Lee, 2023) and (Lee, 2023) agree.",
                            ["Tan, B. (2022). Different work."], fmt)
    missing = [item for item in check_consistency(result, matching).findings
               if item.issue_type is IssueType.MISSING_REFERENCE]
    assert len(missing) == 1
    assert missing[0].citation_ids == tuple(item.citation_id
                                            for item in result.citation_occurrences)
    assert len(missing[0].source_spans) == 2


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_repeated_uncertain_citation_is_one_review_issue_with_all_sources(fmt):
    result, _ = _run("APA7", "(Lee, 2023), (Lee, 2023), and (Tan, 2024) differ.",
                     ["Lee, A. (2023). First work."], fmt)
    result = replace(result, reference_region=replace(
        result.reference_region, status=ReferenceRegionStatus.AMBIGUOUS))
    matching = match_citations(result)
    uncertain = [item for item in check_consistency(result, matching).findings
                 if item.issue_type is IssueType.CITATION_REFERENCE_UNCERTAIN]
    assert len(result.citation_occurrences) == 3
    assert len(uncertain) == 2
    assert uncertain[0].citation_ids == tuple(
        item.citation_id for item in result.citation_occurrences[:2])
    assert uncertain[0].source_spans == tuple(
        span for item in result.citation_occurrences[:2] for span in item.source_spans)
    assert uncertain[0].state is FindingState.REVIEW_REQUIRED


def test_real_interim_pdf_groups_only_unresolved_citations():
    path = Path(__file__).parents[2] / "tests" / "fixtures" / "phase2" / "Interim_Report_Ambiguous.pdf"
    parsed = process_document(path.read_bytes(), path.name, CitationStyle.APA7,
                              "step5c-interim-grouping")
    matching = match_citations(parsed)
    uncertain = [item for item in check_consistency(parsed, matching).findings
                 if item.issue_type is IssueType.CITATION_REFERENCE_UNCERTAIN]
    assert parsed.reference_region.status is ReferenceRegionStatus.FOUND
    assert len(parsed.citation_occurrences) == 38
    assert len(uncertain) == 5
    assert all(item.state is FindingState.REVIEW_REQUIRED for item in uncertain)
    assert sorted(citation_id for item in uncertain for citation_id in item.citation_ids) == sorted(
        item.citation_id for item, decision in zip(parsed.citation_occurrences,
                                                  matching.decisions, strict=True)
        if decision.status is MatchStatus.UNRESOLVED)
    citation_spans = {span for item, decision in zip(parsed.citation_occurrences,
                                                    matching.decisions, strict=True)
                      if decision.status is MatchStatus.UNRESOLVED
                      for span in item.source_spans}
    finding_spans = {span for item in uncertain for span in item.source_spans}
    assert citation_spans <= finding_spans
    source_spans = {span for item in parsed.citation_occurrences for span in item.source_spans}
    source_spans.update(span for entry in parsed.reference_entries for span in entry.source_spans)
    assert finding_spans <= source_spans


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_distinct_apa_year_suffixes_remain_separate_missing_keys(fmt):
    result, matching = _run("APA7", "(Lee, 2023a) and (Lee, 2023b) differ.",
                            ["Tan, B. (2022). Different work."], fmt)
    missing = [item for item in check_consistency(result, matching).findings
               if item.issue_type is IssueType.MISSING_REFERENCE]
    assert len(missing) == 2
    assert [item.citation_ids for item in missing] == [
        (item.citation_id,) for item in result.citation_occurrences]


@pytest.mark.parametrize("filename,expected_ambiguous", [
    ("example 09.docx", 4), ("example 09.pdf", 10),
])
def test_real_ambiguous_candidates_are_not_also_uncited(filename, expected_ambiguous):
    path = Path(__file__).parents[2] / "tools" / "manual_test" / filename
    result = process_document(path.read_bytes(), path.name, CitationStyle.APA7,
                              "step5c-ambiguous-candidates")
    matching = match_citations(result)
    findings = check_consistency(result, matching).findings
    uncertain = [item for item in findings
                 if item.issue_type is IssueType.CITATION_REFERENCE_UNCERTAIN]
    uncited = [item for item in findings if item.issue_type is IssueType.UNCITED_REFERENCE]
    duplicates = [item for item in findings if item.issue_type is IssueType.DUPLICATE_REFERENCE]
    assert len(uncertain) == 2
    assert sum(len(item.citation_ids) for item in uncertain) == expected_ambiguous
    assert sorted(citation_id for item in uncertain for citation_id in item.citation_ids) == sorted(
        item.citation_id for item in matching.decisions
        if item.status.value in ("AMBIGUOUS", "UNRESOLVED", "UNMATCHED"))
    assert not uncited
    assert len(duplicates) == 2
    assert all(len(item.reference_ids) == 2 and item.source_spans for item in uncertain)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_unrelated_reference_still_gets_uncited_review_when_match_is_ambiguous(fmt):
    result, matching = _run("APA7", "(Lee, 2022) supports this.", [
        "Lee, A. (2022). First work.",
        "Lee, B. (2022). Second work.",
        "Tan, C. (2020). Unrelated work.",
    ], fmt)
    findings = check_consistency(result, matching).findings
    uncited = [item for item in findings if item.issue_type is IssueType.UNCITED_REFERENCE]
    assert [item.reference_ids for item in uncited] == [("ref000003",)]
    assert uncited[0].state is FindingState.REVIEW_REQUIRED


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_repeated_citations_do_not_make_reference_uncited(fmt):
    result, matching = _run("APA7", "(Lee, 2022) and (Lee, 2022) agree.",
                            ["Lee, A. (2022). First work."], fmt)
    assert len(result.citation_occurrences) == 2
    assert check_consistency(result, matching).findings == ()


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_partial_extraction_downgrades_missing_and_uncited(fmt):
    result, matching = _run("APA7", "Prior work (Lee, 2023) supports this.",
                            ["Tan, B. (2022). Different work."], fmt)
    partial = replace(result, extraction_status=ExtractionStatus.PARTIAL)
    findings = check_consistency(partial, matching).findings
    assert findings
    assert all(item.state is FindingState.REVIEW_REQUIRED for item in findings)
    assert not any(item.issue_type is IssueType.MISSING_REFERENCE for item in findings)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_duplicate_doi_and_distinct_same_year_works(fmt):
    result, matching = _run("APA7", "(Lee, 2022) supports this.", [
        "Lee, A. (2022). First work. https://doi.org/10.1234/Test",
        "Tan, B. (2021). Another title. doi:10.1234/test",
        "Lee, A. (2022a). Different work.",
        "Lee, A. (2022b). A separate work.",
    ], fmt)
    duplicates = [item for item in check_consistency(result, matching).findings
                  if item.issue_type is IssueType.DUPLICATE_REFERENCE]
    assert len(duplicates) == 1
    assert duplicates[0].reference_ids == ("ref000001", "ref000002")
    assert duplicates[0].state is FindingState.CONFIRMED
    assert "doi" in duplicates[0].reason
    assert len(duplicates[0].source_spans) >= 2
    second_uncited = next(item for item in check_consistency(result, matching).findings
                          if item.issue_type is IssueType.UNCITED_REFERENCE
                          and item.reference_ids == ("ref000002",))
    assert second_uncited.state is FindingState.REVIEW_REQUIRED


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_same_author_year_different_titles_are_not_duplicate(fmt):
    result, matching = _run("APA7", "(Lee, 2022) supports this.", [
        "Lee, A. (2022). First work.",
        "Lee, A. (2022). Second work.",
    ], fmt)
    assert not any(item.issue_type is IssueType.DUPLICATE_REFERENCE
                   for item in check_consistency(result, matching).findings)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_different_year_suffixes_are_not_duplicate_without_shared_doi(fmt):
    result, matching = _run("APA7", "(Lee, 2022a) supports this.", [
        "Lee, A. (2022a). First work.",
        "Lee, A. (2022b). First work.",
    ], fmt)
    assert not any(item.issue_type is IssueType.DUPLICATE_REFERENCE
                   for item in check_consistency(result, matching).findings)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_identical_ieee_content_with_different_numbers_is_duplicate(fmt):
    result, matching = _run("IEEE", "Prior work [1] supports this.", [
        '[1] A. Lee, "A work," Journal of Tests, 2022.',
        '[2] A. Lee, "A work," Journal of Tests, 2022.',
    ], fmt)
    duplicates = [item for item in check_consistency(result, matching).findings
                  if item.issue_type is IssueType.DUPLICATE_REFERENCE]
    assert len(duplicates) == 1
    assert duplicates[0].reference_ids == ("ref000001", "ref000002")
    assert not any(item.issue_type is IssueType.NUMBERING_CONFLICT
                   for item in check_consistency(result, matching).findings)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_reused_ieee_number_with_different_content_is_not_duplicate(fmt):
    result, matching = _run("IEEE", "Prior work [1] supports this.", [
        '[1] A. Lee, "A work," Journal of Tests, 2022.',
        '[1] B. Tan, "Different work," Journal of Tests, 2023.',
    ], fmt)
    findings = check_consistency(result, matching).findings
    assert any(item.issue_type is IssueType.NUMBERING_CONFLICT for item in findings)
    assert not any(item.issue_type is IssueType.DUPLICATE_REFERENCE for item in findings)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_confirmed_absent_reference_section_supports_missing_finding(fmt):
    data = _document(["Prior work [1] supports this."], fmt)
    result = process_document(data, f"absent.{fmt}", CitationStyle.IEEE, "step5c-absent")
    findings = check_consistency(result, match_citations(result)).findings
    assert any(item.issue_type is IssueType.MISSING_REFERENCE
               and item.state is FindingState.CONFIRMED for item in findings)


def test_ambiguous_reference_region_cannot_confirm_missing_or_uncited():
    path = Path(__file__).parents[1] / "fixtures" / "phase2" / "Interim_Report_Ambiguous.pdf"
    result = process_document(path.read_bytes(), path.name, CitationStyle.APA7, "step5c-ambiguous")
    findings = check_consistency(result, match_citations(result)).findings
    assert all(item.state is FindingState.REVIEW_REQUIRED for item in findings)


def test_checker_is_deterministic_and_preserves_schema_result():
    result, matching = _run("IEEE", "Prior work [1] supports this.",
                            ['[1] A. Lee, "First," Journal of Tests, 2022.',
                             '[2] B. Tan, "Second," Journal of Tests, 2023.'], "docx")
    before = dumps(result)
    first = check_consistency(result, matching)
    assert first == check_consistency(result, matching)
    assert first.document_id == result.document.document_id
    assert first.input_schema_version == result.schema_version
    assert dumps(result) == before
