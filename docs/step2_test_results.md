# CiteGuard Step 2 test and performance record

## 中文导读（2026-11-05）

本页保留 Step 2 测试命令、性能测量与当时的 MySQL 失败。Synthetic benchmark 可比较相同环境下的处理成本，但不能当成真实学术文档的 Ground Truth accuracy。现在的 PDF runtime 与 `requirements.txt` 状态应以现行文件为准。

## 中文关键解释（2026-11-06）

- 先看执行命令与测试集合，再看 pass/fail 与 synthetic benchmark 的输入规模。内存和时间数字只有在相同类型输入、机器及依赖版本下才适合比较；它们不是 Citation 检出率。
- 这份历史记录中的 MySQL 或其他环境失败应与 PDF Reading Order 逻辑分开；原始输出保留不改。当前全套回归结果另附在本次审查证据中。

**Environment:** Windows, Python 3.12.14; PyMuPDF 1.28.2 installed in an isolated workspace directory; ReportLab 4.4.9 for synthetic PDFs; pytest 8.4.2 from separate test tooling. The app's existing runtime dependency file was not changed. `PYTHONPATH` included the CiteGuard repository, the isolated Step 2 dependencies, and pytest tooling; `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` and `PYTHONDONTWRITEBYTECODE=1` were set. Commands ran from `C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\CiteGuard`.

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider tests/parsing
```

**Actual:** 144 passed in 16.55 seconds; exit code 0. This includes 65 Step 0 tests, 43 Step 1 tests, and 36 Step 2 tests. All 28 mandatory S2-T01–S2-T28 cases are represented, along with additional invalid-input, fixture, resource, and unreadable-page checks. There were no parsing-test failures or skips.

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider --tb=short tests
```

**Actual:** 235 passed, 2 failed, 1 skipped in 32.60 seconds; exit code 1. The failures are `tests/test_login.py::LoginTests::test_checked_login_cookie_lasts_seven_days_and_survives_restart` and `tests/test_login.py::LoginTests::test_username_login_stores_only_student_id_and_redirects`. Both expect `/home` HTTP 200 but receive 503; the existing route logs `InterfaceError (errno=2003)` for MySQL. The pre-Step-2 full suite had the same two failures and one skip, with 199 passing. The 36 new passing Step 2 tests account for the increase to 235. No Flask, MySQL, login, or frontend code was changed.

## Fresh-process synthetic performance measurements

Each command ran in a new Python process using `tests/parsing/benchmark_pdf_extraction.py SCENARIO`. The script generated a PDF in memory, recorded the Windows process working set, timed `extract_pdf_with_geometry` including Step 0 validation, retained its result and geometry, and measured final/peak working set. MiB = 1,048,576 bytes. These are functional performance samples, not real-document accuracy or a stress-limit proof.

| Scenario | PDF bytes | Pages | TextBlocks | Raw characters | Status | Extraction time | Initial / final / peak working set |
|---|---:|---:|---:|---:|---|---:|---:|
| Small single column | 2,508 | 1 | 10 | 281 | SUCCESS | 0.012 s | 61.09 / 61.68 / 61.68 MiB |
| Ordinary multi-page | 63,072 | 20 | 300 | 8,685 | SUCCESS | 0.239 s | 60.80 / 63.75 / 63.75 MiB |
| Many spans | 11,992 | 10 | 200 | 15,000 | SUCCESS | 0.349 s | 59.17 / 65.48 / 65.48 MiB |
| Two-column complex layout | 40,400 | 5 | 200 | 5,755 | PARTIAL | 0.158 s | 60.84 / 64.16 / 64.16 MiB |

The complete commands and outputs are in the review ZIP under `test_results/`. The synthetic `sample_ordered.pdf` fixture was regenerated twice with identical SHA-256 `4E1CAD23D8EBACCF0989D89516370350B57F8F3381CBF7B2DDC735FD555C7685`.

**Unexecuted:** A formal independently annotated two-APA/two-IEEE selectable-text PDF pilot, the final Holdout Test Set, and quantitative 95%/95%/100% accuracy assessment. Available project PDFs were used only for the limited cross-library spot check in `step2_pilot_smoke.md`.
