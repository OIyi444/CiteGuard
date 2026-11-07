# CiteGuard Step 5B — Citation–Reference Matching

## 中文导读（2026-11-05）

Step 5B 的 `match_citations()` 为每个 `CitationOccurrence` 产生独立 `MatchDecision`。`DIRECT` 需要可靠的编号或作者日期证据；有限 Progressive Matching 可给 `PROBABLE`，多个候选或边界不可靠时保留不确定状态和 `SourceSpan`。Matching 本身不等于确认 Missing Reference。

## 中文关键解释（2026-11-06）

- **Decision 是什么：**一个 `CitationOccurrence` 对应一个 `MatchDecision`，候选 ReferenceEntry 连同原文位置保存。`DIRECT` 依赖可信的 APA 作者／日期／suffix 或 IEEE 编号；`PROBABLE` 只允许明示的少数变体，如重音折叠或组织首字母缩写。
- **不确定性如何处理：**多个候选是 `AMBIGUOUS`；相近作者但年份冲突、或 Step 3 边界不可靠时是 `UNRESOLVED` 并保留候选。`UNMATCHED` 只说明当前解析结果无支持的对应项，不能直接判 Missing Reference。
- **测试怎么读：**21 个手工 label 是构造样本，原始数量及状态分布留在下方。Chapter 2 的 34 个 decision 和 Interim PDF 的保守输出是可重复观察，不代表每项都已人工独立标注。

**Status:** targeted final correction, proposed for independent review. These results are not validated accuracy estimates or user-facing checking findings.

## Input and output

`match_citations(parsing_result)` consumes the already produced, validated Parsing Schema 1.0 result. It creates a separate immutable `MatchingResult` with one `MatchDecision` for each existing `CitationOccurrence`. It does not extract the document again, change Schema 1.0, alter parsed objects, call Flask/MySQL, or generate O1–O3 findings. A decision contains the occurrence/group IDs, citation SourceSpans, status, cited date, reason and zero or more reference candidates. Each candidate carries the original ReferenceEntry SourceSpans, parsed-field evidence spans, reference date and Step 3 segmentation status. Thus a caller can inspect uncertainty through `MatchStatus` and `SegmentationStatus`, without parsing a free-text reason.

| Status | Meaning in this implementation |
|---|---|
| `DIRECT` | One reference with a `CONFIDENT` boundary has the same sourced APA author/date/suffix key, or one IEEE entry with a `CONFIDENT` boundary has the cited number. It describes the matching key, not a verified bibliographic fact. |
| `PROBABLE` | One APA reference with a `CONFIDENT` boundary matches an explicit progressive rule: accent folding, recognised surname-particle omission, or a full organisational-name initialism, always with the same date/suffix. |
| `AMBIGUOUS` | Multiple supported entries remain for the same exact/progressive APA key or IEEE number. |
| `UNMATCHED` | The currently parsed entries provide no supported candidate, and the available reference data is sufficiently complete for this local comparison. It is **not** a missing-reference finding. |
| `UNRESOLVED` | Detection, region, citation metadata, reference metadata/boundaries, numbered context, or a possible author–publication-year conflict prevents a confirmed local match. A supported candidate may be retained. |

For APA, exact full author order is required, except `et al.` may use the first surname only when the reference has at least three parsed authors. The year or `n.d.` and any suffix must agree for a `DIRECT` or `PROBABLE` result. Similar spelling or a shared year alone never creates a candidate. Multiple candidates are retained in document order. If Step 3 marks an otherwise matching entry's boundary `AMBIGUOUS`, the result is `UNRESOLVED` with that candidate and its provenance, consistently with IEEE. This includes well-formed organisational and `n.d.` entries that Step 3 conservatively marks ambiguous; Step 3 has not been changed.

When no same-date candidate is found, a sourced author match with a different four-digit publication year is retained as a **possible mismatch candidate**. This result is `UNRESOLVED`, never `DIRECT` or `PROBABLE`; all such candidates are kept. Both the cited date and each reference date are available as structured fields, and the reason identifies the conflict. This is a local O2 matching aid, not a confirmed year-format or missing-reference finding. Author agreement uses only the existing exact or narrow progressive rules; no fuzzy surname or year-only matching is introduced. An uncertain unmatched search stays `UNRESOLVED`.

For IEEE, recognised occurrence numbers map to numbered entries. Duplicate numbers remain `AMBIGUOUS`; uncertain numbered-entry boundaries remain `UNRESOLVED`. A bracketed number following a numbered section/figure/table label is never promoted to a confirmed match here. If Step 4 omitted `Smith (2022). The study found...`, matching creates no synthetic occurrence or decision. These limitations are left visible for later review, rather than changing approved Step 4 detection.

## Manually labelled examples

`tests/fixtures/step5b/manual_matching_cases.json` retains the 21 earlier manually labelled cases. Four labels were explicitly corrected for the new boundary policy: full organisational author, `n.d.-a`, `n.d.-b`, and organisational initialism now remain `UNRESOLVED` with the same candidate, because their Step 3 entry boundaries are `AMBIGUOUS`. All 21 current labels agree with real DOCX extraction and matching: 6 `DIRECT`, 2 `PROBABLE`, 3 `AMBIGUOUS`, 3 `UNMATCHED`, and 7 `UNRESOLVED`; 0 label disagreements. The examples include APA narrative/parenthetical/multiple authors/`et al.`/organisations/year suffix/`n.d.-a` and `n.d.-b`, progressive accent/particle/acronym cases, duplicate references, missing suffix, and IEEE number/duplicate/context cases. Selected cases also run through selectable-text PDF. Grouped/ranged IEEE citations and multi-source APA groups are tested separately. This is a constructed test set, not a representative Ground Truth sample; no accuracy percentage is claimed.

## Real-document observations

The actual `CiteGuard_Chapter_2_V6.docx` remains `PARTIAL` extraction with a `FOUND` reference region, 29 ReferenceEntries, 34 CitationGroups and 34 CitationOccurrences. The matcher emits 34 decisions, all with one `DIRECT` candidate from the existing parsed fields. This is a reproducible pipeline observation; independent annotation of all 34 match decisions has not been completed. The known `Interim_Report_Ambiguous.pdf` remains `PARTIAL` with an `AMBIGUOUS` reference region and 38 occurrences. All 38 decisions are `UNRESOLVED`, with no candidate promoted to a match. `review_results/real_document_matching.txt` records each decision.

## Remaining limits

- Step 4 citation detection determines which occurrences exist. A missed narrative citation is absent here; a falsely recognised bracketed label can only be suppressed where its context is identifiable from the source block.
- `PROBABLE` initialism matching is intentionally limited to the initial letters of one parsed organisational author. No alias registry or fuzzy-name search is introduced.
- APA match status does not independently validate the accuracy of Step 3 boundaries or Step 5A fields. The matching status and candidate's structured segmentation status must be considered by any later consistency-checking phase.
- The year-conflict fallback needs a source-backed author comparison and two different four-digit years. `n.d.` versus a year, suffix-only conflicts, and unsupported aliases remain outside this narrow fallback.
- A partial extraction with a reliably found reference region may still yield local matches, but omitted content and reading-order uncertainty can affect completeness. The ambiguous Interim PDF is not forced into a result.
- No Step 5C consistency findings, Crossref checks, textual rules, checking reports, history records or upload response changes are implemented.
