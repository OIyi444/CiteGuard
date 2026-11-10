# CiteGuard — Development Guide（开发说明）

CiteGuard 是使用 Flask、MySQL、HTML、CSS 和 JavaScript 开发的学术 Citation/Reference 检查项目，当前支持 APA 7th Edition、IEEE、DOCX 与 selectable-text PDF。Home 的 Check 按钮调用 `/check`，显示报告并尝试保存到 MySQL；History 可列出并重开当前账户的保存报告，Profile 可修改 Username 和头像，Email 仍为只读。数据库不可用时仍可查看本次检查结果，但会明确提示保存未获确认。旧 `/upload` 仍提供原有文字提取 JSON。扫描式 PDF、OCR、图片内 citation、混合 citation style 和自动修改文件不在当前范围。

## Project Folder Structure（项目目录）

```text
CiteGuard/
├── app.py                    # Flask routes、/upload 与 /check
├── db.py                     # MySQL connection
├── document_extraction.py    # 现有上传响应使用的 Extraction
├── backend/
│   ├── document_processing.py
│   ├── parsing/              # Schema 1.0、DOCX/PDF、Reference/Citation Parsing
│   ├── web/                  # 本地/Google 登录与密码重设
│   ├── utils/                # 共用 email 检查
│   ├── citation_reference_matching.py
│   ├── citation_reference_consistency.py
│   ├── checking_pipeline.py
│   ├── checking_report.py
│   ├── report_store.py        # MySQL Report transaction 与 owner 查询
│   ├── web/profile_assets.py  # 头像校验和私有文件储存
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
└── requirements.txt
```

内部 Python import 使用 `backend.*`。`CiteGuard` 产品名称、项目目录和 MySQL 名称没有改动。请先阅读 [Backend Developer Guide](docs/BACKEND_DEVELOPER_GUIDE.md) 理解处理流程；[Step 10 MySQL History Guide](docs/step10_mysql_history.md) 说明保存、重开和权限；[V1 Profile 编辑说明](docs/V1_PROFILE_USERNAME_AVATAR.md) 说明头像及 Username 更新；[V1 Performance and Matching Review](docs/V1_PERFORMANCE_MATCHING_CROSSREF_REVIEW.md) 保留上一阶段的实测；[V1 Crossref, PDF and Report Review](docs/V1_CROSSREF_PDF_REFERENCE_REPORT_REVIEW.md) 记录随后完成的修正与证据；[Known Issues](docs/KNOWN_ISSUES.md) 记录暂缓问题；[Future Enhancements](docs/FUTURE_ENHANCEMENTS.md) 只记录以后可能考虑的功能。

## Dependencies（依赖）

从包含 `app.py` 的 CiteGuard 根目录运行。项目的 `.venv` 位于上一级 `Codings` 目录；`requirements.txt` 包含运行依赖，`requirements-dev.txt` 包含 pytest：

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pip install -r requirements.txt -r requirements-dev.txt
```

这个绝对路径仅适用于当前 Windows 电脑。先参考 [`.env.example`](.env.example) 在本机填写 `.env`；模板没有密码或 API secret，实际 `.env` 不要提交。PyMuPDF 的最终发布许可选择尚需单独确认；当前开发测试不等于已完成部署许可评估。

## Running CiteGuard Locally (Windows PowerShell)

在包含 `app.py` 的 CiteGuard 根目录运行你偏好的命令：

```powershell
Remove-Item Env:DB_HOST,Env:DB_PORT,Env:DB_NAME,Env:DB_USER,Env:DB_PASSWORD -ErrorAction SilentlyContinue

& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m flask --app app run --debug
```

第一行仅清除**当前 PowerShell session** 中列出的五个 DB environment variables；它不会清除 Python cache，也不会永久更改 Windows 环境设置。若启用了相应支持，Flask 仍可能从 `.env` 或 `.flaskenv` 读取配置。不要把数据库密码、`SECRET_KEY` 或 OAuth secret 写进 README 或 Git。`--debug` 只用于本地开发，不用于正式部署；按 Ctrl+C 停止 server。

浏览 `http://127.0.0.1:5000/`。未登录时 `/` 跳到 `/login`，有 Session 时跳到 `/home`；Home 还会验证账户状态。选择 DOCX/PDF 和 APA7/IEEE 后按 Check，可看到本次报告；成功保存后可在 History 重开。上传上限维持 10 MB；PDF 维持 500 页上限。一般图片中的文字不会被 OCR 提取。Crossref 可能不可用，这不会取消本地检查；报告会把未验证项与确认问题分开。

## Tests（自动测试）

从根目录执行完整可用测试：

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q
```

只测 Parsing 可加 `tests/parsing`；Flask 登录、上传、Inspector 和 Crossref 模拟测试位于 `tests/`。`tests/test_db_connection.py` 可只读检查当前五张必需表，包括 Google 登录用的 `ExternalIdentity`；它不会修改生产 schema。Live MySQL registration 测试需显式设置 `RUN_REAL_DB_TESTS=1`，平常会跳过。测试通过不等于引用检查达到 100% accuracy。

## Developer Inspection Tool（开发检查工具）

Inspector 在本地运行真实 Parsing、Matching、Consistency 和 Textual Rule pipeline，也可显示统一报告；默认只打印，不保存上传文件：

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tests\fixtures\phase2\CiteGuard_Chapter_2_V6.docx --style APA7 --matches --findings
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tools\manual_test\example 14.pdf --style IEEE --reference ref000001
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tools\manual_test\example 14.pdf --style IEEE --textual-rules
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tools\manual_test\example 14.pdf --style IEEE --report
```

`--reference`、`--group`、`--occurrence`、`--match`、`--finding`、`--textual-rule` 可查看原文位置。只有 `--verify-crossref` 会调用 Crossref API；`--json OUTPUT_PATH` 写 Schema 1.0 JSON，`--report-json OUTPUT_PATH` 写 Step 8 报告，均需显式给文件路径。详见 [Inspector guide](tools/README.md) 与 [Step 8 report contract](docs/checking_report_step8.md)。

## Common Issues（常见问题）

- **找不到 Python 包：**确认 VS Code/PowerShell 使用上述 `.venv`，并从项目根目录运行。
- **`ERR_CONNECTION_REFUSED`：**确认 Flask development server 正在运行。
- **MySQL 连接错误：**检查 MySQL service、当前 session variables 与本地 `.env`，不要在代码中硬编码密码。
- **`__pycache__` 或 `.pyc`：**这是 Python 自动生成的 cache，不是项目源码。
- **PDF 或引用未完整识别：**检查 Inspector diagnostics、`PARTIAL`、`AMBIGUOUS` 和 `REVIEW_REQUIRED`，不要把不确定结果当成已确认错误。
