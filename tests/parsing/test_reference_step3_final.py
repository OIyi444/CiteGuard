"""APA boundary regressions from the Chapter 2 independent review."""

import pytest

from citeguard.parsing import ReferenceRegionStatus, SegmentationStatus
from test_reference_step3 import assert_provenance, docx, pdf, run


def extracted(source, lines):
    return docx([("References",), *lines]) if source == "DOCX" else pdf([["References", *lines]])


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
@pytest.mark.parametrize("second", [
    "dos Santos, E. A., Peroni, S., & Mucheroni, M. L. (2024). Second work.",
    "von Gernler, M. (2024). Second work.",
])
def test_lowercase_surname_with_author_date_starts_entry(source, second):
    first = "Lee, A. (2022). First work."
    result = run(extracted(source, [first, second]))
    assert result.reference_region.status is ReferenceRegionStatus.FOUND
    assert [entry.raw_text for entry in result.reference_entries] == [first, second]
    assert_provenance(result)


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
@pytest.mark.parametrize("second", [
    "HumanFlow. (2026, August 15). Reference checker.",
    "Recite. (n.d.-a). Features and product tour.",
    "Recite. (n.d.-b). Frequently asked questions.",
    "ScholarBits. (n.d.-a). Citation and references.",
    "ScholarBits. (n.d.-b). Retraction checker.",
    "Example Lab. (2025a). Research guide.",
    "A practical guide. (2026, August 15). Publisher.",
])
def test_organisation_and_title_first_dates_start_ambiguous_entry(source, second):
    first = "Lee, A. (2022). First work."
    result = run(extracted(source, [first, second]))
    assert [entry.raw_text for entry in result.reference_entries] == [first, second]
    assert result.reference_entries[1].segmentation_status is SegmentationStatus.AMBIGUOUS
    assert_provenance(result)


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
def test_mixed_regular_lowercase_organisation_suffix_and_title_first(source):
    lines = [
        "Lee, A. (2022). First work.",
        "dos Santos, E. A. (2024). Second work.",
        "HumanFlow. (2026, August 15). Reference checker.",
        "Recite. (n.d.-a). Features and product tour.",
        "Recite. (n.d.-b). Frequently asked questions.",
        "A practical guide. (2020). Publisher.",
        "Tan, B. (2023). Last work.",
    ]
    result = run(extracted(source, lines))
    assert [entry.raw_text for entry in result.reference_entries] == lines
    assert [entry.entry_index for entry in result.reference_entries] == list(range(len(lines)))
    assert_provenance(result)


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
def test_title_like_date_line_continues_incomplete_preceding_entry(source):
    lines = ["Lee, A. (2022). Analysis of",
             "The method. (2024). Publisher context continues here."]
    result = run(extracted(source, lines))
    assert len(result.reference_entries) == 1
    assert result.reference_entries[0].raw_text == " ".join(lines)
    assert result.reference_entries[0].segmentation_status is SegmentationStatus.AMBIGUOUS
    assert_provenance(result)


@pytest.mark.parametrize("source", ["DOCX", "PDF"])
def test_lowercase_continuation_without_author_date_does_not_split(source):
    lines = ["Lee, A. (2022). First work.",
             "dos Santos and colleagues discuss findings (2024) in the appendix."]
    result = run(extracted(source, lines))
    assert len(result.reference_entries) == 1
    assert result.reference_entries[0].raw_text == " ".join(lines)
    assert_provenance(result)


def test_lowercase_surname_in_same_docx_paragraph_has_sentence_boundary():
    result = run(docx([("References",),
                       "Lee, A. (2022). First work. dos Santos, E. (2024). Second work."]))
    assert [entry.raw_text for entry in result.reference_entries] == [
        "Lee, A. (2022). First work.", "dos Santos, E. (2024). Second work."]
    assert result.reference_entries[0].source_spans[0].block_id == result.reference_entries[1].source_spans[0].block_id
    assert_provenance(result)
