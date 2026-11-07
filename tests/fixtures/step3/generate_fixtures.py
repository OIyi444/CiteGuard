"""Regenerate the synthetic Step 3 DOCX/PDF review fixtures."""

from pathlib import Path

import pymupdf
from docx import Document


HERE = Path(__file__).resolve().parent


def write_docx(name, lines):
    document = Document()
    for text, heading in lines:
        if heading:
            document.add_heading(text, level=1)
        else:
            document.add_paragraph(text)
    document.save(HERE / name)


def write_pdf(name, pages):
    document = pymupdf.open()
    for lines in pages:
        page = document.new_page(width=600, height=800)
        for index, text in enumerate(lines):
            page.insert_text((40, 70 + index * 24), text, fontsize=12)
    (HERE / name).write_bytes(document.tobytes())
    document.close()


write_docx("apa_standard.docx", [
    ("Introduction", True), ("Body text.", False), ("References", True),
    ("Lee, A. (2022). First work.", False),
    ("Tan, B. (2023). Second work. https://doi.org/10.1234/example", False),
])
write_pdf("apa_standard.pdf", [["Introduction", "Body text.", "References",
                                 "Lee, A. (2022). First work.",
                                 "Tan, B. (2023). Second work."]])
write_docx("ieee_standard.docx", [
    ("Introduction", True), ("Body text.", False), ("References", True),
    ('[1] A. Lee, "First work," Journal, 2022.', False),
    ('[3] B. Tan, "Second work," Journal, 2023.', False),
])
write_pdf("ieee_standard.pdf", [["Introduction", "Body text.", "References",
                                  '[1] A. Lee, "First work," Journal, 2022.',
                                  '[3] B. Tan, "Second work," Journal, 2023.']])
write_docx("toc_and_appendix.docx", [
    ("Table of Contents", True), ("References ........ 45", False),
    ("Introduction", True), ("Body text.", False), ("References", True),
    ("Lee, A. (2022). Main work.", False), ("Appendix A", True),
    ("Lee, A. (2022). Appendix content.", False),
])
write_docx("ambiguous_sections.docx", [
    ("References", True), ("Lee, A. (2022). One work.", False),
    ("Chapter 6", True), ("References", True),
    ("Tan, B. (2023). Another work.", False),
])
write_docx("incomplete_entries.docx", [
    ("References", True), ("Incomplete reference without a date or title", False),
    ("Lee, A. (n.d.). Undated work.", False),
])
write_pdf("cross_page_ieee.pdf", [["References", '[1] A. Lee, "Long title,"'],
                                  ["Journal Name, vol. 2, 2022.",
                                   '[2] B. Tan, "Other work," 2023.']])
document = pymupdf.open()
page = document.new_page(width=600, height=800)
page.insert_text((40, 60), "References")
page.insert_text((40, 140), '[1] A. Lee, "First work," 2022.')
page.insert_text((320, 140), '[2] B. Tan, "Second work," 2023.')
(HERE / "two_column_uncertain.pdf").write_bytes(document.tobytes())
document.close()
