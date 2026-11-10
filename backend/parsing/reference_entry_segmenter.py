"""Split a detected reference region into ordered, traceable ReferenceEntries. / 将已识别的文献区域分割为有序、可追溯的条目。

APA uses author/date and block structure; IEEE numbering is stronger boundary
evidence. Uncertain boundaries remain AMBIGUOUS. / APA 结合作者日期与 block；IEEE 编号是较强边界证据；不足时保留不确定状态。
"""

from collections import Counter
from dataclasses import replace
import re

from .enums import (CitationStyle, DocumentFormat, ReferenceRegionStatus,
                    SegmentationStatus, DiagnosticSeverity)
from .locations import SourceSpan
from .models import (Diagnostic, DocumentExtractionResult, ParsingResult,
                     ReferenceEntry, ReferenceRegion)
from .reference_section_detector import detect_reference_section
from .reference_units import ReferenceTextUnit, region_units, text_units
from .validation import (ContractValidationError, validate_extraction_result,
                         validate_parsing_result)


_APA_DATE_TEXT = (r"(?:[12]\d{3}[a-z]?|n\.d\.(?:-[a-z])?)"
                  r"(?:,\s*(?:January|February|March|April|May|June|July|August|"
                  r"September|October|November|December)\s+\d{1,2})?")
_APA_DATE = re.compile(r"\(" + _APA_DATE_TEXT + r"\)", re.I)
_APA_AUTHOR = re.compile(r"^[^\W\d_][^,]*,\s*[^\W\d_]\.")
_APA_ORG_MISSING_PERIOD = re.compile(
    r"^(?:[A-Z][\w’-]*\s+){1,5}[A-Z][\w’-]*\s+\(" + _APA_DATE_TEXT + r"\)\.\s*\S")
_APA_INLINE = re.compile(r"[^\W\d_][\w’'-]*(?:\s+[^\W\d_][\w’'-]*)?,\s*"
                         r"[^\W\d_]\.\s*\(" + _APA_DATE_TEXT + r"\)", re.I)
_IEEE_START = re.compile(r"^\[(\d+)\]\s*\S")
_IEEE_UNLABELLED = re.compile(r"^(?:\[[^\]]+\]\s*)?[A-Z]\.\s+[A-Z][\w’-]+,")
_PAGE_NUMBER = re.compile(r"^(?:\d{1,4}|[ivxlcdm]{1,8})$", re.I)


def _apa_start_strength(text: str) -> int:
    """Score APA entry-start evidence: strong 2, weak 1, absent 0. / APA 条目起点证据评分：充分为 2、较弱为 1、没有为 0。"""

    if not text:
        return 0
    for date in _APA_DATE.finditer(text):
        prefix = text[:date.start()].rstrip()
        if prefix.endswith("."):
            if _APA_AUTHOR.match(prefix):
                return 2
            if text[0].isupper():
                return 1
    return 0


def _wrapped_apa_start(pieces: tuple[ReferenceTextUnit, ...], index: int) -> bool:
    """Look ahead across wrapped author/date lines to avoid splitting one entry. / 作者与日期跨行时向后检查，避免拆开同一文献。"""

    first = pieces[index].text
    if not first:
        return False
    if first[0].isupper() and first.endswith(".") and not _APA_AUTHOR.match(first):
        # Organisation author and date may be split into short lines in one PDF block. / 机构作者与日期可能在同一 PDF block 中拆成短行。
        # Search for the date only in that block to avoid borrowing the next entry's date. / 仅在该 block 找日期，避免借用下一条文献的日期。
        combined = first
        for part in pieces[index + 1:index + 6]:
            if part.span.block_id != pieces[index].span.block_id:
                break
            combined += " " + part.text.strip()
            if _APA_DATE.search(combined):
                return True
        return False
    if not _APA_AUTHOR.match(first):
        return False
    combined = first
    for following in pieces[index + 1:]:
        text = following.text.strip()
        continued_initials_and_date = bool(first.rstrip().endswith(",")
                                           and re.match(r"^[A-Z](?:\.\s*[A-Z])*\.\s*\(", text)
                                           and _APA_DATE.search(text))
        if not (text.startswith("(") or text.startswith("&") or _APA_AUTHOR.match(text)
                or continued_initials_and_date):
            break
        combined += " " + text
        if _apa_start_strength(combined) == 2:
            return True
        if not (text.endswith((",", "&")) or _APA_AUTHOR.match(text)):
            break
    return False


