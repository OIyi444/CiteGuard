const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function navigation(hasDialogSupport) {
    const listeners = {};
    let opened = false;
    let closed = false;
    const form = {addEventListener: (name, callback) => { listeners[name] = callback; }};
    const dialog = {
        showModal: hasDialogSupport ? () => { opened = true; } : undefined,
        close: () => { closed = true; },
    };
    const close = {addEventListener: (name, callback) => { listeners[`close-${name}`] = callback; }};
    const elements = {"logout-form": form, "logout-dialog": dialog,
        "close-logout-dialog": close};
    const context = vm.createContext({document: {getElementById: id => elements[id]}});
    const file = path.join(__dirname, "..", "..", "static", "js", "navigation.js");
    vm.runInContext(fs.readFileSync(file, "utf8"), context);
    return {listeners, opened: () => opened, closed: () => closed};
}

test("Logout asks for confirmation when dialog is supported", () => {
    const ui = navigation(true);
    let prevented = false;
    ui.listeners.submit({preventDefault() { prevented = true; }});
    assert.equal(prevented, true);
    assert.equal(ui.opened(), true);
    ui.listeners["close-click"]();
    assert.equal(ui.closed(), true);
});

test("Logout retains native POST fallback when dialog is unavailable", () => {
    const ui = navigation(false);
    let prevented = false;
    ui.listeners.submit({preventDefault() { prevented = true; }});
    assert.equal(prevented, false);
    assert.equal(ui.opened(), false);
});
