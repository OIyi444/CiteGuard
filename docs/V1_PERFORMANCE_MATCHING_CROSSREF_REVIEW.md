# CiteGuard V1 — Performance, Matching and Crossref Review

Status: targeted implementation review, 2026-11-08. 本文记录实测结果，不是引用识别准确率的 Ground Truth 评估。

## 测试对象与方法

- Small：`tools/manual_test/example 01.docx`，IEEE，37,963 bytes。
- Medium：`tools/manual_test/example 14.pdf`，IEEE，1,134,254 bytes。
- Large：`tests/fixtures/phase2/Interim_Report_Ambiguous.pdf`，APA7，2,996,823 bytes；SHA-256 与用户 FYP 文件夹中的原始 Interim Report 完全相同：`F4BD75D8770792971E775DC9C212B351EF045BFAD62EB0C56DE94513E8F43CFF`。
- Chapter 2：`tests/fixtures/phase2/CiteGuard_Chapter_2_V6.docx`，APA7，345,081 bytes，用于检查已知的 29 个 ReferenceEntries。

阶段时间由同一台 Windows 电脑、同一 Python 环境中的 `perf_counter()` 测量。阶段 profiling 手动调用各模块；`step3_total` 包含 `reference_region` 和 `reference_segmentation`，不能与它们重复相加。Crossref 阶段的本地 profiling 使用模拟 404 和无等待的 `sleep`，用于分离算法成本与网络时间。真实 API 结果另列。RSS 是各阶段结束时的进程内存，不等同峰值。端到端计时使用真正的 `backend.checking_pipeline.check_document()`，关闭网络与 Database 写入。

## 确认的性能瓶颈和改动

`backend/parsing/validation.py` 的 `_type_check()` 会递归检查 `OffsetMap`、`SourceSpan` 等 Schema 1.0 对象。原实现每检查一个 dataclass 对象就重新执行 `get_type_hints()`。长 PDF 有许多 CharacterOrigin，重复解析相同 Class 的类型注解；函数级 profile 显示 `get_type_hints()` 被调用约 228 万次，完整 `validate_parsing_result()` 又在多个阶段执行。

现在 `_dataclass_hints()` 只缓存每个固定 dataclass Class 的 type hints。实际字段值、SourceSpan、OffsetMap 和跨对象关系仍逐次验证；没有跳过任何检查。最简单的替代方案是减少验证次数，但这会改变模块边界的安全检查，因此没有采用。缓存空间随 Schema Class 数量增长，而不是随文档字符数增长；每次验证仍遍历其输入，复杂度仍受文档大小影响。

| Large PDF 阶段 | 修改前 | 修改后 |
| --- | ---: | ---: |
| PDF Extraction | 2.227 s | 1.236 s |
| 明确调用的 Extraction Validation | 1.610 s | 0.664 s |
| Step 3 total（含 region/segmentation） | 5.113 s | 2.837 s |
| Reference Metadata | 3.623 s | 2.292 s |
| Citation Detection | 3.561 s | 2.309 s |
| Matching | 1.799 s | 1.126 s |
| Consistency + duplicate checks | 1.855 s | 1.197 s |
| Textual Rules | 1.848 s | 1.153 s |
| Crossref 本地阶段（0 请求） | 2.006 s | 1.165 s |
| Report Build | 2.868 s | 1.135 s |

完整 `check_document()` 离线运行两次，修改前为 **21.9743 s / 21.7978 s**，修改后为 **10.8712 s / 10.9559 s**。这些是当前设备上的测量，不保证其他设备或网络环境得到相同比例。两次执行均保留 38 个 CitationOccurrences、0 个 ReferenceEntries、`AMBIGUOUS` ReferenceRegion 和 38 个 `UNRESOLVED` MatchingDecisions。后续仍需在实际 Flask/MySQL 环境测量上传、事务提交与浏览器等待；本次没有向真实用户账户写测试记录。

Large PDF profiling 的进程 RSS 从开始约 68 MB 增至 Report Build 后约 89–90 MB；测试用 Flask multipart 上传验证完成后约 114 MB。修改前后相近，不能声称内存使用改善；这也不是进程峰值测量。

