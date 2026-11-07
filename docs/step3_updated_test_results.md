# CiteGuard Step 3 follow-up: executed tests

## 中文导读（2026-11-05）

本页是 Step 3 四项 follow-up 修正的测试记录，包含真实 PDF 的保守观察。`AMBIGUOUS` 可表示 Reading Order 仍不可靠，不能为了得到更多 `FOUND` 而改写输出。这里的数字是那次运行，不是今天的最终回归数。

## 中文关键解释（2026-11-06）

- 本页记录四项 follow-up 的命令、结果和真实 PDF spot check。TOC 与孤立 `Reference` 文本不应变成新的 section heading；编号 `Conclusion` 应终止 References 区域。
- 如果 PDF 在 References 页存在 Reading Order 不确定，保留 `AMBIGUOUS` 比错误地确认条目更安全。旧测试数字仅说明这一轮的回归，不能代替当前版本完整测试。

**Status:** Test execution record for the targeted correction. These are implementation test results, not annotated Ground Truth accuracy measurements.

## Environment and commands

Windows PowerShell; Python 3.12.14 from the existing CiteGuard development environment. `PYTHONPATH` included the CiteGuard checkout and the already prepared Step 2 dependency directory. Pytest plugin autoload and bytecode creation were disabled.

From the CiteGuard checkout:

```powershell
$env:PYTHONPATH='C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\CiteGuard;C:\Users\Admin\.codex\.chatgpt-projects\g-p-6ac1a06fc3ac8191881eadffa1a295a8\work\step2_deps'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONDONTWRITEBYTECODE='1'
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/parsing --tb=short
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests --tb=short
```

## Results

| Run | Actual result | Raw record |
| --- | --- | --- |
| Original Step 0–3 parsing baseline, before corrections | 197 passed | Original review package |
| New targeted review tests alone, after corrections | 26 passed | Run output recorded during development |
| Full Step 0–3 parsing suite, after corrections | **223 passed in 28.23s** | `test_results/step3_updated_parsing_tests.txt` |
| Broader application `tests` suite | **314 passed, 2 failed, 1 skipped, 29 subtests passed in 45.47s** | `test_results/step3_updated_full_tests.txt` |
| Parsing tests from a fresh extraction of the review ZIP | **223 passed in 26.16s** | `test_results/step3_updated_package_tests.txt` |

The two broader-suite failures are the existing `LoginTests.test_checked_login_cookie_lasts_seven_days_and_survives_restart` and `LoginTests.test_username_login_stores_only_student_id_and_redirects`. Both expected `/home` HTTP 200 and received 503 while the MySQL connection raised `InterfaceError (errno=2003)`. They were also present before this Step 3 correction. The Flask application and database were not changed.

The extracted-copy test used only the review ZIP and the existing dependency environment. The final ZIP was then rebuilt to include this raw test record and the updated documentation; the tested parsing source, tests and fixtures were unchanged.

## Real PDF spot check

The read-only script `tests/parsing/spot_check_real_interim_step3.py` was run against `Te Chong Yi(SCSJ2400992) FYP Interim report.pdf` (SHA-256 `f4bd75d8770792971e775dc9c212b351ef045bfad62eb0c56de94513e8f43cff`). The PDF itself is not distributed in the package. Command:

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' tests/parsing/spot_check_real_interim_step3.py 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Te Chong Yi(SCSJ2400992) FYP Interim report.pdf'
```

Actual output is in `test_results/step3_updated_real_pdf_spot_check.json`: 75 pages, `PARTIAL` extraction, 2314 text blocks, heading on physical page 73, `AMBIGUOUS` region, zero entries, and `REFERENCE_REGION_EXTRACTION_UNCERTAIN`. Pages 73–75 carry `READING_ORDER_UNCERTAIN`. No `COMPETING_REFERENCE_SECTIONS` diagnostic remains.

## Interpretation

The 26 new tests cover Unicode/long/wrapped APA starts, true and false heading candidates, numbered section endings, short contents regions, saved DOCX/PDF fixtures, source provenance, and deterministic serialization. Passing tests verify those examples and previous regression behavior; they do not establish document-level precision or recall. Ground Truth targets remain unverified.
