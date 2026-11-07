"""Developer Inspector invokes Step 7 without writing or calling Crossref."""

from docx import Document

from tools.inspect_document import main


def test_inspector_shows_step7_findings_and_source_evidence(tmp_path, capsys):
    document = Document()
    document.add_paragraph("Prior work (Lee and Tan, 2022) supports this.")
    path = tmp_path / "paper.docx"
    document.save(path)
    assert main([str(path), "--style", "APA7", "--textual-rules"]) == 0
    output = capsys.readouterr().out
    assert "APA-CIT-01" in output
    assert "Lee and Tan" in output
    assert "SourceSpans:" in output
    assert not list(tmp_path.glob("*.json"))
