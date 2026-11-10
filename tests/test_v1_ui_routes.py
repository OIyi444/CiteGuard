"""V1 Home and History contracts with an isolated account connection."""

from datetime import date, datetime, timezone, timedelta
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


@pytest.mark.parametrize("query,expected", [
    ("", {}),
    ("?style=APA7", {"citation_style": "APA7"}),
    ("?style=IEEE", {"citation_style": "IEEE"}),
    ("?date=2026-11-07", {"checked_on": date(2026, 11, 7)}),
    ("?style=APA7&date=2026-11-07", {"citation_style": "APA7",
                                     "checked_on": date(2026, 11, 7)}),
    ("?style=IEEE&date=2026-11-07", {"citation_style": "IEEE",
                                     "checked_on": date(2026, 11, 7)}),
])
def test_history_filters_scope_count_and_page_queries(client, query, expected):
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.list_records", return_value=[record(11)]) as listed, patch(
            "backend.web.accounts.count_records", return_value=21) as counted:
        response = client.get("/history" + query)
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert counted.call_args.args[1] == listed.call_args.args[1] == 7
    assert counted.call_args.kwargs == expected
    assert listed.call_args.kwargs == {"limit": 10, "offset": 0, **expected}
    assert 'href="/report/11"' in html
    assert 'data-delete-url="/history/11/delete"' in html
    assert 'type="date"' in html and 'aria-label="Open date picker"' in html
    assert f'max="{datetime.now(timezone.utc).date().isoformat()}"' in html
    if query:
        assert "page=2" in html
        if "style=APA7" in query:
            assert "style=APA7" in html
        if "date=" in query:
            assert "date=2026-11-07" in html


def test_history_filtered_empty_state_and_invalid_filter_inputs(client):
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.list_records", return_value=[]), patch(
            "backend.web.accounts.count_records", return_value=0):
        empty = client.get("/history?style=APA7&date=2026-11-07")
        html = empty.get_data(as_text=True)
        assert "No checks match these filters" in html
        assert "No saved checks yet" not in html
        assert 'href="/history?style=APA7">Clear date</a>' in html
        assert client.get("/history?style=harvard").status_code == 400
        assert client.get("/history?date=2026-02-30").status_code == 400
        tomorrow = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
        assert client.get(f"/history?date={tomorrow}").status_code == 400


@pytest.mark.parametrize("days_ago", (0, 40, 370))
def test_history_accepts_today_previous_month_and_previous_year(client, days_ago):
    selected = (datetime.now(timezone.utc).date() - timedelta(days=days_ago)).isoformat()
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.list_records", return_value=[record(11)]) as listed, patch(
            "backend.web.accounts.count_records", return_value=1) as counted:
        response = client.get(f"/history?style=APA7&date={selected}")
    assert response.status_code == 200
    assert f'value="{selected}"' in response.get_data(as_text=True)
    expected = {"citation_style": "APA7", "checked_on": date.fromisoformat(selected)}
    assert counted.call_args.kwargs == expected
    assert listed.call_args.kwargs == {"limit": 10, "offset": 0, **expected}


def test_filtered_history_page_links_preserve_both_filters(client):
    with patch("app.get_connection", return_value=account_connection()), patch(
            "backend.web.accounts.list_records", return_value=[record(11)]), patch(
            "backend.web.accounts.count_records", return_value=21):
        response = client.get("/history?page=2&style=IEEE&date=2026-11-07")
    html = response.get_data(as_text=True)
    assert 'href="/history?page=1&amp;style=IEEE&amp;date=2026-11-07"' in html
    assert 'href="/history?page=3&amp;style=IEEE&amp;date=2026-11-07"' in html
    assert 'name="style" value="IEEE"' in html
    assert 'name="date" value="2026-11-07"' in html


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


def test_record_queries_apply_same_style_and_utc_date_filters_to_count_and_page():
    database = Mock()
    database.cursor.return_value.fetchall.return_value = []
    database.cursor.return_value.fetchone.return_value = (12,)
    filters = {"citation_style": "APA7", "checked_on": date(2026, 11, 7)}
    assert list_records(lambda: database, 7, limit=10, offset=10, **filters) == []
    list_sql, list_values = database.cursor.return_value.execute.call_args.args
    assert "r.student_id = %s" in list_sql
    assert "r.citation_style = %s" in list_sql
    assert "r.chcecked_at >= %s" in list_sql
    assert "r.chcecked_at < %s" in list_sql
    assert "LIMIT %s OFFSET %s" in list_sql
    assert list_values == (7, "APA7", datetime(2026, 11, 7),
                           datetime(2026, 11, 8), 10, 10)
    assert count_records(lambda: database, 7, **filters) == 12
    count_sql, count_values = database.cursor.return_value.execute.call_args.args
    assert "r.student_id = %s" in count_sql
    assert "r.citation_style = %s" in count_sql
    assert "r.chcecked_at >= %s" in count_sql
    assert "r.chcecked_at < %s" in count_sql
    assert count_values == list_values[:4]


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
