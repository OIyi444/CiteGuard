const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadDeleteScript(dialogSupported = true) {
    const listeners = {};
    let posts = 0;
    let confirms = 0;
    const trigger = {dataset: {deleteUrl: "/history/42/delete", filename: 'real "paper".pdf'},
        addEventListener(name, callback) { listeners.trigger = callback; },
        focus() { this.focused = true; }};
    const dialog = {addEventListener(name, callback) { listeners[name] = callback; },
        showModal: dialogSupported ? function () { this.open = true; } : undefined,
        close() { this.open = false; listeners.close?.(); }};
    const form = {action: "", requestSubmit() { posts++; }};
    const name = {textContent: ""};
    const cancel = {addEventListener(name, callback) { listeners.cancel = callback; },
        focus() { this.focused = true; }};
    const elements = {"delete-history-dialog": dialog, "delete-history-form": form,
        "delete-document-name": name, "delete-cancel": cancel};
    const document = {getElementById: id => elements[id],
        querySelectorAll: () => [trigger]};
    const window = {confirm() { confirms++; return false; }};
    const context = vm.createContext({document, window});
    const file = path.join(__dirname, "..", "..", "static", "js", "history_delete.js");
    vm.runInContext(fs.readFileSync(file, "utf8"), context, {filename: file});
    return {listeners, trigger, dialog, form, name, cancel, window,
        posts: () => posts, confirms: () => confirms};
}

test("Trash first opens a modal with the actual filename and Cancel sends no POST", () => {
    const ui = loadDeleteScript();
    ui.listeners.trigger();
    assert.equal(ui.dialog.open, true);
    assert.equal(ui.form.action, "/history/42/delete");
    assert.equal(ui.name.textContent, 'real "paper".pdf');
    assert.equal(ui.cancel.focused, true);
    assert.equal(ui.posts(), 0);
    ui.listeners.cancel();
    assert.equal(ui.dialog.open, false);
    assert.equal(ui.trigger.focused, true);
    assert.equal(ui.posts(), 0);
});

test("Without dialog support a declined native confirmation does not submit", () => {
    const ui = loadDeleteScript(false);
    ui.listeners.trigger();
    assert.equal(ui.confirms(), 1);
    assert.equal(ui.posts(), 0);
});

test("Report HTML follows the prototype structure without the old results section", () => {
    const template = fs.readFileSync(
        path.join(__dirname, "..", "..", "templates", "_report_view.html"), "utf8");
    assert.match(template, /report-summary-section/);
    assert.match(template, /report-overview-document/);
    assert.match(template, /Detailed Findings/);
    assert.match(template, /Review State/);
    assert.match(template, /report-detail/);
    assert.doesNotMatch(template, /Matching and Crossref results/);
    assert.doesNotMatch(template, /id="report-matching"|id="report-crossref"/);
});
