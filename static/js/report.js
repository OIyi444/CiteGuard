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
const reportMatching = document.getElementById("report-matching");
const reportCrossref = document.getElementById("report-crossref");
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

function crossrefExplanation(verification) {
    // API 未验证、没有搜到记录、以及本轮请求上限，是不同的原因；都不是已确认的文献错误。
    if (verification.status === "API_UNAVAILABLE") {
        if (verification.reason === "crossref_request_budget_exhausted") {
            return "Crossref request limit reached for this check; not a confirmed reference error.";
        }
        if (verification.reason === "crossref_rate_limited") {
            return "Crossref rate limited this check; not a confirmed reference error.";
        }
        return "Crossref service was unavailable; not a confirmed reference error.";
    }
    return {
        NOT_FOUND: "No matching Crossref record was found; not a confirmed reference error.",
        INSUFFICIENT_EVIDENCE: "Not enough reliable metadata for Crossref; not a confirmed reference error.",
        INELIGIBLE: "Not eligible for supported journal verification; not a confirmed reference error.",
        AMBIGUOUS: "Multiple possible Crossref records; manual review is required.",
        POSSIBLE_MISMATCH: "Some metadata may differ; compare the source before changing the reference.",
        CONSISTENT: "Available metadata agrees with the Crossref record.",
    }[verification.status] || verification.status;
}

function findingLabel(finding) {
    const labels = {
        CROSSREF_NOT_FOUND: "Crossref record not found",
        CROSSREF_API_UNAVAILABLE: "Crossref unavailable",
        CROSSREF_INSUFFICIENT_EVIDENCE: "Crossref could not verify",
        CROSSREF_POSSIBLE_MISMATCH: "Possible Crossref difference",
        CITATION_REFERENCE_UNCERTAIN: "Possible citation–reference match",
    };
    return labels[finding.issue_type] || finding.issue_type.replaceAll("_", " ").toLowerCase();
}

function findingState(state) {
    return {CONFIRMED: "Confirmed issue", REVIEW_REQUIRED: "Review required",
        UNVERIFIED: "Could not verify"}[state] || state;
}

function renderFindingDetail(finding) {
    reportDetail.replaceChildren();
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
    location.textContent = `Source: ${sourceLocations(finding.source_locations)}`;
    const explanation = document.createElement("p");
    explanation.textContent = finding.explanation;
    reportDetail.append(category, title, state, location);
    if (finding.rule_id) {
        const rule = document.createElement("p");
        rule.textContent = `Rule: ${finding.rule_id}`;
        reportDetail.append(rule);
    }
    if (finding.excerpt) {
        const evidenceLabel = document.createElement("h3");
        evidenceLabel.textContent = finding.citation_ids.length ? "In-text citation" :
            finding.reference_ids.length ? "Reference-list text" : "Original text";
        const excerpt = document.createElement("blockquote");
        // 学生原文只能作为 textContent，绝不能当 HTML 插入。
        excerpt.textContent = finding.excerpt;
        reportDetail.append(evidenceLabel, excerpt);
    }
    const explanationLabel = document.createElement("h3");
    explanationLabel.textContent = "Short explanation";
    reportDetail.append(explanationLabel, explanation);
    if (finding.review_action) {
        const action = document.createElement("p");
        action.textContent = `Next step: ${finding.review_action}`;
        reportDetail.append(action);
    }
    if (finding.citation_ids.length || finding.reference_ids.length || finding.evidence.length) {
        const technical = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "Technical evidence";
        const values = document.createElement("p");
        values.textContent = [...finding.citation_ids, ...finding.reference_ids,
            ...finding.evidence].join(", ");
        technical.append(summary, values);
        reportDetail.append(technical);
    }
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
    reportTotal.textContent = `${report.summary.confirmed_issues} confirmed · ${report.summary.review_required_findings} review required · ${report.summary.unverified_items} could not verify`;
    reportCounts.replaceChildren();
    for (const [objective, label] of [["O1", "Citation–Reference consistency"],
                                      ["O2", "Matching and verification"],
                                      ["O3", "Textual rules"]]) {
        const row = report.summary.by_objective[objective];
        const card = document.createElement("div");
        card.className = `report-summary-card report-${objective.toLowerCase()}`;
        const count = document.createElement("strong");
        count.textContent = String(row.confirmed + row.review_required + row.unverified);
        const heading = document.createElement("span");
        heading.textContent = `${objective} · ${label}`;
        const detail = document.createElement("small");
        detail.textContent = `${row.confirmed} confirmed · ${row.review_required} review · ${row.unverified} unverified`;
        card.append(count, heading, detail);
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
        label.textContent = `${findingLabel(finding)}${finding.rule_id ? ` · ${finding.rule_id}` : ""}`;
        if (finding.excerpt) {
            const excerpt = document.createElement("small");
            excerpt.className = "finding-excerpt";
            excerpt.textContent = finding.excerpt;
            label.append(excerpt);
        }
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
    reportMatching.replaceChildren();
    for (const decision of report.matching) {
        const item = document.createElement("li");
        const description = document.createElement("span");
        const status = {DIRECT: "Matched to a reference", PROBABLE: "Possible reference match",
            AMBIGUOUS: "Multiple possible references", UNRESOLVED: "Could not confirm a match",
            UNMATCHED: "No matching reference found"}[decision.status] || "Match needs review";
        description.textContent = `Citation at ${sourceLocations(decision.source_locations || [])}: ${status}.`;
        const technical = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "Technical evidence";
        const values = document.createElement("p");
        values.textContent = [decision.citation_id, ...decision.candidate_reference_ids,
            decision.reason].filter(Boolean).join(" · ");
        technical.append(summary, values);
        item.append(description, technical);
        reportMatching.append(item);
    }
    if (!report.matching.length) reportMatching.textContent = "No citation matches to show.";
    reportCrossref.replaceChildren();
    for (const verification of report.verification) {
        const item = document.createElement("li");
        item.textContent = crossrefExplanation(verification);
        const technical = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "Reference ID";
        const value = document.createElement("span");
        value.textContent = verification.reference_id;
        technical.append(summary, value);
        item.append(technical);
        reportCrossref.append(item);
    }
    if (!report.verification.length) reportCrossref.textContent = report.crossref_requested ?
        "No eligible journal references to verify." : "Crossref was not requested.";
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

