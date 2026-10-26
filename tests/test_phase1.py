"""Phase 1 tests; run directly or with unittest discovery."""

import os
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch


# Check the starter route and safe database configuration. / 检查初始页面及安全的数据库配置。
class Phase1Tests(unittest.TestCase):
    """Check the starter route and database configuration boundaries."""

    def test_home_page_responds(self):
        """The starter page should confirm that Flask responds to requests."""
        from app import app

        response = app.test_client().get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(as_text=True), "CiteGuard is running")

    def test_database_password_is_required(self):
        """A missing password should fail before a connection is attempted."""
        from db import get_connection

        with patch.dict(os.environ, {"DB_USER": "citeguard_app", "DB_PASSWORD": ""}):
            with self.assertRaisesRegex(ValueError, "DB_PASSWORD"):
                get_connection()

    def test_root_account_is_rejected(self):
        """The database module must reject the MySQL root account."""
        from db import get_connection

        with patch.dict(os.environ, {"DB_USER": "root", "DB_PASSWORD": "test-only"}):
            with self.assertRaisesRegex(ValueError, "citeguard_app"):
                get_connection()

    def test_database_check_accepts_lowercase_table_names(self):
        """Table verification should accept MySQL's lowercase names on Windows."""
        from test_db_connection import main

        # Replace only the connection, then check the real function. / 只模拟连接，并检查实际函数的结果。
        with patch("test_db_connection.get_connection") as connect:
            connect.return_value.cursor.return_value.fetchall.return_value = [
                ("studentaccount",),
                ("passwordresettoken",),
                ("checkingrecord",),
                ("checkingreport",),
            ]
            with redirect_stdout(StringIO()):
                self.assertEqual(main(), 0)


if __name__ == "__main__":
    # Add the project folder when this file runs directly. / 直接运行此文件时加入项目目录。
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    unittest.main()
