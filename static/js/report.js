const reportPanel = document.getElementById("report-panel");
const reportView = document.getElementById("report-view");
const homeMain = document.getElementById("home-main");
const reportTitle = document.getElementById("report-title");
const reportBack = document.getElementById("report-back");
const reportSaveStatus = document.getElementById("report-save-status");
const reportDocument = document.getElementById("report-document");
const reportMeta = document.getElementById("report-meta");
const reportStyle = document.getElementById("report-style");
const reportChecked = document.getElementById("report-checked");
const reportFileIcon = document.getElementById("report-file-icon");
const reportTotal = document.getElementById("report-total");
const reportCounts = document.getElementById("report-counts");
const reportFindings = document.getElementById("report-findings");
const reportDetail = document.getElementById("report-detail");
const objectiveLabels = {O1: "Citation–Reference Consistency", O2: "Matching and Verification",
    O3: "Textual Rules"};
// A failed Crossref lookup is not itself a student-correctable error; keep it in Report JSON. / Crossref 未能核实本身不是学生可修改的错误；原始 finding 仍在报告 JSON 中。
const hiddenCrossrefTypes = new Set(["CROSSREF_NOT_FOUND", "CROSSREF_API_UNAVAILABLE",
    "CROSSREF_INSUFFICIENT_EVIDENCE", "CROSSREF_REFERENCE_UNCERTAIN", "CROSSREF_AMBIGUOUS"]);
function sourceLocation(source) {
    return source.page_number ? `page ${source.page_number}` :
        source.paragraph_index != null ? `paragraph ${source.paragraph_index + 1}` : "document";
}

function sourceLocations(sources) {
    // Collapse repeated display labels without changing original SourceSpans. / 合并重复显示的位置标签，不修改原始 SourceSpan。
    return [...new Set(sources.map(sourceLocation))].join(", ") || "location unavailable";
}

function findingLabel(finding) {
    if (finding.objective === "O3" && textualRuleNames[finding.rule_id]) {
        return textualRuleNames[finding.rule_id];
    }
    const labels = {
        CROSSREF_POSSIBLE_MISMATCH: "Possible Crossref difference",
        CITATION_REFERENCE_UNCERTAIN: "Possible citation–reference match",
    };
    const displayTitle = finding.objective === "O3" && finding.displayTitle === finding.rule_id ?
        "" : finding.displayTitle;
    return displayTitle || labels[finding.issue_type] || finding.issue_type.split("_").map(word =>
        word === "IEEE" || word === "APA" ? word :
            word.charAt(0) + word.slice(1).toLowerCase()).join(" ");
}

const textualRuleNames = {
    "APA-CIT-01": "Two-author APA parenthetical citation",
    "APA-CIT-02": "Two-author APA narrative citation",
    "IEEE-CIT-01": "IEEE citation number range",
    "IEEE-CIT-03": "Multiple IEEE reference numbers",
    "APA-REF-01": "Period after an APA journal date",
    "IEEE-REF-01": "Period at the end of an IEEE journal reference",
    "IEEE-REF-04": "IEEE journal page and year order",
};

const crossrefFieldNames = {
    source_type: "publication type",
    authors: "first author's surname",
    title: "article title",
    publication_year: "publication year",
    doi: "DOI",
    journal_title: "journal title",
    volume: "volume",
    issue: "issue number",
    page_range: "page range",
    article_number: "article number",
};

