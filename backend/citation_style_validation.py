"""用正文 Citation 与 Reference List 的共同证据检查明显选错的样式。"""

from .parsing.citation_detector import (_UNCERTAIN_FLAGS, _apa_narrative,
                                        _apa_parenthetical, _ieee, _reference_cutoff)
from .parsing.enums import CitationStyle, ExtractionStatus, ReferenceRegionStatus
from .parsing.models import ParsingResult
from .parsing.reference_entry_segmenter import _IEEE_START, _apa_start_strength
from .parsing.reference_units import region_units


class CitationStyleMismatch(ValueError):
    """选定样式与可靠的文内及文末证据相反；报告尚未生成。"""

    def __init__(self, selected: CitationStyle, detected: CitationStyle):
        self.selected = selected
        self.detected = detected
        names = {CitationStyle.APA7: "APA 7th Edition", CitationStyle.IEEE: "IEEE"}
        super().__init__(
            "Citation Style Mismatch: The uploaded document appears to use "
            f"{names[detected]} referencing, but {names[selected]} was selected. "
            "Please choose the appropriate citation style and try again."
        )


def validate_citation_style(result: ParsingResult) -> None:
    """仅在两个独立来源都强烈支持相反样式时拒绝；不确定时继续检查。"""

    if (result.extraction_status is not ExtractionStatus.SUCCESS or
            result.reference_region.status is not ReferenceRegionStatus.FOUND):
        return
    cutoff = _reference_cutoff(result)
    if cutoff is None:
        return
    body = [block.raw_text for block in result.text_blocks
            if block.order_index < cutoff and
            not _UNCERTAIN_FLAGS.intersection(block.quality_flags)]
    references = [unit.text.strip() for unit in region_units(
        result, result.reference_region.source_spans)
        if not _UNCERTAIN_FLAGS.intersection(unit.block.quality_flags)]
    if not body or not references:
        return
    apa_citations = sum(len(list(_apa_parenthetical(text))) +
                        len(list(_apa_narrative(text))) for text in body)
    ieee_citations = sum(len(list(_ieee(text))) for text in body)
    apa_references = sum(_apa_start_strength(text) == 2 for text in references)
    ieee_numbers = {int(match.group(1)) for text in references
                    if (match := _IEEE_START.match(text))}
    evidence = {
        CitationStyle.APA7: (apa_citations, apa_references),
        CitationStyle.IEEE: (ieee_citations, len(ieee_numbers)),
    }
    selected = result.document.citation_style
    opposite = CitationStyle.IEEE if selected is CitationStyle.APA7 else CitationStyle.APA7
    body_count, reference_count = evidence[opposite]
    selected_body, selected_references = evidence[selected]
    # 两处正文 Citation 和两条独立 References 避免单个括号或编号造成误报。
    if (body_count >= 2 and reference_count >= 2 and
            selected_body == 0 and selected_references == 0):
        raise CitationStyleMismatch(selected, opposite)
