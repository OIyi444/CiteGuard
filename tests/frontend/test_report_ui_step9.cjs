// Exercise the real Home JavaScript against a small DOM, without network or browser dependencies.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

class Element {
    constructor(tag = "div") {
        this.tagName = tag.toUpperCase();
        this.children = [];
        this.listeners = {};
        this.dataset = {};
        this.hidden = false;
        this._text = "";
        this.classList = { add() {}, remove() {} };
    }
    set textContent(value) {
        this._text = String(value);
        this.children = [];
    }
    get textContent() { return this._text + this.children.map(child => child.textContent).join(" "); }
    set innerHTML(_) { throw new Error("Document text must not be interpreted as HTML"); }
    addEventListener(name, callback) { this.listeners[name] = callback; }
    setAttribute(name, value) { this[name] = value; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = [...children]; this._text = ""; }
    focus() { this.focused = true; }
    scrollIntoView() { this.scrolled = true; }
    click() { this.listeners.click?.({ preventDefault() {} }); }
}

function loadHomeScript() {
    const ids = ["document", "dropzone", "formats-message", "selection-message", "selected-file",
        "upload-error", "citation-style", "upload-feedback", "check-button", "upload-csrf",
        "report-panel", "report-view", "home-main", "report-document",
        "report-counts", "report-findings",
        "report-finding-list", "report-detail", "report-back", "report-title", "report-meta",
        "report-style", "report-checked", "report-file-icon", "report-total",
        "report-save-status"];
    const elements = Object.fromEntries(ids.map(id => [id, new Element()]));
    elements["report-view"].hidden = true;
    elements["report-panel"].hidden = true;
    elements["home-main"].hidden = false;
    const created = [];
    const document = {
        getElementById: id => elements[id],
        createElement: tag => { created.push(tag); return new Element(tag); },
    };
    const context = vm.createContext({document, window: {location: {assign() {}}},
        fetch() { throw new Error("renderReport must not fetch"); }, FormData: class { append() {} }});
    for (const name of ["report.js", "home.js"]) {
        const file = path.join(__dirname, "..", "..", "static", "js", name);
        vm.runInContext(fs.readFileSync(file, "utf8"), context, {filename: file});
    }
    return {elements, context, created};
}

const report = {
    document: {filename: "paper.docx", document_type: "DOCX", citation_style: "APA7",
        processing_status: "SUCCESS", reference_region_status: "FOUND", page_count: 2,
        checked_at: "2026-11-06T08:00:00+00:00"},
    summary: {confirmed_issues: 1, review_required_findings: 1, unverified_items: 0,
        unique_missing_references: 1, missing_reference_occurrences: 2,
        by_objective: {O1: {confirmed: 1, review_required: 0, unverified: 0},
            O2: {confirmed: 0, review_required: 1, unverified: 0},
            O3: {confirmed: 0, review_required: 0, unverified: 0}}},
    matching: [{citation_id: "cit000001", status: "UNRESOLVED", candidate_reference_ids: ["ref000001"]}],
    verification: [{reference_id: "ref000001", status: "INELIGIBLE", attempted: false}],
    findings: [
        {finding_id: "rf000001", objective: "O1", issue_type: "MISSING_REFERENCE", state: "CONFIRMED",
            rule_id: null, citation_ids: ["cit000001", "cit000002"], reference_ids: [],
            explanation: "No reference entry was found.", review_action: "Check the reference list.",
            excerpt: "<img src=x onerror=alert(1)>", evidence: [],
            source_locations: [{page_number: null, paragraph_index: 0, block_id: "tb1",
                start_offset: 4, end_offset: 12}]},
        {finding_id: "rf000002", objective: "O2", issue_type: "CITATION_REFERENCE_UNCERTAIN",
            state: "REVIEW_REQUIRED", rule_id: null, citation_ids: ["cit000003"],
            reference_ids: ["ref000001"], explanation: "Review this possible match.",
            review_action: "Compare the work.", excerpt: "(Lee, 2023)", evidence: ["year conflict"],
            source_locations: [{page_number: 2, paragraph_index: null, block_id: "tb2",
                start_offset: 1, end_offset: 12}]},
    ],
};