其他代表性文件的离线端到端单次运行如下。时间是秒，括号中依次为 ReferenceEntries、CitationOccurrences、Findings；网络与 Database 写入均未计入。

| 文件 | 修改前 | 修改后 | 输出（前 / 后） |
| --- | ---: | ---: | --- |
| `example 01.docx` | 0.588 | 0.278 | 4 / 8 / 0；相同 |
| `example 14.pdf` | 1.044 | 0.565 | 4 / 15 / 2；相同 |
| Chapter 2 DOCX | 10.416 | 4.307 | 29 / 34 / 5；相同 |

小文件受启动、磁盘缓存与系统负载影响较大；上表只陈述本次结果。`example 14.pdf` 的 2 项为原有 textual rule findings，未因优化改变。

Chapter 2 的细分计时在已解析对象上测得：APA `_match_apa()` 运行 34 次，共 0.0012 s；没有进入 `_progressive_reason()`；duplicate evidence 比对运行 406 对，共 0.0073 s。由此可见这份文件的 Direct/Progressive Matching 与重复文献两两比较并非主要耗时，改动匹配阈值或引入复杂索引缺乏依据。上述细分数字不含各模块入口的完整 Schema 验证时间。

## 为什么 Interim Report 出现很多 Review Required

真实 Interim PDF 在 physical pages 73–75 有 `READING_ORDER_UNCERTAIN`；References heading 虽能定位，但 ReferenceRegion 必须维持 `AMBIGUOUS`。因此 Step 3 不输出可可靠分界的 ReferenceEntry；Step 5B 对这 38 个 CitationOccurrences 返回 `UNRESOLVED`，reason 为 `reference_region_ambiguous`。这是一项可复现的大量待复核结果原因，并非已证实的作者年份匹配错误。**截图的 page 12 集中现象无法在这份已核对哈希的 PDF 中复现**：当前 SourceSpans 的 citation 页码是 6、8、14–18、27–29 和 56，没有 page 12。不能凭截图推断原文引用被误解析，也不能断定 `/report/63` 使用了相同输入或代码版本。这里没有把任何 `UNRESOLVED` 改成 `DIRECT`。

Step 5C 现在把**相同 citation 身份、相同 Matching status、相同 reason、相同候选 Reference IDs** 的重复待复核 occurrence 合并为一项 Finding。每个原始 Citation ID 与 SourceSpan 仍在该 Finding 中。真实 Interim PDF 的显示项由 38 项减少到 24 项，但仍有 38 个受影响的 occurrence。字典聚合在 citation 数量上为 O(C)；证据不同的项不合并。既有 `example 09.docx` 和 PDF 的多候选情形仍保留两个不同待复核问题，且不会重复生成可能 Uncited 的候选 Reference。

真实 Chapter 2 DOCX 在本次 pipeline 中得到 29 个 ReferenceEntries、34 个 CitationOccurrences 和 **34 个 DIRECT MatchingDecisions**。这些成功匹配本来就在 `checking-report-1.0` 的 `matching` 数据中；`findings` 只表示潜在问题。`Confirmed` 计数指确认的问题，不能把成功匹配伪装为错误。Report 的 O2 摘要卡现在另外区分 `DIRECT`、`PROBABLE` 与 `CONSISTENT` Crossref 的数量；没有请求 Crossref 时会说明未请求。即时与保存报告共用同一 Renderer；旧报告仍可用现有 `matching`、`verification` 数组计算。

## Crossref 真实 API 验证

[Crossref 官方 REST API 文档](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)说明 DOI 可以经 `/works/{doi}` 读取出版方提交的 metadata。本次用 CiteGuard 实际 `verify_references()` 请求真实 DOI `10.1038/nature14539`（LeCun、Bengio、Hinton 的 *Deep learning*，*Nature*，2015）：

