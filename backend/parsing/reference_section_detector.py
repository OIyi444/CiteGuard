"""利用 heading、周围条目和结构证据寻找主参考文献区域。

TOC、appendix 或不可靠的 PDF Reading Order 可能使边界保持 AMBIGUOUS，而非强行判定 FOUND。"""

import re

from .enums import (CitationStyle, DiagnosticSeverity, ExtractionStatus,
                    ReferenceRegionStatus, DocumentFormat)
from .models import Diagnostic, DocumentExtractionResult, ReferenceRegion
from .reference_units import ReferenceTextUnit, text_units
from .validation import validate_extraction_result


_HEADING = re.compile(r"^(?:(?:\d+(?:\.\d+)*\.?\s+))?"
                      r"(references?|reference list|bibliography)$", re.I)
_TOC_LINE = re.compile(r"\.{3,}\s*\d+\s*$")
_SECTION_END = re.compile(r"^(?:appendix(?:es)?(?:\s+[A-Z0-9][\w .:-]*)?|"
                          r"chapter\s+\d+(?:[. :]\s*.*)?|conclusion|acknowledg(?:e)?ments?)$", re.I)
_NUMBERED_MAJOR_END = re.compile(
    r"^\d+(?:\.\d+)*\.?\s+(?:conclusions?|discussion|recommendations?)$", re.I)
_IEEE_START = re.compile(r"^\[\d+\]\s*\S")
_APA_DATE = re.compile(r"\((?:[12]\d{3}[a-z]?|n\.d\.)\)", re.I)
_YEAR = re.compile(r"\b(?:[12]\d{3}|n\.d\.)\b", re.I)
_UNCERTAIN_FLAGS = {"READING_ORDER_UNCERTAIN", "OVERLAPPING_TEXT",
                    "UNRELIABLE_UNICODE", "UNSUPPORTED_INLINE_CONTENT"}
_UNCERTAIN_DIAGNOSTICS = {"PAGE_UNREADABLE", "IMAGE_ONLY_PAGE", "STRUCTURE_UNREADABLE",
                          "READING_ORDER_UNCERTAIN", "OVERLAPPING_TEXT", "UNRELIABLE_UNICODE"}


def _bibliographic_strength(text: str, style: CitationStyle) -> int:
    """按选定的 CitationStyle 评估一行文字的书目证据强度。"""

    if style is CitationStyle.IEEE:
        return 2 if _IEEE_START.match(text) else 0
    if text and text[0].isupper() and _APA_DATE.search(text):
        return 2
    if text and text[0].isupper() and len(text) >= 18 and _YEAR.search(text):
        return 1
    return 0


def _usable_content(unit: ReferenceTextUnit) -> bool:
    text = unit.text.strip()
    return (len(text) >= 4 and any(character.isalpha() for character in text)
            and not re.fullmatch(r"(?:\d{1,4}|[ivxlcdm]{1,8})", text, re.I)
            and not _TOC_LINE.search(text) and not _section_end(text))


def _section_end(text: str) -> bool:
    return bool(_SECTION_END.fullmatch(text) or _NUMBERED_MAJOR_END.fullmatch(text))


def _toc_context(units, style: CitationStyle) -> tuple[bool, ...]:
    """依据 TOC 的实际结构识别区域，避免短文件被固定回看窗口误判。"""
    inside = False
    toc_page = None
    states = []
    for index, unit in enumerate(units):
        text = unit.text.strip()
        page = unit.block.source_location.page_number
        if text.casefold() in ("table of contents", "contents"):
            inside, toc_page = True, page
        elif inside and toc_page is not None and page != toc_page:
            inside = False
        elif inside and _HEADING.fullmatch(text):
            following = units[index + 1:index + 3]
            if (following and not _TOC_LINE.search(following[0].text)
                    and _bibliographic_strength(following[0].text, style)):
                inside = False
        elif inside and not _TOC_LINE.search(text):
            if (text.casefold() in ("introduction", "abstract")
                    or unit.block.block_type == "heading"
                    or (len(text) >= 12 and not re.search(r"\s+\d+\s*$", text))):
                inside = False
        states.append(inside)
    return tuple(states)


