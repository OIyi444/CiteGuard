"""Handle account pages and mutations while keeping SQL in the Web layer. / 处理账号页面及修改，并将 SQL 留在 Web 层。"""

import hmac
import re
import secrets
from datetime import date, datetime, timezone

from flask import abort, current_app, flash, make_response, redirect, render_template, request, send_file, session, url_for
from mysql.connector import Error, IntegrityError
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash, generate_password_hash

from backend.utils.email import is_valid_email
from backend.report_store import (
    SavedReportInvalid, count_records, delete_record, get_saved_report, list_records,
)
from backend.web.profile_assets import AvatarTooLarge, InvalidAvatar, MAX_AVATAR_BYTES, avatar_path, save_avatar


HISTORY_PAGE_SIZE = 10  # 与 History 的有界 SQL 查询及页码导航共用。


def _history_delete_token():
    """Share a Session token across Home and History for constant-time POST checks. / Home 与 History 共用 Session token，POST 时做恒定时间比较。"""

    if "history_delete_csrf" not in session:
        session["history_delete_csrf"] = secrets.token_urlsafe(32)
    return session["history_delete_csrf"]


def handle_register(get_connection):
    # Display the registration page for a GET request. / GET 请求显示注册页面。
    if request.method == "GET":
        return render_template("register.html")

    # Read and normalize submitted values. / 读取并整理提交的资料。
    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    confirmation = request.form.get("confirm_password", "")

    # Keep safe fields when redisplaying the form. / 表单出错时保留非密码字段。
    values = {"username": username, "email": email}

    # Display feedback with the appropriate HTTP status. / 显示反馈并返回对应的 HTTP 状态。
    def show(message, status):
        return (
            render_template("register.html", message=message, values=values),
            status,
        )

    # Validate required fields. / 检查必填字段。
    if not all((username, email, password, confirmation)):
        return show("Please complete all fields.", 400)

    # Validate username length and allowed characters. / 检查用户名长度和允许的字符。
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,50}", username):
        return show(
            "Username must be 3–50 characters using letters, numbers, "
            "dots, underscores or hyphens.",
            400,
        )

    # Separate the email into its local and domain parts. / 将邮箱分成 @ 前后两部分。
    # Validate email length and domain format. / 检查邮箱长度和域名格式。
    if not is_valid_email(email):
        return show("Enter a valid email address (up to 255 characters).", 400)

    # Validate password length and confirmation. / 检查密码长度及确认密码。
    if not 8 <= len(password) <= 128 or not password.strip():
        return show("Password must be 8–128 characters.", 400)

    if password != confirmation:
        return show("Passwords do not match.", 400)

    connection = None
    cursor = None

    try:
        # Connect using the existing application database account. / 使用现有应用账户连接数据库。
        connection = get_connection()
        cursor = connection.cursor()

        # Check whether the username already exists. / 检查用户名是否已存在。
        cursor.execute(
            "SELECT student_id FROM StudentAccount "
            "WHERE username = %s LIMIT 1",
            (username,),
        )
        if cursor.fetchone():
            return show("Username is already taken.", 409)

        # Check whether the email already exists. / 检查邮箱是否已存在。
        cursor.execute(
            "SELECT student_id FROM StudentAccount "
            "WHERE email = %s LIMIT 1",
            (email,),
        )
        if cursor.fetchone():
            return show("Email is already registered.", 409)

        # Hash the password before saving the account. / 储存账户前先将密码转换为 hash。
        password_hash = generate_password_hash(password)
        cursor.execute(
            "INSERT INTO StudentAccount "
            "(username, email, password_hash) VALUES (%s, %s, %s)",
            (username, email, password_hash),
        )
        connection.commit()

        # Show a one-time notice after redirecting to Sign In. / 跳转登录页后显示一次成功提示。
        flash("Sign up successful. Please sign in.", "signup_success")
        return redirect(url_for("login"), code=303)

    except (Error, ValueError) as error:
        # Roll back an incomplete database operation. / 回滚尚未完成的数据库操作。
        if connection:
            try:
                connection.rollback()
            except Error:
                pass  # A lost connection may prevent rollback. / 连接中断时可能无法回滚。

        # Handle a UNIQUE conflict that occurs after the earlier checks. / 处理查重之后、写入时发生的 UNIQUE 冲突。
        if isinstance(error, IntegrityError) and error.errno == 1062:
            return show("Username or email is already registered.", 409)

        # Log only safe error details for debugging. / 仅记录可安全分享的错误资料以便排查。
        current_app.logger.warning(
            "Registration failed: %s (errno=%s)",
            type(error).__name__,
            getattr(error, "errno", None),
        )
        return show(
            "Registration is temporarily unavailable. Please try again.",
            503,
        )

    finally:
        # Close database resources even when registration fails. / 注册失败时也关闭数据库资源。
        if cursor:
            try:
                cursor.close()
            except Error:
                pass

        if connection:
            try:
                connection.close()
            except Error:
                pass


