"""Large DOCX provenance and memory regression for Step 1 on Python 3.12."""

from io import BytesIO
import tracemalloc

from docx import Document

from citeguard.parsing import CitationStyle, ExtractionStatus, extract_docx, validate_extraction_result


def test_hundred_thousand_characters_keep_provenance_with_bounded_allocation():
    document = Document()
    document.add_paragraph("A" * 100_000)
    stream = BytesIO()
    document.save(stream)
    tracemalloc.start()
    try:
        result = extract_docx(stream.getvalue(), document_id="long-doc",
                              filename="long.docx", citation_style=CitationStyle.APA7)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert result.extraction_status is ExtractionStatus.SUCCESS
    block = result.text_blocks[0]
    assert len(block.offset_map.origins) == 100_000
    for index in (0, 49_999, 99_999):
        span = block.offset_map.origins[index].source_spans[0]
        assert (span.block_id, span.start_offset, span.end_offset) == (block.block_id, index, index + 1)
    validate_extraction_result(result)
    assert peak < 23 * 1024 * 1024
