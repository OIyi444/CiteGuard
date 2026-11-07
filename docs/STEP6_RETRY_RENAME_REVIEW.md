# CiteGuard Step 6 Retry and Internal Package Rename — Review Evidence

## 中文导读（2026-11-05）

本页是 Step 6 后续修正的最新历史记录：Crossref 429 的 `Retry-After` 不再被强制压成两秒；若所需等待超过同步预算则返回 `API_UNAVAILABLE`，同轮也不会继续重复请求。内部 package 从 `citeguard/` 改为 `backend/`，但产品与数据库名称没有改。这里的测试数字是 Step 6 完成时的快照，Step 7 结果会另外记录。

## 中文关键解释（2026-11-06）

- **429 修正：**有效 `Retry-After` 秒数或 HTTP date 需要遵守；若超出同步等待预算，本轮返回 `API_UNAVAILABLE` 而不提早重试。同一 verification run 中也避免对已限流 endpoint 反复发送新请求。原 before/after 请求次数和 sleep 记录保持原样。
- **Rename 的范围：**内部 import 从 `citeguard.*` 变成 `backend.*`；Flask endpoint、产品品牌、MySQL 和 Schema 1.0 不因此改名。旧脚本必须更新 import，而历史文件保留旧路径用于追溯。
- **时间线：**原文“Step 7 未开始”是 Step 6 审查当日的状态，不是当前开发现状。现在 Step 7 已有独立 checker；本页当时的 604-test 记录不应改写成今天的结果。

**Status:** Proposed implementation for independent review. This is not a validation of citation-checking accuracy. Branch: `V2-Development`. The existing `main` branch and V2 backup tags were not changed. Step 7 has not started.

## Scope and design

The Crossref 429 bug came from applying a two-second cap even when `Retry-After` requested a longer delay. `_retry_after_seconds()` now accepts nonnegative integer seconds and HTTP dates. `_request()` waits at least its existing backoff, but totals no more than three seconds of retry sleeps and makes no more than three HTTP attempts for one lookup. A required delay beyond the remaining budget returns the existing `API_UNAVAILABLE` status without an early retry. A terminal 429 prevents new uncached Crossref requests for later references in the same `verify_references()` run. Cached responses may still be reused. The first terminal 429 keeps its previous `crossref_unavailable` reason and HTTP status 429; a later unattempted reference has `crossref_rate_limited` reason and HTTP status 429. No Parsing Schema 1.0, matching, consistency, Flask route or database contract was changed.

This direct parser and per-run flag are simpler than a background retry queue, which is outside the synchronous verification function's scope. Parsing and retry selection are constant work per attempt; the existing per-run cache grows with distinct eligible reference lookups. A delay beyond the budget remains unavailable until a later explicitly requested verification run. HTTP-date handling relies on the local system clock.

The internal Python package moved from `citeguard/` to `backend/`. Imports, dynamic module names, tests, scripts, the Inspector and current technical guides were updated. The product name, repository, MySQL names, Flask endpoints and data values remain CiteGuard as before. Historical phase-review notes retain old paths to preserve the record; the Step 5B naming audit is marked as superseded. No compatibility wrapper was added for the old import path. External scripts importing `citeguard.*` must change to `backend.*`.

First-party module docstrings and selected function/algorithm explanations now use simple Chinese with English identifiers. Existing frontend comments were reviewed and already contain Chinese-English explanations. An AST comparison, ignoring docstrings and the authorised import rename, found identical executable structure in 28 first-party Python files outside the intentional Step 6 change.

## Reproduction and tests

Mocked reproduction with `Retry-After: 60`:

```text
before: requests=3, sleeps=[2.0, 2.0], code=unavailable, status=429
after: requests=1, sleeps=[], code=unavailable, status=429
```

The new mocked tests cover long and short second values, very long numeric values, HTTP dates with a fixed clock, missing/invalid headers, total wait budget, and multiple references. The new tests were red against the prior implementation (6 failed, 34 passed in the first targeted run). They and all prior tests passed after correction.

| Gate | Actual result |
| --- | --- |
| Original full baseline | 594 passed, 1 skipped, 29 subtests passed |
| Step 6 correction, before rename | 603 passed, 1 skipped, 29 subtests passed |
| Final full suite in the actual renamed repository | 604 passed, 1 skipped, 29 subtests passed |
| Final targeted Crossref tests | 41 passed |
| Candidate import/Inspector/route selection | 54 passed |

The full command was `python -m pytest -q -p no:cacheprovider --basetemp=<workspace temp path>` from the project root using the project virtual environment and the existing `step2_deps` test dependency path. Exact captured outputs are in `review_evidence/`. The single skip is the opt-in live MySQL registration test (`RUN_REAL_DB_TESTS=1`); no real database or live Crossref accuracy test was run.

Additional smoke checks in the actual repository: `backend` parsing, processing, matching, consistency, Crossref and Flask imports succeeded; `python -m flask --app app run --debug` started and was stopped with Ctrl+C; `/` redirected a guest to `/login` and a session-bearing user to `/home`; Inspector `--matches` worked. The real Chapter 2 DOCX still returned 29 references, 34 groups and 34 occurrences. The Interim PDF remained `PARTIAL` with an `AMBIGUOUS` reference region, 37 groups and 38 occurrences.

## Compatibility and limits

- The worktree had substantial pre-existing uncommitted Step 4–6 work. A 177-file source checkpoint was made before edits, and the rename application checked those files for intervening changes. No commit or tag was made.
- The current `example 01.pdf` fixture has a longer extracted body than `example 01.docx` (3,781 versus 2,256 raw characters). The existing regression test expects 18 PDF occurrences and eight DOCX occurrences; both counts were preserved. These fixture-specific counts do not establish general detection accuracy.
- The README still contains older development text; the requested exact PowerShell startup commands were added in the new named section. The old import name is intentionally unsupported after the rename.
- Step 7 textual rule checking, OCR, reports and database changes remain outside this update.

## Step 7 handoff (planning only)

After independent approval, Step 7 can consume the existing source-backed `ParsingResult` and relevant matching evidence to check only the approved APA 7th Edition and IEEE textual rules under O3. Its design should keep uncertain extraction and parsing evidence unresolved rather than claiming a formatting error. No Step 7 module, status, user-facing output or rule implementation was added here.

## Files

The implementation changes are `backend/crossref_verification.py` and `tests/test_crossref_verification_step6.py`; the package rename moves all former `citeguard/` modules into `backend/` and updates imports across application, Inspector, development scripts and tests. Documentation changes include the root `README.md`, `docs/BACKEND_DEVELOPER_GUIDE.md`, current extraction/reference guides, and this review file. `review_evidence/applied_files.txt` lists every staged file applied to the actual repository.