test("Report switches from Home, shows source-backed findings and safe text", () => {
    const {elements, context, created} = loadHomeScript();
    context.sampleReport = report;
    vm.runInContext("renderReport(sampleReport)", context);
    assert.equal(elements["home-main"].hidden, true);
    assert.equal(elements["report-view"].hidden, false);
    assert.match(elements["report-counts"].textContent, /Citation–Reference Consistency/);
    assert.match(elements["report-counts"].textContent, /Matching and Verification/);
    assert.match(elements["report-counts"].textContent, /Textual Rules/);
    assert.doesNotMatch(elements["report-counts"].textContent, /\bO[123]\b/);
    assert.equal(elements["report-findings"].children.length, 2);
    assert.match(elements["report-detail"].textContent, /<img src=x onerror=alert\(1\)>/);
    assert.match(elements["report-detail"].textContent, /paragraph 1/);
    assert.doesNotMatch(elements["report-detail"].textContent, /\bO[123]\b|Technical evidence|Next step:/);
    assert.ok(!created.includes("img"));
    elements["report-findings"].children[1].children[0].click();
    assert.match(elements["report-detail"].textContent, /Review this possible match/);
    elements["report-back"].click();
    assert.equal(elements["home-main"].hidden, false);
    assert.equal(elements["report-view"].hidden, true);
});

test("DOCX paragraph display starts at one while PDF page stays unchanged", () => {
    const {context} = loadHomeScript();
    assert.equal(vm.runInContext("sourceLocation({page_number: null, paragraph_index: 0})", context),
        "paragraph 1");
    assert.equal(vm.runInContext("sourceLocation({page_number: null, paragraph_index: 2})", context),
        "paragraph 3");
    assert.equal(vm.runInContext("sourceLocation({page_number: 4, paragraph_index: null})", context),
        "page 4");
});

test("Finding titles are readable while rule IDs stay in the detail panel", () => {
    const {elements, context} = loadHomeScript();
    context.sampleReport = {...report, findings: [{...report.findings[0],
        issue_type: "IEEE_GROUPED_NUMBERS", rule_id: "IEEE-CIT-03"}]};
    vm.runInContext("renderReport(sampleReport)", context);
    assert.match(elements["report-findings"].textContent, /IEEE Grouped Numbers/);
    assert.doesNotMatch(elements["report-findings"].textContent, /IEEE-CIT-03/);
    assert.match(elements["report-detail"].textContent, /IEEE-CIT-03/);
});

test("Repeated findings show distinct original excerpts and concise page labels", () => {
    const {elements, context, created} = loadHomeScript();
    context.sampleReport = {...report, findings: [
        {...report.findings[0], excerpt: "[1]", source_locations: [
            {page_number: 1}, {page_number: 1}, {page_number: 2}]},
        {...report.findings[0], finding_id: "rf000003", excerpt: "[2]", source_locations: [
            {page_number: 1}, {page_number: 2}]},
    ]};
    vm.runInContext("renderReport(sampleReport)", context);
    const rows = elements["report-findings"].children.map(item => item.textContent);
    assert.match(rows[0], /page 1, page 2/);
    assert.doesNotMatch(rows[0], /page 1, page 1/);
    assert.match(rows[0], /\[1\]/);
    assert.match(rows[1], /\[2\]/);
    assert.match(elements["report-detail"].textContent, /Source: page 1, page 2/);
    assert.ok(!created.includes("img"));
});

test("PARTIAL diagnostics remain in report data without a generic banner", () => {
    const {elements, context} = loadHomeScript();
    context.sampleReport = {...report,
        document: {...report.document, processing_status: "PARTIAL"},
        diagnostics: [{severity: "WARNING", code: "READING_ORDER_UNCERTAIN",
            message: "Reading order on page 2 is uncertain."}]};
    vm.runInContext("renderReport(sampleReport)", context);
    assert.equal(elements["report-notice"], undefined);
    assert.equal(context.sampleReport.diagnostics[0].code, "READING_ORDER_UNCERTAIN");
});

