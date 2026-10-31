"""Cross-object source coverage checks for Step 0."""

from dataclasses import replace

import pytest

from citeguard.parsing import (
    CharacterOrigin, CitationDetectionStatus, CitationStyle, Diagnostic,
    DiagnosticSeverity, DocumentFormat, ExtractionStatus, FieldStatus,
    OffsetMap, ParsedField, ReferenceRegion, ReferenceRegionStatus,
    SourceLocation, SourceSpan, TextBlock, validate_parsing_result,
)
from test_adversarial_validation import rejects, sourced_parsed_reference
from test_contract import fixture


def block(raw, block_id="b1", order=0, page_index=None):
    location = (SourceLocation(DocumentFormat.DOCX, logical_path=f"body/p[{order}]",
                               paragraph_index=order) if page_index is None else
                SourceLocation(DocumentFormat.PDF, page_index=page_index,
                               page_number=page_index + 1, source_block_index=0))
    return TextBlock(block_id, order, "paragraph", raw, raw, location,
                     OffsetMap(tuple(CharacterOrigin((SourceSpan(block_id, i, i + 1),))
                                     for i in range(len(raw)))))


def citation_result(raw, style=CitationStyle.APA7):
    base = fixture()
    group = replace(base.citation_groups[0], citation_style=style, raw_text=raw,
                    source_spans=(SourceSpan("b1", 0, len(raw)),))
    return replace(base, document=replace(base.document, citation_style=style),
                   text_blocks=(block(raw),),
                   reference_region=ReferenceRegion(ReferenceRegionStatus.AMBIGUOUS),
                   reference_entries=(), citation_groups=(group,))


def test_occurrence_cannot_use_same_text_from_unrelated_block():
    result = fixture()
    other = block("x", "b2", 1)
    occurrence = replace(result.citation_occurrences[0],
                         source_spans=(SourceSpan("b2", 0, 1),))
    rejects(replace(result, text_blocks=(result.text_blocks[0], other),
                    citation_occurrences=(occurrence,)),
            "CitationOccurrence.source_spans.*CitationGroup")


def test_occurrence_cannot_extend_outside_group_offsets_in_same_block():
    result = fixture()
    occurrence = replace(result.citation_occurrences[0], raw_text="  x",
                         source_spans=(SourceSpan("b1", 4, 7),))
    rejects(replace(result, citation_occurrences=(occurrence,)),
            "CitationOccurrence.source_spans.*CitationGroup")


def test_apa_multi_source_occurrences_can_share_one_group():
    raw = "(Li, 2020; Kim, 2021)"
    result = citation_result(raw)
    group = replace(result.citation_groups[0], citation_occurrence_ids=("c1", "c2"),
                    group_type="multi-source")
    first = replace(result.citation_occurrences[0], raw_text="Li, 2020",
                    source_spans=(SourceSpan("b1", 1, 9),))
    second = replace(first, citation_id="c2", raw_text="Kim, 2021",
                     source_spans=(SourceSpan("b1", 11, 20),))
    validate_parsing_result(replace(result, citation_groups=(group,),
                                    citation_occurrences=(first, second)))


def test_narrative_citation_can_cover_entire_group():
    raw = "Li (2020)"
    result = citation_result(raw)
    group = replace(result.citation_groups[0], group_type="narrative")
    occurrence = replace(result.citation_occurrences[0], raw_text=raw,
                         citation_form="narrative", author_expression="Li",
                         source_spans=(SourceSpan("b1", 0, len(raw)),))
    validate_parsing_result(replace(result, citation_groups=(group,),
                                    citation_occurrences=(occurrence,)))


def test_occurrence_can_cross_adjacent_group_spans_in_same_block():
    raw = "Café"
    result = citation_result(raw)
    group = replace(result.citation_groups[0],
                    source_spans=(SourceSpan("b1", 0, 2), SourceSpan("b1", 2, 4)))
    occurrence = replace(result.citation_occurrences[0], raw_text=raw,
                         source_spans=(SourceSpan("b1", 0, 4),))
    validate_parsing_result(replace(result, citation_groups=(group,),
                                    citation_occurrences=(occurrence,)))


def test_expanded_ieee_range_occurrences_can_share_group_coverage():
    raw = "[1]–[3]"
    result = citation_result(raw, CitationStyle.IEEE)
    group = replace(result.citation_groups[0], citation_occurrence_ids=("c1", "c2", "c3"),
                    group_type="numeric-range")
    first = replace(result.citation_occurrences[0], citation_style=CitationStyle.IEEE,
                    citation_form="numeric-range", raw_text=raw, reference_number=1,
                    source_spans=(SourceSpan("b1", 0, len(raw)),))
    occurrences = (first, replace(first, citation_id="c2", reference_number=2),
                   replace(first, citation_id="c3", reference_number=3))
    validate_parsing_result(replace(result, citation_groups=(group,),
                                    citation_occurrences=occurrences))


