"""Flask upload to the real Step 0-3 processing path."""

from importlib import import_module
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pymupdf
from docx import Document

from app import app
from backend.parsing import CitationStyle, ReferenceRegionStatus
from backend.parsing.reference_entry_segmenter import validate_step3_result


REAL_FIXTURES = Path(__file__).parent / "fixtures" / "phase2"


def _file_bytes(extension):
    if extension == "docx":
        document = Document()
        for line in ("References", "Lee, A. (2022). First work.",
                     "Tan, B. (2023). Second work."):
            document.add_paragraph(line)
        stream = BytesIO()
        document.save(stream)
        return stream.getvalue()
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for index, line in enumerate(("References", "[1] A. Lee, First work, 2022.",
                                  "[2] B. Tan, Second work, 2023.")):
        page.insert_text((40, 80 + index * 35), line)
    data = document.tobytes()
    document.close()
    return data


def _process(*args, **kwargs):
    return import_module("backend.document_processing").process_document(*args, **kwargs)


def test_service_returns_validated_docx_and_pdf_reference_entries():
    for extension, style in (("docx", CitationStyle.APA7), ("pdf", CitationStyle.IEEE)):
        result = _process(_file_bytes(extension), f"paper.{extension}", style,
                          f"service-{extension}")
        validate_step3_result(result)
        assert result.reference_region.status is ReferenceRegionStatus.FOUND
        assert len(result.reference_entries) == 2
        assert result.citation_groups == result.citation_occurrences == ()
        assert all(entry.parsed_reference is not None and
                   entry.parsed_reference.reference_id == entry.reference_id and
                   entry.parsed_reference.raw_text == entry.raw_text
                   for entry in result.reference_entries)


def test_upload_route_invokes_service_on_actual_file_and_keeps_response_contract():
    original_testing, original_secret = app.config["TESTING"], app.secret_key
    app.config.update(TESTING=True, SECRET_KEY="phase2-integration-test")
    try:
        client = app.test_client()
        with client.session_transaction() as saved:
            saved["student_id"] = 7
            saved["upload_csrf"] = "phase2-csrf"
        for extension, form_style, enum_style in (("docx", "apa7", CitationStyle.APA7),
                                                   ("pdf", "ieee", CitationStyle.IEEE)):
            data = _file_bytes(extension)
            seen = []
            def capture(*args, **kwargs):
                result = _process(*args, **kwargs)
                seen.append(result)
                return result
            with patch("app.process_document", side_effect=capture, create=True) as spy:
                response = client.post("/upload", data={
                    "document": (BytesIO(data), f"paper.{extension}"),
                    "citation_style": form_style,
                    "csrf_token": "phase2-csrf",
                }, content_type="multipart/form-data")
            assert response.status_code == 200
            assert set(response.get_json()) == {"message", "document_type", "citation_style",
                                                "character_count", "page_count"}
            assert "extracted" in response.get_json()["message"].lower()
            assert response.headers["Cache-Control"] == "no-store"
            spy.assert_called_once()
            args = spy.call_args.args
            assert args[0] == data
            assert args[1] == f"paper.{extension}"
            assert args[2] is enum_style
            result = seen[0]
            validate_step3_result(result)
            assert result.reference_region.status is ReferenceRegionStatus.FOUND
            assert len(result.reference_entries) == 2
    finally:
        app.config.update(TESTING=original_testing, SECRET_KEY=original_secret)


def test_actual_chapter2_docx_has_29_individual_entries_with_provenance():
    path = REAL_FIXTURES / "CiteGuard_Chapter_2_V6.docx"
    document = Document(path)
    paragraphs = document.paragraphs
    heading = next(index for index, paragraph in enumerate(paragraphs)
                   if paragraph.text.strip().casefold() == "references")
    originals = [(index, paragraph.text.strip())
                 for index, paragraph in enumerate(paragraphs)
                 if index > heading and paragraph.text.strip()]
    assert len(originals) == 29

    result = _process(path.read_bytes(), path.name, CitationStyle.APA7, "real-chapter2")
    validate_step3_result(result)
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert len(result.reference_entries) == 29
    blocks = {block.block_id: block for block in result.text_blocks}
    seen = set()
    for entry_index, ((paragraph_index, expected), entry) in enumerate(
            zip(originals, result.reference_entries, strict=True)):
        assert entry.entry_index == entry_index
        assert entry.raw_text == expected
        assert len(entry.source_spans) == 1
        span = entry.source_spans[0]
        assert span not in seen
        seen.add(span)
        block = blocks[span.block_id]
        assert block.source_location.paragraph_index == paragraph_index
        assert block.raw_text[span.start_offset:span.end_offset] == expected


def test_actual_interim_pdf_recovers_references_without_claiming_complete_extraction():
    path = REAL_FIXTURES / "Interim_Report_Ambiguous.pdf"
    result = _process(path.read_bytes(), path.name, CitationStyle.APA7, "real-interim")
    validate_step3_result(result)
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert len(result.reference_entries) == 31
    assert result.extraction_status.value == "PARTIAL"
    assert any(diagnostic.code == "READING_ORDER_UNCERTAIN"
               for diagnostic in result.diagnostics)


def test_actual_files_reach_step3_through_protected_upload_route():
    original_testing, original_secret = app.config["TESTING"], app.secret_key
    app.config.update(TESTING=True, SECRET_KEY="phase2-real-route-test")
    try:
        client = app.test_client()
        with client.session_transaction() as saved:
            saved["student_id"] = 7
            saved["upload_csrf"] = "phase2-real-csrf"
        for filename, expected_status, expected_count in (
                ("CiteGuard_Chapter_2_V6.docx", ReferenceRegionStatus.FOUND, 29),
                ("Interim_Report_Ambiguous.pdf", ReferenceRegionStatus.FOUND, 31)):
            data = (REAL_FIXTURES / filename).read_bytes()
            seen = []

            def capture(*args, **kwargs):
                result = _process(*args, **kwargs)
                seen.append(result)
                return result

            with patch("app.process_document", side_effect=capture) as spy:
                response = client.post("/upload", data={
                    "document": (BytesIO(data), filename),
                    "citation_style": "apa7",
                    "csrf_token": "phase2-real-csrf",
                }, content_type="multipart/form-data")
            assert response.status_code == 200, (filename, response.get_json())
            assert set(response.get_json()) == {"message", "document_type", "citation_style",
                                                "character_count", "page_count"}
            spy.assert_called_once()
            assert spy.call_args.args[0] == data
            assert seen[0].reference_region.status is expected_status
            assert len(seen[0].reference_entries) == expected_count
            validate_step3_result(seen[0])
    finally:
        app.config.update(TESTING=original_testing, SECRET_KEY=original_secret)
