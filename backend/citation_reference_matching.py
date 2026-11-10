"""Match CitationOccurrences to ReferenceEntries conservatively. / 保守地匹配文内引用与参考文献。

Each occurrence has a decision; uncertain boundaries, dates or context retain
candidates and SourceSpans rather than a confirmed match. / 每个引用都有决策；证据不足时保留候选与来源，不确认匹配。
"""

from dataclasses import dataclass
from enum import Enum
import re
import unicodedata

from .parsing.enums import (CitationDetectionStatus, CitationStyle, FieldStatus,
                            ReferenceRegionStatus, SegmentationStatus)
from .parsing.locations import SourceSpan
from .parsing.models import CitationOccurrence, ParsingResult, ReferenceEntry
from .parsing.validation import validate_parsing_result


class MatchStatus(str, Enum):
    DIRECT = "DIRECT"
    PROBABLE = "PROBABLE"
    AMBIGUOUS = "AMBIGUOUS"
    UNMATCHED = "UNMATCHED"
    UNRESOLVED = "UNRESOLVED"


@dataclass(frozen=True)
class MatchCandidate:
    """Retain a possible reference with entry and field source evidence. / 保留候选文献条目及字段级原文证据。"""

    reference_id: str
    source_spans: tuple[SourceSpan, ...]
    evidence_source_spans: tuple[SourceSpan, ...]
    reason: str
    segmentation_status: SegmentationStatus
    reference_date: tuple[str, str] | None


@dataclass(frozen=True)
class MatchDecision:
    """Store one citation occurrence decision and its candidates. / 保存一项文内引用的匹配状态与候选项。"""

    citation_id: str
    citation_group_id: str
    citation_source_spans: tuple[SourceSpan, ...]
    status: MatchStatus
    candidates: tuple[MatchCandidate, ...]
    reason: str
    citation_date: tuple[str, str] | None


@dataclass(frozen=True)
class MatchingResult:
    document_id: str
    input_schema_version: str
    decisions: tuple[MatchDecision, ...]


_PARTICLES = {"al", "bin", "da", "de", "del", "dos", "du", "la", "van", "von"}
_NUMBERED_SECTION = re.compile(
    r"\b(?:section|sec\.?|chapter|appendix|figure|fig\.?|table|equation|eq\.?)"
    r"\s+\d+[a-z]?\s*$", re.I)
_UNDATED = re.compile(r"n\.d\.", re.I)


