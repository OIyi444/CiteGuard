# CiteGuard V1 Documentation Index（文档索引）

Use [Backend Developer Guide](BACKEND_DEVELOPER_GUIDE.md) and the current source code for present-day behaviour. / 了解当前实现时，先看开发指南与实际源码。The older files below record the decisions, measurements and test outcomes **at their stated stages**; later fixes do not rewrite those historical results. / 旧文保留当时的决策、测试数据与日期，不能直接当作最新功能清单。

## Current orientation（当前入口）

| File | Use |
| --- | --- |
| [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) | This map of current and historical documents. / 本索引。 |
| [BACKEND_DEVELOPER_GUIDE.md](BACKEND_DEVELOPER_GUIDE.md) | Current architecture, actual processing order, V1 web behaviour and limitations. / 当前架构和流程。 |
| [TEXTUAL_RULE_COVERAGE_MATRIX.md](TEXTUAL_RULE_COVERAGE_MATRIX.md) | Implemented Step 7 rules, deferred rules and authoritative guidance. / Step 7 规则覆盖范围。 |
| [FUTURE_ENHANCEMENTS.md](FUTURE_ENHANCEMENTS.md) | Future proposals only; not implemented scope. / 未来建议，不是当前功能。 |
| [KNOWN_ISSUES.md](KNOWN_ISSUES.md) | Step 11 issue history with a current-status note. / Step 11 问题记录。 |
| [V1_PROFILE_USERNAME_AVATAR.md](V1_PROFILE_USERNAME_AVATAR.md) | V1 account editing and avatar behaviour. / V1 账号编辑。 |
| [V1_CROSSREF_PDF_REFERENCE_REPORT_REVIEW.md](V1_CROSSREF_PDF_REFERENCE_REPORT_REVIEW.md) | Later V1 evidence for removing the six-request cap and improving real PDF references. / 较新的 V1 修正证据。 |

## V1 and integration review snapshots（V1 与整合阶段记录）

These are retained for traceability. Their stated branch, commit, test count and observed UI describe the **time of review**, not necessarily today's checkout. / 分支、提交、测试数量及网页描述只对应当时的审查时间。

- [V1_PERFORMANCE_MATCHING_CROSSREF_REVIEW.md](V1_PERFORMANCE_MATCHING_CROSSREF_REVIEW.md)
- [V1_REPORT_STYLE_CROSSREF_REVIEW.md](V1_REPORT_STYLE_CROSSREF_REVIEW.md)
- [V1_UPLOAD_UI_CROSSREF_REPORT_CLEANUP.md](V1_UPLOAD_UI_CROSSREF_REPORT_CLEANUP.md)
- [V1_HISTORY_FILTERS_SHORT_MISMATCH.md](V1_HISTORY_FILTERS_SHORT_MISMATCH.md)
- [v1_frontend_ui_corrections.md](v1_frontend_ui_corrections.md)
- [v1_history_delete_report_ui.md](v1_history_delete_report_ui.md)
- [v2_phase2_integration.md](v2_phase2_integration.md)
- [v2_phase3_refactoring.md](v2_phase3_refactoring.md)
- [step9_frontend_ui.md](step9_frontend_ui.md)
- [step10_mysql_history.md](step10_mysql_history.md)
- [step11_system_testing.md](step11_system_testing.md)
- [step11_test_case_evidence.md](step11_test_case_evidence.md)

## Parsing and checking design records（解析与检查设计记录）

These documents remain useful for understanding specific algorithms and contracts. Verify any stage-specific runtime claim against the current guide and code. / 可用于学习算法与契约，但运行行为以当前源码为准。

- [parsing_contract.md](parsing_contract.md)
- [docx_extraction.md](docx_extraction.md)
- [pdf_extraction.md](pdf_extraction.md)
- [reference_detection.md](reference_detection.md)
- [step4_citation_detection.md](step4_citation_detection.md)
- [step4_final_corrections.md](step4_final_corrections.md)
- [step5a_reference_metadata.md](step5a_reference_metadata.md)
- [step5b_matching.md](step5b_matching.md)
- [step5b_package_naming_audit.md](step5b_package_naming_audit.md)
- [step5c_consistency.md](step5c_consistency.md)
- [step5c_final_findings_review.md](step5c_final_findings_review.md)
- [step5c_review_evidence.md](step5c_review_evidence.md)
- [step6_crossref_review.md](step6_crossref_review.md)
- [STEP6_RETRY_RENAME_REVIEW.md](STEP6_RETRY_RENAME_REVIEW.md)
- [checking_report_step8.md](checking_report_step8.md)

## Historical test and pilot evidence（历史测试与试运行证据）

Original commands, dates, counts and document-specific observations are preserved. / 原始命令、日期、数量和文档观察均保留，不把旧结果冒充当前回归结果。

- [step1_extraction_demo.md](step1_extraction_demo.md)
- [step1_followup_review.md](step1_followup_review.md)
- [step1_pilot_smoke.md](step1_pilot_smoke.md)
- [step1_review_summary.md](step1_review_summary.md)
- [step1_test_results.md](step1_test_results.md)
- [step2_extraction_demo.md](step2_extraction_demo.md)
- [step2_pilot_smoke.md](step2_pilot_smoke.md)
- [step2_review_summary.md](step2_review_summary.md)
- [step2_test_results.md](step2_test_results.md)
- [step3_extraction_demo.md](step3_extraction_demo.md)
- [step3_final_chapter2_verification.md](step3_final_chapter2_verification.md)
- [step3_final_review_summary.md](step3_final_review_summary.md)
- [step3_final_test_results.md](step3_final_test_results.md)
- [step3_followup_review.md](step3_followup_review.md)
- [step3_locked_review_summary.md](step3_locked_review_summary.md)
- [step3_locked_test_results.md](step3_locked_test_results.md)
- [step3_review_summary.md](step3_review_summary.md)
- [step3_test_results.md](step3_test_results.md)
- [step3_updated_test_results.md](step3_updated_test_results.md)

No historical files were removed or merged during this documentation pass. / 本次没有删除或合并历史文件。
