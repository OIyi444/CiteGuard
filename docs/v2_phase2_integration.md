# CiteGuard V2 — Phase 2 Backend Integration Review

## 中文导读（2026-11-05）

Phase 2 把 Step 0–3 structured processing 接入受保护 `/upload`，并保留既有用户响应。当前 route 仍先运行 legacy Extraction、再运行 structured pipeline，故会重复处理文件；这是兼容性决定，不代表已经有用户可见 Checking Report。原函数迁移表和历史性能数字保持不变。

## 中文关键解释（2026-11-06）

- **执行流程：**Phase 2 先确认 branch 与备份、PDF runtime／许可，再做最小目录调整；`backend/document_processing.py` 把 Step 0–3 结构化结果接到受保护 `/upload` 内部。页面当时仍回传原有 extraction 响应，所以后端有结构化结果不等于用户已看到 Checking Report。
- **为何保留双路径：**legacy extraction 与 structured pipeline 曾同时运行以验证兼容性，带来重复时间和内存成本；原文第 6 节记录那次测量。没有完成 single-pass migration 前，不能默默删除旧路径或声称成本已消失。
- **审查证据：**按第 4–5 节看测试命令、真实 Chapter 2 29 条与 Interim PDF `AMBIGUOUS` 的来源验证。函数迁移表记录当时结构，后续 Phase 3 的移动需结合相应审查文档阅读。

**Status:** Implemented for independent technical review, not a validated citation-checking result.  
**Date:** 31 October 2026 (Malaysia time)  
**Scope:** Minimal shared utility extraction and Flask-independent Step 0–3 integration. No Step 4, O1–O3 checking, report, history, database, or broad Flask refactor.

## 1. Baseline and decision gates

- The checkout was clean before edits on the actual branch `V2-Development` (capital V and D). `V2-Development`, `main`, and `origin/main` pointed to the existing backup commit `ea6795279605fa6e5a753f3b443043eef9f70fc2`, titled `CiteGuard V2 - before refactoring and integration`. No branch, commit, push, schema, or credential change was made in this phase.
- `requirements-step2.txt` separately pins `PyMuPDF==1.28.2`; `requirements.txt` does not contain PyMuPDF. Step 2 PDF import remains lazy in the new service, so DOCX processing and Flask import do not require the PDF runtime. Local PDF integration was tested with that pinned runtime.
- PyMuPDF's publisher offers AGPL and commercial licensing ([official licensing page](https://pymupdf.io/licensing), [official documentation](https://pymupdf.readthedocs.io/en/latest/about.html)). **Decision:** keep the existing separate PDF dependency for local review only. Production distribution must choose a compliant license/deployment arrangement before PDF integration is shipped. This phase does not assert legal clearance or alter the PDF algorithm.

## 2. Changed structure and function migration

```text
CiteGuard/
├── app.py                                  # two existing form checks reused; upload invokes service
├── document_extraction.py                  # unchanged legacy compatibility path
├── citeguard/
│   ├── document_processing.py              # new Flask-independent Step 0–3 orchestration
│   ├── parsing/                           # all accepted Step 0–3 modules unchanged
│   └── utils/
│       ├── __init__.py
│       └── email.py                        # one reusable existing validation rule
├── tests/
│   ├── test_document_integration.py        # synthetic and real DOCX/PDF service/route checks
│   ├── test_login.py                       # isolate two Home requests from live MySQL
│   └── fixtures/phase2/
│       ├── CiteGuard_Chapter_2_V6.docx
│       └── Interim_Report_Ambiguous.pdf
└── docs/v2_phase2_integration.md
```

| Existing function/responsibility | Original location | Destination/dependencies | Decision |
| --- | --- | --- | --- |
| Email syntax validation in registration | Inline in `app.py:register` | `citeguard/utils/email.py:is_valid_email`; Python standard-library `re` | Moved because the identical general-purpose rule is shared by two account forms. Existing messages and route behavior remain. |
| Email syntax validation in forgot-password/resend | Inline in `app.py:forgot_password` | Same `is_valid_email`; no Flask, SQL, parser, or external dependency | Moved with the registration check. |
| Upload, authentication, CSRF, file limits, SQL | `app.py` and `db.py` | No migration | Remains in its existing owner. |
| Document extraction and citation/reference algorithms | `document_extraction.py`, `citeguard/parsing/*` | No migration | Existing algorithms and Parsing Schema 1.0 are unchanged. |

