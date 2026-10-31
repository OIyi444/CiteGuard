"""Synthetic DOCX fixtures for Step 1; these are not annotated pilot results."""

from io import BytesIO
from pathlib import Path
from struct import pack
from zipfile import ZipFile
from zlib import compress, crc32

import pytest
from docx import Document
from docx.document import Document as DocumentClass
from docx.oxml import OxmlElement

from citeguard.parsing import (
    CitationStyle, DocumentExtractionResult, DocumentFormat, ExtractionStatus,
    SourceSpan, dumps, loads, validate_extraction_result,
)
from citeguard.parsing.docx_extractor import DocxInputError, extract_docx


def saved(document):
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def extract(document_or_bytes, *, style=CitationStyle.APA7, filename="sample.docx"):
    data = saved(document_or_bytes) if isinstance(document_or_bytes, DocumentClass) else document_or_bytes
    return extract_docx(data, document_id="doc-1", filename=filename, citation_style=style)


def texts(result):
    return [block.raw_text for block in result.text_blocks]


def test_s1_t01_paragraphs_and_headings_keep_order_and_type():
    document = Document()
    document.add_heading("Introduction", level=1)
    document.add_paragraph("Lee (2022) found a result.")
    document.add_paragraph("References")
    result = extract(document)
    assert result.extraction_status is ExtractionStatus.SUCCESS
    assert texts(result) == ["Introduction", "Lee (2022) found a result.", "References"]
    assert [block.block_type for block in result.text_blocks] == ["heading", "paragraph", "paragraph"]
    assert [block.order_index for block in result.text_blocks] == [0, 1, 2]


def test_s1_t02_runs_are_reconstructed_without_inserted_characters():
    document = Document()
    paragraph = document.add_paragraph()
    for value in ("Lee", " (", "2022", ")"):
        paragraph.add_run(value)
    block = extract(document).text_blocks[0]
    assert block.raw_text == "Lee (2022)"
    assert block.analysis_text == "Lee (2022)"
    assert block.offset_map.origins[5].source_spans == (SourceSpan(block.block_id, 5, 6),)


def test_s1_t03_hyperlink_text_stays_between_surrounding_runs():
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("See ")
    hyperlink = OxmlElement("w:hyperlink")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "Crossref"
    run.append(text)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)
    paragraph.add_run(" (2024).")
    assert extract(document).text_blocks[0].raw_text == "See Crossref (2024)."


def test_s1_t04_paragraph_table_paragraph_sequence_and_paths():
    document = Document()
    document.add_paragraph("Before")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Left"
    table.cell(0, 1).text = "Right"
    document.add_paragraph("After")
    result = extract(document)
    assert texts(result) == ["Before", "Left", "Right", "After"]
    assert [block.block_id for block in result.text_blocks] == ["tb000001", "tb000002", "tb000003", "tb000004"]
    assert result.text_blocks[0].source_location.logical_path == "body/block[0]/p[0]"
    assert result.text_blocks[1].source_location.logical_path == "body/block[1]/table[0]/row[0]/cell[0]/p[0]"
    assert result.text_blocks[1].source_location.table_path == (0, 0, 0, 0)
    assert result.text_blocks[1].source_location.paragraph_index is None
    assert result.text_blocks[3].source_location.paragraph_index == 1
    assert result.text_blocks[3].source_location.logical_path == "body/block[2]/p[1]"


def test_paragraph_between_two_tables_keeps_body_and_table_indexes():
    document = Document()
    document.add_table(rows=1, cols=1).cell(0, 0).text = "First table"
    document.add_paragraph("Between")
    document.add_table(rows=1, cols=1).cell(0, 0).text = "Second table"
    result = extract(document)
    assert texts(result) == ["First table", "Between", "Second table"]
    assert result.text_blocks[1].source_location.logical_path == "body/block[1]/p[0]"
    assert result.text_blocks[2].source_location.table_path == (1, 0, 0, 0)


def test_s1_t05_nested_tables_keep_full_hierarchy():
    document = Document()
    outer = document.add_table(rows=1, cols=2)
    outer.cell(0, 0).text = "Outer"
    nested = outer.cell(0, 1).add_table(rows=1, cols=1)
    nested.cell(0, 0).text = "Inner"
    result = extract(document)
    assert texts(result) == ["Outer", "Inner"]
    inner = result.text_blocks[1]
    assert inner.source_location.table_path == (0, 0, 1, 0, 0, 0, 0)
    assert inner.source_location.logical_path == "body/block[0]/table[0]/row[0]/cell[1]/table[0]/row[0]/cell[0]/p[0]"


