# CiteGuard Known Issues（已知问题与集成风险）

**更新日期：**2026-11-07。本文件继续记录 Step 8–11 已识别问题及处理结果；它与未获批准的功能提案 `FUTURE_ENHANCEMENTS.md` 分开。Step 11 保留 Report 语义、SourceSpan 和 Parsing Schema 1.0。

**Current V1 reading note / 当前 V1 阅读提示：**下列段落保留 Step 11 当时的事实及测试证据，不是今天网页行为的完整说明。V1 后续已加入真实 Recent Checks、History 筛选与删除，取消 `/check` 的每份文档六次 Crossref 请求上限，并在标准报告隐藏单纯无法核实的 Crossref 行。当前流程请先看 [Backend Developer Guide](BACKEND_DEVELOPER_GUIDE.md) 第 23 节；后续修正证据仍见对应的 V1 审查文件。

| ID | Priority | Status | Planned stage |
| --- | --- | --- | --- |
| UI-001 | Low | Resolved; display-only index | Step 11 |
| UI-002 | Medium | Resolved; uncertainty explanation | Step 11 |
| UI-003 | Medium | Resolved; reason-specific wording | Step 11 |
| UI-004 | Low | Resolved; Saved Checks navigation | Step 11 |
| UI-005 | Low | Verified resolved | Step 10–11 |
| UI-006 | Low | Resolved; finding list clarity | Step 11 |
| DATA-001 | Medium | Resolved; nested report validation | Step 11 |
| INT-001 | High | Reverified; two-account browser and MySQL tests | Step 10–11 |

## UI-001 — DOCX Paragraph Display Index

`SourceLocation.paragraph_index` 在 Backend 内部从零开始。Step 11 将 `static/js/report.js:sourceLocation()` 的 DOCX **显示编号**加一；内部 SourceSpan、原始 offset 与 Parsing Schema 不变。Frontend regression 检查 paragraph 0 显示为 paragraph 1，PDF page 4 仍显示 page 4。

## UI-002 — PARTIAL / Diagnostics Explanation

此前 Report 可能仅显示 `Processing: PARTIAL`。Step 11 在 Report 增加处理说明及已有 Diagnostics 的原始 message，提醒只检查可靠文字及人工核对原文件；`REVIEW_REQUIRED`／`UNVERIFIED` 仍不算 confirmed error。未新增或改变算法判断。

## UI-003 — Crossref Request Budget Message

整次 Crossref 请求预算用尽时，未验证的 Reference 使用 `API_UNAVAILABLE`。Step 11 根据现有 reason 区分 request limit、rate limit、API unavailable；另将 `NOT_FOUND`、`INSUFFICIENT_EVIDENCE`、`INELIGIBLE` 分别解释。`crossref_request_budget_exhausted` 的报告 finding 文案也明确说本轮请求上限，所有这些状态都不是已确认文献错误。

## UI-004 — Home Recent Check Empty-state Wording

Home 原来的静态 “Recent Check / No checks yet / coming soon” 会与已保存 History 冲突。Step 11 改为 “Saved Checks” 和真实 `/history` 链接，并用中性说明引导用户查看保存报告。当前检查完成后仍在上方显示即时 Report；Home 没有增加第二次数据库查询或虚构历史行。

## UI-005 — History Development-stage Wording

Step 9 History 页面曾写“Checking history is not available yet”。Step 10 接入真实存储后，该文字会直接与功能冲突，因此已做最小修正：有记录时显示真实行及 View Report；无记录时显示 “No saved checks yet”。没有增加假数据。

## UI-006 — 重复 Finding 的列表可辨识度

真实浏览器 PDF `example 03.pdf` 中四个不同的 missing IEEE 编号在列表里都只叫 “missing reference”，同一页的 SourceSpans 又让页码重复显示。Step 11 只在列表增加原文 excerpt，并将**展示用**页码去重；详情仍保留全部 Citation IDs，报告 JSON 和原始 SourceSpans 不变。针对两个不同 excerpt 和重复页码的 Frontend test 从失败变为通过。

## DATA-001 — Saved Report Nested JSON

旧 `get_saved_report()` 只检查顶层及少量字段，嵌套 `document`、`summary` 或 finding/candidate/comparison 不完整时仍可送往 Frontend，导致渲染失败。Step 11 在 `backend/report_store.py` 增加 `checking-report-1.0` 所需的嵌套结构验证。损坏、不兼容的 payload 触发 `SavedReportInvalid`，受保护的 `/report/<check_id>` 返回通用 503；不显示坏数据，也不修改数据库记录。DOCX/PDF 真实 Report Builder 的完整 JSON 仍可读取。

## INT-001 — Session and Report Ownership

Step 9 时这是**待验证的集成风险**，不是已确认缺陷。保存操作只从 Session 获取 `student_id`，在同一事务内确认 StudentAccount 存在；History 和 Report 查询均使用当前账户 ID，Report SQL 同时约束 `check_id` 与 `student_id`。Step 11 的双账户浏览器及真实 MySQL 流程再次得到：未登录跳转 Login、另一个账户的报告 URL 返回 404、History 不泄漏对方记录。这不等于已完成独立渗透测试。
