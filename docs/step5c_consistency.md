# CiteGuard V2 Step 5C — Internal Consistency Checking

## 中文导读（2026-11-05）

Step 5C 利用已验证的 Parsing 和 Step 5B Matching 产生独立 `ConsistencyResult`。Missing 需要可靠覆盖；Uncited 不能重复警告 ambiguous candidate；Duplicate 要有 DOI 或足够书目身份，不能只靠同作者同年份。`REVIEW_REQUIRED` 是人工复核状态，不是确认错误。

## 中文关键解释（2026-11-06）

- **输入与输出：**`check_consistency(result, matching)` 接收 Parsing 与 Matching 对象，另建 `ConsistencyResult`，不会覆盖 Schema 1.0。每项 finding 有 issue type、citation/reference IDs、证据、SourceSpans 与确认／复核状态。
- **三类核心判断：**Missing 需要可靠的 References 覆盖；同一 IEEE 编号多次出现可合成一个 issue，同时保留全部受影响位置。Uncited 要排除已经是 ambiguous candidate 的 entry，避免重复提醒。Duplicate 需相同 DOI、足够作者／年份／标题或准确原文；同作者同年份不足够。
- **为何不能全确认：**`PARTIAL`、含糊分段和不可靠 citation detection 会影响“没有出现”的结论。`REVIEW_REQUIRED` 提示人工审阅，不应与 confirmed issue 混计；下方复杂度讨论仅针对已有字段和当前条目规模。

**Status:** Implementation for independent review. These results are algorithm outputs, not independently validated accuracy figures. The approved project scope and Parsing Schema 1.0 are unchanged.

## Flow and contract

`process_document(bytes, filename, style, document_id)` produces the validated Schema 1.0 result. `match_citations(result)` produces one Step 5B decision per detected occurrence. `check_consistency(result, matching)` consumes those two objects and returns a separate immutable `ConsistencyResult`. It changes neither input and does not call Flask, MySQL, Crossref or a report generator.

Each `ConsistencyFinding` contains a deterministic ID, issue type, confirmation or review state, related citation/reference IDs, original `SourceSpan` locations, machine-readable evidence and a reason. The issue types are missing reference, uncited reference, duplicate reference, IEEE numbering conflict, and uncertain citation–reference link. `REVIEW_REQUIRED` is deliberately not a confirmed error.

## Rules and decisions

- **Missing reference:** A `RECOGNISED` occurrence with Step 5B `UNMATCHED` becomes confirmed only when extraction is `SUCCESS` and the reference region is `FOUND` or `CONFIRMED_ABSENT`. Repeated IEEE numbers or APA author/date/suffix keys share one finding; its `citation_ids` and `source_spans` retain every affected occurrence. An incomplete key is kept separate rather than merged speculatively. This is the Step 5C issue-count policy, so a later report should count findings as issues and list their occurrences as affected locations. Incomplete coverage becomes an uncertain link for review. `UNRESOLVED` and `AMBIGUOUS` decisions retain candidate IDs and cited/reference dates as review findings, including a possible publication-year conflict.
- **Uncited reference:** Repeated citations count as linked when any `DIRECT` or `PROBABLE` decision names the reference. References named as candidates by `AMBIGUOUS` or `UNRESOLVED` decisions are represented by those uncertain-link findings and do not receive a second potential-uncited warning. Other references without a possible link remain assessable. A reference without a reliable link is confirmed uncited only with complete extraction, a reliable reference region, a confident entry boundary, no ambiguous/unresolved citation decisions or groups, and no supported duplicate relation. Other cases require review.
- **Duplicate reference:** A pair is supported by equal normalised DOI values, equal available author/year/suffix/title fields, or equal original reference text after case/whitespace normalisation. IEEE labels are ignored only for the exact-text comparison. Shared author and year alone are insufficient; different year suffixes are distinct unless independent DOI or exact-text evidence agrees. Ambiguous entry boundaries downgrade a duplicate to review. A reused IEEE number with different content is separately labelled a numbering conflict, not a duplicate.
- **Source evidence:** Findings point to the original citation and/or reference spans. Source IDs and raw offsets remain those of Schema 1.0. The checker does not edit, merge or discard reference entries.

The simplest workable algorithm is a pass over occurrences and entries, followed by pairwise reference comparison. A DOI or metadata index would reduce pairwise work but adds state and complexity without a demonstrated need at current document sizes. Expected time is O(C + R²), where C is occurrence count and R is reference count, beyond the existing Step 5B matching cost. Memory is O(C + R + P), where P is the number of supported duplicate/number-conflict pairs retained. Confirmed missing findings are keyed in a dictionary during the occurrence pass, so repeated citations add their original IDs and spans without another reference scan.

## Practical limits

- A confirmed finding means the available text, boundaries and current parser/matcher support that outcome. It does not mean independent ground truth has established 100% checking accuracy.
- A successfully extracted document may still contain citation wording the Step 4 detector cannot recognise. Manual review and independently annotated documents remain necessary for accuracy measurement.
- Strong bibliographic identity uses only fields Step 5A actually parsed as `PRESENT`; incomplete metadata may leave real duplicates unidentified.
- DOI normalisation handles common `doi:` and `doi.org/` forms. It does not resolve DOI redirects or external metadata.
- No Crossref, textual APA/IEEE rule checks, user-facing Checking Report, History persistence or upload response change is included.

## Developer inspection

`python -m tools.inspect_document .\path\paper.docx --style APA7 --findings` prints all findings; `--finding cf000001` selects one. The default summary shows confirmed and review counts. `--json` continues to export only Parsing Schema 1.0 and requires an explicit new output path.
