# CiteGuard Step 2 — selectable-text PDF extraction

## 中文导读（2026-11-05）

本页说明 `extract_pdf()` 如何从 selectable-text PDF 读取原文、物理页、字符 offset 和可选 geometry。多栏或真正重叠会使 Reading Order 不确定，因此 `PARTIAL` 仍保留可信 `TextBlock`，但不能证明遗漏的 citation 不存在。原文的依赖和许可讨论记录 Step 2 当时状态；当前 `requirements.txt` 已加入 PyMuPDF，最终部署许可决定仍需单独处理。图片不进行 OCR。

## 中文关键解释（2026-11-06）

- **怎么读取：**`extract_pdf()` 从真实 PDF bytes 逐个 physical page 读取 selectable text，并保存原始 block/line 索引。`rawdict` 的文字和 geometry 帮助建立 TextBlock、SourceSpan；可选 `PdfGeometryIndex` 保存更细的字符框，但不属于 Schema 1.0 JSON。
- **位置与顺序：**`page_index` 从 0 开始，`page_number` 从 1 开始，不能与文件印刷页码混用。单栏排序较直接；多栏、文字重叠或字符坐标倒退会使 Reading Order 不可靠。此时只标记受影响的来源区域并保留 `PARTIAL`，安全 block 仍可供后续检测。
- **不能推断的内容：**重复页眉页脚、图片及扫描页可能造成遗漏或误读。`IMAGE_SKIPPED` 不是 OCR；没有文字的扫描 PDF 不能当作“没有 Citation”。依赖与许可段落是 Step 2 当时记录，当前版本和部署许可需另查现行 `requirements.txt` 与正式许可决定。

**Status:** implementation for independent review. Parsing Schema 1.0, the accepted DOCX extractor, and the approved FYP scope remain unchanged. This module does not detect citations or references.

## Dependency and licence

The evaluation used Python 3.12.14 and PyMuPDF 1.28.2, pinned separately in `requirements-step2.txt`. The existing Flask application's `requirements.txt` is unchanged, because Step 2 is not integrated into the app. Synthetic test PDFs also use ReportLab 4.4.9 from `requirements-step2-dev.txt`.

