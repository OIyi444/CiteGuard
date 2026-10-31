"""Synthetic Step 2 PDF scenarios; these are not annotated Ground Truth."""

from io import BytesIO
from pathlib import Path
from struct import pack
from zlib import compress, crc32

import pymupdf
import pytest
from reportlab.pdfgen import canvas

from citeguard.parsing import (
    CitationStyle, DocumentExtractionResult, DocumentFormat, ExtractionStatus,
    ReferenceRegion, ReferenceRegionStatus, ParsingResult, SourceSpan,
    dumps, loads, validate_extraction_result, validate_parsing_result,
)
from citeguard.parsing.pdf_extractor import PdfInputError, extract_pdf, extract_pdf_with_geometry


def make_pdf(pages):
    document = pymupdf.open()
    for commands in pages:
        page = document.new_page(width=600, height=800)
        for x, y, value in commands:
            page.insert_text((x, y), value, fontsize=12)
    data = document.tobytes()
    document.close()
    return data


def run(data, style=CitationStyle.APA7):
    return extract_pdf(data, document_id="pdf-1", filename="paper.pdf", citation_style=style)


def texts(result):
    return [block.raw_text for block in result.text_blocks]


def tiny_png():
    def part(name, payload):
        return pack("!I", len(payload)) + name + payload + pack("!I", crc32(name + payload))
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", pack("!2I5B", 1, 1, 8, 2, 0, 0, 0))
            + part(b"IDAT", compress(b"\x00\x00\x00\x00")) + part(b"IEND", b""))


def test_s2_t01_single_column_order_uses_geometry():
    data = make_pdf([[(40, 200, "Second"), (40, 100, "First")]])
    result = run(data)
    assert result.extraction_status is ExtractionStatus.SUCCESS
    assert texts(result) == ["First", "Second"]
    assert [b.order_index for b in result.text_blocks] == [0, 1]


def test_s2_t02_multiple_physical_pages():
    result = run(make_pdf([[(40, 100, "Page one")], [(40, 100, "Page two")]]))
    assert result.document.page_count == 2
    assert [(b.source_location.page_index, b.source_location.page_number)
            for b in result.text_blocks] == [(0, 1), (1, 2)]


def test_s2_t03_printed_page_number_does_not_replace_physical_number():
    result = run(make_pdf([[(40, 100, "ii")], [(40, 100, "2")],
                           [(40, 100, "4")], [(40, 100, "Reference text")]]))
    assert result.text_blocks[-1].source_location.page_number == 4
    assert texts(result)[:3] == ["ii", "2", "4"]


def test_s2_t04_several_spans_complete_one_text_block():
    stream = BytesIO()
    sheet = canvas.Canvas(stream)
    word = sheet.beginText(40, 700)
    word.setFont("Helvetica", 12)
    word.textOut("Lee ")
    word.setFont("Helvetica-Bold", 12)
    word.textOut("(2022)")
    sheet.drawText(word)
    sheet.save()
    data = stream.getvalue()
    result, geometry = extract_pdf_with_geometry(data, document_id="pdf-1",
                                                  filename="paper.pdf", citation_style=CitationStyle.APA7)
    assert texts(result) == ["Lee (2022)"]
    assert len(geometry.boxes_for_span(SourceSpan(result.text_blocks[0].block_id, 0, 3))) == 3
    assert len(geometry.runs[result.text_blocks[0].block_id]) >= 2
    assert {run.span_index for run in geometry.runs[result.text_blocks[0].block_id]} >= {0, 1}


def test_s2_t05_unicode_punctuation_and_accented_name():
    stream = BytesIO()
    sheet = canvas.Canvas(stream)
    sheet.drawString(40, 700, "Caf\u00e9 O\u2019Neil \u2013 [1] & DOI")
    sheet.save()
    result = run(stream.getvalue())
    assert texts(result) == ["Caf\u00e9 O\u2019Neil \u2013 [1] & DOI"]


