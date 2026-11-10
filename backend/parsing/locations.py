"""Define DOCX/PDF source locations and SourceSpans for traceable evidence. / 定义 DOCX/PDF 原文位置，供解析与检查追溯证据。"""

from dataclasses import dataclass

from .enums import DocumentFormat


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """Mark a half-open range in one TextBlock.raw_text. / 标记单个 TextBlock 原文中左闭右开的字符范围。"""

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
    """Store a DOCX logical path or PDF physical page and geometry. / 储存 DOCX 逻辑路径或 PDF 物理页及文字位置。"""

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
