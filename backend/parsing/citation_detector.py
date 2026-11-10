"""Detect APA7 and IEEE CitationGroups and CitationOccurrences with source evidence. / 根据原文证据识别 APA7 与 IEEE 文内引用。

Unreliable blocks or ambiguous context produce diagnostics rather than forced
citations. / 文字或语境不可靠时保留诊断，不强行确认引用。
"""

from dataclasses import replace
import re

from .enums import (CitationDetectionStatus, CitationStyle, DiagnosticSeverity,
                    DocumentFormat, ExtractionStatus, ReferenceRegionStatus)
from .locations import SourceSpan
from .models import CitationGroup, CitationOccurrence, Diagnostic, ParsingResult
from .offsets import CharacterOrigin, LogicalTextWindow
from .reference_entry_segmenter import validate_step3_result
from .validation import validate_logical_text_window


_DATE = r"(?:[12]\d{3}[a-z]?|n\.d\.(?:-[a-z])?)"
_PAREN = re.compile(r"\(([^()]+)\)")
_NARRATIVE_DATE = re.compile(rf"\((?P<dates>{_DATE}(?:\s*,\s*{_DATE})*)\)", re.I)
_AUTHOR_TEXT = re.compile(r"[^\W\d_][\w'’\-]*(?:\s+(?:[^\W\d_][\w'’\-]*|&|al\.))*", re.I)
_YEAR = re.compile(rf"^([12]\d{{3}})([a-z]?)$", re.I)
_LOCATOR = re.compile(r"^(?:p\.|pp\.|para\.|paras\.)\s*\S+(?:\s*[-–]\s*\S+)?$", re.I)
_IEEE = re.compile(
    r"\[\s*\d+\s*[-–]\s*\d+\s*\]|"
    r"\[\s*\d+\s*\]\s*[-–]\s*\[\s*\d+\s*\]|"
    r"\[\s*\d+(?:\s*,\s*\d+)*\s*\]"
    r"(?:\s*,\s*\[\s*\d+(?:\s*,\s*\d+)*\s*\])*"
)
_RANGE_CANDIDATE = re.compile(r"\[\s*\d+\s*\]\s*[-–]\s*\[\s*\d+\s*\]|"
                              r"\[\s*\d+\s*[-–]\s*\d+\s*\]")
_NUMBERS = re.compile(r"\d+")
_HEADING = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:references?|reference list|bibliography)$", re.I)
_REFERENCE_LINE = re.compile(rf"^[^()]{{2,100}}\({_DATE}\)\.\s+(?P<continuation>\S.*)", re.I)
_PROSE_CONTINUATION = re.compile(
    r"^(?:(?:[Tt]he|[Tt]his|[Tt]hese|[Tt]hose|[Oo]ur)\s+"
    r"(?:[a-z][\w'-]*\s+){1,3}|(?:[Ii]t|[Tt]hey|[Ww]e)\s+)"
    r"(?:support|supports|show|shows|report|reports|find|finds|suggest|suggests|"
    r"describe|describes|indicate|indicates|argue|argues|explain|explains)\b", re.S)
_NUMBERED_FIGURE_CONTEXT = re.compile(r"\b(?:figure|fig\.?|table)\s+\d+[a-z]?\s*$", re.I)
_PARTICLE = {"al", "bin", "da", "de", "del", "dos", "du", "la", "van", "von"}
_NON_AUTHOR = {"according", "appendix", "array", "chapter", "equation", "figure",
               "for", "in", "prior", "results", "section", "several", "study",
               "table", "the", "this", "work"}
_UNCERTAIN_FLAGS = {"READING_ORDER_UNCERTAIN", "OVERLAPPING_TEXT",
                    "UNRELIABLE_UNICODE", "UNSUPPORTED_INLINE_CONTENT"}


def _author_parts(expression: str) -> tuple[str, ...] | None:
    text = expression.strip()
    et_al = re.fullmatch(r"(.+?)\s+et\s+al\.", text, re.I)
    if et_al:
        text = et_al.group(1)
    parts = re.split(r"\s+(?:and|&)\s+", text, flags=re.I)
    if len(parts) > 2 or (et_al and len(parts) != 1):
        return None
    for part in parts:
        words = part.split()
        if not words or len(words) > 5:
            return None
        if words[0].casefold() in _NON_AUTHOR:
            return None
        if not words[-1][0].isupper():
            return None
        if any(not (word[0].isupper() or word.casefold() in _PARTICLE)
               for word in words[:-1]):
            return None
        if any(not any(character.isalpha() for character in word) for word in words):
            return None
    return tuple(parts)


