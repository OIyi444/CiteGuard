// 共用 Logout 确认；没有 dialog API 时仍可直接提交原有 POST 表单。
const logoutForm = document.getElementById("logout-form");
const logoutDialog = document.getElementById("logout-dialog");
const closeLogoutDialog = document.getElementById("close-logout-dialog");

logoutForm.addEventListener("submit", (event) => {
    if (typeof logoutDialog.showModal === "function") {
        event.preventDefault();
        logoutDialog.showModal();
    }
});

closeLogoutDialog.addEventListener("click", () => logoutDialog.close());
