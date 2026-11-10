"""Define Schema 1.0 status and type enums used by the data contract. / 定义 Schema 1.0 数据契约中的状态与类型 Enum。"""

from enum import Enum


class DocumentFormat(str, Enum):
    DOCX = "DOCX"
    PDF = "PDF"


class CitationStyle(str, Enum):
    APA7 = "APA7"
    IEEE = "IEEE"


class ExtractionStatus(str, Enum):
    SUCCESS = "SUCCESS"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class ReferenceRegionStatus(str, Enum):
    FOUND = "FOUND"
    CONFIRMED_ABSENT = "CONFIRMED_ABSENT"
    AMBIGUOUS = "AMBIGUOUS"


class SegmentationStatus(str, Enum):
    CONFIDENT = "CONFIDENT"
    AMBIGUOUS = "AMBIGUOUS"


class CitationDetectionStatus(str, Enum):
    RECOGNISED = "RECOGNISED"
    AMBIGUOUS = "AMBIGUOUS"
    REJECTED = "REJECTED"


class ReferenceParseStatus(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    UNRESOLVED = "UNRESOLVED"


class SourceType(str, Enum):
    JOURNAL_ARTICLE = "JOURNAL_ARTICLE"
    BOOK = "BOOK"
    BOOK_CHAPTER = "BOOK_CHAPTER"
    CONFERENCE_PAPER = "CONFERENCE_PAPER"
    WEBPAGE = "WEBPAGE"
    OTHER = "OTHER"
    UNRESOLVED = "UNRESOLVED"


class SourceTypeStatus(str, Enum):
    SUPPORTED = "SUPPORTED"
    UNCERTAIN = "UNCERTAIN"
    UNRESOLVED = "UNRESOLVED"


class FieldStatus(str, Enum):
    PRESENT = "PRESENT"
    ABSENT = "ABSENT"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    UNRESOLVED = "UNRESOLVED"


class DiagnosticSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
