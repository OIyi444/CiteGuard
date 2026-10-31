"""Flask entry point for CiteGuard."""

import os
import hashlib
import smtplib
import ssl
import threading
from email.message import EmailMessage
import token
from urllib.parse import urlsplit
import re
import hmac
import secrets
import time
from datetime import timedelta

from click import Path
from flask import Flask, flash, jsonify, make_response, redirect, render_template, request, session, url_for
from dotenv import load_dotenv
from mysql.connector import Error, IntegrityError
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge
from werkzeug.security import check_password_hash, generate_password_hash
from authlib.integrations.flask_client import OAuth

from db import get_connection
from document_extraction import ExtractionError, MAX_FILE_BYTES, extract_document


app = Flask(__name__)
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

# Configure the Google OAuth client. / 配置 Google OAuth 客户端。
oauth = OAuth(app)

oauth.register(
    name="google",
    client_id=os.environ["GOOGLE_CLIENT_ID"],
    client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"}
)

# Set session lifetime and cookie protection. / 设置 session 有效期和 cookie 保护。
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=(
        os.getenv("GOOGLE_REDIRECT_URI", "").lower().startswith("https://")
        or os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
    ),
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
    SESSION_REFRESH_EACH_REQUEST=False,
)
if not app.secret_key:
    raise RuntimeError("Set SECRET_KEY in .env before starting CiteGuard")


# Keep the Phase 1 smoke-test route available. / 保留 Phase 1 的基础运行检查路由。
@app.route("/")
def home():
    return "CiteGuard is running"

