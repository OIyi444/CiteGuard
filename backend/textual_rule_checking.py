"""Check selected textual rules for recognised citations and journal references. / 检查已识别引用和期刊文献的选定文字规则。

Step 7 does not redetect citations or alter Schema 1.0. / Step 7 不重新识别引用，也不修改 Schema 1.0。
Unreliable SourceSpans or entry boundaries remain uncertain. / 原文位置或条目边界不可靠时保留不确定性。
"""

from dataclasses import dataclass
from enum import Enum
import re

from .citation_reference_matching import MatchStatus, MatchingResult
from .parsing.enums import (CitationDetectionStatus, CitationStyle, ExtractionStatus,
                            FieldStatus, ReferenceRegionStatus, SegmentationStatus,
                            SourceType, SourceTypeStatus)
from .parsing.locations import SourceSpan
from .parsing.models import ParsingResult
from .parsing.validation import validate_parsing_result


class RuleFindingState(str, Enum):
    """Separate reliable local evidence from cases needing manual review. / 区分有可靠证据的 CONFIRMED 与需人工确认的 REVIEW_REQUIRED。"""

    CONFIRMED = "CONFIRMED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


@dataclass(frozen=True, slots=True)
class TextualRuleFinding:
    """Store one rule issue and all related occurrence IDs in its group. / 保存一项规则问题及组合内全部相关引用 ID。"""

    finding_id: str
    rule_id: str
    citation_style: CitationStyle
    issue_type: str
    state: RuleFindingState
    citation_ids: tuple[str, ...]
    reference_ids: tuple[str, ...]
    source_spans: tuple[SourceSpan, ...]
    raw_text: str
    reason: str


@dataclass(frozen=True, slots=True)
class TextualRuleResult:
    """Keep Step 7 results separate from Parsing Schema 1.0. / 将 Step 7 结果与 Parsing Schema 1.0 分开。"""

    document_id: str
    input_schema_version: str
    findings: tuple[TextualRuleFinding, ...]


_UNRELIABLE_FLAGS = {"READING_ORDER_UNCERTAIN", "OVERLAPPING_TEXT",
                     "UNRELIABLE_UNICODE", "UNSUPPORTED_INLINE_CONTENT"}
def _source_is_safe(spans: tuple[SourceSpan, ...], blocks: dict) -> bool:
    """Judge this finding's location; PARTIAL elsewhere does not erase safe evidence. / 只判断本项原文位置，其他页面的 PARTIAL 不抹去可靠证据。"""

    return bool(spans) and all(
        span.block_id in blocks
        and not _UNRELIABLE_FLAGS.intersection(blocks[span.block_id].quality_flags)
        and 0 <= span.start_offset < span.end_offset <= len(blocks[span.block_id].raw_text)
        for span in spans)


