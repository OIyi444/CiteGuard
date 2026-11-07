# CiteGuard Step 3 locked correction: actual test results

## 中文导读（2026-11-05）

这里保留最后一次 Step 3 targeted correction 的命令与真实测试输出。查看失败/通过数时，要区分新回归、完整 Parsing 和应用测试；这些是当时版本证据，不应替代当前运行结果。被测试的规则仍由 `backend/parsing/reference_entry_segmenter.py` 承担。

## 中文关键解释（2026-11-06）

- 此页保留 Step 3 最后一轮定向修正的原始命令与执行结果。重点不是单独的通过总数，而是 DOCX/PDF 正反例是否都防止组织作者被错误合并。
- 现行 Step 3 模块仍是 `backend/parsing/reference_entry_segmenter.py`。历史测试结果应与新一轮全套回归并列阅读，不应覆盖或换算成总体准确率。

**Status:** Executed implementation tests, not annotated Ground Truth accuracy. Windows PowerShell and Python 3.12.14 in the existing CiteGuard environment. `PYTHONPATH` contained the CiteGuard checkout and the prepared Step 2 dependencies; pytest plugin autoload and bytecode writing were disabled.

From the CiteGuard checkout:

```powershell
$env:PYTHONPATH='C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\CiteGuard;C:\Users\Admin\.codex\.chatgpt-projects\g-p-6ac1a06fc3ac8191881eadffa1a295a8\work\step2_deps'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONDONTWRITEBYTECODE='1'
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/parsing/test_reference_step3_locked.py --tb=short
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/parsing --tb=short
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests --tb=short
```

| Run | Actual result | Raw record |
| --- | --- | --- |
| New regressions before the correction | 8 failed, 2 passed | `test_results/step3_locked_red_tests.txt` |
| Final new regressions | **12 passed in 0.80s** | `test_results/step3_locked_targeted_tests.txt` |
| Complete Step 0–3 parsing suite | **260 passed in 26.61s** | `test_results/step3_locked_parsing_tests.txt` |
| Parsing tests from an independent ZIP extraction | **260 passed in 25.50s** | `test_results/step3_locked_package_tests.txt` |
| Broader application suite | **351 passed, 2 failed, 1 skipped, 29 subtests passed in 47.75s** | `test_results/step3_locked_full_tests.txt` |

The two broader-suite failures are the same existing Login tests as in the earlier Step 3 packages: `test_checked_login_cookie_lasts_seven_days_and_survives_restart` and `test_username_login_stores_only_student_id_and_redirects`. Both expected `/home` HTTP 200 but received 503 because MySQL raised `InterfaceError (errno=2003)`. The Flask application and database were not changed.

Real-document verification used the included `review_tools/verify_chapter2.py` on `sources/CiteGuard_Chapter_2_V6.docx` and `output/CiteGuard_Chapter_2_V6.docx`. Both runs checked 29/29 entry boundaries, exact text, order and source offsets. Each produced 24 `CONFIDENT` and 5 `AMBIGUOUS` entries, unchanged from the prior package. The original files' hashes and all 58 per-entry checks are recorded in `test_results/step3_locked_chapter2_verification.json`.

The final ZIP was rebuilt only to add that extracted-copy test record and this updated document; the source, tests and fixtures used in the extracted-copy run did not change. No independently annotated Ground Truth accuracy result is claimed.