def handle_login(get_connection):
    # Show the Sign In page. / GET 请求显示登录页面。
    if request.method == "GET":
        if session.get("student_id") is not None:
            return redirect(url_for("student_home"))
        return render_template("login.html")

    # Read the identifier and password. / 读取用户名或邮箱及密码。
    identifier = request.form.get("identifier", "").strip()
    password = request.form.get("password", "")
    remember = request.form.get("stay_signed_in") == "on"

    # Use the same message for a missing account and a wrong password. / 账号不存在或密码错误时使用相同提示。
    invalid = "Invalid username or email or password."

    if not identifier or not password:
        return render_template(
            "login.html",
            message=invalid,
            identifier=identifier,
            remember=remember,
        ), 401

    connection = None
    cursor = None

    try:
        # Find the student using parameterized SQL. / 使用参数化 SQL 查找学生账户。
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT student_id, password_hash FROM StudentAccount "
            "WHERE username = %s OR email = %s LIMIT 1",
            (identifier, identifier.lower()),
        )
        student = cursor.fetchone()

    except (Error, ValueError):
        # Do not expose database details to the student. / 不向学生显示数据库错误细节。
        return render_template(
            "login.html",
            message="Sign in is temporarily unavailable. Please try again.",
            identifier=identifier,
            remember=remember,
        ), 503

    finally:
        # Close database resources. / 关闭数据库资源。
        if cursor is not None:
            try:
                cursor.close()
            except Error:
                pass

        if connection is not None:
            try:
                connection.close()
            except Error:
                pass

    # Verify the stored hash and keep only the student ID in session. / 验证数据库中的密码 hash，session 只保存学生 ID。
    if student and student[1] and check_password_hash(student[1], password):
        session.clear()
        if remember:
            session.permanent = True
        session["student_id"] = student[0]
        return redirect(url_for("student_home"))

    return render_template(
        "login.html",
        message=invalid,
        identifier=identifier,
        remember=remember,
    ), 401


def handle_home(get_connection):
    student_id = session.get("student_id")
    if student_id is None:
        return redirect(url_for("login"))

    connection = None
    cursor = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT username FROM StudentAccount WHERE student_id = %s LIMIT 1",
            (student_id,),
        )
        student = cursor.fetchone()
    except (Error, ValueError) as error:
        current_app.logger.warning(
            "Home page failed: %s (errno=%s)",
            type(error).__name__,
            getattr(error, "errno", None),
        )
        return "Home page is temporarily unavailable. Please try again.", 503
    finally:
        if cursor:
            try:
                cursor.close()
            except Error:
                pass
        if connection:
            try:
                connection.close()
            except Error:
                pass

    if not student:
        session.clear()
        return redirect(url_for("login"))
    if "upload_csrf" not in session:
        session["upload_csrf"] = secrets.token_urlsafe(32)
    try:
        recent_records = list_records(get_connection, student_id, limit=5)
    except (Error, ValueError) as error:
        current_app.logger.warning("Recent checks load failed: %s (errno=%s)",
                                   type(error).__name__, getattr(error, "errno", None))
        return "Recent checks are temporarily unavailable. Please try again.", 503
    return render_template("home_placeholder.html", username=student[0],
                           upload_csrf=session["upload_csrf"],
                           history_delete_csrf=_history_delete_token(),
                           recent_records=recent_records)


def _account_for_page(get_connection):
    """Read the Session account; Profile/History reject cookies for deleted accounts. / 读取 Session 账户；Profile 和 History 不信任已删除账户的旧 cookie。"""

    student_id = session.get("student_id")
    if student_id is None:
        return None, redirect(url_for("login"))
    connection = None
    cursor = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT student_id, username, email, created_at "
            "FROM StudentAccount WHERE student_id = %s LIMIT 1",
            (student_id,),
        )
        student = cursor.fetchone()
    except (Error, ValueError) as error:
        current_app.logger.warning("Account page failed: %s (errno=%s)",
                                   type(error).__name__, getattr(error, "errno", None))
        return None, ("Account page is temporarily unavailable. Please try again.", 503)
    finally:
        if cursor:
            try:
                cursor.close()
            except Error:
                pass
        if connection:
            try:
                connection.close()
            except Error:
                pass
    if not student:
        session.clear()
        return None, redirect(url_for("login"))
    return student, None


