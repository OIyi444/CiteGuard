# V1 Report、Citation Style 与 Crossref 修正记录

## 实际原因 / Root causes

- Report 的 `Review State` 标题在第三个 Grid 栏靠左，badge 却靠右；长 Reference 预览进一步压缩了栏位。新版共用同一 Grid 宽度，并将标题与 badge 对齐；列表预览最多显示 110 个字符，右侧 Finding details 保留原文全文。
- `example 02.docx` 的正文和四条 References 使用 APA author–year 格式。选择 APA7 时，实际得到 4 条独立 `ReferenceEntry` 和 8 次 `CitationOccurrence`。选择 IEEE 时，Step 3 只得到一条 `AMBIGUOUS` 合并记录，包含 Chen 与 Kim；该记录不应交给 Crossref。问题来自选错 Citation Style，并非 Crossref API 失败。旧 Saved Report 没有原文件，不能重新解析或追溯修正。
- `INSUFFICIENT_EVIDENCE` 原先在 Report 统一显示“资料不足”，掩盖了 `uncertain_reference_boundary`、source type 未确定或 Search 字段缺失等不同原因。现在使用现有 `reason` 给出对应说明；`NOT_FOUND` 仍只表示已经查询却未找到合适记录，`API_UNAVAILABLE` 表示请求不可用；两者均不是 confirmed invalid reference。`INELIGIBLE` 保留在 Verification 数据中，不产生错误 Finding。

## Citation Style Validation 的判定

`backend/citation_style_validation.py` 在现有 `process_document()` 后运行，复用 Step 4 Citation recognizers 和 Step 3 Reference 起点规则，无需第二次 Extraction。仅当 Extraction 为 `SUCCESS`、Reference Region 为 `FOUND`，且可靠正文至少有两处相反样式 Citations、文末至少有两条相反样式 References，同时选定样式没有对应证据时，才抛出 `CitationStyleMismatch`。`/check` 返回 422 和清楚的上传错误；Matching、Crossref 与 `save_report()` 尚未执行。证据不足、混合线索或 `PARTIAL` Extraction 不会被判成确定 mismatch。扫描已提取的 TextBlocks，时间复杂度约为 O(文字长度)。

## Report 与旧记录兼容

`checking-report-1.0` JSON、O1/O2/O3 内部映射、SourceSpans 和数据库记录未改。Report 页面隐藏 O1/O2/O3 前缀、成功保存提示、Processing 状态行、黄色统一通知、Next step 与 Technical evidence；Finding details 的原文、Source 与个别解释仍可见。保存失败提示仍保留。旧 Saved Report 只在显示时利用已保存的 Verification `reason` 改善笼统的 Crossref 文案，不修改历史 JSON。旧报告的错误 Citation Style 与合并 Reference 无法在没有原文件的情况下自动修复，用户需选正确样式重新检查。

## 验证与限制

- 修正前相关基线：93 passed。
- 实际 V1 仓库完整 Python：`python -m pytest -q tests --basetemp=<workspace path>`，配置测试专用 Flask/Google 环境变量后，**776 passed, 1 skipped, 29 subtests passed**。跳过的是需另外启用的真实 MySQL 手动测试。第一次缺少 `GOOGLE_REDIRECT_URI`，Google 测试出现 5 个环境配置错误；补齐后 `tests/test_google_auth.py` 为 **18 passed, 5 subtests passed**。
- 实际 V1 仓库相关 Python 测试：**56 passed**；新增的 Crossref 独立参考文献测试亦包含在最后一次完整回归中。
- Frontend：`node --test tests/frontend/*.cjs`，**21 passed**，包括 Saved Report、长文本、Finding 选择与 mismatch 错误显示。
- `CiteGuard_Chapter_2_V6.docx` 用 APA7 离线检查：`PARTIAL`、29 条 References、34 次 Citations；未改变此文件的 Parsing 结果。
- Crossref HTTP 情况使用 Mock 404、timeout 与现有测试，不声称这四篇文章的真实 Crossref 记录当前存在或不存在。
- 本轮浏览器工具拒绝打开本地预览文件；没有取得新版页面的真实浏览器截图。因此 CSS 栏位对齐仍需在实际网站按桌面及窄屏宽度做最终视觉确认。
