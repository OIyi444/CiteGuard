# Step 8 Checking Report（统一检查报告）

> 历史说明：本文件保留 Step 8 当时尚未持久化报告的设计与测试证据。Step 10 已接入保存及 History，当前行为见 [Step 10 Guide](step10_mysql_history.md)。

**状态：**已实现供本轮技术复核；本报告不是独立 Ground Truth 的准确率证明，也未写入 Checking History。Parsing Schema 1.0、已批准的 O1/O2/O3 和单一 APA7／IEEE 选择保持原样。

## 1. 输入、流程与边界

`backend/checking_pipeline.py:check_document(data, filename, citation_style, document_id, ...)` 接收上传 bytes，只调用一次 `process_document()`。它依序使用现有 `match_citations()`、`check_consistency()`、`check_textual_rules()`；Flask `/check` 明确启用 `verify_references()`，Inspector 只有 `--verify-crossref` 才启用。最后 `backend/checking_report.py:build_checking_report()` 接收这些现成对象，只做**表示和计数**，没有第二份 Citation/Reference 检测算法。

旧 `POST /upload` 保留 extraction-only response contract，历史上会执行 legacy 加 structured 两条提取路径。新的 `POST /check` 走一次 structured pass；Home 的 Check 按钮使用这个 route。两者共用 Session、CSRF、style、multipart 和 10 MB 限制。Structured PDF path 补上现有 500 页上限，以免单次处理入口放宽旧的上传规则。扫描／image-only PDF 不会凭空生成 Citation。

## 2. JSON report contract

`build_checking_report()` 返回普通 dictionary，可直接 `json.dumps()`，也适合以后存放在既有 `CheckingReport.report_payload` JSON column；本阶段**没有写入**该表。主要字段：

| 字段 | 含义 |
| --- | --- |
| `schema_version` | `checking-report-1.0`；与原来的 Parsing Schema 1.0 分开。 |
| `document` | filename、DOCX/PDF、用户选的 style、UTC timestamp、Extraction 与 Reference Region 状态、page count。 |
| `diagnostics` | Extractor/Parser 的技术提示；不是 confirmed citation 错误。 |
| `summary` | ReferenceEntry／CitationGroup／CitationOccurrence 数量、Confirmed／Review Required／Unverified 总数及 O1/O2/O3 分项；Missing 的 unique issues 和 affected occurrences 分开。 |
| `matching` | 每个 CitationOccurrence 的 `DIRECT`、`PROBABLE`、`AMBIGUOUS`、`UNRESOLVED` 或 `UNMATCHED`；保留 Citation date、候选 Reference ID/date、匹配理由及两侧证据位置。成功匹配不算 issue。 |
| `verification` | 每条 Reference 的 Crossref status、是否真的请求、DOI 候选、field comparisons 和来源位置；`INELIGIBLE` 保留但不算错误。 |
| `findings` | 统一 `rf...` ID、原模块 finding ID、objective、issue type、state、相关 citation/reference IDs、rule ID（O3）、短原文摘录、解释、人工复核建议及所有 SourceSpans 的位置。 |

`source_locations` 保留每段 `block_id` 和 raw-text `[start_offset, end_offset)`，以及 DOCX paragraph/logical path 或 PDF physical page。它不包含整个 `TextBlock` 原文或 PDF 的全部 geometry。摘录最多 240 个字符；Report Builder 不保存文件 bytes、全文或 MySQL records。使用 `textContent` 在 Home 显示摘录，避免学生文档里的 HTML 被执行。

## 3. 计数与状态规则

Report Builder 每个 Step 5C finding 生成一个 O1 或 O2 report finding；`CITATION_REFERENCE_UNCERTAIN` 属于 O2，MatchDecision 本身只进入 `matching` 列表，不再产生第二个相同问题。Step 7 finding 属 O3。Crossref `CONSISTENT` 是成功结果而非 issue，`POSSIBLE_MISMATCH`／`AMBIGUOUS` 是 `REVIEW_REQUIRED`，`NOT_FOUND`／`API_UNAVAILABLE`／`INSUFFICIENT_EVIDENCE` 是 `UNVERIFIED`，`INELIGIBLE` 仅作为不适用状态展示。Report Builder 不把 API 故障、未找到记录或没有充分 metadata 宣称为参考文献错误。

例如 `[1]` 在正文出现两次，而完整提取确认没有 References：Step 5C 产生一个 `MISSING_REFERENCE` finding，内含两个 Citation IDs 和两个来源位置。报告的 `unique_missing_references = 1`，`missing_reference_occurrences = 2`。若 Reference 边界或 Citation Extraction 不确定，Step 5C 会给 `REVIEW_REQUIRED`，报告不会把它升级。一个 Reference 同时有文字标点问题及 Crossref 字段差异属于两种不同问题，不会仅因 Reference ID 相同而合并。

`CONFIRMED` 需要能回到原文的 SourceSpan；若输入 finding 缺少该证据，报告降为 `REVIEW_REQUIRED`。`PARTIAL` Extraction 保留可核对的安全文本，但无法确认未提取部分没有 Citation。ReferenceRegion `AMBIGUOUS` 也不能支持确定的 Missing／Uncited 结论。报告里的 `processing_status` 保留 Extraction 原状态，Crossref 的不可用另在 O2 显示，不能覆盖本地 O1/O3 结果。

## 4. Crossref 与 privacy

`verify_references()` 仅传 DOI 或受长度限制的已解析书目字段，不上传学生整份文件。Step 6 原有单请求 timeout、Retry-After 和重试预算仍在；Step 8 额外给整次 `/check` 或 Inspector 明确验证设定最多 **6 次实际 HTTP 调用**。超过后，未尝试的 eligible reference 取得 `API_UNAVAILABLE` 和 `crossref_request_budget_exhausted`，不会被显示成错误。这个同步上限保证请求次数有限，但在网络极慢时仍可能等待多次请求 timeout；真正异步的验证属于以后另行设计的性能工作。

`POST /check` 只把 report 返回给当前已认证、CSRF 已通过的请求；成功响应带 `Cache-Control: no-store`。没有 GET report ID，也没有把 report 放进 Cookie／Session 或写入 CheckingRecord／CheckingReport。现有数据库只读检查确认 `CheckingReport.report_payload` 是 JSON column；具体存储 transaction、owner access、保留期限和完整 History UI 在本阶段范围之外。

## 5. 使用与限制

Home 页面 Check 后显示当前报告的状态、O1/O2/O3 数量、Matching/Crossref 状态及逐条 findings；刷新页面后该临时结果不会自动恢复。Developer Inspector 可用 `--report` 在终端查看，或显式用 `--report-json PATH` 输出可编辑／可分析的 JSON；两者默认离线。`--verify-crossref` 才请求网络。

现有 Step 4 未识别的 citation、Step 5A 无可靠 metadata 的参考文献、复杂 PDF Reading Order 或图片中的文字仍可能没有 confirmed finding。报告只呈现当前可支持的证据；它不是完整 APA/IEEE 规则验证，也没有经过独立标注文档验证总体准确率。运行命令与本轮实测结果见审查包的 `TEST_RESULTS.md`。
