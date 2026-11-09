"""Behavioural checks for the proposed Step 0 contract."""

from dataclasses import replace
from typing import get_type_hints
from unittest.mock import patch

import pytest

from backend.parsing import (
    BoundingBox, CharacterOrigin, CitationDetectionStatus, CitationGroup,
    CitationOccurrence, CitationStyle, ContractValidationError, Diagnostic,
    DiagnosticSeverity, DocumentFormat, DocumentInfo, ExtractionStatus,
    FieldStatus, LogicalTextWindow, OffsetMap, ParsedField, ParsingResult,
    ParsedReference, ReferenceEntry, ReferenceParseStatus, ReferenceRegion,
    ReferenceRegionStatus, SegmentationStatus, SourceLocation, SourceSpan,
    SourceType, SourceTypeStatus, TextBlock, DocumentExtractionResult,
    dumps, loads, validate_extraction_result, validate_logical_text_window,
    validate_parsing_result,
)


def fixture():
    raw = "Café  x"
    block = TextBlock(
        "b1", 0, "paragraph", raw, "Café x",
        SourceLocation(DocumentFormat.DOCX, logical_path="body/p[0]", paragraph_index=0),
        OffsetMap(tuple(CharacterOrigin((SourceSpan("b1", i, i + 1),)) for i in range(4))
                  + (CharacterOrigin((SourceSpan("b1", 4, 6),)),
                     CharacterOrigin((SourceSpan("b1", 6, 7),)))),
    )
    group = CitationGroup("g1", CitationStyle.APA7, "x", (SourceSpan("b1", 6, 7),),
                          "parenthetical", ("c1",), CitationDetectionStatus.RECOGNISED)
    citation = CitationOccurrence("c1", "g1", CitationStyle.APA7, "parenthetical", "x",
                                  None, (), None, None, None, None, None,
                                  (SourceSpan("b1", 6, 7),), CitationDetectionStatus.RECOGNISED)
    reference = ReferenceEntry("r1", 0, CitationStyle.APA7, None, "Café", "Café",
                               (SourceSpan("b1", 0, 4),), SegmentationStatus.CONFIDENT)
    return ParsingResult(
        "1.0", DocumentInfo("d1", "sample.docx", DocumentFormat.DOCX, CitationStyle.APA7, None),
        ExtractionStatus.SUCCESS, (block,),
        ReferenceRegion(ReferenceRegionStatus.FOUND, "References", "b1", (SourceSpan("b1", 0, 4),)),
        (reference,), (group,), (citation,), (),
    )


def invalid(result, pattern):
    with pytest.raises(ContractValidationError, match=pattern):
        validate_parsing_result(result)


def test_valid_result_and_whitespace_provenance():
    result = fixture()
    validate_parsing_result(result)
    block = result.text_blocks[0]
    assert block.raw_text == "Café  x"
    assert block.analysis_text == "Café x"
    assert block.offset_map.origins[4].source_spans == (SourceSpan("b1", 4, 6),)
    assert block.offset_map.origins[0].source_spans == (SourceSpan("b1", 0, 1),)


def test_repeated_validation_reuses_dataclass_type_hints():
    """Repeated pipeline validation must not resolve the same annotations per character."""
    from backend.parsing import validation

    result = fixture()
    with patch.object(validation, "get_type_hints", wraps=get_type_hints) as resolve:
        validate_parsing_result(result)
        validate_parsing_result(result)
    assert resolve.call_count <= 20

    invalid(replace(result, text_blocks=(replace(result.text_blocks[0], raw_text=1),)),
            "raw_text: expected str")


@pytest.mark.parametrize("field,items,pattern", [
    ("text_blocks", lambda r: (r.text_blocks[0], replace(r.text_blocks[0], order_index=1)), "duplicate"),
    ("citation_occurrences", lambda r: (r.citation_occurrences[0], r.citation_occurrences[0]), "duplicate"),
    ("reference_entries", lambda r: (r.reference_entries[0], r.reference_entries[0]), "duplicate"),
    ("citation_groups", lambda r: (r.citation_groups[0], r.citation_groups[0]), "duplicate"),
    ("diagnostics", lambda r: (Diagnostic("e1", "extract", DiagnosticSeverity.WARNING, "W", "issue"),) * 2, "duplicate"),
])
def test_duplicate_identifiers(field, items, pattern):
    result = fixture()
    invalid(replace(result, **{field: items(result)}), pattern)


