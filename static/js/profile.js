const pictureInput = document.getElementById("profile-picture-input");
const picturePreview = document.getElementById("profile-picture-preview");
const profileInitial = document.getElementById("profile-initial");
const pictureName = document.getElementById("profile-picture-name");
const pictureSave = document.getElementById("profile-picture-save");
const pictureActions = document.getElementById("profile-picture-actions");
const existingPicture = picturePreview.getAttribute("src");
let previewUrl;

document.getElementById("profile-picture-choose").addEventListener("click", () => pictureInput.click());
pictureInput.addEventListener("change", () => {
    if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
        previewUrl = undefined;
    }
    const file = pictureInput.files[0];
    if (!file) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 2 * 1024 * 1024) {
        pictureInput.value = "";
        pictureName.textContent = "Choose a JPG, PNG or WebP picture no larger than 2 MB.";
        pictureSave.hidden = true;
        pictureActions.hidden = false;
        if (existingPicture) picturePreview.src = existingPicture;
        else picturePreview.removeAttribute("src");
        picturePreview.hidden = !existingPicture;
        profileInitial.hidden = !!existingPicture;
        return;
    }
    previewUrl = URL.createObjectURL(file);
    picturePreview.src = previewUrl;
    picturePreview.hidden = false;
    profileInitial.hidden = true;
    pictureName.textContent = file.name;
    pictureSave.hidden = false;
    pictureActions.hidden = false;
});
window.addEventListener("pagehide", () => { if (previewUrl) URL.revokeObjectURL(previewUrl); });

const usernameInput = document.getElementById("profile-username-input");
const usernameEdit = document.getElementById("profile-username-edit");
const usernameActions = document.getElementById("profile-username-actions");
const savedUsername = usernameInput.value;
usernameEdit.addEventListener("click", () => {
    usernameInput.readOnly = false;
    usernameEdit.hidden = true;
    usernameActions.hidden = false;
    usernameInput.focus();
    usernameInput.select();
});
document.getElementById("profile-username-cancel").addEventListener("click", () => {
    usernameInput.value = savedUsername;
    usernameInput.readOnly = true;
    usernameEdit.hidden = false;
    usernameActions.hidden = true;
});
