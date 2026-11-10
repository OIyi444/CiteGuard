"""Turn a reference region into ordered source-text units with SourceSpans. / 将文献区域整理成有序的原文单位并保留每段 SourceSpan。"""

from dataclasses import dataclass

from .locations import SourceSpan
from .models import DocumentExtractionResult, TextBlock


@dataclass(frozen=True)
class ReferenceTextUnit:
    block: TextBlock
    span: SourceSpan
    text: str


def text_units(extraction: DocumentExtractionResult) -> tuple[ReferenceTextUnit, ...]:
    units = []
    for block in sorted(extraction.text_blocks, key=lambda item: item.order_index):
        offset = 0
        for line in block.raw_text.splitlines(keepends=True):
            start = offset + len(line) - len(line.lstrip())
            end = offset + len(line.rstrip())
            if start < end:
                units.append(ReferenceTextUnit(block, SourceSpan(block.block_id, start, end),
                                               block.raw_text[start:end]))
            offset += len(line)
    return tuple(units)


def region_units(extraction: DocumentExtractionResult, spans: tuple[SourceSpan, ...]
                 ) -> tuple[ReferenceTextUnit, ...]:
    blocks = {block.block_id: block for block in extraction.text_blocks}
    ordered = sorted(spans, key=lambda span: (blocks[span.block_id].order_index, span.start_offset))
    return tuple(ReferenceTextUnit(blocks[span.block_id], span,
                                   blocks[span.block_id].raw_text[span.start_offset:span.end_offset])
                 for span in ordered)
