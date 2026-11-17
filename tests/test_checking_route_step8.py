"""Protected Step 8 check route; legacy /upload keeps its old contract."""

from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZIP_DEFLATED, ZipFile
import zlib

from docx import Document
import pymupdf
import pytest
from pypdf import PdfWriter
from pypdf.generic import EncodedStreamObject, NameObject

from app import app
from backend.crossref_verification import CrossrefVerificationResult


def _docx(lines=("Prior work [1] supports this.", "References",
                 '[1] A. Lee, "First work," Journal of Tests, vol. 8, pp. 12-19, 2022.')):
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


@pytest.fixture
def client():
    old_testing, old_secret = app.config["TESTING"], app.secret_key
    app.config.update(TESTING=True, SECRET_KEY="step8-route-test")
    try:
        yield app.test_client()
    finally:
        app.config.update(TESTING=old_testing, SECRET_KEY=old_secret)


def _post(client, data=None, filename="paper.docx", style="ieee", csrf="step8-csrf"):
    return client.post("/check", data={
        "document": (BytesIO(_docx() if data is None else data), filename),
        "citation_style": style, "csrf_token": csrf,
    }, content_type="multipart/form-data")


def _sign_in(client):
    with client.session_transaction() as saved:
        saved["student_id"] = 7
        saved["upload_csrf"] = "step8-csrf"


def test_check_route_requires_authentication_and_csrf(client):
    assert _post(client).status_code == 401
    _sign_in(client)
    assert _post(client, csrf="wrong").status_code == 403
    assert _post(client, csrf="").status_code == 403


@pytest.mark.parametrize("style", ("", "apa8", "APA7"))
def test_check_route_rejects_unsupported_style(client, style):
    _sign_in(client)
    assert _post(client, style=style).status_code == 400


@pytest.mark.parametrize("data,filename", [(b"", "empty.docx"),
                                            (b"broken", "broken.docx"),
                                            (b"broken", "broken.pdf"),
                                            (b"text", "paper.txt")])
def test_check_route_rejects_invalid_documents_without_internal_details(client, data, filename):
    _sign_in(client)
    response = _post(client, data=data, filename=filename)
    assert response.status_code == 400
    body = response.get_data(as_text=True)
    assert "Traceback" not in body and "C:\\" not in body


def test_check_route_rejects_oversize_file(client):
    _sign_in(client)
    response = _post(client, data=b"x" * (10 * 1024 * 1024 + 1), filename="huge.pdf")
    assert response.status_code == 413


def test_check_route_rejects_docx_zip_bomb(client):
    _sign_in(client)
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", b"x" * (51 * 1024 * 1024))
    assert len(output.getvalue()) < 10 * 1024 * 1024
    assert _post(client, data=output.getvalue(), filename="bomb.docx").status_code == 400


def test_check_route_preserves_existing_500_page_pdf_limit(client):
    _sign_in(client)
    document = pymupdf.open()
    first = document.new_page()
    first.insert_text((40, 70), "Selectable text on page one.")
    for _ in range(500):
        document.new_page()
    data = document.tobytes()
    document.close()
    assert len(data) < 10 * 1024 * 1024
    assert _post(client, data=data, filename="501-pages.pdf").status_code == 400


def test_check_route_rejects_existing_pdf_stream_bomb_fixture(client):
    _sign_in(client)
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    content = EncodedStreamObject()
    content._data = zlib.compress(b" " * (21 * 1024 * 1024))
    content[NameObject("/Filter")] = NameObject("/FlateDecode")
    page[NameObject("/Contents")] = writer._add_object(content)
    output = BytesIO()
    writer.write(output)
    assert len(output.getvalue()) < 10 * 1024 * 1024
    assert _post(client, data=output.getvalue(), filename="bomb.pdf").status_code == 400


def test_check_route_runs_one_structured_pass_and_returns_report_for_storage(client):
    _sign_in(client)
    with patch("app.extract_document") as legacy, patch("app.get_connection") as database, patch(
            "app.save_report", return_value=42) as save:
        with patch("backend.checking_pipeline.verify_references",
                   side_effect=lambda parsed, **kwargs: CrossrefVerificationResult(
                       parsed.document.document_id, ())) as crossref:
            response = _post(client)
    assert response.status_code == 200
    report = response.get_json()["report"]
    assert report["schema_version"] == "checking-report-1.0"
    assert report["document"]["filename"] == "paper.docx"
    assert report["document"]["citation_style"] == "IEEE"
    assert response.headers["Cache-Control"] == "no-store"
    assert report["crossref_requested"] is True
    assert response.get_json()["saved"] is True
    assert response.get_json()["check_id"] == 42
    legacy.assert_not_called()
    database.assert_not_called()
    assert save.call_args.args[1:] == (7, report)
    crossref.assert_called_once()


@pytest.mark.parametrize("name,selected,detected", [("example 01.docx", "apa7", "ieee"),
                                                  ("example 02.docx", "ieee", "apa7")])
def test_clear_style_mismatch_stays_on_upload_without_crossref_or_save(client, name, selected, detected):
    _sign_in(client)
    manual = Path(__file__).resolve().parents[1] / "tools" / "manual_test" / name
    with patch("app.save_report") as save, patch(
            "backend.checking_pipeline.verify_references") as crossref:
        response = _post(client, manual.read_bytes(), name, selected)
    assert response.status_code == 422
    assert set(response.get_json()) == {"message", "error_code", "detected_style"}
    assert response.get_json()["error_code"] == "CITATION_STYLE_MISMATCH"
    assert response.get_json()["detected_style"] == detected
    assert "Citation Style Mismatch" in response.get_json()["message"]
    assert "appears to use" in response.get_json()["message"]
    assert "was selected." in response.get_json()["message"]
    assert "Please choose" not in response.get_json()["message"]
    save.assert_not_called()
    crossref.assert_not_called()


def test_legacy_upload_response_contract_is_unchanged(client):
    _sign_in(client)
    response = client.post("/upload", data={
        "document": (BytesIO(_docx()), "paper.docx"),
        "citation_style": "ieee", "csrf_token": "step8-csrf",
    }, content_type="multipart/form-data")
    assert response.status_code == 200
    assert set(response.get_json()) == {"message", "document_type", "citation_style",
                                       "character_count", "page_count"}


def test_home_exposes_current_report_panel_without_history_persistence(client):
    _sign_in(client)
    connection = Mock()
    connection.cursor.return_value.fetchone.return_value = ("Alice",)
    with patch("app.get_connection", return_value=connection), patch(
            "backend.web.accounts.list_records", return_value=[]):
        response = client.get("/home")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'data-upload-url="/check"' in html
    assert 'id="report-panel"' in html
    assert 'id="report-findings"' in html
