# CiteGuard developer inspection CLI

This read-only tool runs `backend.document_processing.process_document()` once on one local DOCX or selectable-text PDF, then uses the existing Matching, Step 5C and Step 7 modules. `--report` uses the same Step 8 Report Builder as Flask. It does not use Flask or MySQL and writes no file unless `--json` or `--report-json` is explicitly supplied.

Crossref requests are **off by default**. To compare eligible journal references with Crossref metadata, opt in explicitly:

```powershell
$env:CROSSREF_CONTACT_EMAIL = 'your-real-contact@example.org'
python -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.docx --style IEEE --verify-crossref
```

Set `CROSSREF_CONTACT_EMAIL` to a real address you control if available; it identifies the caller to Crossref's polite API pool. Without it, the CLI uses the public pool. Verification sends only DOI or parsed bibliographic search terms, never the full document. It reports `CONSISTENT`, `POSSIBLE_MISMATCH`, `AMBIGUOUS`, `NOT_FOUND`, `INSUFFICIENT_EVIDENCE`, `INELIGIBLE`, or `API_UNAVAILABLE` per reference. `NOT_FOUND` and `API_UNAVAILABLE` are not reference errors. Each field comparison includes its local SourceSpans. The new option does not change `--json`, which still exports only Parsing Schema 1.0. Run this command sparingly; normal inspection stays fully offline.

Run these commands in PowerShell from the repository root, after installing the project's Python dependencies:

```powershell
python -m tools.inspect_document .\tests\fixtures\phase2\CiteGuard_Chapter_2_V6.docx --style APA7
python -m tools.inspect_document .\tests\fixtures\phase2\CiteGuard_Chapter_2_V6.docx --style APA7 --reference ref000017
python -m tools.inspect_document .\tests\fixtures\phase2\CiteGuard_Chapter_2_V6.docx --style APA7 --match cit000001
python -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --all-details
python -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --group cg000001 --occurrence cit000001
python -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --matches
python -m tools.inspect_document .\tests\fixtures\phase2\CiteGuard_Chapter_2_V6.docx --style APA7 --findings
python -m tools.inspect_document .\tests\fixtures\phase2\CiteGuard_Chapter_2_V6.docx --style APA7 --finding cf000001
python -m tools.inspect_document .\tools\manual_test\example 03.docx --style IEEE --findings
python -m tools.inspect_document .\tools\manual_test\example 09.docx --style APA7 --matches --findings
python -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --json .\inspection.json
python -m tools.inspect_document .\tests\fixtures\step5b\ieee_inspection.pdf --style IEEE --textual-rules
python -m tools.inspect_document .\tools\manual_test\example 01.docx --style IEEE --textual-rule trf000001
```

The default view is a summary with matching and finding counts plus diagnostics. Use `--reference`, `--group`, or `--occurrence` to inspect parsing objects; use `--match CITATION_ID` or `--matches` for matching decisions; use `--finding FINDING_ID` or `--findings` for Step 5C results. `--textual-rules` shows Step 7 textual-rule findings; `--textual-rule RULE_FINDING_ID` selects one. `--all-details` prints every parsing object, matching decision and finding. Each finding shows its type, confirmation/review state, original related text, evidence and SourceSpans. Repeated missing citation occurrences share one finding but all citation IDs and locations are printed. Ambiguous candidate references appear in uncertain-link findings without a redundant potential-uncited finding. SourceSpans show original block IDs and offsets with a page or paragraph location. JSON export uses **only the existing Parsing Schema 1.0 serializer** and requires a new output path; matching, consistency and Step 7 results are not silently inserted into that JSON. The input document is read into memory and is not stored by the tool.

`DIRECT` 表示找到一个有可靠 Reference 边界的匹配；`PROBABLE` 使用保守的 progressive author comparison。`AMBIGUOUS` 保留多个候选；`UNRESOLVED` 保留边界或年份冲突等不确定情况及 SourceSpans。`UNMATCHED` 只表示没有受支持的本地候选，不能单凭它确认 Missing Reference。Step 5C 只在 Extraction、边界和 Matching 证据足够可靠时标为 `CONFIRMED`，其余需要人工复核。Step 8 会在 Checking Report 显示这些判断，但这不是经独立 Ground Truth 验证的准确率结果。

## Step 8 Checking Report（统一检查报告）

在项目根目录可这样检查本次报告；默认完全离线，原 DOCX/PDF 不会被工具永久保存：

```powershell
python -m tools.inspect_document .\tools\manual_test\example 01.docx --style IEEE --report
python -m tools.inspect_document .\tools\manual_test\example 01.docx --style IEEE --report-json .\step8-report.json
python -m tools.inspect_document .\tools\manual_test\example 01.docx --style IEEE --report --verify-crossref
```

`--report` 在终端显示 Confirmed、Review Required、Unverified 和逐条 SourceSpans。`--report-json PATH` 只在开发者明确指定**新**文件路径时写 Step 8 JSON；原有 `--json PATH` 仍只写 Parsing Schema 1.0。`--verify-crossref` 才联网，整次 Inspector 最多六次 HTTP 调用。Step 8 的 `CheckingReport` 当前只在本次请求或命令中存在，不等于已实现 Checking History，也不是独立 Ground Truth 的准确率结果。字段和计数示例见 [Step 8 guide](../docs/checking_report_step8.md)。
