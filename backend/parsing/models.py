"""Define shared Schema 1.0 extraction, reference and citation models. / 定义提取、文献与引用共用的数据结构。

Models retain states and source evidence; separate modules make decisions.
/ 对象保留状态和原文证据，具体判断由独立模块完成。
"""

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
    """Store raw text, normalised analysis text and a local OffsetMap. / 保存原文、标准化分析文字及本 block 的 OffsetMap。"""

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
    """Store one bibliographic value with status and source evidence. / 保存一个带状态及原文证据的书目字段。"""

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
    """Store one segmented reference with raw text and SourceSpans. / 保存一条已分割文献的原文及来源位置。"""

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
    """Represent one cited work or IEEE number in a CitationGroup. / 表示一个引用组合中的单项作品或 IEEE 编号。"""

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
    """Carry validated Schema 1.0 data into later checks. / 将已验证的 Schema 1.0 结果传给后续检查。"""

    schema_version: str
    document: DocumentInfo
    extraction_status: ExtractionStatus
    text_blocks: tuple[TextBlock, ...]
    reference_region: ReferenceRegion
    reference_entries: tuple[ReferenceEntry, ...]
    citation_groups: tuple[CitationGroup, ...]
    citation_occurrences: tuple[CitationOccurrence, ...]
    diagnostics: tuple[Diagnostic, ...]
