# CiteGuard Backend Developer Guide（后端开发指南）

**Current status / 当前状态：**本指南说明已实现的 Step 0–11 及后续获准的 V1 功能修正。Step 8 组装 O1/O2/O3 Checking Report；Step 9–11 接入网页、MySQL 保存与测试；后续 V1 任务加入 History 删除／筛选和 Profile 的 Username／头像编辑。Step 7 只覆盖有足够证据的文字规则。整体准确率尚未由独立标注的 Ground Truth 验证。已批准的 FYP Problem Statement、Aim、Objectives 与 Scope 保持不变。

## 1. Backend Architecture（后端架构）

CiteGuard 有两个主要部分。`app.py` 负责 Flask 路由、Session、登录以及受保护的 `/upload` 和 `/check`；`backend/` 负责可独立测试的文档处理与报告整理。`db.py` 只为 Web 层提供 MySQL connection。`backend/document_processing.py`、`backend/checking_pipeline.py` 和 `backend/checking_report.py` 不依赖 Flask 或 MySQL，因此可以直接用本地 DOCX/PDF bytes 测试。

既有 `/upload` 保留旧的 extraction-only JSON 契约，仍先调用 `document_extraction.extract_document()`，再运行 structured Parsing；这是兼容旧调用者的双路径。新的 `/check` 则只调用一次 structured Parsing，并将 Matching、Consistency、Crossref、Textual Rules 汇入报告；Home 显示报告，Step 10 随后尝试写入 MySQL。上传原文件不会永久保存。两个入口的差别不能混淆。

## 2. Project Folder Structure（项目目录结构）

| 路径 | 实际职责 |
| --- | --- |
| `app.py`, `backend/web/` | Flask endpoints、本地和 Google 登录、账号关联、密码重设、上传。 |
| `db.py` | Web 层的 MySQL connection；Parsing 模块不导入它。 |
| `document_extraction.py` | 既有上传响应使用的文字提取。 |
| `backend/document_processing.py` | Step 0–4/5A 的 Flask 独立入口。 |
| `backend/parsing/` | Schema 1.0、DOCX/PDF Extraction、Reference 与 Citation Parsing。 |
| `backend/citation_reference_matching.py` | Step 5B Matching。 |
| `backend/citation_reference_consistency.py` | Step 5C Missing、Uncited、Duplicate 等 findings。 |
| `backend/crossref_verification.py` | Step 6 按需运行的 Crossref metadata comparison。 |
| `backend/textual_rule_checking.py` | Step 7 独立的 APA7/IEEE 文字规则 findings；不改变 Schema 1.0。 |
| `backend/checking_pipeline.py`, `backend/checking_report.py` | Step 8 一次 Parsing 的检查顺序与纯 Report Builder。 |
| `backend/report_store.py` | Step 10 MySQL transaction、History 列表及 owner 限定的保存报告读取。 |
| `backend/utils/` | 当前共用的 email 格式检查；不放 SQL 或 citation 算法。 |
| `tools/inspect_document.py` | 本地 Developer Inspection Tool。 |
| `tests/`, `docs/` | 自动测试、fixtures 和开发记录。 |

旧文件提到的 `citeguard/` 是历史 package 名称；当前 Python import 使用 `backend.*`。产品仍叫 CiteGuard，MySQL 名称也没有因 package rename 改变。

## 3. Processing Pipeline（文件处理流程）

调用 `process_document(data, filename, citation_style, document_id)` 时，`data` 是原始文件 bytes；`citation_style` 必须是用户选定的 `APA7` 或 `IEEE`。函数根据扩展名选 `extract_docx()` 或 `extract_pdf()`，验证提取结果，再依次执行：

1. `build_reference_parsing_result()`：用 `detect_reference_section()` 找 References 区域，再用 `segment_reference_entries()` 切成独立条目。
2. `parse_reference_metadata()`：读取每条 `ReferenceEntry` 中能可靠识别的作者、年份、标题、期刊等字段。
3. `detect_citations()`：在合适的正文 `TextBlock` 中找 `CitationGroup` 和 `CitationOccurrence`，返回已验证的 `ParsingResult`。
4. `/check` 或 Inspector 可调用 `check_document()`：只取得一次 `ParsingResult`，再运行 `match_citations()`、`check_consistency()`、`check_textual_rules()`；明确开启时才运行 `verify_references()`。最后 `build_checking_report()` 把既有结果转换成 JSON-compatible payload，不重新判断 citation。