@pytest.mark.parametrize("vertical", [False, True])
def test_s1_t06_merged_cell_text_is_emitted_once(vertical):
    document = Document()
    table = document.add_table(rows=2 if vertical else 1, cols=1 if vertical else 2)
    merged = table.cell(0, 0).merge(table.cell(1, 0) if vertical else table.cell(0, 1))
    merged.text = "Merged reference"
    result = extract(document)
    assert texts(result) == ["Merged reference"]


def test_distinct_cells_in_larger_table_are_not_lost_to_identity_reuse():
    document = Document()
    table = document.add_table(rows=10, cols=10)
    for row in range(10):
        for column in range(10):
            table.cell(row, column).text = f"Cell {row}-{column}"
    result = extract(document)
    assert texts(result) == [f"Cell {row}-{column}" for row in range(10) for column in range(10)]
    assert result.extraction_status is ExtractionStatus.SUCCESS


def test_s1_t07_docx_page_number_is_not_estimated():
    document = Document()
    document.add_paragraph("Page one")
    document.add_page_break()
    document.add_paragraph("Page two")
    result = extract(document)
    assert result.document.page_count is None
    assert all(block.source_location.page_index is None and block.source_location.page_number is None
               for block in result.text_blocks)


def test_s1_t08_unicode_and_punctuation_remain_in_raw_text():
    document = Document()
    document.add_paragraph("Café — 李 (2022); DOI: 10.1000/abc&x")
    block = extract(document).text_blocks[0]
    assert block.raw_text == "Café — 李 (2022); DOI: 10.1000/abc&x"
    assert block.analysis_text == block.raw_text


def test_s1_t09_tabs_and_manual_breaks_keep_raw_offsets():
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("A").add_tab()
    paragraph.add_run("B").add_break()
    paragraph.add_run("C")
    block = extract(document).text_blocks[0]
    assert block.raw_text == "A\tB\nC"
    assert block.analysis_text == "A B C"
    assert block.offset_map.origins[1].source_spans == (SourceSpan(block.block_id, 1, 2),)
    assert block.offset_map.origins[3].source_spans == (SourceSpan(block.block_id, 3, 4),)


def test_s1_t10_identical_paragraphs_have_distinct_ids_and_locations():
    document = Document()
    document.add_paragraph("Same citation")
    document.add_paragraph("Same citation")
    first, second = extract(document).text_blocks
    assert first.raw_text == second.raw_text
    assert first.block_id != second.block_id
    assert first.source_location.paragraph_index == 0
    assert second.source_location.paragraph_index == 1


def test_s1_t11_many_raw_whitespace_characters_map_to_one_analysis_character():
    document = Document()
    document.add_paragraph("A \t  B")
    block = extract(document).text_blocks[0]
    assert block.raw_text == "A \t  B"
    assert block.analysis_text == "A B"
    assert block.offset_map.origins[1].source_spans == (SourceSpan(block.block_id, 1, 5),)


def test_s1_t12_empty_paragraphs_are_excluded_without_losing_positions():
    document = Document()
    document.add_paragraph("")
    document.add_paragraph("First")
    document.add_paragraph("  ")
    document.add_paragraph("Second")
    result = extract(document)
    assert texts(result) == ["First", "Second"]
    assert [block.source_location.paragraph_index for block in result.text_blocks] == [1, 3]
    assert [block.order_index for block in result.text_blocks] == [0, 1]


@pytest.mark.parametrize("payload", [b"bad file", b"PK\x03\x04bad zip", b"%PDF-1.7\n"])
def test_s1_t13_corrupted_or_wrong_package_returns_controlled_failure(payload):
    result = extract(payload)
    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.text_blocks == ()
    assert result.diagnostics and result.diagnostics[0].severity.value == "ERROR"
    validate_extraction_result(result)


def test_s1_t13_malformed_docx_zip_returns_controlled_failure():
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", "bad")
    result = extract(stream.getvalue())
    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.diagnostics[0].code == "INVALID_DOCX"


def test_malformed_main_document_xml_returns_controlled_failure():
    document = Document()
    document.add_paragraph("Readable")
    source = BytesIO(saved(document))
    target = BytesIO()
    with ZipFile(source) as original, ZipFile(target, "w") as rewritten:
        for entry in original.infolist():
            rewritten.writestr(entry, b"<broken" if entry.filename == "word/document.xml"
                                 else original.read(entry.filename))
    result = extract(target.getvalue())
    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.diagnostics[0].code == "INVALID_DOCX"


