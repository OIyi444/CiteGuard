# CiteGuard Step 6 — Crossref Metadata Verification Review

## 中文导读（2026-11-05）

Step 6 使用独立 `CrossrefVerificationResult` 核对符合条件的期刊 Reference；DOI 或搜索结果不是绝对真相，`NOT_FOUND`/`API_UNAVAILABLE` 也不是确认错误。本页记录初版实现、依赖与许可评估；随后针对 `Retry-After` 的修正和 package rename 另见 `STEP6_RETRY_RENAME_REVIEW.md`。旧路径与历史测试数字不改。

## 中文关键解释（2026-11-06）

- **调用门槛：**Crossref 不在普通 Parsing 或 Inspector 中自动运行；明确启用后，只有可信边界且有足够期刊 metadata 的 Reference 才尝试 DOI lookup 或有限 search。`NOT_FOUND`、`API_UNAVAILABLE` 不等于文献错误。
- **怎样比较：**即使 DOI 命中，仍要比较标题、作者、年份、期刊等可用字段；无 DOI 的 search 不能把排名第一直接当真。多个可能 DOI 用 `AMBIGUOUS`，字段冲突用 `POSSIBLE_MISMATCH`；返回对象与本地 SourceSpans 保持分开。
- **历史状态：**本页初版的速率／依赖和测试数字保留原样；后来 `Retry-After` 修正、`backend/` rename 见另一个 Step 6 review。Crossref 是外部 metadata 证据，不承担 APA/IEEE 文本规则检查。

**Status:** Proposed internal implementation for independent review. Crossref metadata comparison is not a measured accuracy result, a textual rule checker, or a user-facing Checking Report. The approved FYP scope and Parsing Schema 1.0 remain unchanged.

## Source changes

- `citeguard/crossref_verification.py` adds a separate `CrossrefVerificationResult` with one `ReferenceVerification` per reference and source-backed `FieldComparison`s.
- `tools/inspect_document.py` adds explicit `--verify-crossref` opt-in. Ordinary inspection remains offline and `--json` still exports Schema 1.0 only. `tools/README.md` gives PowerShell usage.
- `app.py` retains endpoint `home` at `/` and redirects guests to `/login`, session holders to `/home`; the existing protected Home handler checks stale sessions.
- `requirements.txt` now includes the existing Step 2 PyMuPDF pin and the new `requests` HTTP dependency. `docs/BACKEND_DEVELOPER_GUIDE.md` describes the actual Step 6 path.
- New tests cover Crossref outcomes, real APA and IEEE DOCX/PDF parsing with mocked HTTP, CLI opt-in, and root navigation. The Phase 1 smoke-test assertion is replaced.

## Design decisions

The verifier accepts a validated `ParsingResult` and returns a separate immutable result. A supported journal article with a confident entry boundary is eligible. A non-journal type is ineligible; unresolved type or missing search fields yields insufficient evidence. This preserves source uncertainty without changing Step 0–5C.

DOI lookup normalises an extracted DOI, requests one Crossref work, and compares the returned DOI, article title, first personal-author surname or organisational name, publication year, journal title and available volume/issue/page metadata. DOI resolution alone cannot yield `CONSISTENT`. A DOI-less search needs title, author, year and journal; it sends only those terms, limits results to three and requires title and journal agreement plus at least one author/year agreement to consider a candidate. Multiple distinct plausible DOIs remain `AMBIGUOUS`. A unique candidate with a conflict is only `POSSIBLE_MISMATCH`. Search ranking score is ignored. `NOT_FOUND`, `INSUFFICIENT_EVIDENCE` and `API_UNAVAILABLE` are not bibliographic errors.

The simplest alternative was to use the first Crossref search result or treat a DOI response as confirmed. Both would hide contradictory or missing metadata. The selected rules compare the existing structured fields with no new parsing logic. Per-entry comparison is O(F) for F supported fields; each search inspects at most three returned records. An in-memory per-run request cache avoids repeated identical requests and stores no document across runs.

`requests` supplies explicit 3.05-second connection and 8-second read timeouts. Transient timeouts, 429 and 5xx responses get at most two retries with bounded backoff; 404 is `NOT_FOUND`. Responses are shape-checked and raw exception text is never put into results. Public-pool pacing is conservative: 0.2 seconds between distinct DOI lookups and one second between distinct searches, following [Crossref's July 2026 rate-limit guidance](https://community.crossref.org/t/refining-rest-api-limits-for-improved-stability-and-reliability/16137). `CROSSREF_CONTACT_EMAIL` can identify the caller to the [polite pool](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication). Only DOI or bounded bibliographic terms leave the machine; the document body is not sent.

## Test and environment evidence

The pre-edit full baseline was **557 passed, 1 skipped, 29 subtests passed in 253.21 seconds**. New mocked tests were initially red because the Crossref module did not exist. First implementation tests passed, then additional evidence and rate-limit cases were added. The final counts and exact commands are in `evidence/commands_and_results.md` and the accompanying test logs.

The submitted source passed **83 targeted tests with 5 subtests** and **594 full-suite tests with 29 subtests**. One optional live MySQL test was skipped. The first organisational-author regression incorrectly assumed a confident Step 3 boundary; the corrected test keeps the real ambiguous-boundary skip and verifies author comparison separately under a trusted boundary. Its failed and corrected outputs are included as `org_test.txt` and `org_fixed.txt`.

The extracted ZIP also passed the 83-test focused suite after test-only OAuth environment placeholders were supplied. A first extracted run without `.env` failed collection because the existing Flask app requires `GOOGLE_CLIENT_ID` on import; this is recorded in `zip_replay.txt` and is not a Step 6 algorithm failure. The package intentionally excludes real credentials.

The existing 20 Step 0–5C `citeguard/*.py` source files in the prior reviewed package were byte-for-byte identical after this change; the new Crossref module is separate. The single skipped test is the optional live MySQL test gated by `RUN_REAL_DB_TESTS=1`. No live Crossref call was used for deterministic test results.

## Dependency and licensing assessment

The main runtime requirements previously included legacy PDF extraction dependencies but omitted PyMuPDF, although the structured PDF path uses it. `requirements.txt` now pins `PyMuPDF==1.28.2`, matching `requirements-step2.txt`, and declares `requests==2.34.2`. `pip check` in the current environment reported no broken installed requirements. The current test environment has requests 2.34.2 and PyMuPDF 2.1 installed; the new main requirements pin has **not** been exercised in a clean installation. This version difference needs an installation check before deployment.

[PyMuPDF's official documentation](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) states that PyMuPDF/MuPDF are offered under AGPL or commercial terms. The deployment licensing choice remains unresolved and needs project-owner review; this package makes no legal-compliance claim.

## Remaining limits

- Crossref records may be missing, delayed or inconsistent. A matching record does not prove absolute reference correctness; comparisons use only the first parsed author, and unusual title/journal variants can remain unresolved or show a possible mismatch.
- A real organisational APA reference in the new regression fixture has an `AMBIGUOUS` Step 3 entry boundary. Step 6 correctly skips its request as `INSUFFICIENT_EVIDENCE`; a separate trusted-boundary test verifies full organisational-name comparison without changing Step 3.
- The search checks only the first three Crossref results, so a valid record outside that set can be reported as `NOT_FOUND`; this status is not a reference error.
- Requests are cached only within one verification call. There is no background verification or permanent storage.
- The current Flask upload response is unchanged and does not run Crossref verification. No report UI, History record, O3 textual rule check or live API accuracy assessment was added.
