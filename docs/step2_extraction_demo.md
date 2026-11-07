# Step 2 extraction demonstration

## 中文导读（2026-11-05）

这是合成 selectable-text PDF 的位置示例：表中的物理页、原文 block 与字符方框说明 `SourceSpan` 怎样回到 PDF。它只验证 fixture 中指定文字与位置，不是对所有 PDF 的准确率测量。注意页面上印刷的页码可能与 physical page number 不同。

## 中文关键解释（2026-11-06）

- 示例表格展示 selectable-text PDF 的 physical page、source block 和字符位置。每一条 SourceSpan 应能回到同一 TextBlock 的原始文字；字符框是附加 geometry 证据，不改变 Schema 1.0。
- 原始 demo 是合成文件，不含复杂多栏或扫描页。因此示例吻合只验证该 fixture，不能据此声称真实 PDF 的 Reading Order 都正确。

Input: reproducible synthetic `tests/fixtures/pdf/sample_ordered.pdf`, generated with PyMuPDF 1.28.2. This is a functional fixture, not independently annotated Ground Truth. The result has `SUCCESS`, two physical pages, four TextBlocks, and no diagnostics.

| Block | Physical page | Original block index | Raw text | Line bounding box `(x0, y0, x1, y1)` |
|---|---:|---:|---|---|
| `tb000001` | 1 | 0 | `Introduction` | `(40.00, 67.10, 102.70, 83.59)` |
| `tb000002` | 1 | 1 | `Lee (2022) reported a finding.` | `(40.00, 107.10, 198.09, 123.59)` |
| `tb000003` | 2 | 0 | `References` | `(40.00, 67.10, 101.36, 83.59)` |
| `tb000004` | 2 | 1 | `Lee, A. (2022). Example study.` | `(40.00, 107.10, 204.75, 123.59)` |

For `tb000002`, raw-text offsets `[0, 3)` select `Lee`. Its three character boxes are approximately `(40.00, 107.10, 46.67, 123.59)`, `(46.67, 107.10, 53.34, 123.59)`, and `(53.34, 107.10, 60.02, 123.59)`. The whole line box extends to x=198.09 and is **not** used as the exact box for this substring. Each selected offset also has an end-exclusive Step 0 `SourceSpan` in the block's OffsetMap. There are no quality flags in this straightforward fixture.