代码执行时 metadata parsing 先于 citation detection；Step 编号表示开发阶段，不表示每次运行的时间顺序。每一步沿用同一批原文证据，没有再次从 `analysis_text` 猜测原文位置。

## 4. Important Classes and Data Models（重要数据模型）

`backend/parsing/models.py` 定义 Schema 1.0。`DocumentExtractionResult` 是提取阶段的结果；`ParsingResult` 是后续共享容器，包含文件信息、状态、`TextBlock`、Reference region、`ReferenceEntry`、`CitationGroup`、`CitationOccurrence` 和 diagnostics。`backend/parsing/validation.py` 在阶段边界检查 ID、状态及来源关系；建立 dataclass 本身不等于验证完成。

`TextBlock.raw_text` 保存提取的原文，`analysis_text` 可合并空白以便搜索。`OffsetMap` 把每个分析字符指回原文。`SourceSpan(block_id, start_offset, end_offset)` 使用从零开始、结束位置不包含在内的 raw-text 范围；例如 `[0:3]` 指向前三个字符。跨 block 的文字有多个 `SourceSpan`，不能假装成一个连续范围。`LogicalTextWindow` 只在有可靠位置关系时组合 block，并保留各自来源。DOCX 记录段落/表格逻辑位置；PDF 记录物理页及可用 geometry。DOCX 的 page number 不由此系统推测。

一个 `CitationGroup` 是整个表达式，例如 `(Lee, 2022; Tan, 2023)`；其中两个被引用作品是两个 `CitationOccurrence`。一个 `ReferenceEntry` 是参考文献列表中的一个原始条目，含边界状态和可选 `ParsedReference`。`ParsedField` 的 `PRESENT` 值必须有原文 `SourceSpan`；无法支持的字段保持缺失或 unresolved，不会凭空补值。

Step 5B 的 `MatchingResult` 为每个 occurrence 保存 `MatchDecision` 和可能的 `MatchCandidate`。Step 5C 的 `ConsistencyFinding` 保存 issue type、相关 ID、状态、理由及原文位置。Step 6 的 `ReferenceVerification` 保存 Crossref 路径、比较字段、状态和原文证据。这些结果都在 Schema 1.0 之外。

## 5. Important Functions（主要函数）

| Function | 输入与输出 | 为什么这样设计 |
| --- | --- | --- |
| `process_document()` | 文件 bytes、名称、style、ID → `ParsingResult` | 将完整本地 Parsing 与 Flask 分开，便于测试。 |
| `validate_parsing_result()` | `ParsingResult` → 验证或抛出 `ContractValidationError` | 防止无来源或跨对象错误的结果流入后续检查。 |
| `extract_docx()`, `extract_pdf()` | 文件 bytes/stream → `DocumentExtractionResult` | 格式相关的 Extraction 各自处理，输出共用 contract。 |
| `detect_reference_section()`, `segment_reference_entries()` | 提取结果/region → 区域、条目 | 先决定范围，再判断每条边界，避免混淆两个问题。 |
| `parse_reference_metadata()` | 已分段的 `ParsingResult` → 带 `ParsedReference` 的结果 | 字段只从所属 entry 提取并保留来源。 |
| `detect_citations()` | 已解析的正文 → citation groups/occurrences | 检测与 Matching 是不同判断，保留不确定性。 |
| `match_citations()` | `ParsingResult` → `MatchingResult` | 对应 citation 和 reference，但不直接宣称错误。 |
| `check_consistency()` | Parsing + Matching → `ConsistencyResult` | 依据覆盖范围判断 Missing、Uncited、Duplicate。 |
| `verify_references()` | `ParsingResult` → `CrossrefVerificationResult` | 仅按需查询可核对的期刊资料，不影响本地判断。 |
| `check_document()` | 文件 bytes、style、ID → report dictionary | 一次 structured pass；默认离线，Flask 启用符合条件的 Crossref 查询，不设每份文件六次上限。 |
| `build_checking_report()` | Parsing、Matching、Consistency、Verification、Textual → report dictionary | 只统一字段、来源与计数，不重复实现 O1/O2/O3 规则。 |

## 6. DOCX/PDF Extraction（文字提取）