No empty utility helper module, route module, SQL repository, or citation-specific generic helper was added.

## 3. Actual integration flow

```text
POST /upload
  -> existing session / CSRF / style / multipart and exact 10 MB file checks
  -> existing legacy extract_document(data, filename)
  -> process_document(data, filename, CitationStyle, document_id)
       -> Step 1 DOCX or Step 2 selectable-PDF extraction
       -> Step 0 extraction validation
       -> Step 3 reference section detection and entry segmentation
       -> Step 3 validation; return ParsingResult (Schema 1.0)
  -> log extraction status, reference-region status and entry count
  -> existing extraction-only JSON response, Cache-Control: no-store
```

`process_document` imports neither Flask nor MySQL. The route passes the **actual uploaded bytes** and selected citation style. The returned `ParsingResult` is held only within the request; no O1–O3 result, report, history row, or database write is fabricated. An internal route spy in `tests/test_document_integration.py` verifies the actual bytes, service invocation, validated structured result and unchanged public response. If the Step 0–3 processing path raises after successful legacy extraction, the route logs the exception and retains its established extraction-only response; this compatibility fallback is visible in server logs and does not imply a structured result was produced for that request.

The legacy and new extractors run **twice temporarily**. This is justified only for comparison and preservation of the existing upload response and validation behavior during independent review. Retiring the duplicate path requires a later approved decision after compatibility, performance, and PDF licensing review; it is not presented as the final design.

The real Interim PDF initially returned HTTP 413 at approximately 3 MB because Werkzeug reads multipart data in 64 KiB chunks and may retain incomplete boundaries across chunks, while the existing form-memory threshold was also 64 KiB. Raising that parser threshold to 128 KiB allowed the real PDF to reach extraction. The exact file-byte limit remains 10 MiB, with the original oversize check, multipart overhead allowance, form-part cap, and safety tests intact.

## 4. Test commands and actual results

Tests used `C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe` from the CiteGuard repository, with `PYTHONPATH` including the local `work\step2_deps` directory containing pinned PyMuPDF. Full command output is in the review ZIP.

| Command | Actual result |
| --- | --- |
| `python -m pytest tests/parsing -q --disable-warnings` | **260 passed in 19.80s**; accepted Step 0–3 parsing tests unchanged. |
| `python -m pytest tests/test_document_integration.py -q --disable-warnings` | Initial four tests **4 passed in 14.82s**. A new real-route case then exposed the 3 MB PDF HTTP 413 described above. |
| `python -m pytest tests/test_document_integration.py::test_actual_files_reach_step3_through_protected_upload_route tests/test_upload.py -q --disable-warnings` | **17 passed, 10 subtests passed in 16.92s** after the multipart threshold correction. |
| `python -m pytest tests/test_login.py -q --disable-warnings` | **13 passed in 8.82s** after test-only MySQL isolation. |
| `python -m pytest -p no:cacheprovider tests -q --disable-warnings` | **358 passed, 1 skipped, 29 subtests passed in 63.79s** after all code and test edits. The earlier full run was also green: 358 passed, 1 skipped, 29 subtests passed in 64.41s. |
| Same full-suite command from a freshly extracted review ZIP using dummy environment values and no `.env` | **358 passed, 1 skipped, 29 subtests passed in 64.11s**. All 98 archive manifest files passed SHA-256 verification before this replay. |
| `PYTHONPATH=<repo> python tests/test_db_connection.py` | **Exit 1**: MySQL connection succeeded and reported five tables, including `externalidentity`; this older smoke check expects exactly four tables. No database or credential change was made. |

The earlier Login failures came from `LoginTests.post()` mocking the database only around `/login`; later authenticated `/home` requests performed real MySQL queries. Two test sites now mock the Home lookup as well. Production `/home`, database configuration, and credentials were not changed. A separate live database smoke check remains environmental and is not inferred from these unit tests.

The one skipped test is the existing manual MySQL registration test, guarded by `RUN_REAL_DB_TESTS=1`; it was not enabled for this isolated suite.

## 5. Real-file compatibility and provenance

