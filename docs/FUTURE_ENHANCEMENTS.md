# CiteGuard Future Enhancements（未来功能建议）

**状态：**以下三项是以后可能考虑的功能，**不是当前 FYP 的实施要求，也不是正式批准的 Scope 变更**。学生已与 supervisor 讨论意向，但本文件不推断已有正式授权。当前已批准的 Problem Statement、Aim、Objectives、Scope、单一 style selector、Parsing Schema 1.0 和图表均不变。先完成和测试现有系统，再另行评估这些建议。

## 1. Mixed Citation Style Support（同一文件混合引用格式）

未来版本可能允许同一份文档同时包含 APA 7th Edition 与 IEEE 的 Citation 和 Reference。当前系统要求用户选择一个 style；本建议不能在 Step 7 中实现，也不能把现有单一 style 的规则直接套用到混合文件。

若将来获准设计，系统需逐个判断 Citation 的 style，分类每条 ReferenceEntry，并按相应 style 做 Matching 和 Textual Rule Checking。例如正文可能同时出现 `(Lee, 2022)` 与 `[1]`，但仅看到一个括号或数字不足以保证其身份。证据冲突、混用不一致及 PDF Reading Order 不可靠时，应保留不确定状态，避免误报。需要单独的手工标注样本和 false-positive 测试；不能宣称保证 100% 检出。

## 2. Automatic Citation Style Detection（自动识别引用格式）

未来版本可能在完成 raw-text Extraction 后、运行 style-specific Parsing 前，从可用的正文和参考文献证据推测 APA7 或 IEEE。若推测可靠且与用户选择不同，界面应告知用户并提供确认或更正流程；系统不应静默覆盖用户选择。

低可信度、缺少 References、普通方括号数字、复杂 PDF 和混合 style 都可能使自动判断不可靠。未来设计需明确这类情况的处理，以及自动识别如何与混合格式支持协作。现有 selector、Schema 1.0、Flask 上传流程和 Step 7 规则不会因本建议而改变。

## 3. Edit Profile（修改个人资料）

未来版本可能让已登录用户修改 Username 和 Email。**View Profile（查看个人资料）仍属于当前已批准的功能**；本建议只涉及新增的编辑操作，不能把现有查看功能移出当前 Scope。若将来获准实现，需要明确 Username 唯一性、Email 更改后的验证和重新确认、现有本地／Google 登录身份的关联，以及修改失败时如何保持原账号资料完整。这里不预先决定页面、数据库迁移或身份验证流程，也不在 Step 7 加入实现。

## Review boundary（审查边界）

这三项建议只记录方向。是否实现、如何验证、是否改变正式项目范围，都需要在当前已批准系统完成与测试后另行决定。这里没有实现代码、准确率测量或正式需求变更。
