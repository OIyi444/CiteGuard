# CiteGuard Step 3 targeted follow-up review

## 中文导读（2026-11-05）

这份记录追踪 Unicode/长作者、PDF 假 References heading、编号章节边界和短 TOC 等四类问题。判断 heading 时结合上下文和书目连续性；若证据仍冲突，保持 `AMBIGUOUS`。旧测试和旧路径是历史证据，现行源码在 `backend/parsing/`。

## 中文关键解释（2026-11-06）

- 四类历史问题分别是 Unicode／长作者、PDF 内容中的假 References 标题、编号大章节边界以及短 Table of Contents。Section Detector 需要利用前后内容和 bibliographic continuity，不能把孤立单词直接当标题。
- 如果真正的 heading 与读取顺序仍冲突，`AMBIGUOUS` 是正确的保守输出；它不是“必须修成 FOUND”的测试失败。该页保持当时的源码和回归说明。

**Status:** Proposed, controlled Step 3 correction for independent technical review. The heuristics have not been validated against an annotated Ground Truth set. Parsing Schema 1.0, the approved FYP scope, and all Step 0–2 source and tests are unchanged.

## Changes

1. **APA entry starts:** Removed the ASCII-only initial and 100-character author-prefix restriction. Unicode surnames and long author lists can begin separate entries. Wrapped author/date evidence can split an entry, with `AMBIGUOUS` segmentation status where the boundary remains uncertain. The same logic supports two starts inside one DOCX paragraph.
2. **Heading candidates:** A word isolated inside a continuing PDF source block, or a plain DOCX table-cell label, does not compete with a true reference heading. The same eligible-heading set is used to delimit candidate content. Genuine competing sections still return `AMBIGUOUS`.
3. **Section boundary:** Exact numbered major headings such as `6.0 Conclusion` end the region. Longer bibliographic lines beginning with similar numbers do not.
4. **Short Table of Contents:** Context now follows structural contents evidence and can end at a page change, section heading, or reference heading followed by bibliographic text. A lone contents entry remains ineligible.

## Modified and added files

Modified Step 3 files:

- `citeguard/parsing/reference_section_detector.py`
- `citeguard/parsing/reference_entry_segmenter.py`
- `docs/reference_detection.md`

Added review files:

- `tests/parsing/test_reference_step3_review.py` — 26 regression tests using the Step 1 DOCX and Step 2 PDF extractors, including positive and negative cases.
- `tests/parsing/spot_check_real_interim_step3.py` — read-only spot-check script for a separately supplied PDF.
- `tests/fixtures/step3_review/` — seven saved DOCX/PDF fixtures and their generator.
- `docs/step3_followup_review.md` and `docs/step3_updated_test_results.md`.

All other parsing source and tests match the original `CiteGuard_Step3_Review.zip` byte for byte. The application, database, frontend, and requirements files were not modified. No Step 4 implementation was added.

## Review limits

- The real Interim report PDF's section is located on physical page 73, but Step 2 flags reading order uncertainty on pages 73–75. Step 3 therefore returns `AMBIGUOUS`, not `FOUND`, and emits no reference entries. Treating this as a confident extraction would exceed the available evidence.
- Unusual reference headings, malformed APA author/date patterns, and other numbered major headings may still need manual review. The new recognition rules are intentionally bounded to the tested patterns.
- Quantitative Ground Truth accuracy targets remain unverified until independently annotated documents are available.

See `step3_updated_test_results.md` for executed commands and actual outcomes.