`backend/parsing/docx_extractor.py:extract_docx()` 在 `python-docx` 读取前检查 DOCX ZIP 安全限制，按正文顺序遍历段落、表格及嵌套表格；超链接和 run 的文字也按原顺序重建。普通图片产生 `INFO` diagnostic，仍可保持可靠文字的 `SUCCESS`；可能含未提取文字的对象会警告或使结果 `PARTIAL`。不做 OCR，也无法从 DOCX 推断真实页码。

`backend/parsing/pdf_extractor.py:extract_pdf()` 使用 PyMuPDF 读取 selectable text；`extract_pdf_with_geometry()` 另返回 `PdfGeometryIndex`，把 raw offset 对应到字符方框。PDF 的多栏、重叠及倒序坐标可能使 Reading Order 不确定。轻微字体边框相交不等于真正文字重叠；真正受影响的 block 才带 `OVERLAPPING_TEXT`。安全 block 内的 citation 仍可用，跨 block 组合则需更严格的 geometry。图片只报告，图片内文字不提取。

两种 extractor 都保持 raw text、`SourceLocation` 和 `OffsetMap`。这让后续 finding 可指出原文位置，但不能保证复杂布局的每个字符都完整恢复。

## 7. Reference Detection and Segmentation（参考文献检测与分割）

`reference_section_detector.py:detect_reference_section()` 同时考虑 heading、附近书目文字、Table of Contents、appendix、后续章节边界和 PDF 质量。`FOUND` 表示有足够区域证据；`CONFIRMED_ABSENT` 需要完整提取才能确认没有；多个可信候选或不可靠 Reading Order 会保持 `AMBIGUOUS`。

`reference_entry_segmenter.py:segment_reference_entries()` 只处理已确定 region 的 SourceSpans。IEEE 的 `[1]` 等编号是强起点；APA 需要作者日期证据，并结合独立 block 与上一条是否完整。Unicode 姓氏、长作者列表、`n.d.-a` 和组织作者可能被识别；证据弱的边界会是 `AMBIGUOUS`，不会把每个段落直接当新条目。真实 Chapter 2 DOCX 曾逐条核对 29 个 entries；这不是跨所有文件的准确率证明。

## 8. Citation Detection（文内引用识别）

`citation_detector.py:detect_citations()` 在 References 截止点前扫描正文。`_apa_parenthetical()` 处理括号式作者日期，`_apa_narrative()` 处理 `Smith (2022)` 这样的叙述式引用；`_ieee()` 处理 `[1]`、组合编号和有限范围。它还检查上下文，避免把普通编号、图表标签或书目文字都算成确认 citation。遇到来源不可靠或语境含糊时，保留 diagnostic 或 `AMBIGUOUS`，不会为增加数量而强行识别。

## 9. Metadata Parsing（文献信息提取）

`reference_metadata_parser.py:parse_reference_metadata()` 在每个已分段的 entry 内运行 `_apa()` 或 `_ieee()`。APA 读取可支持的作者、日期、作品标题、来源、卷期页、DOI/URL；IEEE 从原文引号标题、期刊及卷期格式寻找字段，并避免把 access date、URL 或 DOI 中的年份当发表年份。内部 `_SourceMap.field()` 只有在找到原文 SourceSpans 时才建立 `PRESENT` 字段。未知来源类型或不可靠字段保留 `PARTIAL`/`UNRESOLVED`，不调用 Crossref 补写本地 metadata。

## 10. Citation–Reference Matching（引用匹配）

`citation_reference_matching.py:match_citations()` 对每个 occurrence 给一个 decision。IEEE `DIRECT` 要求编号和可信 reference 边界一致；APA `DIRECT` 要求可支持的作者与日期一致。`_progressive_reason()` 只处理有限的重音、姓氏 particle 或组织缩写差异，可能得到 `PROBABLE`。多个候选是 `AMBIGUOUS`；边界、日期或正文来源不可靠可为 `UNRESOLVED`，候选及 SourceSpans 仍留下供人工检查。`UNMATCHED` 本身不是确认 Missing Reference。

## 11. Step 5C Consistency Checking（一致性检查）