@app.route("/register", methods=["GET", "POST"])
def register():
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
    local, _, domain = email.partition("@")
    labels = domain.split(".")

    # Validate email length and domain format. / 检查邮箱长度和域名格式。
    if (
        len(email) > 255
        or not local
        or any(ch.isspace() for ch in local)
        or local.startswith(".")
        or local.endswith(".")
        or ".." in local
        or len(labels) < 2
        or not re.fullmatch(r"[A-Za-z]{2,63}", labels[-1])
        or any(
            not label
            or label[0] == "-"
            or label[-1] == "-"
            or not re.fullmatch(r"[A-Za-z0-9-]+", label)
            for label in labels
        )
    ):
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
        app.logger.warning(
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


@app.route("/login", methods=["GET", "POST"])
def login():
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

# Google sign-in settings and helpers. / Google 登录设置与辅助函数。
GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
GOOGLE_ISSUER = "https://accounts.google.com"
PENDING_GOOGLE_SECONDS = 600


def google_username(name, email):
    """Make a username that follows the existing registration rules."""
    for source in (name, email.partition("@")[0], "student"):
        base = re.sub(r"[^A-Za-z0-9._-]+", "_", source if isinstance(source, str) else "").strip("._-")[:50]
        if len(base) >= 3:
            return base
    return "student"


# Add a suffix when a generated username is taken. / 生成的用户名重复时加入编号。
def google_username_candidate(base, number):
    if number == 1:
        return base
    suffix = f"_{number}"
    return base[:50 - len(suffix)] + suffix


# Create the student session after Google authentication. / Google 验证成功后建立学生 session。
def google_sign_in(student_id, remember=False):
    session.clear()
    # Use the existing seven-day session for every successful Google sign-in.
    # 每次 Google 登录成功都使用现有的七天 session。
    session.permanent = True
    session["student_id"] = student_id
    return redirect(url_for("student_home"))


# Keep a Google account-link request for only ten minutes. / Google 账号关联请求只保留十分钟。
def google_pending():
    pending = session.get("pending_google")
    if not pending or time.time() - pending["created_at"] > PENDING_GOOGLE_SECONDS:
        session.pop("pending_google", None)
        return None
    return pending


# Start Google sign in and pass along Stay Signed In. / 启动 Google 登录并传递保持登录选项。
@app.route("/auth/google")
def google_login():
    session.clear()
    if request.args.get("remember") == "1":
        session["remember_google"] = True
    return oauth.google.authorize_redirect(
        os.environ["GOOGLE_REDIRECT_URI"]
    )


# Verify Google's response before using its account details. / 使用 Google 账户资料前先验证回调。
@app.route("/auth/google/callback")
def google_callback():
    try:
        # Authlib validates state, nonce, signature, audience and token time. / Authlib 验证回调状态、签名及 token 时效。
        token = oauth.google.authorize_access_token()
    except Exception:
        session.clear()
        return "Google authentication could not be verified.", 400

    # Require a verified email and valid Google identity. / 只接受已验证邮箱及有效 Google 身份。
    user = token.get("userinfo") if token.get("id_token") else None
    if not user or user.get("iss") not in GOOGLE_ISSUERS or user.get("email_verified") is not True:
        session.clear()
        return "Google authentication could not be verified.", 400

    subject = user.get("sub")
    email = user.get("email")
    if (not isinstance(subject, str) or not 0 < len(subject) <= 255
            or not isinstance(email, str) or not 0 < len(email) <= 255
            or "@" not in email):
        session.clear()
        return "Google authentication could not be verified.", 400

    # Normalize Google's two issuer forms to one key. / 将 Google 的两种 issuer 格式统一为一个键。
    identity = ("google", GOOGLE_ISSUER, subject)
    email = email.lower()
    base = google_username(user.get("name"), email)
    remember = session.get("remember_google") is True
    session.clear()  # Drop Authlib state and the token. / 清除 Authlib 状态及 token。
    connection = None
    cursor = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        # Check linked identity first, then existing email. / 先查关联身份，再查已有邮箱。
        for number in range(1, 21):
            cursor.execute(
                "SELECT s.student_id FROM ExternalIdentity e "
                "JOIN StudentAccount s ON s.student_id = e.student_id "
                "WHERE e.provider = %s AND e.issuer = %s AND e.subject = %s LIMIT 1",
                identity,
            )
            linked = cursor.fetchone()
            if linked:
                return google_sign_in(linked[0], remember)

            cursor.execute(
                "SELECT student_id, password_hash FROM StudentAccount WHERE email = %s LIMIT 1",
                (email,),
            )
            existing = cursor.fetchone()
            if existing:
                # Ask for the local password before linking accounts. / 关联已有账号前要求输入本地密码。
                session["pending_google"] = {
                    "issuer": identity[1], "subject": subject, "email": email,
                    "student_id": existing[0], "csrf": secrets.token_urlsafe(32),
                    "created_at": time.time(), "remember": remember,
                }
                return redirect(url_for("google_link"))

            # Try a free username for a new Google-only account. / 为新的纯 Google 账号寻找可用用户名。
            username = google_username_candidate(base, number)
            cursor.execute(
                "SELECT student_id FROM StudentAccount WHERE username = %s LIMIT 1",
                (username,),
            )
            if cursor.fetchone():
                continue

            try:
                # Save the student and Google identity together. / 在同一事务中储存学生及 Google 身份。
                cursor.execute(
                    "INSERT INTO StudentAccount (username, email, password_hash) "
                    "VALUES (%s, %s, %s)", (username, email, None),
                )
                student_id = cursor.lastrowid
                cursor.execute(
                    "INSERT INTO ExternalIdentity "
                    "(student_id, provider, issuer, subject, linked_at) "
                    "VALUES (%s, %s, %s, %s, NOW())",
                    (student_id, *identity),
                )
                connection.commit()
                return google_sign_in(student_id, remember)
            except IntegrityError as error:
                connection.rollback()
                if error.errno != 1062:
                    raise
                # Retry after a concurrent duplicate insert. / 并发写入造成重复时重新查找并重试。
                continue
        return "Google sign in is temporarily unavailable. Please try again.", 503
    except (Error, ValueError) as error:
        if connection:
            try:
                connection.rollback()
            except Error:
                pass
        app.logger.warning("Google sign in failed: %s (errno=%s)",
                           type(error).__name__, getattr(error, "errno", None))
        return "Google sign in is temporarily unavailable. Please try again.", 503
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


# Link Google only after the existing local password is checked. / 验证现有本地密码后才关联 Google。
@app.route("/auth/google/link", methods=["GET", "POST"])
def google_link():
    pending = google_pending()
    if not pending:
        return "Google sign in expired. Please start again.", 400
    if request.method == "GET":
        return render_template("link_google.html", csrf_token=pending["csrf"])

    # Confirm the request came from this pending session. / 确认请求来自这次待关联的 session。
    csrf = request.form.get("csrf_token", "")
    if not hmac.compare_digest(csrf, pending["csrf"]):
        return "Google sign in expired. Please start again.", 400
    session.pop("pending_google", None)  # One attempt per callback. / 每次回调只允许确认一次。
    password = request.form.get("password", "")
    if not password:
        return render_template("link_google.html", message="Unable to link this account. Start Google sign in again to retry."), 401

    connection = None
    cursor = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT student_id, password_hash FROM StudentAccount "
            "WHERE email = %s AND student_id = %s FOR UPDATE",
            (pending["email"], pending["student_id"]),
        )
        student = cursor.fetchone()
        if not student or not student[1] or not check_password_hash(student[1], password):
            return render_template("link_google.html", message="Unable to link this account. Start Google sign in again to retry."), 401

        # Store the Google identity after the password matches. / 密码正确后储存 Google 身份关联。
        identity = ("google", pending["issuer"], pending["subject"])
        cursor.execute(
            "INSERT INTO ExternalIdentity "
            "(student_id, provider, issuer, subject, linked_at) "
            "VALUES (%s, %s, %s, %s, NOW())",
            (student[0], *identity),
        )
        connection.commit()
        return google_sign_in(student[0], pending.get("remember") is True)
    except (Error, ValueError) as error:
        if connection:
            try:
                connection.rollback()
            except Error:
                pass
        app.logger.warning("Google linking failed: %s (errno=%s)",
                           type(error).__name__, getattr(error, "errno", None))
        return "Google sign in is temporarily unavailable. Please try again.", 503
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


