"""Build source-backed O1 findings from ParsingResult and MatchingResult. / 根据解析和匹配结果建立有原文依据的 O1 findings。

Repeated missing citations share one finding while retaining every occurrence
ID and SourceSpan. / 重复的缺失引用合并展示，但保留全部 ID 与 SourceSpan。
"""

from dataclasses import dataclass, replace
from enum import Enum
import re

from .citation_reference_matching import MatchDecision, MatchingResult, MatchStatus
from .parsing.enums import (CitationDetectionStatus, CitationStyle, ExtractionStatus,
                            FieldStatus, ReferenceRegionStatus, SegmentationStatus)
from .parsing.locations import SourceSpan
from .parsing.models import CitationOccurrence, ParsingResult, ReferenceEntry
from .parsing.validation import validate_parsing_result


class IssueType(str, Enum):
    MISSING_REFERENCE = "MISSING_REFERENCE"
    UNCITED_REFERENCE = "UNCITED_REFERENCE"
    DUPLICATE_REFERENCE = "DUPLICATE_REFERENCE"
    NUMBERING_CONFLICT = "NUMBERING_CONFLICT"
    CITATION_REFERENCE_UNCERTAIN = "CITATION_REFERENCE_UNCERTAIN"


class FindingState(str, Enum):
    CONFIRMED = "CONFIRMED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


@dataclass(frozen=True)
class ConsistencyFinding:
    """Keep one issue with related IDs and source locations. / 保存一项问题及其相关 ID 和原文位置。"""

    finding_id: str
    issue_type: IssueType
    state: FindingState
    citation_ids: tuple[str, ...]
    reference_ids: tuple[str, ...]
    source_spans: tuple[SourceSpan, ...]
    evidence: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class ConsistencyResult:
    """Keep findings outside Parsing Schema 1.0. / 将 findings 与 Parsing Schema 1.0 分开。"""

    document_id: str
    input_schema_version: str
    findings: tuple[ConsistencyFinding, ...]


def _normalise_text(value: str) -> str:
    return " ".join(value.casefold().split())


def _doi(entry: ReferenceEntry) -> str | None:
    """Normalise only PRESENT DOIs so missing values never prove duplication. / 只标准化实际存在的 DOI，避免以缺失值作为重复证据。"""

    parsed = entry.parsed_reference
    field = parsed.doi if parsed else None
    if field is None or field.field_status is not FieldStatus.PRESENT or not field.value:
        return None
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "",
                   field.value.strip(), flags=re.I).rstrip(".,; ").casefold()
    return value if value.startswith("10.") and "/" in value else None


def _bibliographic_key(entry: ReferenceEntry) -> tuple | None:
    """Require author, year, suffix and title evidence before comparing identity. / 比较作品身份前要求作者、年份、后缀与标题证据。"""

    parsed = entry.parsed_reference
    if parsed is None or not parsed.authors or not parsed.publication_year or not parsed.work_title:
        return None
    fields = (*parsed.authors, parsed.publication_year, parsed.work_title)
    if any(field.field_status is not FieldStatus.PRESENT or not field.value for field in fields):
        return None
    suffix = parsed.year_suffix
    if suffix and suffix.field_status not in (FieldStatus.PRESENT, FieldStatus.ABSENT):
        return None
    title = _normalise_text(parsed.work_title.value)
    if len(title) < 4:
        return None
    return (tuple(_normalise_text(field.value) for field in parsed.authors),
            parsed.publication_year.value, suffix.value.casefold() if suffix and suffix.value else "",
            title)


def _raw_key(entry: ReferenceEntry) -> str:
    text = entry.raw_text
    if entry.citation_style is CitationStyle.IEEE:
        text = re.sub(r"^\s*\[\d+\]\s*", "", text)
    return _normalise_text(text)


def _duplicate_evidence(first: ReferenceEntry, second: ReferenceEntry) -> tuple[str, ...]:
    """Find supported duplicates using DOI, complete metadata or original text. / 依据 DOI、完整资料或原文一致性寻找重复条目。"""

    first_doi, second_doi = _doi(first), _doi(second)
    if first_doi and first_doi == second_doi:
        return (f"same_doi:{first_doi}",)
    first_key, second_key = _bibliographic_key(first), _bibliographic_key(second)
    if first_key is not None and first_key == second_key:
        return ("same_authors_year_suffix_and_title",)
    if _raw_key(first) and _raw_key(first) == _raw_key(second):
        return ("same_reference_text",)
    return ()


