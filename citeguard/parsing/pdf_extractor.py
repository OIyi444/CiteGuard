"""Selectable-text PDF extraction and separate character geometry for Schema 1.0."""

from array import array
from dataclasses import dataclass
from math import isfinite, nan

import pymupdf

from .enums import CitationStyle, DiagnosticSeverity, DocumentFormat, ExtractionStatus
from .locations import BoundingBox, SourceLocation, SourceSpan
from .models import Diagnostic, DocumentExtractionResult, DocumentInfo, TextBlock
from .offsets import CharacterOrigin, OffsetMap
from .validation import validate_extraction_result


MAX_FILE_BYTES = 10 * 1024 * 1024  # Existing upload limit.
MAX_TEXT_CHARS = 5_000_000  # Existing DOCX extractor's internal text bound.
TEXT_FLAGS = (pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES
              & ~pymupdf.TEXT_USE_CID_FOR_UNKNOWN_UNICODE)


class PdfInputError(ValueError):
    """The caller supplied an unsupported PDF input type or metadata."""


@dataclass(frozen=True)
class PdfPageInfo:
    page_index: int
    page_number: int
    rotation: int
    width: float
    height: float


@dataclass(frozen=True)
class PdfSourceRun:
    start_offset: int
    end_offset: int
    line_index: int
    span_index: int


@dataclass(frozen=True)
class PdfGeometryIndex:
    """Compact float32 boxes by raw offset; NaN marks inserted/unmapped text."""

    pages: tuple[PdfPageInfo, ...]
    character_rects: dict[str, array]
    runs: dict[str, tuple[PdfSourceRun, ...]]

    def boxes_for_span(self, span: SourceSpan) -> tuple[BoundingBox, ...]:
        values = self.character_rects[span.block_id]
        if span.start_offset < 0 or span.end_offset > len(values) // 4 or span.end_offset <= span.start_offset:
            raise ValueError("SourceSpan lies outside PDF raw text")
        boxes = []
        for index in range(span.start_offset, span.end_offset):
            x0, y0, x1, y1 = values[index * 4:index * 4 + 4]
            if all(isfinite(value) for value in (x0, y0, x1, y1)):
                boxes.append(BoundingBox(x0, y0, x1, y1))
        return tuple(boxes)


def _read_input(source) -> bytes:
    if isinstance(source, (bytes, bytearray, memoryview)):
        return bytes(source)
    if not callable(getattr(source, "read", None)):
        raise PdfInputError("Expected PDF bytes or a binary file-like input.")
    chunks = []
    total = 0
    while total <= MAX_FILE_BYTES:
        part = source.read(min(65536, MAX_FILE_BYTES + 1 - total))
        if not isinstance(part, (bytes, bytearray, memoryview)):
            raise PdfInputError("Expected PDF bytes or a binary file-like input.")
        if not part:
            break
        chunks.append(bytes(part))
        total += len(part)
    return b"".join(chunks)


def _box(value) -> BoundingBox | None:
    if value is None or len(value) != 4 or not all(isfinite(float(n)) for n in value):
        return None
    x0, y0, x1, y1 = map(float, value)
    return BoundingBox(x0, y0, x1, y1) if x0 < x1 and y0 < y1 else None


def _analysis(raw: str, synthetic: list[bool], block_id: str) -> tuple[str, OffsetMap]:
    text = []
    origins = []
    position = 0
    while position < len(raw):
        start = position
        if raw[position].isspace():
            while position < len(raw) and raw[position].isspace():
                position += 1
            text.append(" ")
        else:
            text.append(raw[position])
            position += 1
        spans = []
        index = start
        while index < position:
            if synthetic[index]:
                index += 1
                continue
            first = index
            while index < position and not synthetic[index]:
                index += 1
            spans.append(SourceSpan(block_id, first, index))
        origins.append(CharacterOrigin(tuple(spans)))
    return "".join(text), OffsetMap(tuple(origins))


def _overlap(a: BoundingBox, b: BoundingBox) -> bool:
    width = min(a.x1, b.x1) - max(a.x0, b.x0)
    height = min(a.y1, b.y1) - max(a.y0, b.y0)
    return width > 1 and height > 1


