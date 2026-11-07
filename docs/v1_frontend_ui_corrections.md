# CiteGuard V1 — Frontend UI 修正说明

本页记录 `Version1` 基线后的 Home、History、Header 和 Checking Report 修正。它只说明本次 UI 与必要的查询变化；Step 0–11 checking 算法、`checking-report-1.0`、Parsing Schema 1.0 与 MySQL schema 没有改动。

## 1. Report 排版问题与修正

旧版 `static/css/home.css` 把整个 Report panel 设成 `overflow-wrap: anywhere`，Finding 行又用 `1fr 1.6fr 1fr` 三列。长 Reference 和 DOI URL 的 min-content 宽度参与 Grid 计算，Location 与 Review State 被挤成极窄列，所以 `page 2`、`Could not verify` 逐字换行，整行高度暴涨。

现在外层与 Finding 行都使用可缩小的 `minmax(0, …)`。Location 和 Review State 保留明确的最小宽度；Finding preview 有 `min-width: 0` 和单行省略。完整的可用 excerpt 仍在右侧 Detail panel，并只在那里对 DOI 等长文字用 `overflow-wrap: anywhere`。屏幕低于 900px 时左右两 panel 改为上下排列；低于 680px 时 Finding 行改为单列。没有设置固定行高，也没有隐藏 Review State。

`templates/_report_view.html` 保留 Location / Finding / Review State 三列。`static/js/report.js:renderReport()` 继续同时服务即时临时结果与 MySQL 保存报告。成功保存后，`static/js/home.js` 打开 `/report/<check_id>?from=home` 独立页面；用户返回 Home 会重新读取 Recent Checks。若保存失败，当前页仍显示临时 Report，并明确说明未保存。History 的 View Report 打开相同 `/report/<check_id>` renderer。

右侧 `renderFindingDetail()` 显示 Finding category、标题、Review State、Source location、可用的 citation 或 reference 原文、解释和下一步。内部 IDs 与原始 evidence codes 收在 Technical evidence 内，不作为学生首先看到的文字。若 Report JSON 没有某项证据，就不显示该项。

### Review State 语义

| Report JSON `finding.state` | UI badge | 含义 |
| --- | --- | --- |
| `CONFIRMED` | Confirmed issue | 现有检查结果有足够原文证据。 |
| `REVIEW_REQUIRED` | Review required | 需要人工对照原始文档。 |
| `UNVERIFIED` | Could not verify | 现有资料或外部服务不足，不能确认错误。 |

Finding 的 `issue_type` 是问题类别，和 `state` 分开显示。特别是 Crossref `NOT_FOUND` 的 `CROSSREF_NOT_FOUND` finding 仍是 `UNVERIFIED`；网页只说没有找到匹配的 Crossref record，不说 Reference 一定无效。

## 2. Recent Checks 和 History Pagination

`backend/report_store.py:list_records()` 共用同一条 owner-scoped SQL：`CheckingRecord` 与 `CheckingReport` JOIN、`WHERE r.student_id = %s`、先按 `chcecked_at DESC` 再按 `check_id DESC` 排序。Home 的 `handle_home()` 传 `limit=5`，只展示最新五条真实保存记录，并提供 View Report 与 View All。没有记录时显示准确空状态。

History 的 `handle_history()` 先用 `count_records()` 统计该账户有完整 Report 的记录，再以 `LIMIT 10 OFFSET …` 查询当前页。每页 10 条；页码最多显示当前页附近五个，Previous / Next 在边界禁用。没有记录时只有空状态，不显示虚假的页码。超出范围的正整数页返回 404。所有 Report 链接仍由 `/report/<check_id>` 在 SQL 中同时检查 `check_id` 和 Session `student_id`。

这两处读取会分别建立短期 Database connection。查询参数均通过 MySQL connector 的参数化占位符传入。网页表格中的 filename 与时间由 Jinja 安全输出，不来自 Figma mock data。

## 3. Header Navigation

`templates/_app_header.html` 移除 Avatar dropdown。Logo 是 Home link，Avatar 和 Username 各自是可用键盘访问的 Profile link，Logout 仍提交原有 POST 表单和确认对话框。History 从 Home 的 View All 进入；没有新增菜单或 Edit Profile。

## 4. 实际浏览器观察与限制

在本机开发 MySQL 的 disposable test accounts 上，浏览器验证了 0、1、5、12 条记录、两页 History、Previous / Next 边界、View All、直接 Profile links、Logout、跨账户 Report URL 返回 404、保存后返回 Home 更新 Recent Checks，以及保存报告重开。APA7 PDF 的四条 Crossref `NOT_FOUND` 显示为 Could not verify；APA7 DOCX 同时显示 Confirmed 与 Review required；IEEE DOCX/PDF 显示原始位置和多条 Finding。1280px 桌面下测试的 Finding 行约 61px，`documentElement.scrollWidth <= innerWidth`；560px 下 Report 左右 panel 纵向排列，没有横向溢出。

浏览器测试采用本地实际网页与可删除的测试账户。截图放在 review ZIP 的 `evidence/screenshots/`；这些测试资料不作为算法 accuracy 的 Ground Truth。Figma connector 在本轮达到读取额度，因此视觉核对以用户提供的最终 APA7/IEEE DOCX/PDF Report 截图为依据。页面结构、列、状态及选中行已对照；Summary card 图标和若干细部间距仍与缩略 Figma 稿有差异，不能宣称像素级一致。Figma 的示例数量、文件名和字数没有复制到真实网页。

完整测试命令、结果和 Git 状态见 review ZIP 的 `evidence/`。`Version1` tag 和它指向的 commit 不变；本次仅在其后提交修正。
