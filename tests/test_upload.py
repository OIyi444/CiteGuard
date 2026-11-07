"""Upload and text extraction behavior without a live database."""

from io import BytesIO
import zlib
import unittest
from unittest.mock import Mock, patch
from zipfile import ZIP_DEFLATED, ZipFile

from docx import Document
from flask import session
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, EncodedStreamObject, NameObject, NumberObject

from app import app
from document_extraction import extract_document


MAX_FILE_SIZE = 10 * 1024 * 1024


def make_docx():
    document = Document()
    document.add_paragraph("Café 引用 in the body")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Table reference"
    table.cell(0, 1).text = "文献 entry"
    document.add_paragraph("Final paragraph")
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def make_pdf(image_only=False):
    writer = PdfWriter()
    for label in ("First page", "Second page") if not image_only else ("image",):
        page = writer.add_blank_page(width=612, height=792)
        content = DecodedStreamObject()
        if image_only:
            image = DecodedStreamObject()
            image.set_data(b"\xff\x00\x00")
            image.update({
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(1),
                NameObject("/Height"): NumberObject(1),
                NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
                NameObject("/BitsPerComponent"): NumberObject(8),
            })
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/XObject"): DictionaryObject({
                    NameObject("/Im1"): writer._add_object(image),
                }),
            })
            content.set_data(b"q 72 0 0 72 72 650 cm /Im1 Do Q")
        else:
            font = DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({
                    NameObject("/F1"): writer._add_object(font),
                }),
            })
            content.set_data(f"BT /F1 12 Tf 72 720 Td ({label}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(content)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.old_testing = app.config["TESTING"]
        self.old_secret = app.secret_key
        app.config.update(TESTING=True, SECRET_KEY="upload-test-secret")
        self.client = app.test_client()

    def tearDown(self):
        app.config.update(TESTING=self.old_testing, SECRET_KEY=self.old_secret)

    def sign_in(self):
        with self.client.session_transaction() as saved:
            saved["student_id"] = 7
            saved["upload_csrf"] = "test-csrf-token"

    def upload(self, data, filename, style="apa7", csrf="test-csrf-token"):
        response = self.client.post("/upload", data={
            "document": (BytesIO(data), filename),
            "citation_style": style,
            "csrf_token": csrf,
        }, content_type="multipart/form-data")
        response.request.environ["wsgi.input"].close()
        return response

    def test_valid_docx_extracts_body_and_table_without_reporting_a_check(self):
        self.sign_in()
        response = self.upload(make_docx(), "paper.docx")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["document_type"], "DOCX")
        self.assertEqual(body["citation_style"], "apa7")
        self.assertGreater(body["character_count"], 40)
        self.assertIn("extracted", body["message"].lower())
        self.assertNotIn("report", body)
        self.assertNotIn("text", body)

    def test_valid_selectable_pdf_extracts_multiple_pages(self):
        self.sign_in()
        response = self.upload(make_pdf(), "paper.pdf", style="ieee")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["document_type"], "PDF")
        self.assertEqual(response.get_json()["page_count"], 2)

    def test_extraction_result_contains_utf8_body_and_table_text(self):
        result = extract_document(make_docx(), "paper.docx")
        self.assertEqual(result.text,
                         "Café 引用 in the body\nTable reference\n文献 entry\nFinal paragraph")

    def test_extraction_result_contains_each_pdf_page(self):
        result = extract_document(make_pdf(), "paper.pdf")
        self.assertEqual(result.text, "First page\nSecond page")

    def test_image_only_pdf_is_rejected_without_ocr(self):
        self.sign_in()
        response = self.upload(make_pdf(image_only=True), "scan.pdf")
        self.assertEqual(response.status_code, 400)
        self.assertIn("selectable text", response.get_json()["message"].lower())

    def test_forged_extensions_are_rejected(self):
        self.sign_in()
        for data, name in ((make_pdf(), "fake.docx"), (make_docx(), "fake.pdf")):
            with self.subTest(name=name):
                response = self.upload(data, name)
                self.assertEqual(response.status_code, 400)

    def test_unsupported_extension_is_rejected(self):
        self.sign_in()
        self.assertEqual(self.upload(make_docx(), "paper.txt").status_code, 400)

    def test_exact_10_mb_docx_is_accepted(self):
        self.sign_in()
        original = make_docx()
        padding = MAX_FILE_SIZE - len(original) - 200
        for _ in range(2):
            output = BytesIO(original)
            with ZipFile(output, "a") as archive:
                archive.writestr("padding.bin", b"x" * padding, compress_type=0)
            data = output.getvalue()
            padding += MAX_FILE_SIZE - len(data)
        self.assertEqual(len(data), MAX_FILE_SIZE)
        self.assertEqual(self.upload(data, "limit.docx").status_code, 200)

    def test_oversize_file_returns_413(self):
        self.sign_in()
        response = self.upload(b"x" * (MAX_FILE_SIZE + 1), "huge.pdf")
        self.assertEqual(response.status_code, 413)
        self.assertIn("10 MB", response.get_json()["message"])

    def test_empty_and_corrupt_files_are_rejected_without_private_details(self):
        self.sign_in()
        for data, name in ((b"", "empty.docx"), (b"PK\x03\x04broken", "broken.docx"),
                           (b"%PDF-1.7\nbroken", "broken.pdf")):
            with self.subTest(name=name):
                response = self.upload(data, name)
                self.assertEqual(response.status_code, 400)
                self.assertNotIn("Traceback", response.get_data(as_text=True))
                self.assertNotIn("C:\\", response.get_data(as_text=True))

    def test_guest_cannot_upload(self):
        response = self.upload(make_docx(), "paper.docx")
        self.assertEqual(response.status_code, 401)

    def test_csrf_is_required(self):
        self.sign_in()
        for token in ("", "wrong"):
            with self.subTest(token=token):
                self.assertEqual(self.upload(make_docx(), "paper.docx", csrf=token).status_code, 403)

    def test_style_is_checked_on_server(self):
        self.sign_in()
        for style in ("", "apa8", "APA7"):
            with self.subTest(style=style):
                self.assertEqual(self.upload(make_docx(), "paper.docx", style=style).status_code, 400)

    def test_home_exposes_session_csrf_token(self):
        self.sign_in()
        connection = Mock()
        connection.cursor.return_value.fetchone.return_value = ("Alice",)
        with patch("app.get_connection", return_value=connection), patch(
                "backend.web.accounts.list_records", return_value=[]):
            response = self.client.get("/home")
        self.assertEqual(response.status_code, 200)
        self.assertIn('name="csrf_token"', response.get_data(as_text=True))
        self.assertIn("test-csrf-token", response.get_data(as_text=True))

    def test_pdf_decompression_bomb_is_rejected(self):
        self.sign_in()
        writer = PdfWriter()
        page = writer.add_blank_page(width=612, height=792)
        content = EncodedStreamObject()
        content._data = zlib.compress(b" " * (21 * 1024 * 1024))
        content[NameObject("/Filter")] = NameObject("/FlateDecode")
        page[NameObject("/Contents")] = writer._add_object(content)
        output = BytesIO()
        writer.write(output)
        self.assertLess(len(output.getvalue()), MAX_FILE_SIZE)
        response = self.upload(output.getvalue(), "bomb.pdf")
        self.assertEqual(response.status_code, 400)

    def test_docx_zip_bomb_is_rejected(self):
        self.sign_in()
        output = BytesIO()
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml", b"x" * (51 * 1024 * 1024))
        self.assertLess(len(output.getvalue()), MAX_FILE_SIZE)
        response = self.upload(output.getvalue(), "bomb.docx")
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
