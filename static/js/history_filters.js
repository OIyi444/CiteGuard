const historyFilters = document.getElementById("history-filters");
const historyStyle = document.getElementById("history-style");
const historyDate = document.getElementById("history-date");
const historyDatePicker = document.getElementById("history-date-picker");

function refreshHistoryDateMaximum() {
    historyDate.max = new Date().toISOString().slice(0, 10);
}

function scheduleNextUtcDay() {
    const now = new Date();
    refreshHistoryDateMaximum();
    const nextDay = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1);
    setTimeout(scheduleNextUtcDay, nextDay - now.getTime() + 100);
}

scheduleNextUtcDay();

for (const control of [historyStyle, historyDate]) {
    control.addEventListener("change", () => historyFilters.requestSubmit());
}

function openHistoryDatePicker() {
    refreshHistoryDateMaximum();
    if (typeof historyDate.showPicker === "function") {
        historyDate.showPicker();
    } else {
        historyDate.focus();
    }
}

historyDate.addEventListener("click", openHistoryDatePicker);
historyDatePicker.addEventListener("click", openHistoryDatePicker);
