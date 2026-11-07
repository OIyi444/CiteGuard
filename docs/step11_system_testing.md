# Step 11 System Testing, Bug Fixing 与 UI Validation

**状态：**2026-11-07 的 Step 11 审查证据；请独立复核。只处理现有功能的验证和经重现的缺陷，未开始 Step 12。SourceSpan、Parsing Schema 1.0、Step 0–7 算法、MySQL schema 和批准的 FYP Aim/Objectives 均未改。测试命令与原始输出在审查 ZIP 的 `evidence/`；[Test Case Evidence](step11_test_case_evidence.md) 按 SEGi 项目模板排版。

## 1. Source、Git 与测试范围

以最新本地 `V2-Development` checkout 为 source of truth；开始时 HEAD 为 `1b98f8c1a22aa595a0d299aa9c06f4939be97646`，已有 Step 0–10 的未提交改动。OneDrive checkout 的 `git status --short` 报 “this operation must be run in a work tree”，但 `git branch --show-current`、`git rev-parse`、`git ls-files -m`／`--others --exclude-standard` 可用，分别核对出该 branch、HEAD、73 个已修改 tracked 文件和 115 个 untracked 文件。这些是**修改前**的现状，不是 Step 11 新增数量。先制作不含 `.env`、凭据和 cache 的 209-file checkpoint，再在独立 candidate 中修改，最后仅同步 hash-guard 验证过的文件。没有重置 working tree、改 `main`、创建 tag 或覆盖手工 fixture。项目 `sources/` 全程只读。

修改前整个 Python suite：**713 passed、1 skipped、29 subtests passed（316.72s）**。Skipped 是现有 opt-in live database case，后续另执行真实 MySQL workflow。初次单独运行认证模块时缺少隔离的 `GOOGLE_CLIENT_ID` 等测试环境变量，四个模块在 collection 报错；补入假测试值后 **75 passed、15 subtests passed**。这是测试环境配置错误，不是 Google Auth 产品缺陷，原始失败及复跑记录都保留。

修改后首次 full-suite 收集因候选测试环境未加载既有 `work/step2_deps` 中的 ReportLab 而停止；从本地已有依赖目录设置 `PYTHONPATH` 后重跑，最终 **736 passed、1 skipped、29 subtests passed（326.83s）**。这不是新安装第三方库，也不是产品代码问题；`final_missing_dep.log` 与 `final_pytest.log` 均保留。全部 Frontend Node tests 为 **13 passed、0 failed**。相对 baseline 多 23 个通过的 Python tests；Skipped 没有算作通过。

## 2. Confirmed bugs 与最小修正

| ID / severity | Before 与原因 | 修正、影响文件和 After | 直接回归证据 |
| --- | --- | --- | --- |
| UI-001 / Low | DOCX zero-based paragraph index 直接显示 0。 | `static/js/report.js` 只给显示编号加一；PDF 页码和 SourceSpan 不变。 | `tests/frontend/test_report_ui_step9.cjs`：原断言失败，修正后通过。 |
| UI-002 / Medium | PARTIAL 只呈现状态字，学生难以理解覆盖限制。 | Report 增加说明、原有 Diagnostic messages 和人工复核提示；Finding 的状态不重算。 | 同一 Frontend suite 的 PARTIAL case。 |
| UI-003 / Medium | 本轮 Crossref request budget exhausted 可能被读成服务故障。 | `backend/checking_report.py` 的 budget/rate-limit finding reason 与 `static/js/report.js` 状态说明分别解释；`NOT_FOUND`、insufficient、ineligible 不是确认错误。 | `tests/test_checking_report_step8.py` 与 Frontend Crossref case。 |
| UI-004 / Low | Home 静态 “Recent Check / No checks yet / coming soon” 与真实 History 矛盾。 | `templates/home_placeholder.html`、`static/css/home.css` 改为 Saved Checks 入口和中性说明；无新增 Home DB query。 | Home route tests、浏览器 History。 |
| DATA-001 / Medium | 保存报告只检查顶层，嵌套 `document`、`summary`、finding 等损坏时前端可能崩溃。 | `backend/report_store.py` 对 `checking-report-1.0` 当前必要字段和 SourceLocation 类型／offset 做结构验证，坏 payload 触发通用 503；有效 DOCX/PDF builder 输出保持可读。 | `tests/test_saved_report_validation_step11.py`、`tests/test_history_step10.py`；33 focused store tests、59 route tests。 |
| UI-006 / Low | 浏览器中的四条 missing IEEE findings 标签相同，同一页重复显示多次。 | `static/js/report.js` 列表加入安全原文 excerpt，只去重显示页码；`static/css/home.css` 限制长摘录。原始 JSON、Citation IDs、SourceSpans 不变。 | 新 Frontend test 先失败（`finding_list_red.log`），修正后 13/13 Frontend tests 通过。 |

