# CiteGuard Step 4 — In-text Citation Detection Review

## 中文导读（2026-11-05）

Citation Detection 把整体表达式建成 `CitationGroup`，再为每个被引作品或 IEEE 编号建立 `CitationOccurrence`；两者数量可能不同。该历史 review 记录当时真实文件观察及跨 block 的保守策略。现行 detector 在 `backend/parsing/citation_detector.py`，旧路径保留作为历史。

## 中文关键解释（2026-11-06）

- `CitationGroup` 保存整个表达式，`CitationOccurrence` 保存其中每一篇作品或每个 IEEE number，因此两者数量可以不同。例如一组 `[1, 2]` 可对应两个 occurrence，但只有一个 group 和一个源表达式。
- APA detector 分辨 parenthetical 与 narrative；IEEE detector 处理方括号编号、组合与有限范围。它依赖 Step 3 的 References 边界，避免把参考书目本身当正文 Citation；对多栏或重叠的不可靠 block 保留诊断。真实文件数字是当时 Pipeline 观察，不是独立准确率。

**Status:** Proposed implementation draft for independent technical review. Detection counts and the selected manual sample below are observations, not validated accuracy results. Parsing Schema 1.0, the approved FYP scope and Step 0–3 algorithms remain unchanged.

## Scope and data flow

`citeguard/document_processing.py` extracts one DOCX or selectable-text PDF, validates extraction, builds the Step 3 reference region and entries, then calls `detect_citations()` on the same `ParsingResult`. The service remains independent of Flask and MySQL. The protected `/upload` route invokes the service as before and keeps its extraction-only JSON response. It does not publish checking findings or create report/history records.

Step 4 populates the existing `ParsingResult.citation_groups` and `citation_occurrences` tuples. Each `CitationGroup` preserves the complete original expression, style, type, occurrence IDs, detection status and `SourceSpan`s. Each `CitationOccurrence` preserves its sourced substring, author expression and parsed author tokens or IEEE number, year/suffix, optional locator, subtype and parent group ID. It uses `CitationDetectionStatus.RECOGNISED` only for supported patterns. Unsupported candidate syntax is recorded as `CITATION_CANDIDATE_UNRESOLVED` diagnostics without inventing actionable citation objects. Schema validation and JSON round trips are exercised by the tests.

## Detection policy

- **APA 7:** Parenthetical single- and multi-source author/year citations, narrative citations, two authors, `et al.`, year suffixes, multiple years with one author, organisational authors, Unicode/particle/apostrophe/hyphen names, `n.d.`, and recognisable page/paragraph locators. Original punctuation and line breaks are retained. A malformed candidate is not silently repaired.
- **IEEE:** Individual brackets, comma-separated numbers in one bracket, adjacent bracketed numbers and small ascending ranges. A range expands only when its endpoints are positive, ascending and at most 19 numbers apart. Expanded occurrences share the source span of the literal range. Reversed or excessive ranges remain diagnostic-only. Leading list labels, attached array indices, common figure/table labels and mathematical contexts are conservatively excluded.
- **Provenance:** Matching occurs on original `TextBlock.raw_text`; offsets are end-exclusive offsets into that text. DOCX run splits are already combined by Step 1. Adjacent PDF blocks may be joined only on the same page, with an unfinished citation delimiter, acceptable vertical/alignment geometry and no uncertain quality flags. The cross-block `LogicalTextWindow` contains explicit synthetic whitespace and character origins. Group and occurrence SourceSpans use the original source block IDs and raw offsets. No cross-page reconstruction is attempted.
- **Reference exclusion:** For `FOUND`, detection stops at the Step 3 reference heading or first reference-content block. For `AMBIGUOUS`, it stops at an identifiable heading or a heading with adjacent bibliographic evidence and records `CITATION_REGION_UNCERTAIN`. Blocks that resemble standalone unheaded reference entries are excluded conservatively. For `CONFIRMED_ABSENT`, all reliable main text is eligible. `PARTIAL` extraction adds a diagnostic while still allowing citations from reliable text; blocks flagged for uncertain reading order, overlap, Unicode or unsupported inline content are skipped. `FAILED` extraction has no citation objects.

## Actual real-document observations

| Document | Extraction / reference region | Reference entries | CitationGroups / CitationOccurrences | Observation |
| --- | --- | ---: | ---: | --- |
| `CiteGuard_Chapter_2_V6.docx` | `PARTIAL` / `FOUND` | 29 | 34 / 34 | All detected groups precede the reference heading. The partial status comes from omitted image/header-footer content. |
| `Interim_Report_Ambiguous.pdf` | `PARTIAL` / `AMBIGUOUS` | 0 | 37 / 38 | The identified heading is on physical page 73. Detected groups are on physical pages 6–56; no group was emitted from the uncertain pages 73–75 or their reference content. These 37 groups have not been independently annotated. |

