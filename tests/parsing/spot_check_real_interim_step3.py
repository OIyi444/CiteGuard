"""Read-only Step 3 spot check for a separately supplied selectable-text PDF."""

from hashlib import sha256
import json
from pathlib import Path
import sys

from citeguard.parsing import CitationStyle
from citeguard.parsing.pdf_extractor import extract_pdf
from citeguard.parsing.reference_entry_segmenter import build_reference_parsing_result


if __name__ == "__main__":
    path = Path(sys.argv[1])
    data = path.read_bytes()
    extraction = extract_pdf(data, document_id="real-pdf-spot-check",
                             filename=path.name, citation_style=CitationStyle.APA7)
    result = build_reference_parsing_result(extraction)
    blocks = {block.block_id: block for block in result.text_blocks}
    heading = blocks.get(result.reference_region.heading_block_id)
    print(json.dumps({
        "filename": path.name,
        "sha256": sha256(data).hexdigest(),
        "page_count": result.document.page_count,
        "extraction_status": result.extraction_status.value,
        "text_blocks": len(result.text_blocks),
        "reference_region_status": result.reference_region.status.value,
        "heading_text": result.reference_region.heading_text,
        "heading_physical_page": heading.source_location.page_number if heading else None,
        "reference_entries": len(result.reference_entries),
        "step3_diagnostic_codes": [d.code for d in result.diagnostics
                                   if d.module == "reference_section_detection"],
        "reference_pages_with_reading_order_warning": sorted({
            block.source_location.page_number for block in result.text_blocks
            if block.source_location.page_number is not None
            and block.source_location.page_number >= 73
            and "READING_ORDER_UNCERTAIN" in block.quality_flags}),
    }, indent=2, ensure_ascii=False))
