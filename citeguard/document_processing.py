"""Flask-independent Step 0-3 processing of one in-memory upload."""

import os

from .parsing.docx_extractor import extract_docx
from .parsing.enums import CitationStyle
from .parsing.models import ParsingResult
from .parsing.reference_entry_segmenter import build_reference_parsing_result
from .parsing.validation import validate_extraction_result


def process_document(data: bytes, filename: str, citation_style: CitationStyle,
                     document_id: str) -> ParsingResult:
    """Return the validated Schema 1.0 result without checking citations."""
    extension = os.path.splitext(filename)[1].lower()
    if extension == ".docx":
        extraction = extract_docx(data, document_id=document_id, filename=filename,
                                  citation_style=citation_style)
    elif extension == ".pdf":
        # Keep DOCX and the existing Flask startup usable without the optional PDF runtime.
        from .parsing.pdf_extractor import extract_pdf
        extraction = extract_pdf(data, document_id=document_id, filename=filename,
                                 citation_style=citation_style)
    else:
        raise ValueError("Expected a DOCX or PDF filename.")
    validate_extraction_result(extraction)
    return build_reference_parsing_result(extraction)
