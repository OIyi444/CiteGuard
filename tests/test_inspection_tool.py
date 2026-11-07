"""Exercise the developer CLI as a real command, not through Flask."""

from pathlib import Path
import os
import subprocess
import sys

import pymupdf
from docx import Document

from backend.parsing import CitationStyle, loads, validate_parsing_result


ROOT = Path(__file__).resolve().parents[1]


def _run(*args, cwd=ROOT):
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(ROOT) + os.pathsep + environment.get("PYTHONPATH", "")
    return subprocess.run([sys.executable, "-m", "tools.inspect_document", *map(str, args)],
                          cwd=cwd, env=environment, text=True, capture_output=True, check=False)


def _ieee_docx(path):
    document = Document()
    for text in ("Prior work [1, 2] supports this.", "References",
                 '[1] A. Lee, "First work," IEEE Trans. Comput., vol. 8, pp. 12-19, 2022.',
                 '[2] B. Tan, "Second work," Journal of Tests, vol. 2, pp. 5-9, 2023.'):
        document.add_paragraph(text)
    document.save(path)


def _ieee_pdf(path):
    document = pymupdf.open()
    page = document.new_page(width=1000, height=800)
    for index, text in enumerate(("Prior work [1, 2] supports this.", "References",
                                  '[1] A. Lee, "First work," IEEE Trans. Comput., vol. 8, pp. 12-19, 2022.',
                                  '[2] B. Tan, "Second work," Journal of Tests, vol. 2, pp. 5-9, 2023.')):
        page.insert_text((40, 70 + index * 30), text, fontsize=10)
    path.write_bytes(document.tobytes())
    document.close()