def _dates(tokens: list[str]) -> tuple[list[tuple[str | None, str | None]], str | None] | None:
    dates = []
    locator = None
    for token in tokens:
        token = token.strip()
        if locator is not None:
            return None
        if _YEAR.fullmatch(token):
            match = _YEAR.fullmatch(token)
            dates.append((match.group(1), match.group(2) or None))
        elif undated := re.fullmatch(r"n\.d\.(?:-([a-z]))?", token, re.I):
            dates.append((None, undated.group(1)))
        elif dates and locator is None and _LOCATOR.fullmatch(token):
            locator = token
        else:
            return None
    return (dates, locator) if dates else None


def _apa_parenthetical(text: str):
    """Detect APA parenthetical citations, keeping semicolon-separated works in one group. / 识别 APA 括号引用，分号隔开的多个作品仍属同一组合。"""

    for match in _PAREN.finditer(text):
        content = match.group(1)
        pieces = []
        cursor = match.start(1)
        for segment in content.split(";"):
            stripped = segment.strip()
            start = cursor + len(segment) - len(segment.lstrip())
            end = start + len(stripped)
            cursor += len(segment) + 1
            tokens = [token.strip() for token in segment.split(",")]
            if len(tokens) < 2:
                pieces = []
                break
            authors = _author_parts(tokens[0])
            parsed = _dates(tokens[1:])
            if authors is None or parsed is None:
                pieces = []
                break
            dates, locator = parsed
            for year, suffix in dates:
                pieces.append((start, end, "parenthetical", tokens[0], authors,
                               year, suffix, None, locator,
                               "shared-author-years" if len(dates) > 1 else None))
        if pieces:
            yield match.start(), match.end(), "multi-source" if ";" in content else "parenthetical", pieces


def _apa_narrative(text: str):
    """Detect APA narrative citations with a parenthesised date after the author. / 识别作者名称后紧跟括号日期的 APA 叙述式引用。"""

    for match in _NARRATIVE_DATE.finditer(text):
        before = text[max(0, match.start() - 100):match.start()]
        choices = []
        for candidate in re.finditer(r"(?<![\w])[^\W\d_]", before):
            author = before[candidate.start():].strip()
            authors = _author_parts(author)
            if authors is not None and _AUTHOR_TEXT.fullmatch(author):
                choices.append((candidate.start(), author, authors))
        if not choices:
            continue
        relative_start, author, authors = choices[0]
        parsed = _dates([token.strip() for token in match.group("dates").split(",")])
        if parsed is None:
            continue
        dates, _ = parsed
        start = max(0, match.start() - 100) + relative_start
        pieces = [(start, match.end(), "narrative", author, authors,
                   year, suffix, None, None,
                   "shared-author-years" if len(dates) > 1 else None)
                  for year, suffix in dates]
        yield start, match.end(), "narrative", pieces


def _ieee(text: str):
    """Detect IEEE bracketed numbers, groups and bounded ranges. / 识别 IEEE 方括号编号、组合与有限范围。"""

    for match in _IEEE.finditer(text):
        start, end = match.span()
        prefix = text[:start].rstrip()
        if (not prefix or prefix[-1] in "=([{+-*/∈<>≤≥" or
                (start > 0 and not text[start - 1].isspace() and text[start - 1].isalnum()) or
                re.search(r"\b(?:section|sec\.?|chapter|appendix|figure|fig\.?|table|"
                          r"equation|eq\.?|array|list)\s*$", prefix, re.I)):
            continue
        raw = match.group()
        range_match = re.fullmatch(r"\[\s*(\d+)\s*\]\s*[-–]\s*\[\s*(\d+)\s*\]", raw)
        if range_match is None:
            range_match = re.fullmatch(r"\[\s*(\d+)\s*[-–]\s*(\d+)\s*\]", raw)
        if range_match:
            first, last = map(int, range_match.groups())
            if first <= 0 or last <= first or last - first > 19:
                continue
            pieces = [(start, end, "numeric-range", None, (), None, None,
                       number, None, None) for number in range(first, last + 1)]
            yield start, end, "numeric-range", pieces
            continue
        number_matches = list(_NUMBERS.finditer(raw))
        if any(int(item.group()) == 0 for item in number_matches):
            continue
        # A long number sequence may be an array rather than an IEEE citation. / 长数字序列也可能是数组，因此保留不确定性。
        if len(number_matches) > 1 and re.search(r"\b(?:array|vector|list)\s*$", prefix, re.I):
            continue
        pieces = []
        for item in number_matches:
            bracket = next(bracket for bracket in re.finditer(r"\[[^\]]+\]", raw)
                           if bracket.start() <= item.start() < bracket.end())
            own_bracket = len(_NUMBERS.findall(bracket.group())) == 1
            left, right = (bracket.span() if own_bracket else item.span())
            pieces.append((start + left, start + right, "numeric", None, (),
                           None, None, int(item.group()), None, None))
        yield start, end, "numeric-list" if len(pieces) > 1 else "numeric", pieces


