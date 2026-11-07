"""Google account integration tests without real OAuth or MySQL writes."""

import unittest
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.cookies import SimpleCookie
from unittest.mock import patch

from mysql.connector import Error, IntegrityError
from werkzeug.security import generate_password_hash

from app import app


# In-memory rows for Google account tests. / Google 账号测试使用的内存资料。
class Store:
    def __init__(self):
        self.students = {}
        self.identities = {}
        self.next_id = 1
        self.fail_identity = False
        self.race_username = None
        self.identity_sql = []

    def student(self, username, email, password_hash):
        student_id = self.next_id
        self.next_id += 1
        self.students[student_id] = (username, email, password_hash)
        return student_id

    def connect(self):
        return Connection(self)


# Simulate commits and rollbacks without writing MySQL. / 模拟提交和回滚，不写入真实 MySQL。
class Connection:
    def __init__(self, store):
        self.store = store
        self.pending_student = None
        self.pending_identity = None
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return Cursor(self)

    def commit(self):
        if self.pending_student:
            student_id, data = self.pending_student
            self.store.students[student_id] = data
        if self.pending_identity:
            key, student_id = self.pending_identity
            self.store.identities[key] = student_id
        self.pending_student = self.pending_identity = None
        self.commits += 1

    def rollback(self):
        self.pending_student = self.pending_identity = None
        self.rollbacks += 1

    def close(self):
        pass


# Return rows for the SQL used by Google sign in. / 模拟 Google 登录用到的 SQL 查询结果。
class Cursor:
    def __init__(self, connection):
        self.connection = connection
        self.row = None
        self.lastrowid = None

    def execute(self, sql, values=()):
        store = self.connection.store
        query = " ".join(sql.lower().split())
        self.row = None
        if query.startswith("select") and "from externalidentity" in query:
            student_id = store.identities.get(tuple(values))
            self.row = (student_id,) if student_id is not None else None
        elif query.startswith("select") and "from studentaccount" in query:
            if "where username = %s or email = %s" in query:
                username, email = values
                for student_id, data in store.students.items():
                    if data[0] == username or data[1] == email:
                        self.row = (student_id, data[2])
                        break
            elif "where student_id = %s" in query:
                student_id = values[0]
                data = store.students.get(student_id)
                self.row = (data[0],) if data else None
            elif "where email = %s and student_id = %s" in query:
                email, student_id = values
                data = store.students.get(student_id)
                self.row = (student_id, data[2]) if data and data[1] == email else None
            elif "where email = %s" in query:
                email = values[0]
                for student_id, data in store.students.items():
                    if data[1] == email:
                        self.row = (student_id, data[2])
                        break
            elif "where username = %s" in query:
                username = values[0]
                for student_id, data in store.students.items():
                    if data[0] == username:
                        self.row = (student_id,)
                        break
        elif query.startswith("insert into studentaccount"):
            username, email, password_hash = values
            if store.race_username == username:
                store.race_username = None
                store.student(username, "someone-else@example.com", None)
                raise IntegrityError(errno=1062, msg="duplicate")
            if any(data[0] == username or data[1] == email for data in store.students.values()):
                raise IntegrityError(errno=1062, msg="duplicate")
            student_id = store.next_id
            store.next_id += 1
            self.connection.pending_student = (student_id, (username, email, password_hash))
            self.lastrowid = student_id
        elif query.startswith("insert into externalidentity"):
            store.identity_sql.append(query)
            student_id, provider, issuer, subject = values
            key = (provider, issuer, subject)
            if store.fail_identity:
                raise Error(errno=2013, msg="private detail")
            if key in store.identities:
                raise IntegrityError(errno=1062, msg="duplicate")
            self.connection.pending_identity = (key, student_id)
        else:
            raise AssertionError(f"Unexpected SQL: {query}")

    def fetchone(self):
        return self.row

    def close(self):
        pass


