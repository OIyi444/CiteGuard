# CiteGuard Step 3 locked APA segmentation review

## 中文导读（2026-11-05）

本页说明缺少作者末尾句点的组织作者，例如 `World Health Organization (2024)`，仍应与上一条分开以供以后 O3 检查。该新边界需要独立 source block 和前一条完整证据；因为标点异常，结果保留 `AMBIGUOUS`，不虚称完全确定。

## 中文关键解释（2026-11-06）

- `World Health Organization (2024)` 缺少组织作者后的句点，但仍可能是独立 Reference；不能因为 O3 以后会检查标点，就在 Step 3 把它吞入上一条。
- 该边界结合独立 block、前条完整性与日期／标题证据建立，同时保留 `AMBIGUOUS`。这样 Step 5A 和 Step 7 能看到原文与 SourceSpan，却不会误以为分段已完全确定。

**Status:** Proposed, narrowly scoped Step 3 correction for independent technical review. The parsing heuristics and quantitative Ground Truth accuracy targets are not independently validated. Parsing Schema 1.0 and the approved FYP scope are unchanged.

## Change

The APA segmenter now recognises a capitalised multiword organisational author followed directly by a parenthesised publication date and a title, even when the author period is missing. It only splits this candidate when it begins in a different original source block and the preceding entry has both a publication date and completed ending. The new entry is `AMBIGUOUS`, preserving the malformed punctuation for later O3 checking. An incomplete preceding entry or a candidate in the same block remains one ambiguous entry. A continuation without the required date punctuation is not split.

This is a boundary heuristic only. It does not parse fields, correct punctuation, or perform O3 checking. A title with the same surface shape may be indistinguishable from an organisational author, so the result deliberately remains `AMBIGUOUS`.

## Files

- Modified: `citeguard/parsing/reference_entry_segmenter.py` and `docs/reference_detection.md`.
- Added: `tests/parsing/test_reference_step3_locked.py` (12 DOCX/PDF cases), this review summary and `docs/step3_locked_test_results.md`.
- Preserved byte for byte from `CiteGuard_Step3_Review_Final.zip`: all other parsing source and tests, including Step 0–2 and `reference_section_detector.py`.

No Flask, MySQL, frontend, Step 2, section detection, Step 4, branching or broad refactoring work was done.

## Real documents and limitations

Both existing `CiteGuard_Chapter_2_V6.docx` project copies still produce 29 separate entries. Each entry was individually checked against its original paragraph text, order and SourceSpan using the included read-only verifier; results are in `test_results/step3_locked_chapter2_verification.json`. The originals are not redistributed in the package.

The 75-page Interim Report PDF's previously documented Step 2 reading-order uncertainty on physical pages 73–75 remains an integration-review item. This correction does not change Step 2 or override its `AMBIGUOUS` result. Other malformed organisational names and title-first forms may still require human review. No Ground Truth accuracy claim is made.

See `step3_locked_test_results.md` for commands and actual results.
