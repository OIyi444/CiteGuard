"""Manually labelled Step 5B cases through real extraction and Schema 1.0."""

from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path

import pymupdf
import pytest
from docx import Document

from backend.citation_reference_matching import MatchStatus, match_citations
from backend.document_processing import process_document
from backend.parsing import CitationStyle, ReferenceRegionStatus, SegmentationStatus, dumps, validate_parsing_result


CASES = json.loads((Path(__file__).parents[1] / "fixtures" / "step5b" /
                    "manual_matching_cases.json").read_text(encoding="utf-8"))


def _document(lines, fmt):
    if fmt == "docx":
        document = Document()
        for line in lines:
            document.add_paragraph(line)
        output = BytesIO()
        document.save(output)
        return output.getvalue()
    document = pymupdf.open()
    page = document.new_page(width=1200, height=900)
    for index, line in enumerate(lines):
        page.insert_text((40, 70 + index * 30), line, fontsize=10)
    payload = document.tobytes()
    document.close()
    return payload


def _run(style, body, references, fmt="docx"):
    lines = [body, "References", *references]
    result = process_document(_document(lines, fmt), f"matching.{fmt}",
                              CitationStyle(style), f"match-{fmt}")
    validate_parsing_result(result)
    return result, match_citations(result)


@pytest.mark.parametrize("case", CASES, ids=lambda item: item["id"])
def test_manual_labelled_docx_decisions(case):
    result, matching = _run(case["style"], case["body"], case["references"])
    assert len(matching.decisions) == len(result.citation_occurrences) == len(case["expected"])
    assert [(decision.status.value, [candidate.reference_id for candidate in decision.candidates])
            for decision in matching.decisions] == [
                (label["status"], label["references"]) for label in case["expected"]]
    references = {entry.reference_id: entry for entry in result.reference_entries}
    for decision, occurrence in zip(matching.decisions, result.citation_occurrences, strict=True):
        assert decision.citation_id == occurrence.citation_id
        assert decision.citation_group_id == occurrence.citation_group_id
        assert decision.citation_source_spans == occurrence.source_spans
        assert decision.reason
        assert all(candidate.source_spans == references[candidate.reference_id].source_spans
                   for candidate in decision.candidates)


@pytest.mark.parametrize("case_id", ["apa_single_direct", "apa_two_authors_direct",
                                      "apa_suffix_direct", "apa_unmatched", "ieee_direct",
                                      "ieee_section_context_unresolved"])
def test_selected_manual_labels_through_pdf(case_id):
    case = next(item for item in CASES if item["id"] == case_id)
    result, matching = _run(case["style"], case["body"], case["references"], "pdf")
    assert len(result.citation_occurrences) == len(case["expected"])
    assert [(decision.status.value, [candidate.reference_id for candidate in decision.candidates])
            for decision in matching.decisions] == [
                (label["status"], label["references"]) for label in case["expected"]]


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_ieee_group_and_range_keep_individual_provenance(fmt):
    body = "Prior work [1, 2] and [3]–[5] supports this."
    if fmt == "pdf":
        body = body.replace("–", "-")
    refs = [f'[{n}] A. Lee, "Work {n}," Journal of Tests, vol. 2, 2022.'
            for n in range(1, 6)]
    result, matching = _run("IEEE", body, refs, fmt)
    assert [occ.reference_number for occ in result.citation_occurrences] == [1, 2, 3, 4, 5]
    assert len(result.citation_groups) == 2
    assert [decision.status for decision in matching.decisions] == [MatchStatus.DIRECT] * 5
    assert [[candidate.reference_id for candidate in decision.candidates]
            for decision in matching.decisions] == [[f"ref{n:06d}"] for n in range(1, 6)]
    assert all(decision.citation_source_spans == occurrence.source_spans
               for decision, occurrence in zip(matching.decisions, result.citation_occurrences))


def test_multi_source_apa_group_yields_separate_decisions():
    result, matching = _run("APA7", "Several studies (Lee, 2022; Tan, 2023) agree.",
                            ["Lee, A. (2022). First work.", "Tan, B. (2023). Second work."])
    assert len(result.citation_groups) == 1
    assert len(matching.decisions) == 2
    assert [decision.status for decision in matching.decisions] == [MatchStatus.DIRECT] * 2
    assert [decision.citation_group_id for decision in matching.decisions] == [
        result.citation_groups[0].citation_group_id] * 2


def test_progressive_multiple_candidates_remain_ambiguous():
    _, matching = _run("APA7", "Prior work (Garcia, 2022) supports this.",
                       ["García, A. (2022). First work.", "Gàrcia, B. (2022). Second work."])
    assert matching.decisions[0].status is MatchStatus.AMBIGUOUS
    assert [candidate.reference_id for candidate in matching.decisions[0].candidates] == [
        "ref000001", "ref000002"]


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
@pytest.mark.parametrize("author_line", [
    "World Health Organization (2024). Global report.",
    "World Health Organization. (2024). Global report.",
])
def test_ambiguous_apa_entry_boundary_is_structured_unresolved(fmt, author_line):
    result, matching = _run("APA7", "Prior work (World Health Organization, 2024) supports this.",
                            ["Lee, A. (2022). First work.", author_line], fmt)
    assert len(result.reference_entries) == 2
    entry = result.reference_entries[1]
    assert entry.segmentation_status is SegmentationStatus.AMBIGUOUS
    decision = matching.decisions[0]
    assert decision.status is MatchStatus.UNRESOLVED
    assert [candidate.reference_id for candidate in decision.candidates] == [entry.reference_id]
    assert decision.candidates[0].segmentation_status is SegmentationStatus.AMBIGUOUS
    assert decision.candidates[0].source_spans == entry.source_spans
    assert decision.candidates[0].evidence_source_spans


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_reliable_apa_boundary_still_matches_directly(fmt):
    result, matching = _run("APA7", "Prior work (Lee, 2022) supports this.",
                            ["Lee, A. (2022). First work."], fmt)
    assert result.reference_entries[0].segmentation_status is SegmentationStatus.CONFIDENT
    assert matching.decisions[0].status is MatchStatus.DIRECT
    assert matching.decisions[0].candidates[0].segmentation_status is SegmentationStatus.CONFIDENT


