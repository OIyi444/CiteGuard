"""Generate portable DOCX/PDF fixtures for the Step 3 follow-up review."""

from pathlib import Path

import pymupdf
from docx import Document


HERE = Path(__file__).resolve().parent


def save_docx(name, lines):
    document = Document()
    for text, heading in lines:
        if heading:
            document.add_heading(text, level=1)
        else:
            document.add_paragraph(text)
    document.save(HERE / name)


def save_pdf(name, pages):
    document = pymupdf.open()
    for lines in pages:
        page = document.new_page(width=600, height=800)
        for index, text in enumerate(lines):
            page.insert_text((40, 80 + index * 25), text, fontsize=12)
    (HERE / name).write_bytes(document.tobytes())
    document.close()


save_docx("unicode_apa.docx", [
    ("References", True), ("Lee, A. (2022). First work.", False),
    ("Öztürk, A. (2023). Second work.", False),
])
authors = ", ".join(f"Author{i}, A." for i in range(18))
save_docx("long_authors.docx", [
    ("References", True), ("Lee, A. (2022). First work.", False),
    (f"{authors}, & Öztürk, B. (2023). Long-list work.", False),
])
save_pdf("wrapped_apa.pdf", [[
    "References", "Lee, A. (2022). First work.",
    "Öztürk, A., & Smith, B.", "(2023). Second work.",
]])
save_pdf("numbered_boundary.pdf", [[
    "References", "Lee, A. (2022). One work.",
    "6.0 Conclusion", "This chapter summarises key findings.",
]])
save_docx("short_toc.docx", [
    ("Table of Contents", True), ("References ........ 2", False),
    ("References", True), ("Lee, A. (2022). Actual work.", False),
])
save_pdf("short_toc.pdf", [[
    "Table of Contents", "References ........ 2", "References",
    "Lee, A. (2022). Actual work.",
]])
document = pymupdf.open()
first = document.new_page(width=600, height=800)
first.insert_text((40, 80), "References")
first.insert_text((40, 120), "Lee, A. (2022). First work.")
second = document.new_page(width=600, height=800)
second.insert_text((40, 100), "15).\nReference\nchecker.")
second.insert_text((330, 100), "Other table column text.")
second.insert_text((40, 220), "Tan, B. (2023). Second work.")
second.insert_text((40, 260), "Kim, C. (2024). Third work.")
(HERE / "isolated_reference_table.pdf").write_bytes(document.tobytes())
document.close()
