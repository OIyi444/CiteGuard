# CiteGuard Step 1 targeted follow-up review

## 中文导读（2026-11-05）

这份历史审查记录解释两项 Step 1 修正：普通图片只给 INFO、不妨碍可靠文字继续处理；来源对象使用 slots 降低逐字符 provenance 的内存开销。检测到可能含文字的 drawing 仍可能是 `PARTIAL`。原测试数字与当时限制保留为历史证据，不等于当前完整测试结果。

## 中文关键解释（2026-11-06）

- 本轮决策区分**一般图片**和**可能含文字的对象**：前者不应把可靠正文降成 `PARTIAL`，后者仍要提示潜在漏字。后续 citation checking 只可依据已提取的可信文字，不可凭图片 INFO 推断图片中没有引用。
- 内存测量比较同样长度输入在修改前后的 `OffsetMap`／`SourceSpan` 成本；使用 slots 是具体的数据表示优化，不是修改 Schema。下方数字仅是该轮环境的实测，不应外推为任何文件大小都相同。

**Status:** Updated implementation for independent review, 31 October 2026. No independently annotated Ground Truth result is claimed.

## Review decisions

1. A standard DOCX picture (`w:drawing` with picture graphic data and an image reference) now produces `IMAGE_OMITTED` at `INFO` severity. Reliably extracted body text retains `SUCCESS`; the result and its TextBlocks remain available for later citation checking. The diagnostic makes the image limitation visible. A drawing containing detectable DrawingML or Word text, an unidentified drawing, a text box, object, or linked content remains a warning and can yield `PARTIAL`. Pixel contents are not inspected, so the extractor cannot know whether an image depicts words; OCR remains outside scope.
2. `SourceSpan` and `CharacterOrigin` now use slotted dataclasses. Their field names, constructors, equality, tuple-based `OffsetMap`, source ranges, validation, and JSON shape are unchanged. The 100,000-character test checks provenance and a measured allocation ceiling on the pinned Python 3.12 environment. This is an implementation optimisation within Schema 1.0, not a new data contract.
3. Real-file comparison exposed an additional table bug: storing `id(cell._tc)` allowed Python to reuse IDs for different cells after temporary wrappers were released. A 10×10 synthetic table lost distinct cells before the fix. Retaining the underlying cell objects in the deduplication set preserves 100/100 distinct cells while still suppressing repeated merged-cell content.

## Paired memory measurement

Both versions used the same Python 3.12.14 process, `python-docx==1.2.0`, one DOCX paragraph of repeated ASCII text, and the same `benchmark_docx_memory.py`. Each size/version ran in a fresh process. The script prepared DOCX bytes, collected garbage, measured the process working set, started `tracemalloc`, called `extract_docx` (including Step 0 validation), and retained the result while measuring again. MiB = 1,048,576 bytes. The working-set figures include Python, `python-docx`, and `tracemalloc` overhead, so they are not directly comparable to another reviewer's process-memory method.

| Characters | Version | Initial working set | Final working set | Peak working set | Traced peak |
|---:|---|---:|---:|---:|---:|
| 100,000 | Original Step 1 ZIP | 28.94 MiB | 118.84 MiB | 125.18 MiB | 25.93 MiB |
| 100,000 | Updated repository | 28.86 MiB | 88.82 MiB | 95.59 MiB | 19.82 MiB |
| 300,000 | Original Step 1 ZIP | 29.34 MiB | 283.33 MiB | 287.23 MiB | 77.24 MiB |
| 300,000 | Updated repository | 28.95 MiB | 219.08 MiB | 222.82 MiB | 58.92 MiB |

On this machine, final working set fell by 30.02 MiB at 100,000 characters and 64.25 MiB at 300,000 characters. These are paired implementation measurements, not an extraction-accuracy metric. Memory still grows roughly with analysis-character count because Schema 1.0 materialises an origin and source span for every character. Very long documents may require substantial memory. No existing upload or text limit was reduced; a more compact provenance encoding would require a separately reviewed schema change.

## Verification and limits

- Step 0/1 tests: 108 passed, including all 103 previously passing tests plus five new regression/performance tests.
- Full application tests: 199 passed, 2 failed, 1 skipped. Both failures are the existing `/home` MySQL connection errors documented in `step1_test_results.md`.
- Five available read-only DOCX files: 37/37 selected source-XML text/location checks matched. The external reviewer reported 116/116 main-body paragraph matches in four files; this local procedure did not independently recreate that count. See `step1_pilot_smoke.md`.
- Formal two-APA/two-IEEE annotated pilot and proposed 95% text-recovery, 95% location-correctness, and 100% real-document offset-integrity targets remain unverified.
- No Flask, MySQL, frontend, PDF extraction, OCR, citation detection, or approved FYP requirement was changed.