# Password reset settings and request limits. / 密码重设设置与请求次数限制。
RESET_CONFIRMATION = (
    "Your reset email has been submitted for delivery. "
    "Please check your inbox and spam folder."
)
_reset_request_times = {}
_reset_request_lock = threading.Lock()


# Check the site address and mail settings before creating a link. / 建立重设链接前检查网站地址及邮件设置。
def reset_delivery_config():
    """Use a fixed site address so an untrusted Host header cannot change email links."""
    # Use a fixed URL instead of the request Host header. / 使用固定网址，不采用请求中的 Host 标头。
    base_url = os.getenv("RESET_BASE_URL", "").rstrip("/")
    parsed = urlsplit(base_url)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password or parsed.path
            or parsed.query or parsed.fragment
            or (parsed.scheme == "http" and parsed.hostname not in
                {"localhost", "127.0.0.1", "::1"})):
        raise ValueError("Invalid RESET_BASE_URL")
    # Require the configured SMTP account. / 检查已配置的 SMTP 账户。
    host = os.getenv("SMTP_HOST", "")
    username = os.getenv("SMTP_USERNAME", "")
    password = os.getenv("SMTP_PASSWORD", "")
    sender = os.getenv("SMTP_FROM_EMAIL", "")
    if not all((host, username, password, sender)):
        raise ValueError("SMTP configuration is incomplete")
    port = int(os.getenv("SMTP_PORT", "587"))
    if not 1 <= port <= 65535:
        raise ValueError("Invalid SMTP_PORT")
    use_ssl = os.getenv("SMTP_USE_SSL", "false").lower() == "true"
    return base_url, host, port, username, password, sender, use_ssl


# Send the reset link through the configured mail server. / 通过已配置的邮件服务器发送重设链接。
def send_reset_email(recipient, reset_url):
    _, host, port, username, password, sender, use_ssl = reset_delivery_config()
    # Include the link and its 30-minute lifetime. / 邮件中说明链接及三十分钟有效期。
    message = EmailMessage()
    message["Subject"] = "Reset your CiteGuard password"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        "Use this link to reset your CiteGuard password within 30 minutes:\n"
        f"{reset_url}\n\nIf you did not request this, ignore this email."
    )
    # Use SSL directly or upgrade with STARTTLS. / 使用 SSL 或通过 STARTTLS 加密连接。
    if use_ssl:
        with smtplib.SMTP_SSL(host, port, timeout=10,
                              context=ssl.create_default_context()) as smtp:
            smtp.login(username, password)
            refused = smtp.send_message(message)

            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)
            
    else:
        with smtplib.SMTP(host, port, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(username, password)
            refused = smtp.send_message(message)

            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)