UI-005 原有 History 开发阶段文案已在 Step 10 解决；Step 11 未发现复发。INT-001 是先前风险而非新缺陷；本次重新用双账户真实浏览器及 MySQL 流程验证 ownership。

## 3. Functional、Security 与 Database 结果

- O1/O2/O3、matching、mock Crossref 的分项 suite：**168 passed（77.04s）**。用真实 DOCX/PDF extractor 的 `example 03` 验证四个唯一 IEEE 缺失编号与 8／22 个原始 citation occurrences；`example 09` 验证 4／10 个 APA ambiguous candidate finding 没有再产生重复 potential-uncited。`tests/fixtures/step5b/manual_matching_cases.json` 有 21 个预先标注的决策案例，测试全部满足 expected；这些材料不构成自然文档总体准确率。
- 真实 Chapter 2 DOCX 的独立测试逐条对比 29 个非空 Reference 段落与 29 个 ReferenceEntries 的原文、顺序、paragraph index 和 SourceSpan；代表性作者、`n.d.` suffix、日期和 DOI 也有断言。另有 11 段预先手工抄录的 Citation 文字做逐段相等比较。当前 suite 通过这些断言，但不能据此推导全系统 False Positive／False Negative rate。
- Local MySQL 只读 schema check 找到五张所需表。另一次 disposable 双账户 workflow 通过注册、登录、Profile、DOCX APA7／PDF IEEE `/check`、双表保存、History、报告完整 JSON round trip、跨账户 404、logout；测试行全部清理。Mock tests 覆盖 rollback、数据库不可用、invalid IDs、session/CSRF 和错误处理；MySQL schema 未变。
- 真实浏览器完成 DOCX 与 PDF 上传、保存、History 重开、Profile、双账户隔离和 Logout；具体步骤与即时观察在 `evidence/browser_e2e.md`。用户上传原文使用 `textContent`，Frontend regression 拒绝生成 `img` HTML 元素；SQL owner 查询仍参数化。浏览器实测并不能代替完整 penetration test。
- 最终全量 Python tests、Frontend tests 和手工文件扫描均无未解决的 Critical／High regression。该结论仅针对已执行的测试范围。

### Ground Truth 范围内的 FP/FN 记录

| 已核对资料 | 本次可支持的比较 | 该范围的错误记录 |
| --- | --- | --- |
| Chapter 2 DOCX 的 29 个非空 Reference 段落 | 每个输出 entry 的原文、顺序、paragraph index、SourceSpan 与原段落逐一相等。 | 这个 **Reference Segmentation 样本**中，误分／遗漏 0；不外推到全部格式。 |
| Chapter 2 预先抄录的 11 段 Citation | 每段期望 group 原文列表与输出逐项相等。 | 这 11 段内已标注 Citation 的 FP 0、FN 0；未标注的其他段落不计。 |
| `example 03.docx/.pdf` 的 `[1]`–`[4]` 缺失文献目标 | 四个不同 missing numbers，各项保留全部 8／22 个 occurrence IDs。 | 在这四个预设 missing-number 目标上，额外 unique finding 0、漏报 unique number 0；不等于 8／22 次独立问题。 |
| `example 14.pdf`、`example 01.docx/.pdf` | 已核对的 reference／group／occurrence 总数与本次结果相同。 | 总数差异 0；**仅总数不能计算 item-level FP/FN**，因此未填入虚构准确率。 |

`example 09` 的 regression 只证明 ambiguous candidates 没有重复 potential-uncited warning；不把这些候选当作 confirmed match。O3 的 valid/invalid fixtures 证明指定规则情景，不是独立自然语料的 O3 FP/FN 估计。

