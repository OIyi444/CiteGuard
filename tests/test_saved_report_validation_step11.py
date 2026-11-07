"""Step 11 regression cases for malformed saved checking-report-1.0 JSON."""

from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from backend.report_store import SavedReportInvalid, get_saved_report
from backend.checking_pipeline import check_document
from backend.parsing.enums import CitationStyle


def valid_report():
    """A small report with the nested fields used by the shared renderer."""

    location = {"block_id": "tb1", "start_offset": 0, "end_offset": 8,
                "file_type": "DOCX", "logical_path": "p[1]", "paragraph_index": 0,
                "table_path": None, "page_number": None, "source_block_index": None,
                "source_line_index": None}
    return {
        "schema_version": "checking-report-1.0",
        "document": {"document_id": "doc1", "filename": "paper.docx",
                     "document_type": "DOCX", "citation_style": "APA7",
                     "checked_at": "2026-11-06T09:30:12+00:00",
                     "processing_status": "PARTIAL", "reference_region_status": "AMBIGUOUS",
                     "page_count": None},
        "diagnostics": [{"severity": "WARNING", "code": "READING_ORDER_UNCERTAIN",
                         "message": "Some text could not be read reliably."}],
        "crossref_requested": False,
        "summary": {"reference_entries": 1, "citation_groups": 1,
                    "citation_occurrences": 1, "confirmed_issues": 0,
                    "review_required_findings": 1, "unverified_items": 0,
                    "unique_missing_references": 0, "missing_reference_occurrences": 0,
                    "affected_citation_occurrences": 1,
                    "by_objective": {key: {"confirmed": 0, "review_required": 0,
                                           "unverified": 0} for key in ("O1", "O2", "O3")}},
        "findings": [{"finding_id": "rf000001", "source_finding_id": None,
                      "objective": "O1", "issue_type": "CITATION_REFERENCE_UNCERTAIN",
                      "state": "REVIEW_REQUIRED", "rule_id": None,
                      "citation_ids": ["cit1"], "reference_ids": ["ref1"],
                      "source_locations": [location], "excerpt": "(Lee, 2022)",
                      "explanation": "Review the possible match.",
                      "review_action": "Compare with the original.", "evidence": []}],
        "matching": [{"citation_id": "cit1", "status": "UNRESOLVED",
                      "candidate_reference_ids": ["ref1"], "citation_date": ["2022"],
                      "candidates": [], "source_locations": [location],
                      "reason": "Uncertain source."}],
        "verification": [{"reference_id": "ref1", "status": "INELIGIBLE",
                          "path": "NONE", "attempted": False, "candidate_dois": [],
                          "comparisons": [], "source_locations": [location],
                          "reason": "not_a_supported_journal_article", "http_status": None}],
    }


def load(payload):
    database = Mock()
    database.cursor.return_value.fetchone.return_value = (json.dumps(payload),)
    return get_saved_report(lambda: database, 7, 42)


def test_complete_nested_report_round_trips_with_extra_compatible_fields():
    report = valid_report()
    report["future_note"] = "ignored by this renderer"
    assert load(report) == report


@pytest.mark.parametrize("extension", ("docx", "pdf"))
def test_actual_report_builder_output_round_trips(extension):
    sample = (Path(__file__).parent / "fixtures" / "step5b" /
              f"ieee_inspection.{extension}")
    report = check_document(sample.read_bytes(), sample.name, CitationStyle.IEEE,
                            f"step11-{extension}", verify_crossref=False)
    assert load(report) == report


@pytest.mark.parametrize("path,bad", [
    (("document",), {}),
    (("document", "checked_at"), []),
    (("document", "checked_at"), "not-a-date"),
    (("document", "processing_status"), None),
    (("summary",), {}),
    (("summary", "by_objective", "O2"), {}),
    (("summary", "confirmed_issues"), "one"),
    (("summary", "by_objective", "O1", "confirmed"), True),
    (("diagnostics",), {}),
    (("diagnostics", 0, "message"), None),
    (("findings", 0, "issue_type"), None),
    (("findings", 0, "citation_ids"), "cit1"),
    (("findings", 0, "source_locations", 0, "start_offset"), "zero"),
    (("matching", 0, "candidate_reference_ids"), "ref1"),
    (("verification", 0, "status"), None),
    (("crossref_requested",), "no"),
])
def test_incomplete_or_malformed_nested_saved_report_fails_safely(path, bad):
    report = deepcopy(valid_report())
    target = report
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = bad
    with pytest.raises(SavedReportInvalid):
        load(report)


def test_missing_nested_field_fails_safely():
    report = valid_report()
    del report["document"]["filename"]
    with pytest.raises(SavedReportInvalid):
        load(report)


def test_incompatible_version_is_rejected():
    report = valid_report()
    report["schema_version"] = "checking-report-2.0"
    with pytest.raises(SavedReportInvalid):
        load(report)
