"""Test registration without changing the real MySQL database. / 测试注册流程，不修改真实 MySQL 数据库。"""

import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from mysql.connector import Error, IntegrityError
from werkzeug.security import check_password_hash

from app import app
from db import get_connection


# Valid data shared by registration tests. / 注册测试共用的有效资料。
VALID_DETAILS = {
    "username": "student_01",
    "email": "student@example.com",
    "password": "SafePass123!",
    "confirm_password": "SafePass123!",
}


class RegistrationTests(unittest.TestCase):
    # Prepare a Flask test client and a mock database connection.
    # 准备 Flask 测试客户端和模拟数据库连接。
    def setUp(self):
        self.client = app.test_client()
        self.connection = Mock()
        self.cursor = self.connection.cursor.return_value
        self.cursor.fetchone.return_value = None

    # Submit registration data using the mock connection.
    # 使用模拟连接提交注册资料。
    def post(self, details=None):
        with patch(
            "app.get_connection",
            return_value=self.connection,
            create=True,
        ):
            return self.client.post(
                "/register",
                data=VALID_DETAILS if details is None else details,
            )

    # Page and successful registration / 页面与成功注册

    def test_page_has_confirmed_four_fields(self):
        # Check the four fields shown on the registration page.
        # 检查注册页面是否显示四个已确认字段。
        page = self.client.get("/register")
        body = page.get_data(as_text=True)

        self.assertEqual(page.status_code, 200)

        for name in ("username", "email", "password", "confirm_password"):
            self.assertIn(f'name="{name}"', body)

        self.assertIn("Sign Up", body)

    def test_valid_registration_redirects_to_sign_in_with_one_time_notice(self):
        # Save the account, then show the success notice on Sign In.
        # 储存账户后，在登录页显示一次成功提示。
        response = self.post()

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.location, "/login")
        sign_in = self.client.get(response.location).get_data(as_text=True)
        self.assertIn("Sign up successful. Please sign in.", sign_in)
        self.assertLess(
            sign_in.index("</form>"),
            sign_in.index("Sign up successful. Please sign in."),
        )
        self.assertNotIn(
            "Sign up successful. Please sign in.",
            self.client.get("/login").get_data(as_text=True),
        )

        # Find the INSERT statement sent to the mock cursor.
        # 找出发送给模拟 cursor 的 INSERT 语句。
        inserts = [
            call
            for call in self.cursor.execute.call_args_list
            if call.args[0].lstrip().upper().startswith("INSERT")
        ]

        self.assertEqual(len(inserts), 1)
        sql, values = inserts[0].args

        # Check parameterized SQL and the stored password hash.
        # 检查参数化 SQL 和储存的密码 hash。
        self.assertIn("%s", sql)
        self.assertEqual(values[:2], ("student_01", "student@example.com"))
        self.assertNotEqual(values[2], "SafePass123!")
        self.assertTrue(check_password_hash(values[2], "SafePass123!"))

        # Check that the transaction commits and resources close.
        # 检查事务已提交，而且数据库资源已关闭。
        self.connection.commit.assert_called_once()
        self.cursor.close.assert_called_once()
        self.connection.close.assert_called_once()

    # Invalid input / 无效输入

    def test_invalid_details_are_rejected_before_database_access(self):
        cases = [
            # Missing required fields / 缺少必填字段
            {},
            {**VALID_DETAILS, "username": ""},
            {**VALID_DETAILS, "email": ""},
            {**VALID_DETAILS, "password": ""},
            {**VALID_DETAILS, "confirm_password": ""},

            # Invalid username / 无效用户名
            {**VALID_DETAILS, "username": "x" * 51},
            {**VALID_DETAILS, "username": "bad name"},

            # Invalid email / 无效邮箱
            {**VALID_DETAILS, "email": "not-an-email"},
            {**VALID_DETAILS, "email": "student@school..edu"},
            {**VALID_DETAILS, "email": "student@-school.edu"},
            {**VALID_DETAILS, "email": "a" * 250 + "@x.org"},

            # Invalid or mismatched password / 无效密码或两次密码不一致
            {
                **VALID_DETAILS,
                "password": "short",
                "confirm_password": "short",
            },
            {
                **VALID_DETAILS,
                "password": "          ",
                "confirm_password": "          ",
            },
            {**VALID_DETAILS, "confirm_password": "different"},
        ]

        # Every invalid case must fail before connecting to MySQL.
        # 每种无效资料都必须在连接 MySQL 前被拒绝。
        for details in cases:
            with self.subTest(details=details):
                with patch(
                    "app.get_connection",
                    return_value=self.connection,
                    create=True,
                ) as connect:
                    response = self.client.post("/register", data=details)

                self.assertEqual(response.status_code, 400)
                connect.assert_not_called()

    # Duplicate account details / 重复的账户资料

    def test_duplicate_username_is_reported(self):
        # Simulate an existing username. / 模拟用户名已存在。
        self.cursor.fetchone.return_value = (1,)

        response = self.post()

        self.assertEqual(response.status_code, 409)
        self.assertIn(
            "Username is already taken",
            response.get_data(as_text=True),
        )
        self.connection.commit.assert_not_called()

    def test_duplicate_email_is_reported(self):
        # Username is available, but email already exists.
        # 用户名可用，但邮箱已存在。
        self.cursor.fetchone.side_effect = [None, (1,)]

        response = self.post()

        self.assertEqual(response.status_code, 409)
        self.assertIn(
            "Email is already registered",
            response.get_data(as_text=True),
        )
        self.connection.commit.assert_not_called()

    def test_unique_conflict_during_insert_is_reported(self):
        # Simulate a UNIQUE conflict after the earlier duplicate checks.
        # 模拟查重之后、执行 INSERT 时发生 UNIQUE 冲突。
        def execute(sql, values):
            if sql.lstrip().upper().startswith("INSERT"):
                raise IntegrityError(errno=1062, msg="Duplicate entry")

        self.cursor.execute.side_effect = execute

        response = self.post()

        self.assertEqual(response.status_code, 409)
        self.assertIn(
            "Username or email is already registered",
            response.get_data(as_text=True),
        )
        self.connection.rollback.assert_called_once()
        self.connection.close.assert_called_once()

    # Database failures / 数据库故障

    def test_database_failure_is_reported_without_details(self):
        # Simulate a failure while opening the connection.
        # 模拟建立数据库连接时发生故障。
        with patch(
            "app.get_connection",
            side_effect=Error(errno=2003, msg="private detail"),
            create=True,
        ):
            response = self.client.post("/register", data=VALID_DETAILS)

        body = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 503)
        self.assertIn("Registration is temporarily unavailable", body)
        self.assertNotIn("private detail", body)

    def test_database_failure_logs_only_safe_error_details(self):
        # Record the error class and number without private details. / 只记录错误类别和编号，不记录私人资料。
        with patch("app.get_connection", side_effect=Error(errno=2003, msg="private detail")):
            with patch.object(app.logger, "warning") as warning:
                response = self.client.post("/register", data=VALID_DETAILS)

        self.assertEqual(response.status_code, 503)
        warning.assert_called_once_with(
            "Registration failed: %s (errno=%s)", "Error", 2003
        )

    def test_lost_connection_during_query_still_returns_service_error(self):
        # Simulate a lost connection during the query and cleanup.
        # 模拟查询及清理数据库资源时连接中断。
        self.cursor.execute.side_effect = Error(
            errno=2013,
            msg="private detail",
        )
        self.connection.rollback.side_effect = Error(errno=2013)
        self.cursor.close.side_effect = Error(errno=2013)
        self.connection.close.side_effect = Error(errno=2013)

        response = self.post()

        self.assertEqual(response.status_code, 503)
        self.assertNotIn(
            "private detail",
            response.get_data(as_text=True),
        )

    @unittest.skipUnless(os.getenv("RUN_REAL_DB_TESTS") == "1", "manual MySQL test")
    def test_real_mysql_registration_then_login(self):
        # Use a unique account, then remove only that account. / 使用唯一测试账户，最后仅清理该账户。
        username = "test_" + uuid4().hex
        email = username + "@example.com"
        password = "LocalTestPass123!"

        connection = get_connection()
        try:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT student_id FROM StudentAccount WHERE username = %s OR email = %s",
                (username, email),
            )
            self.assertIsNone(cursor.fetchone())
            cursor.close()
        finally:
            connection.close()

        try:
            response = self.client.post(
                "/register",
                data={
                    "username": username,
                    "email": email,
                    "password": password,
                    "confirm_password": password,
                },
            )
            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.location, "/login")
            self.assertIn(
                "Sign up successful. Please sign in.",
                self.client.get("/login").get_data(as_text=True),
            )

            connection = get_connection()
            try:
                cursor = connection.cursor()
                cursor.execute(
                    "SELECT student_id, password_hash FROM StudentAccount "
                    "WHERE username = %s AND email = %s",
                    (username, email),
                )
                student_id, password_hash = cursor.fetchone()
                self.assertTrue(check_password_hash(password_hash, password))
                cursor.close()
            finally:
                connection.close()

            login = self.client.post(
                "/login", data={"identifier": username, "password": password}
            )
            self.assertEqual(login.status_code, 302)
            self.assertEqual(login.location, "/home")
            with self.client.session_transaction() as saved:
                self.assertEqual(saved["student_id"], student_id)
        finally:
            connection = get_connection()
            try:
                cursor = connection.cursor()
                cursor.execute(
                    "DELETE FROM StudentAccount WHERE username = %s AND email = %s",
                    (username, email),
                )
                connection.commit()
                cursor.execute(
                    "SELECT student_id FROM StudentAccount WHERE username = %s AND email = %s",
                    (username, email),
                )
                self.assertIsNone(cursor.fetchone())
                cursor.close()
            finally:
                connection.close()


# Allow this test file to run directly. / 允许直接运行此测试文件。
if __name__ == "__main__":
    unittest.main()