- 本地 DOCX 的 ReferenceRegion 为 `FOUND`，ReferenceEntry 为 `CONFIDENT`，source type 为受支持的 `JOURNAL_ARTICLE`；Step 5A 正确提取 title、journal、year、DOI。
- HTTPS 请求得到 **HTTP 200**，结果为 `CONSISTENT`，path 为 `DOI`，`attempted=true`。DOI、title、first author、year、journal、volume、issue 和 pages 均为 `MATCH`。
- 同一 DOI 的测试文献将年份故意写成 2016；真实 API 仍返回 2015。CiteGuard 给出 `POSSIBLE_MISMATCH`，`publication_year` 为 `DIFFERENT`，其余比较为 `MATCH`。这属于需要人工核对的差异，不自动宣称文献无效。
- 同一真实文献移除 DOI 后，Step 5A 仍提取 title、first author、year 和 journal；真实 Crossref Search 返回 HTTP 200，CiteGuard 经 `SEARCH` path 给出 `CONSISTENT`。

这三次真实请求各一次，测得 DOI 正确文献 0.814 s、DOI 错年份 0.759 s、无 DOI Search 2.528 s；网络延迟会波动。这些数字是实际 HTTP 时间，不包含本地提取与 Database 保存。

自动测试中的 Crossref HTTP 响应是 mocked，用于稳定检查 `CONSISTENT`、mismatch、`NOT_FOUND`、`API_UNAVAILABLE`、metadata 不足及边界不可靠等分类。真实 API 可用性会随网络和限流变化；本次真实成功结果不能证明所有参考文献都可验证。`max_crossref_requests=6` 是目前 Flask 同步检查的既有请求预算。Chapter 2 的 29 条文献中，离线模拟达到 6 次请求后，后续可查询项按既有规则报告 `API_UNAVAILABLE`，不能显示为已完成验证。相同 DOI 的请求已在单次运行中缓存。Interim PDF 因无可靠 ReferenceEntry，本次没有合法 Crossref 请求；不应把这一情况误称 API 故障。

## 剩余限制

- Interim PDF pages 73–75 的 Reading Order 不确定尚未解决；在有可靠分界前不应强行输出 ReferenceEntries 或成功匹配。
- 用户截图的已保存 `/report/63` 显示 30 项 O2 review；当前已核对哈希的 Interim PDF 在原始代码重跑为 38 个 citation review，修改后聚合成 24 项。因 Flask server 未运行且未读取该账户的保存报告，不能断定截图的 30 项与本次输入文件及代码版本完全一致，也不能声称该历史报告会被追溯改写。
- 本次未从真实 MySQL 保存测试记录，Database 写入时间与实际浏览器总等待时间没有测量；需要在受控测试账户和可用数据库环境中单独测量。
- 尝试打开本机 `127.0.0.1:5000` 的报告页面时连接被拒绝，表示 Flask server 当时未运行；本次 Report 摘要已通过 JavaScript DOM 测试，但没有声称完成真实浏览器视觉验证。
- External API 可能带来连接、读取、限流等待；本文离线端到端性能数据不包含这些时间。
- 本次没有独立人工标注的 Ground Truth，因此不能声称整体 citation 检查准确率提高。

## 实际测试命令与结果

测试前将 `TEMP`、`TMP`、`TMPDIR` 指向可写测试目录，并将 `PYTHONPATH` 指向临时安装的 test-only `reportlab` 目录；设定 dummy OAuth/Secret 环境值，未使用真实密码。

```powershell
& 'C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe' -m pytest -q -p no:cacheprovider
node --test tests/frontend/*.cjs
```

从更新后的**真实 CiteGuard repository** 执行：Python 为 `780 passed, 1 skipped, 29 subtests passed in 199.50s`；Frontend JavaScript 为 `22 passed, 0 failed`。唯一 skip 是 `tests/test_registration.py` 中需显式 `RUN_REAL_DB_TESTS=1` 的 manual MySQL 测试，本次未启用。针对原始功能的 Step 5B、5C、Crossref、Checking Pipeline 基线曾独立执行 `128 passed in 56.60s`。

首次完整测试在收集时发现现有 `requirements-dev.txt` 缺少 PDF 测试所需的 `reportlab`；本次仅将其作为 test-only dependency 补充。下一轮测试由于运行环境系统 Temp 不可写产生 12 个 setup errors；另外两个旧测试按每个重复 citation 各算一个 finding，已改为检查新聚合语义和所有 Citation IDs。指定可写 Temp 后，候选目录和真实 repository 的完整测试均通过。真实浏览器检查尝试被本机未启动的 Flask server 阻挡；Frontend DOM 交互回归已执行，不能等同真实视觉验证。
