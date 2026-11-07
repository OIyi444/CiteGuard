"""Step 10 MySQL report storage contracts, using deterministic fake connections."""

from datetime import datetime
import json
from unittest.mock import Mock

import pytest
from mysql.connector import Error

from backend.report_store import (AccountNotFound, SavedReportInvalid,
                                  get_saved_report, list_records, save_report)


REPORT = {
    "schema_version": "checking-report-1.0",
    "document": {"document_id": "doc1", "filename": "paper.docx", "document_type": "DOCX",
                 "citation_style": "APA7", "checked_at": "2026-11-06T09:30:12+00:00",
                 "processing_status": "SUCCESS", "reference_region_status": "FOUND",
                 "page_count": None},
    "summary": {"confirmed_issues": 1, "review_required_findings": 0,
                "unverified_items": 0, "reference_entries": 1, "citation_groups": 1,
                "citation_occurrences": 1, "unique_missing_references": 1,
                "missing_reference_occurrences": 1, "affected_citation_occurrences": 1,
                "by_objective": {
                    name: {"confirmed": 0, "review_required": 0, "unverified": 0}
                    for name in ("O1", "O2", "O3")}},
    "findings": [{"finding_id": "rf000001", "source_finding_id": "cf1",
                  "objective": "O1", "issue_type": "MISSING_REFERENCE", "state": "CONFIRMED",
                  "rule_id": None, "citation_ids": ["cit1"], "reference_ids": [],
                  "source_locations": [{"block_id": "tb1", "start_offset": 0, "end_offset": 8,
                                        "file_type": "DOCX", "logical_path": "p[1]",
                                        "paragraph_index": 0, "table_path": None,
                                        "page_number": None, "source_block_index": None,
                                        "source_line_index": None}],
                  "excerpt": "Original citation text", "explanation": "No reference entry.",
                  "review_action": "Check the list.", "evidence": []}],
    "matching": [], "verification": [], "diagnostics": [], "crossref_requested": False,
}


def connection(account=(7,), check_id=42):
    database = Mock()
    database.cursor.return_value.fetchone.return_value = account
    database.cursor.return_value.lastrowid = check_id
    return database


def test_save_inserts_owned_record_and_json_report_in_one_transaction():
    database = connection()
    assert save_report(lambda: database, 7, REPORT) == 42
    queries = database.cursor.return_value.execute.call_args_list
    assert "StudentAccount" in queries[0].args[0] and "FOR UPDATE" in queries[0].args[0]
    assert queries[0].args[1] == (7,)
    assert "CheckingRecord" in queries[1].args[0]
    assert queries[1].args[1][:4] == (7, "paper.docx", "DOCX", "APA7")
    assert queries[1].args[1][4] == datetime(2026, 11, 6, 9, 30, 12)
    assert "chcecked_at" in queries[1].args[0]
    assert "CheckingReport" in queries[2].args[0]
    assert queries[2].args[1][0] == 42
    assert json.loads(queries[2].args[1][1]) == REPORT
    database.start_transaction.assert_called_once()
    database.commit.assert_called_once()
    database.rollback.assert_not_called()
    database.cursor.return_value.close.assert_called_once()
    database.close.assert_called_once()


@pytest.mark.parametrize("failing_table", ("CheckingRecord", "CheckingReport"))
def test_save_rolls_back_both_rows_when_either_insert_fails(failing_table):
    database = connection()

    def execute(sql, values):
        if failing_table in sql:
            raise Error(errno=1205, msg="private database detail")

    database.cursor.return_value.execute.side_effect = execute
    with pytest.raises(Error):
        save_report(lambda: database, 7, REPORT)
    database.rollback.assert_called_once()
    database.commit.assert_not_called()
    database.close.assert_called_once()


def test_deleted_account_cannot_create_a_report():
    database = connection(account=None)
    with pytest.raises(AccountNotFound):
        save_report(lambda: database, 999, REPORT)
    database.rollback.assert_called_once()
    database.commit.assert_not_called()
    assert database.cursor.return_value.execute.call_count == 1


def test_cleanup_error_after_commit_does_not_misreport_a_saved_report():
    database = connection()
    database.cursor.return_value.close.side_effect = Error(errno=2006, msg="connection lost")
    assert save_report(lambda: database, 7, REPORT) == 42
    database.commit.assert_called_once()


def test_rollback_error_preserves_the_original_insert_failure():
    database = connection()
    original = Error(errno=1205, msg="write failed")

    def execute(sql, values):
        if "CheckingReport" in sql:
            raise original

    database.cursor.return_value.execute.side_effect = execute
    database.rollback.side_effect = Error(errno=2006, msg="connection lost")
    with pytest.raises(Error) as caught:
        save_report(lambda: database, 7, REPORT)
    assert caught.value.errno == 1205


def test_list_records_filters_owner_and_orders_recent_first():
    database = connection()
    database.cursor.return_value.fetchall.return_value = [
        (42, "paper.pdf", "PDF", "IEEE", datetime(2026, 11, 6, 10, 0)),
        (41, "paper.docx", "DOCX", "APA7", datetime(2026, 11, 5, 9, 0)),
    ]
    records = list_records(lambda: database, 7)
    assert [item["check_id"] for item in records] == [42, 41]
    assert records[0]["document_name"] == "paper.pdf"
    sql, values = database.cursor.return_value.execute.call_args.args
    assert "CheckingRecord" in sql and "CheckingReport" in sql
    assert "student_id = %s" in sql and values == (7,)
    assert "ORDER BY" in sql and "DESC" in sql


def test_saved_report_round_trip_and_owner_predicate():
    database = connection()
    database.cursor.return_value.fetchone.return_value = (json.dumps(REPORT),)
    assert get_saved_report(lambda: database, 7, 42) == REPORT
    sql, values = database.cursor.return_value.execute.call_args.args
    assert "CheckingRecord" in sql and "CheckingReport" in sql
    assert "student_id = %s" in sql and "check_id = %s" in sql
    assert values == (42, 7)
    database.close.assert_called_once()


@pytest.mark.parametrize("payload", ("not-json", {"schema_version": "other"},
                                      {"schema_version": "checking-report-1.0"}))
def test_invalid_saved_payload_is_not_rendered(payload):
    database = connection()
    database.cursor.return_value.fetchone.return_value = (payload,)
    with pytest.raises(SavedReportInvalid):
        get_saved_report(lambda: database, 7, 42)


def test_other_student_or_missing_record_is_not_found():
    database = connection()
    database.cursor.return_value.fetchone.return_value = None
    assert get_saved_report(lambda: database, 8, 42) is None
    assert database.cursor.return_value.execute.call_args.args[1] == (42, 8)