def _reference_cutoff(result: ParsingResult) -> int | None:
    blocks = sorted(result.text_blocks, key=lambda block: block.order_index)
    by_id = {block.block_id: block.order_index for block in blocks}
    region = result.reference_region
    if region.heading_block_id:
        return by_id[region.heading_block_id]
    if region.status is ReferenceRegionStatus.FOUND and region.source_spans:
        return min(by_id[span.block_id] for span in region.source_spans)
    if region.status is ReferenceRegionStatus.CONFIRMED_ABSENT:
        return None
    # Use an uncertain References heading as a conservative scan cutoff. / 即使 References 标题不确定，也用作保守截止点，避免把文献当正文引用。
    for index, block in enumerate(blocks):
        if any(_HEADING.fullmatch(line.strip()) for line in block.raw_text.splitlines()):
            following = blocks[index + 1:index + 4]
            if any(re.search(r"\([12]\d{3}[a-z]?\)|^\[\d+\]", item.raw_text.strip())
                   for item in following):
                return block.order_index
    return None


def _safe_pdf_pair(first, second, overlapping_pages: set[int]) -> bool:
    """Rebuild cross-block citations only when PDF geometry supports adjacency. / 仅 PDF 位置证据足以证明相邻时才跨 TextBlock 重建引用。"""

    left, right = first.source_location, second.source_location
    if (left.file_type is not DocumentFormat.PDF or right.file_type is not DocumentFormat.PDF
            or left.page_index != right.page_index or
            left.page_index in overlapping_pages or
            _UNCERTAIN_FLAGS.intersection(first.quality_flags + second.quality_flags)):
        return False
    opened = ((first.raw_text.count("(") > first.raw_text.count(")") and
               first.raw_text.rstrip().endswith(("(", ","))) or
              (first.raw_text.count("[") > first.raw_text.count("]") and
               first.raw_text.rstrip().endswith(("[", ","))))
    if not opened or not left.bounding_boxes or not right.bounding_boxes:
        return False
    upper, lower = left.bounding_boxes[-1], right.bounding_boxes[0]
    line_height = upper.y1 - upper.y0
    return (0 <= lower.y0 - upper.y1 <= 1.5 * line_height
            and abs(lower.x0 - upper.x0) <= 40)


def _cross_window(first, second):
    """Retain each source span when joining blocks instead of inventing one continuous span. / 组合 block 时保留各自来源，不虚构连续 SourceSpan。"""

    tail_start = max(0, len(first.raw_text) - 160)
    tail, head = first.raw_text[tail_start:], second.raw_text[:100]
    origins = (tuple(CharacterOrigin((SourceSpan(first.block_id, tail_start + index,
                                                 tail_start + index + 1),))
                     for index in range(len(tail))) +
               (CharacterOrigin(),) +
               tuple(CharacterOrigin((SourceSpan(second.block_id, index, index + 1),))
                     for index in range(len(head))))
    window = LogicalTextWindow(f"citwin-{first.block_id}-{second.block_id}",
                               tail + " " + head, origins, (first.block_id, second.block_id))
    validate_logical_text_window(window, (first, second))
    boundary = len(tail)

    def spans(start, end):
        ranges = []
        if start < boundary:
            ranges.append(SourceSpan(first.block_id, tail_start + start,
                                     tail_start + min(end, boundary)))
        if end > boundary + 1:
            ranges.append(SourceSpan(second.block_id, max(0, start - boundary - 1),
                                     end - boundary - 1))
        return tuple(ranges)

    return window.analysis_text, boundary, spans