function textualRuleExplanation(finding, citation, excerpt) {
    const uncertain = finding.state !== "CONFIRMED";
    const rule = finding.rule_id;
    if (rule === "APA-CIT-01" || rule === "APA-CIT-02") {
        const parenthetical = rule === "APA-CIT-01";
        const form = parenthetical ? "inside parentheses" : "in a narrative citation";
        const found = parenthetical ? "and" : "&";
        const expected = parenthetical ? "&" : "and";
        const opening = uncertain ?
            `This citation uses “${found}” ${form} and may name two authors. ` +
                "An organisation's name may also contain this connector. Check whether this names two authors; " :
            `This citation uses “${found}” between two authors ${form}. Check the author names and year; `;
        const guidance = parenthetical ?
            `if this names two authors, APA 7th Edition uses “${expected}” inside parentheses.` :
            `if this names two authors, APA 7th Edition uses “${expected}” in narrative citations.`;
        let example = "";
        if (!uncertain && citation && excerpt && !excerpt.includes(";") && !excerpt.endsWith("…")) {
            if (parenthetical && excerpt.trim() === `(${citation.text})`) {
                example = excerpt.replace(/\band\b(?=[^,]*,)/i, "&");
            } else if (!parenthetical && excerpt.trim() === citation.text) {
                example = excerpt.replace(/&(?=[^(]*\()/, "and");
            }
        }
        return {text: opening + guidance, example};
    }
    const rules = {
        "IEEE-CIT-01": ["A range of IEEE reference numbers was detected.",
            "Check every number in the range and cite each source in its own brackets.", "[1], [2], [3]"],
        "IEEE-CIT-03": ["Several IEEE reference numbers were placed inside one pair of brackets.",
            "Check the reference numbers and use separate brackets for each source.", "[1], [2]"],
        "APA-REF-01": ["The journal reference appears to have no period between its date and article title.",
            "Check the date and add a period after the closing parenthesis if the fields were extracted correctly.",
            "(2022). Article title."],
        "IEEE-REF-01": ["The journal reference appears to end without a period.",
            "Check the end of the reference and add a period where the IEEE textual rule applies.",
            "..., pp. 10–20, 2022."],
        "IEEE-REF-04": ["The journal publication year appears before the page range.",
            "Check the journal details and place the page range before the year if the reference fields are correct.",
            "..., pp. 10–20, 2022."],
    };
    const detail = rules[rule];
    if (!detail) return {text: finding.explanation, example: ""};
    let example = uncertain ? "" : detail[2];
    let exampleLabel = "Format example (illustrative)";
    if (!uncertain && (rule === "IEEE-CIT-01" || rule === "IEEE-CIT-03")) {
        exampleLabel = "Format example (numbers illustrative)";
        if (rule === "IEEE-CIT-01") {
            const range = /^\[\s*(\d+)\s*\]\s*[-–—]\s*\[\s*(\d+)\s*\]$/.exec(excerpt);
            if (range) {
                const start = Number(range[1]);
                const end = Number(range[2]);
                if (Number.isSafeInteger(start) && Number.isSafeInteger(end) &&
                        end >= start && end - start <= 5) {
                    example = Array.from({length: end - start + 1}, (_, index) =>
                        `[${start + index}]`).join(", ");
                    exampleLabel = "Suggested citation format";
                }
            }
        } else {
            const group = /^\[\s*(\d+(?:\s*,\s*\d+)+)\s*\]$/.exec(excerpt);
            const numbers = group?.[1].split(",").map(value => value.trim());
            if (numbers && numbers.length <= 6) {
                example = numbers.map(value => `[${value}]`).join(", ");
                exampleLabel = "Suggested citation format";
            }
        }
    }
    return {text: uncertain ?
        `${rule.includes("-REF-") ? "The reference entry boundary may be uncertain." :
            "The citation needs manual review."} ${detail[0]} ${detail[1]}` :
        `${detail[0]} ${detail[1]}`,
    example, exampleLabel};
}

function findingState(state) {
    return {CONFIRMED: "Confirmed issue", REVIEW_REQUIRED: "Review required",
        UNVERIFIED: "Could not verify"}[state] || state;
}

function findingTag(finding, report) {
    const tags = {
        MISSING_REFERENCE: ["No exact match", "consistency"],
        UNCITED_REFERENCE: ["Not cited", "consistency"],
        DUPLICATE_REFERENCE: ["Duplicate", "consistency"],
        CROSSREF_POSSIBLE_MISMATCH: ["Crossref differ", "matching"],
    };
    if (tags[finding.issue_type]) return tags[finding.issue_type];
    if (finding.issue_type === "CITATION_REFERENCE_UNCERTAIN") {
        const candidate = (report.matching || []).find(item =>
            finding.citation_ids.includes(item.citation_id));
        const progressive = /^(?:accent_folded_|recognised_particle_|organisation_initialism_)/
            .test(candidate?.reason || "");
        return finding.reference_ids.length === 1 && progressive ?
            ["Likely match", "matching"] : ["Possible match", "matching"];
    }
    if (finding.objective === "O3") return ["Rule flagged", "style"];
    if (finding.issue_type === "NUMBERING_CONFLICT") return ["Numbering conflict", "consistency"];
    return ["Could not verify", "unverified"];
}

function renderFindingDetail(finding, report) {
    reportDetail.replaceChildren();
    const panelHeading = document.createElement("div");
    panelHeading.className = "report-detail-heading";
    panelHeading.textContent = "Finding details";
    const body = document.createElement("div");
    body.className = "report-detail-body";
    const category = document.createElement("p");
    category.className = "finding-category";
    category.textContent = objectiveLabels[finding.objective] || finding.objective;
    const title = document.createElement("h2");
    title.textContent = findingLabel(finding);
    const tag = document.createElement("span");
    const [tagText, tagTone] = findingTag(finding, report);
    tag.className = `finding-tag tag-${tagTone}`;
    tag.textContent = tagText;
    const location = document.createElement("p");
    location.className = "report-detail-location";
    location.textContent = `Source: ${sourceLocations(finding.source_locations)} · ${findingState(finding.state)}`;
    const explanation = document.createElement("p");
    // Claim a suggested reference only when this possible match has exactly one candidate. / 仅有一个候选文献时，才说找到了建议匹配的条目。
    const onePossibleReference = finding.issue_type === "CITATION_REFERENCE_UNCERTAIN" &&
        tagText === "Possible match" && finding.reference_ids.length === 1;
    explanation.textContent = onePossibleReference ?
        "A possible matching reference was found, but the match is not confirmed. Please review the suggested reference." :
        finding.explanation;
    body.append(category, title, tag, location);

    function evidenceSection(label, value, where = "") {
        if (!value) return;
        const heading = document.createElement("h3");
        heading.textContent = label;
        body.append(heading);
        if (where) {
            const place = document.createElement("small");
            place.className = "report-evidence-location";
            place.textContent = where;
            body.append(place);
        }
        const card = document.createElement("blockquote");
        // Render saved text and Crossref metadata as textContent, never HTML. / 保存的原文与 Crossref 数据仅作为 textContent 显示，不能解释为 HTML。
        card.textContent = value;
        body.append(card);
    }

    const citations = finding.citation_evidence || [];
    const references = finding.reference_evidence || [];
    const reference = references[0];
    const citation = citations[0];
    const issue = finding.issue_type;
    if (issue === "UNCITED_REFERENCE") {
        evidenceSection("Reference-list entry", reference?.text || finding.excerpt,
            reference ? `Reference list ${reference.entry_index + 1} · ` +
                sourceLocations(reference.source_locations) : "");
        evidenceSection("In-text citation check", finding.state === "CONFIRMED" ?
            "No corresponding in-text citation was found in the analysed document." :
            "No reliable matching in-text citation was confirmed; some document text or reference boundaries may be uncertain.");
    } else if (issue === "DUPLICATE_REFERENCE" || issue === "NUMBERING_CONFLICT") {
        for (const [index, entry] of references.entries()) {
            evidenceSection(index === 0 ? "First occurrence" : "Repeated occurrence",
                entry.text, `Reference list ${entry.entry_index + 1} · ` +
                    sourceLocations(entry.source_locations));
        }
        if (!references.length) evidenceSection("Reference-list text", finding.excerpt);
    } else if (issue === "MISSING_REFERENCE") {
        evidenceSection("In-text citation", citation?.text || finding.excerpt,
            citation ? sourceLocations(citation.source_locations) : "");
        evidenceSection("Reference-list check",
            "No reliable corresponding reference-list entry was found for this citation.");
    } else if (issue === "CITATION_REFERENCE_UNCERTAIN") {
        evidenceSection("In-text citation", citation?.text || finding.excerpt,
            citation ? sourceLocations(citation.source_locations) : "");
        for (const entry of references) {
            evidenceSection(references.length === 1 ? "Possible reference-list entry" :
                "Candidate reference-list entry", entry.text,
                `Reference list ${entry.entry_index + 1} · ` + sourceLocations(entry.source_locations));
        }
        const match = (report.matching || []).find(item => finding.citation_ids.includes(item.citation_id));
        const candidate = match?.candidates?.[0];
        if (match?.citation_date && candidate?.reference_date &&
                match.citation_date[0] !== candidate.reference_date[0]) {
            evidenceSection("Comparison", `Citation year: ${match.citation_date[0]}; ` +
                `candidate reference year: ${candidate.reference_date[0]}.`);
        }
    } else if (issue === "CROSSREF_POSSIBLE_MISMATCH") {
        evidenceSection("Journal reference in document", reference?.text || finding.excerpt,
            reference ? sourceLocations(reference.source_locations) : "");
        const checked = (report.verification || []).find(item =>
            item.reference_id === finding.reference_ids[0]);
        const differences = (!checked?.status || checked.status === "POSSIBLE_MISMATCH") ?
            (checked.comparisons || []).filter(field => field.status === "DIFFERENT" &&
                field.local_value != null && field.crossref_value != null) : [];
        for (const field of differences) {
            evidenceSection(`Crossref ${crossrefFieldNames[field.field] || field.field.replaceAll("_", " ")}`,
                    `Document: ${field.local_value}\nCrossref: ${field.crossref_value}`);
        }
        if (differences.length) {
            const fields = differences.map(field =>
                crossrefFieldNames[field.field] || field.field.replaceAll("_", " ")).join(", ");
            explanation.textContent = `Your reference and Crossref differ in the ${fields}. ` +
                "Compare the values below with the publisher's article page before changing your reference.";
        } else {
            explanation.textContent = "This saved finding has no supported Crossref field difference to display. " +
                "Check the original reference and the publisher's article page before making changes.";
        }
    } else if (finding.objective === "O3") {
        const group = citation && finding.excerpt && !finding.excerpt.endsWith("…") &&
            /[([].*[)\]]/.test(finding.excerpt) ? finding.excerpt : "";
        evidenceSection(citation ? group ? /;/.test(group) || citations.length > 1 ?
            "Original citation group" : "Original in-text citation" : "Citation excerpt" :
            reference ? "Original reference-list entry" : "Original text",
            citation ? group || citation.text : reference?.text || finding.excerpt);
        const guidance = textualRuleExplanation(finding, citation, group);
        explanation.textContent = guidance.text;
        if (guidance.example) evidenceSection(guidance.exampleLabel || "Correct example", guidance.example);
    } else {
        evidenceSection(reference || finding.reference_ids.length ? "Reference-list text" :
            citation ? "In-text citation" :
            "Original text", reference?.text || citation?.text || finding.excerpt);
    }
    const explanationCard = document.createElement("div");
    explanationCard.className = "report-explanation";
    const explanationLabel = document.createElement("h3");
    explanationLabel.textContent = "Why was this flagged?";
    explanationCard.append(explanationLabel, explanation);
    body.append(explanationCard);
    reportDetail.append(panelHeading, body);
}

function renderReport(report, saveMessage = "", saved = true) {
    reportSaveStatus.textContent = saved ? "" : saveMessage;
    reportSaveStatus.hidden = saved || !saveMessage;
    reportSaveStatus.className = "report-save-status save-failed";
    reportDocument.textContent = report.document.filename;
    reportMeta.textContent = report.document.page_count == null ?
        report.document.document_type : `${report.document.document_type} · ${report.document.page_count} page(s)`;
    reportStyle.textContent = report.document.citation_style;
    reportChecked.textContent = report.document.checked_at.slice(0, 10);
    reportFileIcon.textContent = report.document.document_type;
    reportFileIcon.className = "report-file-icon file-" +
        report.document.document_type.toLowerCase();
    const visibleFindings = report.findings.filter(item => !hiddenCrossrefTypes.has(item.issue_type));
    reportTotal.textContent = visibleFindings.length +
        (visibleFindings.length === 1 ? " finding" : " findings");
    reportCounts.replaceChildren();
    for (const [objective, label] of Object.entries(objectiveLabels)) {
        const items = visibleFindings.filter(item => item.objective === objective);
        const countType = type => items.filter(item => item.issue_type === type).length;
        const card = document.createElement("div");
        const icon = document.createElement("span");
        icon.className = "report-summary-icon";
        icon.setAttribute("aria-hidden", "true");
        icon.textContent = {O1: "≡", O2: "↗", O3: "Tt"}[objective];
        const content = document.createElement("span");
        content.className = "report-summary-content";
        card.className = `report-summary-card report-${objective.toLowerCase()}`;
        const count = document.createElement("strong");
        count.textContent = String(items.length);
        const heading = document.createElement("span");
        heading.textContent = label;
        const detail = document.createElement("small");
        if (objective === "O1") {
            detail.textContent = `${countType("MISSING_REFERENCE")} Missing · ` +
                `${countType("UNCITED_REFERENCE")} Uncited · ` +
                `${countType("DUPLICATE_REFERENCE")} Duplicate`;
            const numbering = countType("NUMBERING_CONFLICT");
            if (numbering) detail.textContent += ` · ${numbering} Numbering`;
        } else if (objective === "O2") {
            const tagCount = tag => items.filter(item => findingTag(item, report)[0] === tag).length;
            detail.textContent = `${tagCount("Likely match")} Likely Matches · ` +
                `${tagCount("Possible match")} Possible Matches · ` +
                `${countType("CROSSREF_POSSIBLE_MISMATCH")} Crossref Differences`;
        } else {
            detail.textContent = `${items.length} Rule Finding${items.length === 1 ? "" : "s"}`;
        }
        content.append(count, heading, detail);
        card.append(icon, content);
        reportCounts.append(card);
    }
    reportFindings.replaceChildren();
    const buttons = [];
    for (const finding of visibleFindings) {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.className = "finding-select";
        button.setAttribute("aria-pressed", "false");
        const location = document.createElement("span");
        location.className = "finding-location";
        location.textContent = sourceLocations(finding.source_locations);
        location.title = location.textContent;
        const label = document.createElement("span");
        label.className = "finding-label";
        label.textContent = findingLabel(finding);
        if (finding.excerpt) {
            const excerpt = document.createElement("small");
            excerpt.className = "finding-excerpt";
            excerpt.textContent = finding.excerpt.length > 110 ?
                `${finding.excerpt.slice(0, 107)}…` : finding.excerpt;
            label.append(excerpt);
        }
        const dot = document.createElement("span");
        dot.className = "finding-dot finding-" + finding.objective.toLowerCase();
        dot.setAttribute("aria-hidden", "true");
        label.append(dot);
        const status = document.createElement("span");
        status.className = "finding-status";
        const tag = document.createElement("span");
        const [tagText, tagTone] = findingTag(finding, report);
        tag.className = `finding-tag tag-${tagTone}`;
        tag.textContent = tagText;
        const review = document.createElement("small");
        review.className = "finding-review-label";
        review.textContent = findingState(finding.state);
        status.append(tag, review);
        button.append(location, label, status);
        button.addEventListener("click", () => {
            buttons.forEach(other => other.setAttribute("aria-pressed", "false"));
            button.setAttribute("aria-pressed", "true");
            renderFindingDetail(finding, report);
        });
        buttons.push(button);
        item.append(button);
        reportFindings.append(item);
    }
    if (buttons.length) {
        buttons[0].click();
    } else {
        const empty = document.createElement("li");
        empty.className = "finding-empty";
        empty.textContent = "No citation or reference findings to display from the available evidence.";
        reportFindings.append(empty);
        reportDetail.textContent = "No finding to review.";
    }
    reportPanel.hidden = false;
    if (homeMain) homeMain.hidden = true;
    reportView.hidden = false;
    reportTitle.focus();
}

reportBack.addEventListener("click", () => {
    if (reportBack.dataset.backUrl) {
        window.location.assign(reportBack.dataset.backUrl);
        return;
    }
    reportView.hidden = true;
    if (homeMain) homeMain.hidden = false;
    document.getElementById("check-button")?.focus();
});