def _profile_token():
    if "profile_csrf" not in session:
        session["profile_csrf"] = secrets.token_urlsafe(32)
    return session["profile_csrf"]


def _profile_page(student, message=None, status=200):
    """Reuse one Profile page and feedback for Username and picture forms. / Username 与头像表单共用现有 Profile 页面及反馈。"""

    student_id, username, email, created_at = student
    response = make_response(render_template(
        "profile.html", student_id=student_id, username=username,
        email=email or "Not available",
        member_since=created_at.strftime("%d %b %Y") if created_at else "Not available",
        profile_csrf=_profile_token(), profile_message=message), status)
    response.headers["Cache-Control"] = "no-store"
    return response


def handle_profile(get_connection):
    """Display the current StudentAccount with read-only Email. / 显示当前账户，Email 保持只读。"""

    student, response = _account_for_page(get_connection)
    return response if response is not None else _profile_page(student)


def handle_update_username(get_connection):
    """Update only the Session account Username; database uniqueness handles races. / 仅用 Session 的 student_id 更新本账户用户名；数据库唯一约束处理并发冲突。"""

    student, response = _account_for_page(get_connection)
    if response is not None:
        return response
    expected = session.get("profile_csrf", "")
    if not expected or not hmac.compare_digest(request.form.get("csrf_token", ""), expected):
        abort(403)
    username = request.form.get("username", "")
    if username != username.strip() or not re.fullmatch(r"[A-Za-z0-9._-]{3,50}", username):
        return _profile_page(student, "Username must be 3–50 characters using letters, numbers, dots, underscores or hyphens, with no surrounding spaces.", 400)
    if username == student[1]:
        return redirect(url_for("student_profile"), code=303)

    connection = cursor = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute("SELECT student_id FROM StudentAccount WHERE username = %s "
                       "AND student_id <> %s LIMIT 1", (username, student[0]))
        if cursor.fetchone():
            return _profile_page(student, "Username is already taken.", 409)
        cursor.execute("UPDATE StudentAccount SET username = %s WHERE student_id = %s",
                       (username, student[0]))
        connection.commit()
    except (Error, ValueError) as error:
        if connection:
            try:
                connection.rollback()
            except Error:
                pass
        if isinstance(error, IntegrityError) and error.errno == 1062:
            return _profile_page(student, "Username is already taken.", 409)
        current_app.logger.warning("Username update failed: %s (errno=%s)",
                                   type(error).__name__, getattr(error, "errno", None))
        return _profile_page(student, "Could not update username. Please try again.", 503)
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()
    flash("Username updated.", "profile_success")
    return redirect(url_for("student_profile"), code=303)


def handle_profile_picture(get_connection):
    """Read or replace only this account's re-encoded avatar. / 仅读取或替换当前账户重新编码的头像。"""

    student, response = _account_for_page(get_connection)
    if response is not None:
        return response
    if request.method == "GET":
        picture = avatar_path(current_app.instance_path, student[0])
        if not picture.is_file():
            abort(404)
        result = make_response(send_file(picture, mimetype="image/webp"))
        result.headers["Cache-Control"] = "no-store"
        return result

    request.max_content_length = MAX_AVATAR_BYTES + 64 * 1024
    request.max_form_memory_size = 64 * 1024
    request.max_form_parts = 3
    try:
        expected = session.get("profile_csrf", "")
        if not expected or not hmac.compare_digest(request.form.get("csrf_token", ""), expected):
            abort(403)
        picture = request.files.get("picture")
        if picture is None:
            return _profile_page(student, "Choose a picture to upload.", 400)
        save_avatar(picture, current_app.instance_path, student[0])
    except RequestEntityTooLarge:
        return _profile_page(student, "Choose a picture no larger than 2 MB.", 413)
    except AvatarTooLarge as error:
        return _profile_page(student, str(error), 413)
    except InvalidAvatar as error:
        return _profile_page(student, str(error), 400)
    except OSError as error:
        current_app.logger.warning("Profile picture save failed: %s", type(error).__name__)
        return _profile_page(student, "Could not save picture. Please try again.", 503)
    flash("Profile picture updated.", "profile_success")
    return redirect(url_for("student_profile"), code=303)