def test_ieee_ambiguous_entry_boundary_is_structured_unresolved():
    result, _ = _run("IEEE", "Prior work [1] supports this.",
                     ['[1] A. Lee, "First work," Journal of Tests, vol. 2, 2022.'])
    uncertain_entry = replace(result.reference_entries[0],
                              segmentation_status=SegmentationStatus.AMBIGUOUS)
    uncertain_result = replace(result, reference_entries=(uncertain_entry,))
    decision = match_citations(uncertain_result).decisions[0]
    assert decision.status is MatchStatus.UNRESOLVED
    assert decision.candidates[0].reference_id == uncertain_entry.reference_id
    assert decision.candidates[0].segmentation_status is SegmentationStatus.AMBIGUOUS
    assert decision.candidates[0].source_spans == uncertain_entry.source_spans


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_author_match_with_conflicting_year_retains_source_backed_candidate(fmt):
    result, matching = _run("APA7", "Prior work (Lee, 2023) supports this.",
                            ["Lee, A. (2022). First work."], fmt)
    decision = matching.decisions[0]
    entry = result.reference_entries[0]
    assert decision.status is MatchStatus.UNRESOLVED
    assert decision.citation_date == ("2023", "")
    assert [candidate.reference_id for candidate in decision.candidates] == [entry.reference_id]
    assert decision.candidates[0].reference_date == ("2022", "")
    assert decision.candidates[0].source_spans == entry.source_spans
    assert decision.candidates[0].evidence_source_spans
    assert "year_conflict" in decision.reason


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_multiple_author_matches_with_conflicting_years_keep_all_candidates(fmt):
    _, matching = _run("APA7", "Prior work (Lee, 2024) supports this.",
                       ["Lee, A. (2022). First work.",
                        "Lee, B. (2023). Second work."], fmt)
    decision = matching.decisions[0]
    assert decision.status is MatchStatus.UNRESOLVED
    assert [candidate.reference_id for candidate in decision.candidates] == [
        "ref000001", "ref000002"]
    assert [candidate.reference_date for candidate in decision.candidates] == [
        ("2022", ""), ("2023", "")]


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_year_conflict_fallback_does_not_use_similar_or_unrelated_surnames(fmt):
    _, matching = _run("APA7", "Prior work (Smyth, 2023) supports this.",
                       ["Smith, A. (2022). First work.",
                        "Tan, B. (2023). Second work."], fmt)
    assert matching.decisions[0].status is MatchStatus.UNMATCHED
    assert matching.decisions[0].candidates == ()


def test_interim_pdf_matches_only_source_backed_confident_entries():
    path = Path(__file__).parents[1] / "fixtures" / "phase2" / "Interim_Report_Ambiguous.pdf"
    result = process_document(path.read_bytes(), path.name, CitationStyle.APA7, "interim-step5b")
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert len(result.reference_entries) == 31
    matching = match_citations(result)
    assert len(matching.decisions) == len(result.citation_occurrences) > 0
    assert sum(decision.status is MatchStatus.DIRECT for decision in matching.decisions) == 30
    assert sum(decision.status is MatchStatus.UNRESOLVED for decision in matching.decisions) == 8
    assert all(decision.citation_source_spans for decision in matching.decisions)


def test_real_chapter2_matches_only_existing_source_backed_objects():
    path = Path(__file__).parents[1] / "fixtures" / "phase2" / "CiteGuard_Chapter_2_V6.docx"
    result = process_document(path.read_bytes(), path.name, CitationStyle.APA7, "chapter2-step5b")
    matching = match_citations(result)
    assert len(result.reference_entries) == 29
    assert len(result.citation_groups) == len(result.citation_occurrences) == 34
    assert len(matching.decisions) == 34
    assert any(decision.status is MatchStatus.DIRECT for decision in matching.decisions)
    references = {entry.reference_id: entry for entry in result.reference_entries}
    for occurrence, decision in zip(result.citation_occurrences, matching.decisions, strict=True):
        assert decision.citation_id == occurrence.citation_id
        assert decision.citation_source_spans == occurrence.source_spans
        assert decision.citation_source_spans
        assert all(candidate.source_spans == references[candidate.reference_id].source_spans
                   and candidate.evidence_source_spans for candidate in decision.candidates)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_narrative_sentence_before_known_reference_boundary_matches(fmt):
    result, matching = _run("APA7", "Smith (2022). The study found evidence.",
                            ["Smith, A. (2022). First work."], fmt)
    assert [occ.raw_text for occ in result.citation_occurrences] == ["Smith (2022)"]
    assert matching.decisions[0].status is MatchStatus.DIRECT
    assert len(result.reference_entries) == 1


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_unheaded_reference_like_sentence_stays_conservative(fmt):
    result = process_document(_document(["Smith (2022). The study found evidence."], fmt),
                              f"unheaded.{fmt}", CitationStyle.APA7, "unheaded-step4")
    assert result.citation_occurrences == ()


def test_matching_is_deterministic_and_does_not_change_schema_result():
    result, first = _run("APA7", "Prior work (Lee, 2022) supports this.",
                          ["Lee, A. (2022). First work."])
    serialised = dumps(result)
    second = match_citations(result)
    assert first == second
    assert dumps(result) == serialised