def test_unsupported_zip_compression_returns_controlled_failure():
    document = Document()
    document.add_paragraph("Readable")
    payload = bytearray(saved(document))
    for signature, method_offset, name_length_offset, extra_length_offset, name_offset in (
            (b"PK\x03\x04", 8, 26, 28, 30),
            (b"PK\x01\x02", 10, 28, 30, 46)):
        position = 0
        while (position := payload.find(signature, position)) >= 0:
            length = int.from_bytes(payload[position + name_length_offset:position + name_length_offset + 2], "little")
            name = bytes(payload[position + name_offset:position + name_offset + length])
            if name == b"word/document.xml":
                payload[position + method_offset:position + method_offset + 2] = (99).to_bytes(2, "little")
                break
            position += name_offset + length + int.from_bytes(
                payload[position + extra_length_offset:position + extra_length_offset + 2], "little")
        else:
            raise AssertionError("DOCX fixture did not contain its main document part")
    result = extract(bytes(payload))
    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.diagnostics[0].code == "INVALID_DOCX"


def test_s1_t14_text_box_and_revision_content_produce_partial_diagnostics():
    document = Document()
    paragraph = document.add_paragraph("Visible body")
    textbox = OxmlElement("w:txbxContent")
    hidden_paragraph = OxmlElement("w:p")
    hidden_run = OxmlElement("w:r")
    hidden_text = OxmlElement("w:t")
    hidden_text.text = "Hidden box"
    hidden_run.append(hidden_text)
    hidden_paragraph.append(hidden_run)
    textbox.append(hidden_paragraph)
    paragraph._p.append(textbox)
    revision = OxmlElement("w:ins")
    revision_run = OxmlElement("w:r")
    revision_text = OxmlElement("w:t")
    revision_text.text = "Inserted text"
    revision_run.append(revision_text)
    revision.append(revision_run)
    paragraph._p.append(revision)
    result = extract(document)
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert texts(result) == ["Visible body"]
    assert {diagnostic.code for diagnostic in result.diagnostics} >= {"TEXT_BOX_OMITTED", "REVISION_OMITTED"}


def test_plain_image_does_not_mark_reliable_body_text_partial():
    def png_part(name, contents):
        return pack("!I", len(contents)) + name + contents + pack("!I", crc32(name + contents))

    image = (b"\x89PNG\r\n\x1a\n"
             + png_part(b"IHDR", pack("!2I5B", 1, 1, 8, 2, 0, 0, 0))
             + png_part(b"IDAT", compress(b"\x00\x00\x00\x00"))
             + png_part(b"IEND", b""))
    document = Document()
    paragraph = document.add_paragraph("Lee (2022) describes Figure 1.")
    paragraph.add_run().add_picture(BytesIO(image))
    document.add_paragraph("The next citation remains readable.")
    result = extract(document)
    assert texts(result) == ["Lee (2022) describes Figure 1.",
                             "The next citation remains readable."]
    assert result.extraction_status is ExtractionStatus.SUCCESS
    assert [(d.code, d.severity.value) for d in result.diagnostics] == [("IMAGE_OMITTED", "INFO")]
    assert result.text_blocks[0].quality_flags == ()
    validate_extraction_result(result)
    assert loads(dumps(result), DocumentExtractionResult) == result


def test_unidentified_drawing_still_reports_partial():
    document = Document()
    paragraph = document.add_paragraph("Readable text")
    paragraph._p.append(OxmlElement("w:drawing"))
    result = extract(document)
    assert texts(result) == ["Readable text"]
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert any(d.code == "EMBEDDED_CONTENT_OMITTED" for d in result.diagnostics)


def test_drawing_with_picture_and_embedded_text_stays_partial():
    document = Document()
    paragraph = document.add_paragraph("Readable text")
    drawing = OxmlElement("w:drawing")
    graphics = OxmlElement("a:graphicData")
    graphics.set("uri", "http://schemas.openxmlformats.org/drawingml/2006/picture")
    graphics.append(OxmlElement("a:blip"))
    graphics_text = OxmlElement("a:t")
    graphics_text.text = "Potential citation"
    graphics.append(graphics_text)
    drawing.append(graphics)
    paragraph._p.append(drawing)
    result = extract(document)
    assert texts(result) == ["Readable text"]
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert any(d.code == "EMBEDDED_CONTENT_OMITTED" for d in result.diagnostics)


def test_s1_t14_header_text_is_reported_without_mixing_into_body():
    document = Document()
    document.sections[0].header.paragraphs[0].text = "Header note"
    document.add_paragraph("Main body")
    result = extract(document)
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert texts(result) == ["Main body"]
    assert any(d.code == "HEADER_FOOTER_OMITTED" for d in result.diagnostics)


