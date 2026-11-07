"""在 Flask 和 MySQL 之外运行提取、参考文献解析与 Citation Detection。

输入为文件 bytes、名称、CitationStyle 和 document_id；Matching 与 Consistency 另行消费返回的 ParsingResult。"""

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
    """处理一份 DOCX 或 selectable-text PDF，返回已验证的 ParsingResult。"""
    extension = os.path.splitext(filename)[1].lower()
    if extension == ".docx":
        extraction = extract_docx(data, document_id=document_id, filename=filename,
                                  citation_style=citation_style)
    elif extension == ".pdf":
        # PDF runtime 缺失时仍允许 DOCX 与现有 Flask 启动；只在处理 PDF 时报告依赖问题。
        from .parsing.pdf_extractor import extract_pdf
        extraction = extract_pdf(data, document_id=document_id, filename=filename,
                                 citation_style=citation_style)
    else:
        raise ValueError("Expected a DOCX or PDF filename.")
    validate_extraction_result(extraction)
    return detect_citations(parse_reference_metadata(build_reference_parsing_result(extraction)))
