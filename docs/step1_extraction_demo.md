# Step 1 extraction demonstration

## 中文导读（2026-11-05）

这是合成 DOCX fixture 的功能示范，表格列展示每个 `TextBlock` 的原文、段落或表格逻辑位置；它不是独立标注的 Ground Truth。DOCX 没有可靠物理页码，所以示例中的 `page_number` 为 null。表中的原始输出保持不变，阅读时可对照 `docx_extraction.md` 理解 `SourceSpan`。

## 中文关键解释（2026-11-06）

- 这是**示例输出**：逐行对照 TextBlock 的原文、分析文字与逻辑路径，可以学习 SourceSpan 怎样定位到 DOCX 正文或表格。`page_number=null` 是因为 Word 文件未给可靠的渲染分页，不代表程序忘记记录页码。
- 示例 fixture 只说明指定结构被读取，不检验 citation 是否正确，也不覆盖所有 Word 组件。下方原始表格及 ID 保持原样；阅读时先看 block 顺序，再看 OffsetMap 指向的 raw offset。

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