def test_content_control_is_reported_as_partial():
    document = Document()
    paragraph = document.add_paragraph("Visible")
    control = OxmlElement("w:sdt")
    content = OxmlElement("w:sdtContent")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "Hidden control"
    run.append(text)
    content.append(run)
    control.append(content)
    paragraph._p.append(control)
    result = extract(document)
    assert texts(result) == ["Visible"]
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert any(d.code == "NONSTANDARD_CONTENT_OMITTED" for d in result.diagnostics)


def test_footnote_reference_is_reported_as_unsupported():
    document = Document()
    paragraph = document.add_paragraph("Main body")
    reference = OxmlElement("w:footnoteReference")
    reference.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}id", "1")
    paragraph._p.append(reference)
    result = extract(document)
    assert texts(result) == ["Main body"]
    assert result.extraction_status is ExtractionStatus.PARTIAL
    assert any(d.code == "NOTE_CONTENT_OMITTED" for d in result.diagnostics)


def test_s1_t15_no_usable_text_is_failed_not_success():
    document = Document()
    document.add_paragraph(" ")
    result = extract(document)
    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.text_blocks == ()
    assert any(d.code == "NO_USABLE_TEXT" for d in result.diagnostics)


def test_s1_t16_multiple_cell_paragraphs_keep_cell_local_positions():
    document = Document()
    table = document.add_table(rows=1, cols=1)
    cell = table.cell(0, 0)
    cell.paragraphs[0].text = "First in cell"
    cell.add_paragraph("Second in cell")
    result = extract(document)
    assert texts(result) == ["First in cell", "Second in cell"]
    assert [b.source_location.table_path for b in result.text_blocks] == [(0, 0, 0, 0), (0, 0, 0, 1)]
    assert all(b.source_location.paragraph_index is None for b in result.text_blocks)


def test_s1_t17_same_document_and_metadata_produce_identical_results():
    document = Document()
    document.add_paragraph("Repeated run")
    data = saved(document)
    assert extract(data) == extract(data)


def test_s1_t18_result_passes_step0_validator():
    document = Document()
    document.add_paragraph("A  B")
    result = extract(document)
    validate_extraction_result(result)
    assert result.document.file_type is DocumentFormat.DOCX
    assert result.document.citation_style is CitationStyle.APA7


def test_s1_t19_json_round_trip_is_equivalent():
    document = Document()
    document.add_paragraph("Café  (Lee, 2022)")
    result = extract(document)
    assert loads(dumps(result), DocumentExtractionResult) == result


def test_s1_t20_unsupported_python_input_is_rejected():
    with pytest.raises(DocxInputError, match="bytes or binary"):
        extract_docx("not bytes", document_id="doc-1", filename="sample.docx",
                     citation_style=CitationStyle.APA7)


def test_binary_stream_read_error_is_controlled():
    class BrokenStream:
        def read(self, size):
            raise OSError("private local path")

    result = extract(BrokenStream())
    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.diagnostics[0].code == "READ_ERROR"
    assert "private local path" not in result.diagnostics[0].message


def test_public_package_exports_docx_extractor():
    from citeguard.parsing import extract_docx as public_extractor

    assert public_extractor is extract_docx


def test_binary_file_like_object_is_supported():
    document = Document()
    document.add_paragraph("From stream")
    result = extract(BytesIO(saved(document)))
    assert texts(result) == ["From stream"]


def test_actual_docx_content_is_accepted_even_with_non_docx_filename():
    document = Document()
    document.add_paragraph("Content determines format")
    assert texts(extract(document, filename="misnamed.bin")) == ["Content determines format"]


def test_citation_style_is_supplied_not_detected():
    document = Document()
    document.add_paragraph("[1]")
    result = extract(document, style=CitationStyle.IEEE)
    assert result.document.citation_style is CitationStyle.IEEE
    assert texts(result) == ["[1]"]


def test_existing_upload_size_limit_is_respected():
    payload = b"PK\x03\x04" + b"x" * (10 * 1024 * 1024)
    result = extract(payload)
    assert result.extraction_status is ExtractionStatus.FAILED
    assert result.diagnostics[0].code == "FILE_TOO_LARGE"


def test_failure_result_is_stable_and_serializable():
    result = extract(b"invalid")
    assert result == extract(b"invalid")
    assert loads(dumps(result), DocumentExtractionResult) == result


def test_saved_synthetic_fixture_has_expected_order_and_locations():
    fixture = Path(__file__).parents[1] / "fixtures" / "docx" / "sample_ordered.docx"
    result = extract(fixture.read_bytes())
    assert result.extraction_status is ExtractionStatus.SUCCESS
    assert texts(result) == ["Sample section", "Lee (2022)", "First cell",
                             "Second cell", "Nested cell", "After table: Crossref"]
    assert result.text_blocks[4].source_location.table_path == (0, 0, 1, 0, 0, 0, 0)
