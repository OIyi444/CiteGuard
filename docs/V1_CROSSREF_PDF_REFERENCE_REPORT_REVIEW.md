# CiteGuard V1 — Crossref、PDF References 与 Report UI 修正审查

**日期：** 2026-11-09  
**状态：** 已完成定向实现和本机回归；交由独立审查。本文记录实测，不代表整体 citation 检查准确率。

## 1. Baseline 与修改边界

工作来源是现有 CiteGuard repository 的 `master` 分支，HEAD 为 `bb26dd9e60499b23cfc2db73be17aabb192795a6`，本地比 `CiteGuard/main` 领先 5 个已有提交。`Version1` tag 仍指向 `6b45823d24cee0f7331b872a76e2a21375556701`；没有 commit、push 或新 tag。开始前的 README、Consistency、Schema validation、部分 tests 和既有 performance review 已有未提交改动，予以保留。用户的 FYP 文件没有被写回。

本次只改 Crossref 请求覆盖、PDF References 识别/分割和 Report 的呈现与来源证据。Schema 1.0、O1/O2/O3 范围、Flask/MySQL 表结构、身份验证与已保存报告 JSON 版本保持不变。旧报告可使用 `excerpt` 显示；新报告额外附有可选的完整 citation/reference evidence。

## 2. Crossref：六次上限的原因、修正与实测

### 根因和实现

原 `app.py` 在 `/check` 调用 `check_document(..., max_crossref_requests=6)`。这是本地同步请求预算，并非 Crossref 官方规定的每份文档上限。到第七次后，后续有资格查询的期刊条目会得到 `API_UNAVAILABLE` / `crossref_request_budget_exhausted`；即使 API 本身可用，也只查了前六次。先前保存报告的核对显示 6 条 `CONSISTENT` 与 15 条因该预算未请求；这不能叫 21 条都已验证。

现在 Flask 不传该固定上限，`check_document` 与 `verify_references` 的默认请求预算为 `None`。显式预算参数仅保留供测试或特定调用方使用。处理顺序是先用 Step 3/5A 的来源、期刊类型、DOI/作者年份标题判断资格，然后按 ReferenceEntry 顺序逐条请求。已有的 DOI/search key 缓存防止单次运行重复请求；DOI 优先，缺 DOI 且必要 metadata 齐全才 search。请求保持串行，DOI 默认至少相隔 0.2 秒，search 至少相隔 1 秒；若响应 `x-rate-limit-limit` / `x-rate-limit-interval` 更严格，增加相应间隔。现有 `Retry-After` 秒数/HTTP-date、429 后停止新请求及同步等待上限继续生效。没有添加并行请求或新服务。