def _missing_key(occurrence: CitationOccurrence, decision: MatchDecision) -> tuple:
    """Group repeated missing citations by IEEE number or APA author/date, retaining every ID. / 按 IEEE 编号或 APA 作者日期合并缺失引用，保留每个 ID。

    An incomplete key falls back to the occurrence ID, avoiding an unsupported
    merge. Year suffixes remain part of the APA key.
    """
    if occurrence.citation_style is CitationStyle.IEEE and occurrence.reference_number is not None:
        return ("IEEE", occurrence.reference_number)
    if occurrence.citation_style is CitationStyle.APA7 and occurrence.parsed_authors and decision.citation_date:
        return ("APA7", tuple(_normalise_text(author) for author in occurrence.parsed_authors),
                decision.citation_date)
    return ("occurrence", occurrence.citation_id)


def check_consistency(result: ParsingResult, matching: MatchingResult) -> ConsistencyResult:
    """Return findings from validated parsing and matching without mutating inputs. / 从已验证的解析和匹配结果生成 findings，不修改输入。

    Confirmed missing/uncited results require reliable extraction and region
    evidence. Repeated confirmed missing citations share one finding but keep
    every original citation ID and SourceSpan.
    """
    validate_parsing_result(result)
    if matching.document_id != result.document.document_id or matching.input_schema_version != result.schema_version:
        raise ValueError("Matching result does not belong to the parsing result")
    citations = {item.citation_id: item for item in result.citation_occurrences}
    references = {item.reference_id: item for item in result.reference_entries}
    decisions = {item.citation_id: item for item in matching.decisions}
    if (len(decisions) != len(matching.decisions) or decisions.keys() != citations.keys()
            or any(candidate.reference_id not in references for item in matching.decisions
                   for candidate in item.candidates)):
        raise ValueError("Matching decisions do not cover the existing citation objects")

    findings = []

    def add(issue_type, state, citation_ids, reference_ids, evidence, reason):
        spans = tuple(dict.fromkeys(
            span for citation_id in citation_ids for span in citations[citation_id].source_spans
        )) + tuple(dict.fromkeys(
            span for reference_id in reference_ids for span in references[reference_id].source_spans
        ))
        findings.append(ConsistencyFinding(
            f"cf{len(findings) + 1:06d}", issue_type, state, tuple(citation_ids),
            tuple(reference_ids), tuple(spans), tuple(evidence), reason))
        return len(findings) - 1

    reference_region_reliable = result.reference_region.status in (
        ReferenceRegionStatus.FOUND, ReferenceRegionStatus.CONFIRMED_ABSENT)
    complete = result.extraction_status is ExtractionStatus.SUCCESS and reference_region_reliable
    uncertain_citation = any(
        item.status in (MatchStatus.UNRESOLVED, MatchStatus.AMBIGUOUS)
        for item in matching.decisions) or any(
        group.detection_status is not CitationDetectionStatus.RECOGNISED
        for group in result.citation_groups)

    missing_indices = {}
    uncertain_indices = {}
    for occurrence in result.citation_occurrences:
        decision = decisions[occurrence.citation_id]
        if occurrence.detection_status is not CitationDetectionStatus.RECOGNISED:
            continue
        candidate_ids = tuple(dict.fromkeys(item.reference_id for item in decision.candidates))
        date_evidence = (f"citation_date:{decision.citation_date}",) if decision.citation_date else ()
        candidate_dates = tuple(f"{item.reference_id}_date:{item.reference_date}"
                                for item in decision.candidates if item.reference_date)
        if decision.status is MatchStatus.UNMATCHED and complete:
            key = _missing_key(occurrence, decision)
            if key in missing_indices:
                index = missing_indices[key]
                existing = findings[index]
                # One missing work may appear at several locations; retain every citation ID and SourceSpan. / 同一缺失来源可能出现多次；保留每个引用的 ID 和原文位置。
                findings[index] = replace(
                    existing,
                    citation_ids=existing.citation_ids + (occurrence.citation_id,),
                    source_spans=existing.source_spans + occurrence.source_spans)
            else:
                missing_indices[key] = add(
                    IssueType.MISSING_REFERENCE, FindingState.CONFIRMED,
                    (occurrence.citation_id,), (), date_evidence + (decision.reason,),
                    "reliably_extracted_citation_has_no_reference_candidate")
        elif decision.status in (MatchStatus.UNMATCHED, MatchStatus.UNRESOLVED,
                                 MatchStatus.AMBIGUOUS):
            # Group repeated author-date uncertainty but retain every citation ID and SourceSpan. / 同一作者日期的不确定引用合并展示，仍保留全部 ID 与位置。
            # Keep different candidates or reasons separate so evidence is not hidden. / 候选文献或原因不同的情况分开，避免掩盖证据。
            key = (decision.status, decision.reason, candidate_ids,
                   _missing_key(occurrence, decision))
            if key in uncertain_indices:
                index = uncertain_indices[key]
                existing = findings[index]
                findings[index] = replace(
                    existing,
                    citation_ids=existing.citation_ids + (occurrence.citation_id,),
                    source_spans=existing.source_spans + occurrence.source_spans)
            else:
                uncertain_indices[key] = add(
                    IssueType.CITATION_REFERENCE_UNCERTAIN, FindingState.REVIEW_REQUIRED,
                    (occurrence.citation_id,), candidate_ids,
                    date_evidence + candidate_dates + (decision.reason,),
                    "citation_reference_link_requires_review")

    linked = {candidate.reference_id for decision in matching.decisions
              if decision.status in (MatchStatus.DIRECT, MatchStatus.PROBABLE)
              for candidate in decision.candidates}
    possible_links = {candidate.reference_id for decision in matching.decisions
                      if decision.status in (MatchStatus.AMBIGUOUS, MatchStatus.UNRESOLVED)
                      for candidate in decision.candidates}
    duplicate_pairs = []
    duplicate_ids = set()
    entries = result.reference_entries
    for index, first in enumerate(entries):
        for second in entries[index + 1:]:
            evidence = _duplicate_evidence(first, second)
            number_conflict = (result.document.citation_style is CitationStyle.IEEE
                               and first.reference_number is not None
                               and first.reference_number == second.reference_number)
            if evidence or number_conflict:
                duplicate_pairs.append((first, second, evidence))
            if evidence:
                duplicate_ids.update((first.reference_id, second.reference_id))
    for entry in result.reference_entries:
        # An uncertain citation already names its candidate references; do not duplicate it as uncited. / 不确定引用已有候选文献，不再重复标成未引用。
        if entry.reference_id in linked or entry.reference_id in possible_links:
            continue
        state = (FindingState.CONFIRMED if complete and not uncertain_citation
                 and entry.segmentation_status is SegmentationStatus.CONFIDENT
                 and entry.reference_id not in duplicate_ids
                 else FindingState.REVIEW_REQUIRED)
        add(IssueType.UNCITED_REFERENCE, state, (), (entry.reference_id,),
            ("no_reliable_citation_link",),
            "reference_has_no_reliable_citation_link")

    for first, second, evidence in duplicate_pairs:
        if evidence:
            state = (FindingState.CONFIRMED if first.segmentation_status is SegmentationStatus.CONFIDENT
                     and second.segmentation_status is SegmentationStatus.CONFIDENT
                     else FindingState.REVIEW_REQUIRED)
            add(IssueType.DUPLICATE_REFERENCE, state, (),
                (first.reference_id, second.reference_id), evidence,
                "repeated_doi_or_bibliographic_identity" if evidence[0].startswith("same_doi")
                else "repeated_bibliographic_identity")
        else:
            add(IssueType.NUMBERING_CONFLICT, FindingState.REVIEW_REQUIRED, (),
                (first.reference_id, second.reference_id),
                (f"reference_number:{first.reference_number}",),
                "same_ieee_number_for_different_entries")

    return ConsistencyResult(result.document.document_id, result.schema_version, tuple(findings))
