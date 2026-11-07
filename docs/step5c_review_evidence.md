# CiteGuard V2 — Step 5B Fixes and Step 5C Review Evidence

## 中文导读（2026-11-05）

本页综合记录 PDF overlap、APA narrative、匹配证据与 Step 5C 结果的历史 before/after。重点是只把真正受影响的 PDF block 标为不可靠，并让不确定候选保留来源，避免误报。测试集合与当时的 upload 双提取观察均保留为历史证据。

## 中文关键解释（2026-11-06）

- 这份较长审查记录把 PDF overlap、APA narrative、Step 5B 匹配与 Step 5C 一致性连接起来。真正重叠只应标记受影响的 PDF block，安全正文 Citation 仍可用；SourceSpan 让后续判断可回查原文。
- 若 Reference 边界 `AMBIGUOUS` 或引用年份冲突，Matching 应结构化保留候选而非确认。Step 5C 再据此区分 Missing／Uncited／Duplicate 和 `REVIEW_REQUIRED`。下方测试与 26 个手工文件观察并非统一独立 Ground Truth；Flask 双提取的成本也只是当时实测。

**Status:** Proposed implementation for independent technical review. The findings and counts below are observed software outputs, not independently annotated accuracy results. No approved objective, scope or Parsing Schema 1.0 field was changed.

## Skills, branch and checkpoint

The installed `code-and-algorithm-craft` skill and its `references/engineering.md`, `references/algorithm-reasoning.md` and `references/source-notes.md` were present and accessible before code changes. The engineering and algorithm references guided the narrow changes; no book was copied. The repository branch was `V2-Development`; pre-existing uncommitted work was preserved. A pre-edit file/hash and Git-status checkpoint is in the review evidence. `main` and existing tags were not changed.

## Confirmed defect results

| Case | Before correction | After correction | Interpretation |
| --- | --- | --- | --- |
| `example 01.pdf`, IEEE | 4 references, 4 occurrences, `PARTIAL`, `OVERLAPPING_TEXT` | 4 references, 18 occurrences, `SUCCESS`, no false overlap | The PDF itself contains 18 body citation occurrences. Its DOCX counterpart has 8 and contains substantially less text. The requested PDF target of 8 was an assertion based on nonidentical files. |
| `example 01.docx`, IEEE | 4 references, 8 occurrences | 4 references, 8 occurrences | Existing behavior preserved. |
| `example 14.pdf`, IEEE | 4 references, 5 groups, 6 occurrences, false `OVERLAPPING_TEXT` | 4 references, 13 groups, 15 occurrences, no false overlap; two `IMAGE_SKIPPED` information diagnostics | The supplied manually checked group/occurrence targets are met. |
| Actual 75-page Interim PDF | `AMBIGUOUS` reference region due reading-order uncertainty on pages 73–75 | Same conservative `AMBIGUOUS` region, 37 groups, 38 occurrences; zero confirmed Step 5C findings | Genuine page-order uncertainty remains visible. |
| APA narrative `Smith (2022). The study found ...` before a detected References section | No occurrence | One source-backed narrative occurrence and direct match | Unheaded reference-like content without a reliable section boundary remains excluded. |
| IEEE `Please see Section 2 [1]` | Detector emits a bracket candidate; Step 5B returns `UNRESOLVED` | Same conservative outcome | Context alone cannot certify it as a citation. Step 5C does not turn this into a confirmed missing/uncited error. |

The current local Step 5B baseline **already** contained the independent review corrections for an ambiguous reference boundary and an author-match/publication-year conflict. Regression tests confirm `UNRESOLVED` with a source-backed candidate for both APA and IEEE boundary uncertainty, and for APA `2023` citation versus `2022` reference. No Step 3 change was made to conceal uncertainty.

## Algorithm and code-quality decisions

### PDF overlap and provenance

The old PDF overlap rule treated any line-box intersection above 1 pt as uncertain and propagated one overlapping pair to every block on its page. The real examples had title lines with about 1.87 pt vertical intersection, about 7.2% of the smaller line height. The selected rule requires more than 1 pt and more than 20% of the smaller line height, then flags only blocks containing true overlapping lines. Page diagnostics remain for genuine overlap. In-block detection can use separate safe blocks on the same page. Cross-block reconstruction remains disabled for any page with a true overlap; reading-order uncertain pages remain conservative. This uses the existing line boxes and original raw-text offsets. The overlap search remains O(L²) in the number of PDF lines per page, as before; no new index or geometry architecture was justified by the tested documents.

An alternative was to remove the overlap check, which would lose real warnings. Another was to mark every page block uncertain, which caused the observed false negatives. The selected local approach passed real-file and synthetic tests for harmless title overlap, genuine text overlap, multicolumn ordering and cross-block reconstruction.

### APA narrative boundary

The Step 4 detector now uses a confirmed reference cutoff when deciding whether a narrative-looking line before the reference section should be excluded as a bibliography line. Without a reliable cutoff, the existing conservative bibliography exclusion remains. This is a one-condition change; broader prose heuristics would risk false positives on unheaded references.