test("Report keeps backend matching and Crossref data without a redundant results list", () => {
    const {elements, context} = loadHomeScript();
    context.sampleReport = {...report, verification: [
        {reference_id: "ref1", status: "NOT_FOUND", reason: "crossref_record_not_found"},
    ]};
    vm.runInContext("renderReport(sampleReport)", context);
    assert.equal(elements["report-counts"].children.length, 3);
    assert.match(elements["report-counts"].textContent, /≡/);
    assert.match(elements["report-counts"].textContent, /↗/);
    assert.match(elements["report-counts"].textContent, /Tt/);
    assert.equal(elements["report-matching"], undefined);
    assert.equal(elements["report-crossref"], undefined);
    assert.equal(context.sampleReport.matching[0].citation_id, "cit000001");
    assert.equal(context.sampleReport.verification[0].status, "NOT_FOUND");
});

test("A saved check opens the protected Report page so Home can reload Recent Checks", async () => {
    const {elements, context} = loadHomeScript();
    context.sampleFile = {name: "paper.pdf", size: 120};
    vm.runInContext("chooseFile(sampleFile)", context);
    elements["citation-style"].value = "ieee";
    let destination;
    context.window.location.assign = url => { destination = url; };
    context.fetch = async () => ({ok: true, status: 200, json: async () =>
        ({report, saved: true, check_id: 42, message: "Checking complete and report saved."})});
    await elements["check-button"].listeners.click();
    assert.equal(destination, "/report/42?from=home");
});

test("Long Crossref text keeps a visible unverified state and changes the detail card", () => {
    const {elements, context} = loadHomeScript();
    context.sampleReport = {...report, findings: [
        report.findings[0],
        {...report.findings[1], issue_type: "CROSSREF_NOT_FOUND", state: "UNVERIFIED",
            citation_ids: [], reference_ids: ["ref000001"],
            excerpt: "Long journal reference " + "A".repeat(300) + " https://doi.org/10.1000/very-long-id",
            explanation: "Crossref did not return a matching record."},
    ]};
    vm.runInContext("renderReport(sampleReport)", context);
    const second = elements["report-findings"].children[1].children[0];
    assert.ok(second.children[1].children[0].textContent.length <= 110);
    assert.match(second.textContent, /Could not verify/);
    assert.equal(second.children[2].className, "finding-state state-unverified");
    second.click();
    assert.match(elements["report-detail"].textContent, /Crossref record not found/);
    assert.match(elements["report-detail"].textContent, /Reference-list text/);
    assert.match(elements["report-detail"].textContent, /not return a matching record/);
    assert.match(elements["report-detail"].textContent, /very-long-id/);
    assert.equal(second["aria-pressed"], "true");
    assert.equal(elements["report-findings"].children[0].children[0]["aria-pressed"], "false");
});

test("Older saved Crossref findings use their stored reason without changing JSON", () => {
    const {elements, context} = loadHomeScript();
    const original = {...report.findings[1], issue_type: "CROSSREF_INSUFFICIENT_EVIDENCE",
        state: "UNVERIFIED", citation_ids: [], reference_ids: ["ref000001"],
        explanation: "This reference lacks enough reliable data for Crossref verification."};
    context.sampleReport = {...report, findings: [original], verification: [
        {reference_id: "ref000001", status: "INSUFFICIENT_EVIDENCE",
            reason: "uncertain_reference_boundary", attempted: false}]};
    vm.runInContext("renderReport(sampleReport)", context);
    assert.match(elements["report-findings"].textContent, /Reference boundary uncertain/);
    assert.match(elements["report-detail"].textContent, /not sent to Crossref/);
    assert.doesNotMatch(elements["report-detail"].textContent, /Technical evidence|Next step:/);
    assert.equal(context.sampleReport.findings[0].explanation, original.explanation);
});

test("Check submits the selected file, style and CSRF token, then shows the report", async () => {
    const {elements, context} = loadHomeScript();
    const selected = {name: "paper.docx", size: 120};
    context.sampleFile = selected;
    vm.runInContext("chooseFile(sampleFile)", context);
    elements["citation-style"].value = "apa7";
    elements["upload-csrf"].value = "session-token";
    elements["check-button"].dataset.uploadUrl = "/check";
    context.FormData = class {
        constructor() { this.fields = []; }
        append(name, value) { this.fields.push([name, value]); }
    };
    context.fetch = async (url, options) => {
        assert.equal(url, "/check");
        assert.equal(options.method, "POST");
        assert.equal(options.credentials, "same-origin");
        assert.deepEqual(options.body.fields.map(([name]) => name),
            ["document", "citation_style", "csrf_token"]);
        assert.equal(options.body.fields[0][1], selected);
        assert.equal(options.body.fields[1][1], "apa7");
        assert.equal(options.body.fields[2][1], "session-token");
        return {ok: true, status: 200, json: async () => ({report, message: "Ready"})};
    };
    await elements["check-button"].listeners.click();
    assert.equal(elements["report-view"].hidden, false);
    assert.equal(elements["check-button"].disabled, false);
});