@pytest.mark.parametrize("field_name", ["authors", "work_title"])
def test_present_field_cannot_use_citation_text_outside_its_reference_entry(field_name):
    result = fixture()
    field = ParsedField("x", "x", FieldStatus.PRESENT, (SourceSpan("b1", 6, 7),))
    parsed = (replace(sourced_parsed_reference(), authors=(field,)) if field_name == "authors"
              else replace(sourced_parsed_reference(), work_title=field))
    entry = replace(result.reference_entries[0], parsed_reference=parsed)
    rejects(replace(result, reference_entries=(entry,)),
            "ParsedField.*ReferenceEntry")


def test_present_field_cannot_use_another_reference_entry():
    result = fixture()
    other = block("Café", "b2", 1)
    field = ParsedField("Café", "Café", FieldStatus.PRESENT,
                        (SourceSpan("b2", 0, 4),))
    parsed = replace(sourced_parsed_reference(), work_title=field)
    first = replace(result.reference_entries[0], parsed_reference=parsed)
    second = replace(result.reference_entries[0], reference_id="r2", entry_index=1,
                     source_spans=(SourceSpan("b2", 0, 4),))
    rejects(replace(result, text_blocks=(result.text_blocks[0], other),
                    reference_entries=(first, second)),
            "ParsedField.*ReferenceEntry")


def test_present_field_cannot_cross_a_gap_in_parent_reference_coverage():
    result = fixture()
    field = ParsedField("Café", "Café", FieldStatus.PRESENT,
                        (SourceSpan("b1", 0, 4),))
    parsed = replace(sourced_parsed_reference(), raw_text="Caé", analysis_text="Caé",
                     authors=(), work_title=field)
    entry = replace(result.reference_entries[0], raw_text="Caé", analysis_text="Caé",
                    source_spans=(SourceSpan("b1", 0, 2), SourceSpan("b1", 3, 4)),
                    parsed_reference=parsed)
    rejects(replace(result, reference_entries=(entry,)), "ParsedField.*ReferenceEntry")


def test_present_field_can_cross_adjacent_parent_spans_in_same_block():
    result = fixture()
    entry = replace(result.reference_entries[0],
                    source_spans=(SourceSpan("b1", 0, 2), SourceSpan("b1", 2, 4)),
                    parsed_reference=sourced_parsed_reference())
    validate_parsing_result(replace(result, reference_entries=(entry,)))


def test_present_fields_can_span_pdf_pages_within_parent_reference():
    result = fixture()
    first = replace(result.text_blocks[0],
                    source_location=SourceLocation(DocumentFormat.PDF, page_index=0,
                                                   page_number=1, source_block_index=0))
    second = block("2020", "b2", 1, page_index=1)
    spans = (SourceSpan("b1", 0, 4), SourceSpan("b2", 0, 4))
    title = ParsedField("Café 2020", "Café 2020", FieldStatus.PRESENT, spans)
    year = ParsedField("2020", "2020", FieldStatus.PRESENT, (spans[1],))
    parsed = replace(sourced_parsed_reference(), raw_text="Café 2020",
                     analysis_text="Café 2020", work_title=title,
                     publication_year=year)
    entry = replace(result.reference_entries[0], raw_text="Café 2020",
                    analysis_text="Café 2020", source_spans=spans,
                    parsed_reference=parsed)
    document = replace(result.document, file_type=DocumentFormat.PDF,
                       filename="sample.pdf", page_count=2)
    validate_parsing_result(replace(result, document=document,
                                    text_blocks=(first, second), reference_entries=(entry,)))


@pytest.mark.parametrize("object_kind", ["group", "occurrence"])
def test_failed_extraction_rejects_ambiguous_citation_objects(object_kind):
    result = fixture()
    group = replace(result.citation_groups[0], detection_status=CitationDetectionStatus.AMBIGUOUS,
                    source_spans=(), citation_occurrence_ids=())
    occurrence = replace(result.citation_occurrences[0],
                         detection_status=CitationDetectionStatus.AMBIGUOUS,
                         source_spans=())
    if object_kind == "occurrence":
        group = replace(group, citation_occurrence_ids=("c1",))
    failed = replace(result, extraction_status=ExtractionStatus.FAILED,
                     text_blocks=(), reference_region=ReferenceRegion(ReferenceRegionStatus.AMBIGUOUS),
                     reference_entries=(), citation_groups=(group,),
                     citation_occurrences=(occurrence,) if object_kind == "occurrence" else ())
    rejects(failed, "FAILED extraction.*citation objects")


def test_failed_extraction_can_record_uncertainty_as_diagnostic_only():
    result = fixture()
    diagnostic = Diagnostic("diag1", "extraction", DiagnosticSeverity.WARNING,
                            "NO_TEXT", "No text could be extracted", result.document.document_id)
    failed = replace(result, extraction_status=ExtractionStatus.FAILED,
                     text_blocks=(), reference_region=ReferenceRegion(ReferenceRegionStatus.AMBIGUOUS,
                                                                       diagnostic_ids=("diag1",)),
                     reference_entries=(), citation_groups=(), citation_occurrences=(),
                     diagnostics=(diagnostic,))
    validate_parsing_result(failed)
