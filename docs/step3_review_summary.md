# CiteGuard Step 3 independent review summary

## 中文导读（2026-11-05）

这是 Step 3 初期 Reference Section Detector 与 Segmenter 的设计和测试总结：先找区域，再分割 APA/IEEE 条目，并保留原文来源。后续修正另见同目录的 follow-up、final 与 locked 记录；本页原数字和结论是历史快照。

## 中文关键解释（2026-11-06）

- 初版 Step 3 分两步：Section Detector 找 References 区域，Segmenter 再切条目。分开做能让 `FOUND`／`AMBIGUOUS` 的区域判断与单条边界的 `CONFIDENT`／`AMBIGUOUS` 独立表达。
- 这页只是初版时点的设计和测试总结。后续的 follow-up、final、locked 文档记录了新的 Unicode、TOC 和组织作者边界修正；阅读初版结果时不能忽略后续审查。

**Status:** Step 3 controlled implementation, pending independent technical review and annotated accuracy evaluation. The approved Problem Statement, Aim, Objectives, Project Scope, system diagrams and report chapters were not changed.

## Implemented

- `citeguard/parsing/reference_section_detector.py`: heading candidates, Table of Contents and appendix exclusion, bibliographic/structural evidence, section boundaries, extraction-quality uncertainty and `ReferenceRegionStatus`.
- `citeguard/parsing/reference_entry_segmenter.py`: separate APA7/IEEE boundary strategies, continuation handling, original IEEE numbers, ambiguous entries, deterministic IDs, Schema 1.0 handoff, and region-to-entry source coverage validation.
- `citeguard/parsing/reference_units.py`: ordered raw-text line spans shared by both modules.
- `tests/parsing/test_reference_step3.py`: 53 Step 3 tests, including actual extractor handoff for both styles and formats, positive/negative provenance, diagnostics and JSON round trips.
- `tests/fixtures/step3/`: nine synthetic DOCX/PDF files and a reproducible generator.
- `tests/parsing/benchmark_reference_step3.py` and `tests/parsing/demo_reference_step3.py`: repeatable performance measurements and sample output.
- `docs/reference_detection.md`, `docs/step3_extraction_demo.md`, `docs/step3_test_results.md`, and this review summary.

**Modified existing files:** none. All accepted Step 0–2 source, tests, dependencies and application files remain unchanged. **New production dependencies:** none; Step 3 uses Python standard library and the approved extraction outputs. Fixture generation uses the existing python-docx and PyMuPDF test environment. Parsing Schema Version 1.0 is preserved; no public model or enum was changed.

## Verification and limits

The final parsing suite passed 197/197 tests. The broader suite had 288 passes, 2 pre-existing `/home` MySQL connection failures and 1 skip. See `step3_test_results.md` and included raw logs. `step3_extraction_demo.md` records one APA and one IEEE result with exact source spans and diagnostics.

The candidate ranking uses documented deterministic heuristic weights; they are not calibrated probabilities. Some malformed, unheaded, multi-column or ambiguous lists remain unresolved. Step 3 does not parse bibliographic fields or make citation consistency findings. The quantitative Ground Truth targets remain unverified. The next development stage must await independent review; this package does not implement it.

PyMuPDF was introduced in Step 2 and remains an existing dependency. Its deployment licence decision remains separate from this Step 3 implementation. PDF character-level geometry remains in the Step 2 sidecar and is not persisted in Schema 1.0 JSON.