def _history_filters(values):
    """Validate style and ISO date for queries, paging and delete redirects. / 验证格式与 ISO 日期，供查询、分页及删除后跳转共用。"""

    style = values.get("style", "")
    date_text = values.get("date", "")
    if style not in ("", "APA7", "IEEE"):
        abort(400)
    filters = {"citation_style": style} if style else {}
    if date_text:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_text):
            abort(400)
        try:
            filters["checked_on"] = date.fromisoformat(date_text)
        except ValueError:
            abort(400)
        if filters["checked_on"] > datetime.now(timezone.utc).date():
            abort(400)
    return style, date_text, filters


def handle_history(get_connection):
    """Page only saved CheckingRecords owned by the Session account. / 仅分页显示 Session 账户拥有且已保存报告的记录。"""

    student, response = _account_for_page(get_connection)
    if response is not None:
        return response
    page = request.args.get("page", 1, type=int)
    if page < 1:
        abort(404)
    style, date_text, filters = _history_filters(request.args)
    try:
        total_records = count_records(get_connection, student[0], **filters)
        total_pages = max(1, (total_records + HISTORY_PAGE_SIZE - 1) // HISTORY_PAGE_SIZE)
        if page > total_pages:
            abort(404)
        records = list_records(get_connection, student[0], limit=HISTORY_PAGE_SIZE,
                               offset=(page - 1) * HISTORY_PAGE_SIZE, **filters)
    except (Error, ValueError) as error:
        current_app.logger.warning("History load failed: %s (errno=%s)",
                                   type(error).__name__, getattr(error, "errno", None))
        return "Checking history is temporarily unavailable. Please try again.", 503
    page_start = max(1, page - 2)
    page_end = min(total_pages, page_start + 4)
    page_start = max(1, page_end - 4)
    response = make_response(render_template(
        "history.html", username=student[1], records=records, page=page,
        total_pages=total_pages, page_numbers=range(page_start, page_end + 1),
        selected_style=style, selected_date=date_text,
        maximum_history_date=datetime.now(timezone.utc).date().isoformat(),
        history_delete_csrf=_history_delete_token()))
    response.headers["Cache-Control"] = "no-store"
    return response


def handle_delete_history(get_connection, check_id):
    """Delete only one owned check after authentication and CSRF validation. / 认证及 CSRF 验证通过后，仅删除本账户的一份检查。"""

    student, response = _account_for_page(get_connection)
    if response is not None:
        return response
    expected = session.get("history_delete_csrf", "")
    received = request.form.get("csrf_token", "")
    if not expected or not hmac.compare_digest(received, expected):
        abort(403)
    source = request.form.get("source")
    page = max(1, request.form.get("page", 1, type=int))
    style, date_text, filters = _history_filters(request.form)

    def destination():
        if source == "home":
            return url_for("student_home")
        return url_for("student_history", page=page, style=style or None,
                       date=date_text or None)

    try:
        deleted = delete_record(get_connection, student[0], check_id)
    except (Error, ValueError, RuntimeError) as error:
        current_app.logger.warning("History deletion failed: %s (errno=%s)",
                                   type(error).__name__, getattr(error, "errno", None))
        flash("Could not delete this checking record. Please try again.", "history_error")
        return redirect(destination(), code=303)
    if not deleted:
        abort(404)
    flash("Checking record deleted.", "history_success")
    if source == "home":
        return redirect(url_for("student_home"), code=303)
    try:
        remaining = count_records(get_connection, student[0], **filters)
        last_page = max(1, (remaining + HISTORY_PAGE_SIZE - 1) // HISTORY_PAGE_SIZE)
    except (Error, ValueError):
        # Deletion has committed; if recount fails, return to page one rather than an empty last page. / 删除已提交；重新计数失败时跳回首页，避免落在空末页。
        last_page = 1
    return redirect(url_for("student_history", page=min(page, last_page),
                            style=style or None, date=date_text or None), code=303)


def handle_saved_report(get_connection, check_id):
    """Verify the account before fetching a report by Session ownership. / 先验证账户，再按 Session 所属关系读取报告。"""

    student, response = _account_for_page(get_connection)
    if response is not None:
        return response
    try:
        report = get_saved_report(get_connection, student[0], check_id)
    except (Error, ValueError, SavedReportInvalid) as error:
        current_app.logger.warning("Saved report load failed: %s (errno=%s)",
                                   type(error).__name__, getattr(error, "errno", None))
        return "Saved report is temporarily unavailable. Please try again.", 503
    if report is None:
        abort(404)
    back_url = url_for("student_home") if request.args.get("from") == "home" else url_for("student_history")
    response = make_response(render_template("report.html", username=student[1], report=report,
                                             report_back_url=back_url))
    response.headers["Cache-Control"] = "no-store"
    return response


def handle_logout():
    session.clear()
    return redirect(url_for("login"))


