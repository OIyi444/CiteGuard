const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

class Element {
    constructor() { this.children = []; this.listeners = {}; this.dataset = {}; this.hidden = true; }
    set textContent(value) { this.text = String(value); this.children = []; }
    get textContent() { return (this.text || "") + this.children.map(child => child.textContent).join(" "); }
    set innerHTML(_) { throw new Error("Stored report text must not be HTML"); }
    addEventListener(event, callback) { this.listeners[event] = callback; }
    append(...items) { this.children.push(...items); }
    replaceChildren(...items) { this.children = [...items]; this.text = ""; }
    setAttribute(name, value) { this[name] = value; }
    focus() { this.focused = true; }
    click() { this.listeners.click?.(); }
}

test("Saved report reuses the renderer and Back returns to History", () => {
    const elements = new Map();
    const report = {document: {filename: "saved.pdf", document_type: "PDF",
        citation_style: "APA7", checked_at: "2026-11-06T10:00:00+00:00",
        page_count: 2, processing_status: "SUCCESS", reference_region_status: "FOUND"},
        summary: {confirmed_issues: 0, review_required_findings: 0, unverified_items: 0,
            by_objective: Object.fromEntries(["O1", "O2", "O3"].map(name => [name,
                {confirmed: 0, review_required: 0, unverified: 0}]))},
        findings: [{finding_id: "old-rule", objective: "O3", issue_type: "APA_AUTHOR_CONNECTOR",
            state: "CONFIRMED", rule_id: "APA-CIT-01", citation_ids: ["cit1"], reference_ids: [],
            source_locations: [{page_number: 2}], excerpt: "(Lee and Tan, 2022)",
            citation_evidence: [{citation_id: "cit1", text: "Lee and Tan, 2022"}],
            explanation: "Use & between two authors in an APA parenthetical citation."}],
        matching: [], verification: [], crossref_requested: false};
    const get = id => {
        if (id === "home-main") return null;
        if (!elements.has(id)) elements.set(id, new Element());
        return elements.get(id);
    };
    get("saved-report-data").textContent = JSON.stringify(report);
    get("report-back").dataset.backUrl = "/history";
    let navigation;
    const context = vm.createContext({document: {getElementById: get, createElement: () => new Element()},
        window: {location: {assign: url => { navigation = url; }}}});
    for (const name of ["report.js", "saved_report.js"]) {
        const file = path.join(__dirname, "..", "..", "static", "js", name);
        vm.runInContext(fs.readFileSync(file, "utf8"), context, {filename: file});
    }
    assert.equal(get("report-view").hidden, false);
    assert.equal(get("report-document").textContent, "saved.pdf");
    assert.equal(get("report-save-status").textContent, "");
    assert.equal(get("report-save-status").hidden, true);
    assert.match(get("report-detail").textContent, /\(Lee and Tan, 2022\)/);
    assert.match(get("report-detail").textContent, /Two-author APA parenthetical citation/);
    assert.match(get("report-detail").textContent, /Why was this flagged\?/);
    assert.doesNotMatch(get("report-findings").textContent, /APA-CIT-01/);
    assert.doesNotMatch(get("report-detail").textContent, /APA-CIT-01|Applicable textual rule/);
    assert.equal(report.findings[0].rule_id, "APA-CIT-01");
    get("report-back").click();
    assert.equal(navigation, "/history");
});
