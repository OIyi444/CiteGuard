# CiteGuard Step 3: reference section detection and entry segmentation

## 中文导读（2026-11-05）

Reference Detection 先找主 References 区域，再由 `segment_reference_entries()` 切出独立条目；两个判断不能混成一条 Regex。APA 起点依赖作者日期和结构证据，IEEE 编号通常更强；边界不可靠时应保留 `AMBIGUOUS`。原文是 Step 3 阶段说明，现行 import 根路径为 `backend.parsing`。

## 中文关键解释（2026-11-06）

- **先找区域：**`detect_reference_section()` 评估 References 标题、位置、后续书目连续性及 TOC／附录语境。分数是固定的 heuristic 排序，不是 80% 之类的概率。`FOUND` 需要足够证据；有冲突时用 `AMBIGUOUS`，只有完整提取且无合理信号才可 `CONFIRMED_ABSENT`。
- **再切条目：**`segment_reference_entries()` 只处理已定位的区域。APA 利用作者、日期、段落边界和前条完整性；IEEE 编号起点较强。一个 DOCX 段落或 PDF line 不必然就是一条 Reference；跨 block／跨页的字段仍由多个 SourceSpans 保存。
- **为何保守：**Unicode 姓氏、长作者列、`n.d.-a`、组织作者、title-first 与缺句点等情况可能像新条目，也可能是上一条的续行。证据不足时分开并标 `AMBIGUOUS`，或保留待审查；不能为了凑条数把 uncertain 变成 `CONFIDENT`。

**Status:** Controlled Step 3 implementation of the approved contract. The heuristics and proposed quantitative targets are not independently validated. Parsing Schema `1.0` is unchanged.

## Public calls

```python
from backend.parsing.reference_section_detector import detect_reference_section
from backend.parsing.reference_entry_segmenter import (
    segment_reference_entries, build_reference_parsing_result, validate_step3_result,
)

region, detection_diagnostics = detect_reference_section(extraction)
entries, segmentation_diagnostics = segment_reference_entries(extraction, region)
result = build_reference_parsing_result(extraction)
```

`extraction` is a validated Step 1 DOCX or Step 2 selectable-text PDF `DocumentExtractionResult`, including the user-selected `APA7` or `IEEE` style. The detector and segmenter are independently callable. The combined handoff returns a Schema 1.0 `ParsingResult` with empty citation groups and occurrences. It does not perform in-text detection, reference-field parsing, matching, or any Objective 1–3 checking decision.

## Reference section detector

The detector reads raw-text lines in `TextBlock.order_index` order and retains each line's original zero-based, end-exclusive `SourceSpan`. It accepts exact case-insensitive `References`, `Reference`, `Reference List`, numbered forms such as `5.0 References`, and lower-priority `Bibliography`. An ordinary paragraph mentioning “reference” does not match. It excludes dotted-leader/page-number contents entries, exact headings inside an identified Table of Contents region, and headings within an appendix. Table of Contents context follows its title and contents structure rather than a fixed backward line count; a page change, a section heading, or immediate bibliographic evidence can end that context. A plain DOCX table-cell label and an isolated PDF word within an existing source block are not treated as independent section headings.

Candidate content continues until another eligible reference heading, an appendix/chapter/conclusion heading, an exact numbered major heading such as `6.0 Conclusion`, an extracted DOCX heading block, or the document end. A longer bibliographic line beginning with a number, such as `6.0 Conclusion of the study...`, is not an exact major-section boundary. Page breaks alone do not terminate a region. Short numeric/roman page labels and dotted contents lines are not treated as bibliographic content. APA evidence includes Unicode-capitalised author or title text near a parenthesised year/`n.d.`, including long author lists; IEEE evidence includes a bracketed number with following text. A clear heading with incomplete text may still produce a region, while a heading with no assessable content remains `AMBIGUOUS`.

The deterministic **heuristic ranking is not a probability**: a standard heading receives 4 points, `Bibliography` 2; up to two strong bibliographic lines add 2 each; one weak line adds 1; when there is content but no date/number signal, one point is added. A `Bibliography` candidate requires a strong signal. Candidate position is recorded and used to exclude contents/appendix context, but does not resolve close candidates. Candidates whose scores differ by at most one point remain `AMBIGUOUS`. These weights and cutoffs need independent Ground Truth evaluation.

`ReferenceRegion.heading_text` and `heading_block_id` describe the heading. `ReferenceRegion.source_spans` contain only selected content ranges after it. The first and last spans identify the content start and end; there is no new public boundary field. `evidence` records the heading, position, signal counts and content-line count. `diagnostic_ids` link unresolved or extraction-limited results to technical diagnostics.

`CONFIRMED_ABSENT` is returned only for `SUCCESS` extraction with no eligible main heading and no bibliographic signal outside appendices. This is a conservative structural conclusion based on the extracted text, not proof about hidden content. `FAILED` extraction and unsupported or uncertain relevant content produce `AMBIGUOUS`. `PARTIAL` extraction can still yield `FOUND` when the detected region is unaffected. Source-block quality flags and page-specific PDF diagnostics are considered; because Schema 1.0 diagnostics have no source-location field, PDF page numbers in existing messages are used for coarse affected-region assessment.

