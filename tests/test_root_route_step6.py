"""Root navigation redirects guests and signed-in users through existing handlers."""

from unittest.mock import Mock, patch

from app import app


def test_guest_root_redirects_to_login_without_database_call():
    with patch("app.get_connection") as connect:
        response = app.test_client().get("/")
    assert (response.status_code, response.location) == (302, "/login")
    connect.assert_not_called()


def test_signed_in_root_redirects_to_protected_home_and_keeps_session():
    client = app.test_client()
    with client.session_transaction() as saved:
        saved["student_id"] = 7
        saved.permanent = True
    with patch("app.get_connection") as connect:
        response = client.get("/")
    assert (response.status_code, response.location) == (302, "/home")
    connect.assert_not_called()
    with client.session_transaction() as saved:
        assert saved["student_id"] == 7 and saved.permanent


def test_stale_session_is_cleared_by_existing_home_handler():
    client = app.test_client()
    with client.session_transaction() as saved:
        saved["student_id"] = 999
    connection = Mock()
    connection.cursor.return_value.fetchone.return_value = None
    with patch("app.get_connection", return_value=connection):
        response = client.get("/", follow_redirects=True)
    assert response.status_code == 200
    assert response.request.path == "/login"
    with client.session_transaction() as saved:
        assert "student_id" not in saved


def test_logout_then_root_goes_to_login():
    client = app.test_client()
    with client.session_transaction() as saved:
        saved["student_id"] = 7
    assert client.post("/logout").location == "/login"
    assert client.get("/").location == "/login"
