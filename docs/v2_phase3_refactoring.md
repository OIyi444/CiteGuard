# CiteGuard V2 — Phase 3 Targeted Refactoring Review

## 中文导读（2026-11-05）

Phase 3 将 `app.py` 中的账号、Google 与密码重设处理移入 Web 模块，保留原 Flask endpoint 名称和请求行为。文件里的 `citeguard/web/` 是当时路径；今天为 `backend/web/`。原映射和当时测试结果不修改，以便追溯 refactoring 的理由。

## 中文关键解释（2026-11-06）

- **拆分原则：**Phase 3 从大 `app.py` 移走相互关联的账户／Google／密码重设处理，但保留 Flask route、endpoint、Session、CSRF、上传限制和响应契约。`backend/web/` 承担 Web 相关职责，`backend/utils/` 只放真正通用的 email helper。
- **怎么核对兼容：**第 2 节 old-to-new 表说明每个函数的新位置；第 3 节分阶段运行测试，尤其关注 endpoint 名称、OAuth、登录和 transaction 行为。移动函数不等于实现新功能。
- **历史边界：**该阶段保留 legacy 与 structured 双提取，未进入 Step 4。原文提到的旧 package 路径要按当前 `backend/` 对照，但不能删除原始迁移记录或改写当时测试数。

**Status:** Implemented for independent review on `V2-Development`; no Step 4 or new user-facing capability.  
**Date:** 31 October 2026 (Malaysia time).  
**Baseline:** The checkout already contained the reviewed, uncommitted Phase 2 changes. Those changes were preserved; no commit, tag, push, main-branch edit, database migration or credential edit was made.

## 1. Purpose and structure

The existing `app.py` contained registration, local login, Google authentication/linking, password reset, Home, upload and Flask setup in 976 lines. This phase leaves Flask route decorators and same-named entry functions in `app.py`, and relocates the route bodies into three focused modules. The staged app is now approximately 250 lines. Explicit arguments pass the current database connector, OAuth client and mail functions at request time, so existing test patches and transaction behavior continue to work.

```text
CiteGuard/
├── app.py                         Flask setup; unchanged /upload; same route decorators/endpoints
├── citeguard/
│   ├── document_processing.py     unchanged Flask/MySQL-independent Step 0–3 service
│   ├── parsing/                   unchanged accepted Step 0–3 algorithms and Schema 1.0
│   ├── utils/email.py             unchanged general-purpose email syntax rule
│   └── web/
│       ├── accounts.py            registration, local login, Home, logout
│       ├── google_auth.py         Google sign-in, account creation/linking
│       └── password_reset.py      reset request, resend, SMTP delivery, token update
└── tests/test_phase3_refactoring.py
```

Blueprint conversion was deferred because it would change Flask endpoint names without extra compatibility machinery. A new repository/database abstraction was also deferred: existing transaction boundaries are cohesive with these flows and their relocation did not require query rewriting. `citeguard/utils/` contains no route, SQL or citation algorithm.

## 2. Old-to-new function mapping

All old `app.py` function names remain callable as thin compatibility entries. The URL decorators stay on their original Flask endpoint names.

| Former `app.py` function | New implementation | Preserved dependency/contract |
| --- | --- | --- |
| `register` | `citeguard/web/accounts.py:handle_register` | `app.get_connection` is passed on every request; same form validation, insert, commit, rollback, status and redirect. |
| `login` | `accounts.py:handle_login` | Same local hash verification, session ID and optional remembered cookie. |
| `student_home` | `accounts.py:handle_home` | Same authenticated DB lookup, upload CSRF creation and template. |
| `logout` | `accounts.py:handle_logout` | Same POST-only session clear and redirect. |
| `google_username`, `google_username_candidate` | `google_auth.py` same names | Existing `app.py` imports remain callable. |
| `google_sign_in`, `google_pending` | `google_auth.py` same names | Same session/link-pending rules; `app.py` compatibility entries remain callable. |
| `google_login` | `google_auth.py:handle_google_login` | Current `app.oauth` passed on request. |
| `google_callback` | `google_auth.py:handle_google_callback` | Current `app.oauth` and patched `app.get_connection` passed; same account and identity transaction. |
| `google_link` | `google_auth.py:handle_google_link` | Current `app.get_connection` passed; same password/CSRF checks and identity insert. |
| `reset_delivery_config` | `password_reset.py` same name | Same fixed-origin and SMTP validation; `app.py` compatibility function retained. |
| `send_reset_email` | `password_reset.py` same name | Same SMTP calls; `app.send_reset_email` remains patchable. |
| `reset_request_allowed` | `password_reset.py` same name | Same process-local rate-limit state, aliased as `app._reset_request_times` for existing tests. |
| `forgot_password` | `password_reset.py:handle_forgot_password` | Both `/forgot-password` and `/forgot-password/resend` keep endpoint names, one-time CSRF and mail-before-commit order. |
| `forgot_status_page`, `forgot_sent`, `forgot_resent` | `password_reset.py` same names | Same status page, cache header and redirects. |
| `reset_page` | `password_reset.py` same name | Same referrer/cache headers and template. |
| `reset_password` | `password_reset.py:handle_reset_password` | Same token validation, password/used-token update in one transaction and rollback. |