## Entry segmenter

The segmenter consumes a `FOUND` region's source spans. For APA7 it starts entries at author/title plus parenthesised date signals, including `n.d.`, `n.d.-a`/`n.d.-b`, year-letter suffixes and full year–month–day dates. Unicode initials, lowercase surname particles and author lists longer than 100 characters are accepted. Clear repeated author/date starts can split several entries in one DOCX paragraph when a sentence boundary separates them. An author list or date wrapped onto following lines can start a separate entry, but that boundary remains `AMBIGUOUS`; a final author after a line ending in comma or ampersand is kept with the same entry. Organisational or title-first starts require a separate source block and evidence that the preceding entry was complete; their boundary remains `AMBIGUOUS`. A capitalised multiword organisational author missing its period before the parenthesised date (for example, `United Nations (2024).`) follows this same conservative boundary rule. Other PDF lines and DOCX paragraphs can continue the current entry; a plausible continuation without sufficient boundary evidence may mark the entry `AMBIGUOUS` rather than forcing a split. Incomplete first entries are retained. This deliberately leaves some malformed boundaries unresolved.

For IEEE, a bracketed integer at the beginning of a source line is primary start evidence. Explicit numbers are preserved, including gaps, repeats and out-of-order values. A convincing unlabelled author start after a completed entry is retained as an `AMBIGUOUS` entry. A bracketed number inside an ordinary line is not automatically a new entry. Printed PDF page labels and short page-top headers with supporting evidence are skipped as entries; uncertain headers may still require review.

If a `FOUND` heading leaves no segmentable entry after page furniture is removed, the combined handoff changes the region to `AMBIGUOUS` and records `NO_SEGMENTABLE_REFERENCE_ENTRIES` while retaining the heading evidence.

Each entry gets a deterministic `ref000001`-style ID and zero-based index. `raw_text` joins source chunks with a single analysis separator; those separators are not claimed to be original characters. Every `SourceSpan` still points to exact original raw text, including separate blocks/pages. Punctuation and IEEE labels within chunks are preserved. `analysis_text` collapses whitespace for later use. `parsed_reference` remains null. The segmentation status is `CONFIDENT` or `AMBIGUOUS`; ambiguous starts receive technical diagnostics and must not become definitive downstream missing/uncited/duplicate findings.

`validate_step3_result` calls the existing Schema 1.0 validator and additionally checks that each entry's complete source coverage is inside the parent region's source ranges, by block ID and raw offsets. This Step 3-specific invariant does not alter the accepted Step 0 validator's broader legacy semantics. The combined handoff invokes it automatically. Standalone consumers of a `ParsingResult` produced elsewhere should invoke it before treating Step 3 entries as trusted.

## Limitations and later integration

- A genuinely unheaded or unusually titled reference list may remain `AMBIGUOUS`; it is never silently treated as confidently absent when bibliographic evidence is present.
- Malformed APA entries without a clear date/start may be combined into one ambiguous candidate. A misleading date pattern can also create an incorrect split. Independent annotation is needed to tune these rules.
- The supported full-date recognition is the year followed by a named month and day. Other valid or malformed publication-date forms may remain unresolved. Organisational and title-first boundaries are deliberately ambiguous even when separated, because text alone may not prove whether the line is an author/title or a continuation.
- The missing-period organisational heuristic requires a capitalised multiword name, a parenthesised date followed by a period and text, a separate source block, and a completed preceding entry. If those structural signals are missing, the text stays attached with ambiguous segmentation rather than being split confidently. A title with the same shape may still look like an organisation, so any new boundary from this rule remains `AMBIGUOUS`.
- Complex PDF columns or overlapping text follow Step 2's uncertainty flags and do not yield confident Step 3 entries. The detector does not reorder them.
- The reviewed 75-page Interim report PDF now identifies the physical page 73 `References` heading without a competing-heading diagnostic. Its pages 73–75 retain `READING_ORDER_UNCERTAIN`, so the region remains `AMBIGUOUS` and no reference entries are emitted. This is an intentional conservative outcome, not an independently validated accuracy result.
- A genuine section heading placed as plain text in a DOCX table cell may remain unresolved; a table-cell label alone is insufficient heading evidence. Exact numbered section endings outside the implemented major-heading vocabulary may also need review.
- DOCX headings are inferred from the existing extractor's heading style classification. PDF generic section headings lack an equivalent structure and may need manual review.
- The Step 2 PDF geometry sidecar is not serialized into Schema 1.0. A future report needing exact character boxes must retain that sidecar or re-extract it separately.
- No OCR, image-based citation extraction, mixed-style processing, Crossref lookup, or reference-field parsing is added.

See `step3_test_results.md` for the original Step 3 results, `step3_updated_test_results.md` for the first targeted follow-up, `step3_final_test_results.md` for the Chapter 2 correction, and `step3_locked_test_results.md` for this last targeted correction. Ground Truth accuracy targets remain unverified.
