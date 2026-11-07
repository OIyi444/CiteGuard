"""V1 Home and History contracts with an isolated account connection."""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from app import app
from backend.report_store import count_records, list_records


@pytest.fixture
def client():
    original_testing, original_secret = app.config["TESTING"], app.secret_key
    app.config.update(TESTING=True, SECRET_KEY="v1-ui-test")
    try:
        client = app.test_client()
        with client.session_transaction() as saved:
            saved["student_id"] = 7
        yield client
    finally:
        app.config.update(TESTING=original_testing, SECRET_KEY=original_secret)


def account_connection():
    connection = Mock()
    connection.cursor.return_value.fetchone.return_value = (7, "Student", "student@example.test", None)
    return connection


def record(number):
    return {"check_id": number, "document_name": f"paper-{number}.pdf",
            "document_type": "PDF", "citation_style": "IEEE",
            "checked_at": datetime(2026, 11, 7, 10, 0)}


@pytest.mark.parametrize("total", (0, 1, 5, 8))
def test_home_shows_at_most_five_real_recent_checks(client, total):
    rows = [record(number) for number in range(total, 0, -1)][:5]
    connection = account_connection()
    connection.cursor.return_value.fetchone.return_value = ("Student",)
    with patch("app.get_connection", return_value=connection), patch(
            "backend.web.accounts.list_records", return_value=rows) as listed:
        response = client.get("/home")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Recent Checks" in html and 'href="/history"' in html
    assert html.count("View Report") == min(total, 5)
    if total == 0:
        assert "No saved checks yet" in html
    else:
        assert "No saved checks yet" not in html
        for row in rows:
            assert row["document_name"] in html
            assert f'href="/report/{row["check_id"]}"' in html
    assert listed.call_args.args[1] == 7
    assert listed.call_args.kwargs == {"limit": 5}


def test_history_pagination_has_real_page_links_and_boundaries(client):
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.list_records", return_value=[record(11)]) as listed, patch(
            "backend.web.accounts.count_records", return_value=21) as counted:
        page_two = client.get("/history?page=2")
    html = page_two.get_data(as_text=True)
    assert page_two.status_code == 200
    assert 'href="/history?page=1"' in html
    assert 'href="/history?page=3"' in html
    assert 'aria-current="page"' in html
    assert html.count('aria-current="page"') == 1
    assert listed.call_args.args[1] == counted.call_args.args[1] == 7
    assert listed.call_args.kwargs == {"limit": 10, "offset": 10}


@pytest.mark.parametrize("total,page,expected_previous,expected_next", [
    (0, 1, False, False), (1, 1, False, False),
    (11, 1, False, True), (11, 2, True, False),
])
def test_history_pagination_boundaries(client, total, page, expected_previous, expected_next):
    rows = [record(1)] if total else []
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.list_records", return_value=rows), patch(
            "backend.web.accounts.count_records", return_value=total):
        response = client.get(f"/history?page={page}")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert ('aria-label="Previous page" href=' in html) is expected_previous
    assert ('aria-label="Next page" href=' in html) is expected_next


def test_history_out_of_range_page_is_not_shown(client):
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.count_records", return_value=1), patch(
            "backend.web.accounts.list_records", return_value=[]):
        assert client.get("/history?page=2").status_code == 404


def test_record_queries_are_bounded_and_scoped_to_session_owner():
    database = Mock()
    database.cursor.return_value.fetchall.return_value = [
        (42, "paper.pdf", "PDF", "IEEE", datetime(2026, 11, 7, 10, 0))]
    assert list_records(lambda: database, 7, limit=5, offset=10)[0]["check_id"] == 42
    sql, params = database.cursor.return_value.execute.call_args.args
    assert "r.student_id = %s" in sql and "LIMIT %s OFFSET %s" in sql
    assert params == (7, 5, 10)
    database.cursor.return_value.fetchone.return_value = (23,)
    assert count_records(lambda: database, 7) == 23
    sql, params = database.cursor.return_value.execute.call_args.args
    assert "r.student_id = %s" in sql and "CheckingReport" in sql
    assert params == (7,)


def test_header_has_direct_profile_links_and_no_dropdown(client):
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.list_records", return_value=[]), patch(
            "backend.web.accounts.count_records", return_value=0):
        response = client.get("/history")
    html = response.get_data(as_text=True)
    assert html.count('href="/profile"') == 2
    assert 'aria-label="Profile"' in html
    assert "account-menu" not in html
    assert 'href="/home"' in html
    assert 'action="/logout"' in html
