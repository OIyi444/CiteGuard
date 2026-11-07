"""Home page contract without a live database."""

import unittest
from unittest.mock import Mock, patch

from mysql.connector import Error

from app import app


class HomePageTests(unittest.TestCase):
    def setUp(self):
        self.previous_testing = app.config["TESTING"]
        self.previous_secret = app.secret_key
        app.config.update(TESTING=True, SECRET_KEY="home-test-secret")
        self.client = app.test_client()
        self.connection = Mock()
        self.cursor = self.connection.cursor.return_value

    def tearDown(self):
        app.config.update(TESTING=self.previous_testing, SECRET_KEY=self.previous_secret)

    def sign_in(self):
        with self.client.session_transaction() as saved:
            saved["student_id"] = 7

    def test_guest_redirects_without_database_lookup(self):
        with patch("app.get_connection") as connect:
            response = self.client.get("/home")
        self.assertEqual((response.status_code, response.location), (302, "/login"))
        connect.assert_not_called()

    def test_home_uses_real_username_and_shows_no_fake_history(self):
        self.sign_in()
        self.cursor.fetchone.return_value = ("Alice <script>",)
        with patch("app.get_connection", return_value=self.connection), patch(
                "backend.web.accounts.list_records", return_value=[]):
            response = self.client.get("/home")
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Alice &lt;script&gt;", body)
        self.assertNotIn("James", body)
        self.assertNotIn("Example 01", body)
        self.assertIn("Recent Checks", body)
        self.assertIn('href="/history"', body)
        self.assertIn("No saved checks yet", body)
        self.assertNotIn("coming soon", body)
        self.assertNotIn('href="/report', body)
        self.assertIn('action="/logout"', body)
        self.assertIn('method="post"', body)
        self.assertIn('name="document"', body)
        self.assertIn('name="citation_style"', body)
        self.assertIn("Check Your Citation and References", body)
        self.assertIn("DOCX", body)
        self.assertIn("PDF", body)
        self.assertIn("10 MB", body)
        sql, values = self.cursor.execute.call_args.args
        self.assertIn("SELECT username FROM StudentAccount", sql)
        self.assertEqual(values, (7,))

    def test_deleted_account_session_is_cleared(self):
        self.sign_in()
        self.cursor.fetchone.return_value = None
        with patch("app.get_connection", return_value=self.connection):
            response = self.client.get("/home")
        self.assertEqual((response.status_code, response.location), (302, "/login"))
        with self.client.session_transaction() as saved:
            self.assertNotIn("student_id", saved)

    def test_database_error_does_not_show_private_details(self):
        self.sign_in()
        with patch("app.get_connection", side_effect=Error(errno=2003, msg="private detail")):
            response = self.client.get("/home")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private detail", response.get_data(as_text=True))

    def test_logout_stays_post_only_and_revokes_home_access(self):
        self.sign_in()
        self.assertEqual(self.client.get("/logout").status_code, 405)
        response = self.client.post("/logout")
        self.assertEqual((response.status_code, response.location), (302, "/login"))
        self.assertEqual(self.client.get("/home").location, "/login")


if __name__ == "__main__":
    unittest.main()