def test_unknown_group_and_inconsistent_membership():
    result = fixture()
    invalid(replace(result, citation_occurrences=(replace(result.citation_occurrences[0], citation_group_id="missing"),)), "unknown group")
    invalid(replace(result, citation_groups=(replace(result.citation_groups[0], citation_occurrence_ids=()),)), "inconsistent group membership")
    invalid(replace(result, citation_groups=(replace(result.citation_groups[0], citation_occurrence_ids=("c1", "c1")),)), "duplicate membership")


@pytest.mark.parametrize("span,pattern", [
    (SourceSpan("missing", 0, 1), "unknown block"),
    (SourceSpan("b1", -1, 1), "negative"),
    (SourceSpan("b1", 0, 8), "exceeds raw_text"),
    (SourceSpan("b1", 2, 2), "nonempty"),
])
def test_invalid_source_span(span, pattern):
    result = fixture()
    invalid(replace(result, reference_entries=(replace(result.reference_entries[0], source_spans=(span,)),)), pattern)


def test_docx_location_keeps_unknown_page_null():
    result = fixture()
    location = result.text_blocks[0].source_location
    assert location.paragraph_index == 0
    assert location.page_index is None and location.page_number is None
    validate_parsing_result(result)
    invalid(replace(result, text_blocks=(replace(result.text_blocks[0], source_location=replace(location, page_index=0, page_number=1)),)), "reliable pagination")


def test_pdf_location_and_bounding_boxes():
    result = fixture()
    pdf = SourceLocation(DocumentFormat.PDF, page_index=1, page_number=2,
                         source_block_index=3, source_line_index=0,
                         bounding_boxes=(BoundingBox(1.0, 2.0, 3.0, 4.0),))
    document = replace(result.document, file_type=DocumentFormat.PDF, filename="sample.pdf", page_count=2)
    converted = replace(result, document=document, text_blocks=(replace(result.text_blocks[0], source_location=pdf),))
    validate_parsing_result(converted)
    invalid(replace(converted, text_blocks=(replace(converted.text_blocks[0], source_location=replace(pdf, page_number=1)),)), "page_number")
    invalid(replace(converted, text_blocks=(replace(converted.text_blocks[0], source_location=replace(pdf, bounding_boxes=(BoundingBox(3, 2, 1, 4),))),)), "BoundingBox")


def test_synthetic_and_cross_block_origins():
    result = fixture()
    block2 = replace(result.text_blocks[0], block_id="b2", order_index=1,
                     raw_text="Y", analysis_text="Y",
                     offset_map=OffsetMap((CharacterOrigin((SourceSpan("b2", 0, 1),)),)),
                     source_location=SourceLocation(DocumentFormat.DOCX, logical_path="body/p[1]", paragraph_index=1))
    window = LogicalTextWindow("w1", "x Y", (
        CharacterOrigin((SourceSpan("b1", 6, 7),)), CharacterOrigin(),
        CharacterOrigin((SourceSpan("b1", 4, 6), SourceSpan("b2", 0, 1))),
    ), ("b1", "b2"))
    validate_logical_text_window(window, (result.text_blocks[0], block2))
    assert window.character_origins[1].source_spans == ()
    assert {span.block_id for span in window.character_origins[2].source_spans} == {"b1", "b2"}
    with pytest.raises(ContractValidationError, match="origin count"):
        validate_logical_text_window(replace(window, analysis_text="x Y!"), (result.text_blocks[0], block2))


def test_bad_offset_map_rejected():
    result = fixture()
    bad = replace(result.text_blocks[0], offset_map=OffsetMap((CharacterOrigin(),)))
    invalid(replace(result, text_blocks=(bad,)), "origin count")


def test_unresolved_field_and_invalid_source_type_status():
    unresolved = ParsedField(None, "unclear print", FieldStatus.UNRESOLVED)
    assert unresolved.value is None and unresolved.raw_value == "unclear print"
    result = fixture()
    invalid(replace(result, reference_region=replace(result.reference_region, status="UNASSESSABLE")), "ReferenceRegionStatus")


def parsed_reference():
    present = ParsedField("Café", "Café", FieldStatus.PRESENT, (SourceSpan("b1", 0, 4),))
    return ParsedReference(
        "r1", CitationStyle.APA7, None, "Café", "Café", SourceType.BOOK,
        SourceTypeStatus.SUPPORTED, (present,),
        None, ParsedField(None, "?", FieldStatus.UNRESOLVED), None,
        present,
        None, None, None, None, None, None, None, {"work_title": "clear title"},
        ReferenceParseStatus.PARTIAL,
    )


