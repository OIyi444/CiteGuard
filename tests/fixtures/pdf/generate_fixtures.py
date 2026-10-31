"""Rebuild deterministic synthetic Step 2 PDF; not independent Ground Truth."""

from pathlib import Path

import pymupdf


def build_sample(path: Path) -> None:
    document = pymupdf.open()
    first = document.new_page(width=600, height=800)
    first.insert_text((40, 80), "Introduction", fontsize=12)
    first.insert_text((40, 120), "Lee (2022) reported a finding.", fontsize=12)
    second = document.new_page(width=600, height=800)
    second.insert_text((40, 80), "References", fontsize=12)
    second.insert_text((40, 120), "Lee, A. (2022). Example study.", fontsize=12)
    path.write_bytes(document.tobytes(no_new_id=True))
    document.close()


if __name__ == "__main__":
    build_sample(Path(__file__).with_name("sample_ordered.pdf"))