| File | Actual route response | Structured Step 0–3 result |
| --- | --- | --- |
| `CiteGuard_Chapter_2_V6.docx` (345,081 bytes; SHA-256 `DDA57237EAAAE775DB47F5173732991DC03C2555659F29EB443C052FA7F7A84B`) | HTTP 200, `DOCX`, 30,297 legacy text characters, `page_count=null`; same five JSON keys and extraction-only message | `PARTIAL` extraction, `FOUND` reference region, **29 reference entries**. The real-document test checks each entry's exact original paragraph text, order, one-to-one boundary, source block, paragraph index and raw-text offsets; no merged, split or duplicate entry. |
| `Interim_Report_Ambiguous.pdf` (2,996,823 bytes; SHA-256 `F4BD75D8770792971E775DC9C212B351EF045BFAD62EB0C56DE94513E8F43CFF`) | HTTP 200, `PDF`, 78,902 legacy text characters, 75 pages; same response contract | `PARTIAL` extraction, `AMBIGUOUS` reference region, 0 actionable entries, `READING_ORDER_UNCERTAIN` diagnostic. Physical page 73 contains the actual References heading; Step 2 reading-order uncertainty on pages 73–75 remains unresolved. |

Both fixtures are included in `tests/fixtures/phase2/` for reproducible independent review. They are test inputs, not accuracy ground truth. Quantitative annotation accuracy remains unverified.

## 6. Performance evidence

Each row was measured in a fresh Python process on Windows, using the same real input. `legacy` calls only the old extractor; `service` calls the new Step 0–3 service; `route` posts through Flask and runs both. Values are single-run measurements, not statistically stable benchmarks. OS peak working set includes Python, imports and native libraries; process starting working set is listed to aid interpretation.

| File | Path | Untraced time | Initial / peak working set | Python heap peak with tracemalloc | Traced time |
| --- | --- | ---: | ---: | ---: | ---: |
| Chapter 2 DOCX | legacy | 0.030 s | 63.79 / 74.41 MiB | 1.40 MiB | 0.059 s |
| Chapter 2 DOCX | service | 2.725 s | 64.00 / 80.59 MiB | 5.87 MiB | 15.547 s |
| Chapter 2 DOCX | route, double path | 2.811 s | 63.98 / 85.68 MiB | 7.65 MiB | 17.845 s |
| Interim PDF | legacy | 0.715 s | 66.65 / 77.03 MiB | 8.81 MiB | 4.160 s |
| Interim PDF | service | 8.465 s | 66.36 / 117.35 MiB | 33.34 MiB | 43.957 s |
| Interim PDF | route, double path | 8.719 s | 66.54 / 121.82 MiB | 37.04 MiB | 54.890 s |

On these inputs, the double route added approximately **0.086 s and 5.09 MiB peak working set** to DOCX service-only processing, and **0.254 s and 4.47 MiB** to PDF service-only processing. Fresh-process run variation and profiler overhead prevent treating these deltas as guaranteed costs. Compared with legacy-only extraction, the new Step 0–3 work dominates upload latency, especially for the 75-page PDF. The traced times are visibly inflated by `tracemalloc` and must not be quoted as normal request latency. Raw JSONL measurements and the measuring script are included in the ZIP.

## 7. Remaining limitations and review boundary

- The Step 0–3 result is computed and validated, then discarded after the request; it is not a user-facing checking result. No citation detection, reference field parsing, Crossref verification, O1–O3 findings, reports or history were added.
- A Step 0–3 runtime failure after successful legacy extraction yields an extraction-only response and a logged exception. Review must decide future failure policy before switching to a single path.
- The known Interim PDF remains safely `AMBIGUOUS` because of reading-order uncertainty. No Step 2 or Step 3 algorithm was altered.
- PyMuPDF is a separate local evaluation dependency. Production licensing/deployment remains open as stated in Section 1.
- Single-run performance data does not establish worst-case behavior for 10 MiB files or a concurrent deployment.
- The Login unit tests are now isolated. The separate read-only DB smoke check currently fails because its exact-four-table expectation omits the existing `ExternalIdentity` table; that check was left unchanged for a later database-focused review. It does not indicate that the connection itself failed.
- No approved FYP scope, Aim, Objectives, Parsing Schema 1.0 or Step 0–3 algorithm was changed. Stop here for independent review before any broader route/database refactor.
