"""Step 4 service and protected upload compatibility checks."""

from io import BytesIO
import json
from pathlib import Path
from unittest.mock import patch

import pymupdf
from docx import Document

from app import app
from backend.document_processing import process_document
from backend.parsing import CitationStyle, ReferenceRegionStatus, validate_parsing_result


def _docx():
    document = Document()
    for line in ("Prior work (Smith, 2022) supports this.", "References",
                 "Smith, A. (2022). Prior work."):
        document.add_paragraph(line)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def _pdf():
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for index, line in enumerate(("Prior work [1] supports this.", "References",
                                  "[1] A. Smith, Prior work, 2022.")):
        page.insert_text((40, 80 + index * 35), line)
    payload = document.tobytes()
    document.close()
    return payload


def test_service_populates_citations_and_preserves_reference_result():
    for data, filename, style, citation in (
            (_docx(), "paper.docx", CitationStyle.APA7, "(Smith, 2022)"),
            (_pdf(), "paper.pdf", CitationStyle.IEEE, "[1]")):
        result = process_document(data, filename, style, "step4-integration")
        validate_parsing_result(result)
        assert result.reference_region.status is ReferenceRegionStatus.FOUND
        assert len(result.reference_entries) == 1
        assert [group.raw_text for group in result.citation_groups] == [citation]
        assert len(result.citation_occurrences) == 1
        assert result.citation_groups[0].source_spans


def test_protected_upload_invokes_step4_without_response_change():
    original_testing, original_secret = app.config["TESTING"], app.secret_key
    app.config.update(TESTING=True, SECRET_KEY="step4-integration-test")
    try:
        client = app.test_client()
        with client.session_transaction() as session:
            session["student_id"] = 7
            session["upload_csrf"] = "step4-csrf"
        payload = _docx()
        observed = []

        def capture(*args, **kwargs):
            result = process_document(*args, **kwargs)
            observed.append(result)
            return result

        with patch("app.process_document", side_effect=capture) as spy:
            response = client.post("/upload", data={
                "document": (BytesIO(payload), "paper.docx"),
                "citation_style": "apa7", "csrf_token": "step4-csrf",
            }, content_type="multipart/form-data")
        assert response.status_code == 200
        assert set(response.get_json()) == {"message", "document_type", "citation_style",
                                            "character_count", "page_count"}
        spy.assert_called_once()
        assert spy.call_args.args[0] == payload
        assert [group.raw_text for group in observed[0].citation_groups] == ["(Smith, 2022)"]
    finally:
        app.config.update(TESTING=original_testing, SECRET_KEY=original_secret)


def test_real_chapter2_keeps_29_references_and_has_source_backed_citations():
    path = Path(__file__).parent / "fixtures" / "phase2" / "CiteGuard_Chapter_2_V6.docx"
    result = process_document(path.read_bytes(), path.name, CitationStyle.APA7, "real-chapter2-step4")
    validate_parsing_result(result)
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert len(result.reference_entries) == 29
    assert result.citation_groups
    blocks = {block.block_id: block for block in result.text_blocks}
    for group in result.citation_groups:
        assert group.source_spans
        assert all(span.block_id in blocks for span in group.source_spans)


def test_selected_chapter2_paragraphs_match_manual_citation_transcription():
    root = Path(__file__).parent / "fixtures"
    sample = json.loads((root / "step4" / "chapter2_manual_sample.json").read_text(encoding="utf-8"))
    path = root / "phase2" / sample["document"]
    original = Document(path)
    result = process_document(path.read_bytes(), path.name, CitationStyle.APA7,
                              "real-chapter2-manual-sample")
    blocks = {block.block_id: block for block in result.text_blocks}
    for index_text, expected in sample["paragraphs"].items():
        index = int(index_text)
        actual = [group.raw_text for group in result.citation_groups
                  if blocks[group.source_spans[0].block_id].source_location.paragraph_index == index]
        assert actual == expected, index
        assert all(item in original.paragraphs[index].text for item in expected)


def test_real_interim_pdf_keeps_uncertain_reference_pages_out_of_citations():
    path = Path(__file__).parent / "fixtures" / "phase2" / "Interim_Report_Ambiguous.pdf"
    result = process_document(path.read_bytes(), path.name, CitationStyle.APA7,
                              "real-interim-step4")
    validate_parsing_result(result)
    assert result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS
    assert result.reference_entries == ()
    blocks = {block.block_id: block for block in result.text_blocks}
    heading = blocks[result.reference_region.heading_block_id]
    assert heading.source_location.page_number == 73
    assert result.citation_groups
    assert all(blocks[span.block_id].source_location.page_number < 73
               for group in result.citation_groups for span in group.source_spans)
    assert any(item.code == "CITATION_REGION_UNCERTAIN" for item in result.diagnostics)
