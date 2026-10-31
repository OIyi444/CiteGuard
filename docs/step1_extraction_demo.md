# Step 1 extraction demonstration

Input: reproducible synthetic `tests/fixtures/docx/sample_ordered.docx` (not independently annotated Ground Truth). API call: `extract_docx(fixture.read_bytes(), document_id="step1-sample", filename=fixture.name, citation_style=CitationStyle.APA7)`. Result: `SUCCESS`; six TextBlocks; no diagnostics. `page_number` is null for every block.

| Block ID | `raw_text` | `logical_path` | Body `paragraph_index` | `table_path` |
|---|---|---|---:|---|
| tb000001 | Sample section | `body/block[0]/p[0]` | 0 | null |
| tb000002 | Lee (2022) | `body/block[1]/p[1]` | 1 | null |
| tb000003 | First cell | `body/block[2]/table[0]/row[0]/cell[0]/p[0]` | null | `(0, 0, 0, 0)` |
| tb000004 | Second cell | `body/block[2]/table[0]/row[0]/cell[1]/p[0]` | null | `(0, 0, 1, 0)` |
| tb000005 | Nested cell | `body/block[2]/table[0]/row[0]/cell[1]/table[0]/row[0]/cell[0]/p[0]` | null | `(0, 0, 1, 0, 0, 0, 0)` |
| tb000006 | After table: Crossref | `body/block[3]/p[2]` | 2 | null |

The second block is reconstructed from four Word runs. The final block includes hyperlink text after an ordinary run. Each analysis character maps to a raw-text span in the same block; the fixture is also covered by the Step 1 validator and serialization tests.
