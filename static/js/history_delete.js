// Trash 只打开确认 dialog；POST 必须由用户第二次选择 Delete 才发送。
const deleteDialog = document.getElementById("delete-history-dialog");
const deleteForm = document.getElementById("delete-history-form");
const deleteName = document.getElementById("delete-document-name");
const deleteCancel = document.getElementById("delete-cancel");
let deleteTrigger = null;

for (const button of document.querySelectorAll(".delete-record-button")) {
    button.addEventListener("click", () => {
        deleteTrigger = button;
        deleteForm.action = button.dataset.deleteUrl;
        deleteName.textContent = button.dataset.filename;
        if (typeof deleteDialog.showModal === "function") {
            deleteDialog.showModal();
            deleteCancel.focus();
        } else if (window.confirm(
                'Delete the checking record for "' + button.dataset.filename +
                '"? This action cannot be undone.')) {
            deleteForm.requestSubmit();
        }
    });
}

deleteCancel.addEventListener("click", () => deleteDialog.close());
deleteDialog.addEventListener("close", () => deleteTrigger?.focus());