def _normalise(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().replace("’", "'")
    return " ".join(value.strip(" .").split())


def _fold(value: str) -> str:
    return "".join(character for character in unicodedata.normalize("NFKD", _normalise(value))
                   if not unicodedata.combining(character))


def _citation_date(occurrence: CitationOccurrence):
    suffix = (occurrence.year_suffix or "").casefold()
    if occurrence.publication_year is not None:
        return occurrence.publication_year, suffix
    if _UNDATED.search(occurrence.raw_text):
        return "n.d.", suffix
    return None


def _reference_date(entry: ReferenceEntry):
    parsed = entry.parsed_reference
    if parsed is None:
        return None
    suffix = (parsed.year_suffix.value or "").casefold() if parsed.year_suffix else ""
    year = parsed.publication_year
    if year and year.field_status is FieldStatus.PRESENT:
        return year.value, suffix
    date = parsed.publication_date
    if date and date.field_status is FieldStatus.PRESENT and _UNDATED.match(date.value or ""):
        return "n.d.", suffix
    return None


def _reference_authors(entry: ReferenceEntry):
    parsed = entry.parsed_reference
    if parsed is None or not parsed.authors:
        return None
    if any(field.field_status is not FieldStatus.PRESENT or not field.value
           for field in parsed.authors):
        return None
    return tuple(field.value.split(",", 1)[0].strip() for field in parsed.authors)


def _et_al(occurrence: CitationOccurrence) -> bool:
    return bool(re.search(r"\bet\s+al\.", occurrence.author_expression or "", re.I))


def _direct_authors(occurrence: CitationOccurrence, entry: ReferenceEntry) -> bool:
    """Require source-backed author agreement for APA DIRECT matching, including et al. / APA 直接匹配要求有来源支持的作者一致，并处理 et al.。"""

    authors = _reference_authors(entry)
    cited = occurrence.parsed_authors
    if not authors or not cited:
        return False
    if _et_al(occurrence):
        return len(cited) == 1 and len(authors) >= 3 and _normalise(cited[0]) == _normalise(authors[0])
    return tuple(map(_normalise, cited)) == tuple(map(_normalise, authors))


def _organisation_acronym(entry: ReferenceEntry) -> str | None:
    parsed = entry.parsed_reference
    if parsed is None or len(parsed.authors) != 1:
        return None
    author = parsed.authors[0].value or ""
    if "," in author:
        return None
    words = re.findall(r"[^\W\d_]+", author, re.UNICODE)
    return "".join(word[0] for word in words).casefold() if len(words) >= 2 else None


def _progressive_reason(occurrence: CitationOccurrence, entry: ReferenceEntry) -> str | None:
    """Allow PROBABLE only for supported accent, surname-particle or organisation-abbreviation differences. / 仅对有证据的重音、姓氏前缀或机构缩写差异给出可能匹配。"""

    authors = _reference_authors(entry)
    cited = occurrence.parsed_authors
    if not authors or not cited:
        return None
    if _et_al(occurrence):
        if len(cited) == 1 and len(authors) >= 3 and _fold(cited[0]) == _fold(authors[0]):
            return "accent_folded_first_author_and_date"
        return None
    if len(cited) == len(authors) and tuple(map(_fold, cited)) == tuple(map(_fold, authors)):
        return "accent_folded_authors_and_date"
    if len(cited) == len(authors) == 1:
        words = authors[0].split()
        if words and words[0].casefold() in _PARTICLES and _normalise(cited[0]) == _normalise(" ".join(words[1:])):
            return "recognised_particle_omission_and_date"
        acronym = _organisation_acronym(entry)
        if acronym and _normalise(cited[0]) == acronym:
            return "organisation_initialism_and_date"
    return None


def _candidate(entry: ReferenceEntry, reason: str) -> MatchCandidate:
    parsed = entry.parsed_reference
    evidence = ()
    if parsed is not None:
        for field in (*parsed.authors, parsed.publication_year,
                      parsed.publication_date, parsed.year_suffix):
            if field is not None and field.field_status is FieldStatus.PRESENT:
                evidence += field.source_spans
    return MatchCandidate(entry.reference_id, entry.source_spans,
                          evidence or entry.source_spans, reason,
                          entry.segmentation_status, _reference_date(entry))


def _decision(occurrence: CitationOccurrence, status: MatchStatus,
              entries: tuple[ReferenceEntry, ...], reason: str) -> MatchDecision:
    return MatchDecision(occurrence.citation_id, occurrence.citation_group_id,
                         occurrence.source_spans, status,
                         tuple(_candidate(entry, reason) for entry in entries),
                         reason, _citation_date(occurrence))


def _uncertain_context(occurrence: CitationOccurrence, blocks: dict) -> bool:
    if not occurrence.source_spans:
        return False
    span = occurrence.source_spans[0]
    prefix = blocks[span.block_id].raw_text[:span.start_offset]
    return _NUMBERED_SECTION.search(prefix) is not None


def _match_ieee(occurrence: CitationOccurrence, result: ParsingResult) -> MatchDecision:
    """Confirm IEEE number matching only when the reference boundary is reliable. / 仅文献条目边界可靠时确认 IEEE 编号匹配。"""

    number = occurrence.reference_number
    if number is None:
        return _decision(occurrence, MatchStatus.UNRESOLVED, (), "citation_number_unavailable")
    candidates = tuple(entry for entry in result.reference_entries if entry.reference_number == number)
    if len(candidates) > 1:
        return _decision(occurrence, MatchStatus.AMBIGUOUS, candidates, "number_reused_by_multiple_entries")
    if candidates:
        if candidates[0].segmentation_status is SegmentationStatus.AMBIGUOUS:
            return _decision(occurrence, MatchStatus.UNRESOLVED, candidates,
                             "numbered_entry_boundary_uncertain")
        return _decision(occurrence, MatchStatus.DIRECT, candidates, "exact_reference_number")
    if any(entry.reference_number is None or entry.segmentation_status is SegmentationStatus.AMBIGUOUS
           for entry in result.reference_entries):
        return _decision(occurrence, MatchStatus.UNRESOLVED, (), "numbered_entries_incomplete")
    return _decision(occurrence, MatchStatus.UNMATCHED, (), "number_not_in_reference_entries")


def _match_apa(occurrence: CitationOccurrence, result: ParsingResult) -> MatchDecision:
    """Try APA direct author/date agreement before limited Progressive Matching. / 先检查 APA 作者日期直接一致，再尝试有限的渐进匹配。"""

    date = _citation_date(occurrence)
    if date is None or not occurrence.parsed_authors:
        return _decision(occurrence, MatchStatus.UNRESOLVED, (), "citation_author_or_date_unavailable")
    direct = tuple(entry for entry in result.reference_entries
                   if _reference_date(entry) == date and _direct_authors(occurrence, entry))
    if len(direct) > 1:
        return _decision(occurrence, MatchStatus.AMBIGUOUS, direct, "multiple_exact_author_date_entries")
    if direct:
        if direct[0].segmentation_status is SegmentationStatus.AMBIGUOUS:
            return _decision(occurrence, MatchStatus.UNRESOLVED, direct,
                             "exact_key_reference_entry_boundary_uncertain")
        return _decision(occurrence, MatchStatus.DIRECT, direct, "exact_authors_date_suffix")
    progressive = tuple((entry, reason) for entry in result.reference_entries
                        if _reference_date(entry) == date
                        if (reason := _progressive_reason(occurrence, entry)) is not None)
    if len(progressive) > 1:
        return _decision(occurrence, MatchStatus.AMBIGUOUS,
                         tuple(entry for entry, _ in progressive),
                         "multiple_structured_progressive_candidates")
    if progressive:
        entry, reason = progressive[0]
        if entry.segmentation_status is SegmentationStatus.AMBIGUOUS:
            return _decision(occurrence, MatchStatus.UNRESOLVED, (entry,),
                             f"{reason};reference_entry_boundary_uncertain")
        return _decision(occurrence, MatchStatus.PROBABLE, (entry,), reason)
    if not date[1]:
        suffix_candidates = tuple(entry for entry in result.reference_entries
                                  if (reference_date := _reference_date(entry)) is not None
                                  and reference_date[0] == date[0] and reference_date[1]
                                  and _direct_authors(occurrence, entry))
        if len(suffix_candidates) > 1:
            return _decision(occurrence, MatchStatus.AMBIGUOUS, suffix_candidates,
                             "citation_suffix_missing_multiple_entries")
        if suffix_candidates:
            return _decision(occurrence, MatchStatus.UNRESOLVED, suffix_candidates,
                             "citation_suffix_missing")
    year_conflicts = tuple(entry for entry in result.reference_entries
                           # Strong author evidence may retain a year-conflicting candidate. / 作者证据充分时仍可保留年份冲突的候选文献。
                           # A year conflict cannot establish a DIRECT or PROBABLE match. / 年份冲突不能确认直接或可能匹配。
                           if (reference_date := _reference_date(entry)) is not None
                           and date[0].isdigit() and reference_date[0].isdigit()
                           and reference_date[0] != date[0]
                           and (_direct_authors(occurrence, entry)
                                or _progressive_reason(occurrence, entry) is not None))
    if year_conflicts:
        return _decision(occurrence, MatchStatus.UNRESOLVED, year_conflicts,
                         "author_match_publication_year_conflict")
    if any(_reference_authors(entry) is None or _reference_date(entry) is None
           or entry.segmentation_status is SegmentationStatus.AMBIGUOUS
           for entry in result.reference_entries):
        return _decision(occurrence, MatchStatus.UNRESOLVED, (),
                         "reference_metadata_or_boundary_incomplete")
    return _decision(occurrence, MatchStatus.UNMATCHED, (), "no_supported_author_date_candidate")


def match_citations(result: ParsingResult) -> MatchingResult:
    """Return a source-backed MatchDecision per occurrence without changing Schema 1.0. / 为每项引用返回带原文证据的决策，不修改 Schema 1.0。"""
    validate_parsing_result(result)
    groups = {group.citation_group_id: group for group in result.citation_groups}
    blocks = {block.block_id: block for block in result.text_blocks}
    decisions = []
    for occurrence in result.citation_occurrences:
        group = groups[occurrence.citation_group_id]
        if (occurrence.detection_status is not CitationDetectionStatus.RECOGNISED
                or group.detection_status is not CitationDetectionStatus.RECOGNISED):
            decision = _decision(occurrence, MatchStatus.UNRESOLVED, (),
                                 "citation_detection_uncertain")
        elif (result.document.citation_style is CitationStyle.IEEE
              and _uncertain_context(occurrence, blocks)):
            decision = _decision(occurrence, MatchStatus.UNRESOLVED, (),
                                 "numbered_section_or_figure_context")
        elif result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS:
            decision = _decision(occurrence, MatchStatus.UNRESOLVED, (),
                                 "reference_region_ambiguous")
        elif result.document.citation_style is CitationStyle.IEEE:
            decision = _match_ieee(occurrence, result)
        else:
            decision = _match_apa(occurrence, result)
        decisions.append(decision)
    return MatchingResult(result.document.document_id, result.schema_version, tuple(decisions))
