# Step 7 Textual Rule Coverage Matrix（文字规则覆盖矩阵）

**Status:** Step 7 rule coverage reviewed 2026-11-06; proposed findings are not independently validated accuracy results. The approved Objective 3 and Parsing Schema 1.0 remain unchanged.

## Evidence and decision boundary

APA 的官方 [author–date guide](https://apastyle.apa.org/style-grammar-guidelines/citations/basic-principles/author-date) 说明 parenthetical 两作者用 `&`、narrative 用 `and`；[parenthetical/narrative guide](https://apastyle.apa.org/style-grammar-guidelines/citations/basic-principles/parenthetical-versus-narrative) 说明 author/date 的位置及 parenthetical 内的逗号。APA 的 [journal reference examples](https://apastyle.apa.org/style-grammar-guidelines/references/examples/journal-article-references) 用于判断 journal reference 的文字元素。IEEE 依据 IEEE Publication Operations 的 [Reference Guide, V 3.28.2025](https://journals.ieeeauthorcenter.ieee.org/wp-content/uploads/sites/7/IEEE_Reference_Guide.pdf)（[IEEE 原版 PDF 的大学镜像](https://haldus.taltech.ee/sites/default/files/2025-04/IEEE%20Reference%20Style%20Guide%20for%20Authors-1.pdf)）；[V 11.12.2018 旧版](https://journals.ieeeauthorcenter.ieee.org/wp-content/uploads/IEEE-Reference-Guide.pdf) 只用于解释版本差异。下面的规则是 CiteGuard 可可靠实现的**子集**，并非完整 APA/IEEE 校对器。

### IEEE version decision（IEEE 版本判断）

2018 版的正文示例含 `[4]–[7]`，2025 版则明确要求把范围逐个写出，例如 `[1], [2], [3], [4]`。因此 `IEEE-CIT-01` 按 **2025 版**标记已识别的范围。两个版本的多来源示例都使用各自的方括号（如 `[4], [5]`）；**grouped numbers 这一点没有发现版本变化**，也没有证据表明旧版鼓励把不同来源写成 `[4, 5]`。`IEEE-CIT-03` 针对的是多来源编号，不把 `[3, pp. 5–10]` 这类**单一来源的页码定位信息**误当成多个 Reference。两个版本也都说明：除以 URL 结尾的条目外，Reference 应以句点结束，**裸 DOI 结尾也包含在内**。

Step 7 使用 Step 4 已识别的 `CitationGroup` / `CitationOccurrence`、Step 5A 已解析的 `ReferenceEntry`，及 Step 5B 的 `MatchingResult`。只有对应 `SourceSpan` 的 TextBlock 安全、citation 被识别或 reference 边界可靠时，才可能产生 `CONFIRMED` finding。APA 双作者连接词还需要唯一可靠的两作者 match，避免把含 `and` 的组织作者判作两个人。`PARTIAL` 文档内的安全 block 可以被检查；局部不可靠 block 不产生确定结论。`REVIEW_REQUIRED` 表示可以展示证据，但仍需人工判断。

| Rule ID | Style / target | Textual requirement and needed data | Valid / invalid example | Finding | Limitations |
| --- | --- | --- | --- | --- | --- |
| APA-CIT-01 | APA7 parenthetical, two authors | 两位作者之间使用 `&`；需要已识别 occurrence、SourceSpan 与唯一可靠两作者 match。参见 APA author–date guidance。 | `(Lee & Tan, 2022)` / `(Lee and Tan, 2022)` | Invalid: `APA_AUTHOR_CONNECTOR` | 缺少两作者证据时只标记 review。 |
| APA-CIT-02 | APA7 narrative, two authors | 两位作者在正文中用 `and`；需要已识别 occurrence 与唯一可靠两作者 match。 | `Lee and Tan (2022)` / `Lee & Tan (2022)` | Invalid: `APA_AUTHOR_CONNECTOR` | 组织作者不能单靠 `&` 推断。 |
| APA-CIT-03 | APA7 recognised citations | Parenthetical author 与 year 由逗号分隔，narrative year 紧接作者。由 Step 4 的结构化 recognition 保证基本形状；Step 7 不重复报错。 | `(Lee, 2022)` / `(Lee 2022)` | **Deferred:** malformed expression may be absent from Schema 1.0 objects; Step 4 diagnostic can mark unresolved. | 未识别括号可能是普通文本，不能确定违规。 |
| APA-CIT-04 | APA7 et al. | `et al.` 形式受作者数、同形歧义及 reference metadata 影响。 | `(Lee et al., 2022)` / `(Lee et al, 2022)` | **Deferred:** parser may not recognise malformed variant. | 不能因 regex 形似就确定作者数或违规。 |
| IEEE-CIT-01 | IEEE recognised range | 文中 IEEE 编号分别列在方括号里；IEEE Guide 指出 text ranges 不采用 en dash。需要已识别 numeric-range group 与 SourceSpan。 | `[1], [2], [3]` / `[1]–[3]` | Invalid: `IEEE_RANGE_NOTATION` | 不把普通数学范围或 section label 当 citation；只有 Step 4 recognised group 才触发。 |
| IEEE-CIT-02 | IEEE recognised citation | 方括号中的数字形式由 Step 4 识别；Step 7 不重复验证。 | `Prior work [1].` / `Section [1]` | **Deferred:** ambiguous/ordinary bracket context is not a confirmed rule violation. | Section、figure、table 的上下文需保持 conservative。 |
| IEEE-CIT-03 | IEEE multiple references | 多个不同 reference number 各用自己的方括号；需要已识别 numeric-list group。参见 IEEE Reference Guide 的 `[1], [2]` 示例。 | `[1], [2]` / `[1, 2]` | Invalid: `IEEE_GROUPED_NUMBERS` | 不处理没有被 Step 4 可靠识别的普通数组。 |
| APA-REF-01 | APA7 journal reference | Date element 后有句点，再接 article title；需要 reliable journal classification、date、title、SourceSpan。参见 APA journal reference examples。 | `Lee, A. (2022). Title. Journal of Tests, 8(2), 1-9.` / `(2022) Title.` | Invalid: `APA_DATE_SEPARATOR` | 只检查已可靠分类的 journal references；分段 `AMBIGUOUS` 降为 review。 |
| APA-REF-02 | APA7 journal reference | Article title 与 journal title 的边界应有句点；需要可靠 title/journal fields。 | `Title. Journal of Tests, 8(2)` / `Title Journal of Tests, 8(2)` | **Deferred:** missing period often prevents reliable title/journal parsing. | 不能将 parser 未解析字段直接当违规。 |
| APA-REF-03 | APA7 journal reference | 作者、date、article title、journal title 与 volume/issue/pages/article number 的适用元素及顺序，须有可靠来源类型和原文证据。 | `Lee, A. (2022). Title. Journal, 8(2), 1–9.` / missing element | **Deferred:** 缺失字段可能是来源本身缺失、未解析、advance-online article 或特殊格式。 | 不把所有 metadata 缺口都当成确定违规；Crossref 验证是独立步骤。 |
| IEEE-REF-01 | IEEE journal reference | 2025 版要求一般 Reference（包括裸 DOI 结尾）以句点结束；**仅 URL 结尾例外**。需要 reliable journal classification、raw text、SourceSpan。 | `..., 2022, doi: 10.1234/x.` / `..., 2022, doi: 10.1234/x` | Invalid: `IEEE_TERMINAL_PERIOD` | DOI URL 与其他 URL 结尾不报；不确定 journal 分类不产生确定结论。 |
| IEEE-REF-02 | IEEE journal reference | Article title quotation marks、`vol.`、`no.`、page/year 顺序在现有 Step 5A parser 中共同用于 journal 分类。 | `[1] A. Lee, "Title," Journal, vol. 8, 2022.` / missing title quotes | **Deferred:** malformed case may remain `UNRESOLVED` source type. | 不把 parser 未解析字段当作已证实的文本错误。 |
| IEEE-REF-03 | IEEE journal reference | Author initials、publication year、journal title、volume/issue/pages 等适用元素需有原文证据。 | `[1] A. Lee, "Title," Journal, vol. 8, pp. 1–9, 2022.` / missing element | **Deferred:** source-dependent optional elements and parsing uncertainty cannot be distinguished safely. | 不要求不存在或不可取得的 optional metadata。 |
| IEEE-REF-04 | IEEE journal reference | 当 `page_range` 与 `publication_year` 都有可靠 `ParsedField.source_spans` 时，2025 版 Periodicals 基本格式把 pages 放在 publication year 前。 | `..., pp. 12–19, 2022.` / `..., 2022, pp. 12–19.` | Invalid: `IEEE_JOURNAL_FIELD_ORDER` | Article number、early access、缺字段或含糊来源不套用；跨 TextBlock 用 block 顺序与 raw offset 比较。 |

## O3 coverage review（O3 覆盖复核）

| O3 项目 | 当前能可靠确认的范围 | 暂不能确认的情况与低误报后续路径 |
| --- | --- | --- |
| Author information | `APA-CIT-01/02` 使用已识别 citation 与唯一 `DIRECT` 两作者 Match；组织作者证据不足时只需人工复核。 | IEEE 人名首字母格式若 Step 5A 未解析作者，不能把“未解析”当作错误。可先在 Step 5A 独立标注作者类型与字段位置，再对**确定为个人作者**的 entry 加规则；不对组织名套用。 |
| Publication year | APA 已识别 citation 具有 Step 4 解析出的 year/`n.d.`；Step 5B 年份冲突属于 Matching，不重复报 O3 格式错。`IEEE-REF-04` 只检查有页码与发表年份证据的顺序。 | 缺少年份时 Step 5A 的 `None` 可能代表原文缺失或解析失败；IEEE access date 也不能充当发表年份。需要 source-backed 缺失证据及独立标注，才可考虑 confirmed finding。 |
| Brackets / numbering | `IEEE-CIT-01/03` 只读 Step 4 `RECOGNISED` 的编号范围与多来源组合，保留原 `SourceSpan`。 | `[1]` 也可能是 section/figure label；完全未被 Step 4 识别的 `(1)` 等不能由 Step 7 广泛扫描后确定为 citation。可在 Step 4 的保守候选机制加入单独的 block+offset 证据，再交 Step 7 人工复核；不改 Schema 1.0。 |
| Punctuation | APA 双作者连接词、APA journal date 后句点、IEEE 末尾句点（含裸 DOI）有可核对原文。 | `(Lee 2022)`、缺 `et al.` 句点、缺 article-title 分隔符可能根本不产生 CitationOccurrence 或可靠 ParsedField。只可在有已知作者／年份、具体 TextBlock 位置及正文语境的候选上做窄范围人工复核；不能扫所有括号。 |
| Journal information order | `IEEE-REF-04` 在 pages/year 两字段都 `PRESENT` 且 source 可靠时比较 block ID、`order_index` 与 raw offset。 | APA title/journal/volume 顺序及 IEEE 引号／卷期缺失常导致 Step 5A `UNRESOLVED`；此时无法判断“格式错误”还是“提取失败”。先补 field-level 标注样本，再考虑 Step 5A 的窄范围证据增强。 |

这些 deferred 项目是明确的 **Step 4 recognition / Step 5A metadata dependency**，不是已实现的发现。Step 7 不改变两个模块，也不把 Crossref 搜索结果用作文字格式规则。

## Result contract

`TextualRuleFinding` 记录稳定 `finding_id`、`rule_id`、style、issue type、相关 citation/reference IDs、原文、`SourceSpan`、解释与 `CONFIRMED`/`REVIEW_REQUIRED`。`TextualRuleResult` 保留 document ID、输入 schema version 与有序 findings；不修改 `ParsingResult`。`check_textual_rules(result, matching)` 由调用方提供现有 Step 5B MatchingResult；不重复运行 Matching 算法。同一 citation group 的相同文字问题只记录一次，但保留所有相关 occurrence IDs。检查器只读、离线，不访问 Crossref、Flask 或 MySQL。

## Non-goals and uncertainty

不检查字体、字号、斜体、空白、缩进或页面布局；不修改原文。没有 source evidence 的 metadata、`FAILED` extraction、局部 `READING_ORDER_UNCERTAIN` / `OVERLAPPING_TEXT` 等不生成 confirmed findings。`ReferenceRegionStatus.AMBIGUOUS` 及 `SegmentationStatus.AMBIGUOUS` 不能支持 confirmed journal-reference violations。此矩阵刻意限制规则数量，以减少把普通文本或解析失败误报为引用错误的风险。
