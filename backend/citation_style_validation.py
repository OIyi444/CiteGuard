"""Validate a selected citation style against independently recognisable body and reference evidence.

Reference *segmentation* confidence and citation-style evidence are different.
A PDF may have uncertain reading order yet still contain locally readable
APA author-year entries or IEEE numbered entries. Never use this evidence to
pretend that segmentation or bibliographic verification succeeded.
"""

import re

from .parsing.citation_detector import (
    _apa_narrative, _apa_parenthetical, _ieee, _reference_cutoff,
)
from .parsing.enums import CitationStyle, ExtractionStatus, ReferenceRegionStatus
from .parsing.models import ParsingResult
from .parsing.reference_entry_segmenter import _IEEE_START, _apa_start_strength
from .parsing.reference_units import region_units, text_units


# Reading-order uncertainty does not change a locally readable citation or
# reference-start pattern. It still prevents us from claiming that adjacent
# lines make one correctly segmented reference. Exclude genuinely corrupt text.
_UNUSABLE_TEXT_FLAGS = {
    "UNRELIABLE_UNICODE", "UNSUPPORTED_INLINE_CONTENT", "OVERLAPPING_TEXT",
}
_REFERENCE_HEADING = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:references?|reference list|bibliography)$",
    re.IGNORECASE,
)


class CitationStyleMismatch(ValueError):
    """Strong contrary evidence was found before the checking report was generated."""

    def __init__(self, selected: CitationStyle, detected: CitationStyle):
        self.selected = selected
        self.detected = detected
        names = {CitationStyle.APA7: "APA 7th Edition", CitationStyle.IEEE: "IEEE"}
        super().__init__(
            "Citation Style Mismatch: The uploaded document appears to use "
            f"{names[detected]} referencing, but {names[selected]} was selected. "
            "Please choose the appropriate citation style and try again."
        )


def _locally_readable(flags: tuple[str, ...]) -> bool:
    """A line may be style-readable even if its page-level order is uncertain."""
    return not _UNUSABLE_TEXT_FLAGS.intersection(flags)


def _reference_lines(result: ParsingResult, cutoff: int) -> list[str]:
    """Read style hints; do not alter the parsed reference entries or their confidence.

    FOUND: use the trusted reference-region spans.
    AMBIGUOUS: use lines *after* a recognisable References heading as hints
    only. In particular, this bypasses neither PDF segmentation safeguards
    nor later Crossref eligibility checks.
    """
    region = result.reference_region
    if region.status is ReferenceRegionStatus.FOUND:
        units = region_units(result, region.source_spans)
    elif region.status is ReferenceRegionStatus.AMBIGUOUS:
        block = next((item for item in result.text_blocks
                      if item.order_index == cutoff), None)
        if block is None or not any(_REFERENCE_HEADING.fullmatch(line.strip())
                                    for line in block.raw_text.splitlines()):
            return []
        units = [unit for unit in text_units(result)
                 if unit.block.order_index > cutoff]
    else:
        return []
    return [unit.text.strip() for unit in units
            if _locally_readable(unit.block.quality_flags) and unit.text.strip()]


def validate_citation_style(result: ParsingResult) -> None:
    """Reject only a clear opposite-style majority supported by both sources.

    An inconclusive validation is not proof the selected style is correct.
    Downstream parsing/checking must still report its own PARTIAL/FAILED status.
    """
    if result.extraction_status is ExtractionStatus.FAILED:
        return
    cutoff = _reference_cutoff(result)
    if cutoff is None:
        return

    body = [block.raw_text for block in result.text_blocks
            if block.order_index < cutoff and _locally_readable(block.quality_flags)]
    references = _reference_lines(result, cutoff)
    if not body or not references:
        return

    apa_body = sum(sum(1 for _ in _apa_parenthetical(text)) +
                   sum(1 for _ in _apa_narrative(text)) for text in body)
    ieee_body = sum(sum(1 for _ in _ieee(text)) for text in body)

    # Distinct reference *starts* are enough for a style hint; do not treat
    # these lines as correctly segmented/verified ReferenceEntry objects.
    apa_refs = len({line.casefold() for line in references
                    if _apa_start_strength(line) == 2})
    ieee_refs = len({int(match.group(1)) for line in references
                     if (match := _IEEE_START.match(line))})

    evidence = {
        CitationStyle.APA7: (apa_body, apa_refs),
        CitationStyle.IEEE: (ieee_body, ieee_refs),
    }
    selected = result.document.citation_style
    opposite = CitationStyle.IEEE if selected is CitationStyle.APA7 else CitationStyle.APA7
    body_count, reference_count = evidence[opposite]
    selected_body, selected_refs = evidence[selected]

    # Require two independent citation occurrences and two distinct reference
    # starts. Allow one incidental selected-style pattern only when the
    # opposite-style evidence is substantially stronger in BOTH sources.
    if (body_count >= 2 and reference_count >= 2
            and selected_body <= 1 and selected_refs <= 1
            and body_count >= max(2, 5 * selected_body)
            and reference_count >= max(2, 5 * selected_refs)):
        raise CitationStyleMismatch(selected, opposite)
