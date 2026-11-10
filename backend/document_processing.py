"""Run extraction and citation/reference parsing outside Flask and MySQL. / 在 Flask 与 MySQL 外运行文字提取和引用解析。

Input is document bytes, name, CitationStyle and document_id; matching consumes
the returned ParsingResult later. / 输入为文件内容、名称、格式及 ID；后续 Matching 使用返回的 ParsingResult。
"""

import os

from .parsing.docx_extractor import extract_docx
from .parsing.citation_detector import detect_citations
from .parsing.enums import CitationStyle
from .parsing.models import ParsingResult
from .parsing.reference_entry_segmenter import build_reference_parsing_result
from .parsing.reference_metadata_parser import parse_reference_metadata
from .parsing.validation import validate_extraction_result


def process_document(data: bytes, filename: str, citation_style: CitationStyle,
                     document_id: str) -> ParsingResult:
    """Process DOCX or selectable-text PDF into a validated ParsingResult. / 将 DOCX 或可选文字 PDF 处理成已验证的 ParsingResult。"""
    extension = os.path.splitext(filename)[1].lower()
    if extension == ".docx":
        extraction = extract_docx(data, document_id=document_id, filename=filename,
                                  citation_style=citation_style)
    elif extension == ".pdf":
        # Import PDF support only when needed so DOCX and Flask can start without it. / 仅处理 PDF 时加载依赖，使 DOCX 与 Flask 不受 PDF 依赖缺失影响。
        from .parsing.pdf_extractor import extract_pdf
        extraction = extract_pdf(data, document_id=document_id, filename=filename,
                                 citation_style=citation_style)
    else:
        raise ValueError("Expected a DOCX or PDF filename.")
    validate_extraction_result(extraction)
    return detect_citations(parse_reference_metadata(build_reference_parsing_result(extraction)))
