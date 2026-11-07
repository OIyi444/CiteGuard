"""Exercise local login with a replacement database connection."""

import unittest
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.cookies import SimpleCookie
from unittest.mock import Mock, patch

from mysql.connector import Error
from werkzeug.security import generate_password_hash

from app import app


# Check local sign in, sessions, and logout. / 检查本地登录、session 和登出。
class LoginTests(unittest.TestCase):
    def setUp(self):
        self.previous_testing = app.config["TESTING"]
        self.previous_secret = app.secret_key
        app.config.update(TESTING=True, SECRET_KEY="login-test-secret")
        self.client = app.test_client()
        self.connection = Mock()
        self.cursor = self.connection.cursor.return_value
        self.cursor.fetchone.return_value = (
            7,
            generate_password_hash("StrongPass123!"),
        )

    def tearDown(self):
        app.config.update(
            TESTING=self.previous_testing,
            SECRET_KEY=self.previous_secret,
        )

    def post(self, identifier="student_01", password="StrongPass123!", remember=False):
        data = {"identifier": identifier, "password": password}
        if remember:
            data["stay_signed_in"] = "on"
        with patch("app.get_connection", return_value=self.connection):
            return self.client.post("/login", data=data)

    # Page entry and guest protection / 页面入口与访客保护
    def test_sign_in_page_and_guest_home_protection(self):
        page = self.client.get("/login")
        body = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn('name="identifier"', body)
        self.assertIn('name="password"', body)
        self.assertIn('name="stay_signed_in"', body)
        self.assertIn('/register', body)

        home = self.client.get("/home")
        self.assertEqual(home.status_code, 302)
        self.assertEqual(home.location, "/login")

    # Successful username and email sign in / 用户名和邮箱登录成功流程
    def test_username_login_stores_only_student_id_and_redirects(self):
        response = self.post()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/home")
        with self.client.session_transaction() as saved:
            self.assertEqual(dict(saved), {"student_id": 7})
        self.assertIn("HttpOnly", response.headers["Set-Cookie"])
        self.assertIn("SameSite=Lax", response.headers["Set-Cookie"])

        sql, values = self.cursor.execute.call_args.args
        self.assertIn("StudentAccount", sql)
        self.assertIn("%s", sql)
        self.assertEqual(values, ("student_01", "student_01"))
        self.cursor.close.assert_called_once()
        self.connection.close.assert_called_once()

        home_connection = Mock()
        home_connection.cursor.return_value.fetchone.return_value = ("student_01",)
        with patch("app.get_connection", return_value=home_connection), patch(
                "backend.web.accounts.list_records", return_value=[]):
            home = self.client.get("/home")
        self.assertEqual(home.status_code, 200)
        self.assertIn("Home page", home.get_data(as_text=True))

    def test_email_login_accepts_registered_hash(self):
        response = self.post(identifier=" Student@Example.com ")
        self.assertEqual(response.location, "/home")
        _, values = self.cursor.execute.call_args.args
        self.assertEqual(values, ("Student@Example.com", "student@example.com"))

    # Safe feedback for invalid credentials and database errors / 错误资料及数据库故障的安全提示
    def test_unknown_account_and_wrong_password_share_safe_message(self):
        wrong = self.post(password="incorrect")
        wrong_body = wrong.get_data(as_text=True)
        self.assertEqual(wrong.status_code, 401)

        self.cursor.fetchone.return_value = None
        unknown = self.post(identifier="missing_user")
        unknown_body = unknown.get_data(as_text=True)
        self.assertEqual(unknown.status_code, 401)
        self.assertIn("Invalid username or email or password", wrong_body)
        self.assertIn("Invalid username or email or password", unknown_body)
        with self.client.session_transaction() as saved:
            self.assertNotIn("student_id", saved)

    def test_empty_fields_do_not_query_database(self):
        with patch("app.get_connection") as connect:
            response = self.client.post(
                "/login", data={"identifier": "", "password": ""}
            )
        self.assertEqual(response.status_code, 401)
        self.assertIn(
            "Invalid username or email or password",
            response.get_data(as_text=True),
        )
        connect.assert_not_called()

    def test_database_failure_has_no_private_details(self):
        with patch(
            "app.get_connection",
            side_effect=Error(errno=2003, msg="private detail"),
        ):
            response = self.client.post(
                "/login",
                data={"identifier": "student_01", "password": "StrongPass123!"},
            )
        self.assertEqual(response.status_code, 503)
        self.assertIn("temporarily unavailable", response.get_data(as_text=True))
        self.assertNotIn("private detail", response.get_data(as_text=True))

    # Logout and remembered-session behavior / 登出与保持登录的 session 行为
    def test_logout_requires_post_and_clears_session(self):
        self.post()
        self.assertEqual(self.client.get("/logout").status_code, 405)

        response = self.client.post("/logout")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")
        with self.client.session_transaction() as saved:
            self.assertNotIn("student_id", saved)
        self.assertEqual(self.client.get("/home").location, "/login")


    def test_checked_login_cookie_lasts_seven_days_and_survives_restart(self):
        response = self.post(remember=True)
        self.assertEqual(response.location, "/home")
        cookie = SimpleCookie()
        cookie.load(response.headers["Set-Cookie"])
        self.assertTrue(cookie["session"]["expires"])
        expiry = parsedate_to_datetime(cookie["session"]["expires"])
        remaining = (expiry - datetime.now(timezone.utc)).total_seconds()
        self.assertGreater(remaining, 604790)
        self.assertLess(remaining, 604810)
        with self.client.session_transaction() as saved:
            self.assertTrue(saved.permanent)
            self.assertEqual(saved["student_id"], 7)

        restarted = app.test_client()
        restarted.set_cookie("session", cookie["session"].value)
        home_connection = Mock()
        home_connection.cursor.return_value.fetchone.return_value = ("student_01",)
        with patch("app.get_connection", return_value=home_connection), patch(
                "backend.web.accounts.list_records", return_value=[]):
            self.assertEqual(restarted.get("/home").status_code, 200)
            self.assertNotIn("Set-Cookie", restarted.get("/home").headers)

    def test_remembered_user_reopening_login_page_goes_to_home(self):
        response = self.post(remember=True)
        self.assertEqual(response.location, "/home")
        cookie = SimpleCookie()
        cookie.load(response.headers["Set-Cookie"])

        reopened = app.test_client()
        reopened.set_cookie("session", cookie["session"].value)
        sign_in_page = reopened.get("/login")
        self.assertEqual(sign_in_page.status_code, 302)
        self.assertEqual(sign_in_page.location, "/home")

        reopened.post("/logout")
        self.assertEqual(reopened.get("/login").status_code, 200)


    def test_unchecked_login_uses_browser_session_cookie(self):
        response = self.post()
        cookie = SimpleCookie()
        cookie.load(response.headers["Set-Cookie"])
        self.assertFalse(cookie["session"]["expires"])
        self.assertFalse(cookie["session"]["max-age"])
        with self.client.session_transaction() as saved:
            self.assertFalse(saved.permanent)
        # A browser restart drops a session cookie. / 重启浏览器后普通 session cookie 不会恢复。
        restarted = app.test_client()
        self.assertEqual(restarted.get("/home").location, "/login")

    def test_failed_checked_login_never_becomes_persistent(self):
        response = self.post(password="incorrect", remember=True)
        self.assertEqual(response.status_code, 401)
        with self.client.session_transaction() as saved:
            self.assertFalse(saved.permanent)
            self.assertNotIn("student_id", saved)

    def test_logout_clears_remembered_login(self):
        self.post(remember=True)
        response = self.client.post("/logout")
        self.assertEqual(self.client.get("/home").location, "/login")
        cookie = SimpleCookie()
        cookie.load(response.headers["Set-Cookie"])
        self.assertEqual(cookie["session"]["expires"], "Thu, 01 Jan 1970 00:00:00 GMT")

    def test_secure_cookie_flag_is_used_for_https_configuration(self):
        with patch.dict(app.config, SESSION_COOKIE_SECURE=True):
            response = self.post(remember=True)
        self.assertIn("Secure", response.headers["Set-Cookie"])
        self.assertIn("HttpOnly", response.headers["Set-Cookie"])
        self.assertIn("SameSite=Lax", response.headers["Set-Cookie"])


if __name__ == "__main__":
    unittest.main()