def _appendix_context(units) -> tuple[bool, ...]:
    inside = False
    states = []
    for unit in units:
        states.append(inside)
        text = unit.text.strip()
        if re.match(r"^appendix(?:es)?(?:\s|$)", text, re.I):
            inside = True
        elif re.match(r"^(?:chapter\s+\d+|conclusion)$", text, re.I):
            inside = False
    return tuple(states)


def _embedded_pdf_word(units, index: int) -> bool:
    """PDF 已有书目 block 内的单词不应成为新的 References heading。"""
    if index == 0:
        return False
    current = units[index].block.source_location
    previous = units[index - 1].block.source_location
    if current.file_type is not DocumentFormat.PDF:
        return False
    if (current.source_block_index is not None and current.page_index == previous.page_index
            and current.source_block_index == previous.source_block_index):
        return True
    # PyMuPDF 可把表格同一行的 "references students" 拆成两个 block。
    # 与前后文字共用基线的单词不能作为独立 section heading。
    boxes = current.bounding_boxes
    if not boxes:
        return False
    for neighbor in (units[index - 1], units[index + 1] if index + 1 < len(units) else None):
        if neighbor is None:
            continue
        other = neighbor.block.source_location
        if (other.page_index == current.page_index and other.bounding_boxes
                and abs(other.bounding_boxes[0].y0 - boxes[0].y0) < 2):
            return True
    return False


def _candidate_content(units, index: int, heading_indices: set[int]
                       ) -> tuple[ReferenceTextUnit, ...]:
    """从 heading 后收集书目内容，到下一个可信 section 边界为止。"""

    content = []
    for position in range(index + 1, len(units)):
        unit = units[position]
        text = unit.text.strip()
        if (position in heading_indices or _section_end(text)
                or unit.block.block_type == "heading"):
            break
        # PyMuPDF 可把同一条 Reference 的 "of" / "in" 拆成独立短行。
        # 仅保留与邻行同属一个原始 block 的短片段，避免纳入独立页眉。
        same_block_neighbor = (
            position > index + 1 and units[position - 1].block.block_id == unit.block.block_id
            or position + 1 < len(units) and units[position + 1].block.block_id == unit.block.block_id
        )
        same_block_fragment = (same_block_neighbor and bool(text)
                               and not _TOC_LINE.search(text) and not _section_end(text))
        wrapped_doi_tail = (bool(content) and content[-1].block.source_location.page_index
                            == unit.block.source_location.page_index
                            and content[-1].text.rstrip().endswith("-")
                            and "doi.org/" in content[-1].text
                            and bool(re.fullmatch(r"\d[\w./-]+", text)))
        if _usable_content(unit) or same_block_fragment or wrapped_doi_tail:
            content.append(unit)
    return tuple(content)


def _original_heading(unit: ReferenceTextUnit) -> str:
    raw = unit.block.raw_text
    start = raw.rfind("\n", 0, unit.span.start_offset) + 1
    end = raw.find("\n", unit.span.end_offset)
    return raw[start:end if end >= 0 else len(raw)].rstrip("\r")


