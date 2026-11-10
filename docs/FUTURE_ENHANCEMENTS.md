# CiteGuard Future Enhancements（未来功能建议）

**状态：**Mixed Citation Style Support、Automatic Citation Style Detection 与 Email 编辑仍是未来建议，**不是当前 FYP 的实施要求，也不是正式批准的 Scope 变更**。Username 和 Profile Picture 编辑已由学生单独授权实施。当前已批准的 Problem Statement、Aim、Objectives、Scope、单一 style selector、Parsing Schema 1.0 和图表均不变。

## 1. Mixed Citation Style Support（同一文件混合引用格式）

未来版本可能允许同一份文档同时包含 APA 7th Edition 与 IEEE 的 Citation 和 Reference。当前系统要求用户选择一个 style；本建议不能在 Step 7 中实现，也不能把现有单一 style 的规则直接套用到混合文件。

若将来获准设计，系统需逐个判断 Citation 的 style，分类每条 ReferenceEntry，并按相应 style 做 Matching 和 Textual Rule Checking。例如正文可能同时出现 `(Lee, 2022)` 与 `[1]`，但仅看到一个括号或数字不足以保证其身份。证据冲突、混用不一致及 PDF Reading Order 不可靠时，应保留不确定状态，避免误报。需要单独的手工标注样本和 false-positive 测试；不能宣称保证 100% 检出。

## 2. Automatic Citation Style Detection（自动识别引用格式）

未来版本可能在完成 raw-text Extraction 后、运行 style-specific Parsing 前，从可用的正文和参考文献证据推测 APA7 或 IEEE。若推测可靠且与用户选择不同，界面应告知用户并提供确认或更正流程；系统不应静默覆盖用户选择。

低可信度、缺少 References、普通方括号数字、复杂 PDF 和混合 style 都可能使自动判断不可靠。未来设计需明确这类情况的处理，以及自动识别如何与混合格式支持协作。现有 selector、Schema 1.0、Flask 上传流程和 Step 7 规则不会因本建议而改变。

## 3. Email Editing（未来可能的 Email 编辑）

**View Profile（查看个人资料）仍属于当前已批准的功能**。Username 和 Profile Picture 编辑是在 V1 后续任务中单独获准的功能；当前 Email 只能查看。未来如获准编辑 Email，需要另外设计新地址验证、现有本地／Google 登录身份关联，以及修改失败时如何保持原账号资料完整。本文件不预先决定 Email 编辑的页面、数据库迁移或身份验证流程。

## Review boundary（审查边界）

上述尚未实施的建议只记录方向。是否实现、如何验证、是否改变正式项目范围，都需要另行决定。这里没有 Email 编辑实现代码、准确率测量或正式需求变更。
