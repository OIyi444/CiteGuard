# CiteGuard Step 0: common parsing contract

## 中文导读（2026-11-05）

Step 0 的 Parsing Contract 规定模块之间怎样传递 `ParsingResult`，以及 `SourceSpan` 与 `OffsetMap` 如何指回原文。`[start:end)` 是从零开始且不包含 end 的字符范围；例如 `[0:3)` 指前三个字符。文中把 Extraction 状态、Reference 区域状态和 ParsedField 状态分开，是为了不把“不确定”误写成“确认不存在”。原文写于 Step 0，提到的后续模块现在已接入 `backend/`；Schema 1.0 字段仍保持不变。

## 中文关键解释（2026-11-06）

- **输入／输出：**`DocumentExtractionResult` 只保存提取出的 blocks 与 diagnostics；`ParsingResult` 再加上 ReferenceRegion、ReferenceEntries 和 CitationGroups/Occurrences。构造 dataclass 不等于完成验证，跨模块交接前仍要调用 `validate_extraction_result()` 或 `validate_parsing_result()`。
- **原文位置：**`raw_text` 是比对证据，`analysis_text` 是方便搜索的规范化版本。`OffsetMap` 逐字符说明分析文字从哪段原文而来；`SourceSpan` 的 end 不包含在范围内。跨段文字应由 `LogicalTextWindow` 明确组合，不能让一个 TextBlock 假称拥有其他 block 的字符。
- **状态边界：**`FAILED` 不能留下可执行的 Citation 对象；`CONFIRMED_ABSENT` 只有在提取完整且有证据时成立。`PRESENT` 的 ParsedField 必须有来源，而且其范围必须包含于父 ReferenceEntry。Validator 检查这些关系，不替算法决定文献是否真的正确。
- **阅读历史原文：**下方“尚未接入上传”的叙述只记录 Step 0 当时的交接状态；今天的 structured path 已接入 `/upload` 内部。JSON 是内部交换格式，不能把序列化成功当成独立 Ground Truth 验证。

**Status:** Proposed implementation contract, schema `1.0`. The data structures and their tests do not validate any citation-detection accuracy. The companion Word specification is version 1.1.

This package defines the data exchanged by future extraction, reference-region, segmentation, citation-detection, and reference-field modules. It performs no detection or checking. The existing upload module still returns its earlier flat `ExtractionResult`; no application route or database table has been changed. A later integration step must deliberately adapt that output to `DocumentExtractionResult` while retaining raw text and provenance.

## Top-level results

`DocumentExtractionResult(document, extraction_status, text_blocks, diagnostics)` is the intermediate Part 1 output. `ParsingResult(schema_version, document, extraction_status, text_blocks, reference_region, reference_entries, citation_groups, citation_occurrences, diagnostics)` is the Parts 1–4 combined output. `schema_version` must be exactly `"1.0"`. All objects use frozen dataclasses and stable string-valued enums; the constructor alone does not validate a complete result. Call `validate_extraction_result` or `validate_parsing_result` at module boundaries. Both raise `ContractValidationError` with the violated field or relationship.

## Locations and text provenance

Every `TextBlock` holds exact `raw_text`, its `analysis_text`, a `SourceLocation`, and one `CharacterOrigin` per analysis character in `OffsetMap.origins`. An origin contains zero or more nonempty `SourceSpan(block_id, start_offset, end_offset)` ranges. Offsets are zero-based, end-exclusive Unicode character offsets into the named block's **raw** text. Several raw characters can map to one analysis character. An empty origin marks a synthetic character; no zero-length span is created. A TextBlock's non-synthetic origins must point to its own block and agree with the corresponding analysis character after NFC and whitespace normalisation. Cross-block character origins belong in an explicit `LogicalTextWindow`. That window preserves per-character origins but performs no joining or reading-order reconstruction. Validate it with `validate_logical_text_window(window, blocks)`.