# Check Google sign in, account linking, and failure paths. / 检查 Google 登录、账号关联及失败流程。
class GoogleAuthTests(unittest.TestCase):
    def setUp(self):
        self.old_config = {key: app.config[key] for key in ("TESTING", "SECRET_KEY")}
        app.config.update(TESTING=True, SECRET_KEY="google-test-secret")
        self.client = app.test_client()
        self.store = Store()
        self.connections = []

        def connect():
            connection = self.store.connect()
            self.connections.append(connection)
            return connection

        self.db_patch = patch("app.get_connection", side_effect=connect)
        self.db_patch.start()

    def tearDown(self):
        self.db_patch.stop()
        app.config.update(self.old_config)

    def start_google(self, remember=False):
        google = app.view_functions["google_login"].__globals__["oauth"].google
        with patch.object(google, "load_server_metadata", return_value={
            "authorization_endpoint": "https://accounts.google.com/o/oauth2/v2/auth",
        }):
            return self.client.get("/auth/google?remember=1" if remember else "/auth/google")

    def token(self, subject="sub-1", email="student@example.com", **claims):
        user = {
            "iss": "https://accounts.google.com",
            "sub": subject,
            "email": email,
            "email_verified": True,
            "name": "Student Name",
        }
        user.update(claims)
        return {"id_token": "test-only", "userinfo": user}

    def callback(self, token=None):
        with patch.object(app.view_functions["google_callback"].__globals__["oauth"].google,
                          "authorize_access_token", return_value=token or self.token()):
            return self.client.get("/auth/google/callback")

    def pending_csrf(self):
        with self.client.session_transaction() as saved:
            return saved["pending_google"]["csrf"]


    def test_remembered_new_google_user_gets_persistent_session(self):
        self.start_google(remember=True)
        with self.client.session_transaction() as pending:
            self.assertFalse(pending.permanent)
        response = self.callback()
        self.assertEqual(response.location, "/home")
        cookie = SimpleCookie()
        cookie.load(response.headers["Set-Cookie"])
        self.assertTrue(cookie["session"]["expires"])
        with self.client.session_transaction() as saved:
            self.assertTrue(saved.permanent)
            self.assertIn("student_id", saved)
            self.assertNotIn("remember_google", saved)

    def test_remembered_linked_google_identity_gets_persistent_session(self):
        student_id = self.store.student("linked", "student@example.com", None)
        self.store.identities[("google", "https://accounts.google.com", "sub-1")] = student_id
        self.start_google(remember=True)
        response = self.callback()
        self.assertEqual(response.location, "/home")
        with self.client.session_transaction() as saved:
            self.assertTrue(saved.permanent)
            self.assertEqual(saved["student_id"], student_id)

    def test_google_login_without_checkbox_survives_reopen_until_logout(self):
        self.start_google()
        response = self.callback()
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
            self.assertIn("student_id", saved)
        with patch("backend.web.accounts.list_records", return_value=[]):
            self.assertEqual(self.client.get("/home").status_code, 200)

        reopened = app.test_client()
        reopened.set_cookie("session", cookie["session"].value)
        self.assertEqual(reopened.get("/login").location, "/home")
        with patch("backend.web.accounts.list_records", return_value=[]):
            self.assertEqual(reopened.get("/home").status_code, 200)
            self.assertNotIn("Set-Cookie", reopened.get("/home").headers)

        logout = reopened.post("/logout")
        self.assertEqual(logout.location, "/login")
        cleared = SimpleCookie()
        cleared.load(logout.headers["Set-Cookie"])
        self.assertEqual(cleared["session"]["expires"], "Thu, 01 Jan 1970 00:00:00 GMT")
        self.assertEqual(reopened.get("/login").status_code, 200)
        self.assertEqual(reopened.get("/home").location, "/login")

    def test_remembered_google_link_applies_only_after_password_confirmation(self):
        password = "ExistingPass123!"
        student_id = self.store.student("local", "student@example.com",
                                        generate_password_hash(password))
        self.start_google(remember=True)
        callback = self.callback()
        self.assertEqual(callback.location, "/auth/google/link")
        with self.client.session_transaction() as pending:
            self.assertFalse(pending.permanent)
            self.assertNotIn("student_id", pending)
        linked = self.client.post("/auth/google/link",
                                  data={"csrf_token": self.pending_csrf(), "password": password})
        self.assertEqual(linked.location, "/home")
        with self.client.session_transaction() as saved:
            self.assertTrue(saved.permanent)
            self.assertEqual(saved["student_id"], student_id)

    def test_failed_google_authentication_does_not_remember_session(self):
        self.start_google(remember=True)
        response = self.callback(self.token(email_verified=False))
        self.assertEqual(response.status_code, 400)
        with self.client.session_transaction() as saved:
            self.assertFalse(saved.permanent)
            self.assertNotIn("student_id", saved)

    # New and existing Google identities / 新旧 Google 身份
    def test_new_google_user_creates_google_only_account_and_logs_in(self):
        response = self.callback()
        self.assertEqual((response.status_code, response.location), (302, "/home"))
        self.assertEqual(len(self.store.students), 1)
        student_id, (username, email, password_hash) = next(iter(self.store.students.items()))
        self.assertEqual((username, email, password_hash),
                         ("Student_Name", "student@example.com", None))
        self.assertEqual(self.store.identities,
                         {("google", "https://accounts.google.com", "sub-1"): student_id})
        self.assertIn("linked_at", self.store.identity_sql[0])
        with self.client.session_transaction() as saved:
            self.assertEqual(saved["student_id"], student_id)
            self.assertTrue(saved.permanent)

    def test_existing_identity_uses_subject_even_after_email_changes(self):
        student_id = self.store.student("existing", "old@example.com", None)
        self.store.identities[("google", "https://accounts.google.com", "sub-1")] = student_id
        response = self.callback(self.token(email="new@example.com"))
        self.assertEqual(response.location, "/home")
        self.assertEqual(len(self.store.students), 1)
        with self.client.session_transaction() as saved:
            self.assertEqual(saved["student_id"], student_id)
            self.assertTrue(saved.permanent)

    # Link an existing local account only after password confirmation. / 确认本地密码后才关联现有账号。
    def test_local_email_collision_requires_password_then_both_logins_work(self):
        password = "ExistingPass123!"
        student_id = self.store.student("local", "student@example.com",
                                        generate_password_hash(password))
        response = self.callback()
        self.assertEqual(response.location, "/auth/google/link")
        self.assertFalse(self.store.identities)
        page = self.client.get(response.location)
        self.assertIn('name="csrf_token"', page.get_data(as_text=True))
        wrong = self.client.post("/auth/google/link",
                                 data={"csrf_token": self.pending_csrf(), "password": "wrong"})
        self.assertEqual(wrong.status_code, 401)
        self.assertFalse(self.store.identities)
        self.assertEqual(self.client.get("/home").location, "/login")
        self.callback()
        linked = self.client.post("/auth/google/link",
                                  data={"csrf_token": self.pending_csrf(), "password": password})
        self.assertEqual(linked.location, "/home")
        self.assertEqual(self.store.identities,
                         {("google", "https://accounts.google.com", "sub-1"): student_id})
        with self.client.session_transaction() as saved:
            self.assertTrue(saved.permanent)
        self.client.post("/logout")
        self.assertEqual(self.callback().location, "/home")
        self.client.post("/logout")
        local = self.client.post("/login", data={"identifier": "local", "password": password})
        self.assertEqual(local.location, "/home")
        with self.client.session_transaction() as saved:
            self.assertFalse(saved.permanent)

    def test_different_google_identity_does_not_inherit_existing_link(self):
        password = "ExistingPass123!"
        student_id = self.store.student("local", "student@example.com",
                                        generate_password_hash(password))
        self.store.identities[("google", "https://accounts.google.com", "sub-1")] = student_id
        response = self.callback(self.token(subject="sub-2"))
        self.assertEqual(response.location, "/auth/google/link")
        self.assertNotIn(("google", "https://accounts.google.com", "sub-2"),
                         self.store.identities)
        linked = self.client.post("/auth/google/link",
                                  data={"csrf_token": self.pending_csrf(), "password": password})
        self.assertEqual(linked.location, "/home")
        self.assertEqual(self.store.identities[("google", "https://accounts.google.com", "sub-2")],
                         student_id)

    def test_google_only_email_collision_does_not_login_or_create(self):
        self.store.student("googleonly", "student@example.com", None)
        response = self.callback()
        self.assertEqual(response.location, "/auth/google/link")
        failed = self.client.post("/auth/google/link",
                                  data={"csrf_token": self.pending_csrf(), "password": "anything"})
        self.assertEqual(failed.status_code, 401)
        self.assertFalse(self.store.identities)
        self.assertEqual(len(self.store.students), 1)

    def test_username_conflict_and_missing_name_use_unique_safe_names(self):
        self.store.student("Student_Name", "other@example.com", None)
        first = self.callback()
        self.assertEqual(first.location, "/home")
        self.assertIn("Student_Name_2", [data[0] for data in self.store.students.values()])
        self.client.post("/logout")
        second = self.callback(self.token(subject="sub-2", email="fallback@example.com", name=""))
        self.assertEqual(second.location, "/home")
        self.assertIn("fallback", [data[0] for data in self.store.students.values()])

    def test_username_insert_race_retries_with_next_suffix(self):
        self.store.race_username = "Student_Name"
        response = self.callback()
        self.assertEqual(response.location, "/home")
        self.assertIn("Student_Name_2", [data[0] for data in self.store.students.values()])
        self.assertGreaterEqual(sum(c.rollbacks for c in self.connections), 1)

    def test_non_string_google_name_falls_back_to_email_prefix(self):
        response = self.callback(self.token(name=["not", "a", "name"]))
        self.assertEqual(response.location, "/home")
        self.assertIn("student", [data[0] for data in self.store.students.values()])

    # Reject unverified identity data before any database work. / 未验证的身份资料不能进入数据库流程。
    def test_unverified_or_invalid_claims_never_reach_database(self):
        for claims in ({"email_verified": False}, {"email_verified": "false"},
                       {"iss": "https://attacker.example"}, {"sub": ""},
                       {"email": "invalid"}):
            with self.subTest(claims=claims):
                response = self.callback(self.token(**claims))
                self.assertEqual(response.status_code, 400)
                self.assertFalse(self.store.students)
                self.assertFalse(self.connections)

    def test_missing_id_token_and_authlib_rejection_do_not_query_database(self):
        with patch.object(app.view_functions["google_callback"].__globals__["oauth"].google,
                          "authorize_access_token", return_value={"userinfo": self.token()["userinfo"]}):
            self.assertEqual(self.client.get("/auth/google/callback").status_code, 400)
        with patch.object(app.view_functions["google_callback"].__globals__["oauth"].google,
                          "authorize_access_token", side_effect=ValueError("secret token")):
            response = self.client.get("/auth/google/callback")
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("secret token", response.get_data(as_text=True))
        self.assertFalse(self.connections)

    # Keep account and identity writes in one transaction. / 账号与身份关联写入须同事务完成。
    def test_external_identity_failure_rolls_back_new_account(self):
        self.store.fail_identity = True
        response = self.callback()
        self.assertEqual(response.status_code, 503)
        self.assertFalse(self.store.students)
        self.assertFalse(self.store.identities)
        self.assertEqual(sum(c.rollbacks for c in self.connections), 1)

    def test_link_csrf_and_expiry_reject_password_without_linking(self):
        self.store.student("local", "student@example.com",
                           generate_password_hash("ExistingPass123!"))
        self.callback()
        bad = self.client.post("/auth/google/link",
                               data={"csrf_token": "bad", "password": "ExistingPass123!"})
        self.assertEqual(bad.status_code, 400)
        with self.client.session_transaction() as saved:
            pending = dict(saved["pending_google"])
            pending["created_at"] = 0
            saved["pending_google"] = pending
        expired = self.client.post("/auth/google/link",
                                   data={"csrf_token": self.pending_csrf(),
                                         "password": "ExistingPass123!"})
        self.assertEqual(expired.status_code, 400)
        self.assertFalse(self.store.identities)

    def test_google_only_account_cannot_use_local_password_login(self):
        self.store.student("googleonly", "student@example.com", None)
        response = self.client.post("/login", data={"identifier": "googleonly", "password": "x"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.get("/home").location, "/login")


if __name__ == "__main__":
    unittest.main()
