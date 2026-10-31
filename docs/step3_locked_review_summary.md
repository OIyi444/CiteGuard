# CiteGuard Step 3 locked APA segmentation review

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
