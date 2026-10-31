# CiteGuard Step 3 final correction: executed tests

**Status:** Actual test record, not Ground Truth accuracy validation. Windows PowerShell, Python 3.12.14, with the existing CiteGuard virtual environment and prepared Step 2 dependencies. The commands were run from the CiteGuard checkout unless stated otherwise.

```powershell
$env:PYTHONPATH='C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\CiteGuard;C:\Users\Admin\.codex\.chatgpt-projects\g-p-6ac1a06fc3ac8191881eadffa1a295a8\work\step2_deps'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONDONTWRITEBYTECODE='1'
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/parsing/test_reference_step3_final.py --tb=short
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/parsing --tb=short
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests --tb=short
```

| Run | Actual result | Raw output |
| --- | --- | --- |
| New regressions before implementation | 21 failed, 4 passed | `test_results/step3_final_red_tests.txt` |
| New regressions after implementation | 25 passed | `test_results/step3_final_targeted_tests.txt` |
| Full Step 0–3 parsing suite | **248 passed in 18.86s** | `test_results/step3_final_parsing_tests.txt` |
| Broader application suite | **339 passed, 2 failed, 1 skipped, 29 subtests passed in 34.29s** | `test_results/step3_final_full_tests.txt` |

The two broader-suite failures are the same existing Login tests from the prior Step 3 package: `test_checked_login_cookie_lasts_seven_days_and_survives_restart` and `test_username_login_stores_only_student_id_and_redirects`. Both expected `/home` HTTP 200 but received 503 because MySQL raised `InterfaceError (errno=2003)`. The Flask application and database were not changed.

The real Chapter 2 verification was run as:

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' review_tools/verify_chapter2.py 'sources/CiteGuard_Chapter_2_V6.docx' 'output/CiteGuard_Chapter_2_V6.docx'
```

It passed all 29 individual text and provenance comparisons for each of the two copies. See `test_results/step3_final_chapter2_verification.json` and `docs/step3_final_chapter2_verification.md`.

The Interim Report PDF was checked with `tests/parsing/spot_check_real_interim_step3.py`. Its output is `test_results/step3_final_real_pdf_spot_check.json`: 75 pages, `PARTIAL` extraction, References heading on physical page 73, `AMBIGUOUS` reference region, zero entries, and no `COMPETING_REFERENCE_SECTIONS`. Pages 73–75 still carry `READING_ORDER_UNCERTAIN`. This safe behavior is retained for the upcoming integration review.

The extracted ZIP's parsing rerun is recorded in `test_results/step3_final_package_tests.txt`. Quantitative Ground Truth targets remain unverified.