选择此法是因为限制发生在 Flask 调用处，现有 verifier 已具备资格判断和缓存；删除这一处固定额度并补上响应节奏控制，比重写 pipeline 更小。资格筛选为 O(R)，每个 distinct DOI/query 至多一次网络查询；实际时间主要取决于 Crossref 响应与必要等待。相关依据：[Crossref REST API access](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/)、[API tips](https://www.crossref.org/documentation/retrieve-metadata/rest-api/tips-for-using-the-crossref-rest-api/)、[2026 年限流说明](https://community.crossref.org/t/refining-rest-api-limits-for-improved-stability-and-reliability/16137)。

### Live API 证据

使用真实 `CiteGuard Interim report V2.docx` 完整运行 `check_document(..., verify_crossref=True)`：31 条 ReferenceEntries、45 个 CitationOccurrences，耗时 **29.355 s**；实际 HTTP **21 次**，其中 **20×200、1×404**，响应头为 `x-rate-limit-limit: 5`、`x-rate-limit-interval: 1s`、`x-concurrency-limit: 1`。21 条均已请求，因六次上限跳过 **0**。最终状态：**19 CONSISTENT、1 POSSIBLE_MISMATCH、1 NOT_FOUND、6 INSUFFICIENT_EVIDENCE、4 INELIGIBLE**。其中 19 个 `CONSISTENT` 是字段比较结果，绝非把所有 200 响应直接算“验证成功”；404 只表示 Crossref 未找到记录，不是文献无效。原始实测输出见审查包 `review_evidence/live_full_crossref_final.log`。

另以可独立识别的 DOI `10.1038/s41598-023-41032-5` 查询：正确的 Walters & Wilder (2023) 期刊条目得到 HTTP 200、`CONSISTENT`，DOI、title、author、year、journal、volume 和 article number 为 `MATCH`，请求约 **0.815 s**。把同一条目的年份故意写成 2020 后，仍得到真实 HTTP 200，但状态变为 `POSSIBLE_MISMATCH`，`publication_year` 显示本地 2020、Crossref 2023、`DIFFERENT`，约 **0.755 s**。原始字段输出见 `review_evidence/live_crossref_final.log`。模拟 20 个 distinct DOI 加重复 DOI 的测试验证超过六次、缓存和状态分类；模拟响应与上述 live API 证据明确分开。

## 3. Interim PDF：真正的 References 分割

### 根因、方法与保护

真实 75 页 Interim Report 的 physical pages **73–75** 可见 References。PyMuPDF `rawdict` 会把同一书目行的单词拆成多个 `line`，例如 `HumanFlow.`、`(2026,`、`August`、`15).`。旧多栏判断把这些同一来源 block、同一横行的左右碎片视为双栏，给页打 `READING_ORDER_UNCERTAIN`。Step 3 随后把真正的 References heading 降为 `AMBIGUOUS`，返回 0 条 References。

`pdf_extractor._ordered_blocks()` 现在仍检测不同来源 block 的左右重叠；同一来源 block 内，只有紧邻片段且存在明显栏间距才视为两栏。真实双栏 fixtures 继续返回 `READING_ORDER_UNCERTAIN`，而一条被拆开的 Reference 行不会仅因左右坐标跨过页面中线而失去可靠性。Step 3 对 References 候选加入相邻书目结构证据，排除表格或现有文献中的孤立 `Reference`；APA 分割同时使用作者日期、来源 block 和续行关系。跨行 DOI 的可用 value 被拼接用于 metadata，原文及 SourceSpans 仍留在 RawText。没有移除真实的 overlap 或 reading-order 保护。

选择在现有 PyMuPDF `rawdict` 和 Step 3 上做窄修正：它已提供 line、block、bbox 和 SourceSpan。单独用宽泛 regex 无法可靠区分续行；引入 GROBID 会增加独立 Java 服务及部署/许可维护负担，超出本次必要范围。参考：[PyMuPDF text extraction](https://pymupdf.readthedocs.io/en/latest/app1.html)、[GROBID repository](https://github.com/grobidOrg/grobid) 及其 [Apache-2.0 license](https://github.com/grobidOrg/grobid/blob/master/doc/License.md)。没有复制 GROBID 代码，也没有添加依赖。

### 对照结果

| 实际文件 | 修改前 | 修改后 |
| --- | --- | --- |
| Interim PDF，75 页 | `PARTIAL / AMBIGUOUS`，0 entries，38 citations，0 DIRECT / 38 UNRESOLVED | `PARTIAL / FOUND`，**31 entries**，38 citations，**30 DIRECT / 8 UNRESOLVED**；22 条 entry 为 `CONFIDENT`、9 条为 `AMBIGUOUS` |
| Chapter 2 Literature Review PDF | `PARTIAL / AMBIGUOUS`，0 entries，30 citations | `PARTIAL / FOUND`，**29 entries**，30 citations，**26 DIRECT / 4 UNRESOLVED**；21 条 `CONFIDENT`、8 条 `AMBIGUOUS` |

Interim PDF 的 pages 73–75 已逐页与可视页面核对，实际独立条目是 9 + 13 + 9 = **31**。自动回归逐项检查 31 个起点、顺序、无下一条起点混入、原文片段和 SourceSpans；此次目标文件的边界是 31/31 正确、0 错误合并、0 错误拆分、0 缺失。仅就这份人工核对的文件，边界 precision/recall/F1 均为 1.00；不推断其他 PDF 的准确率，也不声称全部字段已正确识别。Chapter 2 PDF 的 29 个起点与对应 DOCX 的 29 条以及 PDF 来源位置进行回归比对，但不是一套独立全面标注的 metadata Ground Truth。Interim PDF 单次离线完整 `check_document` **11.460 s**、14 项 findings；前一阶段尚未解决 PDF 分割时的离线计时约 10.87–10.96 s，因此修复增加了实质分割与 matching 工作，不能声称这一步又加速了 PDF。

保留的限制：Interim PDF 仍是 `PARTIAL`，另有页面 reading-order、geometry 与候选 citation 不确定；9 条 ReferenceEntry 边界保守标成 `AMBIGUOUS`，不能送 Crossref 当作可信个体。8 个 citation match 仍是 `UNRESOLVED`。PDF 文字自身的断行、异常字形和 URL 间空白可能影响精确 metadata；本次不做 OCR。PDF 页面印刷页码 66–68 与 physical page 73–75 不同，SourceSpan 使用 physical page。

## 4. Report prototype 与 Finding Tags

已读取原始 `report.html`、`report-ieee.html` 的内联 CSS/JavaScript 和相关布局结构；没有修改原型。当前 Report 沿用既有三列 Findings、概要卡和响应式版式，补上原型的 **No exact match、Not cited、Duplicate、Likely match、Crossref differ、Rule flagged** 六种标签与红/粉、琥珀、蓝分类。标签是 **finding type**；其下的小字和右侧详情仍显示独立的 **review state**。标签只在真实 finding 对应时出现，不造假来凑六种。`CROSSREF_NOT_FOUND` 用 `No Crossref record` / `Could not verify`，绝不显示 `Crossref differ` 或 confirmed error。无法支持唯一候选的 uncertain match 用 `Possible match`，只有单一且有 progressive 证据时才用 `Likely match`。

右侧改为 finding-specific 内容：missing 显示 citation 和 reference-list check；uncited 显示完整条目、reference 序号与独立 **In-text citation check**；duplicate 显示两个原始条目；possible match 显示有来源的候选；Crossref difference 只展示实际 `DIFFERENT` 的字段；O3 展示原文和 rule ID。现有 JSON 保留，新增可选 `citation_evidence` / `reference_evidence` 供新报告显示完整原文。旧 Saved Report 没有这些字段时回退到保存的 excerpt；不会补造不存在的内容。相同 JS renderer 用于即时与 Saved Report。全文证据以 `textContent` 写入 DOM，避免把文献文本解释为 HTML。

本机浏览器已用**生产 Flask template 和 JS/CSS、真实 pipeline 输出**进行视觉检查：APA Interim PDF 14 项 finding；IEEE `example 03.docx` 4 个聚合 missing finding（保留 8 个 citation occurrences）。逐行切换后右侧内容更新；800 px viewport 时 detail panel 下移，实测 `documentWidth=785`、`viewport=800`，无横向溢出。截图在 `review_evidence/screenshots/`。此项是本地渲染预览，**不是经真实登录及 MySQL Saved Report route 的浏览器端到端测试**；该路径由既有 Flask/DOM 自动回归覆盖，但本次不冒称视觉测试了真实账户。

## 5. 运行命令、结果与剩余风险

```powershell
$env:TEMP='C:\Users\Admin\.codex\.chatgpt-projects\g-p-6ac1a06fc3ac8191881eadffa1a295a8\work'
$env:TMP=$env:TEMP
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider --tb=short
$files = (Get-ChildItem -LiteralPath 'tests/frontend' -Filter '*.cjs' -File).FullName
node --test $files
```

最终 Python **786 passed, 1 skipped in 166.42s**；Frontend JavaScript **24 passed, 0 failed**。Skip 是需显式 `RUN_REAL_DB_TESTS=1` 的真实 registration/MySQL 手动测试。测试日志见 `review_evidence/full_pytest_final2.log` 和 `review_evidence/frontend_final.log`。初次完整重跑出现 6 failures 与 12 setup errors：PDF 双栏和不完整 DOCX 的新回归已修复；Consistency 的旧断言把 finding 的候选 Reference SourceSpans 误当 citation 数量，已改成检查 citation IDs 和来源覆盖；12 个 errors 来自系统 Temp 目录不可写，指定可写目录后完整通过。没有隐藏这轮失败。

审查 ZIP 解压后也运行完整 Python 测试。第一次为 **781 passed, 5 failed, 1 skipped**；5 个 Google Auth 测试的共同原因是 ZIP 按要求不含私有 `.env`，而测试环境也未设置 `GOOGLE_REDIRECT_URI`，因此抛出 `KeyError`。这属于独立运行环境缺少配置，不是把失败隐藏或修改 Google 登录逻辑。随后仅给测试进程设置虚拟 `GOOGLE_CLIENT_ID`、`GOOGLE_CLIENT_SECRET`、`SECRET_KEY` 和本地 `GOOGLE_REDIRECT_URI`，并用 `CITEGUARD_CHAPTER2_PDF` 指向本机真实 Chapter 2 PDF。最终 ZIP 的完整重跑为 **786 passed, 1 skipped in 169.49s**；在该 ZIP 中运行 Node 前端测试为 **24 passed, 0 failed**。审查包附 `.env.example`，不含真实密钥。首次失败与最终通过日志分别为 `review_evidence/zip_full_pytest.log`、`review_evidence/zip_full_pytest_final.log`，前端日志为 `review_evidence/zip_frontend_final.log`。

```powershell
# 在审查 ZIP 解压后的 CiteGuard 根目录运行；这些值仅供不连接真实 Google 的测试使用。
$env:TEMP='C:\Users\Admin\.codex\.chatgpt-projects\g-p-6ac1a06fc3ac8191881eadffa1a295a8\work'
$env:TMP=$env:TEMP
$env:GOOGLE_CLIENT_ID='test-client'
$env:GOOGLE_CLIENT_SECRET='test-secret'
$env:GOOGLE_REDIRECT_URI='http://127.0.0.1:5000/auth/google/callback'
$env:SECRET_KEY='review-package-test-only'
$env:CITEGUARD_CHAPTER2_PDF='<本机 Chapter 2 PDF 的完整路径，可选；未提供则跳过该真实文件测试>'
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider --tb=short
```

交付包只对测试用 Interim PDF 封面及 PDF author metadata 做匿名处理；另外两份历史 Markdown 中的学生姓名/学号仅在 ZIP 内替换为 `[student]`，仓库原件、测试数值和结论保持不动。Chapter 2 PDF 没有打包，新增的真实文件测试通过可选 `CITEGUARD_CHAPTER2_PDF` 指向本机文件；不提供时会明确 skip。打包后的任何 source code 没有写死该私人路径。

仍需后续独立评估：不同排版的多栏/书目 PDF、局部读取顺序对可靠引用的影响、真实 Flask + MySQL 保存耗时、真实账户下的即时/重开视觉一致性，以及独立 Ground Truth 的总体 precision/recall。Crossref 可用性、HTTP 限流和响应时间随服务变化；本次 21 次成功请求不保证每次都能完成同样数量。没有在这项任务中实施 Step 12、OCR、混合引用样式或新的 UI 功能。

## 6. 文件变更概览

- `app.py`、`backend/checking_pipeline.py`、`backend/crossref_verification.py`：移除常态六次上限，沿用现有 status，补上串行节奏和响应头处理。
- `backend/parsing/pdf_extractor.py`、`reference_section_detector.py`、`reference_entry_segmenter.py`、`reference_metadata_parser.py`：恢复真实 PDF References，保持真实多栏与不确定标记。
- `backend/checking_report.py`、`static/js/report.js`、`static/css/home.css`：增加完整来源证据和 finding-specific 原型布局。
- `tests/parsing/test_pdf_real_reference_recovery.py`、`tests/test_crossref_verification_step6.py`、`tests/test_checking_report_step8.py`、`tests/frontend/test_report_ui_step9.cjs` 及相关旧期待测试：新增真实文件、API 预算、来源、UI 回归。
- `.env.example`：仅列出运行所需配置名与空白占位值；实际凭据和 `.env` 不进入审查包。
- 开始前已有的 `backend/citation_reference_consistency.py`、`backend/parsing/validation.py`、部分测试、README 与 `docs/V1_PERFORMANCE_MATCHING_CROSSREF_REVIEW.md` 属前一工作阶段，保留其有效内容；该旧文记录的是当时尚未恢复 PDF 分割及仍有六次预算的历史状态，本文件记录随后完成的定向修正。
