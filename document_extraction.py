"""Extract text for the legacy Flask upload response with file safety checks. / 为旧上传响应安全地提取文字。

backend.document_processing separately produces Schema 1.0 with SourceSpans. / 结构化处理另由 backend.document_processing 产生带 SourceSpan 的结果。
"""

from dataclasses import dataclass
from io import BytesIO
import os
import unicodedata
from zipfile import ZipFile

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader, apply_configuration


MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_DOCX_ENTRIES = 1000
MAX_DOCX_UNCOMPRESSED = 50 * 1024 * 1024
MAX_PDF_PAGES = 500
MAX_PDF_STREAM = 20 * 1024 * 1024
MAX_PAGE_CONTENT = 4 * 1024 * 1024
MAX_TEXT_CHARS = 5_000_000


class ExtractionError(ValueError):
    """Signal a document that cannot be extracted safely. / 表示上传文件无法安全提取。"""


@dataclass(frozen=True)
class ExtractionResult:
    text: str
    document_type: str
    page_count: int | None


def _normalize(text):
    return unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n")).strip()


def _docx_text(data):
    if not data.startswith(b"PK\x03\x04"):
        raise ExtractionError("This DOCX file is invalid or damaged.")

    try:
        with ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            names = [item.filename for item in members]
            if (len(members) > MAX_DOCX_ENTRIES
                    or len(names) != len(set(names))
                    or "[Content_Types].xml" not in names
                    or "_rels/.rels" not in names
                    or "word/document.xml" not in names
                    or any(item.file_size < 0 or item.file_size > MAX_DOCX_UNCOMPRESSED
                           for item in members)
                    or sum(item.file_size for item in members) > MAX_DOCX_UNCOMPRESSED):
                raise ExtractionError("This DOCX file is invalid or too complex to process.")
            if archive.testzip() is not None:
                raise ExtractionError("This DOCX file is invalid or damaged.")

        document = Document(BytesIO(data))
        parts = []
        text_size = 0

        def add(value):
            nonlocal text_size
            value = _normalize(value)
            if value:
                text_size += len(value)
                if text_size > MAX_TEXT_CHARS:
                    raise ExtractionError("This document contains too much text to process.")
                parts.append(value)

        def visit(block, depth=0):
            if depth > 10:
                raise ExtractionError("This DOCX file is too complex to process.")
            if isinstance(block, Paragraph):
                add(block.text)
            elif isinstance(block, Table):
                for row in block.rows:
                    seen = set()
                    for cell in row.cells:
                        cell_id = id(cell._tc)
                        if cell_id in seen:
                            continue
                        seen.add(cell_id)
                        for child in cell.iter_inner_content():
                            visit(child, depth + 1)

        for item in document.iter_inner_content():
            visit(item)
        return "\n".join(parts)
    except ExtractionError:
        raise
    except Exception:
        raise ExtractionError("This DOCX file is invalid or damaged.") from None


def _pdf_text(data):
    if not data.startswith(b"%PDF-"):
        raise ExtractionError("This PDF file is invalid or damaged.")

    try:
        with apply_configuration(
            maximum_declared_stream_length=MAX_PDF_STREAM,
            array_based_stream_maximum_output_length=MAX_PDF_STREAM,
            zlib_maximum_output_length=MAX_PDF_STREAM,
            lzw_maximum_output_length=MAX_PDF_STREAM,
            run_length_maximum_output_length=MAX_PDF_STREAM,
            stream_parsing_work_maximum_count=200_000,
            xform_maximum_invocations_per_extraction=1000,
        ):
            reader = PdfReader(BytesIO(data), strict=True, root_object_recovery_limit=1000)
            if reader.is_encrypted:
                raise ExtractionError("Password-protected PDFs are not supported.")
            page_count = len(reader.pages)
            if not 0 < page_count <= MAX_PDF_PAGES:
                raise ExtractionError("This PDF has too many pages to process.")
            parts = []
            text_size = 0
            for page in reader.pages:
                contents = page.get_contents()
                if contents is not None and len(contents.get_data()) > MAX_PAGE_CONTENT:
                    raise ExtractionError("This PDF is too complex to process.")
                value = _normalize(page.extract_text() or "")
                text_size += len(value)
                if text_size > MAX_TEXT_CHARS:
                    raise ExtractionError("This document contains too much text to process.")
                if value:
                    parts.append(value)
        return "\n".join(parts), page_count
    except ExtractionError:
        raise
    except Exception:
        raise ExtractionError("This PDF file is invalid or too complex to process.") from None


def extract_document(data: bytes, filename: str) -> ExtractionResult:
    """Return legacy extracted text without storing the uploaded document. / 返回旧接口的提取结果，不保存上传原文件。"""
    if not data:
        raise ExtractionError("Choose a non-empty DOCX or PDF file.")
    if len(data) > MAX_FILE_BYTES:
        raise ExtractionError("Choose a file no larger than 10 MB.")

    extension = os.path.splitext(filename)[1].lower()
    if extension == ".docx":
        text = _docx_text(data)
        result = ExtractionResult(text, "DOCX", None)
    elif extension == ".pdf":
        text, pages = _pdf_text(data)
        result = ExtractionResult(text, "PDF", pages)
    else:
        raise ExtractionError("Choose a DOCX or PDF file.")

    if not result.text.strip():
        raise ExtractionError("No selectable text was found. Scanned or image-only PDFs are not supported.")
    return result
