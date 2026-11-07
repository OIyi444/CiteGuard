# CiteGuard V1 — History 删除与 Report 原型对齐

本页记录 `Version1` 后续获准的三个修改：Home/History 表格收紧、手动删除个人 Checking History，以及 Report 页面与原始 HTML prototype 对齐。它不是 Step 11 的既有能力，也不修改 O1–O3 算法、`checking-report-1.0`、Parsing Schema 或 MySQL schema。

## Home / History 紧凑行

`templates/home_placeholder.html` 和 `templates/history.html` 共用 `checks-table`、`record-actions` 样式。`static/css/home.css` 将普通数据格的上下 padding 从 20px 降到 9px，保留文字完整显示；长 filename 可以换行，窄屏允许表格横向滚动，不让按钮被压坏。Home 仍通过 `list_records(..., limit=5)` 只取当前 Session 账户最新五条，History 仍使用每页十条、数据库端分页。

## 删除确认与 MySQL transaction

每行 `View Report` 后有一个可聚焦的 Trash button。`static/js/history_delete.js` 只把该行真实 filename 和 POST URL 放进 `templates/_delete_history_dialog.html`，第一下点击不会修改数据库。Cancel 和 Escape 可关闭原生 `<dialog>`；关闭后焦点回到触发按钮。旧浏览器没有 `showModal()` 时，用原生确认框；拒绝同样不会提交。

`POST /history/<check_id>/delete` 在 `app.py` 转给 `backend/web/accounts.py:handle_delete_history()`。先确认 Session 对应的 StudentAccount，再用该 Session 的独立 `history_delete_csrf` token 核对表单。`backend/report_store.py:delete_record()` 在 transaction 中以 `check_id`、`student_id` 和 `FOR UPDATE` 锁定 owner 行。真实 MySQL 的 `CheckingReport.check_id` 外键**没有** `ON DELETE CASCADE`，所以按 child `CheckingReport`、parent `CheckingRecord` 的次序删除。任一步出错就 rollback；不存在或非本人记录返回 404。成功时才显示删除成功。Database 错误只显示普通失败信息，不泄漏 SQL 详情。

Home 成功后重新加载最新五条。History 成功后再计算当前账户记录数，若刚删掉末页最后一条，跳到新的最后一页。失败时回到原页并保留记录。删除请求始终是 POST；GET 不会执行删除。

## Report prototype 比较与取舍

已读取原始 `report.html` 和 `report-ieee.html`，包括内嵌 CSS、JavaScript 及 `shared.css`／`app.js` 链接，并核对 `preview-report.png` 与 `preview-report-ieee.png`。原型采用约 1350px 主内容宽度、三段文件信息卡、浅蓝 Summary 容器、红／橙／蓝图标卡、浅色 Findings 表头、分类色点、选中行和带独立标题的 Detail panel。现有 Report 先前已有三列与状态 badge，但文件卡、Summary 和详情层级较平，且底部多出长篇 “Matching and Crossref results” 展开列表。

本次在 `templates/_report_view.html`、`static/js/report.js`、`static/css/home.css` 复用上述视觉层级。Summary 数字、filename、style、date、Finding 和 SourceSpan 仍由真实 Report JSON 提供；原型里的模拟数据、搜索、导出、未接线导航及假字数没有带入。DOCX／PDF 使用同一 renderer，仅文件图标配色按实际类型变化。长 Reference 与 DOI 在详情卡中换行，Finding 预览保持紧凑；窄屏改为上下 panel。

原型的 “No exact match”、“Likely match”、“Crossref differs”等标签有些表达的是 issue type 或候选关系，不能直接当成检查置信状态。本系统继续以 `finding.state` 显示 Confirmed issue、Review required、Could not verify；问题名称另外显示。Crossref `NOT_FOUND` 仍是 Unverified。原型的红／橙／蓝图标和 Findings 色点仅表示 O1／O2／O3 类别，不改变状态。

底部 “Matching and Crossref results” **仅从网页移除**。`report.matching`、`report.verification`、O2 Detailed Findings 和后端 Developer Inspector 均保留；选中 Finding 的原文、位置、解释及可用 technical evidence 仍在右侧。即时 Report 和重开的 Saved Report 都调用同一 `renderReport()`。

## 验证与限制

自动测试包含 owner、CSRF、transaction 次序、rollback、删除后分页、modal 取消、Report 标签与 renderer。真实浏览器测试截图和完整命令／输出随审查 ZIP 提供。若复杂文档提取不可靠，原有 PARTIAL 与 Review Required 说明仍应保留。Prototype 是视觉参考，不构成算法 Ground Truth；不能把其示例数字或 badge 文案当作真实结果。
