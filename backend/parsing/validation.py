"""Validate Schema 1.0 objects and original-text provenance. / 验证 Schema 1.0 对象及原文来源。

Checks include states, IDs, raw offsets, OffsetMaps and SourceSpan containment
between related objects. / 检查状态、ID、原文范围、OffsetMap 及相关对象之间的来源包含关系。
"""

from dataclasses import fields, is_dataclass
from enum import Enum
from functools import cache
from math import isfinite
import re
from types import UnionType
from typing import Union, get_args, get_origin, get_type_hints
import unicodedata

from .enums import (CitationDetectionStatus, DocumentFormat, ExtractionStatus,
                    FieldStatus, ReferenceRegionStatus, SegmentationStatus,
                    SourceType, SourceTypeStatus)
from .locations import BoundingBox, SourceLocation, SourceSpan
from .models import DocumentExtractionResult, DocumentInfo, ParsedField, ParsingResult
from .offsets import LogicalTextWindow, OffsetMap


class ContractValidationError(ValueError):
    """Signal a violated Parsing Schema 1.0 invariant. / 表示违反 Parsing Schema 1.0 的约束。"""


@cache
def _dataclass_hints(model_type):
    """Cache type hints for each schema class rather than resolving them per character. / 缓存每个 Schema Class 的类型提示，避免逐字符重复解析。"""
    return get_type_hints(model_type)


@cache
def _field_types(model_type):
    """Cache dataclass fields across repeated validations. / 重复验证时复用 Schema Class 的 dataclass 字段资料。"""
    hints = _dataclass_hints(model_type)
    return tuple((field.name, hints[field.name]) for field in fields(model_type))


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractValidationError(message)


def _type_check(value, expected, path: str) -> None:
    """Reject invalid Python objects and malformed JSON inputs. / 拒绝无效的 Python 对象与 JSON 输入。"""
    # Handle common primitive types first to avoid repeated typing introspection per OffsetMap character. / 先处理常见基本类型，避免对 OffsetMap 每个字符反复解析 typing。
    if expected is int:
        _require(type(value) is int, f"{path}: expected int")
        return
    if expected is float:
        _require(type(value) in (float, int), f"{path}: expected number")
        return
    if expected is str or expected is bool or expected is bytes:
        _require(type(value) is expected, f"{path}: expected {expected.__name__}")
        return
    origin = get_origin(expected)
    args = get_args(expected)
    if origin in (UnionType, Union):
        if value is None and type(None) in args:
            return
        alternatives = [item for item in args if item is not type(None)]
        if len(alternatives) == 1:
            _type_check(value, alternatives[0], path)
        elif not any(_matches(value, item) for item in alternatives):
            raise ContractValidationError(f"{path}: expected {expected}, got {type(value).__name__}")
    elif origin is tuple:
        _require(isinstance(value, tuple), f"{path}: expected tuple")
        for index, item in enumerate(value):
            _type_check(item, args[0], f"{path}[{index}]")
    elif origin is dict:
        _require(isinstance(value, dict), f"{path}: expected dict")
        for key, item in value.items():
            _type_check(key, args[0], f"{path}.key")
            _type_check(item, args[1], f"{path}[{key!r}]")
    elif isinstance(expected, type) and issubclass(expected, Enum):
        _require(isinstance(value, expected), f"{path}: invalid {expected.__name__}")
    elif isinstance(expected, type) and is_dataclass(expected):
        _require(isinstance(value, expected), f"{path}: expected {expected.__name__}")
        for name, field_type in _field_types(expected):
            _type_check(getattr(value, name), field_type, f"{path}.{name}")
    else:
        _require(type(value) is expected, f"{path}: expected {expected.__name__}")


def _matches(value, expected) -> bool:
    try:
        _type_check(value, expected, "value")
        return True
    except ContractValidationError:
        return False


def _unique(items, attr: str) -> dict:
    result = {}
    for item in items:
        key = getattr(item, attr)
        _require(bool(key and key.strip()), f"{attr}: must be nonempty")
        _require(key not in result, f"{attr}: duplicate {key!r}")
        result[key] = item
    return result


