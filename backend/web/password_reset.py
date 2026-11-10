"""Handle reset emails, resends and password updates with token/session safeguards. / 处理重设邮件、重发和密码修改，并维持 token 与 Session 安全规则。"""

import hashlib
import hmac
import os
import re
import secrets
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage
from urllib.parse import urlsplit

from flask import current_app, flash, make_response, redirect, render_template, request, session, url_for
from mysql.connector import Error
from werkzeug.security import generate_password_hash

from backend.utils.email import is_valid_email


RESET_CONFIRMATION = (
    "Your reset email has been submitted for delivery. "
    "Please check your inbox and spam folder."
)
_reset_request_times = {}
_reset_request_lock = threading.Lock()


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


def send_reset_email(recipient, reset_url, reset_delivery_config):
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


def handle_forgot_password(get_connection, reset_delivery_config, send_reset_email, reset_request_allowed):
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
    if not is_valid_email(email):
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

        
        # Give each allowed request a new token while older valid links remain usable. / 每次获准申请都会生成新 token，旧的有效链接仍可使用。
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
            current_app.logger.warning("Reset email sending failed: %s", type(error).__name__)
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
        current_app.logger.info("Reset email accepted by SMTP server.")
    except (Error, ValueError) as error:
        if connection:
            try:
                connection.rollback()
            except Error:
                pass
        current_app.logger.warning("Reset request failed: %s (errno=%s)",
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


def forgot_sent():
    return forgot_status_page()


def forgot_resent():
    return redirect(url_for("forgot_sent"), code=303)


def reset_page(token=None, message=None, status=200):
    response = make_response(render_template("reset_password.html",
                                             token=token, message=message), status)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


def handle_reset_password(token, get_connection):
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
        current_app.logger.warning("Password reset failed: %s (errno=%s)",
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


