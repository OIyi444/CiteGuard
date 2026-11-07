// Keep the Google link in sync with Stay Signed In. / 让 Google 登录链接跟随保持登录选项。
const rememberCheckbox = document.getElementById('stay_signed_in');
const googleButton = document.querySelector('.google-button');
const googleUrl = googleButton.getAttribute('href');

function updateGoogleUrl() {
    googleButton.href = googleUrl + (rememberCheckbox.checked ? '?remember=1' : '');
}

rememberCheckbox.addEventListener('change', updateGoogleUrl);
googleButton.addEventListener('click', updateGoogleUrl);
updateGoogleUrl();

// Briefly show password reset success on Sign In. / 在登录页短暂显示密码重设成功提示。
const resetSuccessNotice = document.querySelector('.reset-success');
if (resetSuccessNotice) {
    setTimeout(() => resetSuccessNotice.remove(), 2000);
}
