"""Original document positions; no positions are inferred here."""

from dataclasses import dataclass

from .enums import DocumentFormat


@dataclass(frozen=True, slots=True)
class SourceSpan:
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
