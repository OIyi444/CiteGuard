const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadFilters(pickerSupported = true, initialTime = "2026-11-09T23:59:00Z") {
    const listeners = {};
    let submissions = 0;
    let currentTime = new Date(initialTime);
    let midnightUpdate;
    class ClockDate extends Date {
        constructor(...args) { super(...(args.length ? args : [currentTime])); }
        static UTC(...args) { return Date.UTC(...args); }
    }
    const form = {requestSubmit() { submissions++; }};
    const style = {addEventListener(name, callback) { listeners[`style-${name}`] = callback; }};
    const date = {
        addEventListener(name, callback) { listeners[`date-${name}`] = callback; },
        showPicker: pickerSupported ? function () { this.opened = true; } : undefined,
        focus() { this.focused = true; },
    };
    const button = {addEventListener(name, callback) { listeners[`button-${name}`] = callback; }};
    const elements = {"history-filters": form, "history-style": style,
        "history-date": date, "history-date-picker": button};
    const script = path.join(__dirname, "..", "..", "static", "js", "history_filters.js");
    vm.runInNewContext(fs.readFileSync(script, "utf8"),
        {Date: ClockDate, setTimeout: callback => { midnightUpdate = callback; },
            document: {getElementById: id => elements[id]}}, {filename: script});
    return {listeners, date, submissions: () => submissions,
        advance: isoDate => { currentTime = new Date(isoDate); midnightUpdate(); }};
}

test("History style and date changes submit the GET filter form", () => {
    const ui = loadFilters();
    ui.listeners["style-change"]();
    ui.listeners["date-change"]();
    assert.equal(ui.submissions(), 2);
});

test("Calendar button and field open the native date picker", () => {
    const ui = loadFilters();
    ui.listeners["button-click"]();
    assert.equal(ui.date.opened, true);
    ui.date.opened = false;
    ui.listeners["date-click"]();
    assert.equal(ui.date.opened, true);
    const fallback = loadFilters(false);
    fallback.listeners["button-click"]();
    assert.equal(fallback.date.focused, true);
});

test("History date maximum follows the UTC day, including an open page at midnight", () => {
    const ui = loadFilters();
    assert.equal(ui.date.max, "2026-11-09");
    ui.advance("2026-11-10T00:00:01Z");
    assert.equal(ui.date.max, "2026-11-10");
});

test("History maximum updates across a year boundary without resetting an older date", () => {
    const ui = loadFilters(true, "2026-12-31T23:59:00Z");
    ui.date.value = "2025-01-15";
    assert.equal(ui.date.max, "2026-12-31");
    ui.advance("2027-01-01T00:00:01Z");
    ui.listeners["button-click"]();
    assert.equal(ui.date.max, "2027-01-01");
    assert.equal(ui.date.value, "2025-01-15");
});

test("Opening the picker preserves the selected date and allows clearing", () => {
    const ui = loadFilters();
    assert.equal(ui.date.value, undefined);
    ui.date.value = "2025-11-09";
    ui.listeners["button-click"]();
    assert.equal(ui.date.value, "2025-11-09");
    ui.date.value = "";
    ui.listeners["date-change"]();
    assert.equal(ui.submissions(), 1);
});