# Limit repeated reset requests from one IP. / 限制同一 IP 重复申请重设链接。
def reset_request_allowed():
    """Limit this process to five reset requests per IP in fifteen minutes."""
    now = time.monotonic()
    address = request.remote_addr or "unknown"
    with _reset_request_lock:
        recent = [stamp for stamp in _reset_request_times.get(address, ())
                  if now - stamp < 900]
        if len(recent) >= 5:
            return False
        recent.append(now)
        _reset_request_times[address] = recent
        if len(_reset_request_times) > 1024:
            for key, stamps in list(_reset_request_times.items()):
                if stamps[-1] <= now - 900:
                    del _reset_request_times[key]
        return True


# Handle first requests and resends with the same checks. / 首次申请与再次发送共用检查流程。
@app.post("/forgot-password/resend", endpoint="forgot_resend")
@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    # Show a form with a CSRF token in the session. / 显示表单并在 session 保存 CSRF token。
    if request.method == "GET":
        session.pop("reset_request_email", None)
        if "forgot_csrf" not in session:
            session["forgot_csrf"] = secrets.token_urlsafe(32)
        return render_template("forgot_password.html", csrf_token=session["forgot_csrf"])

    csrf = request.form.get("csrf_token", "")
    # Accept each form token only once. / 每个表单 token 只接受一次。
    expected = session.pop("forgot_csrf", "")
    if not expected or not hmac.compare_digest(csrf, expected):
        session["forgot_csrf"] = secrets.token_urlsafe(32)
        return render_template(
            "forgot_password.html",
            csrf_token=session["forgot_csrf"],
            message="This form could not be verified. Open this page in Chrome or Edge, refresh, and try again.",
        ), 400
    try:
        # Check delivery settings before querying an account. / 查询账户前先检查邮件设置。
        base_url = reset_delivery_config()[0]
    except ValueError:
        return "Password reset is temporarily unavailable. Please try again.", 503

    # Reuse this session's email for a resend. / 再次发送时使用此 session 保存的邮箱。
    resend = request.endpoint == "forgot_resend"
    if resend and "reset_request_email" not in session:
        return redirect(url_for("forgot_password"), code=303)
    email = (session["reset_request_email"] if resend else
             request.form.get("email", "")).strip().lower()
    local, _, domain = email.partition("@")
    labels = domain.split(".")
    if (not 0 < len(email) <= 255 or not local
            or any(char.isspace() for char in local)
            or local.startswith(".") or local.endswith(".") or ".." in local
            or len(labels) < 2 or not re.fullmatch(r"[A-Za-z]{2,63}", labels[-1])
            or any(not label or label[0] == "-" or label[-1] == "-"
                   or not re.fullmatch(r"[A-Za-z0-9-]+", label)
                   for label in labels)):
        session["forgot_csrf"] = secrets.token_urlsafe(32)
        return render_template("forgot_password.html",
                               csrf_token=session["forgot_csrf"],
                               message="Enter a valid email address."), 400
    if not resend:
        session["reset_request_email"] = email
    # Show a retry message when the IP limit is reached. / 此 IP 达到上限时显示稍后再试。
    if not reset_request_allowed():
        if resend:
            flash("Too many reset requests. Please try again later.", "reset_resend_error")
            return redirect(url_for("forgot_sent"), code=303)
        session.pop("reset_request_email", None)
        session["forgot_csrf"] = secrets.token_urlsafe(32)
        return render_template(
            "forgot_password.html", csrf_token=session["forgot_csrf"],
            email=email, message="Too many reset requests. Please try again later.",
        ), 429

    connection = None
    cursor = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        # Keep this row locked while checking links. / 查询有效链接时暂时锁定此账户。
        cursor.execute(
            "SELECT student_id, password_hash FROM StudentAccount "
            "WHERE email = %s LIMIT 1 FOR UPDATE", (email,)
        )
        student = cursor.fetchone()
        # Ask for another email when no local password exists. / 没有本地密码账户时提示更换邮箱。
        if not student or not student[1]:
            connection.rollback()
            if resend:
                flash("Unable to resend the reset email. Please try again later.",
                      "reset_resend_error")
                return redirect(url_for("forgot_sent"), code=303)
            session.pop("reset_request_email", None)
            session["forgot_csrf"] = secrets.token_urlsafe(32)

            if not student:
                error_message = "No account found with this email address."
            else:
                error_message = (
                    "This account uses Google Sign-In. "
                    "Please sign in with Google."
                )

            return render_template(
                "forgot_password.html",
                csrf_token=session["forgot_csrf"],
                email=email,
                message=error_message,
            ), 400

        
        # Every allowed request gets a new token; older valid links remain usable.
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        cursor.execute(
            "INSERT INTO PasswordResetToken (student_id, token_hash, expires_at) "
            "VALUES (%s, %s, UTC_TIMESTAMP() + INTERVAL 30 MINUTE)",
            (student[0], token_hash)
        )
        reset_url = base_url + url_for("reset_password", token=token)
        try:
            send_reset_email(email, reset_url)
        except (OSError, smtplib.SMTPException, ValueError) as error:
            connection.rollback()
            app.logger.warning("Reset email sending failed: %s", type(error).__name__)
            if resend:
                flash("Unable to send the reset email. Please try again later.",
                      "reset_resend_error")
                return redirect(url_for("forgot_sent"), code=303)
            session.pop("reset_request_email", None)
            session["forgot_csrf"] = secrets.token_urlsafe(32)
            return render_template(
                "forgot_password.html", csrf_token=session["forgot_csrf"],
                email=email,
                message="Unable to send the reset email. Please try again later.",
            ), 503
        connection.commit()
        app.logger.info("Reset email accepted by SMTP server.")
    except (Error, ValueError) as error:
        if connection:
            try:
                connection.rollback()
            except Error:
                pass
        app.logger.warning("Reset request failed: %s (errno=%s)",
                           type(error).__name__, getattr(error, "errno", None))
        if resend:
            flash("Unable to resend the reset email. Please try again later.",
                  "reset_resend_error")
            return redirect(url_for("forgot_sent"), code=303)
        session.pop("reset_request_email", None)
        session["forgot_csrf"] = secrets.token_urlsafe(32)
        return render_template(
            "forgot_password.html", csrf_token=session["forgot_csrf"],
            email=email,
            message="Password reset is temporarily unavailable. Please try again later.",
        ), 503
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

    if resend:
        flash("sent", "reset_resend_success")
    return redirect(url_for("forgot_sent"), code=303)


