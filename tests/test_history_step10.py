"""Step 10 Flask history, report ownership and persistence feedback."""

from datetime import datetime
from io import BytesIO
import json
from unittest.mock import Mock, patch

from docx import Document
from mysql.connector import Error
import pymupdf
import pytest

from app import app
from backend.report_store import AccountNotFound, SavedReportInvalid
from backend.crossref_verification import CrossrefVerificationResult


@pytest.fixture
def client():
    old_testing, old_secret = app.config["TESTING"], app.secret_key
    app.config.update(TESTING=True, SECRET_KEY="step10-route-tests")
    try:
        yield app.test_client()
    finally:
        app.config.update(TESTING=old_testing, SECRET_KEY=old_secret)


def sign_in(client, student_id=7):
    with client.session_transaction() as saved:
        saved["student_id"] = student_id
        saved["upload_csrf"] = "step10-csrf"


def account_connection(row=(7, "Alice", "alice@example.test", datetime(2026, 9, 12))):
    database = Mock()
    database.cursor.return_value.fetchone.return_value = row
    return database


def document_bytes():
    document = Document()
    for line in ("Prior work [1] supports this.", "References",
                 '[1] A. Lee, "First work," Journal of Tests, vol. 8, pp. 12-19, 2022.'):
        document.add_paragraph(line)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def post_check(client, extra=None, url="/check"):
    fields = {"document": (BytesIO(document_bytes()), "paper.docx"),
              "citation_style": "ieee", "csrf_token": "step10-csrf"}
    fields.update(extra or {})
    return client.post(url, data=fields, content_type="multipart/form-data")


SAVED = {
    "schema_version": "checking-report-1.0",
    "document": {"filename": "paper.docx", "document_type": "DOCX",
                 "citation_style": "IEEE", "checked_at": "2026-11-06T09:30:12+00:00",
                 "processing_status": "SUCCESS", "reference_region_status": "FOUND",
                 "page_count": None},
    "summary": {"confirmed_issues": 0, "review_required_findings": 0,
                "unverified_items": 0, "by_objective": {
                    name: {"confirmed": 0, "review_required": 0, "unverified": 0}
                    for name in ("O1", "O2", "O3")}},
    "findings": [], "matching": [], "verification": [], "crossref_requested": False,
}


def test_check_saves_for_session_owner_and_preserves_report_contract(client):
    sign_in(client, 7)
    with patch("app.save_report", return_value=42) as save, patch(
            "backend.checking_pipeline.verify_references", return_value=None):
        response = post_check(client, url="/check?student_id=999")
    assert response.status_code == 200
    body = response.get_json()
    assert body["saved"] is True and body["check_id"] == 42
    assert body["report"]["schema_version"] == "checking-report-1.0"
    assert body["report"]["document"]["filename"] == "paper.docx"
    assert save.call_args.args[1] == 7
    assert save.call_args.args[2] == body["report"]
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("style", ("apa7", "ieee"))
@pytest.mark.parametrize("extension", ("docx", "pdf"))
def test_real_extraction_reaches_saved_report_for_each_supported_format_and_style(
        client, extension, style):
    sign_in(client)
    lines = (("Prior work (Lee, 2022) supports this.", "References",
              "Lee, A. (2022). First work. Journal of Tests, 8, 1-3.")
             if style == "apa7" else
             ("Prior work [1] supports this.", "References",
              '[1] A. Lee, "First work," Journal of Tests, vol. 8, pp. 1-3, 2022.'))
    if extension == "docx":
        document = Document()
        for line in lines:
            document.add_paragraph(line)
        stream = BytesIO()
        document.save(stream)
        data = stream.getvalue()
    else:
        document = pymupdf.open()
        page = document.new_page()
        for index, line in enumerate(lines):
            page.insert_text((45, 60 + index * 30), line)
        data = document.tobytes()
        document.close()
    with patch("app.save_report", return_value=73) as save, patch(
            "backend.checking_pipeline.verify_references",
            side_effect=lambda parsed, **_: CrossrefVerificationResult(
                parsed.document.document_id, ())):
        response = client.post("/check", data={
            "document": (BytesIO(data), f"paper.{extension}"),
            "citation_style": style, "csrf_token": "step10-csrf",
        }, content_type="multipart/form-data")
    assert response.status_code == 200
    body = response.get_json()
    assert body["saved"] is True and body["check_id"] == 73
    assert body["report"]["document"]["document_type"] == extension.upper()
    assert body["report"]["document"]["citation_style"] == style.upper()
    assert save.call_args.args[1] == 7


def test_database_failure_keeps_completed_check_but_marks_report_unsaved(client):
    sign_in(client)
    with patch("app.save_report", side_effect=Error(errno=2003, msg="private detail")):
        response = post_check(client)
    body = response.get_json()
    assert response.status_code == 200
    assert body["saved"] is False and "check_id" not in body
    assert body["report"]["schema_version"] == "checking-report-1.0"
    assert "could not be confirmed" in body["message"]
    assert "private detail" not in response.get_data(as_text=True)


