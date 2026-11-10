"""Handle Google sign-in and ExternalIdentity account linking. / 处理 Google 登录与 ExternalIdentity 账号关联。"""

import hmac
import os
import re
import secrets
import time

from flask import current_app, redirect, render_template, request, session, url_for
from mysql.connector import Error, IntegrityError
from werkzeug.security import check_password_hash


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


def google_username_candidate(base, number):
    if number == 1:
        return base
    suffix = f"_{number}"
    return base[:50 - len(suffix)] + suffix


def google_sign_in(student_id, remember=False):
    session.clear()
    # Use the existing seven-day session for every successful Google sign-in. / 每次 Google 登录成功都使用现有的七天 session。
    session.permanent = True
    session["student_id"] = student_id
    return redirect(url_for("student_home"))


def google_pending():
    pending = session.get("pending_google")
    if not pending or time.time() - pending["created_at"] > PENDING_GOOGLE_SECONDS:
        session.pop("pending_google", None)
        return None
    return pending


def handle_google_login(oauth):
    session.clear()
    if request.args.get("remember") == "1":
        session["remember_google"] = True
    return oauth.google.authorize_redirect(
        os.environ["GOOGLE_REDIRECT_URI"]
    )


def handle_google_callback(oauth, get_connection):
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
        current_app.logger.warning("Google sign in failed: %s (errno=%s)",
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


def handle_google_link(get_connection):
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
        current_app.logger.warning("Google linking failed: %s (errno=%s)",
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


