"""真实 PDF 的 References 边界、原文与 SourceSpan 回归验证。"""

from collections import Counter
import os
from pathlib import Path

import pytest

from backend.citation_reference_matching import match_citations
from backend.document_processing import process_document
from backend.parsing import CitationStyle, ExtractionStatus, ReferenceRegionStatus
from backend.parsing.validation import validate_parsing_result


INTERIM = Path(__file__).parents[1] / "fixtures" / "phase2" / "Interim_Report_Ambiguous.pdf"
_chapter2_path = os.environ.get("CITEGUARD_CHAPTER2_PDF")
CHAPTER2 = Path(_chapter2_path) if _chapter2_path else None
INTERIM_STARTS = (
    "Ali, N.", "Aria, M.", "Atanassova, I.", "Azmar, K.", "Bjarnason, E.",
    "Borissov, N.", "Cioffi, A., Coppini", "Cioffi, A., & Peroni", "Culbert, J. H.",
    "Delgado-Quir", "Divecha, C. A.", "dos Santos, E. A.", "Efron, S. E.",
    "Forbes, C.", "Heibi, I.", "Helen, A.", "Ho, C. C.", "HumanFlow.",
    "Jailani, A. I.", "Mahmud, N.", "McKeown, S.", "Mohamad Rosman, M. R.",
    "Mugaanyi, J.", "Nowakowska, M.", "Pal, S. K.", "Recite. (n.d.-a)",
    "Recite. (n.d.-b)", "ScholarBits. (n.d.-a)", "ScholarBits. (n.d.-b)",
    "Visser, M.", "Walters, W. H.",
)
CHAPTER2_STARTS = tuple(value for value in INTERIM_STARTS
                        if value not in ("Bjarnason, E.", "Pal, S. K."))


def _verify_individual_entries(path, expected_starts, expected_pages):
    result = process_document(path.read_bytes(), path.name, CitationStyle.APA7, path.stem)
    validate_parsing_result(result)
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert len(result.reference_entries) == len(expected_starts)
    blocks = {block.block_id: block for block in result.text_blocks}
    for index, (entry, start) in enumerate(zip(result.reference_entries, expected_starts,
                                               strict=True)):
        assert entry.entry_index == index
        assert entry.raw_text.startswith(start), (index, entry.raw_text[:100])
        assert not any(other in entry.raw_text for other in expected_starts[index + 1:]), index
        assert entry.source_spans
        assert all(blocks[span.block_id].source_location.page_number in expected_pages
                   for span in entry.source_spans)
        assert entry.raw_text == " ".join(
            blocks[span.block_id].raw_text[span.start_offset:span.end_offset]
            for span in entry.source_spans)
    return result


def test_actual_interim_pdf_has_31_individual_source_backed_references():
    result = _verify_individual_entries(INTERIM, INTERIM_STARTS, {73, 74, 75})
    assert "HumanFlow." not in result.reference_entries[16].raw_text
    assert result.reference_entries[17].raw_text.startswith("HumanFlow. (2026, August 15).")
    culbert = result.reference_entries[8]
    assert culbert.parsed_reference.doi.value == "10.1007/s11192-025-05293-3"
    assert len(culbert.parsed_reference.doi.source_spans) >= 2
    assert Counter(item.status.value for item in match_citations(result).decisions) == {
        "DIRECT": 30, "UNRESOLVED": 8}


@pytest.mark.skipif(CHAPTER2 is None or not CHAPTER2.is_file(),
                    reason="Student's real Chapter 2 PDF is unavailable")
def test_actual_chapter2_pdf_has_29_individual_source_backed_references():
    result = _verify_individual_entries(CHAPTER2, CHAPTER2_STARTS, {18, 19, 20, 21, 22})
    assert "Cioffi, A., & Peroni" not in result.reference_entries[5].raw_text
    assert "Mohamad Rosman" not in result.reference_entries[19].raw_text
    dos_santos = result.reference_entries[10]
    assert dos_santos.parsed_reference.doi.value == "10.1007/s00799-023-00351-8"
    assert len(dos_santos.parsed_reference.doi.source_spans) >= 2
