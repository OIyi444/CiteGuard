"""Proposed CiteGuard Step 0 parsing contract, schema version 1.0."""

from .enums import (CitationDetectionStatus, CitationStyle, DiagnosticSeverity,
                    DocumentFormat, ExtractionStatus, FieldStatus,
                    ReferenceParseStatus, ReferenceRegionStatus,
                    SegmentationStatus, SourceType, SourceTypeStatus)
from .locations import BoundingBox, SourceLocation, SourceSpan
from .docx_extractor import DocxInputError, extract_docx
from .models import (CitationGroup, CitationOccurrence, Diagnostic,
                     DocumentExtractionResult, DocumentInfo, ParsedField,
                     ParsedReference, ParsingResult, ReferenceEntry,
                     ReferenceRegion, TextBlock)
from .offsets import CharacterOrigin, LogicalTextWindow, OffsetMap
from .serialization import dumps, loads
from .validation import (ContractValidationError, validate_extraction_result,
                         validate_logical_text_window, validate_parsing_result)

__all__ = [name for name in globals() if not name.startswith("_")]