def test_parsed_reference_status_and_unresolved_value():
    result = fixture()
    reference = replace(result.reference_entries[0], parsed_reference=parsed_reference())
    complete = replace(result, reference_entries=(reference,))
    validate_parsing_result(complete)
    assert loads(dumps(complete)) == complete
    invalid(replace(complete, reference_entries=(replace(reference, parsed_reference=replace(parsed_reference(), source_type_status="SUPPORTED")),)), "SourceTypeStatus")
    invalid(replace(complete, reference_entries=(replace(reference, parsed_reference=replace(parsed_reference(), publication_year=ParsedField("2020", "?", FieldStatus.UNRESOLVED))),)), "non-present field")


def test_intermediate_extraction_contract_round_trip():
    result = fixture()
    extraction = DocumentExtractionResult(result.document, ExtractionStatus.PARTIAL,
                                          result.text_blocks, ())
    validate_extraction_result(extraction)
    assert loads(dumps(extraction), DocumentExtractionResult) == extraction
    with pytest.raises(ContractValidationError, match="FAILED extraction"):
        validate_extraction_result(replace(extraction, extraction_status=ExtractionStatus.FAILED))


def test_json_rejects_missing_nested_field_and_invalid_enum():
    import json
    data = json.loads(dumps(fixture()))
    del data["document"]["filename"]
    with pytest.raises(ContractValidationError, match="missing fields"):
        loads(json.dumps(data))
    data = json.loads(dumps(fixture()))
    data["reference_region"]["status"] = "NOT_FOUND"
    with pytest.raises(ContractValidationError, match="invalid ReferenceRegionStatus"):
        loads(json.dumps(data))


def test_multiple_original_ranges_for_one_character():
    result = fixture()
    block = result.text_blocks[0]
    origins = list(block.offset_map.origins)
    origins[4] = CharacterOrigin((SourceSpan("b1", 4, 5), SourceSpan("b1", 5, 6)))
    updated = replace(result, text_blocks=(replace(block, offset_map=OffsetMap(tuple(origins))),))
    validate_parsing_result(updated)
    assert len(updated.text_blocks[0].offset_map.origins[4].source_spans) == 2


def test_pdf_requires_original_block_or_line_reference():
    result = fixture()
    location = SourceLocation(DocumentFormat.PDF, page_index=0, page_number=1)
    document = replace(result.document, file_type=DocumentFormat.PDF, page_count=1)
    converted = replace(result, document=document,
                        text_blocks=(replace(result.text_blocks[0], source_location=location),))
    invalid(converted, "source_block_index or source_line_index")


def test_unknown_diagnostic_and_related_object():
    result = fixture()
    invalid(replace(result, citation_groups=(replace(result.citation_groups[0], diagnostic_ids=("dX",)),)), "diagnostic_ids")
    invalid(replace(result, diagnostics=(Diagnostic("e1", "extract", DiagnosticSeverity.WARNING, "W", "issue", "missing"),)), "related_object_id")


def test_confirmed_absence_needs_complete_extraction_and_evidence():
    result = fixture()
    absent = ReferenceRegion(ReferenceRegionStatus.CONFIRMED_ABSENT, evidence=("entire text reviewed",))
    without_entries = replace(result, reference_entries=())
    validate_parsing_result(replace(without_entries, reference_region=absent))
    invalid(replace(without_entries, extraction_status=ExtractionStatus.PARTIAL, reference_region=absent), "CONFIRMED_ABSENT")
    invalid(replace(without_entries, reference_region=replace(absent, evidence=())), "CONFIRMED_ABSENT")


def test_json_round_trip_unicode_unknown_field_and_schema():
    result = fixture()
    encoded = dumps(result)
    assert "Café" in encoded and '"schema_version": "1.0"' in encoded
    assert loads(encoded) == result
    import json
    data = json.loads(encoded)
    data["undocumented"] = 1
    with pytest.raises(ContractValidationError, match="unknown fields"):
        loads(json.dumps(data))
    data.pop("undocumented")
    data["schema_version"] = "2.0"
    with pytest.raises(ContractValidationError, match="schema_version"):
        loads(json.dumps(data))
