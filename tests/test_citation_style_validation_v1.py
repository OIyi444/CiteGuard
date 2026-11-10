"""Only strong, source-backed opposite-style evidence blocks a check."""

from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from docx import Document
import pytest

from backend.checking_pipeline import check_document
from backend.citation_style_validation import CitationStyleMismatch
from backend.crossref_verification import VerificationStatus, verify_references
from backend.document_processing import process_document
from backend.parsing.enums import CitationStyle


MANUAL = Path(__file__).resolve().parents[1] / "tools" / "manual_test"


def _docx(lines):
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    output = BytesIO()
    document.save(output)
    return output.getvalue()


@pytest.mark.parametrize("name,selected,detected", [
    ("example 01.docx", CitationStyle.APA7, CitationStyle.IEEE),
    ("example 01.pdf", CitationStyle.APA7, CitationStyle.IEEE),
    ("example 02.docx", CitationStyle.IEEE, CitationStyle.APA7),
    ("example 02.pdf", CitationStyle.IEEE, CitationStyle.APA7),
])
def test_real_opposite_style_blocks_before_crossref(name, selected, detected):
    data = (MANUAL / name).read_bytes()
    with patch("backend.checking_pipeline.verify_references") as crossref:
        with pytest.raises(CitationStyleMismatch) as error:
            check_document(data, name, selected, "style-test", verify_crossref=True)
    assert error.value.detected is detected
    names = {CitationStyle.APA7: "APA 7th Edition", CitationStyle.IEEE: "IEEE"}
    assert str(error.value) == (
        f"Citation Style Mismatch: This document appears to use {names[detected]}, "
        f"but {names[selected]} was selected."
    )
    crossref.assert_not_called()


@pytest.mark.parametrize("name,selected", [
    ("example 01.docx", CitationStyle.IEEE),
    ("example 01.pdf", CitationStyle.IEEE),
    ("example 02.docx", CitationStyle.APA7),
    ("example 02.pdf", CitationStyle.APA7),
])
def test_real_correct_style_still_checks(name, selected):
    data = (MANUAL / name).read_bytes()
    report = check_document(data, name, selected, "style-test")
    assert report["document"]["citation_style"] == selected.value


@pytest.mark.parametrize("lines", [
    ["The array [1] contains 2022 values.", "References", "[1] Appendix list"],
    ["A short discussion (Lee, 2022) follows.", "References", "Lee, A. (2022). One item."],
    ["Prior work [1] and (Lee, 2022) differ.", "References",
     '[1] A. Lee, "One work," Journal of Tests, vol. 8, 2022.',
     "Lee, A. (2022). Another work. Journal of Tests, 8, 12-19."],
])
def test_sparse_or_mixed_evidence_does_not_force_mismatch(lines):
    data = _docx(lines)
    for selected in (CitationStyle.APA7, CitationStyle.IEEE):
        check_document(data, "paper.docx", selected, "uncertain-style")


def test_wrong_style_merged_reference_is_boundary_uncertainty_not_crossref_failure():
    name = "example 02.docx"
    parsed = process_document((MANUAL / name).read_bytes(), name, CitationStyle.IEEE,
                              "boundary-check")
    assert len(parsed.reference_entries) == 1
    assert "Kim, D." in parsed.reference_entries[0].raw_text
    with patch("requests.get") as get:
        result = verify_references(parsed, max_api_requests=2)
    item = result.references[0]
    assert item.status is VerificationStatus.INSUFFICIENT_EVIDENCE
    assert item.reason == "uncertain_reference_boundary"
    assert item.attempted is False
    get.assert_not_called()


def test_correct_style_keeps_four_references_separate_before_crossref_lookup():
    name = "example 02.docx"
    parsed = process_document((MANUAL / name).read_bytes(), name, CitationStyle.APA7,
                              "correct-style")
    assert len(parsed.reference_entries) == 4
    assert all("Kim, D." not in entry.raw_text for entry in parsed.reference_entries[:1])
    assert parsed.reference_entries[1].raw_text.startswith("Kim, D.")
    requests = []

    def missing_record(url, **kwargs):
        requests.append(url)
        return SimpleNamespace(status_code=404, headers={})

    results = verify_references(parsed, http_get=missing_record,
                                sleep=lambda _: None, max_api_requests=4)
    assert len(requests) == 4
    assert all(item.status is VerificationStatus.NOT_FOUND and item.attempted
               for item in results.references)
