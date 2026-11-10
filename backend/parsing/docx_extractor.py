"""Extract DOCX body text into Step 0 TextBlocks with SourceSpans. / 将 DOCX 正文提取为带 SourceSpan 的 TextBlock。

Check ZIP safety limits first; unsupported content remains diagnostic evidence.
/ 先检查 ZIP 安全限制；不支持的内容以 diagnostic 记录，不假装已提取。
"""

from io import BytesIO
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError

from .enums import CitationStyle, DiagnosticSeverity, DocumentFormat, ExtractionStatus
from .locations import SourceLocation, SourceSpan
from .models import Diagnostic, DocumentExtractionResult, DocumentInfo, TextBlock
from .offsets import CharacterOrigin, OffsetMap
from .validation import validate_extraction_result


# Keep DOCX extraction within the existing upload safety limits. / DOCX 提取沿用上传安全限制，不放宽边界。
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_DOCX_ENTRIES = 1000
MAX_DOCX_UNCOMPRESSED = 50 * 1024 * 1024
MAX_TEXT_CHARS = 5_000_000
MAX_TABLE_DEPTH = 10
WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DRAWING_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PICTURE_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"


def _tag(local_name: str) -> str:
    return f"{{{WORD_NS}}}{local_name}"


UNSUPPORTED_BODY = (
    ("TEXT_BOX_OMITTED", {_tag("txbxContent")}, "Text-box content was not extracted."),
    ("REVISION_OMITTED", {_tag("ins"), _tag("del"), _tag("moveFrom"), _tag("moveTo")},
     "Revision-marked content may be missing."),
    ("EMBEDDED_CONTENT_OMITTED", {_tag("pict"), _tag("object"), _tag("altChunk")},
     "Embedded or linked content was not extracted."),
    ("NONSTANDARD_CONTENT_OMITTED", {_tag("sdt"), _tag("smartTag"), _tag("customXml"),
                                      _tag("fldSimple")},
     "Nonstandard Word content may be missing."),
    ("NOTE_CONTENT_OMITTED", {_tag("footnoteReference"), _tag("endnoteReference")},
     "Footnote or endnote content was not extracted."),
)
UNSUPPORTED_TAGS = set().union(*(tags for _, tags, _ in UNSUPPORTED_BODY))


def _plain_image(drawing) -> bool:
    """Recognise an ordinary picture without text-bearing drawing content. / 识别没有文字内容的普通图片。"""

    graphics = [node for node in drawing.iter() if node.tag == f"{{{DRAWING_NS}}}graphicData"]
    return (bool(graphics)
            and all(node.get("uri") == PICTURE_NS
                    and any(child.tag == f"{{{DRAWING_NS}}}blip" for child in node.iter())
                    for node in graphics)
            and not any(node.tag in {_tag("t"), _tag("txbxContent"), f"{{{DRAWING_NS}}}t"}
                        for node in drawing.iter()))


class DocxInputError(ValueError):
    """Signal unsupported extractor input or metadata. / 表示提取器收到不支持的输入或资料。"""


class _InvalidPackage(ValueError):
    pass


class _TextLimit(ValueError):
    pass


def _read_input(source) -> bytes:
    if isinstance(source, (bytes, bytearray, memoryview)):
        return bytes(source)
    if not callable(getattr(source, "read", None)):
        raise DocxInputError("Expected DOCX bytes or binary file-like input.")
    chunks = []
    total = 0
    while total <= MAX_FILE_BYTES:
        part = source.read(min(65536, MAX_FILE_BYTES + 1 - total))
        if not isinstance(part, (bytes, bytearray, memoryview)):
            raise DocxInputError("Expected DOCX bytes or binary file-like input.")
        if not part:
            break
        chunks.append(bytes(part))
        total += len(part)
    return b"".join(chunks)


def _package_parts(data: bytes) -> dict[str, bytes]:
    """Check DOCX ZIP limits before reading diagnostic XML. / 读取诊断 XML 前检查 DOCX ZIP 限制，不直接信任上传文件。"""

    if not data.startswith(b"PK\x03\x04"):
        raise _InvalidPackage("Invalid DOCX package signature.")
    try:
        with ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            names = [item.filename for item in members]
            if (len(members) > MAX_DOCX_ENTRIES
                    or len(names) != len(set(names))
                    or not {"[Content_Types].xml", "_rels/.rels", "word/document.xml"} <= set(names)
                    or any(item.file_size < 0 or item.file_size > MAX_DOCX_UNCOMPRESSED
                           for item in members)
                    or sum(item.file_size for item in members) > MAX_DOCX_UNCOMPRESSED):
                raise _InvalidPackage("Invalid or overly complex DOCX package.")
            if archive.testzip() is not None:
                raise _InvalidPackage("Damaged DOCX package.")
            return {name: archive.read(name) for name in names
                    if name == "word/document.xml"
                    or (name.startswith(("word/header", "word/footer")) and name.endswith(".xml"))}
    except (BadZipFile, RuntimeError, EOFError, OSError, ZlibError) as error:
        raise _InvalidPackage("Unreadable DOCX package.") from error


