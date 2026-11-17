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
    removeAttribute(name) { delete this[name]; }
    showModal() { this.open = true; }
    close() { this.open = false; }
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
        "report-save-status", "processing-dialog", "style-switch-dialog",
        "style-switch-message", "style-switch-confirm", "style-switch-cancel"];
    const elements = Object.fromEntries(ids.map(id => [id, new Element()]));
    elements["report-view"].hidden = true;
    elements["report-panel"].hidden = true;
    elements["home-main"].hidden = false;
    const created = [];
    const document = {
        getElementById: id => elements[id],
        createElement: tag => { created.push(tag); return new Element(tag); },
        body: new Element("body"),
    };
    const windowListeners = {};
    const context = vm.createContext({document, window: {location: {assign() {}},
        addEventListener(name, callback) { windowListeners[name] = callback; }},
        fetch() { throw new Error("renderReport must not fetch"); }, FormData: class { append() {} }});
    for (const name of ["report.js", "home.js"]) {
        const file = path.join(__dirname, "..", "..", "static", "js", name);
        vm.runInContext(fs.readFileSync(file, "utf8"), context, {filename: file});
    }
    return {elements, context, created, windowListeners};
}

test("Home keeps permanent upload guidance and places validation below the controls", () => {
    const html = fs.readFileSync(path.join(__dirname, "..", "..", "templates",
        "home_placeholder.html"), "utf8");
    const title = html.indexOf("Upload your document here");
    const helper = html.indexOf("Select a file and citation style.");
    const controls = html.indexOf('class="check-controls"');
    const error = html.indexOf('id="upload-error"');
    assert.ok(title >= 0 && title < helper && helper < controls && controls < error);
    assert.match(html, /id="style-switch-dialog"/);
    assert.match(html, /Possible citation style mismatch/);
});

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
    assert.match(elements["report-detail"].textContent,
        /A possible matching reference was found, but the match is not confirmed\. Please review the suggested reference\./);
    elements["report-back"].click();
    assert.equal(elements["home-main"].hidden, false);
    assert.equal(elements["report-view"].hidden, true);
});

