"""Registration, local sign-in, Home and logout handlers."""

import re
import secrets

from flask import current_app, flash, redirect, render_template, request, session, url_for
from mysql.connector import Error, IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from citeguard.utils.email import is_valid_email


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

        # Handle a UNIQUE conflict that occurs after the earlier checks.
        # 处理查重之后、写入时发生的 UNIQUE 冲突。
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

    # Use the same message for a missing account and a wrong password.
    # 账号不存在或密码错误时使用相同提示。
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
        # Do not expose database details to the student.
        # 不向学生显示数据库错误细节。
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

    # Verify the stored hash and keep only the student ID in session.
    # 验证数据库中的密码 hash，session 只保存学生 ID。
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
    return render_template("home_placeholder.html", username=student[0],
                           upload_csrf=session["upload_csrf"])


def handle_logout():
    session.clear()
    return redirect(url_for("login"))


