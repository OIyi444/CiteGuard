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
function sourceLocation(source) {
    return source.page_number ? `page ${source.page_number}` :
        source.paragraph_index != null ? `paragraph ${source.paragraph_index + 1}` : "document";
}

function sourceLocations(sources) {
    // 同一 Citation 多次出现在同一页时，保留原始 SourceSpans，只压缩显示用的位置标签。
    return [...new Set(sources.map(sourceLocation))].join(", ") || "location unavailable";
}

function findingLabel(finding) {
    const labels = {
        CROSSREF_NOT_FOUND: "Crossref record not found",
        CROSSREF_API_UNAVAILABLE: "Crossref unavailable",
        CROSSREF_INSUFFICIENT_EVIDENCE: "Insufficient reference data",
        CROSSREF_REFERENCE_UNCERTAIN: "Reference boundary uncertain",
        CROSSREF_POSSIBLE_MISMATCH: "Possible Crossref difference",
        CITATION_REFERENCE_UNCERTAIN: "Possible citation–reference match",
    };
    return finding.displayTitle || labels[finding.issue_type] || finding.issue_type.split("_").map(word =>
        word === "IEEE" || word === "APA" ? word :
            word.charAt(0) + word.slice(1).toLowerCase()).join(" ");
}

function findingForDisplay(finding, verification) {
    // 使用已储存的 Verification reason；旧 Saved Report 只改显示文字，不修改 JSON。
    if (finding.issue_type !== "CROSSREF_INSUFFICIENT_EVIDENCE") return finding;
    const item = verification.find(value => value.reference_id === finding.reference_ids[0]);
    const copy = {
        uncertain_reference_boundary: ["Reference boundary uncertain",
            "The reference boundary is uncertain, so its details were not sent to Crossref."],
        reference_source_type_unresolved: ["Reference type unclear",
            "The reference type could not be identified reliably for Crossref verification."],
        journal_source_type_uncertain: ["Reference type unclear",
            "The reference type could not be identified reliably for Crossref verification."],
        search_requires_title_author_year_and_journal: ["Insufficient reference data",
            "A Crossref search needs a reliable title, author, year and journal name."],
    }[item?.reason];
    return copy ? {...finding, displayTitle: copy[0], explanation:
        finding.explanation.startsWith("This reference lacks enough reliable data") ?
            copy[1] : finding.explanation} : finding;
}

function findingState(state) {
    return {CONFIRMED: "Confirmed issue", REVIEW_REQUIRED: "Review required",
        UNVERIFIED: "Could not verify"}[state] || state;
}

function renderFindingDetail(finding) {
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
    const state = document.createElement("span");
    state.className = `finding-state state-${finding.state.toLowerCase()}`;
    state.textContent = findingState(finding.state);
    const location = document.createElement("p");
    location.className = "report-detail-location";
    location.textContent = `Source: ${sourceLocations(finding.source_locations)}`;
    const explanation = document.createElement("p");
    explanation.textContent = finding.explanation;
    body.append(category, title, state, location);
    if (finding.rule_id) {
        const rule = document.createElement("p");
        rule.textContent = `Rule: ${finding.rule_id}`;
        body.append(rule);
    }
    if (finding.excerpt) {
        const evidenceLabel = document.createElement("h3");
        evidenceLabel.textContent = finding.citation_ids.length ? "In-text citation" :
            finding.reference_ids.length ? "Reference-list text" : "Original text";
        const excerpt = document.createElement("blockquote");
        // 学生原文只能作为 textContent，绝不能当 HTML 插入。
        excerpt.textContent = finding.excerpt;
        body.append(evidenceLabel, excerpt);
    }
    const explanationCard = document.createElement("div");
    explanationCard.className = "report-explanation";
    const explanationLabel = document.createElement("h3");
    explanationLabel.textContent = "Short explanation";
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
    reportTotal.textContent = report.findings.length + " findings · " +
        report.summary.confirmed_issues + " confirmed · " +
        report.summary.review_required_findings + " review required · " +
        report.summary.unverified_items + " could not verify";
    reportCounts.replaceChildren();
    for (const [objective, label] of Object.entries(objectiveLabels)) {
        const row = report.summary.by_objective[objective];
        const card = document.createElement("div");
        const icon = document.createElement("span");
        icon.className = "report-summary-icon";
        icon.setAttribute("aria-hidden", "true");
        icon.textContent = {O1: "≡", O2: "↗", O3: "Tt"}[objective];
        const content = document.createElement("span");
        content.className = "report-summary-content";
        card.className = `report-summary-card report-${objective.toLowerCase()}`;
        const count = document.createElement("strong");
        count.textContent = String(row.confirmed + row.review_required + row.unverified);
        const heading = document.createElement("span");
        heading.textContent = label;
        const detail = document.createElement("small");
        detail.textContent = `${row.confirmed} confirmed · ${row.review_required} review · ${row.unverified} unverified`;
        content.append(count, heading, detail);
        card.append(icon, content);
        reportCounts.append(card);
    }
    reportFindings.replaceChildren();
    const buttons = [];
    for (const original of report.findings) {
        const finding = findingForDisplay(original, report.verification || []);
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
        const state = document.createElement("span");
        state.className = `finding-state state-${finding.state.toLowerCase()}`;
        state.textContent = findingState(finding.state);
        button.append(location, label, state);
        button.addEventListener("click", () => {
            buttons.forEach(other => other.setAttribute("aria-pressed", "false"));
            button.setAttribute("aria-pressed", "true");
            renderFindingDetail(finding);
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
        empty.textContent = "No findings were produced from the available evidence.";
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

