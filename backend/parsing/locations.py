"""定义 DOCX/PDF 原文位置及 SourceSpan，供解析和 checking 追溯证据。"""

from dataclasses import dataclass

from .enums import DocumentFormat


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """Half-open [start_offset, end_offset) range in one TextBlock.raw_text."""

    block_id: str
    start_offset: int
    end_offset: int


@dataclass(frozen=True)
class BoundingBox:
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass(frozen=True)
class SourceLocation:
    """DOCX logical paragraph/table path or PDF physical page and text geometry."""

    file_type: DocumentFormat
    logical_path: str | None = None
    paragraph_index: int | None = None
    table_path: tuple[int, ...] | None = None
    page_index: int | None = None
    page_number: int | None = None
    source_block_index: int | None = None
    source_line_index: int | None = None
    bounding_boxes: tuple[BoundingBox, ...] = ()
    pagination_reliable: bool = False