The route bodies were copied mechanically. `review_results/moved_body_verification.txt` records a source comparison of all **20** migrated function bodies against the frozen Phase 2 `app.py`; only `app.logger` was rebound to the equivalent request app's `current_app.logger`. Existing constants are exposed through `app.py` aliases. The former `app.smtplib` import stays available for existing mail tests to patch the same Python module object.

## 3. Compatibility and test evidence

The exact baseline URL/endpoint/method list was captured before any Phase 3 edit. The final live map matched all **15** entries exactly, including `forgot_resend`, Google callbacks, `/upload` and the static endpoint. The `upload_document` function body was compared byte-for-byte with the Phase 2 baseline and is identical. `citeguard/document_processing.py`, `document_extraction.py`, `citeguard/parsing/*` and Parsing Schema 1.0 were not edited. The legacy-plus-new extraction path remains in place.

Tests were executed from the actual checkout with `C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe`. `PYTHONPATH` included the existing local Step 2 PyMuPDF dependency directory. The full suite command after each major slice was:

```text
python -m pytest -p no:cacheprovider tests -q --disable-warnings
```

| Stage | Actual result |
| --- | --- |
| Pre-refactor Phase 2 baseline | **358 passed, 1 skipped, 29 subtests passed in 78.65s**. |
| Account route group | **360 passed, 1 skipped, 29 subtests passed in 93.21s**. |
| Google route group | **361 passed, 1 skipped, 29 subtests passed in 93.24s**. |
| Password-reset route group | **363 passed, 1 skipped, 29 subtests passed in 96.98s**. |
| After import cleanup and new transaction-order test, targeted Phase 3/password/Google/real-document integration tests | **57 passed, 5 subtests passed in 52.92s**. |
| Final full suite | **364 passed, 1 skipped, 29 subtests passed in 75.29s**. |
| Final isolated parsing suite | **260 passed in 25.14s**. |
| Final real-file integration and upload-security suite: `python -m pytest -p no:cacheprovider tests/test_document_integration.py tests/test_upload.py -q --disable-warnings` | **21 passed, 10 subtests passed in 40.33s**. |
| Same final full-suite command from a newly extracted review ZIP, with dummy environment values and no `.env` | **364 passed, 1 skipped, 29 subtests passed in 81.11s**. The pre-replay ZIP manifest's 108 files all passed SHA-256 verification. |

New tests in `tests/test_phase3_refactoring.py` pin the complete route map, module imports, request-time dependency forwarding, mail compatibility and the reset-token insert → SMTP acceptance → commit ordering. The existing registration, Google and password-reset suites continue to test commit, rollback, CSRF, token consumption, account linking and session behavior through the real Flask routes. The one skipped test is the existing manual live-MySQL registration test gated by `RUN_REAL_DB_TESTS=1`.

## 4. Remaining limitations and review boundary

- The Phase 2 double extraction remains intentionally unchanged. No single-pass migration or new checking result was introduced.
- The Interim Report PDF still has the previously documented Step 2 reading-order uncertainty and safely returns `AMBIGUOUS`; no parsing algorithm was changed.
- PyMuPDF remains a separately pinned local PDF dependency. The Phase 2 production licensing/deployment decision remains open.
- The older read-only database smoke script expects exactly four tables while the observed schema has five including `ExternalIdentity`; this Phase 3 refactor does not change that script or the database.
- `app.py` still owns Flask initialization and the protected upload route. This phase stops before broader route/database refactoring or Step 4.