def _parts(unit: ReferenceTextUnit, style: CitationStyle
           ) -> tuple[ReferenceTextUnit, ...]:
    text = unit.text
    cuts = [0]
    if style is CitationStyle.APA7:
        for match in _APA_INLINE.finditer(text):
            at = match.start()
            if (at > 0 and _APA_AUTHOR.match(match.group())
                    and text[:at].rstrip().endswith((".", "!", "?"))):
                cuts.append(at)
    cuts = sorted(set(cuts))
    pieces = []
    for start, end in zip(cuts, cuts[1:] + [len(text)]):
        fragment = text[start:end]
        left = len(fragment) - len(fragment.lstrip())
        right = len(fragment.rstrip())
        if left < right:
            span = SourceSpan(unit.span.block_id, unit.span.start_offset + start + left,
                              unit.span.start_offset + start + right)
            pieces.append(ReferenceTextUnit(unit.block, span, fragment[left:right]))
    return tuple(pieces)


def _noise(units: tuple[ReferenceTextUnit, ...], index: int,
           counts: Counter[str], header_spans: set[SourceSpan]) -> bool:
    unit = units[index]
    if unit.block.source_location.file_type is not DocumentFormat.PDF:
        return False
    text = unit.text.strip()
    if _PAGE_NUMBER.fullmatch(text):
        return True
    if unit.span in header_spans:
        return True
    page = unit.block.source_location.page_index
    first_on_page = index == 0 or units[index - 1].block.source_location.page_index != page
    if first_on_page and len(text) < 80 and counts[text] > 1 and not _IEEE_START.match(text):
        return True
    if (first_on_page and index + 1 < len(units) and len(text) < 80
            and units[index + 1].block.source_location.page_index == page
            and _PAGE_NUMBER.fullmatch(units[index + 1].text.strip())):
        return True
    return False


def _coverage(child: tuple[SourceSpan, ...], parent: tuple[SourceSpan, ...]) -> bool:
    by_block = {}
    for span in parent:
        by_block.setdefault(span.block_id, []).append((span.start_offset, span.end_offset))
    for ranges in by_block.values():
        ranges.sort()
    for span in child:
        reached = span.start_offset
        for start, end in by_block.get(span.block_id, ()):
            if start > reached:
                break
            reached = max(reached, end)
            if reached >= span.end_offset:
                break
        if reached < span.end_offset:
            return False
    return True


def validate_step3_result(result: ParsingResult) -> None:
    """Validate Schema 1.0 and the region-to-entry source relationship. / 验证 Schema 1.0 与文献区域到条目的来源关系。"""
    validate_parsing_result(result)
    if result.reference_entries and result.reference_region.status is not ReferenceRegionStatus.FOUND:
        raise ContractValidationError("ReferenceEntry requires a FOUND ReferenceRegion")
    for entry in result.reference_entries:
        if not entry.source_spans:
            raise ContractValidationError("ReferenceEntry needs source spans inside ReferenceRegion")
        if not _coverage(entry.source_spans, result.reference_region.source_spans):
            raise ContractValidationError("ReferenceEntry SourceSpans lie outside ReferenceRegion coverage")