The manually transcribed Chapter 2 sample in `tests/fixtures/step4/chapter2_manual_sample.json` covers 11 selected original DOCX paragraphs: 14 citation expressions and five headings with no citations. The test checks the exact expression list and original paragraph location for each selected paragraph. This is a deliberately selected spot check, not a representative labelled corpus; no precision, recall or other accuracy percentage is claimed. `review_results/real_document_demo.txt` records examples with their actual SourceSpan block IDs and offsets, including `(Efron & Ravid, 2026)` at `tb000003:332–353`.

## Change inventory

| File | Change |
| --- | --- |
| `citeguard/parsing/citation_detector.py` | New deterministic APA/IEEE detector and conservative source/window policy. |
| `citeguard/document_processing.py` | Calls the detector after Step 3 on the same extraction result. |
| `tests/parsing/test_citation_step4.py` | Positive, negative, adversarial, provenance, serialization and real extraction-path tests. |
| `tests/test_citation_integration.py` | Service, protected upload and Chapter 2 manual-sample integration tests. |
| `tests/fixtures/step4/chapter2_manual_sample.json` | Selected manually transcribed real-document sample. |

No Flask route, account/database code, Step 0–3 algorithm, Parsing Schema 1.0 model, dependency pin or legacy extraction path was modified.

## Test commands and results

Commands were run in the CiteGuard checkout with the existing virtual environment and `PYTHONPATH` pointing at the separately installed Step 2 PyMuPDF runtime. The exact command/output records are in `review_results/` in the ZIP.

```text
python -m pytest -p no:cacheprovider tests/parsing --ignore=tests/parsing/test_citation_step4.py -q --disable-warnings
python -m pytest -p no:cacheprovider tests/parsing/test_citation_step4.py -q --disable-warnings
python -m pytest -p no:cacheprovider tests/test_citation_integration.py -q --disable-warnings
python -m pytest -p no:cacheprovider tests -q --disable-warnings
```

The existing Step 0–3 suite passed **260 tests in 25.88s**. The Step 4 standalone suite passed **35 tests in 2.18s**. The service/route/real-document integration suite passed **5 tests in 31.29s**, including the real Interim PDF exclusion assertion. The final full application run passed **404 tests, with 1 skipped and 29 subtests passed in 125.80s**. Exact output is in `review_results/step0_3_pytest.txt`, `step4_pytest.txt`, `integration_pytest.txt` and `full_pytest.txt`. The one existing application skip is the optional live-MySQL registration test gated by `RUN_REAL_DB_TESTS=1`.

The extracted review ZIP was also tested as a separate copy without a `.env` file. Its first run used dummy Google client values but omitted `GOOGLE_REDIRECT_URI`; five existing Google-auth tests failed with `KeyError: 'GOOGLE_REDIRECT_URI'` (**399 passed, 5 failed, 1 skipped**). That failure is retained in `review_results/package_replay_first_attempt.txt`. With a dummy local redirect URI supplied, the same extracted source passed **404 tests, 1 skipped and 29 subtests passed in 124.89s**; see `review_results/package_replay_pytest.txt`. No authentication source was changed. `review_results/structured_examples.txt` shows actual APA and IEEE group/occurrence objects with SourceSpans.

## Remaining limitations

- No independently annotated full-document ground truth is available, so neither the Chapter 2 count nor the Interim PDF count is an accuracy metric. Unrecognised variants and ambiguous author/title context can still produce false negatives or false positives.
- The conservative IEEE context rules cannot conclusively distinguish every bracketed number from a citation. Large, reversed or unclear ranges are not expanded.
- An unheaded or genuinely ambiguous reference list may not be fully separable from main text. The detector excludes reference-looking lines, but this may also suppress a valid narrative citation at the beginning of a sentence.
- The cross-block PDF reconstruction requires close, aligned source geometry. It can omit a legitimate citation with unusual layout; reading-order-uncertain blocks are skipped.
- A confidently identified References heading acts as a main-text cutoff. Citation-like text after that heading, including appendices, is outside this Step 4 pass.
- The Phase 2 legacy-plus-new extraction path and PyMuPDF deployment/licensing decision remain unchanged. No Step 5 matching, Crossref, rule checking, checking report or history implementation is included.
