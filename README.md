# CiteGuard V1 — Development Guide（开发说明）

CiteGuard is a web application for students to review academic citations and reference lists. / CiteGuard 帮助学生检查学术文内引用与参考文献；它不是 plagiarism detector。It accepts DOCX and selectable-text PDF files, with one user-selected style per check: APA 7th Edition or IEEE. / 每次检查由用户选择一种引用格式。

## Implemented Checking（已实现的检查）

- **O1 — Citation–Reference Consistency:** Finds supported missing references, uncited entries and possible duplicates. Uncertain extraction or matching remains reviewable, not a confirmed error. / 检查缺失、未引用和重复条目，并保留不确定状态。
- **O2 — Matching and Verification:** Matches citations to entries directly or with limited progressive matching; compares eligible journal references with Crossref metadata when the web check enables it. A missing Crossref record or network failure does not prove a reference is wrong. / 直接或渐进匹配引用；符合条件的期刊文献可调用 Crossref 核对。
- **O3 — Textual Rules:** Applies a selected, source-backed subset of APA 7th Edition and IEEE citation and journal-reference text rules. It does not check every rule or visual formatting. / 只检查已有证据支持的部分文字规则。

The protected Home **Check** action calls `/check`, displays a report and attempts to save it in MySQL. When saving fails, the response still contains the current report but marks it unsaved. History lists, filters, reopens and can delete only the signed-in student's saved records. Profile supports Username and profile-picture editing; Email remains read-only. Registration, local/Google sign-in and password reset use the existing account flows. The legacy `/upload` endpoint retains its extraction-only JSON response. / 网页检查、保存、History 与 Profile 是不同流程；旧 `/upload` 只返回文字提取结果。

## Processing in Brief（处理流程）

`POST /check` validates Session, CSRF token, selected style and file size before reading the upload. `backend/checking_pipeline.py:check_document()` then runs `process_document()`: DOCX/PDF text extraction, source validation, reference-region detection and segmentation, reference metadata parsing, then citation detection. It checks for a clear citation-style mismatch before direct/progressive matching, O1 consistency findings and O3 textual rules. The web route enables eligible Crossref comparison, and the report builder combines the results without re-running extraction. Finally the route tries to save the report and its CheckingRecord in one MySQL transaction. / 这是实际调用顺序；Crossref 失败不会把本地检查自动改成成功或错误。

## Project Folder Structure（项目目录）

```text
CiteGuard/
├── app.py                    # Flask routes、/upload 与 /check
├── db.py                     # MySQL connection
├── document_extraction.py    # 现有上传响应使用的 Extraction
├── backend/
│   ├── document_processing.py
│   ├── parsing/              # Schema 1.0、DOCX/PDF、Reference/Citation Parsing
│   ├── web/                  # Accounts、Google、password reset、avatar validation
│   │   └── profile_assets.py # 头像校验和私有文件储存
│   ├── utils/                # 共用 email 检查
│   ├── citation_reference_matching.py
│   ├── citation_reference_consistency.py
│   ├── checking_pipeline.py
│   ├── checking_report.py
│   ├── report_store.py        # MySQL Report transaction 与 owner 查询
│   ├── textual_rule_checking.py
│   └── crossref_verification.py
├── tools/inspect_document.py
├── tests/                    # 自动测试与 fixtures
├── docs/                     # 开发指南和历史审查记录
├── templates/                # Home、Report、Profile、History 和账号页面
├── static/css/home.css        # Home、Report 与账号页面样式
├── static/js/home.js          # /check 上传及响应处理
├── static/js/report.js        # 即时／保存报告共用的安全渲染
├── static/js/saved_report.js  # History 重开报告
├── static/js/navigation.js    # 共用 Logout 对话框
├── static/js/profile.js       # Profile 图片预览与 Username 取消编辑
├── static/js/history_filters.js # History style/date filters
└── requirements.txt
```

Python imports use `backend.*`; the product and database remain named CiteGuard. Start with the [Backend Developer Guide](docs/BACKEND_DEVELOPER_GUIDE.md) for current code behaviour and the [Documentation Index](docs/DOCUMENTATION_INDEX.md) for historical stage notes. The [Step 10 MySQL History Guide](docs/step10_mysql_history.md) records the original persistence design; [V1 Profile](docs/V1_PROFILE_USERNAME_AVATAR.md) records Username and avatar updates. The [V1 Crossref/PDF review](docs/V1_CROSSREF_PDF_REFERENCE_REPORT_REVIEW.md) supersedes the older [performance/matching review](docs/V1_PERFORMANCE_MATCHING_CROSSREF_REVIEW.md) for those specific fixes. [Known Issues](docs/KNOWN_ISSUES.md) retains Step 11 historical findings, and [Future Enhancements](docs/FUTURE_ENHANCEMENTS.md) describes proposals outside the current implementation.

## Installation and Configuration（安装与配置）

Run commands from the directory containing `app.py`. Python 3.10 or newer is required by the type annotations used in the source. Create a virtual environment if you do not already have one; `requirements.txt` lists runtime packages and `requirements-dev.txt` includes pytest. / 从项目根目录运行；没有虚拟环境时可先建立一个。