`citation_reference_consistency.py:check_consistency()` 利用 Parsing 与 Matching 的证据。Missing Reference 只在提取和 References 覆盖可靠时确认；重复的同一 IEEE 编号或 APA 作者日期可合并为一项 finding，同时保留全部 occurrence IDs 和位置。Uncited Reference 需要确认没有可靠或可能的 citation 关联；已经是 ambiguous candidate 的 entry 不会再收到重复的 potential-uncited 警告。Duplicate Reference 使用相同 DOI、足够完整的作者/日期/标题或准确原文证据；仅同作者同年份不够。IEEE 编号冲突单独表示，不删除任何 entry。

目前 duplicate 比较按参考条目两两检查，R 条条目约需 O(R²) 次比较。对已测试的学术文档规模，这是直接而容易核对的方案；没有测量证据支持在此加入复杂索引。

## 12. Step 6 Crossref Verification（外部资料核对）

`crossref_verification.py:verify_references()` 仅在明确调用时查询 Crossref。可信边界的期刊文章可用 DOI lookup；没有 DOI 时，search 需要足够的标题、作者、年份和期刊资料，最多检查前三个返回项。它比较本地与 API 字段，返回 `CONSISTENT`、`POSSIBLE_MISMATCH`、`AMBIGUOUS`、`NOT_FOUND`、`INSUFFICIENT_EVIDENCE`、`INELIGIBLE` 或 `API_UNAVAILABLE`。没有 Crossref 记录或 API 暂时不可用不等于文献错误。

HTTP 429/5xx 的 `_request()` 最多尝试三次。有效 `Retry-After` 秒数或 HTTP-date 优先于较短 backoff；单次查询的 retry sleep 总预算为三秒。若服务器要求更久，返回 `API_UNAVAILABLE`，不会提前重试。同一轮中终止性的 429 也阻止新的 uncached 请求。Verifier 对同一轮相同 DOI/query 使用缓存，并按 Crossref 响应节奏串行请求。函数保留可选的 `max_api_requests` 参数供调用方或测试明确设置；当前 Flask `/check` **不传入**这个预算，不再以六次请求作为完成条件。真实文档内容不会整份送到 Crossref；本地结果不因 API 回应而被改写。请参阅 [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)。

## 13. Step 7 Textual Rule Checking（文字规则检查）

`backend/textual_rule_checking.py:check_textual_rules()` 接收 Step 0–5A 的 `ParsingResult` 和 Step 5B 的 `MatchingResult`，返回独立的 `TextualRuleResult`，不会修改 Schema 1.0。一个 `TextualRuleFinding` 包含 rule ID、Citation 或 Reference ID、原文、`SourceSpan`、原因，以及 `CONFIRMED` / `REVIEW_REQUIRED`。相关规则与官方来源见 [Textual Rule Coverage Matrix](TEXTUAL_RULE_COVERAGE_MATRIX.md)。

处理顺序：先验证输入结构，再查看 Step 4 已识别的 CitationGroup / CitationOccurrence；APA 检查两作者的 `&` / `and`，但只有 Step 5B 唯一可靠地匹配到两名作者的 ReferenceEntry 才确认，其他情况需人工复核。IEEE 检查数字范围和将多个编号挤在同一方括号的写法。接着只对 Step 5A 可靠分类为 journal article 的 ReferenceEntry，检查 APA date 后句点、IEEE Reference 末尾句点，以及在 pages/year 都有可靠 SourceSpan 时的字段顺序。IEEE 的裸 DOI 仍需末尾句点，URL 结尾则例外。每条规则使用原始文字与 SourceSpans；不重新检测 citation，也不查询 Crossref。局部不安全的 block 被跳过，边界含糊的 reference finding 降为 `REVIEW_REQUIRED`。同一 citation group 的同一问题只报一次，并保留全部相关 occurrence IDs。

这种按现有结构逐项检查的方式大致为 O(C + R)，C 是 citation 数量，R 是 reference 数量。它简单、可追溯；代价是完全未被 Step 4 识别的错误引用通常无法确定属于 citation，因此不会被硬判为违规。它不检查 visual formatting，也不是完整 APA/IEEE 风格校对或已验证 accuracy。

## 14. Step 8 Unified Checking Report（统一检查报告）

`backend/checking_pipeline.py:check_document()` 收到文件 bytes、filename、用户选择的 style 和 ID 后，只运行一次 `process_document()`；随后调用现有 Step 5B、5C、7 和可选 Step 6。`backend/checking_report.py:build_checking_report()` 是纯转换函数：验证所有输入属于同一文档，把 SourceSpans 映射成 DOCX 段落或 PDF 物理页，限制原文摘录长度，并返回可 `json.dumps()` 的 dictionary。详见 [Step 8 报告契约](checking_report_step8.md)。

