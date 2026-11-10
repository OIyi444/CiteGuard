"""Freeze Flask endpoint and delegation contracts while route bodies move."""

from importlib import import_module
import os
from unittest.mock import Mock, patch

from app import app


EXPECTED_ROUTES = {
    ("/", "home", ("GET",)),
    ("/register", "register", ("GET", "POST")),
    ("/login", "login", ("GET", "POST")),
    ("/auth/google", "google_login", ("GET",)),
    ("/auth/google/callback", "google_callback", ("GET",)),
    ("/auth/google/link", "google_link", ("GET", "POST")),
    ("/forgot-password", "forgot_password", ("GET", "POST")),
    ("/forgot-password/resend", "forgot_resend", ("POST",)),
    ("/forgot-password/sent", "forgot_sent", ("GET",)),
    ("/forgot-password/resent", "forgot_resent", ("GET",)),
    ("/reset-password/<token>", "reset_password", ("GET", "POST")),
    ("/home", "student_home", ("GET",)),
    ("/profile", "student_profile", ("GET",)),
    ("/profile/username", "update_profile_username", ("POST",)),
    ("/profile/picture", "profile_picture", ("GET", "POST")),
    ("/history", "student_history", ("GET",)),
    ("/history/<int:check_id>/delete", "delete_history_record", ("POST",)),
    ("/report/<int:check_id>", "saved_report", ("GET",)),
    ("/upload", "upload_document", ("POST",)),
    ("/check", "check_uploaded_document", ("POST",)),
    ("/logout", "logout", ("POST",)),
    ("/static/<path:filename>", "static", ("GET",)),
}


def test_endpoint_names_urls_and_methods_preserve_existing_routes_with_history_delete():
    actual = {(rule.rule, rule.endpoint, tuple(sorted(rule.methods - {"HEAD", "OPTIONS"})))
              for rule in app.url_map.iter_rules()}
    assert actual == EXPECTED_ROUTES


def test_account_routes_delegate_with_live_database_dependency():
    accounts = import_module("backend.web.accounts")
    assert all(hasattr(accounts, name) for name in
               ("handle_register", "handle_login", "handle_home", "handle_logout"))
    with patch("app.get_connection") as connect, patch.object(
            accounts, "handle_register", return_value=("delegated", 209)) as handler:
        response = app.test_client().post("/register")
    assert (response.status_code, response.get_data(as_text=True)) == (209, "delegated")
    handler.assert_called_once_with(connect)


def test_google_routes_delegate_with_oauth_and_live_database_dependency():
    google_routes = import_module("backend.web.google_auth")
    assert all(hasattr(google_routes, name) for name in
               ("handle_google_login", "handle_google_callback", "handle_google_link"))
    with patch("app.oauth") as oauth, patch("app.get_connection") as connect:
        with patch.object(google_routes, "handle_google_login", return_value=("start", 209)) as start:
            response = app.test_client().get("/auth/google")
        assert response.status_code == 209
        start.assert_called_once_with(oauth)
        with patch.object(google_routes, "handle_google_callback", return_value=("callback", 209)) as callback:
            response = app.test_client().get("/auth/google/callback")
        assert response.status_code == 209
        callback.assert_called_once_with(oauth, connect)
        with patch.object(google_routes, "handle_google_link", return_value=("link", 209)) as link:
            response = app.test_client().get("/auth/google/link")
        assert response.status_code == 209
        link.assert_called_once_with(connect)


def test_password_routes_keep_mail_and_database_patch_points():
    password_routes = import_module("backend.web.password_reset")
    assert all(hasattr(password_routes, name) for name in
               ("handle_forgot_password", "handle_reset_password", "send_reset_email"))
    with patch("app.get_connection") as connect, patch("app.send_reset_email") as send:
        with patch("app.reset_delivery_config") as config, patch(
                "app.reset_request_allowed") as allowed, patch.object(
                password_routes, "handle_forgot_password", return_value=("forgot", 209)) as forgot:
            response = app.test_client().post("/forgot-password")
        assert response.status_code == 209
        forgot.assert_called_once_with(connect, config, send, allowed)
        with patch.object(password_routes, "handle_reset_password",
                          return_value=("reset", 209)) as reset:
            response = app.test_client().get("/reset-password/token")
        assert response.status_code == 209
        reset.assert_called_once_with("token", connect)


def test_mail_compatibility_function_uses_current_delivery_config():
    password_routes = import_module("backend.web.password_reset")
    from app import reset_delivery_config, send_reset_email

    with patch.object(password_routes, "send_reset_email") as send:
        send_reset_email("student@example.test", "https://example.test/reset")
    send.assert_called_once_with("student@example.test", "https://example.test/reset",
                                 reset_delivery_config)


def test_relocated_reset_request_commits_only_after_mail_is_accepted():
    password_routes = import_module("backend.web.password_reset")
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.fetchone.return_value = (7, "local-password-hash")
    events = Mock()
    environment = {
        "RESET_BASE_URL": "http://127.0.0.1:5000",
        "SMTP_HOST": "smtp.example.test",
        "SMTP_USERNAME": "mailer",
        "SMTP_PASSWORD": "test-only-secret",
        "SMTP_FROM_EMAIL": "noreply@example.test",
    }
    with patch.dict(os.environ, environment), patch.object(
            password_routes, "_reset_request_times", {}), patch(
            "app.get_connection", return_value=connection), patch(
            "app.send_reset_email") as send:
        events.attach_mock(cursor.execute, "execute")
        events.attach_mock(send, "send")
        events.attach_mock(connection.commit, "commit")
        client = app.test_client()
        client.get("/forgot-password")
        with client.session_transaction() as saved:
            csrf = saved["forgot_csrf"]
        response = client.post("/forgot-password", data={
            "csrf_token": csrf, "email": "student@example.test",
        })
    assert (response.status_code, response.location) == (303, "/forgot-password/sent")
    names = [call[0] for call in events.mock_calls]
    insert = next(index for index, call in enumerate(events.mock_calls)
                  if call[0] == "execute" and "INSERT INTO PasswordResetToken" in call.args[0])
    assert insert < names.index("send") < names.index("commit")
    connection.rollback.assert_not_called()
