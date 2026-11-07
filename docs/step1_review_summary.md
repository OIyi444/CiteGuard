# CiteGuard Step 1 updated implementation summary

## 中文导读（2026-11-05）

本页总结 Step 1 当时的代码与测试变动：区别普通图片和可能含字的内容，并处理合并表格单元格重复访问。历史表格里的 `citeguard/` 是当时的 package 路径；现行源码在 `backend/`。原先的测试和 MySQL 环境问题是当次运行证据，不应替换为今日结果。

## 中文关键解释（2026-11-06）

- “Follow-up files modified” 说明当时具体改了哪些代码和测试；“Implementation” 解释普通图片与可能漏字内容的不同 status，以及合并表格单元格的处理。若看到旧 `citeguard/` 路径，请对照当前的 `backend/`，不要把历史路径当成新 import。
- 旧测试通过数证明指定回归运行过；MySQL 环境失败与 DOCX 算法失败要分开看。“Deviations and technical risks” 中未覆盖的 Word 结构仍是限制，不能被测试数量抵消。

**Status:** Targeted follow-up implementation for independent review; quantitative Ground Truth targets remain unvalidated. Scope is Step 1 DOCX extraction and source location tracking only. Parsing Schema 1.0 fields, JSON form, and the approved Aim, Objectives, and Project Scope are unchanged.

## Follow-up files modified or created

| File | Change |
|---|---|
| `citeguard/parsing/docx_extractor.py` | Distinguish ordinary pictures from potentially text-bearing drawings; retain actual cell objects for merged-cell deduplication. |
| `citeguard/parsing/locations.py` | Make `SourceSpan` a slotted dataclass; same fields and value semantics. |
| `citeguard/parsing/offsets.py` | Make `CharacterOrigin` a slotted dataclass; same fields and value semantics. |
| `tests/parsing/test_docx_extractor.py` | Add picture, uncertain-drawing, embedded-text, and 10×10 table regressions. |
| `tests/parsing/test_docx_performance.py` | Add a 100,000-character provenance and memory regression. |
| `tests/parsing/benchmark_docx_memory.py` | Add a fresh-process Windows memory benchmark. |
| `docs/docx_extraction.md`, `docs/step1_pilot_smoke.md`, `docs/step1_test_results.md` | Update behavior, real-file observations, and actual test results. |
| `docs/step1_followup_review.md` | Record review decisions, paired memory results, and remaining limits. |

The updated ZIP also includes the unchanged Step 0 tests and schema fields, remaining Step 1 code/tests/fixtures, developer documents, dependency files, and raw test logs. No Flask application, database, frontend, PDF/OCR, citation detection, matching, or Step 2 code was changed. No upload limit was reduced.

## Implementation

The extractor validates DOCX content and the existing upload-size bound, walks body paragraphs/tables in order, recurses into nested tables, avoids duplicate merged-cell output without losing unrelated cells, and reconstructs paragraph runs/hyperlinks. It creates stable block IDs and logical source paths, preserves raw text, collapses analysis whitespace with original-character spans, leaves DOCX page numbers null, and validates every returned result with the Step 0 validator. An ordinary picture gives an informational diagnostic while reliably extracted body text retains `SUCCESS`; potentially omitted text-bearing or uncertain content produces `PARTIAL` when body text remains.

## Dependencies and verification

Existing Python 3.12.14 and `python-docx==1.2.0` were used. `pytest==8.4.2` was available from separate test tooling; no Step 1 dependency was added to the project. Step 0/1 suite: **108 passed**. Full application suite: **199 passed, 2 failed, 1 skipped**. The same two `/home` MySQL connection failures existed before this follow-up; see `step1_test_results.md` and raw logs.

Five existing project DOCX files were opened for an exploratory smoke check. Selected original XML text and location samples matched in 37 of 37 checks. This is not independently annotated Ground Truth, and no IEEE pilot corpus was verified. No 95% text-recovery, 95% location-correctness, or 100% offset-integrity real-document performance claim is made.

## Deviations and technical risks

The implementation required no Step 0 schema field or JSON deviation. The character-level contract still consumes substantial memory for long documents despite the measured reduction in `step1_followup_review.md`. Ordinary image pixels are not inspected, so text visible only inside an image remains outside scope. Unusual OOXML drawings may remain uncertain and yield `PARTIAL`; reliable extracted TextBlocks remain available. DOCX pagination cannot be derived reliably from `python-docx`. Formal four-document pilot evaluation is deferred because a verified independently annotated two-APA/two-IEEE set was unavailable. The extractor remains standalone; no upload-route integration or Step 2 work was started.