def _span(span: SourceSpan, blocks: dict) -> None:
    _require(bool(span.block_id), "SourceSpan.block_id: empty")
    _require(span.block_id in blocks, f"SourceSpan: unknown block {span.block_id!r}")
    _require(span.start_offset >= 0, "SourceSpan.start_offset: negative")
    _require(span.end_offset > span.start_offset, "SourceSpan: range must be nonempty and end-exclusive")
    _require(span.end_offset <= len(blocks[span.block_id].raw_text), "SourceSpan.end_offset: exceeds raw_text")


def _location(location: SourceLocation, document: DocumentInfo) -> None:
    _require(location.file_type is document.file_type, "SourceLocation.file_type: document mismatch")
    if location.file_type is DocumentFormat.DOCX:
        _require(bool(location.logical_path), "DOCX SourceLocation.logical_path: required")
        _require(location.paragraph_index is not None or location.table_path is not None,
                 "DOCX SourceLocation: paragraph_index or table_path required")
        _require(location.source_block_index is None and location.source_line_index is None,
                 "DOCX SourceLocation: PDF block/line fields must be null")
        _require(not location.bounding_boxes, "DOCX SourceLocation: PDF bounding boxes must be empty")
        if location.page_index is not None or location.page_number is not None:
            _require(location.pagination_reliable, "DOCX SourceLocation: page number requires reliable pagination")
    else:
        _require(location.page_index is not None and location.page_number is not None,
                 "PDF SourceLocation: physical page index and number required")
        _require(location.source_block_index is not None or location.source_line_index is not None,
                 "PDF SourceLocation: source_block_index or source_line_index required")
        _require(location.logical_path is None and location.paragraph_index is None and location.table_path is None,
                 "PDF SourceLocation: DOCX path fields must be null")
    for name in ("paragraph_index", "source_block_index", "source_line_index"):
        value = getattr(location, name)
        _require(value is None or value >= 0, f"SourceLocation.{name}: negative")
    if location.table_path is not None:
        _require(bool(location.table_path) and all(n >= 0 for n in location.table_path),
                 "SourceLocation.table_path: invalid")
    if location.page_index is not None or location.page_number is not None:
        _require(location.page_index is not None and location.page_index >= 0,
                 "SourceLocation.page_index: invalid")
        _require(location.page_number == location.page_index + 1,
                 "SourceLocation.page_number: must equal page_index + 1")
        if document.page_count is not None:
            _require(location.page_number <= document.page_count,
                     "SourceLocation.page_number: exceeds document page_count")
    for box in location.bounding_boxes:
        _require(all(isfinite(v) for v in (box.x0, box.y0, box.x1, box.y1))
                 and box.x0 < box.x1 and box.y0 < box.y1,
                 "BoundingBox: coordinates must be finite and ordered")


def _normalised_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def _origins(offset_map: OffsetMap, analysis_text: str, blocks: dict,
             label: str, own_block_id: str | None = None) -> None:
    """Check each analysis character's OffsetMap origin against source text. / 检查每个分析字符的 OffsetMap 来源能否对应原文。"""

    _require(len(offset_map.origins) == len(analysis_text), f"{label}: origin count differs from analysis_text")
    for character, origin in zip(analysis_text, offset_map.origins):
        source_text = ""
        for span in origin.source_spans:
            _span(span, blocks)
            if own_block_id is not None:
                _require(span.block_id == own_block_id, f"{label}: TextBlock origins must use its own block")
            source_text += blocks[span.block_id].raw_text[span.start_offset:span.end_offset]
        if origin.source_spans:
            matches = (source_text.isspace() if character.isspace() else
                       _normalised_text(source_text) == unicodedata.normalize("NFC", character))
            _require(matches, f"{label}: analysis character contradicts source text")


