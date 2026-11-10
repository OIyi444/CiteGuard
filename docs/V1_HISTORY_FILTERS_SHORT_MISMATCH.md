# CiteGuard V1 — History Filters and Short Style Mismatch Message

**Status:** Targeted V1 UI and History query change for review. No checking algorithm, report, Crossref, database schema or authentication change.

## Home / Citation Style 提示

`CitationStyleMismatch` 原本把同一件事解释成三句话，因此 Home 的错误行过长。现在保留原有 `Citation Style Mismatch:` 前缀及检测条件，只缩短给学生看的文字：

> Citation Style Mismatch: This document appears to use IEEE, but APA 7th Edition was selected.

反向情况会自动替换为 `APA 7th Edition` 和 `IEEE`。`static/js/home.js` 仍以该前缀识别错误，位置仍在 Citation Style / Check 行下方；正确样式及证据不足时的处理方式没有变化。

## History / 筛选设计

`templates/history.html` 的右上方加入 `All Styles / APA 7th Edition / IEEE` 和原生 HTML `date` 输入。可点击日期字段或 SVG Calendar 图标打开浏览器的 Date Picker；选定 style 或 date 时提交 GET 表单并回到第一页。`Clear date` 保留当前 style。浏览器决定输入框实际显示的本地日期格式；服务器用 `YYYY-MM-DD` 传递日期参数，并按现有 History 时间的 **UTC 日期**比较。

`backend/web/accounts.py` 只接受 `APA7`、`IEEE` 和真实的 ISO 日期。`backend/report_store.py` 在 MySQL 中先限定当前 Session 的 `student_id`，再附加 style 与半开 UTC 日期区间。`count_records()` 与 `list_records()` 共用同一 WHERE 条件，所以总页数与当前页不会采用不同筛选。查询仍使用参数化 SQL、`LIMIT/OFFSET` 以及原来的时间和 `check_id` 稳定排序。没有加载全部记录再在浏览器中隐藏。

页码链接保留 style/date；筛选后没有记录时显示专用空状态。`View Report` 的 ownership 检查不变。Delete 确认表单带回 style/date；成功删除后按**筛选后的**剩余记录数调整末页，失败时保留筛选和原记录。Home Recent Checks 使用原来的不筛选查询。

## Verification / 验证

基线：相关 Python 测试 33 passed；前端 26 passed。新增测试先复现旧行为（14 failed），修改后执行：

| Command | Actual result |
| --- | --- |
| `node --test tests/frontend/*.cjs` | 28 passed |
| `python -m pytest -q -p no:cacheprovider --tb=short tests/test_v1_ui_routes.py tests/test_history_delete_v1.py tests/test_citation_style_validation_v1.py tests/test_report_store_step10.py tests/test_history_step10.py` | 78 passed |
| `python -m pytest -q -p no:cacheprovider --tb=short` | 796 passed, 1 skipped (201.90 s) |

第一次完整回归有 2 项失败，原因是旧测试仍要求已删除的 `Please choose` 长句；更新断言后重跑为上述结果。完整测试设置了现有可选 Chapter 2 PDF 路径和测试用 Google 环境值，未声称跳过项已执行。

另外以**只读**方式连到本机现有 MySQL，检查一位有记录账户的 History：总数 14、单 style 8、单日期 13、两者组合 7；组合查询返回 7 条且 style/日期都符合条件，受保护的 Flask `/history` 路由返回 200 并显示 7 个 `View Report`。这是当前数据库的一个快照，不是 UI 浏览器测试，也没有执行删除。

ZIP 解压后，前端 28 项仍通过；使用仅供测试的 `SECRET_KEY` 和 Google 环境值运行上述定向 Python 命令，78 项通过。ZIP 不包含真实 `.env`，因此未设置测试 `SECRET_KEY` 时 Flask 的导入保护会按设计拒绝启动。

真实 Chrome 窗口的 Computer Use 检查被工具停止，因为它无法可靠确认当前页面 URL。因此本次没有真实浏览器截图或可声称通过的视觉验收；原生 Date Picker 外观和窄屏布局需要在独立复核时用浏览器确认。Date Picker 显示格式由浏览器 locale 决定，查询和列表都按同一个 UTC 日历日筛选。
