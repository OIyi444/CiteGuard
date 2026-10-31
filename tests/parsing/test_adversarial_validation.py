"""Regression cases for the independent Step 0 validation review."""

from dataclasses import replace

import pytest

from citeguard.parsing import (
    CharacterOrigin, CitationDetectionStatus, ContractValidationError,
    DocumentExtractionResult, ExtractionStatus, FieldStatus, OffsetMap,
    ParsedField, ReferenceRegion,
    ReferenceRegionStatus, SourceLocation, SourceSpan, SourceType,
    SourceTypeStatus, TextBlock, validate_extraction_result,
    validate_parsing_result,
)
from test_contract import fixture, parsed_reference


def rejects(result, message):
    with pytest.raises(ContractValidationError, match=message):
        validate_parsing_result(result)


def attached_reference(result, parsed):
    entry = replace(result.reference_entries[0], parsed_reference=parsed)
    return replace(result, reference_entries=(entry,))


def sourced_parsed_reference():
    span = (SourceSpan("b1", 0, 4),)
    field = ParsedField("Café", "Café", FieldStatus.PRESENT, span)
    return replace(parsed_reference(), authors=(field,), work_title=field)


def second_block(result, raw="2020"):
    return TextBlock(
        "b2", 1, "paragraph", raw, raw,
        SourceLocation(result.document.file_type, logical_path="body/p[1]", paragraph_index=1),
        OffsetMap(tuple(CharacterOrigin((SourceSpan("b2", index, index + 1),))
                        for index in range(len(raw)))),
    )


def test_confirmed_absent_rejects_existing_reference_entries():
    result = fixture()
    absent = ReferenceRegion(ReferenceRegionStatus.CONFIRMED_ABSENT,
                             evidence=("entire text reviewed",))
    rejects(replace(result, reference_region=absent), "CONFIRMED_ABSENT.*reference entries")


@pytest.mark.parametrize("remaining", ["group", "occurrence", "reference"])
def test_failed_extraction_rejects_remaining_recognised_objects(remaining):
    result = fixture()
    region = ReferenceRegion(ReferenceRegionStatus.AMBIGUOUS)
    group = replace(result.citation_groups[0], source_spans=(), citation_occurrence_ids=())
    occurrence = replace(result.citation_occurrences[0], source_spans=())
    entry = replace(result.reference_entries[0], source_spans=())
    if remaining == "group":
        updated = replace(result, text_blocks=(), reference_region=region,
                          extraction_status=ExtractionStatus.FAILED,
                          citation_groups=(group,), citation_occurrences=(), reference_entries=())
    elif remaining == "occurrence":
        group = replace(group, detection_status=CitationDetectionStatus.AMBIGUOUS,
                        citation_occurrence_ids=("c1",))
        updated = replace(result, text_blocks=(), reference_region=region,
                          extraction_status=ExtractionStatus.FAILED,
                          citation_groups=(group,), citation_occurrences=(occurrence,),
                          reference_entries=())
    else:
        updated = replace(result, text_blocks=(), reference_region=region,
                          extraction_status=ExtractionStatus.FAILED,
                          citation_groups=(), citation_occurrences=(), reference_entries=(entry,))
    rejects(updated, "FAILED extraction")


@pytest.mark.parametrize("object_name", ["reference", "group", "occurrence", "parsed_reference"])
def test_citation_and_reference_raw_text_matches_source_spans(object_name):
    result = fixture()
    if object_name == "reference":
        entry = replace(result.reference_entries[0], raw_text="Fabricated")
        result = replace(result, reference_entries=(entry,))
    elif object_name == "group":
        group = replace(result.citation_groups[0], raw_text="Fabricated")
        result = replace(result, citation_groups=(group,))
    elif object_name == "occurrence":
        occurrence = replace(result.citation_occurrences[0], raw_text="Fabricated")
        result = replace(result, citation_occurrences=(occurrence,))
    else:
        result = attached_reference(result, replace(sourced_parsed_reference(), raw_text="Fabricated"))
    rejects(result, "raw_text.*SourceSpan")


def test_whitespace_normalisation_and_cross_block_reference_are_valid():
    result = fixture()
    block2 = second_block(result)
    entry = replace(result.reference_entries[0], raw_text="Café\n  2020",
                    analysis_text="Café 2020",
                    source_spans=(SourceSpan("b1", 0, 4), SourceSpan("b2", 0, 4)))
    updated = replace(result, text_blocks=(result.text_blocks[0], block2), reference_entries=(entry,))
    validate_parsing_result(updated)


def test_cross_block_word_reconstruction_without_inserted_space_is_valid():
    result = fixture()
    block2 = second_block(result, "tail")
    entry = replace(result.reference_entries[0], raw_text="Cafétail",
                    analysis_text="Cafétail",
                    source_spans=(SourceSpan("b1", 0, 4), SourceSpan("b2", 0, 4)))
    validate_parsing_result(replace(result, text_blocks=(result.text_blocks[0], block2),
                                    reference_entries=(entry,)))


def test_unicode_nfc_normalisation_keeps_valid_offset_provenance():
    result = fixture()
    block = replace(result.text_blocks[0], raw_text="Cafe\u0301", analysis_text="Café",
                    offset_map=OffsetMap((
                        CharacterOrigin((SourceSpan("b1", 0, 1),)),
                        CharacterOrigin((SourceSpan("b1", 1, 2),)),
                        CharacterOrigin((SourceSpan("b1", 2, 3),)),
                        CharacterOrigin((SourceSpan("b1", 3, 5),)),
                    )))
    validate_extraction_result(DocumentExtractionResult(result.document, ExtractionStatus.SUCCESS,
                                                        (block,), ()))


