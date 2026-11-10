# CiteGuard V1 Profile 编辑：Username 与头像

## 范围与现状

本次只新增 Username 和 Profile Picture 编辑。Email 保持只读。`student_id` 不变，因此已有 Checking History、Saved Reports、Password Reset 与 Google 身份关联仍按原账号 ID 查找。本次没有更改 MySQL schema、引用检查算法或学术文档上传保存政策。

## 处理流程

- `GET /profile` 读取已登录用户资料，并显示现有头像或用户名首字母。
- `POST /profile/username` 使用 Session 中的 `student_id`、Profile CSRF token 及参数化 SQL 更新 Username。规则与注册使用的字符及长度范围一致：3–50 个 ASCII 字母、数字、点、下划线或连字符；编辑表单额外明确拒绝首尾空格。数据库的唯一索引提供并发冲突的最后保护。成功后重新读取数据库资料，Header 自动显示新名字。
- `POST /profile/picture` 接收最多 2 MB 的 JPG、PNG 或 WebP。`backend/web/profile_assets.py` 用 Pillow 解码实际内容，限制像素数，处理 EXIF 方向，从图片中央裁成不超过 512 × 512 的正方形，再重新编码成 WebP。原始文件名及 metadata 不进入储存文件。文件先写到临时路径，再原子替换旧头像；验证失败不会覆盖旧头像。
- `GET /profile/picture` 必须有已登录 Session，且只读取该 Session 的 `student_id` 对应头像。`app.py` 的模板 context processor 在 Profile、Home、History 与 Report 共用 Header 中提供头像 URL。头像持久存于 Flask `instance/avatars/<student_id>.webp`，该目录已被 Git 排除；无头像时继续显示首字母。
- `static/js/profile.js` 只负责选图预览、客户端提示和 Cancel 交互。服务器仍独立验证内容、大小、Session 与 CSRF。

## V1 Profile UI 修正

Profile summary 的头像固定为正方形区域，外层圆形裁切；右下角小 Camera icon 是选图入口。选图后同一个圆形区域立即预览，确认后才出现 Save picture。Home、History 和 Report 共用 Header 的头像也固定为正方形圆框；窄屏时保留头像并缩小间距。CSS 的 `object-fit: cover` 使旧的非正方形头像也能正常显示；新图片在服务器端从中央裁为正方形，所以储存尺寸与预览一致。极端构图可能仍需用户选择更合适的图片；本任务没有添加手动裁切编辑器。

Username 显示在 Profile Information 的只读输入框中。字段右侧的 Pencil icon 切换到编辑模式，随后显示 Save username 与 Cancel。Cancel 恢复原值；保存仍使用原有 `POST /profile/username` 验证。Email 没有编辑控件。Figma 画面里的统计示例和 Email 编辑不属于这次批准的实现。

## 为什么这样储存

现有 `StudentAccount` 没有头像字段。每个账号只保留一张图片，使用不可编辑的 `student_id` 作为文件键即可避免额外 schema migration，并避免以用户提供的文件名形成路径。另一选择是新增 nullable 数据库字段；目前不需要多头像或外部储存，因此增加数据库字段不会带来实际收益。文件系统需在部署时持久保存并备份 `instance/avatars/`，多台服务器也需共享这处储存。

## 安全与限制

只接受实际可解码的 JPEG/PNG/WebP，不接受 SVG。上传大小上限 2 MB、像素上限 1600 万；重新编码会清除原图 metadata。头像只通过受 Session 保护的 route 提供。Username 编辑不会更改 Email、密码 hash、Google `ExternalIdentity` 或 `student_id`。不提供裁切、滤镜或 Email 编辑。

## 验证

回归测试见 `tests/test_profile_edit_v1.py` 与 `tests/frontend/test_profile_edit_v1.cjs`，包括三个图片格式、替换、无效文件、大小限制、CSRF、登录限制、Username 冲突及各页面 Header。完整执行结果以本次交付的测试日志为准；手动浏览器和实际 Google 登录如未执行，不能视为已验证。
