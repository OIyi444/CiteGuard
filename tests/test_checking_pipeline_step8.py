"""Step 8 single-pass orchestration and bounded Crossref calls."""

from importlib import import_module
from io import BytesIO
from unittest.mock import Mock, patch

from docx import Document
import pymupdf
import pytest

from backend.parsing.enums import CitationStyle


def _file(lines, fmt="docx"):
    if fmt == "docx":
        document = Document()
        for line in lines:
            document.add_paragraph(line)
        stream = BytesIO()
        document.save(stream)
        return stream.getvalue()
    document = pymupdf.open()
    page = document.new_page(width=1200, height=800)
    for index, line in enumerate(lines):
        page.insert_text((40, 80 + index * 35), line)
    data = document.tobytes()
    document.close()
    return data


@pytest.mark.parametrize("fmt", ("docx", "pdf"))
def test_pipeline_processes_document_once_and_keeps_crossref_offline_by_default(fmt):
    module = import_module("backend.checking_pipeline")
    filename = f"paper.{fmt}"
    data = _file(["Prior work [1] supports this.", "References",
                  '[1] A. Lee, "First work," Journal of Tests, vol. 8, pp. 12-19, 2022.'], fmt)
    original = module.process_document
    with patch.object(module, "process_document", wraps=original) as extraction:
        with patch.object(module, "verify_references") as network:
            report = module.check_document(data, filename, CitationStyle.IEEE, "step8-once")
    extraction.assert_called_once()
    network.assert_not_called()
    assert report["document"]["filename"] == filename
    assert report["crossref_requested"] is False
    assert report["matching"]


def test_crossref_call_budget_marks_remaining_references_unverified_without_sending_document():
    module = import_module("backend.checking_pipeline")
    private_text = "PRIVATE_STUDENT_BODY_TOKEN"
    references = [
        f'[1] A. Lee, "First work," Journal of Tests, vol. 8, pp. 12-19, 2022. doi: 10.1234/a.',
        f'[2] B. Tan, "Second work," Journal of Tests, vol. 9, pp. 20-29, 2023. doi: 10.1234/b.',
        f'[3] C. Lim, "Third work," Journal of Tests, vol. 10, pp. 30-39, 2024. doi: 10.1234/c.',
    ]
    data = _file([f"{private_text} Prior work [1] supports this.", "References", *references])
    requests = []

    def get(url, **kwargs):
        requests.append((url, kwargs))
        return Mock(status_code=404, headers={})

    report = module.check_document(data, "paper.docx", CitationStyle.IEEE, "step8-budget",
                                   verify_crossref=True, http_get=get, sleep=lambda _: None,
                                   max_crossref_requests=1)
    assert len(requests) == 1
    assert private_text not in repr(requests)
    assert [item["status"] for item in report["verification"]] == [
        "NOT_FOUND", "API_UNAVAILABLE", "API_UNAVAILABLE"]
    assert all(item["attempted"] is False for item in report["verification"][1:])
    assert not any(item["objective"] == "O2" and item["state"] == "CONFIRMED"
                   for item in report["findings"])
    assert report["summary"]["unverified_items"] >= 3


def test_api_unavailable_does_not_stop_local_textual_rules():
    module = import_module("backend.checking_pipeline")
    data = _file(["Prior work [1] supports this.", "References",
                  '[1] A. Lee, "First work," Journal of Tests, vol. 8, pp. 12-19, 2022'])
    response = Mock(status_code=503, headers={})
    report = module.check_document(data, "paper.docx", CitationStyle.IEEE, "step8-api-down",
                                   verify_crossref=True, http_get=lambda *a, **k: response,
                                   sleep=lambda _: None, max_crossref_requests=2)
    assert any(item["rule_id"] == "IEEE-REF-01" for item in report["findings"])
    assert report["verification"][0]["status"] == "API_UNAVAILABLE"
