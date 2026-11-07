# Step 10 MySQL History 与 Report Ownership（开发说明）

**状态：**已按当前 `V2-Development` 源码和真实 MySQL schema 实现；不改变 FYP Scope、Parsing Schema 1.0 或 Step 8 `checking-report-1.0`。本文件说明实际代码，不代替历史 Step 8／9 审查记录。

## 1. 数据库关系（Database Relationship）

已核对的现有 `citeguard_db` 使用 InnoDB：

```text
StudentAccount.student_id (PK)
  └─< CheckingRecord.student_id (FK), CheckingRecord.check_id (PK)
        └─ CheckingReport.check_id (PK + FK), report_payload (JSON)
```

`CheckingRecord` 还有 `document_name`、`document_type`、`citation_style` 和时间列 **`chcecked_at`**。拼写来自当前真实数据库；代码按此列名读取／写入，本次没有改 schema。`CheckingReport.generated_at` 由数据库默认时间生成。最新 Chapter 4 V3 的文字说明也使用这条账户→记录→报告关系；其中“四个实体”的历史叙述早于 Google 登录用的 `ExternalIdentity`，本次不修改报告章节或表结构。

只保存文件名、类型、所选 style、时间和已有 Step 8 JSON Report。Report 包含必要的 finding 摘录和 SourceSpan 映射位置，**不保存原始 DOCX/PDF bytes，也不另外保存整份提取文本**。

## 2. 保存流程（Save Transaction）

`app.py:check_uploaded_document()` 先走既有认证、CSRF、文件类型／10 MB 检查，再调用 `backend/checking_pipeline.py:check_document()`。处理状态为 `FAILED` 时不保存。成功取得报告后，`backend/report_store.py:save_report()` 接收由 **Session** 提供的 `student_id` 和完整 report dictionary；URL／form 里的 `student_id` 不参与 ownership。

`save_report()` 先验证 `checking-report-1.0` 与带时区的 `checked_at`，将 JSON 严格序列化；随后在一个 MySQL transaction 中：

1. `SELECT StudentAccount ... FOR UPDATE` 确认账户仍存在。
2. 插入 `CheckingRecord`，取 `lastrowid`。
3. 用同一个 `check_id` 插入 `CheckingReport.report_payload`。
4. 两步均成功才 `COMMIT`；任一步失败则 `ROLLBACK`，避免只留下半份 History。

Report 的 `checked_at` 保留完整 UTC ISO 字符串在 JSON 中；现有 MySQL `DATETIME` 时间列写入 UTC 的无时区值，供 History 列表显示。数据库不自动表达时区，因此部署时应继续把这一列解释为 UTC。文件名长度仍受现有 `varchar(255)` 限制；超限导致保存失败，不会悄悄截断。

若 checking 已完成而数据库写入**未获确认**，`/check` 返回原报告、`saved:false` 与清楚的 “could not be confirmed” 消息；Report 页面显示醒目提示，用户可在当前页审阅。数据库不可用时通常没有保存；若 commit 回应在网络中丢失，实际状态可能无法立即确定，因此不能承诺一定已保存或一定未保存。成功确认时增加 `saved:true`、`check_id`。若 Session 对应的账户已删除，则清除 Session 并返回 401，不向旧 cookie 提供报告。两种成功 checking 响应都带 `Cache-Control: no-store`。

## 3. History 和重开报告

`GET /history` 先用 `backend/web/accounts.py:_account_for_page()` 核对 Session 账户，再调用 `backend/report_store.py:list_records()`。查询以 `r.student_id = %s` 限定 owner，并 `JOIN CheckingReport` 只列出有完整报告的记录，按检查时间和 ID 倒序。`templates/history.html` 仅显示数据库返回的真实记录；无记录时显示 “No saved checks yet”。

“View Report” 导向 `GET /report/<int:check_id>`。路由先验证 Session 账户，再由 `get_saved_report()` 同时以 `check_id`、`student_id` 查询。其他用户的 ID 和不存在的 ID 一律得到 404，避免泄漏是否存在。报告从 JSON column 读取并检查版本／基本结构；不重新提取文件、不重跑 O1／O2／O3，也不重新请求 Crossref。损坏或不兼容的 payload 显示通用 503；数据库错误不会泄漏凭据或原文。

`templates/_report_view.html` 与 `static/js/report.js` 供即时报告和保存报告共用。保存报告页 `templates/report.html` 使用 Jinja `tojson` 安全嵌入 JSON，再由 `static/js/saved_report.js` 调用同一 renderer；上传原文仍通过 `textContent` 显示。Report 的 confirmed、review-required 和 unverified 状态不被前端重算。Profile 仍为只读，缺失的可选显示值使用 “Not available”。

## 4. 测试与限制

- Mock 测试覆盖双表 transaction、rollback、JSON round trip、账户不存在、owner SQL、跨账户 URL、未登录、数据库故障、损坏 payload、DOCX/PDF 与 APA7/IEEE 路由流程，以及未保存提示。
- 一次真实 MySQL `Flask.test_client()` 流程使用两个唯一临时账户，完成注册、登录、Profile、DOCX APA7、PDF IEEE、保存、History、报告 JSON 对照、跨账户 404、登出保护；仅删除该次测试创建的行。它不等于真实浏览器、Google OAuth 或 SMTP 人工测试。
- `CheckingReport.report_payload` 采用 Step 8 版本；若将来改版本，重开旧报告须提供明确的兼容方案。本次只支持 `checking-report-1.0`。
- Home Recent Check 的 Step 9 静态文案仍待 UI-004 修正；UI-001／002／003 也保留在 [Known Issues](KNOWN_ISSUES.md)。没有加入搜索、删除、编辑或共享历史功能。

## Step 11 后续说明（不改写 Step 10 历史结果）

Step 11 已将上文所说的“版本／基本结构”验证扩展到当前 `checking-report-1.0` 的必要嵌套字段；损坏报告仍返回通用 503。Home 和 Report 的 UI-001–004 文案也已修正。Step 10 的原始测试结果及当时的待办描述保留作为历史记录；最新状态请看 [Known Issues](KNOWN_ISSUES.md) 与 [Step 11 System Testing](step11_system_testing.md)。