def test_s2_t06_same_text_on_different_pages_has_distinct_locations():
    result = run(make_pdf([[(40, 100, "Lee 2022")], [(40, 100, "Lee 2022")]]))
    assert len(result.text_blocks) == 2
    assert result.text_blocks[0].block_id != result.text_blocks[1].block_id
    assert [b.source_location.page_number for b in result.text_blocks] == [1, 2]


def test_s2_t07_same_text_twice_on_page_is_not_deduplicated():
    result = run(make_pdf([[(40, 100, "Same"), (40, 200, "Same")]]))
    assert texts(result) == ["Same", "Same"]
    assert result.text_blocks[0].source_location.source_block_index != result.text_blocks[1].source_location.source_block_index


def test_s2_t08_multiline_block_has_more_than_one_region():
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((40, 100), "First line\nSecond line")
    result = run(document.tobytes())
    assert texts(result) == ["First line\nSecond line"]
    assert len(result.text_blocks[0].source_location.bounding_boxes) == 2


def test_s2_t09_two_columns_are_not_silently_called_reliable():
    data = make_pdf([[(40, 100, "Left top"), (340, 100, "Right top"),
                      (40, 200, "Left bottom"), (340, 200, "Right bottom")]])
    result = run(data)
    assert set(texts(result)) == {"Left top", "Left bottom", "Right top", "Right bottom"}
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert any(d.code == "READING_ORDER_UNCERTAIN" for d in result.diagnostics)


def test_s2_t10_overlapping_regions_are_flagged():
    data = make_pdf([[(40, 100, "First overlap"), (45, 100, "Second overlap")]])
    result = run(data)
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert any(d.code == "OVERLAPPING_TEXT" for d in result.diagnostics)


def test_s2_t11_rotated_page_keeps_physical_page_and_unrotated_coordinates():
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 100), "Rotated")
    page.set_rotation(90)
    result, geometry = extract_pdf_with_geometry(document.tobytes(), document_id="pdf-1",
                                                  filename="paper.pdf", citation_style=CitationStyle.APA7)
    assert result.text_blocks[0].source_location.page_number == 1
    assert geometry.pages[0].rotation == 90
    assert geometry.pages[0].width == 600 and geometry.pages[0].height == 800
    assert result.text_blocks[0].source_location.bounding_boxes[0].x0 < 60


def test_s2_t12_normal_text_with_image_stays_usable():
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((40, 100), "Text next to figure")
    page.insert_image(pymupdf.Rect(200, 200, 240, 240), stream=tiny_png())
    result = run(document.tobytes())
    assert texts(result) == ["Text next to figure"]
    assert result.extraction_status is ExtractionStatus.SUCCESS
    assert any(d.code == "IMAGE_SKIPPED" for d in result.diagnostics)


def test_s2_t13_image_only_pdf_fails_without_ocr():
    document = pymupdf.open()
    page = document.new_page()
    page.insert_image(pymupdf.Rect(40, 40, 100, 100), stream=tiny_png())
    result = run(document.tobytes())
    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.text_blocks == ()
    assert any(d.code == "IMAGE_ONLY_PDF" for d in result.diagnostics)


def test_s2_t14_text_page_plus_image_only_page_is_partial():
    document = pymupdf.open()
    document.new_page().insert_text((40, 100), "Readable")
    document.new_page().insert_image(pymupdf.Rect(40, 40, 100, 100), stream=tiny_png())
    result = run(document.tobytes())
    assert texts(result) == ["Readable"]
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert any(d.code == "IMAGE_ONLY_PAGE" and "2" in d.message for d in result.diagnostics)


def test_s2_t15_corrupted_pdf_is_controlled_failure():
    result = run(b"%PDF-1.7\nnot a real xref")
    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.diagnostics[0].code == "INVALID_PDF"