PyMuPDF is offered under AGPLv3 or a commercial licence. Its publisher states that networked/proprietary deployments can have source-disclosure obligations under the AGPL route and offers commercial licensing for closed deployments ([publisher licensing](https://pymupdf.io/licensing)). Development and technical evaluation do not resolve CiteGuard's final deployment obligations. Before releasing a web application with this library, the project owner must determine an appropriate licence/compliance route. No commercial service or licence was assumed or purchased.

## API

```python
from backend.parsing import CitationStyle, SourceSpan
from backend.parsing.pdf_extractor import extract_pdf, extract_pdf_with_geometry

result = extract_pdf(pdf_bytes, document_id="upload-123", filename="paper.pdf",
                     citation_style=CitationStyle.APA7)
result, geometry = extract_pdf_with_geometry(
    pdf_bytes, document_id="upload-123", filename="paper.pdf",
    citation_style=CitationStyle.APA7)
boxes = geometry.boxes_for_span(SourceSpan("tb000001", 0, 3))
```

Both functions accept PDF bytes or a binary stream. The selected citation style is supplied by the caller; it is not detected. Unsupported Python input or metadata raises `PdfInputError`. Expected invalid, oversized, inaccessible, encrypted, blank, and image-only documents return validated `FAILED` results with diagnostics. No files or network requests are needed. The existing 10 MB upload bound and 5-million-character internal extraction bound are reused; no user-facing limit was changed.

`extract_pdf` returns the existing `DocumentExtractionResult`. `extract_pdf_with_geometry` also returns a `PdfGeometryIndex` sidecar. The sidecar is required for exact raw-character-range geometry; Schema 1.0 stores only block-level line boxes. The sidecar is not part of the existing JSON serialization. A later caller that needs exact character boxes after persistence must retain it separately or re-extract the PDF. No schema change was silently made.

## Extraction and source locations

The module opens the actual PDF bytes with `pymupdf.open(stream=..., filetype="pdf")`, then visits physical pages in order. It uses `Page.get_text("rawdict", sort=False)` with image payloads and CID substitution disabled. `rawdict` provides blocks, lines, spans, characters, and bounding boxes ([PyMuPDF Page API](https://pymupdf.readthedocs.io/en/latest/page.html), [TextPage structure](https://pymupdf.readthedocs.io/en/latest/textpage.html)). `Page.get_image_info(hashes=False)` detects displayed images without retaining image bytes. The PDF header and structure are checked; filename extension alone is not trusted.

Every supported text region becomes an ordered `TextBlock`. Multi-span lines are concatenated without inserted characters. Lines within one block are joined with an explicit synthetic newline. Empty text is excluded. `raw_text` is reconstructed text, while `analysis_text` collapses consecutive whitespace. Each non-synthetic analysis character maps through Step 0 `OffsetMap` to end-exclusive raw-text `SourceSpan`s. A generated line separator has an empty `CharacterOrigin` and no fabricated original coordinate. Repeated text is never deduplicated.

`SourceLocation.page_index` is zero-based; `page_number` is its physical one-based counterpart, independent of printed numbering. `DocumentInfo.page_count` is the physical count. `source_block_index` is the original `rawdict` block index. When a raw block is split because it crosses apparent columns, `source_line_index` records the original line. The geometry sidecar retains each span's raw start/end offsets and original line/span indexes. Each TextBlock's `bounding_boxes` contains its valid line rectangles; `boxes_for_span` returns only the raw characters in the requested range.

PyMuPDF text coordinates use the unrotated page space with origin at the upper left and y increasing downward. Page rotation and unrotated width/height are recorded in `PdfGeometryIndex.pages`; the extractor does not apply a second rotation. Source boxes are validated as finite, positive-area rectangles. The sidecar stores four float32 coordinates per raw character, with NaNs for synthetic or unavailable geometry; requested boxes become Schema 1.0 `BoundingBox` values. Float32 reflects the precision of PyMuPDF's source coordinates.

## Reading order and diagnostics

On ordinary single-column pages, text blocks are sorted by top then left coordinates. The extractor checks line positions for plausible opposing columns, line/block overlap, and backward character-coordinate jumps. If a raw block crosses apparent columns, it is split by original lines. When columns or overlap make order uncertain, source order is retained, affected TextBlocks receive quality flags, and the result is `PARTIAL` with a diagnostic. This is a deterministic heuristic, not a calibrated confidence score. It can be conservative and cannot establish correct order for every complex academic layout.

Repeated headers, footers, and printed page numbers remain visible text with their original page locations. Normal figures beside selectable text yield `IMAGE_SKIPPED` at `INFO` severity while supported text may remain `SUCCESS`. An image-only page amid readable pages yields `IMAGE_ONLY_PAGE` and `PARTIAL`. A fully image-only PDF yields `FAILED` and `IMAGE_ONLY_PDF`; blank PDFs use `NO_USABLE_TEXT`. Replacement Unicode and unavailable character geometry produce warnings. `PARTIAL` retains reliable extracted TextBlocks; it must not be interpreted as evidence that omitted references or citations are absent.

## Limits and evaluation

PDF blocks are not guaranteed to equal academic paragraphs. Source order can differ from intended reading order, particularly with columns, floating figures, and tables. Raster text is outside scope; no OCR is performed. Vector graphics that visually depict text may also be inaccessible to text extraction. Unusual font encodings can yield replacement characters. Sidecar character geometry adds memory in proportion to extracted text, though its float arrays avoid one Python box object per character.

Synthetic tests verify functional behavior and provenance, and separate real-file spot checks are documented in `step2_pilot_smoke.md`. Neither establishes the proposed 95% text recovery, 95% source-location correctness, or 100% accepted-offset-integrity metrics against independently annotated APA/IEEE documents. Those targets remain unverified.
