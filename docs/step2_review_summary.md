# CiteGuard Step 2 implementation summary

**Status:** Step 2 selectable-text PDF extractor ready for independent technical review. Parsing Schema 1.0 fields and JSON form are unchanged. The accepted Step 0/1 infrastructure and approved FYP Aim, Objectives, Problem Statement, and Scope were not changed.

## Files created

| File | Purpose |
|---|---|
| `citeguard/parsing/pdf_extractor.py` | PDF input validation, page/line/span/character extraction, deterministic reading-order policy, diagnostics, `DocumentExtractionResult`, and separate geometry sidecar. |
| `tests/parsing/test_pdf_extractor.py` | 36 Step 2 automated tests covering S2-T01–S2-T28 and additional regressions. |
| `tests/parsing/benchmark_pdf_extraction.py` | Repeatable fresh-process performance measurements. |
| `tests/fixtures/pdf/generate_fixtures.py`, `sample_ordered.pdf` | Reproducible synthetic demonstration PDF. |
| `requirements-step2.txt`, `requirements-step2-dev.txt` | Pinned standalone evaluation and test dependencies. |
| `docs/pdf_extraction.md` | API, source geometry, reading order, limitations, and licence review. |
| `docs/step2_extraction_demo.md` | Representative TextBlock and sub-block bounding-box output. |
| `docs/step2_pilot_smoke.md` | Four-file real-PDF cross-library spot-check record. |
| `docs/step2_test_results.md` | Exact test commands, counts, failures, and performance measurements. |
| `docs/step2_review_summary.md` | This implementation summary. |

No existing Python source, DOCX behavior, app runtime dependency file, Flask route, database, frontend, FYP report chapter, or system diagram was modified. No OCR, citation detection, reference detection, matching, Crossref request, or checking-report feature was implemented.

## Results and compatibility

The new module returns a Step 0-valid `DocumentExtractionResult` and, when requested, a separate compact character-geometry index. The result serializes and reconstructs under Schema 1.0. Exact character boxes require the sidecar; it must be retained separately because Schema 1.0 stores only line-level TextBlock boxes. No schema extension was made.

Step 0/1/2 tests: **144 passed**. Broader app tests: **235 passed, 2 failed, 1 skipped**; both failures are the unchanged `/home` MySQL connection issue. Four available real PDFs had **18/18 selected cross-library text and geometry spot checks**, but no full independent annotation. Performance results for four synthetic layouts are in `step2_test_results.md`.

## Open limitations and risks

PyMuPDF 1.28.2 has AGPLv3/commercial dual licensing. Final CiteGuard web deployment requires an explicit licence/compliance decision; this technical review does not settle it. The reading-order heuristic flags columns and overlap but cannot prove correct order for every complex PDF. Image-only PDFs remain unsupported; image-containing pages can hide text in pixels. Unusual encodings or missing geometry are diagnosed when detectable. The separate geometry sidecar is not included in the existing JSON contract, so callers must retain it or re-extract before making precise coordinate claims. Long PDFs can still consume substantial memory because Schema 1.0 requires character-level origins. The proposed 95% text recovery, 95% source-location correctness, and 100% accepted-offset-integrity targets remain unverified pending independently annotated documents. Step 3 has not begun.
