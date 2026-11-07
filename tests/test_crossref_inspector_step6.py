"""The developer inspector performs Crossref requests only on explicit opt-in."""

from unittest.mock import patch

from docx import Document

from backend.crossref_verification import (CrossrefVerificationResult,
                                              ReferenceVerification, VerificationPath,
                                              VerificationStatus)
from tools import inspect_document


def _document(path):
    document = Document()
    document.add_paragraph("References")
    document.add_paragraph("Lee, A. (2022). First work. Journal of Tests, 8(2), 12-19. "
                           "https://doi.org/10.1234/first")
    document.save(path)


def test_default_inspection_is_offline_and_does_not_write(tmp_path, capsys):
    path = tmp_path / "sample.docx"
    _document(path)
    with patch.object(inspect_document, "verify_references") as verify:
        assert inspect_document.main([str(path), "--style", "APA7"]) == 0
    verify.assert_not_called()
    assert "Crossref verification:" not in capsys.readouterr().out
    assert sorted(item.name for item in tmp_path.iterdir()) == ["sample.docx"]


def test_opt_in_calls_real_pipeline_once_and_displays_safe_api_failure(tmp_path, capsys):
    path = tmp_path / "sample.docx"
    _document(path)
    result = CrossrefVerificationResult("step6-cli", (
        ReferenceVerification("ref000001", VerificationStatus.API_UNAVAILABLE,
                              VerificationPath.DOI, True, (), (), (),
                              "crossref_unavailable", 429),))
    original = inspect_document.process_document
    with patch.object(inspect_document, "process_document", wraps=original) as process, \
            patch.object(inspect_document, "verify_references", return_value=result) as verify:
        assert inspect_document.main([str(path), "--style", "APA7",
                                      "--verify-crossref"]) == 0
    assert process.call_count == 1
    verify.assert_called_once()
    output = capsys.readouterr().out
    assert "Crossref verification: 1 reference results" in output
    assert "ref000001: API_UNAVAILABLE (DOI)" in output
    assert "HTTP status: 429" in output
    assert sorted(item.name for item in tmp_path.iterdir()) == ["sample.docx"]