```powershell
py -3 -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt -r requirements-dev.txt
```

On this student's Windows computer, an existing virtual environment is kept in the parent `Codings` directory instead:

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pip install -r requirements.txt -r requirements-dev.txt
```

The absolute path is machine-specific. Copy [`.env.example`](.env.example) to a local `.env` and set private values there. `SECRET_KEY` is needed for secure Flask sessions; `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` and `DB_PASSWORD` configure MySQL (`db.py` requires `DB_USER=citeguard_app`). Google sign-in uses `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_REDIRECT_URI`; password reset uses the `SMTP_*` settings and `RESET_BASE_URL`. `CROSSREF_CONTACT_EMAIL` identifies Crossref requests. / 不要把密码、OAuth secret 或真实 `.env` 放进 Git。The repository does not contain a database schema or migration script; provision the existing `StudentAccount`, `ExternalIdentity`, `PasswordResetToken`, `CheckingRecord` and `CheckingReport` tables from the approved project database design before exercising database-backed features. Do not improvise a new migration from this README. PyMuPDF licensing still needs review before deployment.

## Running CiteGuard Locally (Windows PowerShell)

Run the preferred commands below from the CiteGuard root containing `app.py`. / 从包含 `app.py` 的项目根目录运行：

```powershell
Remove-Item Env:DB_HOST,Env:DB_PORT,Env:DB_NAME,Env:DB_USER,Env:DB_PASSWORD -ErrorAction SilentlyContinue

& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m flask --app app run --debug
```

The first command clears the five listed DB environment variables only in this PowerShell session; it does not clear Python caches or permanently change Windows settings. Flask may still load `.env` or `.flaskenv` when supported and enabled. The absolute Python path is specific to this computer. Use `--debug` only for local development and Ctrl+C to stop the server. / 不要将数据库密码、`SECRET_KEY` 或 OAuth secret 写进 README 或 Git。

Open `http://127.0.0.1:5000/`. Guests go to `/login`; valid signed-in sessions go to `/home`. Select a DOCX/PDF file and APA7/IEEE, then choose Check. A saved report can be reopened from History. The upload limit is 10 MB and PDF processing is limited to 500 pages. / 图片文字不做 OCR；Crossref 暂时不可用时，本地检查仍保留，未核实不等于确认错误。

## Tests（自动测试）

从根目录执行完整可用测试：

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q
```

Parsing tests are in `tests/parsing/`; Flask route, authentication, report, Inspector and mocked Crossref tests are in `tests/`. Frontend JavaScript tests run with `node --test tests/frontend/*.cjs` when Node.js is installed. `tests/test_db_connection.py` checks five required tables, including Google sign-in's `ExternalIdentity`, without changing the schema. A live registration/MySQL test requires `RUN_REAL_DB_TESTS=1`; it normally skips. The real Chapter 2 PDF test also skips when that private fixture is unavailable. / 测试通过不代表整体引用检查准确率达到 100%。

## Developer Inspection Tool（开发检查工具）

Inspector 在本地运行真实 Parsing、Matching、Consistency 和 Textual Rule pipeline，也可显示统一报告；默认只打印，不保存上传文件：

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --matches --findings
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --reference ref000001
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --textual-rules
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --report
```

`--reference`、`--group`、`--occurrence`、`--match`、`--finding`、`--textual-rule` 可查看原文位置。只有 `--verify-crossref` 会调用 Crossref API；`--json OUTPUT_PATH` 写 Schema 1.0 JSON，`--report-json OUTPUT_PATH` 写 Step 8 报告，均需显式给文件路径。详见 [Inspector guide](tools/README.md) 与 [Step 8 report contract](docs/checking_report_step8.md)。

## Common Issues（常见问题）

- **找不到 Python 包：**确认 VS Code/PowerShell 使用上述 `.venv`，并从项目根目录运行。
- **`ERR_CONNECTION_REFUSED`：**确认 Flask development server 正在运行。
- **MySQL 连接错误：**检查 MySQL service、当前 session variables 与本地 `.env`，不要在代码中硬编码密码。
- **`__pycache__` 或 `.pyc`：**这是 Python 自动生成的 cache，不是项目源码。
- **PDF 或引用未完整识别：**检查 Inspector diagnostics、`PARTIAL`、`AMBIGUOUS` 和 `REVIEW_REQUIRED`，不要把不确定结果当成已确认错误。

## Limits（范围与限制）

- Only selectable-text PDFs are supported; scanned pages and image-contained citations are not OCR-processed. / 不支持扫描页或图片中的引用。
- One selected APA 7th Edition or IEEE style is checked per document. Mixed-style checking and automatic style switching are not implemented. / 不支持混合格式，也不会自动切换格式。
- The checker does not validate visual formatting (font, spacing, indentation or italics) and never edits the uploaded document. / 不检查视觉排版，也不会自动修改原文件。
- Crossref metadata may be missing or unavailable; a failed lookup alone does not establish an invalid reference. Some PDF layouts and unusual citation forms remain uncertain. / 外部资料和复杂版面会留下需人工复核的情况。
