// Find all password visibility buttons. / 找出所有密码显示切换按钮。
document.querySelectorAll('.toggle').forEach((button) => {
    button.addEventListener('click', () => {
        // Find the input linked to this button. / 找到此按钮对应的输入框。
        const input = document.getElementById(button.dataset.target);

        // Check whether the password is currently hidden. / 检查密码目前是否隐藏。
        const visible = input.type === 'password';

        // Switch between hidden and visible text. / 切换隐藏或显示密码。
        input.type = visible ? 'text' : 'password';

        // Update the button's accessibility information. / 更新按钮的辅助功能信息。
        button.setAttribute('aria-pressed', String(visible));
        button.setAttribute(
            'aria-label',
            `${visible ? 'Hide' : 'Show'} ${
                button.dataset.label || (button.dataset.target === 'password'
                    ? 'password'
                    : 'password confirmation')
            }`
        );
    });
});