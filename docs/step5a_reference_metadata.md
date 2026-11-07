# CiteGuard Step 5A — Reference Metadata Parsing

## 中文导读（2026-11-05）

Step 5A 从每个 `ReferenceEntry` 解析作者、日期、作品标题、来源和 DOI 等 `ParsedField`，并用 `SourceSpan` 支持每个 `PRESENT` 值。`PARTIAL` 或 `UNRESOLVED` 表示证据不足，不应补造字段。原文编写时尚未有 Step 5B/6，现行流程可在 Backend Developer Guide 查看。

## 中文关键解释（2026-11-06）

- **数据从哪里来：**Step 5A 不改变 `ReferenceEntry` 的原文和边界，只填 `parsed_reference`。`PRESENT` 的 author、date、title、journal、volume、pages、DOI 等 `ParsedField` 必须有自己的 SourceSpan，且范围位于父条目中；没有来源的值不能补造。
- **为何有 `PARTIAL`：**APA／IEEE 的特殊标点、缩写、组织作者、title-first 或续行可能让一些字段无法稳定解析。`SourceType.JOURNAL_ARTICLE` 需要期刊与卷号证据；未解析的字段不是确认的格式错误。`n.d.` 代表已明确无日期，不能从 URL 或 access date 猜年份。
- **怎样读示例：**下面 APA 与 IEEE 原始案例展示“字段值 + 原文位置”，但 Step 5A 不执行 Matching、Crossref 或 O3。关于旧 `citeguard/` 路径及“Step 5B 尚未存在”等叙述，应理解为当时的历史状态；当前实现见主指南。

**Status:** proposed implementation for independent technical review; metadata extraction has not been evaluated against independently annotated ground truth. **Schema:** Parsing Schema 1.0, unchanged. **Scope:** APA 7th Edition and IEEE metadata extraction only.

## Integration and structure

`process_document()` retains the existing DOCX or selectable-text PDF extraction, then runs Step 3 reference detection and segmentation, Step 5A metadata parsing, Step 4 in-text citation detection, and Schema 1.0 validation. The protected Flask `/upload` route and its extraction-only response remain unchanged. No matching, Crossref call, citation error finding, report, or history record is produced.

`citeguard/parsing/reference_metadata_parser.py` populates the existing `ReferenceEntry.parsed_reference` field. `ParsedReference.reference_number` carries the IEEE label already determined by Step 3; Schema 1.0 has no separate numbered `ParsedField`. Authors, dates, titles, journal details, DOI and URL use `ParsedField`. A `PRESENT` field has an original `SourceSpan`, possibly several spans across blocks. `ABSENT` is used for `publication_year` when `n.d.` is explicit. Unidentified optional fields remain `None`. `ReferenceParseStatus` records complete, partial or unresolved extraction. `SourceType.UNRESOLVED` always pairs with `SourceTypeStatus.UNRESOLVED`.

The source mapper reconstructs each `ReferenceEntry.raw_text` from its source spans before assigning field spans. It accounts for the single spaces Step 3 inserts between source units; a field spanning multiple units maps to all contributing original blocks. Existing entry IDs, indexes, raw text, analysis text, segmentation status, source spans and order are retained.

## Examples

- APA: `Lee, A., & Tan, B. (2022a). A useful study. Journal of Tests, 12(3), 45-52. https://doi.org/10.1234/example` → two author fields, publication year `2022`, suffix `a`, work title, journal title, volume, issue, page range, and DOI.
- APA: `Recite. (n.d.-b). Product tour. https://recite.example/tour` → organisational author `Recite`, date `n.d.-b`, absent publication year, suffix `b`, title and URL. No year is inferred from a retrieval date.
- IEEE: `[15] A. Lee and B. Tan, "First work," Journal of Tests, vol. 12, no. 3, pp. 45-52, 2023, doi: 10.1234/example.` → reference number `15`, two author fields, title, journal details, year and DOI. The label `15` is not treated as the publication year.

## Conservative decisions and limitations

- Metadata is pattern based. Unusual punctuation, abbreviated titles, unquoted IEEE titles, complex organisational names, and unusual bibliographic ordering can remain partial or unresolved. A parse status is not a citation-format finding.
- Journal classification requires a recognizable journal container and volume. `Retrieved ...` lines and explicit proceedings/conference containers are excluded from journal classification. A generic URL alone does not prove that an item is a webpage; webpage and conference classifications remain `UNCERTAIN` where indicated.
- A title-first APA entry is identified only when its prefix looks sentence-like. Ambiguous title versus organisational-author prefixes remain a known heuristic boundary. No missing author is invented.
- A DOI is extracted only from an explicit DOI URL or `doi:` prefix. The original DOI URL may also appear in the URL field. No Crossref verification occurs.
- Step 3 remains authoritative for entry boundaries. A malformed continuation that Step 3 merges cannot be repaired by Step 5A, and uncertain segmentation is not upgraded.
- The Interim Report PDF reference region remains `AMBIGUOUS` because of Step 2 reading-order uncertainty on physical pages 73–75. Step 5A creates no actionable reference metadata for it.
- Existing Step 4 boundary limitations, including possible misses for `Smith (2022). The study found...` and false confirmation of `Section 2 [1]`, must be reviewed before O1/O2 matching findings are introduced.
- No metadata accuracy percentage is claimed; independent field-level annotation and review are still required.

## Review evidence

The accompanying `review_results/` files contain the executed commands, pytest output, Chapter 2 entry verification, changed-file list, and package manifest. The Chapter 2 test checks that all 29 Step 3 entries retain their IDs, order, exact raw text and SourceSpans after Step 5A; it also checks the organisational-author cases. It does not establish field-level accuracy for every reference.
