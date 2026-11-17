const fileInput = document.getElementById("document");
const dropzone = document.getElementById("dropzone");
const formatsMessage = document.getElementById("formats-message");
const selectionMessage = document.getElementById("selection-message");
const selectedFileText = document.getElementById("selected-file");
const uploadError = document.getElementById("upload-error");
const styleSelect = document.getElementById("citation-style");
const feedback = document.getElementById("upload-feedback");
const checkButton = document.getElementById("check-button");
const uploadCsrf = document.getElementById("upload-csrf");
const processingDialog = document.getElementById("processing-dialog");
const styleSwitchDialog = document.getElementById("style-switch-dialog");
const styleSwitchMessage = document.getElementById("style-switch-message");
const styleSwitchConfirm = document.getElementById("style-switch-confirm");
const styleSwitchCancel = document.getElementById("style-switch-cancel");
const styleNames = {apa7: "APA 7th Edition", ieee: "IEEE"};
const maxFileSize = 10 * 1024 * 1024;
let selectedFile = null;
let processing = false;
let pendingStyle = null;
let switchRetryUsed = false;

processingDialog.addEventListener("cancel", event => event.preventDefault());
styleSwitchDialog.addEventListener("cancel", () => { pendingStyle = null; });
styleSwitchCancel.addEventListener("click", () => {
    pendingStyle = null;
    styleSwitchDialog.close();
});
window.addEventListener("beforeunload", event => {
    if (processing) {
        event.preventDefault();
        event.returnValue = "";
    }
});

function endProcessing() {
    processing = false;
    if (processingDialog.open) processingDialog.close();
    document.body.removeAttribute("aria-busy");
    checkButton.disabled = false;
    fileInput.disabled = false;
    styleSelect.disabled = false;
}

function fileError(file) {
    if (!file) {
        return "Select a DOCX or PDF file.";
    }
    const name = file.name.toLowerCase();
    if (!name.endsWith(".docx") && !name.endsWith(".pdf")) {
        return "Choose a DOCX or PDF file.";
    }
    if (file.size === 0) {
        return "Choose a non-empty DOCX or PDF file.";
    }
    if (file.size > maxFileSize) {
        return "Choose a file no larger than 10 MB.";
    }
    return "";
}

function showFeedback(message) {
    feedback.textContent = message;
    feedback.hidden = !message;
}

function showUploadMessage(message = "") {
    const hasError = Boolean(message);
    formatsMessage.hidden = hasError || Boolean(selectedFile);
    selectionMessage.hidden = hasError || !selectedFile;
    uploadError.textContent = message;
    uploadError.hidden = !hasError;
}

function chooseFile(file) {
    pendingStyle = null;
    switchRetryUsed = false;
    reportPanel.hidden = true;
    reportView.hidden = true;
    homeMain.hidden = false;
    const error = fileError(file);
    if (error) {
        selectedFile = null;
        fileInput.value = "";
        selectedFileText.textContent = "";
        showUploadMessage(error);
        showFeedback("");
        return;
    }
    selectedFile = file;
    selectedFileText.textContent = file.name;
    showUploadMessage();
    showFeedback("");
}

fileInput.addEventListener("change", () => {
    chooseFile(fileInput.files[0]);
});

styleSelect.addEventListener("change", () => {
    switchRetryUsed = false;
    reportPanel.hidden = true;
    reportView.hidden = true;
    showUploadMessage();
    showFeedback("");
});

dropzone.addEventListener("dragover", (event) => {
    event.preventDefault();
    dropzone.classList.add("drag-over");
});

dropzone.addEventListener("dragleave", () => {
    dropzone.classList.remove("drag-over");
});

dropzone.addEventListener("drop", (event) => {
    event.preventDefault();
    dropzone.classList.remove("drag-over");
    if (!checkButton.disabled) {
        chooseFile(event.dataTransfer.files[0]);
    }
});

async function checkSelectedFile() {
    if (processing || styleSwitchDialog.open) return;
    const error = fileError(selectedFile);
    if (!selectedFile && !styleSelect.value) {
        showUploadMessage("Select a file and citation style.");
        showFeedback("");
    } else if (error) {
        showUploadMessage(error);
        showFeedback("");
    } else if (!styleSelect.value) {
        showUploadMessage("Select APA 7th Edition or IEEE Style.");
        showFeedback("");
    } else {
        showUploadMessage();
        showFeedback("Checking document...");
        processing = true;
        checkButton.disabled = true;
        fileInput.disabled = true;
        styleSelect.disabled = true;
        document.body.setAttribute("aria-busy", "true");
        processingDialog.showModal();
        const body = new FormData();
        body.append("document", selectedFile);
        body.append("citation_style", styleSelect.value);
        body.append("csrf_token", uploadCsrf.value);
        try {
            const response = await fetch(checkButton.dataset.uploadUrl, {
                method: "POST",
                body,
                credentials: "same-origin",
            });
            const result = await response.json();
            if (response.status === 401) {
                endProcessing();
                window.location.assign("/login");
                return;
            }
            if (response.ok && result.saved === true && Number.isInteger(result.check_id)) {
                endProcessing();
                window.location.assign(`/report/${result.check_id}?from=home`);
                return;
            }
            if (response.ok && result.report) {
                renderReport(result.report, result.message, result.saved !== false);
            } else {
                reportPanel.hidden = true;
                reportView.hidden = true;
            }
            const message = result.message || "The document could not be processed.";
            if (response.status === 422 && result.error_code === "CITATION_STYLE_MISMATCH" &&
                    !switchRetryUsed && styleNames[result.detected_style] &&
                    result.detected_style !== styleSelect.value) {
                pendingStyle = result.detected_style;
                styleSwitchMessage.textContent = `Your document appears to use ${styleNames[pendingStyle]}, ` +
                    `but you selected ${styleNames[styleSelect.value]}. ` +
                    `Would you like to check this document using ${styleNames[pendingStyle]} instead?`;
                styleSwitchConfirm.textContent = `Switch to ${styleNames[pendingStyle]} and Check`;
                showUploadMessage(message);
                showFeedback("");
                endProcessing();
                styleSwitchDialog.showModal();
            } else if (response.status === 422 && message.startsWith("Citation Style Mismatch:")) {
                showUploadMessage(message);
                showFeedback("");
            } else {
                showFeedback(message);
            }
        } catch (error) {
            reportPanel.hidden = true;
            reportView.hidden = true;
            showFeedback("The upload could not be completed. Please try again.");
        } finally {
            endProcessing();
        }
    }
}

checkButton.addEventListener("click", checkSelectedFile);
styleSwitchConfirm.addEventListener("click", async () => {
    const style = pendingStyle;
    pendingStyle = null;
    styleSwitchDialog.close();
    if (!style || switchRetryUsed) return;
    switchRetryUsed = true;
    styleSelect.value = style;
    showUploadMessage();
    await checkSelectedFile();
});