def test_s2_t16_inaccessible_encrypted_pdf_is_controlled_failure():
    document = pymupdf.open()
    document.new_page().insert_text((40, 100), "Secret")
    data = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                            owner_pw="owner", user_pw="user")
    result = run(data)
    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.text_blocks == ()
    assert any(d.code == "ENCRYPTED_PDF" for d in result.diagnostics)


def test_s2_t17_blank_pdf_has_no_usable_text():
    document = pymupdf.open()
    document.new_page()
    result = run(document.tobytes())
    assert result.extraction_status is ExtractionStatus.FAILED
    assert any(d.code == "NO_USABLE_TEXT" for d in result.diagnostics)
    assert not any(d.code == "IMAGE_ONLY_PDF" for d in result.diagnostics)


def test_s2_t18_analysis_whitespace_has_valid_raw_mapping():
    result = run(make_pdf([[(40, 100, "A  B")]]))
    block = result.text_blocks[0]
    assert block.raw_text == "A  B"
    assert block.analysis_text == "A B"
    assert block.offset_map.origins[1].source_spans == (SourceSpan(block.block_id, 1, 3),)


def test_s2_t19_substring_maps_to_character_boxes_not_whole_block_box():
    data = make_pdf([[(40, 100, "Lee (2022) wrote this")]])
    result, geometry = extract_pdf_with_geometry(data, document_id="pdf-1",
                                                  filename="paper.pdf", citation_style=CitationStyle.APA7)
    block = result.text_blocks[0]
    boxes = geometry.boxes_for_span(SourceSpan(block.block_id, 0, 3))
    assert len(boxes) == 3
    assert boxes[0].x0 >= 40 and boxes[-1].x1 < block.source_location.bounding_boxes[0].x1
    assert geometry.runs[block.block_id][0].line_index == 0


def test_s2_t20_multiline_range_returns_only_its_line_boxes():
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((40, 100), "First\nSecond")
    result, geometry = extract_pdf_with_geometry(document.tobytes(), document_id="pdf-1",
                                                  filename="paper.pdf", citation_style=CitationStyle.APA7)
    block = result.text_blocks[0]
    assert len(block.source_location.bounding_boxes) == 2
    first = geometry.boxes_for_span(SourceSpan(block.block_id, 0, 5))
    second = geometry.boxes_for_span(SourceSpan(block.block_id, 6, 12))
    assert len(first) == 5 and len(second) == 6
    assert max(box.y1 for box in first) < min(box.y0 for box in second)
    assert block.offset_map.origins[5].source_spans == ()  # inserted line separator


@pytest.mark.parametrize("data", [b"not a pdf", b"PK\x03\x04word file", b""])
def test_s2_t21_wrong_content_rejected_without_extension_trust(data):
    assert run(data).extraction_status is ExtractionStatus.FAILED


def test_s2_t22_same_pdf_has_deterministic_result():
    data = make_pdf([[(40, 100, "Stable text")]])
    assert run(data) == run(data)


def test_s2_t23_result_passes_step0_validator_and_handoff():
    result = run(make_pdf([[(40, 100, "[1] source-like text")]]), CitationStyle.IEEE)
    validate_extraction_result(result)
    assert result.document.file_type is DocumentFormat.PDF
    handoff = ParsingResult("1.0", result.document, result.extraction_status,
                            result.text_blocks, ReferenceRegion(ReferenceRegionStatus.AMBIGUOUS),
                            (), (), (), result.diagnostics)
    validate_parsing_result(handoff)


def test_s2_t24_json_round_trip():
    result = run(make_pdf([[(40, 100, "Citation [1]")]]))
    assert loads(dumps(result), DocumentExtractionResult) == result


def test_s2_t25_many_pages_remain_ordered_without_arbitrary_cutoff():
    result = run(make_pdf([[(40, 100, f"Page {i}")] for i in range(25)]))
    assert result.document.page_count == 25
    assert len(result.text_blocks) == 25
    assert [b.source_location.page_number for b in result.text_blocks] == list(range(1, 26))


