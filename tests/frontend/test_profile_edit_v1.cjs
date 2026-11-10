const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadProfile() {
    const listeners = {};
    const input = {files: [], click() { this.opened = true; },
        addEventListener(name, callback) { listeners[`input-${name}`] = callback; }};
    const preview = {hidden: true, src: "", getAttribute() { return null; },
        removeAttribute(name) { if (name === "src") this.src = ""; }};
    const initial = {hidden: false};
    const pictureName = {textContent: ""};
    const save = {hidden: true};
    const pictureActions = {hidden: true};
    const choose = {addEventListener(name, callback) { listeners[`choose-${name}`] = callback; }};
    const form = {reset() { this.resetCalled = true; }};
    const usernameInput = {readOnly: true, value: "Alice", focus() { this.focused = true; },
        select() { this.selected = true; }};
    const edit = {hidden: false, addEventListener(name, callback) { listeners[`edit-${name}`] = callback; }};
    const actions = {hidden: true};
    const cancel = {addEventListener(name, callback) { listeners[`cancel-${name}`] = callback; }};
    const elements = {"profile-picture-input": input, "profile-picture-preview": preview,
        "profile-initial": initial, "profile-picture-name": pictureName,
        "profile-picture-save": save, "profile-picture-choose": choose,
        "profile-picture-actions": pictureActions,
        "profile-username-form": form, "profile-username-input": usernameInput,
        "profile-username-edit": edit, "profile-username-actions": actions,
        "profile-username-cancel": cancel};
    const revoked = [];
    const script = path.join(__dirname, "..", "..", "static", "js", "profile.js");
    vm.runInNewContext(fs.readFileSync(script, "utf8"), {
        document: {getElementById: id => elements[id]},
        window: {addEventListener(name, callback) { listeners[`window-${name}`] = callback; }},
        URL: {createObjectURL: () => "blob:preview", revokeObjectURL: url => revoked.push(url)},
    }, {filename: script});
    return {listeners, input, preview, initial, pictureName, save, pictureActions,
        usernameInput, edit, actions, form, revoked};
}

test("Avatar corner icon opens picker and selection shows preview before save", () => {
    const ui = loadProfile();
    ui.listeners["choose-click"]();
    assert.equal(ui.input.opened, true);
    ui.input.files = [{name: "photo.png", type: "image/png", size: 100}];
    ui.listeners["input-change"]();
    assert.equal(ui.preview.src, "blob:preview");
    assert.equal(ui.preview.hidden, false);
    assert.equal(ui.initial.hidden, true);
    assert.equal(ui.save.hidden, false);
    assert.equal(ui.pictureActions.hidden, false);
    assert.equal(ui.pictureName.textContent, "photo.png");
    ui.listeners["window-pagehide"]();
    assert.deepEqual(ui.revoked, ["blob:preview"]);
});

test("Invalid picture stays unsaved and inline username editor can cancel", () => {
    const ui = loadProfile();
    ui.input.files = [{name: "bad.svg", type: "image/svg+xml", size: 100}];
    ui.listeners["input-change"]();
    assert.equal(ui.save.hidden, true);
    assert.equal(ui.initial.hidden, false);
    assert.match(ui.pictureName.textContent, /JPG, PNG or WebP/);
    ui.listeners["edit-click"]();
    assert.equal(ui.usernameInput.readOnly, false);
    assert.equal(ui.usernameInput.focused, true);
    assert.equal(ui.edit.hidden, true);
    assert.equal(ui.actions.hidden, false);
    ui.usernameInput.value = "Changed";
    ui.listeners["cancel-click"]();
    assert.equal(ui.usernameInput.value, "Alice");
    assert.equal(ui.usernameInput.readOnly, true);
    assert.equal(ui.edit.hidden, false);
    assert.equal(ui.actions.hidden, true);
});
