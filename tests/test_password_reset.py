"""Password reset flow with a replacement database and SMTP sender."""

import hashlib
import importlib
import os
import re
import unittest
from unittest.mock import Mock, patch

from mysql.connector import Error
from werkzeug.security import check_password_hash

from app import app

app_module = importlib.import_module("app")
TEST_TOKEN = "A" * 43
GENERIC = "Your reset email has been submitted for delivery. Please check your inbox and spam folder."


# Check reset requests, mail delivery, tokens, and password changes. / 检查申请、发信、token 及密码修改。
class PasswordResetTests(unittest.TestCase):
    def setUp(self):
        self.previous_testing = app.config["TESTING"]
        app.config["TESTING"] = True
        self.environment = patch.dict(os.environ, {
            "RESET_BASE_URL": "http://127.0.0.1:5000",
            "SMTP_HOST": "smtp.example.test",
            "SMTP_PORT": "587",
            "SMTP_USERNAME": "mailer",
            "SMTP_PASSWORD": "test-only-secret",
            "SMTP_FROM_EMAIL": "noreply@example.test",
        })
        self.environment.start()
        if hasattr(app_module, "_reset_request_times"):
            app_module._reset_request_times.clear()
        self.client = app.test_client()
        self.connection = Mock()
        self.cursor = self.connection.cursor.return_value
        self.cursor.rowcount = 1

    def tearDown(self):
        self.environment.stop()
        app.config["TESTING"] = self.previous_testing

    def csrf(self):
        page = self.client.get("/forgot-password")
        self.assertEqual(page.status_code, 200)
        match = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
        self.assertIsNotNone(match)
        return match.group(1)

    def post_forgot(self, email="student@example.com"):
        return self.client.post("/forgot-password", data={
            "email": email, "csrf_token": self.csrf(),
        }, follow_redirects=True)

    # Forgot Password pages and request status / 忘记密码页面与申请状态
    def test_pages_and_login_entry(self):
        login = self.client.get("/login").get_data(as_text=True)
        self.assertIn("/forgot-password", login)
        page = self.client.get("/forgot-password").get_data(as_text=True)
        self.assertIn('name="email"', page)

    def test_request_and_resend_use_same_page_with_inline_success(self):
        self.cursor.fetchone.return_value = (7, "existing-hash")
        with patch("app.get_connection", return_value=self.connection), patch(
            "app.send_reset_email", create=True
        ) as send:
            first = self.client.post("/forgot-password", data={
                "email": "student@example.com", "csrf_token": self.csrf(),
            })
            self.assertEqual(first.status_code, 303)
            self.assertEqual(first.location, "/forgot-password/sent")
            sent = self.client.get(first.location)
            body = sent.get_data(as_text=True)
            self.assertIn("Check your inbox", body)
            self.assertIn("This page does not confirm whether an email was sent.", body)
            self.assertNotIn("Reset link sent again!", body)
            self.assertIn(GENERIC, body)
            self.assertIn("30 minutes", body)
            self.assertNotIn("24 hours", body)
            self.assertIn("Request another link", body)
            self.assertIn("student@example.com", body)
            self.assertEqual(sent.headers["Cache-Control"], "no-store")
            csrf = re.search(r'name="csrf_token" value="([^"]+)"', body).group(1)
            resent = self.client.post("/forgot-password/resend", data={
                "csrf_token": csrf,
            })
            self.assertEqual(resent.status_code, 303)
            self.assertEqual(resent.location, "/forgot-password/sent")
            resent_body = self.client.get(resent.location).get_data(as_text=True)
            self.assertIn("Check your inbox", resent_body)
            self.assertIn("Reset link sent again!", resent_body)
            self.assertIn("Check your inbox and spam folder.", resent_body)
            self.assertIn('role="status"', resent_body)
            self.assertIn("Request another link", resent_body)
            self.assertEqual(send.call_count, 2)
            new_token = send.call_args.args[1].rsplit("/", 1)[1]
            self.assertNotIn("Reset link sent again!", self.client.get(resent.location).get_data(as_text=True))
            self.cursor.fetchone.return_value = (5, 7)
            self.cursor.fetchone.side_effect = None
            self.assertEqual(self.client.get("/reset-password/" + new_token).status_code, 200)

    def test_initial_form_ignores_resend_flag_and_uses_new_email(self):
        csrf = self.csrf()
        with self.client.session_transaction() as saved:
            saved["reset_request_email"] = "old@example.com"
        self.cursor.fetchone.return_value = None
        with patch("app.get_connection", return_value=self.connection), patch(
            "app.send_reset_email", create=True
        ) as send:
            response = self.client.post("/forgot-password", data={
                "email": "new@example.com", "resend": "1", "csrf_token": csrf,
            })
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 400)
        self.assertIn("No account found with this email address.", body)
        self.assertIn('value="new@example.com"', body)
        self.assertNotIn("old@example.com", body)
        self.assertEqual(self.client.get("/forgot-password/sent").location,
                         "/forgot-password")
        send.assert_not_called()

    def test_submitted_email_is_escaped_on_error_form(self):
        self.cursor.fetchone.return_value = None
        with patch("app.get_connection", return_value=self.connection):
            response = self.post_forgot(email="<b>@example.com")
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 400)
        self.assertIn("&lt;b&gt;@example.com", body)
        self.assertNotIn("<b>@example.com", body)

    def test_resend_reuses_submitted_email_after_cooldown(self):
        self.cursor.fetchone.return_value = (7, "existing-hash")
        with patch("app.get_connection", return_value=self.connection), patch(
            "app.send_reset_email", create=True
        ) as send:
            self.post_forgot(email=" Student@Example.com ")
            sent = self.client.get("/forgot-password/sent").get_data(as_text=True)
            csrf = re.search(r'name="csrf_token" value="([^"]+)"', sent).group(1)
            response = self.client.post("/forgot-password/resend", data={
                "email": "other@example.com", "csrf_token": csrf,
            })
        self.assertEqual(response.location, "/forgot-password/sent")
        self.assertEqual(send.call_count, 2)
        self.assertEqual([call.args[0] for call in send.call_args_list],
                         ["student@example.com", "student@example.com"])

    def test_status_pages_require_an_email_from_this_browser_session(self):
        response = self.client.get("/forgot-password/sent")
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.location, "/forgot-password")
        legacy = self.client.get("/forgot-password/resent")
        self.assertEqual(legacy.status_code, 303)
        self.assertEqual(legacy.location, "/forgot-password/sent")
        self.assertEqual(self.client.get(legacy.location).location, "/forgot-password")

    # Local-account eligibility and link creation / 本地账户资格与链接建立
    def test_known_local_account_gets_hashed_30_minute_token_and_email(self):
        self.cursor.fetchone.side_effect = [(7, "existing-hash"), (0,)]
        with patch("app.get_connection", return_value=self.connection), patch(
            "app.send_reset_email", create=True
        ) as send:
            response = self.post_forgot(email=" Student@Example.com ")
        self.assertEqual(response.status_code, 200)
        self.assertIn(GENERIC, response.get_data(as_text=True))
        self.assertEqual(send.call_count, 1)
        recipient, link = send.call_args.args
        self.assertEqual(recipient, "student@example.com")
        self.assertTrue(link.startswith("http://127.0.0.1:5000/reset-password/"))
        token = link.rsplit("/", 1)[1]
        self.assertNotEqual(token, TEST_TOKEN)
        inserts = [call.args for call in self.cursor.execute.call_args_list
                   if "INSERT INTO PasswordResetToken" in call.args[0]]
        self.assertEqual(len(inserts), 1)
        sql, values = inserts[0]
        self.assertIn("INTERVAL 30 MINUTE", sql)
        self.assertEqual(values, (7, hashlib.sha256(token.encode()).hexdigest()))
        self.assertNotIn(token, str(self.cursor.execute.call_args_list))
        self.connection.commit.assert_called_once()

    def test_forgot_database_failure_does_not_claim_email_was_sent(self):
        with patch("app.get_connection", side_effect=Error(errno=1045, msg="private detail")):
            with patch("app.send_reset_email", create=True) as send:
                response = self.post_forgot()
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 503)
        self.assertIn("Password reset is temporarily unavailable.", body)
        self.assertNotIn("Check your inbox", body)
        self.assertNotIn("private detail", body)
        send.assert_not_called()

    def test_unknown_email_stays_on_form_and_asks_for_another_email(self):
        self.cursor.fetchone.return_value = None
        with patch("app.get_connection", return_value=self.connection), patch(
            "app.send_reset_email", create=True
        ) as send:
            response = self.post_forgot(email="missing@example.com")
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 400)
        self.assertIn("No account found with this email address.", body)
        self.assertIn('value="missing@example.com"', body)
        self.assertNotIn("Check your inbox", body)
        self.assertEqual(self.client.get("/forgot-password/sent").location,
                         "/forgot-password")
        send.assert_not_called()

    def test_unknown_and_google_only_accounts_get_same_form_error_without_email(self):
        for student, expected in ((None, "No account found with this email address."),
                                  ((7, None), "This account uses Google Sign-In.")):
            self.cursor.fetchone.return_value = student
            self.cursor.execute.reset_mock()
            with patch("app.get_connection", return_value=self.connection), patch(
                "app.send_reset_email", create=True
            ) as send:
                response = self.post_forgot()
            self.assertEqual(response.status_code, 400)
            self.assertIn(expected, response.get_data(as_text=True))
            self.assertTrue(any("WHERE email = %s" in call.args[0]
                                for call in self.cursor.execute.call_args_list))
            send.assert_not_called()
        self.connection.commit.assert_not_called()

    # Email, CSRF, and delivery-setting validation / 邮箱、CSRF 及发信设置检查
    def test_malformed_email_stays_on_form_without_database_or_smtp(self):
        for email in ("not-an-email", "student@invalid", "student@@example.com"):
            with patch("app.get_connection") as connect, patch(
                "app.send_reset_email", create=True
            ) as send:
                response = self.post_forgot(email=email)
            self.assertEqual(response.status_code, 400)
            self.assertIn("Enter a valid email address.", response.get_data(as_text=True))
            self.assertIn('name="email"', response.get_data(as_text=True))
            connect.assert_not_called()
            send.assert_not_called()

    def test_forgot_post_requires_csrf(self):
        with patch("app.get_connection") as connect:
            response = self.client.post("/forgot-password", data={"email": "student@example.com"})
        self.assertEqual(response.status_code, 400)
        connect.assert_not_called()

    def test_forgot_post_without_session_cookie_shows_actionable_form_error(self):
        csrf = self.csrf()
        preview_client = app.test_client()
        with patch("app.get_connection") as connect:
            response = preview_client.post("/forgot-password", data={
                "email": "student@example.com", "csrf_token": csrf,
            })
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 400)
        self.assertIn("form could not be verified", body)
        self.assertIn("Chrome or Edge", body)
        self.assertIn("<main class=\"card\">", body)
        self.assertNotIn("Invalid request.", body)
        connect.assert_not_called()

    def test_missing_smtp_configuration_fails_for_all_addresses_before_lookup(self):
        with patch.dict(os.environ, {"SMTP_HOST": ""}), patch("app.get_connection") as connect:
            response = self.post_forgot()
        self.assertEqual(response.status_code, 503)
        connect.assert_not_called()

    # Per-account cooldown and IP request limit / 单个账户冷却期及 IP 请求限制
    def test_existing_active_token_does_not_suppress_new_request(self):
        self.cursor.fetchone.return_value = (7, "existing-hash")
        with patch("app.get_connection", return_value=self.connection), patch(
            "app.send_reset_email", create=True
        ) as send:
            response = self.post_forgot()
        self.assertIn("Check your inbox", response.get_data(as_text=True))
        send.assert_called_once()
        self.assertFalse(any("SELECT COUNT(*) FROM PasswordResetToken" in c.args[0]
                             for c in self.cursor.execute.call_args_list))
        self.assertEqual(sum("INSERT INTO PasswordResetToken" in c.args[0]
                             for c in self.cursor.execute.call_args_list), 1)

    def test_ip_rate_limit_restricts_repeated_requests(self):
        self.cursor.fetchone.return_value = None
        with patch("app.get_connection", return_value=self.connection):
            responses = [self.post_forgot() for _ in range(6)]
        self.assertTrue(all(r.status_code == 400 for r in responses[:5]))
        self.assertEqual(responses[-1].status_code, 429)
        self.assertIn("Too many reset requests. Please try again later.",
                      responses[-1].get_data(as_text=True))
        self.assertEqual(self.connection.cursor.call_count, 5)

    def test_resends_count_towards_ip_limit_and_do_not_send_when_limited(self):
        self.cursor.fetchone.return_value = (7, "existing-hash")
        with patch("app.get_connection", return_value=self.connection), patch(
            "app.send_reset_email", create=True
        ) as send:
            self.post_forgot()
            for index in range(5):
                page = self.client.get("/forgot-password/sent").get_data(as_text=True)
                csrf = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
                response = self.client.post("/forgot-password/resend", data={"csrf_token": csrf})
                self.assertEqual(response.location, "/forgot-password/sent")
                if index == 4:
                    body = self.client.get(response.location).get_data(as_text=True)
                    self.assertIn("Too many reset requests.", body)
                    self.assertNotIn("Reset link sent again!", body)
        self.assertEqual(send.call_count, 5)

    def test_password_pages_use_open_and_closed_eye_controls(self):
        self.cursor.fetchone.return_value = (5, 7)
        with patch("app.get_connection", return_value=self.connection):
            pages = (
                (self.client.get("/login"), 1),
                (self.client.get("/register"), 2),
                (self.client.get(f"/reset-password/{TEST_TOKEN}"), 2),
            )
        for response, count in pages:
            body = response.get_data(as_text=True)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(body.count('class="toggle"'), count)
            self.assertEqual(body.count('class="eye-open"'), count)
            self.assertEqual(body.count('class="eye-closed"'), count)
            self.assertIn('/static/js/register.js', body)
            self.assertIn('/static/images/eye-closed.png', body)
        asset = self.client.get('/static/images/eye-closed.png')
        self.assertEqual(asset.status_code, 200)
        asset.close()

    # Reset-link validation and password update / 重设链接验证与密码更新
    def test_valid_reset_form_and_invalid_or_used_link(self):
        self.cursor.fetchone.return_value = (5, 7)
        with patch("app.get_connection", return_value=self.connection):
            valid = self.client.get(f"/reset-password/{TEST_TOKEN}")
        self.assertEqual(valid.status_code, 200)
        body = valid.get_data(as_text=True)
        self.assertIn('name="new_password"', body)
        self.assertIn('name="confirm_password"', body)
        self.assertEqual(valid.headers["Referrer-Policy"], "no-referrer")
        sql, values = self.cursor.execute.call_args.args
        self.assertIn("used_at IS NULL", sql)
        self.assertIn("expires_at > UTC_TIMESTAMP()", sql)
        self.assertEqual(values, (hashlib.sha256(TEST_TOKEN.encode()).hexdigest(),))

        self.cursor.fetchone.return_value = None
        with patch("app.get_connection", return_value=self.connection):
            invalid = self.client.get(f"/reset-password/{TEST_TOKEN}")
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("invalid or expired", invalid.get_data(as_text=True))
        self.assertNotIn(TEST_TOKEN, invalid.get_data(as_text=True))

    def test_reset_changes_password_and_consumes_tokens_atomically_without_login(self):
        self.cursor.fetchone.return_value = (5, 7)
        with self.client.session_transaction() as saved:
            saved["student_id"] = 7
        with patch("app.get_connection", return_value=self.connection):
            response = self.client.post(f"/reset-password/{TEST_TOKEN}", data={
                "new_password": "AnotherStrong123!",
                "confirm_password": "AnotherStrong123!",
            })
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.location, "/login")
        with self.client.session_transaction() as saved:
            self.assertNotIn("student_id", saved)
        updates = [c.args for c in self.cursor.execute.call_args_list
                   if c.args[0].startswith("UPDATE ")]
        self.assertEqual(len(updates), 2)
        self.assertIn("StudentAccount", updates[0][0])
        self.assertTrue(check_password_hash(updates[0][1][0], "AnotherStrong123!"))
        self.assertIn("PasswordResetToken", updates[1][0])
        self.assertIn("WHERE student_id = %s AND used_at IS NULL", updates[1][0])
        self.assertEqual(updates[1][1], (7,))
        self.connection.commit.assert_called_once()
        sign_in = self.client.get("/login").get_data(as_text=True)
        self.assertIn("Password reset successful. Please sign in.", sign_in)
        self.assertIn('class="signup-success reset-success"', sign_in)
        self.assertNotIn("Password reset successful.",
                         self.client.get("/login").get_data(as_text=True))

    def test_invalid_password_or_invalid_token_never_updates_account(self):
        with patch("app.get_connection") as connect:
            weak = self.client.post(f"/reset-password/{TEST_TOKEN}", data={
                "new_password": "short", "confirm_password": "short",
            })
        self.assertEqual(weak.status_code, 400)
        connect.assert_not_called()
        self.cursor.fetchone.return_value = None
        with patch("app.get_connection", return_value=self.connection):
            invalid = self.client.post(f"/reset-password/{TEST_TOKEN}", data={
                "new_password": "AnotherStrong123!",
                "confirm_password": "AnotherStrong123!",
            })
        self.assertEqual(invalid.status_code, 400)
        self.connection.commit.assert_not_called()

    # SMTP delivery and safe failure handling / SMTP 发信及安全故障处理
    def test_smtp_sender_uses_starttls_and_environment_credentials(self):
        with patch("app.smtplib.SMTP") as smtp:
            smtp.return_value.__enter__.return_value.send_message.return_value = {}
            app_module.send_reset_email(
                "student@example.com", "http://127.0.0.1:5000/reset-password/test"
            )
        connection = smtp.return_value.__enter__.return_value
        smtp.assert_called_once_with("smtp.example.test", 587, timeout=10)
        connection.starttls.assert_called_once()
        connection.login.assert_called_once_with("mailer", "test-only-secret")
        message = connection.send_message.call_args.args[0]
        self.assertEqual(message["To"], "student@example.com")
        self.assertIn("/reset-password/test", message.get_content())

    def test_smtp_ssl_configuration_uses_encrypted_connection(self):
        with patch.dict(os.environ, {"SMTP_USE_SSL": "true", "SMTP_PORT": "465"}):
            with patch("app.smtplib.SMTP_SSL") as smtp:
                smtp.return_value.__enter__.return_value.send_message.return_value = {}
                app_module.send_reset_email(
                    "student@example.com", "https://citeguard.example/reset-password/test"
                )
        self.assertEqual(smtp.call_args.args, ("smtp.example.test", 465))
        connection = smtp.return_value.__enter__.return_value
        connection.starttls.assert_not_called()
        connection.login.assert_called_once_with("mailer", "test-only-secret")
        connection.send_message.assert_called_once()

    def test_public_reset_url_requires_https_outside_local_development(self):
        with patch.dict(os.environ, {"RESET_BASE_URL": "http://citeguard.example"}):
            with self.assertRaises(ValueError):
                app_module.reset_delivery_config()

    def test_smtp_failure_does_not_reveal_account_or_token(self):
        self.cursor.fetchone.side_effect = [(7, "existing-hash"), (0,)]
        with patch("app.get_connection", return_value=self.connection), patch(
            "app.send_reset_email", side_effect=OSError("private mail detail")
        ):
            response = self.post_forgot()
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 503)
        self.assertIn("Unable to send the reset email.", body)
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()
        self.assertNotIn("private mail detail", body)
        self.assertNotIn("/reset-password/", body)

    def test_failed_resend_keeps_old_token_and_shows_inline_error(self):
        def fetch_account_or_count():
            if "SELECT COUNT" in self.cursor.execute.call_args.args[0]:
                return (0,)
            return (7, "existing-hash")
        self.cursor.fetchone.side_effect = fetch_account_or_count
        with patch("app.get_connection", return_value=self.connection), patch(
            "app.send_reset_email", create=True
        ) as send:
            first = self.post_forgot()
            self.assertIn("Check your inbox", first.get_data(as_text=True))
            old_token = send.call_args.args[1].rsplit("/", 1)[1]
            page = self.client.get("/forgot-password/sent").get_data(as_text=True)
            csrf = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
            send.side_effect = OSError("private mail detail")
            response = self.client.post("/forgot-password/resend", data={"csrf_token": csrf})
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.location, "/forgot-password/sent")
        body = self.client.get(response.location).get_data(as_text=True)
        self.assertIn("Unable to send the reset email.", body)
        self.assertNotIn("Reset link sent again!", body)
        old_hash = hashlib.sha256(old_token.encode()).hexdigest()
        new_hash = hashlib.sha256(send.call_args.args[1].rsplit("/", 1)[1].encode()).hexdigest()
        self.assertNotEqual(old_hash, new_hash)
        self.assertNotEqual(old_hash, new_hash)
        self.assertFalse(any(call.args[0].startswith("UPDATE PasswordResetToken")
                             for call in self.cursor.execute.call_args_list))
        self.connection.rollback.assert_called_once()
        self.assertEqual(self.connection.commit.call_count, 1)
        self.cursor.fetchone.side_effect = None
        self.cursor.fetchone.return_value = (5, 7)
        with patch("app.get_connection", return_value=self.connection):
            old_link = self.client.get("/reset-password/" + old_token)
        self.assertEqual(old_link.status_code, 200)

    # Roll back failed password updates / 密码更新失败时回滚
    def test_token_update_failure_rolls_back_password_change(self):
        self.cursor.fetchone.return_value = (5, 7)
        def execute(sql, values=None):
            if sql.startswith("UPDATE PasswordResetToken"):
                raise Error(errno=2013, msg="private database detail")
        self.cursor.execute.side_effect = execute
        with patch("app.get_connection", return_value=self.connection):
            response = self.client.post(f"/reset-password/{TEST_TOKEN}", data={
                "new_password": "AnotherStrong123!",
                "confirm_password": "AnotherStrong123!",
            })
        self.assertEqual(response.status_code, 503)
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()

    def test_database_failure_rolls_back_password_change(self):
        self.cursor.fetchone.return_value = (5, 7)
        def execute(sql, values=None):
            if sql.startswith("UPDATE StudentAccount"):
                raise Error(errno=2013, msg="private database detail")
        self.cursor.execute.side_effect = execute
        with patch("app.get_connection", return_value=self.connection):
            response = self.client.post(f"/reset-password/{TEST_TOKEN}", data={
                "new_password": "AnotherStrong123!",
                "confirm_password": "AnotherStrong123!",
            })
        self.assertEqual(response.status_code, 503)
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()
        self.assertNotIn("private database detail", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
