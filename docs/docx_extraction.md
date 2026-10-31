# CiteGuard Step 1 — DOCX extraction

**Status:** Implementation for independent review. Step 0 Parsing Schema 1.0 is unchanged. This module does not evaluate citation correctness.

## API and handoff

```python
from citeguard.parsing import CitationStyle, extract_docx

result = extract_docx(
    uploaded_bytes, document_id="upload-123", filename="paper.docx",
    citation_style=CitationStyle.APA7,
)
```

`source` can be DOCX bytes or a binary stream. The caller supplies the selected citation style; the extractor does not infer it. Unsupported Python input types or missing/invalid metadata raise `DocxInputError`. Expected file read, package, and XML failures produce a validated `DocumentExtractionResult` with `FAILED` and a diagnostic. The module does not write files or make network requests. It is not connected to the Flask upload route.

## Traversal and locations

The extractor uses `python-docx` 1.2.0 `Document.iter_inner_content()` to retain the sequence of main-body paragraphs and tables. It recursively visits table cells and nested tables. Merged grid positions backed by the same underlying cell are emitted once per table; underlying cell objects are retained during traversal so unrelated cells cannot be confused by reused temporary object IDs. `Paragraph.iter_inner_content()` reconstructs runs and hyperlinks in position.

Each nonempty paragraph becomes one `TextBlock`. `block_id` is `tb000001`, `tb000002`, and so on in emitted order; `order_index` begins at zero. Empty and whitespace-only paragraphs are excluded from `text_blocks`, but still increment their position within the body or cell. Body `paragraph_index` counts direct body paragraphs only; a paragraph inside a table has `paragraph_index=None`. `logical_path` retains the body block and full table hierarchy, for example `body/block[1]/table[0]/row[0]/cell[1]/p[0]`. `table_path` is the sequence of table, row, cell, and paragraph indexes, repeated for nested tables; `(0, 0, 1, 0, 0, 0, 0)` identifies a nested-table paragraph. A table-cell index is its first grid position when cells are merged. DOCX page number and page count remain null because page layout is unavailable.

`raw_text` retains supported extracted characters. `analysis_text` collapses each consecutive run of whitespace to one space without changing punctuation or words. Every analysis character has a `CharacterOrigin` pointing to an end-exclusive `SourceSpan` in its own block's `raw_text`. A collapsed space points to the full original whitespace range. Step 1 makes no cross-block citation claims. Consumers can later use `LogicalTextWindow` for explicit cross-block reconstruction.

The result is validated with Step 0 `validate_extraction_result`; the existing Step 0 JSON serializer supports round trips. No citation groups, citation occurrences, references, or findings are created.

## Status and diagnostics

`SUCCESS` means usable supported body text was extracted without a detected text-bearing limitation. A normal picture produces an `IMAGE_OMITTED` `INFO` diagnostic while retaining `SUCCESS`; any text visible inside the image is outside supported extraction. `PARTIAL` means usable text exists but a warning identifies potentially omitted text-bearing or uncertain content. `FAILED` means no usable main-body text, an unreadable file/package, a read error, or a size/text limit failure. Diagnostics include invalid DOCX, omitted text boxes or revision-marked content, uncertain embedded/nonstandard content, note references, header/footer content, excessive table depth, and unreadable structure. Header/footer text is never silently mixed into the main body. `PARTIAL` results still retain the reliably extracted TextBlocks for later processing.

The package preflight uses the existing 10 MB upload bound, plus ZIP entry and decompressed-size bounds from the existing upload extraction module. These limits are internal safety checks, not a new user-facing upload policy.

## Limits

- `python-docx` cannot provide reliable rendered DOCX page positions. Page fields stay null.
- Text in text boxes, tracked changes, footnotes/endnotes, headers/footers, embedded objects, and some nonstandard Word structures is not extracted. Detectable text-bearing or uncertain cases lower the status to `PARTIAL` when body text remains. Ordinary pictures receive an informational diagnostic and do not lower the status.
- Bitmap contents are not inspected. A picture may visibly contain words or citations, but OCR and image-based citation extraction remain out of scope. Detection of unusual OOXML content may remain incomplete.
- The unchanged Schema 1.0 stores a `CharacterOrigin` and `SourceSpan` for every analysis character. Slotted provenance objects reduce memory, but hundreds of thousands of characters still need substantial memory; see `step1_followup_review.md` for measured results.
- `PARTIAL` does not quantify missing text. Real-document accuracy needs independent annotations; synthetic fixtures and source-XML spot checks are not that benchmark.
- This standalone module does not handle PDF, OCR, citation detection, reference parsing, matching, or Flask/MySQL integration.