def detect_citations(result: ParsingResult) -> ParsingResult:
    """Return validated CitationGroups and occurrences within Schema 1.0. / 返回符合 Schema 1.0 的引用组合与单项。

    Detection stops at a supported reference cutoff. It does not decide which
    reference an occurrence matches or check APA/IEEE textual rules.
    """
    validate_step3_result(result)
    groups = []
    occurrences = []
    diagnostics = list(result.diagnostics)

    def warn(code: str, message: str, related_id: str | None = None) -> str:
        identifier = f"citdiag{len(diagnostics) + 1:04d}"
        diagnostics.append(Diagnostic(identifier, "citation_detection",
                                      DiagnosticSeverity.WARNING, code, message,
                                      related_id or result.document.document_id))
        return identifier

    if result.extraction_status is ExtractionStatus.FAILED:
        return result
    cutoff = _reference_cutoff(result)
    if result.reference_region.status is ReferenceRegionStatus.AMBIGUOUS:
        warn("CITATION_REGION_UNCERTAIN",
             "Reference boundaries are uncertain; citation detection is limited to safely separated main text.")
    if result.extraction_status is ExtractionStatus.PARTIAL:
        warn("CITATION_EXTRACTION_PARTIAL", "Some source text may be unavailable or out of order.")
    blocks = sorted(result.text_blocks, key=lambda item: item.order_index)
    overlapping_pages = {block.source_location.page_index for block in blocks
                         if "OVERLAPPING_TEXT" in block.quality_flags}

    def emit(text, start, end, group_type, pieces, span_for):
        group_id = f"cg{len(groups) + 1:06d}"
        ambiguous = (result.document.citation_style is CitationStyle.IEEE
                     and _NUMBERED_FIGURE_CONTEXT.search(text[:start].rstrip()) is not None)
        status = CitationDetectionStatus.AMBIGUOUS if ambiguous else CitationDetectionStatus.RECOGNISED
        diagnostic_ids = ((warn("CITATION_CONTEXT_AMBIGUOUS",
                                "A numbered figure or table may use the bracket as a label or source citation.",
                                group_id),) if ambiguous else ())
        ids = []
        for p_start, p_end, form, author, authors, year, suffix, number, locator, subtype in pieces:
            citation_id = f"cit{len(occurrences) + 1:06d}"
            ids.append(citation_id)
            occurrences.append(CitationOccurrence(
                citation_id, group_id, result.document.citation_style, form,
                text[p_start:p_end], author, authors, year, suffix, number,
                locator, subtype, span_for(p_start, p_end),
                status, diagnostic_ids))
        groups.append(CitationGroup(group_id, result.document.citation_style,
                                    text[start:end], span_for(start, end),
                                    group_type, tuple(ids), status, diagnostic_ids))

    for index, block in enumerate(blocks):
        if cutoff is not None and block.order_index >= cutoff:
            break
        if _UNCERTAIN_FLAGS.intersection(block.quality_flags):
            continue
        text = block.raw_text
        reference_line = _REFERENCE_LINE.match(text) if result.document.citation_style is CitationStyle.APA7 else None
        # Without a reliable reference cutoff, bibliography-like text is not a confirmed body citation. / 缺少可靠文献截止点时，不把书目式文字确认成正文引用。
        
        if (reference_line and cutoff is None
                and not _PROSE_CONTINUATION.search(reference_line.group("continuation"))):
            continue
        candidates = (list(_apa_parenthetical(text)) + list(_apa_narrative(text))
                      if result.document.citation_style is CitationStyle.APA7 else list(_ieee(text)))
        occupied = []
        for start, end, group_type, pieces in sorted(candidates, key=lambda item: (item[0], -item[1])):
            if any(start < right and left < end for left, right in occupied):
                continue
            occupied.append((start, end))
            emit(text, start, end, group_type, pieces,
                 lambda left, right: (SourceSpan(block.block_id, left, right),))
        if result.document.citation_style is CitationStyle.APA7:
            if any(re.search(r"[12]\d{3}|n\.d\.", match.group(1), re.I) and
                   re.search(r"[^\W\d_]", match.group(1)) and
                   not any(left <= match.start() < right for left, right in occupied)
                   for match in _PAREN.finditer(text)):
                warn("CITATION_CANDIDATE_UNRESOLVED",
                     "A citation-like author/year expression could not be parsed reliably.")
        elif any(not any(left <= match.start() and match.end() <= right
                         for left, right in occupied)
                 for match in _RANGE_CANDIDATE.finditer(text)):
            warn("CITATION_CANDIDATE_UNRESOLVED",
                 "A numeric citation range could not be expanded safely.")
        if index + 1 >= len(blocks) or not _safe_pdf_pair(block, blocks[index + 1],
                                                         overlapping_pages):
            continue
        following = blocks[index + 1]
        if cutoff is not None and following.order_index >= cutoff:
            continue
        window_text, boundary, span_for = _cross_window(block, following)
        cross = (list(_apa_parenthetical(window_text)) + list(_apa_narrative(window_text))
                 if result.document.citation_style is CitationStyle.APA7 else list(_ieee(window_text)))
        for start, end, group_type, pieces in sorted(cross, key=lambda item: item[0]):
            if start < boundary < end and not any(left <= start < right for left, right in occupied):
                emit(window_text, start, end, group_type, pieces, span_for)
    updated = replace(result, citation_groups=tuple(groups),
                      citation_occurrences=tuple(occurrences), diagnostics=tuple(diagnostics))
    validate_step3_result(updated)
    return updated
