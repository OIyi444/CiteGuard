# CiteGuard V1 — Upload UI and Crossref Report Cleanup

**Status:** Targeted V1 UI change for independent review. Existing O1–O3 algorithms, Crossref requests, stored Report JSON and MySQL schema are unchanged.

## Home upload / 上传区

`templates/home_placeholder.html` previously had only a dynamic hint. `static/js/home.js` hides that hint when a file is selected or an error occurs, so it could not serve as permanent guidance. The new `upload-helper` text, **“Select a file and citation style.”**, is a separate element under the upload title. `showUploadMessage()` still controls the format/selected-file hint and the error below the Citation Style/Check row; it never changes the permanent helper. `aria-describedby` links the file input to both guidance and errors.

The earlier small UI correction also moved the error element below the controls. A server-side Citation Style Mismatch uses this error element; selecting a different style clears it. `static/css/home.css` keeps the original small blue helper text and gives long errors room to wrap. Home and History share `.record-actions` with a 14 px gap; the table retains horizontal scrolling and has enough minimum width for both original-size buttons.

## Checking Report / 检查报告

The backend still stores every Crossref verification result and the original `checking-report-1.0` findings. `static/js/report.js` hides only these standalone verification limitations in the student-facing list and details:

- `CROSSREF_NOT_FOUND`
- `CROSSREF_API_UNAVAILABLE` (including timeout, rate limit or request budget reasons)
- `CROSSREF_INSUFFICIENT_EVIDENCE` (including insufficient metadata or unresolved source type)
- `CROSSREF_REFERENCE_UNCERTAIN`
- `CROSSREF_AMBIGUOUS`

These statuses say verification was incomplete or inconclusive; they do not establish a bibliographic error. `CROSSREF_POSSIBLE_MISMATCH` stays visible when field comparisons support a possible difference. Missing, uncited, duplicate, uncertain citation–reference match, numbering conflict and APA/IEEE textual-rule findings stay visible independently of Crossref availability.

The Report calculates its displayed total and O1/O2/O3 card issue counts from the same **visible findings** array used to build rows. The stored `report.summary` and `report.verification` are not rewritten. The O2 successful-verification line still counts only `CONSISTENT` results, not attempted requests or HTTP 200 alone. Immediate and reopened Saved Reports use the same renderer; older reports with the known issue types follow the same presentation rule. When every finding is hidden, the detail panel states that there is no finding to review rather than showing an unrelated Crossref message.

## Verification / 验证

The new targeted frontend tests were observed failing before the implementation and passing afterwards. The final checks, run from the CiteGuard root with the existing project Python environment, were:

| Command | Actual result |
| --- | --- |
| `node --test tests/frontend/*.cjs` | 26 passed, 0 failed |
| `python -m pytest -q -p no:cacheprovider --tb=short tests/test_v1_ui_routes.py tests/test_upload.py tests/test_history_step10.py tests/test_history_delete_v1.py tests/test_citation_style_validation_v1.py` | 72 passed (14.72 s) |
| `python -m pytest -q -p no:cacheprovider --tb=short` | 786 passed, 1 skipped (178.38 s) |

The full test run used the existing optional Chapter 2 PDF path and the test-only Google environment values; the skipped test was not claimed as executed. Full command output is included in the ZIP review logs. The frontend tests verify DOM content and state, but do not measure browser layout.

Browser screenshot verification remains **unexecuted**: the available computer-use session stopped because it could not establish the current Windows browser URL. Automated DOM tests and source inspection do not prove the final visual layout; Home, History and Report should receive a real-browser visual check in independent review. No screenshot is presented as an after-fix result.