def check_textual_rules(result: ParsingResult, matching: MatchingResult) -> TextualRuleResult:
    """Check APA7/IEEE text rules supported by existing data structures. / 检查现有结构能够证明的 APA7/IEEE 文字规则。

    输入为经过 Step 0–5A 的 ParsingResult 与现有 MatchingResult；输出与原结果分开保存。
    每个 group/rule 只报一次，故复杂度约为 O(groups + occurrences + references)。
    """

    validate_parsing_result(result)
    if (matching.document_id != result.document.document_id
            or matching.input_schema_version != result.schema_version):
        raise ValueError("MatchingResult does not belong to this ParsingResult")
    if result.extraction_status is ExtractionStatus.FAILED:
        return TextualRuleResult(result.document.document_id, result.schema_version, ())

    blocks = {block.block_id: block for block in result.text_blocks}
    occurrences = {item.citation_id: item for item in result.citation_occurrences}
    references = {item.reference_id: item for item in result.reference_entries}
    decisions = {item.citation_id: item for item in matching.decisions}
    findings = []

    def add(rule_id, issue_type, state, citation_ids, reference_ids, spans, raw_text, reason):
        findings.append(TextualRuleFinding(
            f"trf{len(findings) + 1:06d}", rule_id, result.document.citation_style,
            issue_type, state, citation_ids, reference_ids, spans, raw_text, reason))

    for group in result.citation_groups:
        if group.detection_status is not CitationDetectionStatus.RECOGNISED:
            continue
        if not _source_is_safe(group.source_spans, blocks):
            continue
        members = [occurrences[item_id] for item_id in group.citation_occurrence_ids]
        if result.document.citation_style is CitationStyle.APA7:
            for rule_id, form, connector, reason in (
                    ("APA-CIT-01", "parenthetical", " and ",
                     "Use & between two authors in an APA parenthetical citation."),
                    ("APA-CIT-02", "narrative", "&",
                     "Use and between two authors in an APA narrative citation.")):
                affected = [item.citation_id for item in members
                            if item.citation_form == form
                            and len(item.parsed_authors) == 2
                            and item.author_expression is not None
                            and connector in item.author_expression.lower()]
                if affected:
                    # Report once per multi-source group and retain every affected occurrence ID. / 多来源引用组合只报一次，保留全部受影响的 ID。
                    # An organisation may contain "and"; require a reliable two-author match. / 机构名称也可能含 and，因此须有可靠的双作者匹配。
                    supported = all(
                        (decision := decisions.get(citation_id)) is not None
                        and decision.status is MatchStatus.DIRECT
                        and len(decision.candidates) == 1
                        and len(references[decision.candidates[0].reference_id]
                                .parsed_reference.authors) == 2
                        for citation_id in affected)
                    state = (RuleFindingState.CONFIRMED if supported
                             else RuleFindingState.REVIEW_REQUIRED)
                    add(rule_id, "APA_AUTHOR_CONNECTOR", state,
                        tuple(affected), (), group.source_spans, group.raw_text, reason)
        else:
            if group.group_type == "numeric-range":
                add("IEEE-CIT-01", "IEEE_RANGE_NOTATION", RuleFindingState.CONFIRMED,
                    group.citation_occurrence_ids, (), group.source_spans, group.raw_text,
                    "List each IEEE reference number in its own brackets; a range was used.")
            if re.search(r"\[\s*\d+\s*,\s*\d+", group.raw_text):
                add("IEEE-CIT-03", "IEEE_GROUPED_NUMBERS", RuleFindingState.CONFIRMED,
                    group.citation_occurrence_ids, (), group.source_spans, group.raw_text,
                    "Use separate brackets for IEEE reference numbers, such as [1], [2].")

    for entry in result.reference_entries:
        parsed = entry.parsed_reference
        if (parsed is None or parsed.source_type is not SourceType.JOURNAL_ARTICLE
                or parsed.source_type_status is not SourceTypeStatus.SUPPORTED
                or not _source_is_safe(entry.source_spans, blocks)):
            continue
        state = (RuleFindingState.CONFIRMED
                 if (entry.segmentation_status is SegmentationStatus.CONFIDENT
                     and result.reference_region.status is ReferenceRegionStatus.FOUND)
                 else RuleFindingState.REVIEW_REQUIRED)
        raw = entry.raw_text.strip()
        if result.document.citation_style is CitationStyle.APA7:
            date_text = (parsed.publication_date.raw_value
                         if parsed.publication_date is not None else None)
            date_match = (re.search(r"\(" + re.escape(date_text) + r"\)", raw, re.I)
                          if date_text else None)
            if (parsed.publication_date is not None
                    and parsed.publication_date.field_status is FieldStatus.PRESENT
                    and parsed.work_title is not None
                    and parsed.work_title.field_status is FieldStatus.PRESENT
                    and date_match is not None
                    and re.match(r"\s+(?=[^\s.])", raw[date_match.end():])):
                add("APA-REF-01", "APA_DATE_SEPARATOR", state, (),
                    (entry.reference_id,), entry.source_spans, entry.raw_text,
                    "The APA journal reference is missing a period after its date.")
        else:
            if not raw.endswith(".") and not re.search(r"https?://\S+$", raw, re.I):
                # IEEE Guide V 3.28.2025 exempts a terminal URL, not a bare DOI at the end. / IEEE 指南仅豁免末尾 URL，末尾裸 DOI 仍需句点。
                add("IEEE-REF-01", "IEEE_TERMINAL_PERIOD", state, (),
                    (entry.reference_id,), entry.source_spans, entry.raw_text,
                    "The IEEE journal reference is missing a terminal period.")
            year = parsed.publication_year
            pages = parsed.page_range
            if (year is not None and pages is not None
                    and year.field_status is FieldStatus.PRESENT
                    and pages.field_status is FieldStatus.PRESENT
                    and _source_is_safe(year.source_spans, blocks)
                    and _source_is_safe(pages.source_spans, blocks)):
                # Compare source block order and raw offsets; fields may span TextBlocks. / 按原文 block 顺序与 offset 比较，不假设字段都在同一 TextBlock。
                year_span, page_span = year.source_spans[0], pages.source_spans[0]
                year_position = (blocks[year_span.block_id].order_index, year_span.start_offset)
                page_position = (blocks[page_span.block_id].order_index, page_span.start_offset)
                if year_position < page_position:
                    add("IEEE-REF-04", "IEEE_JOURNAL_FIELD_ORDER", state, (),
                        (entry.reference_id,), entry.source_spans, entry.raw_text,
                        "The IEEE journal publication year appears before its page range.")

    return TextualRuleResult(result.document.document_id, result.schema_version,
                             tuple(findings))
