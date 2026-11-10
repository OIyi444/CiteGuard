"""Profile editing contracts: only the signed-in student can change account assets."""

from datetime import datetime
from io import BytesIO
from unittest.mock import Mock, patch

import pytest
from PIL import Image
from mysql.connector import IntegrityError

from app import app


ACCOUNT = (7, "Alice", "alice@example.test", datetime(2026, 9, 12))


@pytest.fixture
def client(tmp_path, monkeypatch):
    old_testing, old_secret = app.config["TESTING"], app.secret_key
    app.config.update(TESTING=True, SECRET_KEY="profile-edit-tests")
    monkeypatch.setattr(app, "instance_path", str(tmp_path))
    try:
        test_client = app.test_client()
        with test_client.session_transaction() as saved:
            saved["student_id"] = 7
        yield test_client
    finally:
        app.config.update(TESTING=old_testing, SECRET_KEY=old_secret)


def connection(row=ACCOUNT):
    database = Mock()
    database.cursor.return_value.fetchone.return_value = row
    return database


def profile_token(client):
    with patch("app.get_connection", return_value=connection()):
        response = client.get("/profile")
    assert response.status_code == 200
    with client.session_transaction() as saved:
        return saved["profile_csrf"]


def image_bytes(format_name, color="blue"):
    output = BytesIO()
    Image.new("RGB", (16, 12), color).save(output, format=format_name)
    return output.getvalue()


def test_profile_shows_edit_controls_but_keeps_email_read_only(client):
    with patch("app.get_connection", return_value=connection()):
        html = client.get("/profile").get_data(as_text=True)
    assert 'id="profile-picture-choose"' in html
    assert 'aria-label="Edit profile picture"' in html
    assert 'class="profile-avatar-frame"' in html
    assert 'id="profile-username-edit"' in html
    assert 'id="profile-username-input"' in html and "readonly" in html
    assert "Change picture</button>" not in html
    assert "Edit username</summary>" not in html
    assert 'action="/profile/username"' in html
    assert 'action="/profile/picture"' in html
    assert "alice@example.test" in html
    assert 'name="email"' not in html


def test_username_update_uses_student_id_and_preserves_other_fields(client):
    token = profile_token(client)
    account = connection()
    account.cursor.return_value.fetchone.return_value = None
    with patch("app.get_connection", side_effect=[connection(), account]):
        response = client.post("/profile/username", data={
            "csrf_token": token, "username": "Alice_New"})
    assert response.status_code == 303
    sql_calls = account.cursor.return_value.execute.call_args_list
    assert any("UPDATE StudentAccount SET username = %s WHERE student_id = %s" in call.args[0]
               and call.args[1] == ("Alice_New", 7) for call in sql_calls)
    account.commit.assert_called_once()


def test_case_insensitive_existing_username_is_rejected(client):
    token = profile_token(client)
    account = connection()
    account.cursor.return_value.fetchone.return_value = (8,)
    with patch("app.get_connection", side_effect=[connection(), account]):
        response = client.post("/profile/username", data={
            "csrf_token": token, "username": "BOB"})
    assert response.status_code == 409
    assert "Username is already taken" in response.get_data(as_text=True)
    assert "UPDATE StudentAccount" not in str(account.cursor.return_value.execute.call_args_list)


def test_username_unique_race_rolls_back_without_changing_account(client):
    token = profile_token(client)
    account = connection()
    account.cursor.return_value.fetchone.return_value = None
    account.cursor.return_value.execute.side_effect = [None, IntegrityError(errno=1062, msg="duplicate")]
    with patch("app.get_connection", side_effect=[connection(), account]):
        response = client.post("/profile/username", data={
            "csrf_token": token, "username": "Taken_Name"})
    assert response.status_code == 409
    account.rollback.assert_called_once()
    account.commit.assert_not_called()


@pytest.mark.parametrize("username", ("", " bad", "bad ", "x" * 51, "bad name", "<script>"))
def test_username_rejects_invalid_values_without_write(client, username):
    token = profile_token(client)
    account = connection()
    with patch("app.get_connection", side_effect=[connection(), account]):
        response = client.post("/profile/username", data={
            "csrf_token": token, "username": username})
    assert response.status_code == 400
    assert "UPDATE StudentAccount" not in str(account.cursor.return_value.execute.call_args_list)


