# CiteGuard Step 4 — Targeted Final Corrections

## 中文导读（2026-11-05）

这份修正记录针对 APA narrative 句子误排除、IEEE 方括号数字语境误判，以及 `n.d.-a`/`n.d.-b`。核心是依据正文与书目语境处理不确定性，而非凡是 `Smith (2022)` 或 `[1]` 都认作 citation。原 before/after 数字和旧路径均保留。

## 中文关键解释（2026-11-06）

- 这轮修正把 `Smith (2022). The results...` 之类正文叙述与真正的书目起点分开，避免全行排除造成 false negative；IEEE 的 Section／Figure 附近方括号数字仍需看上下文。
- `n.d.-a`／`n.d.-b` 表达式需保留原文和 SourceSpan。无法可靠区分的候选可留 diagnostic 或 `AMBIGUOUS`，不能为提高计数而确认普通编号；原 before/after 计数只属于当时指定测试。

**Status:** Proposed correction for independent technical review. These detections have not been evaluated against a representative annotated ground truth set; no accuracy percentage is claimed. Approved FYP scope and Parsing Schema 1.0 remain unchanged.

## Scope and source changes

Only `citeguard/parsing/citation_detector.py`, targeted tests and this review note were added or changed for these corrections. `citeguard/document_processing.py`, Step 0–3 algorithms, Flask routes, database code, upload behavior and the legacy-plus-new extraction path were left as they were at the start of this correction. The branch is `V2-Development`; no commit, tag or `main` change was made.

| Review issue | Confirmed cause | Targeted correction |
| --- | --- | --- |
| APA `Smith (2022). The results support the theory.` omitted | `_REFERENCE_LINE` excluded every paragraph shaped `author (year). next text`, including a clear prose continuation. | A clear following prose clause can retain the narrative citation. Lines without that evidence still follow the conservative unheaded-bibliography exclusion. |
| IEEE `Section [1]` and `Figure 2 [1]` confirmed | The context filter did not recognise `Section`, and its figure filter only matched a label immediately before `[` without a figure number. | Section labels are excluded. A number next to a numbered figure/table is retained with SourceSpans as `AMBIGUOUS`, linked to `CITATION_CONTEXT_AMBIGUOUS`; ordinary `Prior work [1]` remains `RECOGNISED`. |
| APA `n.d.-a`/`n.d.-b` omitted without diagnostics | The shared date pattern and `_dates()` accepted only plain `n.d.`; the candidate diagnostic searched only for numeric years. | A single-letter undated suffix is represented as `publication_year=None`, `year_suffix='a'/'b'`, while preserving raw text and SourceSpans. Unsupported variants such as `n.d.-aa` remain diagnostic-only. |

The APA prose test is deliberately narrow. An isolated `author (year). title/sentence` line can be intrinsically ambiguous without a reliable reference section or document-level structure. The detector keeps conservative unheaded-reference suppression when it lacks clear prose evidence. It may therefore omit some valid narrative citations or classify some sentence-form reference titles as prose; this remains an explicit limitation rather than an accuracy claim.

## Actual before-and-after evidence

The new real-DOCX/selectable-PDF adversarial file `tests/parsing/test_citation_step4_final.py` failed **13 tests and passed 4** before the corrections. After the three targeted changes, it passed **17 tests**. The before and after pytest outputs are included in `review_results/adversarial_before.txt` and `adversarial_after.txt`.

Both styles retain original text and end-exclusive source offsets. In the new tests, `Smith (2022)` is a `RECOGNISED` narrative group; `(Smith, n.d.-a)` and `(Smith, n.d.-b)` each keep a source-backed author and suffix; `Section [1]` creates no citation object; `Figure 2 [1]` creates an `AMBIGUOUS` group and occurrence with the literal `[1]` SourceSpan and a linked diagnostic. Existing IEEE list/range tests and ordinary APA citations remain in the full suite.

| Real file and APA7 processing | Before | After | Difference |
| --- | --- | --- | --- |
| `CiteGuard_Chapter_2_V6.docx` | `FOUND`; 29 references, 34 groups, 34 occurrences | `FOUND`; 29 references, 34 groups, 34 occurrences | No group added or removed. |
| `Interim_Report_Ambiguous.pdf` | `AMBIGUOUS`; 0 references, 37 groups, 38 occurrences | `AMBIGUOUS`; 0 references, 37 groups, 38 occurrences | No group added or removed. The heading remains on physical page 73; detected group pages remain 6–56. |

The real-file comparison extracted each file once, built one Step 3 result and ran the previous and corrected detectors on that same result. It validated both Schema 1.0 outputs and compared group text, SourceSpans and detection status. Exact output is in `review_results/real_documents_before_after.txt`. The selected manually transcribed Chapter 2 sample from the first Step 4 review remains in `tests/fixtures/step4/chapter2_manual_sample.json` and its existing integration test.

## Test execution

The commands use the existing CiteGuard virtual environment and the separately installed Step 2 PyMuPDF runtime through `PYTHONPATH`. Exact commands, environment setup and output are included under `review_results/` in the ZIP.

```text
python -m pytest -p no:cacheprovider tests/parsing/test_citation_step4_final.py -q --disable-warnings
python -m pytest -p no:cacheprovider tests/parsing -q --disable-warnings
python -m pytest -p no:cacheprovider tests -q --disable-warnings
```

The corrected targeted suite passed **17 tests in 1.07s**. Replaying the first Step 4 package's parsing suite yielded **295 passed in 27.65s**. The corrected complete parsing suite yielded **312 passed in 28.01s** (the preserved 295 plus 17 new tests). The prior Step 4 full application run yielded **404 passed, 1 skipped and 29 subtests passed in 125.80s**; the corrected full run yielded **421 passed, 1 skipped and 29 subtests passed in 125.87s**. Outputs are in `review_results/baseline_parsing_pytest.txt`, `baseline_full_pytest.txt`, `parsing_pytest.txt` and `full_pytest.txt`. The one skip is the existing optional live-MySQL registration test gated by `RUN_REAL_DB_TESTS=1`.

A separate copy extracted from `CiteGuard_Step4_Review_Final.zip` was tested without a `.env` file, using dummy Google client, redirect and Flask secret values. Its full run yielded **421 passed, 1 skipped and 29 subtests passed in 125.48s**. The source and tests in the final ZIP are identical to that replayed copy; the rebuilt ZIP adds only this report and its actual replay output. See `review_results/package_replay_pytest.txt`.

## Remaining limitations and boundary

- Single-line unheaded bibliography entries and narrative prose can share the same surface syntax. The detector uses conservative evidence and may still require manual review in that context.
- `Figure 2 [1]` is source-backed but semantically ambiguous; it is not a confirmed citation for later matching. Other uncommon figure/section notations may also remain uncertain.
- `n.d.-` support is limited to one letter after the hyphen. Unsupported strings remain unresolved-candidate diagnostics rather than invented year or suffix values.
- The Interim PDF's Step 2 reading-order uncertainty remains unchanged. No citation was emitted from its uncertain reference pages 73–75.
- No Step 5 matching, Crossref verification, textual rule checking, checking report or history feature was implemented.
