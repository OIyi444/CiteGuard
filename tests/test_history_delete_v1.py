"""V1 History 删除：owner、CSRF、transaction 和分页边界。"""

from datetime import date, datetime
from unittest.mock import Mock, patch

from mysql.connector import Error
import pytest

from app import app
from backend.report_store import delete_record


@pytest.fixture
def client():
    previous = app.config["TESTING"], app.secret_key
    app.config.update(TESTING=True, SECRET_KEY="history-delete-tests")
    try:
        yield app.test_client()
    finally:
        app.config["TESTING"], app.secret_key = previous


def sign_in(client, student_id=7):
    with client.session_transaction() as saved:
        saved["student_id"] = student_id
        saved["history_delete_csrf"] = "valid-delete-token"


def account_connection():
    connection = Mock()
    connection.cursor.return_value.fetchone.return_value = (
        7, "Alice", "alice@example.test", datetime(2026, 11, 7))
    return connection


def test_delete_requires_session_and_valid_csrf(client):
    with patch("backend.web.accounts.delete_record") as remove:
        guest = client.post("/history/42/delete", data={"csrf_token": "valid-delete-token"})
        assert guest.status_code in (302, 401)
        sign_in(client)
        with patch("app.get_connection", return_value=account_connection()):
            for token in ("", "wrong"):
                response = client.post("/history/42/delete", data={"csrf_token": token})
                assert response.status_code == 403
    remove.assert_not_called()


def test_owned_delete_redirects_home_or_adjusted_last_page(client):
    sign_in(client)
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.delete_record", return_value=True) as remove, patch(
            "backend.web.accounts.count_records", return_value=10):
        home = client.post("/history/42/delete", data={
            "csrf_token": "valid-delete-token", "source": "home"})
        history = client.post("/history/43/delete", data={
            "csrf_token": "valid-delete-token", "source": "history", "page": "2"})
    assert home.status_code == 303 and home.location.endswith("/home")
    assert history.status_code == 303 and history.location.endswith("/history?page=1")
    assert [call.args[1:] for call in remove.call_args_list] == [(7, 42), (7, 43)]
    with client.session_transaction() as saved:
        assert any(category == "history_success" for category, _ in saved["_flashes"])


def test_filtered_delete_preserves_filters_and_adjusts_last_page(client):
    sign_in(client)
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.delete_record", return_value=True), patch(
            "backend.web.accounts.count_records", return_value=10) as counted:
        response = client.post("/history/43/delete", data={
            "csrf_token": "valid-delete-token", "source": "history", "page": "2",
            "style": "APA7", "date": "2026-11-07"})
    assert response.status_code == 303
    assert response.location.endswith("/history?page=1&style=APA7&date=2026-11-07")
    assert counted.call_args.kwargs == {"citation_style": "APA7",
                                       "checked_on": date(2026, 11, 7)}


def test_cross_account_or_missing_record_is_not_deleted(client):
    sign_in(client)
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.delete_record", return_value=False) as remove:
        response = client.post("/history/99/delete", data={"csrf_token": "valid-delete-token"})
    assert response.status_code == 404
    remove.assert_called_once()
    assert remove.call_args.args[1:] == (7, 99)


def test_database_failure_keeps_record_and_shows_error(client):
    sign_in(client)
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.delete_record", side_effect=Error(errno=2003, msg="private detail")):
        response = client.post("/history/42/delete", data={
            "csrf_token": "valid-delete-token", "source": "history", "page": "2"})
    assert response.status_code == 303 and response.location.endswith("/history?page=2")
    with client.session_transaction() as saved:
        messages = [message for category, message in saved["_flashes"]
                    if category == "history_error"]
    assert messages and "private detail" not in messages[0]


class DeleteCursor:
    def __init__(self, owned=True, fail_on=None):
        self.owned = owned
        self.fail_on = fail_on
        self.queries = []
        self.rowcount = 1
        self.closed = False

    def execute(self, sql, args):
        self.queries.append((sql, args))
        if self.fail_on and self.fail_on in sql:
            raise Error(errno=1213, msg="simulated database error")

    def fetchone(self):
        return (42,) if self.owned else None

    def close(self):
        self.closed = True


def delete_connection(cursor):
    connection = Mock()
    connection.cursor.return_value = cursor
    return connection


def test_store_deletes_report_before_owned_record_in_one_transaction():
    cursor = DeleteCursor()
    connection = delete_connection(cursor)
    assert delete_record(lambda: connection, 7, 42) is True
    connection.start_transaction.assert_called_once()
    assert "student_id = %s" in cursor.queries[0][0]
    assert "FOR UPDATE" in cursor.queries[0][0]
    assert cursor.queries[0][1] == (42, 7)
    assert "DELETE FROM CheckingReport" in cursor.queries[1][0]
    assert "DELETE FROM CheckingRecord" in cursor.queries[2][0]
    assert cursor.queries[2][1] == (42, 7)
    connection.commit.assert_called_once()
    connection.rollback.assert_not_called()
    assert cursor.closed and connection.close.called


def test_store_rejects_other_owner_without_deleting_anything():
    cursor = DeleteCursor(owned=False)
    connection = delete_connection(cursor)
    assert delete_record(lambda: connection, 7, 42) is False
    assert len(cursor.queries) == 1
    connection.commit.assert_not_called()
    connection.rollback.assert_called_once()


def test_store_rolls_back_both_rows_on_database_error():
    cursor = DeleteCursor(fail_on="DELETE FROM CheckingRecord")
    connection = delete_connection(cursor)
    with pytest.raises(Error):
        delete_record(lambda: connection, 7, 42)
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_home_and_history_render_delete_controls_with_actual_names(client):
    sign_in(client)
    row = {"check_id": 42, "document_name": "example 04.pdf",
           "document_type": "PDF", "citation_style": "APA7",
           "checked_at": datetime(2026, 11, 7, 7, 52)}
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.list_records", return_value=[row]), patch(
            "backend.web.accounts.count_records", return_value=1):
        home = client.get("/home")
        history = client.get("/history")
    for response in (home, history):
        html = response.get_data(as_text=True)
        assert response.status_code == 200
        assert "example 04.pdf" in html
        assert 'data-delete-url="/history/42/delete"' in html
        assert "Delete Checking Record?" in html
        assert 'name="csrf_token"' in html