def test_recognised_citation_occurrence_requires_source_spans():
    result = fixture()
    occurrence = replace(result.citation_occurrences[0], source_spans=())
    rejects(replace(result, citation_occurrences=(occurrence,)), "RECOGNISED.*source evidence")


def test_recognised_citation_occurrence_rejects_whitespace_only_source():
    result = fixture()
    occurrence = replace(result.citation_occurrences[0], raw_text="  ",
                         source_spans=(SourceSpan("b1", 4, 6),))
    rejects(replace(result, citation_occurrences=(occurrence,)), "RECOGNISED.*source evidence")


def test_text_block_offset_map_rejects_wrong_character():
    result = fixture()
    block = result.text_blocks[0]
    origins = list(block.offset_map.origins)
    origins[0] = CharacterOrigin((SourceSpan("b1", 1, 2),))
    wrong = replace(block, offset_map=OffsetMap(tuple(origins)))
    rejects(replace(result, text_blocks=(wrong,)), "OffsetMap.*source text")


def test_text_block_offset_map_rejects_cross_block_origin():
    result = fixture()
    block2 = second_block(result, "C")
    block = result.text_blocks[0]
    origins = list(block.offset_map.origins)
    origins[0] = CharacterOrigin((SourceSpan("b2", 0, 1),))
    wrong = replace(block, offset_map=OffsetMap(tuple(origins)))
    rejects(replace(result, text_blocks=(wrong, block2)), "TextBlock.*own block")


def test_present_parsed_field_requires_source_evidence():
    result = fixture()
    missing = replace(sourced_parsed_reference(), work_title=ParsedField("Café", "Café", FieldStatus.PRESENT))
    rejects(attached_reference(result, missing), "ParsedField.*source evidence")


def test_present_parsed_field_rejects_unrelated_source_text():
    result = fixture()
    field = ParsedField("Café", "Fabricated", FieldStatus.PRESENT,
                        (SourceSpan("b1", 0, 4),))
    rejects(attached_reference(result, replace(sourced_parsed_reference(), work_title=field)),
            "ParsedField.raw_text.*SourceSpan")


def test_present_parsed_field_rejects_whitespace_only_source():
    result = fixture()
    field = ParsedField("Café", "  ", FieldStatus.PRESENT,
                        (SourceSpan("b1", 4, 6),))
    rejects(attached_reference(result, replace(sourced_parsed_reference(), work_title=field)),
            "ParsedField.*source evidence")


def test_unresolved_source_type_cannot_be_supported():
    result = fixture()
    parsed = replace(sourced_parsed_reference(), source_type=SourceType.UNRESOLVED,
                     source_type_status=SourceTypeStatus.SUPPORTED)
    rejects(attached_reference(result, parsed), "SourceType.*SourceTypeStatus")


def test_uncertain_source_type_candidate_is_valid():
    result = fixture()
    parsed = replace(sourced_parsed_reference(), source_type_status=SourceTypeStatus.UNCERTAIN)
    validate_parsing_result(attached_reference(result, parsed))


def test_failed_extraction_rejects_ambiguous_citation_hypothesis():
    result = fixture()
    group = replace(result.citation_groups[0], detection_status=CitationDetectionStatus.AMBIGUOUS,
                    source_spans=(), citation_occurrence_ids=())
    updated = replace(result, extraction_status=ExtractionStatus.FAILED,
                      text_blocks=(), reference_region=ReferenceRegion(ReferenceRegionStatus.AMBIGUOUS),
                      reference_entries=(), citation_groups=(group,), citation_occurrences=())
    rejects(updated, "FAILED extraction.*citation objects")


def test_found_reference_region_requires_meaningful_evidence():
    result = fixture()
    empty = ReferenceRegion(ReferenceRegionStatus.FOUND, heading_text="   ", evidence=("",))
    rejects(replace(result, reference_region=empty), "FOUND.*evidence")


def test_found_region_rejects_whitespace_only_source_location():
    result = fixture()
    region = ReferenceRegion(ReferenceRegionStatus.FOUND,
                             source_spans=(SourceSpan("b1", 4, 6),))
    rejects(replace(result, reference_region=region), "FOUND.*evidence")


def test_confirmed_absence_rejects_blank_evidence():
    result = fixture()
    region = ReferenceRegion(ReferenceRegionStatus.CONFIRMED_ABSENT,
                             evidence=("",))
    rejects(replace(result, reference_entries=(), reference_region=region),
            "CONFIRMED_ABSENT.*evidence")


def test_found_reference_region_can_be_supported_by_evidence_only():
    result = fixture()
    region = ReferenceRegion(ReferenceRegionStatus.FOUND, evidence=("reference list boundary reviewed",))
    validate_parsing_result(replace(result, reference_region=region))


def test_found_reference_region_can_be_supported_by_source_location_only():
    result = fixture()
    region = ReferenceRegion(ReferenceRegionStatus.FOUND,
                             source_spans=(SourceSpan("b1", 0, 4),))
    validate_parsing_result(replace(result, reference_region=region))
