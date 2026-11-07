> Historical review record: this recommendation predates the approved internal package rename to `backend/`. See `BACKEND_DEVELOPER_GUIDE.md` for current imports.

# CiteGuard Step 5B — Package and Folder Naming Audit

## 中文导读（2026-11-05）

这是**改名前**的只读架构审查，当时建议保持 `citeguard/`，不能删除或改写成今日决定。之后已另行批准并测试内部 package 改为 `backend/`；今天写 Python import 应用 `backend.*`。本页仍可用来理解当初评估过的兼容性风险。

## 中文关键解释（2026-11-06）

- 这是**改名前**的风险评估，分析当时 `citeguard/` 各模块职责、绝对／相对 import、测试配置和 circular import 风险。它建议先保持名称，是那次审查的真实结论，不能事后改写。
- 后来用户另行授权把内部 package 改为 `backend/`，当前代码与测试已使用新 import。阅读此页时把“Recommendation”理解成历史建议，而不是今日实施命令；产品名称和数据库名称一直没有跟着 package 改。

**Status:** read-only architecture audit and recommendation. No package rename was performed.

## Current responsibilities

| Path | Responsibility |
|---|---|
| Outer `CiteGuard/` | Repository root: Flask entry point, dependencies, templates, static assets, tests and documentation. |
| Inner `citeguard/` | Named Python application package. `document_processing.py` is the Flask-independent Step 0–5A service; `parsing/` contains Schema 1.0 contracts, extraction, reference and citation algorithms; `web/` contains Flask account/OAuth/reset route groups; `utils/` contains the shared email validator. |
| `tools/` | Developer-only command-line inspection, separate from reusable application utilities. |

The outer project folder and lower-case import package follow a normal repository/package distinction. The name `citeguard` identifies the product more clearly than a generic `backend` package.

## Affected imports, tests and configuration if renamed

The current checkout has 68 explicit `from citeguard` / `import citeguard` Python import lines, plus dynamic import strings. A rename would require coordinated updates to:

- Application and routes: `app.py`, `citeguard/web/accounts.py`, `citeguard/web/password_reset.py`, and the new `tools/inspect_document.py`.
- Root integration tests: `tests/test_citation_integration.py`, `tests/test_document_integration.py`, `tests/test_inspection_tool.py`, `tests/test_phase3_refactoring.py`, and `tests/test_password_reset.py`. Phase 3 tests use literal `import_module("citeguard...")` strings.
- Parsing tests and developer scripts: `tests/parsing/test_adversarial_validation.py`, `test_citation_reference_matching_step5b.py`, `test_citation_step4.py`, `test_citation_step4_final.py`, `test_containment.py`, `test_contract.py`, `test_docx_extractor.py`, `test_docx_performance.py`, `test_pdf_extractor.py`, `test_reference_metadata_step5a.py`, `test_reference_metadata_step5a_final.py`, `test_reference_step3.py`, `test_reference_step3_final.py`, `test_reference_step3_locked.py`, `test_reference_step3_review.py`, plus `benchmark_docx_memory.py`, `benchmark_pdf_extraction.py`, `benchmark_reference_step3.py`, `demo_reference_step3.py`, and `spot_check_real_interim_step3.py`.
- Documentation with import examples: `docs/docx_extraction.md`, `docs/pdf_extraction.md`, `docs/reference_detection.md`, and `tools/README.md`.

The checked `requirements*.txt`, `.vscode/` files and `.gitignore` do not require a package-name change. `README.md` uses `citeguard` for MySQL names, which are unrelated to the Python package and must not be renamed by a code-package migration. Internal `parsing/` imports are mostly relative and would remain valid if that whole subpackage moved together, but all external import paths and literal strings still need review.

## Compatibility and circular-import risks

The present dependency direction is `app.py → document_processing/parsing` and `app.py → web → utils`. The processing service has no Flask or MySQL dependency. Renaming the package during matching would add broad import churn and risk breaking Flask route imports, test discovery, command-line entry points and any external code importing `citeguard.*`. An old-name compatibility shim could itself create circular imports if old and new packages import one another during Flask initialization.

## Recommendation

Keep the inner package named `citeguard`. Place Step 5B matching in `citeguard/citation_reference_matching.py`, because it consumes parsed data but is neither a Flask route nor a generic utility. Keep the inspection CLI under `tools/`. This preserves the current names and dependency direction with no migration risk. A package-wide rename is not justified by the current layout, so no migration is proposed for this phase. Reconsider only if a future approved architecture change supplies a concrete benefit and a separate migration/test plan.
