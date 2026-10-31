# CiteGuard Step 1 test record

**Run environment:** Windows; Python 3.12.14; `python-docx==1.2.0` from the existing CiteGuard virtual environment. `pytest==8.4.2` was available through a separate workspace test-tools directory; Step 1 adds no runtime dependency. The repository's `requirements.txt` and `requirements-dev.txt` were not changed.

Both commands below ran from `C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\CiteGuard`. Before each command, `PYTHONPATH` included that repository and the separate pytest test-tools directory, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, and `PYTHONDONTWRITEBYTECODE=1`.

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/parsing
```

**Actual updated result:** 108 passed in 16.06 s; exit code 0. This comprises 65 existing Step 0 tests and 43 Step 1 tests. The Step 1 tests cover all mandatory S1-T01–S1-T20 scenarios, image diagnostics, large-table traversal, and a 100,000-character memory/provenance regression. No Step 0 test failed.

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider --tb=short tests
```

**Actual updated result:** 199 passed, 2 failed, 1 skipped in 31.90 s; exit code 1. The two failures are:

- `tests/test_login.py::LoginTests::test_checked_login_cookie_lasts_seven_days_and_survives_restart`
- `tests/test_login.py::LoginTests::test_username_login_stores_only_student_id_and_redirects`

Both expect `/home` HTTP 200 but receive 503 because the existing Home route logs `InterfaceError (errno=2003)` while connecting to MySQL. These exact two tests also failed in the original pre-Step-1 full-suite baseline: 156 passed, 2 failed, 1 skipped. The immediately preceding Step 1 review had 194 passed, 2 failed, 1 skipped; the five new passing tests account for the increase to 199. No Flask, database, or login code was changed.

The full raw command outputs and paired memory benchmark are included in the updated review ZIP under `test_results/`. The standalone synthetic fixture remains reproducible, with SHA-256 `85DDC6080F4041FC254D42E3AF48C178A709CC9EA51D149CA4741C99D91E193B` from the prior generation check.

**Unexecuted:** Formal independently annotated two-APA/two-IEEE DOCX pilot and quantitative acceptance metrics. The available real files were used only for the limited source-XML spot check documented separately. No final holdout set was used.
