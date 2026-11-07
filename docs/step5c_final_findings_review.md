# Step 5C Final Finding Semantics — Review Evidence

## 中文导读（2026-11-05）

这里记录用户计数语义的修正：同一缺失 IEEE 编号出现多次时，合成一项 issue，同时保留全部 citation IDs 与 `SourceSpan`；有多个可能匹配的 reference 不再被重复标记为潜在 uncited。原 before/after 测试数字保持不变。

## 中文关键解释（2026-11-06）

- 原政策把每次重复的 `[1]` 都作为独立 Missing issue，造成问题数膨胀；修正后按同一缺失 key 聚合 finding，但不丢 Citation IDs 或 SourceSpans。报告层以后应把“问题数”和“影响位置数”分开显示。
- `AMBIGUOUS` Match 的可能 Reference candidates 已由 uncertain-link finding 表示，不再额外生成潜在 Uncited 提醒。真正无候选、且覆盖可靠的 Reference 仍可被检查；原 before/after 与测试记录保持不变。

**Branch:** `V2-Development`  
**Scope:** Internal Step 5C finding semantics, regression tests, and backend documentation. Parsing Schema 1.0, Step 0–5B executable code, Flask routes, and MySQL schema were not changed by this correction. This is not a validated accuracy result or a user-facing Checking Report.

## Changes and decisions

| Issue | Before | After |
| --- | --- | --- |
| `example 03.docx` repeated IEEE missing citations | 8 `MISSING_REFERENCE` findings for 8 occurrences of four numbers | 4 confirmed findings, one each for `[1]`–`[4]`; all 8 citation IDs and source spans remain attached |
| `example 03.pdf` | 22 missing findings for 22 occurrences of four numbers | 4 findings with all 22 occurrence IDs and spans |
| `example 09.docx` ambiguous APA candidates | 4 uncertain-link findings, 4 redundant potential-uncited findings, 2 confirmed duplicate findings | 4 uncertain-link findings and 2 duplicate findings; all candidate reference IDs and spans remain in the uncertain findings |
| `example 09.pdf` | 10 uncertain-link findings, 4 redundant potential-uncited findings, 2 duplicate findings | 10 uncertain-link findings and 2 duplicate findings |

### Missing-citation aggregation

`_missing_key()` in `citeguard/citation_reference_consistency.py` groups a **confirmed** unmatched IEEE occurrence by its reference number or an APA occurrence by its parsed authors and citation date, including a year suffix. If the key is incomplete, it uses the occurrence ID, so unrelated citations are not merged. `check_consistency()` keeps the first finding ID and appends later citation IDs and original spans. The `ParsingResult` and `MatchingResult` are untouched. The future report can count findings as distinct issues and show every citation occurrence as an affected location.

This is a small dictionary lookup per occurrence, O(C) time and O(C) worst-case storage for C citations. A report-only grouping would preserve the old internal contract but force every caller to implement the same issue-count rule; grouping here keeps the internal meaning consistent. It is deliberately exact and may leave differently parsed forms of one real citation as separate findings for review.

### Ambiguous candidates and uncited references

`check_consistency()` records references in `AMBIGUOUS` or `UNRESOLVED` matching decisions as possible links. Those references already appear with their source evidence in `CITATION_REFERENCE_UNCERTAIN` findings, so they do not receive a second potential-uncited finding. `DIRECT` and `PROBABLE` remain linked; references with no reliable or possible link are still evaluated for uncited findings. No uncertain match is converted to a confirmed match. Building the possible-link set is O(number of candidates). Duplicate checking remains the existing O(R²) pair comparison for R references.

An alternative would be to suppress only candidates of `AMBIGUOUS` decisions. Including `UNRESOLVED` candidates keeps the same rule for uncertain reference boundaries and possible year conflicts, where the matcher intentionally retains source-backed candidates.

## Regression evidence

Baseline before this correction: `546 passed, 1 skipped, 29 subtests passed` in 209.27 seconds. The new tests were run before the Step 5C change and exposed the expected semantic failures. After the change and documentation:

| Test command | Result |
| --- | --- |
| `python -m pytest -q -p no:cacheprovider --basetemp=<fresh-workspace-dir> tests/parsing/test_consistency_step5c.py tests/test_inspection_tool.py` | 40 passed in 38.65 seconds |
| `python -m pytest -q -p no:cacheprovider --basetemp=<fresh-workspace-dir>` | 557 passed, 1 skipped, 29 subtests passed in 209.14 seconds |

Commands used the project `.venv` Python and the existing local PDF dependency sidecar through `PYTHONPATH`. The optional live MySQL test in `tests/test_registration.py` was skipped because `RUN_REAL_DB_TESTS=1` was not set. Actual command output is in the package `evidence/` directory. The full suite covers the existing authentication/upload tests, the 29-entry Chapter 2 DOCX, the ambiguous Interim PDF, PDF overlap cases, and the Step 5B/5C tests. Separate real-file probes for examples 03 and 09 are also included.

## Documentation and code quality

The code change is confined to `citeguard/citation_reference_consistency.py`; regression cases were added to `tests/parsing/test_consistency_step5c.py` and `tests/test_inspection_tool.py`. English docstrings/comments were added or corrected in `app.py`, `document_extraction.py`, `citeguard/document_processing.py`, `citeguard/citation_reference_consistency.py`, `citeguard/citation_reference_matching.py`, `citeguard/parsing/{citation_detector,docx_extractor,locations,models,offsets,pdf_extractor,reference_entry_segmenter,reference_metadata_parser,reference_section_detector,validation}.py`, and `tools/inspect_document.py`. `docs/BACKEND_DEVELOPER_GUIDE.md`, `docs/step5c_consistency.md`, and `tools/README.md` explain the actual pipeline and finding contract.

All 16 modified Python modules imported successfully. AST comparison after removing docstrings confirmed that the documentation edits did not change executable Python syntax relative to the checkpoint (or to the fixed Step 5C source). No wrapper classes, helpers, new dependency, route refactor, or database change was introduced.

## Remaining limitations

- Exact grouping depends on parsed citation keys. Incomplete or differently parsed keys remain separate to avoid unsupported merges.
- An uncertain candidate is a possible relationship, not proof that it is cited. The matching candidate and duplicate findings remain visible for manual review.
- PDF reading-order uncertainty and `PARTIAL` extraction remain conservative; citations inside images are outside scope.
- No independently annotated corpus has established detection or checking accuracy. The live MySQL test was not run.