@pytest.mark.parametrize("format_name,filename", [
    ("JPEG", "photo.jpg"), ("PNG", "photo.png"), ("WEBP", "photo.webp"),
])
def test_valid_picture_is_reencoded_and_served_only_to_owner(client, tmp_path, format_name, filename):
    token = profile_token(client)
    with patch("app.get_connection", return_value=connection()):
        saved = client.post("/profile/picture", data={
            "csrf_token": token, "picture": (BytesIO(image_bytes(format_name)), filename)},
            content_type="multipart/form-data")
        shown = client.get("/profile/picture")
    assert saved.status_code == 303
    assert shown.status_code == 200 and shown.mimetype == "image/webp"
    assert (tmp_path / "avatars" / "7.webp").is_file()
    with Image.open(BytesIO(shown.data)) as decoded:
        assert decoded.format == "WEBP"
        assert not decoded.getexif()
        assert decoded.width == decoded.height
    with client.session_transaction() as session:
        session["student_id"] = 8
    with patch("app.get_connection", return_value=connection((8, "Bob", "bob@example.test", None))):
        assert client.get("/profile/picture").status_code == 404


@pytest.mark.parametrize("width,height", [(24, 24), (48, 24), (24, 48), (1200, 600)])
def test_avatar_upload_center_crops_square_portrait_landscape_and_large_images(client, width, height):
    token = profile_token(client)
    source = Image.new("RGB", (width, height), "blue")
    if width >= height:
        source.paste("green", (width // 3, 0, 2 * width // 3, height))
    else:
        source.paste("green", (0, height // 3, width, 2 * height // 3))
    data = BytesIO()
    source.save(data, format="PNG")
    with patch("app.get_connection", return_value=connection()):
        response = client.post("/profile/picture", data={
            "csrf_token": token, "picture": (BytesIO(data.getvalue()), "picture.png")},
            content_type="multipart/form-data")
        saved = client.get("/profile/picture")
    assert response.status_code == 303
    with Image.open(BytesIO(saved.data)) as avatar:
        assert avatar.width == avatar.height <= 512
        red, green, blue = avatar.convert("RGB").getpixel((avatar.width // 2, avatar.height // 2))
        assert green > red and green > blue


def test_replacing_picture_keeps_one_file_and_header_uses_it(client, tmp_path):
    token = profile_token(client)
    with patch("app.get_connection", return_value=connection()):
        first = client.post("/profile/picture", data={
            "csrf_token": token, "picture": (BytesIO(image_bytes("PNG")), "one.png")},
            content_type="multipart/form-data")
        original = client.get("/profile/picture").data
        second = client.post("/profile/picture", data={
            "csrf_token": token, "picture": (BytesIO(image_bytes("JPEG", "red")), "two.jpg")},
            content_type="multipart/form-data")
        replacement = client.get("/profile/picture").data
        refreshed = client.get("/profile")
    assert first.status_code == second.status_code == 303
    assert len(list((tmp_path / "avatars").iterdir())) == 1
    assert original != replacement
    assert refreshed.get_data(as_text=True).count('src="/profile/picture"') == 2


def test_picture_remains_available_after_session_is_recreated(client):
    token = profile_token(client)
    with patch("app.get_connection", return_value=connection()):
        assert client.post("/profile/picture", data={
            "csrf_token": token, "picture": (BytesIO(image_bytes("PNG")), "photo.png")},
            content_type="multipart/form-data").status_code == 303
    with client.session_transaction() as saved:
        saved.clear()
    assert client.get("/profile/picture").location == "/login"
    with client.session_transaction() as saved:
        saved["student_id"] = 7
    with patch("app.get_connection", return_value=connection()):
        assert client.get("/profile/picture").status_code == 200
        assert 'src="/profile/picture"' in client.get("/profile").get_data(as_text=True)


def test_saved_picture_and_username_are_shown_on_existing_account_pages(client, tmp_path):
    token = profile_token(client)
    with patch("app.get_connection", return_value=connection()):
        assert client.post("/profile/picture", data={
            "csrf_token": token, "picture": (BytesIO(image_bytes("PNG")), "photo.png")},
            content_type="multipart/form-data").status_code == 303

    updated = (7, "Alice_New", "alice@example.test", ACCOUNT[3])
    with patch("app.get_connection", return_value=connection(updated)):
        profile = client.get("/profile").get_data(as_text=True)
    with patch("app.get_connection", return_value=connection(("Alice_New",))), patch(
            "backend.web.accounts.list_records", return_value=[]):
        home = client.get("/home").get_data(as_text=True)
    with patch("app.get_connection", return_value=connection(updated)), patch(
            "backend.web.accounts.list_records", return_value=[]), patch(
            "backend.web.accounts.count_records", return_value=0):
        history = client.get("/history").get_data(as_text=True)
    report = {
        "schema_version": "checking-report-1.0",
        "document": {"filename": "paper.docx", "document_type": "DOCX",
                     "citation_style": "IEEE", "checked_at": "2026-11-06T09:30:12+00:00",
                     "processing_status": "SUCCESS", "reference_region_status": "FOUND",
                     "page_count": None},
        "summary": {"confirmed_issues": 0, "review_required_findings": 0,
                    "unverified_items": 0, "by_objective": {
                        name: {"confirmed": 0, "review_required": 0, "unverified": 0}
                        for name in ("O1", "O2", "O3")}},
        "findings": [], "matching": [], "verification": [], "crossref_requested": False,
    }
    with patch("app.get_connection", return_value=connection(updated)), patch(
            "backend.web.accounts.get_saved_report", return_value=report):
        saved_report = client.get("/report/42").get_data(as_text=True)
    for html in (profile, home, history, saved_report):
        assert "Alice_New" in html
        assert 'src="/profile/picture"' in html
    assert "alice@example.test" in profile
    assert "alice@example.test" not in home and "alice@example.test" not in history


def test_image_metadata_is_not_stored_in_account_avatar(client, tmp_path):
    token = profile_token(client)
    source = BytesIO()
    exif = Image.Exif()
    exif[315] = "Private camera owner"
    Image.new("RGB", (16, 12), "green").save(source, format="JPEG", exif=exif)
    with patch("app.get_connection", return_value=connection()):
        response = client.post("/profile/picture", data={
            "csrf_token": token, "picture": (BytesIO(source.getvalue()), "photo.jpg")},
            content_type="multipart/form-data")
    saved = (tmp_path / "avatars" / "7.webp").read_bytes()
    assert response.status_code == 303
    assert b"Private camera owner" not in saved
    with Image.open(BytesIO(saved)) as picture:
        assert not picture.getexif()


def test_oversized_picture_is_rejected_without_replacing_current_image(client, tmp_path):
    token = profile_token(client)
    with patch("app.get_connection", return_value=connection()):
        client.post("/profile/picture", data={
            "csrf_token": token, "picture": (BytesIO(image_bytes("PNG")), "one.png")},
            content_type="multipart/form-data")
        before = (tmp_path / "avatars" / "7.webp").read_bytes()
        response = client.post("/profile/picture", data={
            "csrf_token": token, "picture": (BytesIO(b"x" * (2 * 1024 * 1024 + 1)), "large.png")},
            content_type="multipart/form-data")
    assert response.status_code == 413
    assert (tmp_path / "avatars" / "7.webp").read_bytes() == before


@pytest.mark.parametrize("filename,content", [
    ("bad.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"),
    ("bad.png", b"not an image"),
    ("bad.txt", image_bytes("PNG")),
])
def test_picture_rejects_unsupported_or_corrupt_content(client, tmp_path, filename, content):
    token = profile_token(client)
    with patch("app.get_connection", return_value=connection()):
        response = client.post("/profile/picture", data={
            "csrf_token": token, "picture": (BytesIO(content), filename)},
            content_type="multipart/form-data")
    assert response.status_code == 400
    assert not (tmp_path / "avatars" / "7.webp").exists()


def test_profile_mutations_require_authentication_and_csrf(client, tmp_path):
    with patch("app.get_connection", return_value=connection()):
        assert client.post("/profile/username", data={"username": "Other"}).status_code == 403
        assert client.post("/profile/picture", data={
            "picture": (BytesIO(image_bytes("PNG")), "x.png")},
            content_type="multipart/form-data").status_code == 403
    with client.session_transaction() as saved:
        saved.clear()
    with patch("app.get_connection") as database:
        assert client.post("/profile/username", data={"username": "Other"}).location == "/login"
        assert client.get("/profile/picture").location == "/login"
    database.assert_not_called()
    assert not (tmp_path / "avatars").exists()
