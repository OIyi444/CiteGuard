"""Print reproducible APA/DOCX and IEEE/PDF Step 3 handoff examples."""

import json
from dataclasses import asdict
from pathlib import Path

from citeguard.parsing import CitationStyle
from citeguard.parsing.docx_extractor import extract_docx
from citeguard.parsing.pdf_extractor import extract_pdf
from citeguard.parsing.reference_entry_segmenter import build_reference_parsing_result


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "step3"


def example(filename, style):
    data = (FIXTURES / filename).read_bytes()
    extractor = extract_docx if filename.endswith(".docx") else extract_pdf
    source = extractor(data, document_id=filename, filename=filename, citation_style=style)
    result = build_reference_parsing_result(source)
    region = result.reference_region
    return {"input": filename, "style": style.value,
            "extraction_status": result.extraction_status.value,
            "reference_region": {"status": region.status.value,
                                 "heading_text": region.heading_text,
                                 "heading_block_id": region.heading_block_id,
                                 "content_start": asdict(region.source_spans[0]) if region.source_spans else None,
                                 "content_end": asdict(region.source_spans[-1]) if region.source_spans else None,
                                 "diagnostic_ids": region.diagnostic_ids},
            "entries": [{"reference_id": entry.reference_id, "entry_index": entry.entry_index,
                         "reference_number": entry.reference_number, "raw_text": entry.raw_text,
                         "segmentation_status": entry.segmentation_status.value,
                         "source_spans": [asdict(span) for span in entry.source_spans],
                         "diagnostic_ids": entry.diagnostic_ids}
                        for entry in result.reference_entries],
            "diagnostics": [{"diagnostic_id": item.diagnostic_id, "code": item.code,
                             "severity": item.severity.value} for item in result.diagnostics]}


if __name__ == "__main__":
    print(json.dumps(example("apa_standard.docx", CitationStyle.APA7), indent=2, ensure_ascii=False))
    print(json.dumps(example("ieee_standard.pdf", CitationStyle.IEEE), indent=2, ensure_ascii=False))