## 4. Manual documents 与不确定性

本地 `tools/manual_test/` 当前有 **28** 个 DOCX/PDF 文件（01–13 成对，14／15 仅 PDF），历史 Step 5C 说明中的 29 是当时清单，不作为当前文件数。按文件标题指定的 APA7／IEEE style 离线运行；每个输出检查当前 Report JSON 能通过 Saved Report 结构验证。`example 07` 是 plain-text-only，选择 IEEE 只是测试输入，不是文件自身的引用风格 Ground Truth。完整逐文件观察输出见 `evidence/manual_scan_compact.jsonl`。没有完整人工标注的文件只记录状态和计数，不把它们算作正确率证据。

已独立确认的特定目标：`example 01.docx` 4 references／8 occurrences；它的 PDF **文字内容比 DOCX 长**，4 references／18 occurrences，不能强行要求两种文件同为 8。`example 14.pdf` 的目标为 4 references／13 groups／15 occurrences，两张图片应有 INFO `IMAGE_SKIPPED`。`example 15.pdf` 是 image-only，按既定范围应 `FAILED`，不做 OCR。长 PDF 中 `PARTIAL` 和 `GEOMETRY_UNCERTAIN` 应保留，不应被转为 SUCCESS。

单次离线运行的实测处理时间：`example 12.docx` 158.686s、`example 12.pdf` 175.055s、`example 13.docx` 191.652s、`example 13.pdf` 176.743s。12／13 PDF 分别有 908／899 个 `GEOMETRY_UNCERTAIN` diagnostic；这些文件都产生 10 个 references、2210 个 citation groups、2340 个 occurrences，但 PDF 保持 `PARTIAL`。这些是单次本机观察，未做内存采样或重复 benchmark，不能当作通用性能保证，也不能因计数相同就认定每个 Citation 都正确。

## 5. UI、Figma 与外部测试边界

浏览器在窄视口检查了登录、注册、Home、即时／保存 Report、History、只读 Profile 与 Logout。Report 节点 `185:843` 的 Figma 画面可读取：深色页头、浅色背景、Summary cards、Finding 列表／详情与实现方向相符。Figma connector 随后的 metadata 调用触及当前额度上限，History 等其余页面无法完成同等程度的设计对照。尝试 1280px viewport override 时，in-app browser 截图在窄窗之外呈黑色；已 reset，不能宣称 desktop pixel-perfect 或完整 keyboard-only 测试。旧页和现页未做逐像素比较，没有因此大改版式。

真实 Google OAuth（需外部测试账户）、SMTP 投递和 live Crossref 请求未执行；相应 mocked route/API tests 通过，但不能代表 live service 验证。既有 opt-in DB pytest 仍 skipped，另有真实 MySQL workflow 通过。整体 O1/O2/O3 accuracy 和 False Positive／False Negative 率仍缺独立完整标注的 Ground Truth；报告只记录已核对 fixture 的具体目标。

## 6. Reproducibility（实际运行命令）

以下命令从 candidate 根目录运行，Python 为项目指定的 Windows venv；认证相关 pytest 设置了非真实 `SECRET_KEY`、`GOOGLE_CLIENT_ID`、`GOOGLE_CLIENT_SECRET` 和本地 redirect URI。日志均不含真实凭据。

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q tests/parsing/test_consistency_step5c.py tests/parsing/test_citation_reference_matching_step5b.py tests/test_crossref_verification_step6.py tests/test_textual_rule_step7.py tests/test_checking_report_step8.py
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q tests/test_login.py tests/test_password_reset.py tests/test_google_auth.py tests/test_upload.py
$files = @(Get-ChildItem 'tests\frontend' -Filter '*.cjs' | ForEach-Object FullName)
& node --test $files
```

完整 suite 还设置 `PYTHONPATH` 指向已有本地 `work/step2_deps`（ReportLab），并用 `--basetemp` 放置临时文件；确切执行命令和输出见 `evidence/commands_and_results.md` 与日志。Additional commands: `work/step11/live_schema.py`（read-only）、`work/step11/live_mysql_workflow.py`（disposable rows）、`work/step11/manual_scan.py`（offline, no Crossref）。项目 README 的启动命令及既有开发指南仍适用。