def detect_reference_section(extraction: DocumentExtractionResult
                             ) -> tuple[ReferenceRegion, tuple[Diagnostic, ...]]:
    """保留原文，返回 References region 与不确定性 diagnostics。

    FOUND spans cover content but exclude the heading. Competing headings or
    extraction uncertainty return AMBIGUOUS rather than a forced boundary.
    """
    validate_extraction_result(extraction)
    diagnostics = []

    def warn(code: str, message: str) -> str:
        diagnostic_id = f"refsec{len(diagnostics) + 1:04d}"
        diagnostics.append(Diagnostic(diagnostic_id, "reference_section_detection",
                                      DiagnosticSeverity.WARNING, code, message,
                                      extraction.document.document_id))
        return diagnostic_id

    if extraction.extraction_status is ExtractionStatus.FAILED:
        identifier = warn("EXTRACTION_FAILED", "Reference section cannot be assessed without extracted text.")
        return ReferenceRegion(ReferenceRegionStatus.AMBIGUOUS, diagnostic_ids=(identifier,)), tuple(diagnostics)

    units = text_units(extraction)
    in_toc = _toc_context(units, extraction.document.citation_style)
    in_appendix = _appendix_context(units)
    heading_indices = {index for index, unit in enumerate(units)
                       if _HEADING.fullmatch(unit.text.strip())
                       and not in_toc[index] and not in_appendix[index]
                       and not (unit.block.source_location.table_path is not None
                                and unit.block.block_type != "heading")
                       and not _embedded_pdf_word(units, index)}
    candidates = []
    for index in sorted(heading_indices):
        unit = units[index]
        content = _candidate_content(units, index, heading_indices)
        strong = sum(_bibliographic_strength(item.text, extraction.document.citation_style) == 2
                     for item in content)
        weak = sum(_bibliographic_strength(item.text, extraction.document.citation_style) == 1
                   for item in content)
        heading_priority = 2 if "bibliography" in unit.text.casefold() else 4
        # 多页 bibliography 有持续的 author/date 起点；只看前两条会与表格中偶然
        # 出现的 "references" 打平。上限五条足以区分，仍不让篇幅无限主导。
        score = heading_priority + min(strong, 5) * 2 + min(weak, 1)
        if any(_bibliographic_strength(item.text, extraction.document.citation_style) == 2
               for item in content[:4]):
            # 真正的 heading 通常紧接首条书目；表格中的普通 "Reference"
            # 可能只因后文包含大量书目而获得相同总分。
            score += 2
        if not strong and not weak and content:
            score += 1  # A clear heading may precede an incomplete entry.
        if heading_priority == 2 and not strong:
            continue
        candidates.append((score, index, unit, content, strong, weak))

    if not candidates:
        if (extraction.extraction_status is ExtractionStatus.SUCCESS
                and not any(_bibliographic_strength(unit.text, extraction.document.citation_style)
                            for position, unit in enumerate(units)
                            if not in_appendix[position])):
            return ReferenceRegion(ReferenceRegionStatus.CONFIRMED_ABSENT,
                                   evidence=("Complete extracted text has no supported main reference heading or bibliographic region.",)), ()
        identifier = warn("REFERENCE_REGION_UNRESOLVED",
                          "No reliable main reference section could be identified.")
        return ReferenceRegion(ReferenceRegionStatus.AMBIGUOUS,
                               diagnostic_ids=(identifier,)), tuple(diagnostics)

    candidates.sort(key=lambda item: (-item[0], item[1]))
    score, index, heading, content, strong, weak = candidates[0]
    heading_text = _original_heading(heading)
    evidence = (f"heading_pattern:{heading.text.strip()}",
                f"position_unit:{index + 1}/{len(units)}",
                f"bibliographic_signals:{strong} strong, {weak} weak",
                f"content_units:{len(content)}")
    if len(candidates) > 1 and score - candidates[1][0] <= 1:
        # 多个 heading 证据相近时不能强行选一个 References region。
        identifier = warn("COMPETING_REFERENCE_SECTIONS",
                          "Several plausible main reference sections have similar evidence.")
        return ReferenceRegion(ReferenceRegionStatus.AMBIGUOUS,
                               evidence=evidence, diagnostic_ids=(identifier,)), tuple(diagnostics)
    if not content:
        identifier = warn("EMPTY_REFERENCE_HEADING",
                          "A reference heading was found without assessable entries.")
        return ReferenceRegion(ReferenceRegionStatus.AMBIGUOUS, heading_text,
                               heading.block.block_id, evidence=evidence,
                               diagnostic_ids=(identifier,)), tuple(diagnostics)

    affected = any(_UNCERTAIN_FLAGS.intersection(unit.block.quality_flags)
                   for unit in (heading, *content))
    if extraction.extraction_status is ExtractionStatus.PARTIAL:
        heading_page = heading.block.source_location.page_number
        for diag in extraction.diagnostics:
            if diag.code not in _UNCERTAIN_DIAGNOSTICS:
                continue
            page = re.search(r"Physical page (\d+)", diag.message)
            if heading_page is None or page is None or int(page.group(1)) >= heading_page:
                affected = True
                break
    if affected:
        identifier = warn("REFERENCE_REGION_EXTRACTION_UNCERTAIN",
                          "Extraction uncertainty affects the proposed reference region.")
        return ReferenceRegion(ReferenceRegionStatus.AMBIGUOUS, heading_text,
                               heading.block.block_id, evidence=evidence,
                               diagnostic_ids=(identifier,)), tuple(diagnostics)

    spans = tuple(unit.span for unit in content)
    return ReferenceRegion(ReferenceRegionStatus.FOUND, heading_text,
                           heading.block.block_id, spans, evidence), tuple(diagnostics)