def test_real_chapter2_summary_and_selected_reference_without_default_write(tmp_path):
    path = ROOT / "tests" / "fixtures" / "phase2" / "CiteGuard_Chapter_2_V6.docx"
    result = _run(path, "--style", "APA7", "--reference", "ref000017", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "Extraction: PARTIAL" in result.stdout
    assert "Reference region: FOUND" in result.stdout
    assert "References: 29" in result.stdout
    assert "Citation groups: 34" in result.stdout
    assert "Occurrences: 34" in result.stdout
    assert "Matching statuses:" in result.stdout
    assert "Reference ref000017" in result.stdout
    assert "HumanFlow" in result.stdout
    assert "2026, August 15" in result.stdout
    assert "SourceSpans" in result.stdout
    assert not list(tmp_path.iterdir())


def test_real_chapter2_selected_match_shows_original_citation_and_provenance(tmp_path):
    path = ROOT / "tests" / "fixtures" / "phase2" / "CiteGuard_Chapter_2_V6.docx"
    result = _run(path, "--style", "APA7", "--match", "cit000001", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "Match cit000001" in result.stdout
    assert "Efron & Ravid, 2026" in result.stdout
    assert "status: DIRECT" in result.stdout
    assert "candidate: ref000012" in result.stdout
    assert "SourceSpans:" in result.stdout
    assert not list(tmp_path.iterdir())


def test_ieee_docx_detailed_inspection_and_explicit_schema_json(tmp_path):
    path = tmp_path / "sample.docx"
    output = tmp_path / "parsed.json"
    _ieee_docx(path)
    result = _run(path, "--style", "IEEE", "--all-details", "--json", output)
    assert result.returncode == 0, result.stderr
    assert "References: 2" in result.stdout
    assert "Citation groups: 1" in result.stdout
    assert "Occurrences: 2" in result.stdout
    assert "Reference ref000001" in result.stdout
    assert "IEEE Trans. Comput." in result.stdout
    assert "CitationGroup cg000001" in result.stdout
    assert "Occurrence cit000001" in result.stdout
    assert "Matching statuses:" in result.stdout
    assert "Diagnostics" in result.stdout
    parsed = loads(output.read_text(encoding="utf-8"))
    validate_parsing_result(parsed)
    assert parsed.document.citation_style is CitationStyle.IEEE
    assert [entry.reference_number for entry in parsed.reference_entries] == [1, 2]
    assert len(parsed.citation_occurrences) == 2


def test_ieee_pdf_individual_occurrence_and_no_implicit_json(tmp_path):
    path = tmp_path / "sample.pdf"
    _ieee_pdf(path)
    result = _run(path, "--style", "IEEE", "--group", "cg000001",
                  "--occurrence", "cit000002")
    assert result.returncode == 0, result.stderr
    assert "Reference region: FOUND" in result.stdout
    assert "CitationGroup cg000001" in result.stdout
    assert "Occurrence cit000002" in result.stdout
    assert "reference_number: 2" in result.stdout
    assert "SourceSpans" in result.stdout
    assert sorted(item.name for item in tmp_path.iterdir()) == ["sample.pdf"]


def test_ieee_pdf_all_matches_show_grouped_numbers_without_export(tmp_path):
    path = tmp_path / "sample.pdf"
    _ieee_pdf(path)
    result = _run(path, "--style", "IEEE", "--matches")
    assert result.returncode == 0, result.stderr
    assert "Match cit000001" in result.stdout
    assert "Match cit000002" in result.stdout
    assert "candidate: ref000001" in result.stdout
    assert "candidate: ref000002" in result.stdout
    assert "status: DIRECT" in result.stdout
    assert sorted(item.name for item in tmp_path.iterdir()) == ["sample.pdf"]


def test_consistency_findings_show_issue_evidence_without_implicit_output(tmp_path):
    path = tmp_path / "uncited.docx"
    document = Document()
    for line in ("Prior work [1] supports this.", "References",
                 '[1] A. Lee, "First work," Journal of Tests, 2022.',
                 '[2] B. Tan, "Second work," Journal of Tests, 2023.'):
        document.add_paragraph(line)
    document.save(path)
    result = _run(path, "--style", "IEEE", "--findings")
    assert result.returncode == 0, result.stderr
    assert "Consistency findings:" in result.stdout
    assert "Finding cf000001" in result.stdout
    assert "UNCITED_REFERENCE" in result.stdout
    assert "ref000002" in result.stdout
    assert "SourceSpans" in result.stdout
    assert sorted(item.name for item in tmp_path.iterdir()) == ["uncited.docx"]
    selected = _run(path, "--style", "IEEE", "--finding", "cf000001")
    assert selected.returncode == 0, selected.stderr
    assert "Finding cf000001" in selected.stdout
    invalid = _run(path, "--style", "IEEE", "--finding", "cf999999")
    assert invalid.returncode != 0
    assert "Unknown finding ID" in invalid.stderr


def test_uncertain_year_conflict_shows_both_dates_and_candidate(tmp_path):
    path = tmp_path / "year_conflict.docx"
    document = Document()
    for line in ("Prior work (Lee, 2023) supports this.", "References",
                 "Lee, A. (2022). First work."):
        document.add_paragraph(line)
    document.save(path)
    result = _run(path, "--style", "APA7", "--findings")
    assert result.returncode == 0, result.stderr
    assert "CITATION_REFERENCE_UNCERTAIN" in result.stdout
    assert "REVIEW_REQUIRED" in result.stdout
    assert "ref000001" in result.stdout
    assert "2023" in result.stdout and "2022" in result.stdout
    assert "SourceSpans" in result.stdout
    assert sorted(item.name for item in tmp_path.iterdir()) == ["year_conflict.docx"]


def test_repeated_ieee_missing_finding_lists_both_occurrences_without_writing(tmp_path):
    path = ROOT / "tools" / "manual_test" / "example 03.docx"
    result = _run(path, "--style", "IEEE", "--findings", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "Consistency findings: CONFIRMED=4, REVIEW_REQUIRED=0" in result.stdout
    assert result.stdout.count("Finding cf") == 4
    assert "citation cit000001: [1]" in result.stdout
    assert "citation cit000005: [1]" in result.stdout
    assert "SourceSpans:" in result.stdout
    assert not list(tmp_path.iterdir())