def _source_object(raw_text: str, source_spans: tuple[SourceSpan, ...],
                   blocks: dict, label: str) -> None:
    """Compare reconstructed source text while allowing valid cross-span whitespace. / 比较重建后的原文，并允许合法的跨 span 空白差异。"""
    if not source_spans:
        return
    chunks = []
    previous = None
    for span in source_spans:
        part = blocks[span.block_id].raw_text[span.start_offset:span.end_offset]
        if previous is not None and span.block_id == previous.block_id and span.start_offset == previous.end_offset:
            chunks[-1] += part
        else:
            chunks.append(part)
        previous = span
    pieces = [_normalised_text(chunk) for chunk in chunks]
    pattern = r"\s*".join(re.escape(piece) for piece in pieces if piece)
    _require(bool(re.fullmatch(pattern, _normalised_text(raw_text))),
             f"{label}.raw_text: contradicts SourceSpan source text")


def _meaningful_spans(source_spans: tuple[SourceSpan, ...], blocks: dict) -> bool:
    return any(blocks[span.block_id].raw_text[span.start_offset:span.end_offset].strip()
               for span in source_spans)


def _require_source_coverage(source_spans: tuple[SourceSpan, ...],
                             parent_spans: tuple[SourceSpan, ...], label: str) -> None:
    """Check child SourceSpan containment by block ID and raw offset. / 按 block ID 与原文 offset 检查 child 来源落在 parent 范围内。"""
    by_block = {}
    for span in parent_spans:
        by_block.setdefault(span.block_id, []).append((span.start_offset, span.end_offset))
    for ranges in by_block.values():
        ranges.sort()
    for span in source_spans:
        covered_until = span.start_offset
        for start, end in by_block.get(span.block_id, ()):
            if end <= covered_until:
                continue
            if start > covered_until:
                break
            covered_until = max(covered_until, end)
            if covered_until >= span.end_offset:
                break
        _require(covered_until >= span.end_offset,
                 f"{label}: source span lies outside parent source coverage")


def _walk_spans(value, blocks: dict) -> None:
    if isinstance(value, SourceSpan):
        _span(value, blocks)
    elif is_dataclass(value):
        for field in fields(value):
            _walk_spans(getattr(value, field.name), blocks)
    elif isinstance(value, (tuple, list)):
        for item in value:
            _walk_spans(item, blocks)


def _walk_fields(value, blocks: dict) -> None:
    if isinstance(value, ParsedField):
        if value.field_status in (FieldStatus.ABSENT, FieldStatus.NOT_APPLICABLE, FieldStatus.UNRESOLVED):
            _require(value.value is None, "ParsedField: non-present field must have null value")
        else:
            _require(bool(value.value.strip()), "ParsedField: PRESENT needs a value")
            _require(_meaningful_spans(value.source_spans, blocks),
                     "ParsedField: PRESENT needs source evidence")
            if value.raw_value is not None:
                _source_object(value.raw_value, value.source_spans, blocks, "ParsedField")
    if is_dataclass(value):
        for field in fields(value):
            _walk_fields(getattr(value, field.name), blocks)
    elif isinstance(value, (tuple, list)):
        for item in value:
            _walk_fields(item, blocks)


def _base(document: DocumentInfo, blocks_tuple, diagnostics_tuple) -> tuple[dict, dict]:
    _require(bool(document.document_id.strip()), "DocumentInfo.document_id: empty")
    _require(bool(document.filename.strip()), "DocumentInfo.filename: empty")
    _require(document.page_count is None or document.page_count > 0, "DocumentInfo.page_count: must be positive")
    _require(document.file_type is not DocumentFormat.DOCX or document.page_count is None,
             "DocumentInfo.page_count: DOCX page count must be null")
    blocks = _unique(blocks_tuple, "block_id")
    diagnostics = _unique(diagnostics_tuple, "diagnostic_id")
    orders = [block.order_index for block in blocks_tuple]
    _require(all(index >= 0 for index in orders) and len(set(orders)) == len(orders),
             "TextBlock.order_index: must be nonnegative and unique")
    for block in blocks_tuple:
        _require(bool(block.block_type.strip()), "TextBlock.block_type: empty")
        _location(block.source_location, document)
        _origins(block.offset_map, block.analysis_text, blocks,
                 f"TextBlock {block.block_id} OffsetMap", block.block_id)
    for diag in diagnostics_tuple:
        _require(all((diag.module.strip(), diag.code.strip(), diag.message.strip())),
                 "Diagnostic: module, code, and message are required")
    return blocks, diagnostics


