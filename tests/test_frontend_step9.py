"""Step 9 page contracts using the existing Flask app and a fake account row."""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest
from mysql.connector import Error

from app import app


@pytest.fixture
def client():
    original_testing, original_secret = app.config["TESTING"], app.secret_key
    app.config.update(TESTING=True, SECRET_KEY="step9-page-tests")
    try:
        yield app.test_client()
    finally:
        app.config.update(TESTING=original_testing, SECRET_KEY=original_secret)


def sign_in(client, student_id=7):
    with client.session_transaction() as saved:
        saved["student_id"] = student_id


def account_connection(row=(7, "Alice <script>", "alice@example.test", datetime(2026, 9, 12))):
    connection = Mock()
    connection.cursor.return_value.fetchone.return_value = row
    return connection


@pytest.mark.parametrize("path", ("/profile", "/history"))
def test_account_pages_redirect_guests_without_database_access(client, path):
    with patch("app.get_connection") as connect:
        response = client.get(path)
    assert (response.status_code, response.location) == (302, "/login")
    connect.assert_not_called()


def test_profile_shows_only_real_read_only_account_fields(client):
    sign_in(client)
    connection = account_connection()
    with patch("app.get_connection", return_value=connection):
        response = client.get("/profile")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Alice &lt;script&gt;" in html
    assert "alice@example.test" in html
    assert "12 Sep 2026" in html
    assert "Account ID" in html and "7" in html
    assert "Save Changes" not in html and "Edit Profile" not in html
    assert "password_hash" not in html
    assert "Example 01" not in html
    assert 'href="/home"' in html and html.count('href="/profile"') == 2
    sql, values = connection.cursor.return_value.execute.call_args.args
    assert "StudentAccount" in sql and "password_hash" not in sql
    assert values == (7,)
    connection.close.assert_called_once()


def test_history_has_honest_empty_state_when_no_saved_records_exist(client):
    sign_in(client)
    connection = account_connection()
    with patch("app.get_connection", return_value=connection), patch(
            "backend.web.accounts.list_records", return_value=[]) as listed:
        response = client.get("/history")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "No saved checks yet" in html
    assert "Example 01" not in html and "View Report" not in html
    assert listed.call_args.args[1] == 7
    assert 'href="/profile"' in html and 'href="/home"' in html


@pytest.mark.parametrize("path", ("/profile", "/history"))
def test_deleted_account_session_is_cleared_on_account_pages(client, path):
    sign_in(client, 999)
    connection = account_connection(None)
    with patch("app.get_connection", return_value=connection):
        response = client.get(path)
    assert (response.status_code, response.location) == (302, "/login")
    with client.session_transaction() as saved:
        assert "student_id" not in saved


@pytest.mark.parametrize("path", ("/profile", "/history"))
def test_account_pages_hide_database_error_details(client, path):
    sign_in(client)
    with patch("app.get_connection", side_effect=Error(errno=2003, msg="private detail")):
        response = client.get(path)
    assert response.status_code == 503
    assert "private detail" not in response.get_data(as_text=True)


def test_home_links_to_protected_pages_and_has_report_view(client):
    sign_in(client)
    connection = account_connection(("Alice",))
    with patch("app.get_connection", return_value=connection), patch(
            "backend.web.accounts.list_records", return_value=[]):
        response = client.get("/home")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'href="/profile"' in html and 'href="/history"' in html
    assert 'id="report-view"' in html
    assert 'id="report-finding-list"' in html
    assert 'id="report-detail"' in html
    assert 'data-upload-url="/check"' in html
    assert "Recent Checks" in html
    assert "View All" in html
    assert "No saved checks yet" in html and "coming soon" not in html