`SourceLocation.file_type` identifies the format. DOCX locations require `logical_path` and a main-body `paragraph_index` or `table_path`; page fields remain null unless reliable pagination was independently obtained and `pagination_reliable=True`. `DocumentInfo.page_count` is always null for DOCX in this contract. PDF locations require `page_index`, `page_number = page_index + 1`, and an original block or line index. Bounding boxes are optional finite coordinates and multiple boxes are allowed. A citation or reference across blocks uses multiple `SourceSpan`s, each referring to its own `TextBlock` location.

## Status and diagnostic boundaries

`ExtractionStatus.FAILED` cannot carry extracted blocks, reference entries, citation groups, or citation occurrences. With no extracted text, uncertain citation hypotheses belong in technical diagnostics rather than actionable citation objects. A confirmed absent reference region requires successful extraction, meaningful recorded evidence, and no reference entries; partial or failed extraction cannot prove absence. A `FOUND` region needs a meaningful heading, source location, or supporting evidence. `AMBIGUOUS` represents unresolved region detection. `SegmentationStatus.AMBIGUOUS`, `ReferenceParseStatus.UNRESOLVED`, and `SourceTypeStatus.UNRESOLVED` remain separate states. `SourceType` is a bibliographic classification, while `SourceTypeStatus` reports confidence in that classification; `UNRESOLVED` classification and status must agree. `ParsedField` uses null `value` for `ABSENT`, `NOT_APPLICABLE`, or `UNRESOLVED`; `raw_value` may retain unresolved evidence. A `PRESENT` field requires meaningful SourceSpans, and a supplied `raw_value` must match those spans. `Diagnostic` stores technical processing conditions only. It is not an academic citation finding, and this package has no Finding model. Ground Truth annotation states such as `UNASSESSABLE` are intentionally outside prediction enums.

Identifiers are unique and nonempty. Group membership is checked in both directions. Source spans and diagnostic references must resolve to existing objects. When provided, a diagnostic's `related_object_id` must resolve to the document, block, reference, group, citation, or diagnostic ID. For more precise errors, validate a result before serializing it.

For citation groups, citation occurrences, reference entries, and parsed references, the validator compares `raw_text` with the ordered source ranges. It permits Unicode NFC and whitespace normalisation, including optional whitespace between reconstructed spans on different blocks or separated lines. Recognised citations and confident reference entries need meaningful source text. The validator does not infer reading order or prove arbitrary transformations in an object's `analysis_text`; only a TextBlock's explicit character map is checked against its source. Other future transformations need equally explicit provenance and should not be treated as verified by this Step 0 contract.

Each CitationOccurrence SourceSpan must lie inside the union of its parent CitationGroup SourceSpans on the same source block. Each `PRESENT` ParsedField SourceSpan must similarly lie inside the parent ReferenceEntry's source coverage. Coverage uses block IDs and zero-based, end-exclusive raw-text ranges; adjacent or overlapping parent spans can cover one child range, while a gap cannot. The check permits children on several blocks or PDF pages and permits multiple occurrences to share one group's source range, as with expanded IEEE ranges.

## JSON

Use `dumps(result)` and `loads(json_text)` for `ParsingResult`. For an intermediate result, use `loads(json_text, DocumentExtractionResult)`. JSON keeps snake_case field names, enum strings, Unicode, null values, source spans, and all character origins. Keys are sorted for deterministic output. Deserialization rejects missing and unknown fields, invalid enums, and unsupported schema versions; it then validates the full contract. These JSON objects are internal interchange data, not persisted uploaded documents.

## Developer tests and integration

Install the app's `requirements.txt` in its normal Python environment. Install `pytest` as a **test-only** dependency (`python -m pip install -r requirements-dev.txt`). Run `python -m pytest -q tests/parsing` from the CiteGuard repository root. The package itself uses only Python's standard library and makes no network requests.

The existing `document_extraction.py` is not yet connected to this contract. In Step 1, a caller will need to produce individual raw `TextBlock`s, original DOCX or PDF locations, and their offset maps; the current flat text cannot reconstruct lost locations. Do not treat this Step 0 contract as implementation evidence for reference detection, citation checking, Crossref verification, report generation, or any accuracy target.