报告区分 `CONFIRMED`、`REVIEW_REQUIRED`、`UNVERIFIED`。Step 5C 的重复 Missing citation 已聚合为一项；报告的 `unique_missing_references` 计这类 finding，`missing_reference_occurrences` 计其中不同的 citation IDs。`DIRECT`／`PROBABLE` Matching 是可查看的结果，不当成错误。含糊关联由现有 Step 5C finding 表示，不再按 MatchDecision 重复报一次。Crossref `NOT_FOUND` 或 `API_UNAVAILABLE` 只算未验证，`POSSIBLE_MISMATCH` 需人工核对，不是确认错误。Step 7 finding 保留 rule ID；缺少 SourceSpan 的 confirmed finding 降为 review。

受保护的 `POST /check` 共用上传限制及 CSRF，返回当前请求的 JSON report。Step 10 在报告建立后尝试一次双表 transaction；`saved:true` 带 `check_id`，Home 收到后打开独立的 `/report/<check_id>`。数据库不可用时 `saved:false` 仍带临时报告，Home 在当前页面显示以免结果丢失。旧 `/upload` 的 extraction-only JSON 不变。Inspector 的 `--report` 默认离线；只有 `--verify-crossref` 才发 API 请求。

## 15. SUCCESS / PARTIAL / FAILED and Other Statuses（状态为何重要）

| 状态 | 实际含义 |
| --- | --- |
| Extraction `SUCCESS` | 已支持的文字可靠提取；仍可能有普通图片的 INFO 通知。 |
| Extraction `PARTIAL` | 有可用文字，但某些内容或 Reading Order 不确定；不能据此确认遗漏的 citation/reference 不存在。 |
| Extraction `FAILED` | 无可用于后续 checking 的提取文字。 |
| Region `FOUND` / `CONFIRMED_ABSENT` / `AMBIGUOUS` | 分别是有证据找到、在完整覆盖下确认不存在、或边界尚不确定。 |
| Entry `AMBIGUOUS` | 某条 reference 的起止证据不足。 |
| Match `UNRESOLVED` / `AMBIGUOUS` | 可能有候选，但不足以确认唯一可靠对应。 |
| Finding `REVIEW_REQUIRED` | 只能提示人工复核，不应当作确认错误计数。 |
| Textual rule `CONFIRMED` / `REVIEW_REQUIRED` | 分别是局部来源及边界足以支持该文字规则问题，或需人工确认。 |

这些状态让代码表达“知道什么、仍不知道什么”。Passing tests 只证明指定测试情景工作，不能等同所有 APA/IEEE 文档的 100% accuracy。

## 16. Developer Inspection Tool（开发测试工具）