# Show request status only in the submitting session. / 仅向提交请求的 session 显示状态页。
def forgot_status_page():
    if "reset_request_email" not in session:
        return redirect(url_for("forgot_password"), code=303)
    if "forgot_csrf" not in session:
        session["forgot_csrf"] = secrets.token_urlsafe(32)
    response = make_response(render_template(
        "forgot_status.html",
        email=session["reset_request_email"],
        confirmation=RESET_CONFIRMATION,
        csrf_token=session["forgot_csrf"]
    ))
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/forgot-password/sent")
def forgot_sent():
    return forgot_status_page()


@app.route("/forgot-password/resent")
def forgot_resent():
    return redirect(url_for("forgot_sent"), code=303)


# Keep reset tokens out of referrers and browser caches. / 避免重设 token 进入 referrer 或浏览器缓存。
def reset_page(token=None, message=None, status=200):
    response = make_response(render_template("reset_password.html",
                                             token=token, message=message), status)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


# Validate a reset link and save a new local password. / 验证重设链接并储存新的本地密码。
@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    invalid = "This reset link is invalid or expired."
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return reset_page(message=invalid, status=400)
    if request.method == "POST":
        # Check the new password before opening MySQL. / 连接 MySQL 前先检查新密码。
        password = request.form.get("new_password", "")
        confirmation = request.form.get("confirm_password", "")
        if not 8 <= len(password) <= 128 or not password.strip():
            return reset_page(token, "Password must be 8–128 characters.", 400)
        if password != confirmation:
            return reset_page(token, "Passwords do not match.", 400)

    connection = None
    cursor = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        sql = (
            "SELECT p.reset_token_id, p.student_id FROM PasswordResetToken p "
            "JOIN StudentAccount s ON s.student_id = p.student_id "
            "WHERE p.token_hash = %s AND p.used_at IS NULL "
            "AND p.expires_at > UTC_TIMESTAMP() AND s.password_hash IS NOT NULL "
            "LIMIT 1"
        )
        if request.method == "POST":
            sql += " FOR UPDATE"
        # Look up the hashed, unused and unexpired token. / 查询 hash 相符、未使用且未过期的 token。
        cursor.execute(sql, (hashlib.sha256(token.encode()).hexdigest(),))
        valid = cursor.fetchone()
        if not valid:
            return reset_page(message=invalid, status=400)
        if request.method == "GET":
            return reset_page(token=token)

        password_hash = generate_password_hash(password)
        # Save the new hash and consume reset tokens together. / 同一事务中储存新 hash 并用掉重设 token。
        cursor.execute(
            "UPDATE StudentAccount SET password_hash = %s "
            "WHERE student_id = %s AND password_hash IS NOT NULL",
            (password_hash, valid[1])
        )
        if cursor.rowcount != 1:
            raise ValueError("Account changed during reset")
        cursor.execute(
            "UPDATE PasswordResetToken SET used_at = UTC_TIMESTAMP() "
            "WHERE student_id = %s AND used_at IS NULL", (valid[1],)
        )
        if cursor.rowcount < 1:
            raise ValueError("Reset token changed during reset")
        connection.commit()
        # Require a new sign in after the password changes. / 修改密码后要求重新登录。
        session.clear()
        flash("Password reset successful. Please sign in.", "reset_success")
        return redirect(url_for("login"), code=303)
    except (Error, ValueError) as error:
        if connection:
            try:
                connection.rollback()
            except Error:
                pass
        app.logger.warning("Password reset failed: %s (errno=%s)",
                           type(error).__name__, getattr(error, "errno", None))
        return reset_page(message="Password reset is temporarily unavailable. Please try again.",
                          status=503)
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