def _analysis_with_origins(raw_text: str, block_id: str) -> tuple[str, OffsetMap]:
    """Record raw offsets during whitespace normalisation so SourceSpans remain traceable. / 标准化空白时逐字记录原文 offset，保留可回查的 SourceSpan。"""

    analysis = []
    origins = []
    position = 0
    while position < len(raw_text):
        start = position
        if raw_text[position].isspace():
            while position < len(raw_text) and raw_text[position].isspace():
                position += 1
            analysis.append(" ")
        else:
            analysis.append(raw_text[position])
            position += 1
        origins.append(CharacterOrigin((SourceSpan(block_id, start, position),)))
    return "".join(analysis), OffsetMap(tuple(origins))


def _paragraph_text(paragraph: Paragraph) -> str:
    return "".join(item.text for item in paragraph.iter_inner_content())


def _unsupported_codes(parts: dict[str, bytes]) -> list[tuple[str, str]]:
    """Distinguish omitted Word text from ordinary images to avoid needless PARTIAL. / 区分未提取的 Word 文字与普通图片，避免无意义的 PARTIAL。"""

    try:
        body = ElementTree.fromstring(parts["word/document.xml"])
    except ElementTree.ParseError as error:
        raise _InvalidPackage("Unreadable main document XML.") from error
    tags = {node.tag for node in body.iter()}
    found = [(code, message, DiagnosticSeverity.WARNING) for code, markers, message in UNSUPPORTED_BODY
             if tags & markers]
    drawings = [node for node in body.iter() if node.tag == _tag("drawing")]
    if any(_plain_image(node) for node in drawings):
        found.append(("IMAGE_OMITTED", "An ordinary image was skipped; text within images is outside supported extraction.",
                      DiagnosticSeverity.INFO))
    if any(not _plain_image(node) for node in drawings):
        found.append(("EMBEDDED_CONTENT_OMITTED", "Embedded or linked content was not extracted.",
                      DiagnosticSeverity.WARNING))
    header_content = False
    for name, data in parts.items():
        if name == "word/document.xml":
            continue
        try:
            root = ElementTree.fromstring(data)
        except ElementTree.ParseError:
            found.append(("HEADER_FOOTER_UNREADABLE", "A header or footer could not be inspected.",
                          DiagnosticSeverity.WARNING))
            continue
        if any((node.tag in {_tag("t"), _tag("instrText")} and (node.text or "").strip())
               or node.tag in UNSUPPORTED_TAGS for node in root.iter()):
            header_content = True
    if header_content:
        found.append(("HEADER_FOOTER_OMITTED", "Header or footer content was not mixed into the body.",
                      DiagnosticSeverity.WARNING))
    return found


