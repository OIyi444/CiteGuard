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
const reportStatus = document.getElementById("report-status");
const reportNotice = document.getElementById("report-notice");
const reportProcessingHelp = document.getElementById("report-processing-help");
const reportDiagnostics = document.getElementById("report-diagnostics");
const reportCounts = document.getElementById("report-counts");
const reportFindings = document.getElementById("report-findings");
const reportDetail = document.getElementById("report-detail");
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
        CROSSREF_INSUFFICIENT_EVIDENCE: "Crossref could not verify",
        CROSSREF_POSSIBLE_MISMATCH: "Possible Crossref difference",
        CITATION_REFERENCE_UNCERTAIN: "Possible citation–reference match",
    };
    return labels[finding.issue_type] || finding.issue_type.split("_").map(word =>
        word === "IEEE" || word === "APA" ? word :
            word.charAt(0) + word.slice(1).toLowerCase()).join(" ");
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
    category.textContent = `${finding.objective} · ${finding.objective === "O1" ? "Citation–Reference consistency" :
        finding.objective === "O2" ? "Matching and verification" : "Textual rules"}`;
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
    if (finding.review_action) {
        const action = document.createElement("p");
        action.textContent = `Next step: ${finding.review_action}`;
        body.append(action);
    }
    if (finding.citation_ids.length || finding.reference_ids.length || finding.evidence.length) {
        const technical = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "Technical evidence";
        const values = document.createElement("p");
        values.textContent = [...finding.citation_ids, ...finding.reference_ids,
            ...finding.evidence].join(", ");
        technical.append(summary, values);
        body.append(technical);
    }
    reportDetail.append(panelHeading, body);
}

function renderReport(report, saveMessage = "", saved = true) {
    reportSaveStatus.textContent = saveMessage;
    reportSaveStatus.hidden = !saveMessage;
    reportSaveStatus.className = saved ? "report-save-status" : "report-save-status save-failed";
    reportDocument.textContent = report.document.filename;
    reportMeta.textContent = report.document.page_count == null ?
        report.document.document_type : `${report.document.document_type} · ${report.document.page_count} page(s)`;
    reportStyle.textContent = report.document.citation_style;
    reportChecked.textContent = report.document.checked_at.slice(0, 10);
    reportFileIcon.textContent = report.document.document_type;
    reportFileIcon.className = "report-file-icon file-" +
        report.document.document_type.toLowerCase();
    reportStatus.textContent = `Processing: ${report.document.processing_status}; References: ${report.document.reference_region_status}`;
    const diagnostics = report.diagnostics || [];
    const partial = report.document.processing_status === "PARTIAL";
    const uncertain = report.summary.review_required_findings || report.summary.unverified_items;
    reportNotice.hidden = !partial && !diagnostics.length && !uncertain;
    reportProcessingHelp.textContent = partial ?
        "Some document text could not be checked reliably. Results cover the available text only; use the notes below. Manual review of the original document is needed. Review required and unverified results are not confirmed errors." :
        uncertain ? "Some results need manual review. Review required and unverified results are not confirmed errors." :
        "Processing notes for this document:";
    reportDiagnostics.replaceChildren();
    for (const diagnostic of diagnostics) {
        const item = document.createElement("li");
        item.textContent = diagnostic.message;
        reportDiagnostics.append(item);
    }
    reportDiagnostics.hidden = !diagnostics.length;
    reportTotal.textContent = report.findings.length + " findings · " +
        report.summary.confirmed_issues + " confirmed · " +
        report.summary.review_required_findings + " review required · " +
        report.summary.unverified_items + " could not verify";
    reportCounts.replaceChildren();
    for (const [objective, label] of [["O1", "Citation–Reference consistency"],
                                      ["O2", "Matching and verification"],
                                      ["O3", "Textual rules"]]) {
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
        heading.textContent = `${objective} · ${label}`;
        const detail = document.createElement("small");
        detail.textContent = `${row.confirmed} confirmed · ${row.review_required} review · ${row.unverified} unverified`;
        content.append(count, heading, detail);
        card.append(icon, content);
        reportCounts.append(card);
    }
    reportFindings.replaceChildren();
    const buttons = [];
    for (const finding of report.findings) {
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
            excerpt.textContent = finding.excerpt;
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

