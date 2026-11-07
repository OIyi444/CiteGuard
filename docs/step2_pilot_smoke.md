# Step 2 PDF real-file smoke check

## 中文导读（2026-11-05）

本页记录四份真实 PDF 的少量片段 cross-library 抽查。`PARTIAL` 与 `READING_ORDER_UNCERTAIN` 提醒某些页面无法安全推断顺序；抽查 5/5 等数字仅覆盖选取的片段，不能证明整份文档无遗漏。历史结果和文件名称保持原样。

## 中文关键解释（2026-11-06）

- 本页是四份真实 PDF 的少量文字片段抽查。对照不同提取结果有助发现漏字或顺序差异，但抽样没有覆盖整份 PDF，也不是独立标注的 citation Ground Truth。
- `READING_ORDER_UNCERTAIN`／`PARTIAL` 表示某些区域存在未解决风险；原文中的局部吻合数字只属于当时选中的片段。检查后续引用时应保留这些状态。

**Status:** Limited cross-library spot check on four existing read-only project PDFs; not independent Ground Truth. The source files were not copied into the review ZIP or changed. The selected API style was APA7 solely to exercise the extractor; the files were not verified as APA or IEEE documents.

The Step 2 extractor produced the page/block counts below. For each document, up to five short selected TextBlocks were compared with text extracted independently from the corresponding physical page by the existing `pypdf` library after whitespace folding. Their first raw-character ranges were also checked for available geometry. This checks only those selected snippets and cannot detect all missing or duplicated text.

| Document | Status | Physical pages | TextBlocks | Selected pypdf text checks | Geometry checks | Diagnostic codes |
|---|---|---:|---:|---:|---:|---|
| Chapterexplanation.pdf | SUCCESS | 3 | 5 | 3/3 | 3/3 | IMAGE_SKIPPED |
| CourseOutline-SDD4074--SUBMISSIONPLANNINGSEPT26 (1).pdf | PARTIAL | 3 | 156 | 5/5 | 5/5 | IMAGE_SKIPPED; OVERLAPPING_TEXT; READING_ORDER_UNCERTAIN |
| GuidelinesFYPReportFormat (1).pdf | PARTIAL | 15 | 294 | 5/5 | 5/5 | IMAGE_SKIPPED; OVERLAPPING_TEXT; READING_ORDER_UNCERTAIN |
| Te_Chong_Yi_(SCSJ2400992)_Chapter 3_Methodology.pdf | SUCCESS | 31 | 329 | 5/5 | 5/5 | IMAGE_SKIPPED |

**Total selected checks:** 18/18 text snippets appeared on the same physical pages in pypdf output, and 18/18 had character geometry. The full documents were not independently transcribed or annotated, and the spot checks do not establish reading-order or location accuracy for all text. No verified two-APA/two-IEEE annotated pilot corpus was available. The proposed 95%/95%/100% targets remain unmeasured; no Holdout Test Set was used.