从含 `app.py` 的项目根目录运行，Inspector 默认只在终端显示结果，不保存原文：

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --findings
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --matches --reference ref000001
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --textual-rules
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --report
```

`--group`、`--occurrence`、`--match`、`--finding`、`--textual-rule` 可按 ID 查看证据。`--textual-rules` 展示全部 Step 7 findings，`--report` 展示统一结果。只有 `--verify-crossref` 才会发 API 请求；显式给 `--json OUTPUT_PATH` 写 Schema 1.0 JSON，`--report-json OUTPUT_PATH` 则写 Step 8 报告。详细命令见 `tools/README.md`。

## 17. Known Limitations（已知限制）与术语

- 只支持 DOCX 与 selectable-text PDF、单一用户所选 APA7 或 IEEE style；扫描页、图片文字、OCR 和混合 style 不支持。
- DOCX 没有可靠页码；复杂 PDF 多栏、表格或 font 编码可能留下 Reading Order 或字符不确定性。后续 V1 修正已在真实 Interim Report PDF 中找出 31 条 ReferenceEntries；整体提取仍是 `PARTIAL`，其中 9 条 entry 边界保持 `AMBIGUOUS`，不能当作可信文献送 Crossref。
- 旧 `/upload` 为兼容性仍执行 legacy 与 structured 两次提取；新 `/check` 走单次 structured pass。已保存报告可在 History 重开；若 `saved:false`，当前页面的临时报告刷新后仍会丢失。
- 规则型 parser 可能漏掉特殊写法；Crossref 资料也可能缺失或存在变体。独立标注文档的整体 accuracy 尚未验证。
- Step 7 目前只实现 Coverage Matrix 中证据充足的文字规则子集；严重写错而未被 Step 4 识别的表达式不会被当成 confirmed violation。

**简短术语表：**`dataclass` 是主要保存字段的 Python Class；`Enum` 是固定状态集合；`provenance` 是结果对应的原文证据；`diagnostic` 是处理过程的技术提示；`SourceSpan` 是原文 block 和字符范围；`OffsetMap` 是分析文字到原文的逐字符映射；`candidate` 是有可能对应、尚未必然确认的 ReferenceEntry。

## 18. Step 9 Frontend UI（网页整合）

`templates/home_placeholder.html` 保留 Home 上传区，并在未保存时提供临时 Report view；保存成功的报告则使用 `/report/<check_id>`。共用画面和 `renderReport()`／`renderFindingDetail()` 分别在 `templates/_report_view.html` 与 `static/js/report.js`，即时和已保存报告共用 renderer。用户文字始终用 `textContent` 放入 DOM，不当成 HTML。`GET /profile` 读取现有 `StudentAccount` 字段；V1 后续单独授权的 `POST /profile/username` 更新 Username，`GET/POST /profile/picture` 读取或替换头像，Email 仍只读。头像校验与私有储存在 `backend/web/profile_assets.py`，前端预览在 `static/js/profile.js`；详见 [V1 Profile 编辑说明](V1_PROFILE_USERNAME_AVATAR.md)。`GET /history` 列真实的保存记录。共用页头和 Logout 对话框分别在 `templates/_app_header.html`、`templates/_logout_dialog.html`。Step 9 原始界面说明见 [Step 9 Frontend Guide](step9_frontend_ui.md)，Step 11 当时的问题清单见 [Known Issues](KNOWN_ISSUES.md)。

## 19. Step 10 MySQL History（报告保存和账户权限）

`backend/report_store.py:save_report()` 收到 Session `student_id` 与 Step 8 report dictionary，先确认 StudentAccount 存在，再在**同一 transaction** 插入 `CheckingRecord` 和 `CheckingReport`；失败则 rollback。现有数据库时间列名为 `chcecked_at`，本次没有改 schema。`list_records()` 只列当前账户有完整报告的记录；`get_saved_report()` 的 SQL 同时限制 `check_id` 与 `student_id`，其他账户的 URL 返回 404。`GET /report/<int:check_id>` 直接读取 JSON，不重新运行 Extraction、Crossref 或 checker。详细 SQL、失败反馈、UTC 时间假设和真实 MySQL 测试见 [Step 10 Guide](step10_mysql_history.md)。

## 20. Step 11 Testing 与 Report Display 修正

Step 11 没有改 Parsing Schema 1.0、Citation Detection、Matching 或 Consistency 算法。`backend/report_store.py:get_saved_report()` 在从 MySQL 读出报告后，调用 `_valid_report_payload()` 检查当前 `checking-report-1.0` 必需的嵌套字段、列表项目和 source-location offset。原因是旧报告 JSON 即使顶层齐全，内部缺失也可能让 `renderReport()` 出错。坏报告触发 `SavedReportInvalid`，Flask 返回通用 503；不会把损坏内容交给网页，也不修改数据库。这个验证只检查可安全渲染的结构，不声称重新证明每项 Finding 的学术正确性。

`static/js/report.js:sourceLocation()` 把 DOCX 的 zero-based paragraph index **仅在显示时**加一；PDF 的 physical page number 不变。`sourceLocations()` 将重复的同页标签压缩为一次展示，原始 SourceSpans 和 Citation IDs 仍在报告中。Finding 列表增加原文 excerpt，方便分辨 `[1]` 和 `[2]` 等同名问题；原文使用 `textContent`，避免被解释成 HTML。详情仍有完整 excerpt、Source 位置、相关 IDs 与证据。`PARTIAL` 时 Report 提示只覆盖可靠提取的文字，并列出已有 Diagnostics；Crossref 的 request budget、API unavailable、no record、insufficient evidence 和 ineligible 都有不同说明，不把未验证项目称为确认错误。

本节记录 **Step 11 当时** 的显示状态；其后 V1 已把 Home 改成真实 Recent Checks，并移除标准报告中的诊断横幅及未能核实的独立 Crossref 行。原始测试结果、FYP Test Case 表和当时无法执行的外部服务验证仍见 [Step 11 System Testing](step11_system_testing.md)。

## 21. V1 Frontend UI 修正：Recent Checks、Pagination 与 Report

`backend/report_store.py:list_records()` 现在可以通过 `limit` / `offset` 执行有界、按账户过滤的查询；`count_records()` 提供 History 总数。`backend/web/accounts.py:handle_home()` 取最新五条已保存检查，`handle_history()` 每页取十条，页码依据真实总数生成。`get_saved_report()` 的 Session owner 检查没有放松。

`templates/_app_header.html` 的 Logo、Avatar、Username 分别直接连接 Home 和 Profile，不再有 Avatar dropdown。`templates/home_placeholder.html` 显示 Recent Checks 和 View All；`templates/history.html` 显示真实 Previous / page numbers / Next。成功保存的 `/check` 结果打开独立 `/report/<check_id>`；临时未保存报告仍留在 Home 以免丢失。两种 Report 使用同一个 `static/js/report.js` renderer。

Report 的根本排版问题来自长 Reference/DOI 文字影响 Grid 的 min-content 宽度。`static/css/home.css` 用 `minmax(0, …)`、有界的 Location/Review State 列以及可截短的 Finding preview，完整可用文字留在 Detail panel。`finding.state` 独立映射 Confirmed issue、Review required、Could not verify；Crossref `NOT_FOUND` 仍是 Unverified，不当作已确认的文献错误。修正细节、浏览器观察和剩余视觉差异见 [V1 Frontend UI Corrections](v1_frontend_ui_corrections.md)。

## 22. V1 History 删除与 Report prototype 对齐

Home／History 现在有紧凑行与手动 Trash button。点击先打开确认 dialog；真正删除由带 Session CSRF token 的 POST 请求执行。`backend/report_store.py:delete_record()` 在同一 MySQL transaction 中先删 `CheckingReport`，再删当前账户的 `CheckingRecord`，因为真实外键没有 cascade。删除末页最后一条后，History 会跳回有效页码。Report 底部的冗余 Matching/Crossref 列表已从网页移除，后端结果和 O2 Finding 不受影响。详情卡及 Summary 的布局参考原始 APA7／IEEE HTML prototype，Review State 仍由真实 Report JSON 决定。完整流程与限制见 [V1 History Delete and Report UI](v1_history_delete_report_ui.md)。

## 23. Current V1 Web Behaviour（当前 V1 网页行为）

**History filters / 历史筛选：**`backend/web/accounts.py:_history_filters()` validates an optional APA7/IEEE style and UTC date. `backend/report_store.py:_record_where()` supplies the same parameterised owner/style/date condition to `count_records()` and `list_records()`; each page contains up to ten newest records, ordered by timestamp and `check_id`. The native date input is limited to the current UTC date; `static/js/history_filters.js` submits the filters. / 筛选与页数使用同一账户及日期条件，删除后会重新计算有效页码。

**Profile / 个人资料：**`backend/web/accounts.py` checks the signed-in student before changing Username or avatar. `backend/web/profile_assets.py:save_avatar()` verifies image content, removes source metadata and saves a centred square WebP image in the private instance avatar directory. `static/js/profile.js` provides the inline edit and preview; Email is display-only. / Username 更新不改变 `student_id`，既有报告仍归属同一账户。

**Report presentation / 报告呈现：**`static/js/report.js:renderReport()` filters standalone Crossref lookup limitations from the **visible** findings, counts only the remaining rows in the three summary cards, and retains the original findings and verification data in the stored JSON. A genuine Crossref metadata difference and supported O1/O3 issue remain visible. The list shows a concise excerpt and a finding-type tag; selecting a row calls `renderFindingDetail()` for full relevant text and source location. / 网页隐藏单纯无法核实的提示，不删除后端证据，也不把失败查询算成验证成功。成功的 Direct Match 不被当作问题行。

**Processing state / 处理状态：**`static/js/home.js` validates the file and selected style, then shows a modal processing dialog while `POST /check` is pending. It disables repeat submissions and restores controls after a response or failure. A browser-level leave warning is advisory, not a guarantee that navigation can be prevented. / 处理中的遮罩不会显示虚构的进度百分比。
