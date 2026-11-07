"""定义提取、ReferenceEntry 和 CitationOccurrence 共用的 Schema 1.0 数据结构。

状态与证据保存在对象中；实际判断由独立模块执行，以便后续阶段沿用同一原文位置。"""

from dataclasses import dataclass

from .enums import (CitationDetectionStatus, CitationStyle, DiagnosticSeverity,
                    DocumentFormat, ExtractionStatus, FieldStatus,
                    ReferenceParseStatus, ReferenceRegionStatus,
                    SegmentationStatus, SourceType, SourceTypeStatus)
from .locations import SourceLocation, SourceSpan
from .offsets import OffsetMap


@dataclass(frozen=True)
class DocumentInfo:
    document_id: str
    filename: str
    file_type: DocumentFormat
    citation_style: CitationStyle
    page_count: int | None


@dataclass(frozen=True)
class TextBlock:
    """Extracted raw text, normalised analysis text and its local OffsetMap."""

    block_id: str
    order_index: int
    block_type: str
    raw_text: str
    analysis_text: str
    source_location: SourceLocation
    offset_map: OffsetMap
    quality_flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Diagnostic:
    diagnostic_id: str
    module: str
    severity: DiagnosticSeverity
    code: str
    message: str
    related_object_id: str | None = None


@dataclass(frozen=True)
class ReferenceRegion:
    status: ReferenceRegionStatus
    heading_text: str | None = None
    heading_block_id: str | None = None
    source_spans: tuple[SourceSpan, ...] = ()
    evidence: tuple[str, ...] = ()
    diagnostic_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ParsedField:
    """One bibliographic value with status and original source evidence."""

    value: str | None
    raw_value: str | None
    field_status: FieldStatus
    source_spans: tuple[SourceSpan, ...] = ()
    extraction_method: str | None = None


@dataclass(frozen=True)
class ParsedReference:
    reference_id: str
    citation_style: CitationStyle
    reference_number: int | None
    raw_text: str
    analysis_text: str
    source_type: SourceType
    source_type_status: SourceTypeStatus
    authors: tuple[ParsedField, ...]
    publication_date: ParsedField | None
    publication_year: ParsedField | None
    year_suffix: ParsedField | None
    work_title: ParsedField | None
    journal_title: ParsedField | None
    volume: ParsedField | None
    issue: ParsedField | None
    page_range: ParsedField | None
    article_number: ParsedField | None
    doi: ParsedField | None
    url: ParsedField | None
    field_evidence: dict[str, str]
    parse_status: ReferenceParseStatus
    diagnostic_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReferenceEntry:
    """One segmented reference; raw_text and SourceSpans retain its source."""

    reference_id: str
    entry_index: int
    citation_style: CitationStyle
    reference_number: int | None
    raw_text: str
    analysis_text: str
    source_spans: tuple[SourceSpan, ...]
    segmentation_status: SegmentationStatus
    evidence: tuple[str, ...] = ()
    parsed_reference: ParsedReference | None = None
    diagnostic_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class CitationGroup:
    citation_group_id: str
    citation_style: CitationStyle
    raw_text: str
    source_spans: tuple[SourceSpan, ...]
    group_type: str
    citation_occurrence_ids: tuple[str, ...]
    detection_status: CitationDetectionStatus
    diagnostic_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class CitationOccurrence:
    """One cited work or IEEE number within a parent CitationGroup."""

    citation_id: str
    citation_group_id: str
    citation_style: CitationStyle
    citation_form: str
    raw_text: str
    author_expression: str | None
    parsed_authors: tuple[str, ...]
    publication_year: str | None
    year_suffix: str | None
    reference_number: int | None
    source_locator: str | None
    citation_subtype: str | None
    source_spans: tuple[SourceSpan, ...]
    detection_status: CitationDetectionStatus
    diagnostic_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class DocumentExtractionResult:
    document: DocumentInfo
    extraction_status: ExtractionStatus
    text_blocks: tuple[TextBlock, ...]
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class ParsingResult:
    """Validated Schema 1.0 output before matching and consistency checks."""

    schema_version: str
    document: DocumentInfo
    extraction_status: ExtractionStatus
    text_blocks: tuple[TextBlock, ...]
    reference_region: ReferenceRegion
    reference_entries: tuple[ReferenceEntry, ...]
    citation_groups: tuple[CitationGroup, ...]
    citation_occurrences: tuple[CitationOccurrence, ...]
    diagnostics: tuple[Diagnostic, ...]