def test_s2_t26_repeated_header_footer_text_is_preserved():
    pages = [[(40, 40, "Journal header"), (40, 100, f"Body {i}"), (40, 760, "Footer")]
             for i in range(2)]
    result = run(make_pdf(pages))
    assert texts(result).count("Journal header") == 2
    assert texts(result).count("Footer") == 2
    assert len({b.block_id for b in result.text_blocks}) == 6


def test_s2_t27_page_boundary_does_not_merge_citation_like_text():
    result = run(make_pdf([[(40, 760, "(Lee,")], [(40, 50, "2022)")]]))
    assert texts(result) == ["(Lee,", "2022)"]
    assert [b.source_location.page_number for b in result.text_blocks] == [1, 2]


def test_s2_t28_replacement_unicode_is_diagnosed(monkeypatch):
    original_get_text = pymupdf.Page.get_text

    def unreadable_character(page, *args, **kwargs):
        content = original_get_text(page, *args, **kwargs)
        content["blocks"][0]["lines"][0]["spans"][0]["chars"][0]["c"] = "\ufffd"
        return content

    monkeypatch.setattr(pymupdf.Page, "get_text", unreadable_character)
    result = run(make_pdf([[(40, 100, "Caf")]]))
    assert "\ufffd" in result.text_blocks[0].raw_text
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert any(d.code == "UNRELIABLE_UNICODE" for d in result.diagnostics)


def test_unsupported_python_input_is_rejected():
    with pytest.raises(PdfInputError):
        extract_pdf("paper.pdf", document_id="pdf-1", filename="paper.pdf",
                    citation_style=CitationStyle.APA7)


def test_binary_stream_is_accepted():
    data = make_pdf([[(40, 100, "From stream")]])
    assert texts(run(BytesIO(data))) == ["From stream"]


def test_valid_pdf_content_is_accepted_with_non_pdf_filename():
    result = extract_pdf(make_pdf([[(40, 100, "Real PDF")]]), document_id="pdf-1",
                         filename="misnamed.bin", citation_style=CitationStyle.APA7)
    assert result.extraction_status is ExtractionStatus.SUCCESS
    assert texts(result) == ["Real PDF"]


def test_saved_synthetic_pdf_fixture_has_expected_pages_and_text():
    fixture = Path(__file__).parents[1] / "fixtures" / "pdf" / "sample_ordered.pdf"
    result = run(fixture.read_bytes())
    assert result.extraction_status is ExtractionStatus.SUCCESS
    assert texts(result) == ["Introduction", "Lee (2022) reported a finding.",
                             "References", "Lee, A. (2022). Example study."]
    assert [b.source_location.page_number for b in result.text_blocks] == [1, 1, 2, 2]


def test_failed_text_limit_does_not_expose_orphaned_geometry(monkeypatch):
    import citeguard.parsing.pdf_extractor as module

    monkeypatch.setattr(module, "MAX_TEXT_CHARS", 5)
    result, geometry = extract_pdf_with_geometry(
        make_pdf([[(40, 100, "Four"), (40, 200, "Five")]]),
        document_id="pdf-1", filename="paper.pdf", citation_style=CitationStyle.APA7)
    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.text_blocks == ()
    assert geometry.character_rects == {}
    assert geometry.runs == {}


def test_unreadable_later_page_preserves_earlier_text(monkeypatch):
    original_load = pymupdf.Document.load_page

    def fail_second_page(document, index):
        if index == 1:
            raise pymupdf.FileDataError("damaged page object")
        return original_load(document, index)

    monkeypatch.setattr(pymupdf.Document, "load_page", fail_second_page)
    result = run(make_pdf([[(40, 100, "Readable")], [(40, 100, "Unavailable")]]))
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert texts(result) == ["Readable"]
    assert any(d.code == "PAGE_UNREADABLE" and "2" in d.message for d in result.diagnostics)
