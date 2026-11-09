"""Step 8 report normalization with real parsed DOCX/PDF evidence."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from importlib import import_module
from io import BytesIO
import json

from docx import Document
import pymupdf
import pytest

from backend.citation_reference_consistency import check_consistency
from backend.citation_reference_matching import match_citations
from backend.crossref_verification import (ComparisonStatus, CrossrefVerificationResult,
                                            FieldComparison, ReferenceVerification,
                                            VerificationPath, VerificationStatus)
from backend.document_processing import process_document
from backend.parsing.enums import CitationStyle, ExtractionStatus, ReferenceRegionStatus
from backend.textual_rule_checking import check_textual_rules


CHECKED_AT = datetime(2026, 11, 6, 8, 0, tzinfo=timezone.utc)


def _parsed(lines, style=CitationStyle.IEEE, fmt="docx"):
    if fmt == "docx":
        document = Document()
        for line in lines:
            document.add_paragraph(line)
        output = BytesIO()
        document.save(output)
        data = output.getvalue()
    else:
        document = pymupdf.open()
        page = document.new_page(width=1200, height=800)
        for index, line in enumerate(lines):
            page.insert_text((40, 80 + index * 36), line, fontsize=10)
        data = document.tobytes()
        document.close()
    parsed = process_document(data, f"sample.{fmt}", style, f"step8-{fmt}")
    matching = match_citations(parsed)
    return parsed, matching, check_consistency(parsed, matching), check_textual_rules(parsed, matching)


def _build(parsed, matching, consistency, textual, verification=None):
    module = import_module("backend.checking_report")
    return module.build_checking_report(parsed, matching, consistency, verification, textual,
                                        checked_at=CHECKED_AT)


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_report_is_json_serialisable_and_preserves_source_locations(fmt):
    parsed, matching, consistency, textual = _parsed(
        ["Prior work [1] supports this.", "References",
         '[1] A. Lee, "First work," Journal of Tests, vol. 8, no. 2, pp. 12-19, 2022'],
        fmt=fmt)
    report = _build(parsed, matching, consistency, textual)
    assert json.loads(json.dumps(report, ensure_ascii=False)) == report
    assert report["schema_version"] == "checking-report-1.0"
    assert report["document"]["filename"] == f"sample.{fmt}"
    assert report["document"]["citation_style"] == "IEEE"
    assert report["document"]["processing_status"] == parsed.extraction_status.value
    assert report["crossref_requested"] is False
    assert report["summary"]["reference_entries"] == len(parsed.reference_entries)
    assert report["summary"]["citation_occurrences"] == len(parsed.citation_occurrences)
    assert report["summary"]["by_objective"]["O3"]["confirmed"] == 1
    finding = next(item for item in report["findings"] if item["rule_id"] == "IEEE-REF-01")
    assert finding["source_locations"]
    assert finding["source_locations"][0]["block_id"] in {block.block_id for block in parsed.text_blocks}
    assert "Prior work [1] supports this." not in json.dumps(report)


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_repeated_missing_citation_counts_one_issue_and_two_occurrences(fmt):
    parsed, matching, consistency, textual = _parsed(
        ["Prior work [1] supports this.", "Later work [1] confirms this."], fmt=fmt)
    report = _build(parsed, matching, consistency, textual)
    missing = [item for item in report["findings"] if item["issue_type"] == "MISSING_REFERENCE"]
    assert len(missing) == 1
    assert missing[0]["state"] == "CONFIRMED"
    assert len(missing[0]["citation_ids"]) == 2
    assert [item["citation_id"] for item in missing[0]["citation_evidence"]] == missing[0]["citation_ids"]
    assert all(item["text"] and item["source_locations"]
               for item in missing[0]["citation_evidence"])
    assert len(missing[0]["source_locations"]) >= 2
    assert report["summary"]["unique_missing_references"] == 1
    assert report["summary"]["missing_reference_occurrences"] == 2


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_report_detail_retains_full_related_reference_with_provenance(fmt):
    raw = ('[1] A. Lee, "A long journal title," Journal of Tests, vol. 8, no. 2, '
           'pp. 12-19, 2022. doi: 10.1234/a-very-long-source-identifier.')
    parsed, matching, consistency, textual = _parsed(["References", raw], fmt=fmt)
    report = _build(parsed, matching, consistency, textual)
    finding = next(item for item in report["findings"]
                   if item["issue_type"] == "UNCITED_REFERENCE")
    assert finding["reference_evidence"][0]["text"] == parsed.reference_entries[0].raw_text
    assert finding["reference_evidence"][0]["source_locations"]
    assert finding["reference_evidence"][0]["entry_index"] == 0
    assert report["schema_version"] == "checking-report-1.0"


@pytest.mark.parametrize("status,state", [
    (VerificationStatus.CONSISTENT, None),
    (VerificationStatus.POSSIBLE_MISMATCH, "REVIEW_REQUIRED"),
    (VerificationStatus.NOT_FOUND, "UNVERIFIED"),
    (VerificationStatus.API_UNAVAILABLE, "UNVERIFIED"),
    (VerificationStatus.INSUFFICIENT_EVIDENCE, "UNVERIFIED"),
    (VerificationStatus.INELIGIBLE, None),
])
def test_crossref_outcomes_do_not_become_confirmed_errors(status, state):
    parsed, matching, consistency, textual = _parsed(
        ["Prior work [1] supports this.", "References",
         '[1] A. Lee, "First work," Journal of Tests, vol. 8, no. 2, pp. 12-19, 2022.'])
    entry = parsed.reference_entries[0]
    verification = CrossrefVerificationResult(parsed.document.document_id, (
        ReferenceVerification(entry.reference_id, status, VerificationPath.DOI, True,
                              (), (), entry.source_spans, status.value),))
    report = _build(parsed, matching, consistency, textual, verification)
    assert report["crossref_requested"] is True
    assert report["verification"][0]["status"] == status.value
    findings = [item for item in report["findings"] if item["issue_type"].startswith("CROSSREF_")]
    assert ([item["state"] for item in findings] == [state] if state else not findings)


def test_crossref_request_limit_has_distinct_unverified_finding_explanation():
    parsed, matching, consistency, textual = _parsed(
        ["Prior work [1] supports this.", "References",
         '[1] A. Lee, "First work," Journal of Tests, vol. 8, pp. 12-19, 2022.'])
    entry = parsed.reference_entries[0]
    verification = CrossrefVerificationResult(parsed.document.document_id, (
        ReferenceVerification(entry.reference_id, VerificationStatus.API_UNAVAILABLE,
                              VerificationPath.DOI, False, (), (), entry.source_spans,
                              "crossref_request_budget_exhausted"),))
    report = _build(parsed, matching, consistency, textual, verification)
    finding = next(item for item in report["findings"]
                   if item["issue_type"] == "CROSSREF_API_UNAVAILABLE")
    assert finding["state"] == "UNVERIFIED"
    assert "request limit" in finding["explanation"].lower()
    assert "not verified" in finding["explanation"].lower()


@pytest.mark.parametrize("status,reason,expected_type,expected_text", [
    (VerificationStatus.INSUFFICIENT_EVIDENCE, "uncertain_reference_boundary",
     "CROSSREF_REFERENCE_UNCERTAIN", "boundary is uncertain"),
    (VerificationStatus.INSUFFICIENT_EVIDENCE, "reference_source_type_unresolved",
     "CROSSREF_INSUFFICIENT_EVIDENCE", "type could not be identified"),
    (VerificationStatus.INSUFFICIENT_EVIDENCE, "search_requires_title_author_year_and_journal",
     "CROSSREF_INSUFFICIENT_EVIDENCE", "title, author, year and journal"),
    (VerificationStatus.NOT_FOUND, "crossref_record_not_found",
     "CROSSREF_NOT_FOUND", "did not return a matching record"),
    (VerificationStatus.API_UNAVAILABLE, "crossref_unavailable",
     "CROSSREF_API_UNAVAILABLE", "unavailable"),
])
def test_crossref_report_explains_actual_unverified_condition(
        status, reason, expected_type, expected_text):
    parsed, matching, consistency, textual = _parsed(
        ["Prior work [1] supports this.", "References",
         '[1] A. Lee, "First work," Journal of Tests, vol. 8, pp. 12-19, 2022.'])
    entry = parsed.reference_entries[0]
    attempted = status is VerificationStatus.NOT_FOUND
    verification = CrossrefVerificationResult(parsed.document.document_id, (
        ReferenceVerification(entry.reference_id, status, VerificationPath.DOI,
                              attempted, (), (), entry.source_spans, reason),))
    report = _build(parsed, matching, consistency, textual, verification)
    finding = next(item for item in report["findings"] if item["issue_type"] == expected_type)
    assert finding["state"] == "UNVERIFIED"
    assert expected_text in finding["explanation"]
    assert report["verification"][0]["reason"] == reason


def test_missing_source_evidence_downgrades_confirmed_finding():
    parsed, matching, consistency, textual = _parsed(["Prior work [1] supports this."])
    original = consistency.findings[0]
    incomplete = replace(consistency, findings=(replace(original, source_spans=()),))
    report = _build(parsed, matching, incomplete, textual)
    assert report["findings"][0]["state"] == "REVIEW_REQUIRED"
    assert report["findings"][0]["source_locations"] == []


def test_matching_success_is_visible_without_becoming_an_issue():
    parsed, matching, consistency, textual = _parsed(
        ["Prior work [1] supports this.", "References",
         '[1] A. Lee, "First work," Journal of Tests, vol. 8, no. 2, pp. 12-19, 2022.'])
    report = _build(parsed, matching, consistency, textual)
    assert report["matching"][0]["status"] == "DIRECT"
    assert not any(item["issue_type"] == "DIRECT" for item in report["findings"])


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_possible_year_mismatch_preserves_both_dates_and_candidate_sources(fmt):
    parsed, matching, consistency, textual = _parsed(
        ["Prior work (Lee, 2023) supports this.", "References",
         "Lee, A. (2022). First work."], CitationStyle.APA7, fmt)
    report = _build(parsed, matching, consistency, textual)
    decision = report["matching"][0]
    assert decision["status"] == "UNRESOLVED"
    assert decision["citation_date"] == ["2023", ""]
    assert len(decision["candidates"]) == 1
    candidate = decision["candidates"][0]
    assert candidate["reference_id"] == parsed.reference_entries[0].reference_id
    assert candidate["reference_date"] == ["2022", ""]
    assert candidate["source_locations"]
    assert candidate["evidence_locations"]
    uncertain = next(item for item in report["findings"]
                     if item["issue_type"] == "CITATION_REFERENCE_UNCERTAIN")
    assert uncertain["state"] == "REVIEW_REQUIRED"
    assert any("2023" in item for item in uncertain["evidence"])
    assert any("2022" in item for item in uncertain["evidence"])


def test_duplicate_references_remain_one_o1_finding_per_supported_pair():
    lines = ["Prior work (Lee, 2022) supports this.", "References",
             "Lee, A. (2022). First work. Journal of Tests, 8(2), 12-19.",
             "Lee, A. (2022). First work. Journal of Tests, 8(2), 12-19."]
    parsed, matching, consistency, textual = _parsed(lines, CitationStyle.APA7)
    report = _build(parsed, matching, consistency, textual)
    duplicates = [item for item in report["findings"] if item["issue_type"] == "DUPLICATE_REFERENCE"]
    assert len(duplicates) == 1
    assert len(duplicates[0]["reference_ids"]) == 2
    assert duplicates[0]["objective"] == "O1"
    assert len(duplicates[0]["source_locations"]) == 2


def test_ambiguous_match_candidates_are_not_recounted_as_uncited():
    lines = ["Prior work (Lee, 2022) supports this.", "References",
             "Lee, A. (2022). First work. Journal of Tests, 8(2), 12-19.",
             "Lee, B. (2022). Other work. Journal of Tests, 9(2), 20-29."]
    parsed, matching, consistency, textual = _parsed(lines, CitationStyle.APA7)
    report = _build(parsed, matching, consistency, textual)
    assert report["matching"][0]["status"] == "AMBIGUOUS"
    uncertain = [item for item in report["findings"]
                 if item["issue_type"] == "CITATION_REFERENCE_UNCERTAIN"]
    assert len(uncertain) == 1
    assert uncertain[0]["objective"] == "O2"
    assert len(uncertain[0]["reference_ids"]) == 2
    assert not any(item["issue_type"] == "UNCITED_REFERENCE" and
                   set(item["reference_ids"]) & set(uncertain[0]["reference_ids"])
                   for item in report["findings"])


def test_crossref_mismatch_keeps_field_comparison_as_review_evidence():
    parsed, matching, consistency, textual = _parsed(
        ["Prior work [1] supports this.", "References",
         '[1] A. Lee, "First work," Journal of Tests, vol. 8, pp. 12-19, 2022.'])
    entry = parsed.reference_entries[0]
    comparison = FieldComparison("publication_year", "2022", "2023",
                                 ComparisonStatus.DIFFERENT,
                                 entry.parsed_reference.publication_year.source_spans)
    verification = CrossrefVerificationResult(parsed.document.document_id, (
        ReferenceVerification(entry.reference_id, VerificationStatus.POSSIBLE_MISMATCH,
                              VerificationPath.DOI, True, (), (comparison,),
                              entry.source_spans, "doi_record_compared"),))
    report = _build(parsed, matching, consistency, textual, verification)
    mismatch = next(item for item in report["findings"]
                    if item["issue_type"] == "CROSSREF_POSSIBLE_MISMATCH")
    assert mismatch["state"] == "REVIEW_REQUIRED"
    assert mismatch["evidence"] == ["publication_year"]
    assert report["verification"][0]["comparisons"][0]["crossref_value"] == "2023"


@pytest.mark.parametrize("uncertainty", ("partial_extraction", "ambiguous_region"))
def test_incomplete_document_evidence_does_not_confirm_uncited_reference(uncertainty):
    parsed, _, _, _ = _parsed(
        ["A paragraph without citations.", "References",
         '[1] A. Lee, "First work," Journal of Tests, vol. 8, pp. 12-19, 2022.'])
    if uncertainty == "partial_extraction":
        parsed = replace(parsed, extraction_status=ExtractionStatus.PARTIAL)
    else:
        parsed = replace(parsed, reference_region=replace(
            parsed.reference_region, status=ReferenceRegionStatus.AMBIGUOUS))
    matching = match_citations(parsed)
    consistency = check_consistency(parsed, matching)
    textual = check_textual_rules(parsed, matching)
    report = _build(parsed, matching, consistency, textual)
    uncited = [item for item in report["findings"] if item["issue_type"] == "UNCITED_REFERENCE"]
    assert len(uncited) == 1
    assert uncited[0]["state"] == "REVIEW_REQUIRED"
    assert report["summary"]["unique_missing_references"] == 0


def test_report_timestamp_is_normalised_to_utc():
    parsed, matching, consistency, textual = _parsed(["A paragraph without citations."])
    local_time = datetime(2026, 11, 6, 16, 0, tzinfo=timezone(timedelta(hours=8)))
    report = import_module("backend.checking_report").build_checking_report(
        parsed, matching, consistency, None, textual, checked_at=local_time)
    assert report["document"]["checked_at"] == "2026-11-06T08:00:00+00:00"
