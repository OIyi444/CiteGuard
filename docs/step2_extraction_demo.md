# Step 2 extraction demonstration

Input: reproducible synthetic `tests/fixtures/pdf/sample_ordered.pdf`, generated with PyMuPDF 1.28.2. This is a functional fixture, not independently annotated Ground Truth. The result has `SUCCESS`, two physical pages, four TextBlocks, and no diagnostics.

| Block | Physical page | Original block index | Raw text | Line bounding box `(x0, y0, x1, y1)` |
|---|---:|---:|---|---|
| `tb000001` | 1 | 0 | `Introduction` | `(40.00, 67.10, 102.70, 83.59)` |
| `tb000002` | 1 | 1 | `Lee (2022) reported a finding.` | `(40.00, 107.10, 198.09, 123.59)` |
| `tb000003` | 2 | 0 | `References` | `(40.00, 67.10, 101.36, 83.59)` |
| `tb000004` | 2 | 1 | `Lee, A. (2022). Example study.` | `(40.00, 107.10, 204.75, 123.59)` |

For `tb000002`, raw-text offsets `[0, 3)` select `Lee`. Its three character boxes are approximately `(40.00, 107.10, 46.67, 123.59)`, `(46.67, 107.10, 53.34, 123.59)`, and `(53.34, 107.10, 60.02, 123.59)`. The whole line box extends to x=198.09 and is **not** used as the exact box for this substring. Each selected offset also has an end-exclusive Step 0 `SourceSpan` in the block's OffsetMap. There are no quality flags in this straightforward fixture.