test("Possible-match explanation requires one suggested reference", () => {
    const {elements, context} = loadHomeScript();
    const uncertain = report.findings[1];
    context.sampleReport = report;
    context.sampleFinding = uncertain;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    assert.match(elements["report-detail"].textContent, /A possible matching reference was found/);

    context.sampleFinding = {...uncertain, reference_ids: []};
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    assert.match(elements["report-detail"].textContent, /Review this possible match/);

    context.sampleFinding = {...uncertain, reference_ids: ["ref000001", "ref000002"]};
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    assert.match(elements["report-detail"].textContent, /Review this possible match/);

    context.sampleReport = {...report, matching: [{citation_id: "cit000003",
        reason: "accent_folded_authors_and_date"}]};
    context.sampleFinding = uncertain;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    assert.match(elements["report-detail"].textContent, /Review this possible match/);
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

test("Finding titles are readable while internal rule IDs stay out of the report UI", () => {
    const {elements, context} = loadHomeScript();
    context.sampleReport = {...report, findings: [{...report.findings[0],
        objective: "O3", issue_type: "IEEE_GROUPED_NUMBERS", rule_id: "IEEE-CIT-03"}]};
    vm.runInContext("renderReport(sampleReport)", context);
    assert.match(elements["report-findings"].textContent, /Multiple IEEE reference numbers/);
    assert.doesNotMatch(elements["report-findings"].textContent, /IEEE-CIT-03/);
    assert.match(elements["report-detail"].textContent, /Multiple IEEE reference numbers/);
    assert.doesNotMatch(elements["report-detail"].textContent, /IEEE-CIT-03|Applicable textual rule/);
    assert.equal(context.sampleReport.findings[0].rule_id, "IEEE-CIT-03");
});

test("Unknown saved textual rule keeps a readable title without exposing its internal ID", () => {
    const {elements, context} = loadHomeScript();
    const finding = {...report.findings[0], objective: "O3", issue_type: "APA_JOURNAL_ORDER",
        rule_id: "APA-REF-99", displayTitle: "APA-REF-99"};
    context.sampleReport = {...report, findings: [finding]};
    vm.runInContext("renderReport(sampleReport)", context);
    assert.match(elements["report-findings"].textContent, /APA Journal Order/);
    assert.match(elements["report-detail"].textContent, /APA Journal Order/);
    assert.doesNotMatch(elements["report-findings"].textContent, /APA-REF-99/);
    assert.doesNotMatch(elements["report-detail"].textContent, /APA-REF-99|Applicable textual rule/);
    assert.equal(finding.rule_id, "APA-REF-99");
});

test("Confirmed APA parenthetical rule shows the original brackets, readable rule and correction", () => {
    const {elements, context} = loadHomeScript();
    const finding = {...report.findings[0], objective: "O3", issue_type: "APA_AUTHOR_CONNECTOR",
        rule_id: "APA-CIT-01", state: "CONFIRMED", citation_ids: ["cit1"],
        citation_evidence: [{citation_id: "cit1", text: "Ryan and Deci, 2000"}],
        excerpt: "(Ryan and Deci, 2000)",
        explanation: "Use & between two authors in an APA parenthetical citation."};
    context.sampleReport = {...report, findings: [finding]};
    context.sampleFinding = finding;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    const detail = elements["report-detail"];
    const evidence = detail.children[1].children.filter(item => item.tagName === "BLOCKQUOTE");
    assert.equal(evidence[0].textContent, "(Ryan and Deci, 2000)");
    assert.match(detail.textContent, /Two-author APA parenthetical citation/);
    assert.equal(detail.textContent.split("Two-author APA parenthetical citation").length - 1, 1);
    assert.doesNotMatch(detail.textContent, /APA-CIT-01|Applicable textual rule/);
    assert.match(detail.textContent, /Why was this flagged\?/);
    assert.match(detail.textContent, /\(Ryan & Deci, 2000\)/);
    assert.match(detail.textContent, /check the author names and year/i);
    assert.doesNotMatch(detail.textContent, /Short explanation/);
});

test("APA narrative rule explains and with a form-specific example", () => {
    const {elements, context} = loadHomeScript();
    const finding = {...report.findings[0], objective: "O3", issue_type: "APA_AUTHOR_CONNECTOR",
        rule_id: "APA-CIT-02", state: "CONFIRMED", citation_ids: ["cit1"],
        citation_evidence: [{citation_id: "cit1", text: "Ryan & Deci (2000)"}],
        excerpt: "Ryan & Deci (2000)", explanation: "Use and between two authors."};
    context.sampleReport = {...report, findings: [finding]};
    context.sampleFinding = finding;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    const detail = elements["report-detail"].textContent;
    assert.match(detail, /Two-author APA narrative citation/);
    assert.match(detail, /Ryan & Deci \(2000\)/);
    assert.match(detail, /Ryan and Deci \(2000\)/);
    assert.match(detail, /narrative citation/i);
    assert.doesNotMatch(detail, /APA-CIT-02|Applicable textual rule/);
});

test("Uncertain APA author connector does not rewrite a possible organisation as two people", () => {
    const {elements, context} = loadHomeScript();
    const finding = {...report.findings[0], objective: "O3", issue_type: "APA_AUTHOR_CONNECTOR",
        rule_id: "APA-CIT-01", state: "REVIEW_REQUIRED", citation_ids: ["cit1"],
        citation_evidence: [{citation_id: "cit1", text: "Research and Development, 2022"}],
        excerpt: "(Research and Development, 2022)", explanation: "Use & between two authors."};
    context.sampleReport = {...report, findings: [finding]};
    context.sampleFinding = finding;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    const detail = elements["report-detail"].textContent;
    assert.match(detail, /Review required/);
    assert.match(detail, /organisation|organization/i);
    assert.match(detail, /if this names two authors|whether this names two authors/i);
    assert.doesNotMatch(detail, /Research & Development/);
});

test("Textual rule preserves a full multiple-source group and uses an honest saved-report fallback", () => {
    const {elements, context} = loadHomeScript();
    const finding = {...report.findings[0], objective: "O3", issue_type: "APA_AUTHOR_CONNECTOR",
        rule_id: "APA-CIT-01", state: "CONFIRMED", citation_ids: ["cit1"],
        citation_evidence: [{citation_id: "cit1", text: "Lee and Tan, 2022"}],
        excerpt: "(Lee and Tan, 2022; Smith, 2023)", explanation: "Use & between two authors."};
    context.sampleReport = {...report, findings: [finding]};
    context.sampleFinding = finding;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    assert.match(elements["report-detail"].textContent, /Original citation group/);
    assert.equal(elements["report-detail"].children[1].children.find(item =>
        item.tagName === "BLOCKQUOTE").textContent, "(Lee and Tan, 2022; Smith, 2023)");

    context.sampleFinding = {...finding, excerpt: "(Lee and Tan, 2022; " + "A".repeat(220) + "…"};
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    assert.match(elements["report-detail"].textContent, /Citation excerpt/);
    assert.equal(elements["report-detail"].children[1].children.find(item =>
        item.tagName === "BLOCKQUOTE").textContent, "Lee and Tan, 2022");
});

test("IEEE textual rule explains grouped numbers with separate-bracket example", () => {
    const {elements, context} = loadHomeScript();
    const finding = {...report.findings[0], objective: "O3", issue_type: "IEEE_GROUPED_NUMBERS",
        rule_id: "IEEE-CIT-03", state: "CONFIRMED", citation_ids: ["cit1", "cit2"],
        citation_evidence: [{citation_id: "cit1", text: "5"}, {citation_id: "cit2", text: "6"}],
        excerpt: "[5, 6]", explanation: "Use separate brackets for IEEE reference numbers."};
    context.sampleReport = {...report, findings: [finding]};
    context.sampleFinding = finding;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    const detail = elements["report-detail"].textContent;
    assert.match(detail, /Multiple IEEE reference numbers/);
    assert.match(detail, /\[5, 6\]/);
    assert.match(detail, /\[5\], \[6\]/);
    assert.doesNotMatch(detail, /\[1\], \[2\]/);
    assert.equal(detail.split("Multiple IEEE reference numbers").length - 1, 1);
    assert.match(detail, /check.*reference numbers/i);
    assert.doesNotMatch(detail, /IEEE-CIT-03|Applicable textual rule/);
});

test("IEEE range example uses actual numbers and uncertain text labels generic examples", () => {
    const {elements, context} = loadHomeScript();
    const finding = {...report.findings[0], objective: "O3", issue_type: "IEEE_RANGE_NOTATION",
        rule_id: "IEEE-CIT-01", state: "CONFIRMED", citation_ids: ["cit1", "cit2", "cit3"],
        citation_evidence: ["7", "8", "9"].map((number, index) =>
            ({citation_id: `cit${index + 1}`, text: number})),
        excerpt: "[7]-[9]", explanation: "List each IEEE reference number in its own brackets."};
    context.sampleReport = {...report, findings: [finding]};
    context.sampleFinding = finding;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    assert.match(elements["report-detail"].textContent, /\[7\], \[8\], \[9\]/);
    assert.doesNotMatch(elements["report-detail"].textContent, /\[1\], \[2\], \[3\]/);

    context.sampleFinding = {...finding, excerpt: "[7]-[" + "9".repeat(240) + "…"};
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    assert.match(elements["report-detail"].textContent, /Format example \(numbers illustrative\)/);
});

test("APA journal rule explains the missing separator while retaining review uncertainty", () => {
    const {elements, context} = loadHomeScript();
    const finding = {...report.findings[0], objective: "O3", issue_type: "APA_DATE_SEPARATOR",
        rule_id: "APA-REF-01", state: "REVIEW_REQUIRED", citation_ids: [],
        reference_ids: ["ref1"], reference_evidence: [{reference_id: "ref1",
            text: "Lee, A. (2022) Article title. Journal, 1, 10–20.", source_locations: []}],
        explanation: "The APA journal reference is missing a period after its date."};
    context.sampleReport = {...report, findings: [finding]};
    context.sampleFinding = finding;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    const detail = elements["report-detail"].textContent;
    assert.match(detail, /Period after an APA journal date/);
    assert.match(detail, /entry boundary may be uncertain/i);
    assert.match(detail, /check the date/i);
    assert.doesNotMatch(detail, /Correct example/);
});

test("IEEE journal order explanation names the fields and gives a short example", () => {
    const {elements, context} = loadHomeScript();
    const finding = {...report.findings[0], objective: "O3", issue_type: "IEEE_JOURNAL_FIELD_ORDER",
        rule_id: "IEEE-REF-04", state: "CONFIRMED", citation_ids: [], reference_ids: ["ref1"],
        reference_evidence: [{reference_id: "ref1",
            text: "A. Lee, \"Article,\" Journal, vol. 1, 2022, pp. 10–20.", source_locations: []}],
        explanation: "The IEEE journal publication year appears before its page range."};
    context.sampleReport = {...report, findings: [finding]};
    context.sampleFinding = finding;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    const detail = elements["report-detail"].textContent;
    assert.match(detail, /IEEE journal page and year order/);
    assert.match(detail, /year appears before the page range/i);
    assert.match(detail, /pp\. 10–20, 2022/);
    assert.doesNotMatch(detail, /IEEE-REF-04|Applicable textual rule/);
});

test("Crossref difference names only compared fields and keeps values in evidence", () => {
    const {elements, context} = loadHomeScript();
    const finding = {...report.findings[0], objective: "O2", issue_type: "CROSSREF_POSSIBLE_MISMATCH",
        state: "REVIEW_REQUIRED", citation_ids: [], reference_ids: ["ref1"],
        reference_evidence: [{reference_id: "ref1", text: "A journal reference.", source_locations: []}],
        explanation: "Crossref metadata differs from this reference in one or more fields."};
    context.sampleReport = {...report, findings: [finding], verification: [{reference_id: "ref1",
        status: "POSSIBLE_MISMATCH", comparisons: [
            {field: "authors", status: "DIFFERENT", local_value: "Smith", crossref_value: "Jones"},
            {field: "publication_year", status: "DIFFERENT", local_value: "2022", crossref_value: "2023"},
            {field: "title", status: "UNAVAILABLE", local_value: "A very long title", crossref_value: null},
        ]}]};
    context.sampleFinding = finding;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    const detail = elements["report-detail"];
    const why = detail.children[1].children.find(item => item.className === "report-explanation");
    assert.match(why.textContent, /first author's surname/i);
    assert.match(why.textContent, /publication year/i);
    assert.match(why.textContent, /publisher/i);
    assert.doesNotMatch(why.textContent, /Smith|Jones|2022|2023|A very long title|incorrect|error/i);
    assert.match(detail.textContent, /Crossref first author's surname/);
    assert.match(detail.textContent, /Document: Smith/);
    assert.match(detail.textContent, /Crossref: Jones/);
    assert.doesNotMatch(detail.textContent, /Crossref article title/);
});

test("Saved Crossref finding without comparable metadata does not claim a field mismatch", () => {
    const {elements, context} = loadHomeScript();
    const finding = {...report.findings[0], objective: "O2", issue_type: "CROSSREF_POSSIBLE_MISMATCH",
        state: "REVIEW_REQUIRED", citation_ids: [], reference_ids: ["ref1"],
        explanation: "Crossref metadata differs from this reference."};
    context.sampleReport = {...report, findings: [finding], verification: [{reference_id: "ref1",
        status: "API_UNAVAILABLE", comparisons: [{field: "title", status: "UNAVAILABLE",
            local_value: "Article title", crossref_value: null}]}]};
    context.sampleFinding = finding;
    vm.runInContext("renderFindingDetail(sampleFinding, sampleReport)", context);
    const why = elements["report-detail"].children[1].children.find(item =>
        item.className === "report-explanation").textContent;
    assert.match(why, /no supported Crossref field difference/i);
    assert.doesNotMatch(why, /metadata differs|Crossref: null|incorrect/i);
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

test("O2 summary counts visible issues rather than successful processing statistics", () => {
    const {elements, context} = loadHomeScript();
    context.sampleReport = {...report, findings: [], matching: [
        {citation_id: "cit1", status: "DIRECT"},
        {citation_id: "cit2", status: "PROBABLE"},
        {citation_id: "cit3", status: "UNRESOLVED"},
    ], verification: [
        {reference_id: "ref1", status: "CONSISTENT"},
        {reference_id: "ref2", status: "NOT_FOUND"},
    ], summary: {...report.summary, confirmed_issues: 0, review_required_findings: 0,
        by_objective: {...report.summary.by_objective,
            O2: {confirmed: 0, review_required: 0, unverified: 0}}}};
    vm.runInContext("renderReport(sampleReport)", context);
    const o2 = elements["report-counts"].children[1];
    assert.match(o2.textContent, /0 Likely Matches/);
    assert.match(o2.textContent, /0 Crossref Differences/);
    assert.doesNotMatch(o2.textContent, /direct match|probable link|reference verified|confirmed/);
    assert.doesNotMatch(elements["report-findings"].textContent, /Possible Citation/);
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

test("Long genuine Crossref difference remains visible with a short preview", () => {
    const {elements, context} = loadHomeScript();
    context.sampleReport = {...report, findings: [
        report.findings[0],
        {...report.findings[1], issue_type: "CROSSREF_POSSIBLE_MISMATCH", state: "REVIEW_REQUIRED",
            citation_ids: [], reference_ids: ["ref000001"],
            excerpt: "Long journal reference " + "A".repeat(300) + " https://doi.org/10.1000/very-long-id",
            explanation: "Crossref metadata differs from the reference."},
    ], verification: [{reference_id: "ref000001", status: "POSSIBLE_MISMATCH",
        comparisons: [{field: "publication_year", status: "DIFFERENT",
            local_value: "2022", crossref_value: "2023"}]}]};
    vm.runInContext("renderReport(sampleReport)", context);
    const second = elements["report-findings"].children[1].children[0];
    assert.ok(second.children[1].children[0].textContent.length <= 110);
    assert.match(second.textContent, /Review required/);
    assert.equal(second.children[2].className, "finding-status");
    assert.equal(second.children[2].children[0].textContent, "Crossref differ");
    second.click();
    assert.match(elements["report-detail"].textContent, /Possible Crossref difference/);
    assert.match(elements["report-detail"].textContent, /Journal reference in document/);
    assert.match(elements["report-detail"].textContent, /Crossref publication year/);
    assert.match(elements["report-detail"].textContent, /Document: 2022/);
    assert.match(elements["report-detail"].textContent, /very-long-id/);
    assert.equal(second["aria-pressed"], "true");
    assert.equal(elements["report-findings"].children[0].children[0]["aria-pressed"], "false");
});

test("Older saved Crossref-only limitation is hidden without changing JSON", () => {
    const {elements, context} = loadHomeScript();
    const original = {...report.findings[1], issue_type: "CROSSREF_INSUFFICIENT_EVIDENCE",
        state: "UNVERIFIED", citation_ids: [], reference_ids: ["ref000001"],
        explanation: "This reference lacks enough reliable data for Crossref verification."};
    context.sampleReport = {...report, findings: [original], verification: [
        {reference_id: "ref000001", status: "INSUFFICIENT_EVIDENCE",
            reason: "uncertain_reference_boundary", attempted: false}]};
    vm.runInContext("renderReport(sampleReport)", context);
    assert.doesNotMatch(elements["report-findings"].textContent, /Reference boundary uncertain/);
    assert.equal(elements["report-detail"].textContent, "No finding to review.");
    assert.match(elements["report-total"].textContent, /^0 findings/);
    assert.equal(context.sampleReport.findings[0].explanation, original.explanation);
    assert.equal(context.sampleReport.verification[0].reason, "uncertain_reference_boundary");
});

test("Crossref-only limitations do not inflate visible totals or hide real issues", () => {
    const {elements, context} = loadHomeScript();
    const hidden = ["CROSSREF_NOT_FOUND", "CROSSREF_API_UNAVAILABLE",
        "CROSSREF_INSUFFICIENT_EVIDENCE", "CROSSREF_REFERENCE_UNCERTAIN",
        "CROSSREF_AMBIGUOUS"].map((issue_type, index) => ({...report.findings[1],
            finding_id: `hidden-${index}`, issue_type, objective: "O2",
            state: issue_type === "CROSSREF_AMBIGUOUS" ? "REVIEW_REQUIRED" : "UNVERIFIED",
            citation_ids: [], reference_ids: ["ref000001"], excerpt: issue_type}));
    const visible = [report.findings[0], report.findings[1],
        {...report.findings[1], finding_id: "difference", issue_type: "CROSSREF_POSSIBLE_MISMATCH",
            citation_ids: [], reference_ids: ["ref000001"]},
        {...report.findings[1], finding_id: "rule", issue_type: "APA_JOURNAL_ORDER",
            objective: "O3", rule_id: "APA-REF-01"}];
    context.sampleReport = {...report, findings: [...hidden, ...visible], verification: [
        {reference_id: "ref000001", status: "NOT_FOUND"},
        {reference_id: "ref000002", status: "CONSISTENT"}]};
    vm.runInContext("renderReport(sampleReport)", context);
    assert.equal(elements["report-findings"].children.length, 4);
    assert.equal(elements["report-total"].textContent, "4 findings");
    assert.doesNotMatch(elements["report-findings"].textContent,
        /CROSSREF_NOT_FOUND|CROSSREF_API_UNAVAILABLE|CROSSREF_AMBIGUOUS/);
    assert.match(elements["report-findings"].textContent, /Possible Crossref difference/);
    assert.match(elements["report-counts"].children[1].textContent, /Crossref Differences/);
    assert.doesNotMatch(elements["report-counts"].children[1].textContent, /reference verified/);
    assert.equal(context.sampleReport.findings.length, 9);
    assert.equal(context.sampleReport.verification[0].status, "NOT_FOUND");
});

test("Summary cards count visible finding types for an older saved report", () => {
    const {elements, context} = loadHomeScript();
    const base = report.findings[0];
    const uncertain = report.findings[1];
    context.sampleReport = {...report, findings: [
        base,
        {...base, finding_id: "missing2"},
        {...base, finding_id: "uncited", issue_type: "UNCITED_REFERENCE"},
        {...base, finding_id: "duplicate", issue_type: "DUPLICATE_REFERENCE"},
        uncertain,
        {...uncertain, finding_id: "possible", citation_ids: ["cit4"]},
        {...uncertain, finding_id: "difference", issue_type: "CROSSREF_POSSIBLE_MISMATCH"},
        {...uncertain, finding_id: "rule", objective: "O3", issue_type: "IEEE_TERMINAL_PERIOD"},
        {...uncertain, finding_id: "hidden", issue_type: "CROSSREF_API_UNAVAILABLE"},
    ], matching: [{citation_id: "cit000003", reason: "accent_folded_author", status: "PROBABLE"}]};
    vm.runInContext("renderReport(sampleReport)", context);
    assert.equal(elements["report-total"].textContent, "8 findings");
    const cards = elements["report-counts"].children;
    assert.match(cards[0].textContent, /4.*2 Missing · 1 Uncited · 1 Duplicate/);
    assert.match(cards[1].textContent, /3.*1 Likely Matches · 1 Possible Matches · 1 Crossref Differences/);
    assert.match(cards[2].textContent, /1.*1 Rule Finding/);
    assert.equal(elements["report-findings"].children.length, 8);
});

test("Six prototype finding tags keep issue type separate from review state", () => {
    const {context} = loadHomeScript();
    const cases = [
        ["MISSING_REFERENCE", "O1", "No exact match"],
        ["UNCITED_REFERENCE", "O1", "Not cited"],
        ["DUPLICATE_REFERENCE", "O1", "Duplicate"],
        ["CITATION_REFERENCE_UNCERTAIN", "O2", "Likely match"],
        ["CROSSREF_POSSIBLE_MISMATCH", "O2", "Crossref differ"],
        ["APA_JOURNAL_PUNCTUATION", "O3", "Rule flagged"],
    ];
    context.sampleReport = {...report, matching: [{citation_id: "cit000003",
        reason: "accent_folded_authors_and_date;reference_entry_boundary_uncertain"}]};
    for (const [issue_type, objective, expected] of cases) {
        context.sampleFinding = {issue_type, objective, citation_ids: ["cit000003"],
            reference_ids: ["ref000001"], state: "REVIEW_REQUIRED"};
        const [label] = vm.runInContext("findingTag(sampleFinding, sampleReport)", context);
        assert.equal(label, expected);
        assert.equal(context.sampleFinding.state, "REVIEW_REQUIRED");
    }
    context.sampleReport.matching[0].reason = "author_match_publication_year_conflict";
    assert.equal(vm.runInContext("findingTag(sampleFinding = {...sampleFinding, " +
        "issue_type: 'CITATION_REFERENCE_UNCERTAIN'}, sampleReport)[0]", context),
    "Possible match");
});

test("Finding-specific details show full source evidence and honest uncertainty", () => {
    const {elements, context} = loadHomeScript();
    const source = [{page_number: 2}];
    const reference1 = {reference_id: "ref1", entry_index: 0,
        text: "Lee, A. (2022). Complete first reference. https://doi.org/10.1234/first",
        source_locations: source};
    const reference2 = {reference_id: "ref2", entry_index: 1,
        text: "Lee, A. (2022). Complete repeated reference.", source_locations: source};
    const base = {...report.findings[0], state: "REVIEW_REQUIRED", source_locations: source,
        citation_ids: [], reference_ids: ["ref1"], reference_evidence: [reference1],
        citation_evidence: [], excerpt: "short preview"};
    const findings = [
        {...base, issue_type: "UNCITED_REFERENCE"},
        {...base, issue_type: "DUPLICATE_REFERENCE", reference_ids: ["ref1", "ref2"],
            reference_evidence: [reference1, reference2]},
        {...base, objective: "O2", issue_type: "CROSSREF_POSSIBLE_MISMATCH"},
        {...base, objective: "O3", issue_type: "APA_JOURNAL_ORDER", rule_id: "APA-REF-01"},
    ];
    context.sampleReport = {...report, findings, verification: [{reference_id: "ref1",
        comparisons: [{field: "publication_year", status: "DIFFERENT",
            local_value: "2022", crossref_value: "2023"}]}]};
    vm.runInContext("renderReport(sampleReport)", context);
    assert.match(elements["report-detail"].textContent, /In-text citation check/);
    assert.match(elements["report-detail"].textContent, /Complete first reference/);
    const rows = elements["report-findings"].children;
    rows[1].children[0].click();
    assert.match(elements["report-detail"].textContent, /First occurrence/);
    assert.match(elements["report-detail"].textContent, /Repeated occurrence/);
    rows[2].children[0].click();
    assert.match(elements["report-detail"].textContent, /Crossref publication year/);
    assert.match(elements["report-detail"].textContent, /Document: 2022/);
    rows[3].children[0].click();
    assert.doesNotMatch(elements["report-detail"].textContent, /Applicable textual rule/);
    assert.doesNotMatch(elements["report-detail"].textContent, /APA-REF-01/);
    assert.doesNotMatch(elements["report-findings"].textContent, /Complete first reference/);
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

test("Pending check blocks repeated submissions and in-app interaction", async () => {
    const {elements, context, windowListeners} = loadHomeScript();
    context.sampleFile = {name: "paper.docx", size: 120};
    vm.runInContext("chooseFile(sampleFile)", context);
    elements["citation-style"].value = "apa7";
    let resolveRequest;
    let requests = 0;
    context.fetch = () => {
        requests++;
        return new Promise(resolve => { resolveRequest = resolve; });
    };
    const pending = elements["check-button"].listeners.click();
    await Promise.resolve();
    assert.equal(elements["processing-dialog"].open, true);
    assert.equal(context.document.body["aria-busy"], "true");
    assert.equal(elements["check-button"].disabled, true);
    await elements["check-button"].listeners.click();
    assert.equal(requests, 1);
    let cancelled = false;
    elements["processing-dialog"].listeners.cancel({preventDefault() { cancelled = true; }});
    assert.equal(cancelled, true);
    let warned = false;
    const leave = {preventDefault() { warned = true; }};
    windowListeners.beforeunload(leave);
    assert.equal(warned, true);
    resolveRequest({ok: true, status: 200, json: async () => ({report, message: "Ready"})});
    await pending;
    assert.equal(elements["processing-dialog"].open, false);
    assert.equal(elements["check-button"].disabled, false);
    assert.equal(context.document.body["aria-busy"], undefined);
    assert.equal(context.document.getElementById("report-view").hidden, false);
});

test("A failed request clears the overlay and permits another check", async () => {
    const {elements, context} = loadHomeScript();
    context.sampleFile = {name: "paper.pdf", size: 120};
    vm.runInContext("chooseFile(sampleFile)", context);
    elements["citation-style"].value = "ieee";
    let requests = 0;
    context.fetch = async () => {
        requests++;
        if (requests === 1) throw new Error("network timeout");
        return {ok: true, status: 200, json: async () => ({report, message: "Ready"})};
    };
    await elements["check-button"].listeners.click();
    assert.equal(elements["processing-dialog"].open, false);
    assert.equal(elements["check-button"].disabled, false);
    assert.match(elements["upload-feedback"].textContent, /try again/);
    await elements["check-button"].listeners.click();
    assert.equal(requests, 2);
    assert.equal(elements["report-view"].hidden, false);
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
    assert.equal(elements["style-switch-dialog"].open, undefined);
});

for (const [selected, detected, selectedName, detectedName] of [
    ["apa7", "ieee", "APA 7th Edition", "IEEE"],
    ["ieee", "apa7", "IEEE", "APA 7th Edition"],
]) {
    test(`${selectedName} selected, confirmed ${detectedName} suggestion rechecks the same file`, async () => {
        const {elements, context} = loadHomeScript();
        const file = {name: "paper.docx", size: 120};
        context.sampleFile = file;
        vm.runInContext("chooseFile(sampleFile)", context);
        elements["citation-style"].value = selected;
        elements["check-button"].dataset.uploadUrl = "/check";
        context.FormData = class {
            constructor() { this.fields = []; }
            append(name, value) { this.fields.push([name, value]); }
        };
        let destination = "";
        context.window.location.assign = url => { destination = url; };
        const requests = [];
        context.fetch = async (_url, options) => {
            requests.push(options.body.fields);
            return requests.length === 1 ? {ok: false, status: 422, json: async () => ({
                error_code: "CITATION_STYLE_MISMATCH", detected_style: detected,
                message: `Citation Style Mismatch: This document appears to use ${detectedName}, but ${selectedName} was selected.`
            })} : {ok: true, status: 200, json: async () => ({report, saved: true, check_id: 42})};
        };
        await elements["check-button"].listeners.click();
        assert.equal(requests.length, 1);
        assert.equal(elements["processing-dialog"].open, false);
        assert.equal(elements["style-switch-dialog"].open, true);
        assert.match(elements["style-switch-message"].textContent,
            new RegExp(`appears to use ${detectedName}, but you selected ${selectedName}`));
        assert.equal(elements["style-switch-confirm"].textContent, `Switch to ${detectedName} and Check`);
        assert.equal(elements["citation-style"].value, selected);
        assert.equal(vm.runInContext("selectedFile", context), file);
        await elements["style-switch-confirm"].listeners.click();
        assert.equal(requests.length, 2);
        assert.equal(requests[1].find(([name]) => name === "document")[1], file);
        assert.equal(requests[1].find(([name]) => name === "citation_style")[1], detected);
        assert.equal(elements["citation-style"].value, detected);
        assert.equal(elements["style-switch-dialog"].open, false);
        assert.equal(destination, "/report/42?from=home");
    });
}

test("Cancel keeps the chosen style and file without checking again", async () => {
    const {elements, context} = loadHomeScript();
    context.sampleFile = {name: "ieee-paper.docx", size: 120};
    vm.runInContext("chooseFile(sampleFile)", context);
    elements["citation-style"].value = "apa7";
    let requests = 0;
    context.fetch = async () => {
        requests++;
        return {ok: false, status: 422, json: async () => ({
            error_code: "CITATION_STYLE_MISMATCH", detected_style: "ieee",
            message: "Citation Style Mismatch: This document appears to use IEEE, but APA 7th Edition was selected."})};
    };
    await elements["check-button"].listeners.click();
    await elements["check-button"].listeners.click();
    assert.equal(requests, 1);
    elements["style-switch-cancel"].click();
    assert.equal(elements["style-switch-dialog"].open, false);
    assert.equal(elements["citation-style"].value, "apa7");
    assert.equal(vm.runInContext("selectedFile", context), context.sampleFile);
    assert.equal(elements["report-view"].hidden, true);
    assert.equal(elements["home-main"].hidden, false);
});

test("A second mismatch after confirmation does not start a switching loop", async () => {
    const {elements, context} = loadHomeScript();
    context.sampleFile = {name: "mixed-paper.docx", size: 120};
    vm.runInContext("chooseFile(sampleFile)", context);
    elements["citation-style"].value = "apa7";
    let requests = 0;
    context.fetch = async () => {
        requests++;
        const detected = requests === 1 ? "ieee" : "apa7";
        return {ok: false, status: 422, json: async () => ({
            error_code: "CITATION_STYLE_MISMATCH", detected_style: detected,
            message: "Citation Style Mismatch: Please review the selected style."})};
    };
    await elements["check-button"].listeners.click();
    await elements["style-switch-confirm"].listeners.click();
    assert.equal(requests, 2);
    assert.equal(elements["style-switch-dialog"].open, false);
    assert.match(elements["upload-error"].textContent, /Please review the selected style/);
    assert.equal(elements["report-view"].hidden, true);
});

test("An unrelated or incomplete 422 does not suggest a style", async () => {
    const {elements, context} = loadHomeScript();
    context.sampleFile = {name: "paper.docx", size: 120};
    vm.runInContext("chooseFile(sampleFile)", context);
    elements["citation-style"].value = "apa7";
    context.fetch = async () => ({ok: false, status: 422, json: async () => ({
        error_code: "CITATION_STYLE_MISMATCH", detected_style: "unknown",
        message: "Style evidence is inconclusive."})});
    await elements["check-button"].listeners.click();
    assert.equal(elements["style-switch-dialog"].open, undefined);
    assert.equal(elements["upload-feedback"].textContent, "Style evidence is inconclusive.");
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
