"""Rebuild synthetic Step 1 DOCX fixture; it is not independent ground truth."""

from pathlib import Path
from io import BytesIO
from zipfile import ZipFile, ZipInfo

from docx import Document
from docx.oxml import OxmlElement


def build_sample(path: Path) -> None:
    document = Document()
    document.add_heading("Sample section", level=1)
    citation = document.add_paragraph()
    for part in ("Lee", " (", "2022", ")"):
        citation.add_run(part)
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "First cell"
    second = table.cell(0, 1)
    second.paragraphs[0].text = "Second cell"
    second.add_table(rows=1, cols=1).cell(0, 0).text = "Nested cell"
    paragraph = document.add_paragraph("After table: ")
    hyperlink = OxmlElement("w:hyperlink")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "Crossref"
    run.append(text)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)
    stream = BytesIO()
    document.save(stream)
    with ZipFile(stream) as original, ZipFile(path, "w") as stable:
        for part in original.infolist():
            entry = ZipInfo(part.filename, (2020, 1, 1, 0, 0, 0))
            entry.compress_type = part.compress_type
            stable.writestr(entry, original.read(part.filename))


if __name__ == "__main__":
    build_sample(Path(__file__).with_name("sample_ordered.docx"))
