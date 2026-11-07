# CiteGuard Step 3 test and performance record

## 中文导读（2026-11-05）

本页记录 Step 3 初期测试与 synthetic performance。性能数字只对应当时机器、输入和代码；不能据此宣称所有真实文件达到相同速度或检测准确率。原始测试日志、限制及日期保持不变。

## 中文关键解释（2026-11-06）

- “Final automated tests” 是该版本执行过的 tests；“Synthetic performance” 使用可控的条目数评估时间，适合看增长趋势，不是所有真实文档的保证。
- “Unexecuted accuracy evaluation” 明确指出没有独立标注的 Ground Truth。即使合成测试全部通过，Reference 标题或边界的真实准确率仍未知；保留原始数字和限制。

**Date:** 31 October 2026 (Asia/Kuala_Lumpur). **Environment:** Windows, Python 3.12.14, pytest 8.4.2, PyMuPDF 1.28.2 and python-docx from the prior Step 0–2 environment. `PYTHONPATH` contained the CiteGuard repository and isolated Step 2 dependencies. `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` and `PYTHONDONTWRITEBYTECODE=1` were set. Commands ran from `C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\CiteGuard`.

The approved Step 0–2 parsing baseline was rerun before implementation: **144 passed in 33.39 s**, exit 0. An initial attempt without the isolated PyMuPDF path failed during collection with `ModuleNotFoundError: pymupdf`; the documented environment path resolved that setup error. No Step 0–2 source was changed.

## Final automated tests

```powershell
$env:PYTHONPATH='C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\CiteGuard;C:\Users\Admin\.codex\.chatgpt-projects\g-p-6ac1a06fc3ac8191881eadffa1a295a8\work\step2_deps'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONDONTWRITEBYTECODE='1'
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/parsing --tb=short
```

**Actual:** 197 passed in 24.29 s, exit 0. This includes all 144 existing Step 0–2 parsing tests plus 53 Step 3 tests. The new tests cover S3-T01–S3-T20, the additional contract cases, cross-object source coverage, JSON round trip, real DOCX/PDF fixture handoff, same-block line reconstruction, and a genuine two-column PDF uncertainty condition. No parsing tests failed or skipped. Full output: `test_results/step3_parsing_tests.txt`.

The same parsing tests were run from an extracted review ZIP with the same dependencies: **197 passed in 24.23 s**, exit 0. This verifies that the archive contains the source, fixtures and tests needed for independent execution. Output: `test_results/step3_package_tests.txt`.

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests --tb=short
```

**Actual:** 288 passed, 2 failed, 1 skipped, 29 subtests passed in 44.16 s, exit 1. Both failures are pre-existing application tests:

- `tests/test_login.py::LoginTests::test_checked_login_cookie_lasts_seven_days_and_survives_restart`
- `tests/test_login.py::LoginTests::test_username_login_stores_only_student_id_and_redirects`

Both expected `/home` HTTP 200 but received 503; the application logged `InterfaceError (errno=2003)` for MySQL. The Step 2 full-suite baseline had the same two failures and one skip (235 passed). The 53 new Step 3 passing tests account for the increase to 288. The Flask app, login, database and frontend were not modified. Full output: `test_results/step3_full_tests.txt`.

## Synthetic performance measurements

Each scenario ran in a fresh Python process using `tests/parsing/benchmark_reference_step3.py SCENARIO`. The fixture was first extracted; timing measured only `build_reference_parsing_result`, including contract validation. The script then repeated Step 3 with `tracemalloc` to measure peak Python allocations. Windows process working set was sampled after extraction and after both Step 3 runs. These are synthetic samples, not real-document accuracy or worst-case memory guarantees.

| Scenario | Format | Blocks | Entries | Uninstrumented Step 3 | Traced Step 3 | Working set before → after | Peak Python allocation during traced run |
|---|---|---:|---:|---:|---:|---:|---:|
| Short | DOCX | 8 | 2 | 0.028 s | 0.101 s | 63.59 → 53.89 MiB | 0.04 MiB |
| Ordinary | DOCX | 141 | 40 | 0.378 s | 2.056 s | 64.97 → 65.35 MiB | 0.13 MiB |
| Longer | DOCX | 501 | 200 | 1.411 s | 10.084 s | 68.79 → 69.64 MiB | 0.26 MiB |
| Ordinary | PDF | 141 | 40 | 0.353 s | 1.876 s | 58.49 → 57.72 MiB | 0.13 MiB |
| Longer | PDF | 501 | 200 | 1.354 s | 9.562 s | 61.38 → 61.44 MiB | 0.25 MiB |

The longer PDF case spans several physical pages. Working set may fall because of normal garbage collection and allocator behavior; it is not a per-module allocation estimate. `tracemalloc` greatly increases timing overhead, so the uninstrumented column is the runtime observation. The complete machine-readable output is `test_results/step3_performance_final.jsonl`. No upload limit was changed.

## Unexecuted accuracy evaluation

No independently annotated APA7/DOCX, APA7/PDF, IEEE/DOCX, IEEE/PDF Ground Truth corpus was available for this Step 3 run. The synthetic fixtures and tests are functional checks only. The final Holdout Set was not used. Proposed targets of section precision and recall ≥95%, entry-level F1 ≥0.90, and complete valid provenance remain **unverified**. No unresolved prediction was removed from a recall denominator because no recall calculation was made.

Remaining technical limitations are described in `reference_detection.md`. The two application failures above remain unresolved and outside Step 3 scope.
