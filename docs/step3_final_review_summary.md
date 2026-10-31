# CiteGuard Step 3: final targeted APA segmentation review

**Status:** Proposed Step 3 correction for independent technical review. This is an implementation and regression-test record, not an independently annotated Ground Truth accuracy result. Parsing Schema 1.0, the approved FYP scope, Step 0–2 code and tests, and the Step 3 section detector are unchanged.

## Correction

The APA segmenter now recognises an author/date start with a lowercase surname particle, a Unicode initial, a long author list, a year-letter suffix, `n.d.-a`/`n.d.-b`, or a parenthesised year–month–day date. An organisational or title-first candidate needs an independent source block and a completed preceding entry; it is emitted with `AMBIGUOUS` segmentation status. A plausible title-like continuation after an incomplete entry remains attached and marks the boundary ambiguous. A DOCX paragraph is not a new entry by itself, and a PDF line is not a new entry by itself.

The change preserves the original source text, punctuation, source spans, reference order, and null `parsed_reference`. It does not infer any author, title, or publication-date field.

## Changed files

- Modified: `citeguard/parsing/reference_entry_segmenter.py` and `docs/reference_detection.md`.
- Added: `tests/parsing/test_reference_step3_final.py` (25 DOCX/PDF cases), `review_tools/verify_chapter2.py`, this summary, `docs/step3_final_chapter2_verification.md`, and `docs/step3_final_test_results.md`.
- Preserved: all other parsing source and tests from `CiteGuard_Step3_Review_Updated.zip`, including its 223 passing parsing tests and saved DOCX/PDF fixtures.

No Flask, MySQL, frontend, Step 2, PDF extraction, citation detection, Step 4, or branch/refactor work was done.

## Remaining limitations and integration review item

- Organisation and title-first boundaries remain `AMBIGUOUS`; that is intentional because some continuation lines resemble starts. Other date forms and malformed entries may need manual review. No quantitative accuracy target is claimed.
- The actual 75-page Interim Report PDF no longer triggers `COMPETING_REFERENCE_SECTIONS` and identifies the References heading on physical page 73. Step 2 still marks pages 73–75 `READING_ORDER_UNCERTAIN`; the region therefore remains `AMBIGUOUS` with no emitted entries. Carry this Step 2 reading-order limitation into the upcoming integration review. It was not changed in this correction.

See `step3_final_chapter2_verification.md` for real-document evidence and `step3_final_test_results.md` for executed tests and failures.