def _ordered_blocks(blocks: list[dict], width: float) -> tuple[list[dict], tuple[str, ...]]:
    lines = [(block, index, line, _box(line.get("bbox")))
             for block in blocks for index, line in enumerate(block["lines"])]
    line_boxes = [box for _, _, _, box in lines if box is not None]
    midpoint = width / 2
    left = [box for box in line_boxes if box.x1 < midpoint - 10]
    right = [box for box in line_boxes if box.x0 > midpoint + 10]
    columns = any(a.y0 < b.y1 and b.y0 < a.y1 for a in left for b in right)
    if columns:
        blocks = [dict(block, lines=[line], bbox=line.get("bbox"), _line_index=index)
                  for block, index, line, _ in lines]
    positioned = [(block, _box(block.get("bbox"))) for block in blocks]
    valid = [(block, box) for block, box in positioned if box is not None]
    overlap = any(_overlap(a, b) for index, (_, a) in enumerate(valid)
                  for _, b in valid[index + 1:])
    overlap = overlap or any(_overlap(a, b) for index, a in enumerate(line_boxes)
                             for b in line_boxes[index + 1:])
    for _, _, line, _ in lines:
        previous = None
        for span in line["spans"]:
            for character in span["chars"]:
                box = _box(character.get("bbox"))
                if box is not None and previous is not None and box.x0 < previous - 2:
                    overlap = True
                if box is not None:
                    previous = box.x0
    flags = tuple(code for condition, code in ((columns, "READING_ORDER_UNCERTAIN"),
                                               (overlap, "OVERLAPPING_TEXT")) if condition)
    if flags:
        return blocks, flags  # Keep PDF source sequence when visual order is uncertain.
    return sorted(blocks, key=lambda block: (
        (_box(block.get("bbox")) or BoundingBox(0, 0, 1, 1)).y0,
        (_box(block.get("bbox")) or BoundingBox(0, 0, 1, 1)).x0,
        block["_index"])), flags


