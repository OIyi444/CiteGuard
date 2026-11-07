# Step 9 Frontend UI（前端整合说明）

> 历史说明：以下记录的是 Step 9 当时的状态。Step 10 已接入 MySQL History 与保存报告，当前流程见 [Step 10 Guide](step10_mysql_history.md)。

**状态：**供独立审查的实现说明。[Figma CiteGuard-UI](https://www.figma.com/design/AZ4F8zmyyqyqp00NW7tW2S/CiteGuard-UI?node-id=0-1) 的 Report（`185:843`、`185:970`、`185:1097`）、History（`211:379`）和 Profile（`61:377`）页面为视觉参考；Home 保留现有上传布局。Step 0–8 的 Parsing、Matching、Checking Report 结果格式没有改动。

## 页面与文件

| 文件 | 实际职责 |
| --- | --- |
| `templates/home_placeholder.html` | Home 上传表单和同页 Report view。报告一开始隐藏，成功收到 `/check` 的 JSON 才显示。 |
| `templates/_app_header.html`, `_logout_dialog.html` | Home、Profile、History 共用导航和 POST Logout 对话框。 |
| `templates/profile.html` | 显示 `StudentAccount` 已有的 ID、username、email、created_at；不提供 Edit。 |
| `templates/history.html` | 显示真实的“尚未接入保存”状态，没有示例记录或假按钮。 |
| `static/js/home.js` | 验证所选文件和 style，以 `FormData` 携带 CSRF token 调用 `/check`，把返回的报告安全地放进页面。 |
| `static/js/navigation.js` | 共用 Logout 确认对话框；提交仍走原有 `POST /logout`。 |
| `static/css/home.css` | 现有 Home 样式及 Report、Profile、History 的响应式布局。 |
| `backend/web/accounts.py`, `app.py` | 新增受 Session 保护的 `GET /profile`、`GET /history`；`/check` 和认证路由不变。 |

## 数据流（Processing Flow）

1. 用户登录后，`GET /home` 验证 `student_id` 对应的真实账户，再渲染上传页和 Session CSRF token。
2. 用户选择 DOCX／selectable-text PDF 和 APA7／IEEE。`home.js:fileError()` 先检查扩展名、空文件和 10 MB；服务器仍执行真正的上传验证。
3. `home.js` 把文件、style、CSRF token 送到 `POST /check`。检查期间禁用输入并显示进度；失败时显示服务器消息。旧 `POST /upload` 的兼容响应不受影响。
4. `/check` 返回 Step 8 `report` dictionary。`home.js:renderReport()` 显示 O1/O2/O3 计数、processing status、findings、Matching 和 Crossref 列表。点击一项由 `renderFindingDetail()` 展示 excerpt、source location、rule ID、解释和建议；Back to Home 返回上传页。
5. 原文和账号资料都通过 Jinja 自动转义或 JavaScript `textContent` 显示，避免把上传文字当 HTML 执行。Report 只在当前页面内存中；离开或刷新后不会从 History 恢复。

`CONFIRMED`、`REVIEW_REQUIRED` 和 `UNVERIFIED` 直接沿用 Backend 结果。前端只改变展示形式，不重新判断 Citation／Reference 问题。`source_locations` 来自原有 SourceSpan 映射；DOCX paragraph index 目前仍直接显示原始 zero-based 值（UI-001），并未偷偷改动 Schema。

## 账号与 History

`_account_for_page()` 用 Session ID 查询 `StudentAccount`。不存在或已删除的账户会清除 Session 并跳转 Login；数据库暂时不可用时显示通用 503，不泄漏内部错误。Profile 只查询和显示已有字段，不读取密码 hash。History 复用账户验证，但目前不查询 CheckingRecord，因此不会伪造历史。

Step 10 需要在受保护的账号上下文中保存报告、关联 owner、读取该用户自己的记录，并决定保存期限和错误处理。Step 9 没有实现这些交易或数据库结构变更。具体 ownership 风险见 `KNOWN_ISSUES.md` 的 INT-001。

## 已知限制与测试边界

- `KNOWN_ISSUES.md` 的 UI-001、UI-002、UI-003 已记录并暂缓；Report 没有宣称修复这三项。
- Crossref 仍由 `/check` 的既有策略控制；前端不会自行请求 API，也不会把 `UNVERIFIED` 画成确认错误。
- 设计稿中演示性的 History 记录、Profile 编辑按钮及虚构统计没有进入实际产品。
- 自动测试覆盖受保护路由、真实字段、空状态、报告数据渲染、切换、恶意 excerpt 的纯文本展示及旧路由兼容。Mocked 测试不等于 live Google OAuth、SMTP 或真实浏览器的人工验收。