test("Failed check keeps Home visible and displays the server error", async () => {
    const {elements, context} = loadHomeScript();
    context.sampleFile = {name: "broken.pdf", size: 120};
    vm.runInContext("chooseFile(sampleFile)", context);
    elements["citation-style"].value = "ieee";
    context.fetch = async () => ({ok: false, status: 422,
        json: async () => ({message: "The PDF could not be checked."})});
    await elements["check-button"].listeners.click();
    assert.equal(elements["report-view"].hidden, true);
    assert.equal(elements["home-main"].hidden, false);
    assert.equal(elements["upload-feedback"].textContent, "The PDF could not be checked.");
    assert.equal(elements["check-button"].disabled, false);
});

test("Style mismatch message stays on Home and no Report is rendered", async () => {
    const {elements, context} = loadHomeScript();
    context.sampleFile = {name: "ieee-paper.docx", size: 120};
    vm.runInContext("chooseFile(sampleFile)", context);
    elements["citation-style"].value = "apa7";
    context.fetch = async () => ({ok: false, status: 422, json: async () => ({
        message: "Citation Style Mismatch: The uploaded document appears to use IEEE referencing, but APA 7th Edition was selected. Please choose the appropriate citation style and try again."})});
    await elements["check-button"].listeners.click();
    assert.match(elements["upload-feedback"].textContent, /Citation Style Mismatch/);
    assert.equal(elements["report-view"].hidden, true);
    assert.equal(elements["home-main"].hidden, false);
});

test("Completed check with failed save keeps its report and shows the warning", async () => {
    const {elements, context} = loadHomeScript();
    context.sampleFile = {name: "paper.docx", size: 120};
    vm.runInContext("chooseFile(sampleFile)", context);
    elements["citation-style"].value = "apa7";
    context.fetch = async () => ({ok: true, status: 200, json: async () => ({report,
        saved: false, message: "Checking complete, but the report could not be saved."})});
    await elements["check-button"].listeners.click();
    assert.equal(elements["report-view"].hidden, false);
    assert.match(elements["report-save-status"].textContent, /could not be saved/);
    assert.match(elements["report-save-status"].className, /save-failed/);
});

test("Empty PARTIAL report does not claim that citation problems are absent", () => {
    const {elements, context} = loadHomeScript();
    const partial = {...report, document: {...report.document, processing_status: "PARTIAL"},
        findings: [], matching: [], verification: [], crossref_requested: false,
        summary: {...report.summary, confirmed_issues: 0, review_required_findings: 0,
            unverified_items: 0, by_objective: Object.fromEntries(
                ["O1", "O2", "O3"].map(name => [name,
                    {confirmed: 0, review_required: 0, unverified: 0}]))}};
    context.sampleReport = partial;
    vm.runInContext("renderReport(sampleReport)", context);
    assert.equal(elements["report-status"], undefined);
    assert.equal(context.sampleReport.document.processing_status, "PARTIAL");
    assert.match(elements["report-findings"].textContent, /available evidence/);
    assert.doesNotMatch(elements["report-findings"].textContent, /no citation problems/i);
    assert.equal(elements["report-crossref"], undefined);
});

test("Unsupported and oversized files stay on Home without a request", async () => {
    const {elements, context} = loadHomeScript();
    let calls = 0;
    context.fetch = async () => { calls++; throw new Error("unexpected request"); };
    context.sampleFile = {name: "notes.txt", size: 10};
    vm.runInContext("chooseFile(sampleFile)", context);
    assert.match(elements["upload-error"].textContent, /DOCX or PDF/);
    context.sampleFile = {name: "large.pdf", size: 10 * 1024 * 1024 + 1};
    vm.runInContext("chooseFile(sampleFile)", context);
    assert.match(elements["upload-error"].textContent, /10 MB/);
    elements["citation-style"].value = "ieee";
    await elements["check-button"].listeners.click();
    assert.equal(calls, 0);
    assert.equal(elements["report-view"].hidden, true);
});