def validate_extraction_result(result: DocumentExtractionResult) -> None:
    _type_check(result, DocumentExtractionResult, "DocumentExtractionResult")
    blocks, _ = _base(result.document, result.text_blocks, result.diagnostics)
    _walk_spans(result, blocks)
    if result.extraction_status is ExtractionStatus.FAILED:
        _require(not result.text_blocks, "FAILED extraction cannot contain extracted blocks")


def validate_logical_text_window(window: LogicalTextWindow, blocks_tuple) -> None:
    _type_check(window, LogicalTextWindow, "LogicalTextWindow")
    _require(bool(window.window_id.strip()), "LogicalTextWindow.window_id: empty")
    blocks = _unique(blocks_tuple, "block_id")
    contributors = window.contributing_block_ids
    _require(len(contributors) == len(set(contributors)), "LogicalTextWindow: duplicate contributor")
    _require(all(block_id in blocks for block_id in contributors), "LogicalTextWindow: unknown contributor")
    _origins(OffsetMap(window.character_origins), window.analysis_text, blocks, "LogicalTextWindow")
    _require(all(span.block_id in contributors for origin in window.character_origins
                 for span in origin.source_spans), "LogicalTextWindow: origin outside contributors")


def validate_parsing_result(result: ParsingResult) -> None:
    """Reject invalid Schema 1.0 relationships before matching and checking. / 在后续匹配与检查前拒绝无效的 Schema 1.0 关系。"""

    _type_check(result, ParsingResult, "ParsingResult")
    _require(result.schema_version == "1.0", f"schema_version: unsupported {result.schema_version!r}")
    blocks, diagnostics = _base(result.document, result.text_blocks, result.diagnostics)
    groups = _unique(result.citation_groups, "citation_group_id")
    citations = _unique(result.citation_occurrences, "citation_id")
    references = _unique(result.reference_entries, "reference_id")
    all_ids = set(blocks) | set(groups) | set(citations) | set(references) | set(diagnostics) | {result.document.document_id}
    _require(len(all_ids) == sum(map(len, (blocks, groups, citations, references, diagnostics))) + 1,
             "identifiers: collision across object types")
    if result.extraction_status is ExtractionStatus.FAILED:
        _require(not blocks and result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS
                 and not references and not groups and not citations,
                 "FAILED extraction cannot retain blocks, references, or citation objects")
    _walk_spans(result, blocks)
    _walk_fields(result, blocks)
    region = result.reference_region
    _require(region.heading_block_id is None or region.heading_block_id in blocks,
             "ReferenceRegion.heading_block_id: unknown block")
    if region.status is ReferenceRegionStatus.CONFIRMED_ABSENT:
        _require(result.extraction_status is ExtractionStatus.SUCCESS
                 and any(item.strip() for item in region.evidence),
                 "CONFIRMED_ABSENT requires complete extraction and evidence")
        _require(region.heading_text is None and region.heading_block_id is None and not region.source_spans,
                 "CONFIRMED_ABSENT cannot contain a detected heading or source span")
        _require(not result.reference_entries, "CONFIRMED_ABSENT cannot retain reference entries")
    if region.status is ReferenceRegionStatus.FOUND:
        _require(bool((region.heading_text or "").strip()
                      or (region.heading_block_id and blocks[region.heading_block_id].raw_text.strip())
                      or _meaningful_spans(region.source_spans, blocks)
                      or any(item.strip() for item in region.evidence)),
                 "FOUND reference region requires heading, source location, or supporting evidence")
    for reference in result.reference_entries:
        _require(reference.citation_style is result.document.citation_style,
                 "ReferenceEntry.citation_style: document mismatch")
        _require(reference.entry_index >= 0, "ReferenceEntry.entry_index: negative")
        if reference.segmentation_status is SegmentationStatus.CONFIDENT:
            _require(_meaningful_spans(reference.source_spans, blocks),
                     "CONFIDENT ReferenceEntry requires source evidence")
        _source_object(reference.raw_text, reference.source_spans, blocks, "ReferenceEntry")
        if reference.parsed_reference is not None:
            parsed = reference.parsed_reference
            _require(parsed.reference_id == reference.reference_id and parsed.citation_style is reference.citation_style
                     and parsed.reference_number == reference.reference_number,
                     "ParsedReference: parent reference mismatch")
            _require((parsed.source_type is SourceType.UNRESOLVED)
                     == (parsed.source_type_status is SourceTypeStatus.UNRESOLVED),
                     "ParsedReference: SourceType and SourceTypeStatus are inconsistent")
            _source_object(parsed.raw_text, reference.source_spans, blocks, "ParsedReference")
            for field in fields(parsed):
                value = getattr(parsed, field.name)
                candidates = value if isinstance(value, tuple) else (value,)
                for candidate in candidates:
                    if isinstance(candidate, ParsedField) and candidate.field_status is FieldStatus.PRESENT:
                        _require_source_coverage(candidate.source_spans, reference.source_spans,
                                                 f"ParsedField.{field.name} must belong to ReferenceEntry")
    for citation in result.citation_occurrences:
        _require(citation.citation_group_id in groups,
                 f"CitationOccurrence: unknown group {citation.citation_group_id!r}")
    for group in result.citation_groups:
        _require(group.citation_style is result.document.citation_style,
                 "CitationGroup.citation_style: document mismatch")
        _require(len(group.citation_occurrence_ids) == len(set(group.citation_occurrence_ids)),
                 "CitationGroup: duplicate membership")
        if group.detection_status is CitationDetectionStatus.RECOGNISED:
            _require(bool(group.raw_text.strip()) and _meaningful_spans(group.source_spans, blocks),
                     "RECOGNISED CitationGroup requires source evidence")
        _source_object(group.raw_text, group.source_spans, blocks, "CitationGroup")
        for citation_id in group.citation_occurrence_ids:
            _require(citation_id in citations, f"CitationGroup: unknown citation {citation_id!r}")
            _require(citations[citation_id].citation_group_id == group.citation_group_id,
                     "CitationGroup: inconsistent membership")
    for citation in result.citation_occurrences:
        _require(citation.citation_id in groups[citation.citation_group_id].citation_occurrence_ids,
                 "CitationOccurrence: inconsistent group membership")
        _require(citation.citation_style is result.document.citation_style,
                 "CitationOccurrence.citation_style: document mismatch")
        if citation.detection_status is CitationDetectionStatus.RECOGNISED:
            _require(bool(citation.raw_text.strip()) and _meaningful_spans(citation.source_spans, blocks),
                     "RECOGNISED CitationOccurrence requires source evidence")
        _source_object(citation.raw_text, citation.source_spans, blocks, "CitationOccurrence")
        _require_source_coverage(citation.source_spans,
                                 groups[citation.citation_group_id].source_spans,
                                 "CitationOccurrence.source_spans must belong to CitationGroup")
    for item in (region, *result.reference_entries, *result.citation_groups,
                 *result.citation_occurrences):
        for diagnostic_id in item.diagnostic_ids:
            _require(diagnostic_id in diagnostics, f"diagnostic_ids: unknown {diagnostic_id!r}")
    for reference in result.reference_entries:
        if reference.parsed_reference is not None:
            for diagnostic_id in reference.parsed_reference.diagnostic_ids:
                _require(diagnostic_id in diagnostics, f"diagnostic_ids: unknown {diagnostic_id!r}")
    for diagnostic in result.diagnostics:
        _require(diagnostic.related_object_id is None or diagnostic.related_object_id in all_ids,
                 f"Diagnostic.related_object_id: unknown {diagnostic.related_object_id!r}")