def extract_docx(source, *, document_id: str, filename: str,
                 citation_style: CitationStyle) -> DocumentExtractionResult:
    """Return body TextBlocks and diagnostics under the Step 0 contract. / 返回符合 Step 0 契约的正文 TextBlock 和诊断。

    `source` may be bytes or a binary stream. DOCX has no reliable physical
    page numbers here, so locations use paragraph and table paths.
    """
    if (not isinstance(document_id, str) or not document_id.strip()
            or not isinstance(filename, str) or not filename.strip()
            or not isinstance(citation_style, CitationStyle)):
        raise DocxInputError("Document ID, filename, and selected citation style are required.")
    document_info = DocumentInfo(document_id, filename, DocumentFormat.DOCX, citation_style, None)
    diagnostics = []

    def add_diagnostic(code: str, message: str, severity=DiagnosticSeverity.WARNING) -> None:
        diagnostics.append(Diagnostic(f"diag{len(diagnostics) + 1:04d}", "docx_extraction",
                                      severity, code, message, document_id))

    def result(status: ExtractionStatus, blocks=()) -> DocumentExtractionResult:
        extracted = DocumentExtractionResult(document_info, status, tuple(blocks), tuple(diagnostics))
        validate_extraction_result(extracted)
        return extracted

    try:
        data = _read_input(source)
    except OSError:
        add_diagnostic("READ_ERROR", "The DOCX input could not be read.", DiagnosticSeverity.ERROR)
        return result(ExtractionStatus.FAILED)
    if len(data) > MAX_FILE_BYTES:
        add_diagnostic("FILE_TOO_LARGE", "The DOCX exceeds the existing 10 MB upload limit.",
                       DiagnosticSeverity.ERROR)
        return result(ExtractionStatus.FAILED)
    try:
        parts = _package_parts(data)
        document = Document(BytesIO(data))
        unsupported = _unsupported_codes(parts)
    except (_InvalidPackage, PackageNotFoundError, XMLSyntaxError, BadZipFile,
            KeyError, ValueError, OSError):
        add_diagnostic("INVALID_DOCX", "The DOCX is invalid or unreadable.", DiagnosticSeverity.ERROR)
        return result(ExtractionStatus.FAILED)

    blocks = []
    text_chars = 0

    def visit_paragraph(paragraph: Paragraph, logical_path: str,
                        paragraph_index: int | None, table_path: tuple[int, ...] | None) -> None:
        nonlocal text_chars
        raw_text = _paragraph_text(paragraph)
        if not raw_text.strip():
            return
        text_chars += len(raw_text)
        if text_chars > MAX_TEXT_CHARS:
            raise _TextLimit
        block_id = f"tb{len(blocks) + 1:06d}"
        analysis_text, offset_map = _analysis_with_origins(raw_text, block_id)
        location = SourceLocation(DocumentFormat.DOCX, logical_path=logical_path,
                                  paragraph_index=paragraph_index, table_path=table_path)
        block_type = "heading" if paragraph.style.name.casefold().startswith("heading") else "paragraph"
        flags = ("UNSUPPORTED_INLINE_CONTENT",) if any(
            node.tag in UNSUPPORTED_TAGS or (node.tag == _tag("drawing") and not _plain_image(node))
            for node in paragraph._p.iter()) else ()
        blocks.append(TextBlock(block_id, len(blocks), block_type, raw_text, analysis_text,
                                location, offset_map, flags))

    def visit_table(table: Table, logical_path: str,
                    table_path_prefix: tuple[int, ...], depth: int) -> None:
        if depth > MAX_TABLE_DEPTH:
            add_diagnostic("TABLE_DEPTH_LIMIT", "A nested table was too deep to extract safely.")
            return
        seen_cells = set()
        for row_index, row in enumerate(table.rows):
            for cell_index, cell in enumerate(row.cells):
                # Merged cells can repeat in python-docx row views; avoid duplicate text. / 合并单元格在 row 视图可能重复，需避免重复提取。
                cell_key = cell._tc
                if cell_key in seen_cells:
                    continue
                seen_cells.add(cell_key)
                cell_path = f"{logical_path}/row[{row_index}]/cell[{cell_index}]"
                cell_prefix = table_path_prefix + (row_index, cell_index)
                paragraph_in_cell = 0
                nested_table_index = 0
                for item in cell.iter_inner_content():
                    if isinstance(item, Paragraph):
                        visit_paragraph(item, f"{cell_path}/p[{paragraph_in_cell}]", None,
                                        cell_prefix + (paragraph_in_cell,))
                        paragraph_in_cell += 1
                    elif isinstance(item, Table):
                        visit_table(item, f"{cell_path}/table[{nested_table_index}]",
                                    cell_prefix + (nested_table_index,), depth + 1)
                        nested_table_index += 1

    try:
        body_paragraph_index = 0
        body_table_index = 0
        for body_index, item in enumerate(document.iter_inner_content()):
            if isinstance(item, Paragraph):
                visit_paragraph(item, f"body/block[{body_index}]/p[{body_paragraph_index}]",
                                body_paragraph_index, None)
                body_paragraph_index += 1
            elif isinstance(item, Table):
                visit_table(item, f"body/block[{body_index}]/table[{body_table_index}]",
                            (body_table_index,), 0)
                body_table_index += 1
    except _TextLimit:
        add_diagnostic("TEXT_LIMIT", "The DOCX contains too much text to process.",
                       DiagnosticSeverity.ERROR)
        return result(ExtractionStatus.FAILED)
    except (ValueError, KeyError, IndexError):
        add_diagnostic("STRUCTURE_UNREADABLE", "Part of the DOCX structure could not be read.")

    for code, message, severity in unsupported:
        if code not in {item.code for item in diagnostics}:
            add_diagnostic(code, message, severity)
    if not blocks:
        add_diagnostic("NO_USABLE_TEXT", "The DOCX contains no usable main-body text.",
                       DiagnosticSeverity.ERROR)
        return result(ExtractionStatus.FAILED)
    return result(ExtractionStatus.PARTIAL if any(
        item.severity is not DiagnosticSeverity.INFO for item in diagnostics)
        else ExtractionStatus.SUCCESS, blocks)