def test_invalid_upload_never_creates_history_rows(client):
    sign_in(client)
    with patch("app.save_report") as save:
        response = client.post("/check", data={
            "document": (BytesIO(b"broken"), "broken.pdf"),
            "citation_style": "ieee", "csrf_token": "step10-csrf",
        }, content_type="multipart/form-data")
    assert response.status_code == 400
    save.assert_not_called()


def test_deleted_account_cannot_save_or_receive_a_report(client):
    sign_in(client, 999)
    with patch("app.save_report", side_effect=AccountNotFound):
        response = post_check(client)
    assert response.status_code == 401
    assert "report" not in response.get_json()
    with client.session_transaction() as saved:
        assert "student_id" not in saved


def test_history_lists_only_real_rows_and_links_to_saved_reports(client):
    sign_in(client)
    rows = [{"check_id": 42, "document_name": "paper.docx", "document_type": "DOCX",
             "citation_style": "IEEE", "checked_at": datetime(2026, 11, 6, 9, 30)}]
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.list_records", return_value=rows) as listed:
        response = client.get("/history")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "paper.docx" in html and "IEEE" in html
    assert 'href="/report/42"' in html
    assert "Checking history is not available yet" not in html
    listed.assert_called_once()
    assert listed.call_args.args[1] == 7
    assert response.headers["Cache-Control"] == "no-store"


def test_history_empty_and_database_unavailable_are_distinct(client):
    sign_in(client)
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.list_records", return_value=[]):
        empty = client.get("/history")
    assert empty.status_code == 200 and "No saved checks yet" in empty.get_data(as_text=True)
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.list_records", side_effect=Error(errno=2003, msg="private detail")):
        failed = client.get("/history")
    assert failed.status_code == 503
    assert "private detail" not in failed.get_data(as_text=True)


@pytest.mark.parametrize("path", ("/history", "/report/42"))
def test_history_and_saved_report_reject_guests(client, path):
    with patch("app.get_connection") as connect:
        response = client.get(path)
    assert (response.status_code, response.location) == (302, "/login")
    connect.assert_not_called()


def test_saved_report_uses_session_owner_and_never_rechecks_document(client):
    sign_in(client, 7)
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.get_saved_report", return_value=SAVED) as loaded, patch(
            "app.check_document") as checker:
        response = client.get("/report/42?student_id=999")
    assert response.status_code == 200
    assert 'id="report-view"' in response.get_data(as_text=True)
    assert 'id="saved-report-data"' in response.get_data(as_text=True)
    assert response.headers["Cache-Control"] == "no-store"
    assert loaded.call_args.args[1:] == (7, 42)
    checker.assert_not_called()


def test_saved_report_json_cannot_break_out_of_its_script_element(client):
    sign_in(client)
    malicious = {**SAVED, "findings": [{"excerpt": "</script><script>alert(1)</script>"}]}
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.get_saved_report", return_value=malicious):
        response = client.get("/report/42")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "</script><script>alert(1)</script>" not in html
    assert "\\u003cscript" in html


@pytest.mark.parametrize("check_id", (42, 0, 999999))
def test_other_users_and_missing_report_ids_are_hidden_as_not_found(client, check_id):
    sign_in(client, 8)
    with patch("app.get_connection", return_value=account_connection((8, "Bob", "bob@example.test", datetime(2026, 9, 12)))), patch(
            "backend.web.accounts.get_saved_report", return_value=None) as loaded:
        response = client.get(f"/report/{check_id}")
    assert response.status_code == 404
    assert "paper.docx" not in response.get_data(as_text=True)
    assert loaded.call_args.args[1:] == (8, check_id)


def test_corrupt_saved_report_is_not_exposed(client):
    sign_in(client)
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.get_saved_report", side_effect=SavedReportInvalid):
        response = client.get("/report/42")
    assert response.status_code == 503
    assert "paper.docx" not in response.get_data(as_text=True)


def test_incomplete_nested_saved_report_returns_503_without_rendering(client):
    sign_in(client)
    report_connection = Mock()
    report_connection.cursor.return_value.fetchone.return_value = (json.dumps({
        "schema_version": "checking-report-1.0", "document": {}, "summary": {},
        "findings": [], "matching": [], "verification": [],
    }),)
    with patch("app.get_connection", side_effect=[account_connection(), report_connection]):
        response = client.get("/report/42")
    assert response.status_code == 503
    assert 'id="saved-report-data"' not in response.get_data(as_text=True)


def test_saved_report_database_error_is_generic(client):
    sign_in(client)
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.get_saved_report",
            side_effect=Error(errno=2003, msg="private database detail")):
        response = client.get("/report/42")
    assert response.status_code == 503
    assert "private database detail" not in response.get_data(as_text=True)


def test_non_numeric_report_id_is_not_a_report_route(client):
    sign_in(client)
    assert client.get("/report/not-a-number").status_code == 404


def test_logout_revokes_history_and_report_access(client):
    sign_in(client)
    assert client.post("/logout").status_code == 302
    assert client.get("/history").location == "/login"
    assert client.get("/report/42").location == "/login"


def test_profile_handles_absent_optional_data_without_edit_controls(client):
    sign_in(client)
    with patch("app.get_connection", return_value=account_connection(
            (7, "Google User", None, None))):
        response = client.get("/profile")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Google User" in html and "Not available" in html
    assert "Save Changes" not in html