### Step 5C consistency

The checker is a separate Flask/MySQL-independent module. It reuses Step 0–5B objects and preserves all original IDs and SourceSpans. It uses direct/probable links for cited references, handles repeated occurrences, retains conflict candidates, downgrades findings under incomplete extraction or ambiguous boundaries, compares DOI/strong metadata/exact text for duplicates, and reports different IEEE entries with reused numbering separately. Duplicate references are retained. Pairwise comparison is O(R²) in reference count; at present document sizes a more complex index has no measured benefit. See `docs/step5c_consistency.md` for the full rule contract and limitations.

The code-quality review was limited to touched modules. No package rename, broad Flask refactor, helper-module migration, new library, parser-schema edit or Step 0–3 algorithm change was made.

## Real-file and coverage audit

- The real Chapter 2 DOCX had 29 nonempty reference paragraphs. All 29 output entries individually matched the corresponding original paragraph text, order, entry index and source-span reconstruction. The verification log lists each entry.
- The 29 files in `tools/manual_test/` were available. The first scan covered 25 files; a second targeted scan covered the remaining four. The long 132-page IEEE and 142-page APA7 pairs were processed in their document-stated styles. Other style runs are exploratory and have no ground-truth interpretation. `example 15.pdf` is image-only and returns `FAILED`, which is within the approved unsupported-input scope.
- All scanned Parsing Schema 1.0 results passed validation. The 75-page Interim PDF remains safe and unresolved. Its pages 73–75 retain `READING_ORDER_UNCERTAIN`.
- The supplied manually checked values for `example 14.pdf` were reproduced. For `example 01.pdf`, direct inspection of its extracted body shows 18 citation brackets, while its DOCX has 8; no file-specific count was hard-coded.

## Flask upload and database audit

`app.py` `/upload` first invokes `document_extraction.extract_document(data, filename)` using `python-docx`/`pypdf`; it then invokes `citeguard.document_processing.process_document(...)` using the structured DOCX/PyMuPDF pipeline. Thus the document is extracted twice. The current route still returns the legacy extraction-only response and catches/logs structured-processing exceptions. This assignment leaves that behavior unchanged. A future separately reviewed single-pass migration should reconcile the existing safety validation, exact response contract and failure handling before replacing the path.

One-run isolated-process timing and sampled RSS measurements are in `review_results/upload_benchmark_results.txt`; 5 ms sampling may miss brief peaks. For `example 14.pdf`, legacy was 0.094 s / 4.9 MiB RSS growth, structured 0.769 s / 33.2 MiB, and double 0.854 s / 36.9 MiB. For real Chapter 2 DOCX, legacy was 0.043 s / 10.5 MiB, structured 6.866 s / 17.3 MiB, and double 6.804 s / 23.3 MiB. The Chapter 2 time difference is within one-run noise; the measurements establish repeated work and extra peak memory, not a validated throughput prediction.

`tests/test_db_connection.py` still requires **exactly four** tables; Google authentication code uses `ExternalIdentity`, and earlier repository integration notes report a five-table live schema. The current read-only smoke command failed to connect to local MySQL, so the present schema could not be reverified. The test was left unchanged. The minimal future correction, once connection is available, is to include `ExternalIdentity` in the expected set or check the required-table subset as appropriate to the actual schema. No database schema or Google authentication behavior was changed.

## Test and environment status

Before Step 5C, the full application suite passed: `522 passed, 1 skipped, 29 subtests passed` in 251.56 s. This includes the new PDF and Step 4 regression tests. The final full suite after Step 5C passed: **`546 passed, 1 skipped, 29 subtests passed` in 291.13 s**. The new Step 5C and CLI targeted suite passed **29/29**. The skipped test is reported by pytest, not treated as a pass. The standalone MySQL smoke check could not run to completion because the local MySQL connection failed; the first direct script invocation also lacked a repository `PYTHONPATH`, and the corrected invocation reached the connection check. Deterministic two-run comparisons passed for `example 01.pdf`, `example 14.pdf` and the real Chapter 2 DOCX across Schema 1.0, matching and consistency outputs.

## Remaining limitations

- Independently annotated ground truth is unavailable for most manual files; accuracy targets remain unverified.
- The actual Interim PDF reference pages retain Step 2 reading-order ambiguity. Step 5C cannot confirm missing or uncited findings there.
- The IEEE numbered-section candidate remains `UNRESOLVED` in matching. Step 4 still records the bracket token as detected; review should consider whether a later detector refinement is supported by stronger context evidence.
- PDF line-box overlap uses a measured threshold and local flags; unusual fonts, rotated overlays or complex graphics may still need manual review.
- Image-only PDFs and citations inside images remain unsupported. No OCR was added.
- The Flask upload route still extracts twice. The current user-facing response does not expose Step 5C, which is intentional for this review stage.
