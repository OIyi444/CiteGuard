"""Developer Inspector uses the same Step 8 Report Builder without implicit API calls."""

import json
from pathlib import Path
from unittest.mock import patch

from backend.crossref_verification import CrossrefVerificationResult
from tools.inspect_document import main


FIXTURE = Path(__file__).parent / "fixtures" / "step5b" / "ieee_inspection.docx"


def test_report_view_is_offline_and_preserves_existing_inspector(capsys):
    with patch("tools.inspect_document.verify_references") as network:
        assert main([str(FIXTURE), "--style", "IEEE", "--report"]) == 0
    output = capsys.readouterr().out
    assert "Checking Report" in output
    assert "Confirmed issues:" in output
    assert "SourceSpans" in output
    network.assert_not_called()


def test_report_json_is_written_only_when_explicitly_requested(tmp_path):
    output = tmp_path / "report.json"
    assert main([str(FIXTURE), "--style", "IEEE", "--report-json", str(output)]) == 0
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "checking-report-1.0"
    assert payload["crossref_requested"] is False


def test_report_with_explicit_crossref_uses_same_results(capsys):
    with patch("tools.inspect_document.verify_references",
               side_effect=lambda parsed, **kwargs: CrossrefVerificationResult(
                   parsed.document.document_id, ())) as network:
        assert main([str(FIXTURE), "--style", "IEEE", "--report",
                     "--verify-crossref"]) == 0
    assert "Crossref requested: yes" in capsys.readouterr().out
    network.assert_called_once()