# Show the signed-in student's Home page. / 显示已登录学生的 Home 页面。
@app.get("/home")
def student_home():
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
        app.logger.warning(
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


# Accept an authenticated upload for text extraction only. / 仅为已登录用户提取上传文件的文字。
@app.post("/upload")
def upload_document():
    if session.get("student_id") is None:
        return jsonify(message="Please sign in before uploading a document."), 401

    # Allow multipart overhead while enforcing the exact file limit below.
    # 允许少量表单开销，文件本身仍严格限制为 10 MB。
    request.max_content_length = MAX_FILE_BYTES + 64 * 1024
    request.max_form_memory_size = 64 * 1024
    request.max_form_parts = 3
    if request.content_length is not None and request.content_length > request.max_content_length:
        return jsonify(message="Choose a file no larger than 10 MB."), 413
    storage = None
    try:
        form = request.form
        storage = request.files.get("document")
        expected = session.get("upload_csrf", "")
        received = form.get("csrf_token", "")
        if not expected or not hmac.compare_digest(received, expected):
            return jsonify(message="This upload session expired. Refresh the page and try again."), 403

        style = form.get("citation_style", "")
        if style not in {"apa7", "ieee"}:
            return jsonify(message="Select APA 7th Edition or IEEE Style."), 400
        if storage is None:
            return jsonify(message="Select a DOCX or PDF file."), 400

        data = storage.stream.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            return jsonify(message="Choose a file no larger than 10 MB."), 413

        result = extract_document(data, storage.filename or "")
        response = jsonify(
            message="Text extracted successfully. Citation checking is coming later.",
            document_type=result.document_type,
            citation_style=style,
            character_count=len(result.text),
            page_count=result.page_count,
        )
        response.headers["Cache-Control"] = "no-store"
        return response
    except RequestEntityTooLarge:
        return jsonify(message="Choose a file no larger than 10 MB."), 413
    except BadRequest:
        return jsonify(message="The upload request is invalid. Please try again."), 400
    except ExtractionError as error:
        return jsonify(message=str(error)), 400
    except (OSError, ValueError) as error:
        app.logger.warning("Upload failed: %s", type(error).__name__)
        return jsonify(message="The document could not be read. Please try another file."), 400
    finally:
        if storage is not None:
            storage.close()


# End the current session through POST. / 通过 POST 结束当前 session。
@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))