def segment_reference_entries(extraction: DocumentExtractionResult, region: ReferenceRegion
                              ) -> tuple[tuple[ReferenceEntry, ...], tuple[Diagnostic, ...]]:
    """Build ReferenceEntries only from region SourceSpans, retaining raw text and order. / 仅从文献区域的 SourceSpan 建立条目，保留原文与顺序。

    A plausible new entry with weak boundary evidence is retained but marked
    AMBIGUOUS so matching cannot treat its metadata as certain.
    """
    validate_extraction_result(extraction)
    if region.status is not ReferenceRegionStatus.FOUND:
        return (), ()
    blocks = {block.block_id: block for block in extraction.text_blocks}
    for span in region.source_spans:
        if (span.block_id not in blocks or span.start_offset < 0 or
                span.end_offset > len(blocks[span.block_id].raw_text) or
                span.end_offset <= span.start_offset):
            raise ContractValidationError("ReferenceRegion contains an invalid SourceSpan")
    units = region_units(extraction, region.source_spans)
    counts = Counter(unit.text.strip() for unit in units)
    all_units = text_units(extraction)
    header_spans = set()
    for index, unit in enumerate(all_units[:-1]):
        page = unit.block.source_location.page_index
        if (page is not None and (index == 0 or all_units[index - 1].block.source_location.page_index != page)
                and all_units[index + 1].block.source_location.page_index == page
                and _PAGE_NUMBER.fullmatch(all_units[index + 1].text.strip())):
            header_spans.add(unit.span)
    pieces = tuple(part for index, unit in enumerate(units)
                   if not _noise(units, index, counts, header_spans)
                   for part in _parts(unit, extraction.document.citation_style))
    entries = []
    diagnostics = []
    active = []
    number = None
    confident = True
    boundary_evidence = ""

    def finish() -> None:
        nonlocal active, number, confident, boundary_evidence
        if not active:
            return
        index = len(entries)
        reference_id = f"ref{index + 1:06d}"
        raw = " ".join(item.text for item in active)
        spans = tuple(item.span for item in active)
        diagnostic_ids = ()
        if not confident:
            diagnostic_id = f"refseg{len(diagnostics) + 1:04d}"
            diagnostics.append(Diagnostic(diagnostic_id, "reference_entry_segmentation",
                                          DiagnosticSeverity.WARNING, "AMBIGUOUS_ENTRY_BOUNDARY",
                                          "Entry start or continuation is uncertain.", reference_id))
            diagnostic_ids = (diagnostic_id,)
        entries.append(ReferenceEntry(reference_id, index, extraction.document.citation_style,
                                      number, raw, " ".join(raw.split()), spans,
                                      SegmentationStatus.CONFIDENT if confident else SegmentationStatus.AMBIGUOUS,
                                      (boundary_evidence,), None, diagnostic_ids))
        active = []
        number = None
        confident = True
        boundary_evidence = ""

    for position, piece in enumerate(pieces):
        text = piece.text.strip()
        if not text:
            continue
        if extraction.document.citation_style is CitationStyle.IEEE:
            match = _IEEE_START.match(text)
            strong = match is not None
            unlabelled = bool(_IEEE_UNLABELLED.match(text))
            new = strong or (bool(active) and unlabelled and
                             active[-1].text.rstrip().endswith("."))
            if new:
                finish()
                number = int(match.group(1)) if match else None
                confident = strong
                boundary_evidence = "bracketed_reference_number" if strong else "unlabelled_paragraph_boundary"
            elif not active:
                number = None
                confident = False
                boundary_evidence = "unlabelled_initial_content"
        else:
            continued_author_list = bool(active and active[-1].text.rstrip().endswith((",", "&")))
            strength = 0 if continued_author_list else _apa_start_strength(text)
            if (active and strength and piece.block.source_location.file_type is DocumentFormat.PDF
                    and not _APA_DATE.search(" ".join(item.text for item in active))
                    and not active[-1].text.rstrip().endswith((".", "!", "?"))):
                # An author list can span PDF blocks; continue it conservatively until dated or complete. / 作者名单可跨 PDF block；日期未出现且条目未完整时保守地视为续行。
                strength = 0
                confident = False
            if not strength and not continued_author_list and _APA_ORG_MISSING_PERIOD.match(text):
                strength = 1
            if active and strength == 1:
                # A weak start also needs its own block and a complete preceding entry. / 较弱起点还需独立 block 及前一条完整的证据，避免拆开续行。
                previous = active[-1].text.rstrip()
                separate_block = piece.span.block_id != active[-1].span.block_id
                wrapped_url_end = (previous.endswith("/")
                                   and any("http" in item.text for item in active[-3:]))
                complete_previous = (bool(_APA_DATE.search(active[0].text))
                                     and (previous.endswith((".", "!", "?"))
                                          or bool(re.search(r"https?://\S+$", previous))
                                          or wrapped_url_end))
                if not separate_block or not complete_previous:
                    confident = False
                    strength = 0
            wrapped = bool(not continued_author_list and not strength
                           and _wrapped_apa_start(pieces, position))
            if active and (strength or wrapped):
                finish()
            if not active:
                confident = strength == 2 and not wrapped
                boundary_evidence = ("wrapped_author_date" if wrapped else
                                     "author_or_title_date_pattern" if strength else
                                     "incomplete_or_uncertain_start")
            elif (not continued_author_list and not strength and text[0].isupper()
                  and active[-1].text.rstrip().endswith(".")
                  and (piece.block.source_location.file_type is DocumentFormat.DOCX
                       or _APA_AUTHOR.match(text))):
                confident = False
        active.append(piece)
    finish()
    for entry in entries:
        if not _coverage(entry.source_spans, region.source_spans):
            raise ContractValidationError("ReferenceEntry SourceSpans lie outside ReferenceRegion coverage")
    return tuple(entries), tuple(diagnostics)


def build_reference_parsing_result(extraction: DocumentExtractionResult) -> ParsingResult:
    """Handoff Step 0 text to Step 3 without citation or field parsing. / 将 Step 0 文字交给 Step 3，不执行引用识别或字段解析。"""
    region, detection_diagnostics = detect_reference_section(extraction)
    entries, segmentation_diagnostics = segment_reference_entries(extraction, region)
    if region.status is ReferenceRegionStatus.FOUND and not entries:
        diagnostic = Diagnostic("refseg0001", "reference_entry_segmentation",
                                DiagnosticSeverity.WARNING, "NO_SEGMENTABLE_REFERENCE_ENTRIES",
                                "The heading has no reliable bibliographic entry after page furniture is removed.",
                                extraction.document.document_id)
        region = replace(region, status=ReferenceRegionStatus.AMBIGUOUS, source_spans=(),
                         diagnostic_ids=region.diagnostic_ids + (diagnostic.diagnostic_id,))
        segmentation_diagnostics += (diagnostic,)
    result = ParsingResult("1.0", extraction.document, extraction.extraction_status,
                           extraction.text_blocks, region, entries, (), (),
                           extraction.diagnostics + detection_diagnostics + segmentation_diagnostics)
    validate_step3_result(result)
    return result