def extract_pdf_with_geometry(source, *, document_id: str, filename: str,
                              citation_style: CitationStyle) -> tuple[DocumentExtractionResult, PdfGeometryIndex]:
    """Return the Step 0 result and a separate exact raw-character geometry index."""
    if (not isinstance(document_id, str) or not document_id.strip()
            or not isinstance(filename, str) or not filename.strip()
            or not isinstance(citation_style, CitationStyle)):
        raise PdfInputError("Document ID, filename, and selected citation style are required.")
    diagnostics = []
    pages = []
    rects = {}
    runs = {}

    def diagnostic(code, message, severity=DiagnosticSeverity.WARNING):
        diagnostics.append(Diagnostic(f"diag{len(diagnostics) + 1:04d}", "pdf_extraction",
                                      severity, code, message, document_id))

    def result(status, blocks=(), page_count=None):
        if status is ExtractionStatus.FAILED:
            rects.clear()
            runs.clear()
        extracted = DocumentExtractionResult(
            DocumentInfo(document_id, filename, DocumentFormat.PDF, citation_style, page_count),
            status, tuple(blocks), tuple(diagnostics))
        validate_extraction_result(extracted)
        return extracted, PdfGeometryIndex(tuple(pages), rects, runs)

    try:
        data = _read_input(source)
    except OSError:
        diagnostic("READ_ERROR", "The PDF input could not be read.", DiagnosticSeverity.ERROR)
        return result(ExtractionStatus.FAILED)
    if len(data) > MAX_FILE_BYTES:
        diagnostic("FILE_TOO_LARGE", "The PDF exceeds the existing 10 MB upload limit.",
                   DiagnosticSeverity.ERROR)
        return result(ExtractionStatus.FAILED)
    if not data.startswith(b"%PDF-"):
        diagnostic("INVALID_PDF", "The input is not a readable PDF package.", DiagnosticSeverity.ERROR)
        return result(ExtractionStatus.FAILED)
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except (pymupdf.FileDataError, pymupdf.EmptyFileError, RuntimeError, ValueError):
        diagnostic("INVALID_PDF", "The PDF is invalid or unreadable.", DiagnosticSeverity.ERROR)
        return result(ExtractionStatus.FAILED)

    blocks = []
    image_only_pages = []
    try:
        page_count = document.page_count
        if document.needs_pass:
            diagnostic("ENCRYPTED_PDF", "The PDF requires a password and cannot be extracted.",
                       DiagnosticSeverity.ERROR)
            return result(ExtractionStatus.FAILED, page_count=page_count or None)
        if page_count == 0:
            diagnostic("NO_PAGES", "The PDF contains no pages.", DiagnosticSeverity.ERROR)
            return result(ExtractionStatus.FAILED)
        total_chars = 0
        for page_index in range(page_count):
            try:
                page = document.load_page(page_index)
            except (pymupdf.FileDataError, RuntimeError, ValueError):
                diagnostic("PAGE_UNREADABLE", f"Physical page {page_index + 1} could not be opened.")
                continue
            pages.append(PdfPageInfo(page_index, page_index + 1, page.rotation,
                                     float(page.cropbox.width), float(page.cropbox.height)))
            try:
                raw = page.get_text("rawdict", flags=TEXT_FLAGS, sort=False)
                images = page.get_image_info(hashes=False)
            except (RuntimeError, ValueError):
                diagnostic("PAGE_UNREADABLE", f"Physical page {page_index + 1} could not be extracted.")
                continue
            source_blocks = [dict(item, _index=index) for index, item in enumerate(raw["blocks"])
                             if item.get("type") == 0 and item.get("lines")]
            ordered, layout_flags = _ordered_blocks(source_blocks, float(page.cropbox.width))
            for code in layout_flags:
                diagnostic(code, f"Physical page {page_index + 1} has uncertain text order: {code}.")
            page_start = len(blocks)
            for source_block in ordered:
                block_id = f"tb{len(blocks) + 1:06d}"
                characters = []
                synthetic = []
                coordinates = array("f")
                source_runs = []
                line_boxes = []
                bad_geometry = False
                for local_line_index, line in enumerate(source_block["lines"]):
                    line_index = source_block.get("_line_index", local_line_index)
                    if characters:
                        characters.append("\n")
                        synthetic.append(True)
                        coordinates.extend((nan, nan, nan, nan))
                    line_start = len(characters)
                    for span_index, span in enumerate(line["spans"]):
                        span_start = len(characters)
                        for char in span["chars"]:
                            value = char.get("c", "")
                            box = _box(char.get("bbox"))
                            for character in value:
                                characters.append(character)
                                synthetic.append(bool(char.get("synthetic", False)))
                                if box is None:
                                    coordinates.extend((nan, nan, nan, nan))
                                    bad_geometry = True
                                else:
                                    coordinates.extend((box.x0, box.y0, box.x1, box.y1))
                        if len(characters) > span_start:
                            source_runs.append(PdfSourceRun(span_start, len(characters),
                                                            line_index, span_index))
                    if len(characters) > line_start:
                        line_box = _box(line.get("bbox"))
                        if line_box is not None:
                            line_boxes.append(line_box)
                        else:
                            bad_geometry = True
                raw_text = "".join(characters)
                if not raw_text.strip():
                    continue
                total_chars += len(raw_text)
                if total_chars > MAX_TEXT_CHARS:
                    diagnostic("TEXT_LIMIT", "The PDF contains too much text to process.",
                               DiagnosticSeverity.ERROR)
                    return result(ExtractionStatus.FAILED, page_count=page_count)
                analysis_text, offset_map = _analysis(raw_text, synthetic, block_id)
                if "\ufffd" in raw_text:
                    diagnostic("UNRELIABLE_UNICODE", f"Physical page {page_index + 1} contains replacement text.")
                if bad_geometry:
                    diagnostic("GEOMETRY_UNCERTAIN", f"Physical page {page_index + 1} has incomplete character geometry.")
                location = SourceLocation(DocumentFormat.PDF, page_index=page_index,
                                          page_number=page_index + 1,
                                          source_block_index=source_block["_index"],
                                          source_line_index=source_block.get("_line_index"),
                                          bounding_boxes=tuple(line_boxes))
                flags = list(layout_flags)
                if "\ufffd" in raw_text:
                    flags.append("UNRELIABLE_UNICODE")
                if bad_geometry:
                    flags.append("GEOMETRY_UNCERTAIN")
                blocks.append(TextBlock(block_id, len(blocks), "text", raw_text, analysis_text,
                                        location, offset_map, tuple(flags)))
                rects[block_id] = coordinates
                runs[block_id] = tuple(source_runs)
            if images and len(blocks) == page_start:
                image_only_pages.append(page_index + 1)
                diagnostic("IMAGE_ONLY_PAGE", f"Physical page {page_index + 1} has images but no selectable text.")
            elif images:
                diagnostic("IMAGE_SKIPPED", f"Physical page {page_index + 1} includes an image outside text extraction.",
                           DiagnosticSeverity.INFO)
        if not blocks:
            if image_only_pages:
                diagnostic("IMAGE_ONLY_PDF", "The PDF has no usable selectable text; OCR is unsupported.",
                           DiagnosticSeverity.ERROR)
            else:
                diagnostic("NO_USABLE_TEXT", "The PDF contains no usable selectable text.",
                           DiagnosticSeverity.ERROR)
            return result(ExtractionStatus.FAILED, page_count=page_count)
        status = (ExtractionStatus.PARTIAL if any(d.severity is not DiagnosticSeverity.INFO
                                                for d in diagnostics) else ExtractionStatus.SUCCESS)
        return result(status, blocks, page_count)
    finally:
        document.close()


def extract_pdf(source, *, document_id: str, filename: str,
                citation_style: CitationStyle) -> DocumentExtractionResult:
    """Return only the unchanged Step 0 extraction contract."""
    return extract_pdf_with_geometry(source, document_id=document_id, filename=filename,
                                     citation_style=citation_style)[0]
