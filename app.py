"""Flask entry point for CiteGuard."""

import os
import smtplib
import token
import hmac
import secrets
from datetime import timedelta

from click import Path
from flask import Flask, jsonify, request, session
from dotenv import load_dotenv
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge
from authlib.integrations.flask_client import OAuth

from db import get_connection
from document_extraction import ExtractionError, MAX_FILE_BYTES, extract_document
from citeguard.document_processing import process_document
from citeguard.parsing.enums import CitationStyle
from citeguard.utils.email import is_valid_email
from citeguard.web import accounts as account_routes
from citeguard.web import google_auth as google_routes
from citeguard.web import password_reset as password_routes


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
    return account_routes.handle_register(get_connection)


@app.route("/login", methods=["GET", "POST"])
def login():
    return account_routes.handle_login(get_connection)

# Google sign-in settings and helpers. / Google 登录设置与辅助函数。
GOOGLE_ISSUERS = google_routes.GOOGLE_ISSUERS
GOOGLE_ISSUER = google_routes.GOOGLE_ISSUER
PENDING_GOOGLE_SECONDS = google_routes.PENDING_GOOGLE_SECONDS


def google_username(name, email):
    return google_routes.google_username(name, email)


# Add a suffix when a generated username is taken. / 生成的用户名重复时加入编号。
def google_username_candidate(base, number):
    return google_routes.google_username_candidate(base, number)


# Create the student session after Google authentication. / Google 验证成功后建立学生 session。
def google_sign_in(student_id, remember=False):
    return google_routes.google_sign_in(student_id, remember)


# Keep a Google account-link request for only ten minutes. / Google 账号关联请求只保留十分钟。
def google_pending():
    return google_routes.google_pending()


# Start Google sign in and pass along Stay Signed In. / 启动 Google 登录并传递保持登录选项。
@app.route("/auth/google")
def google_login():
    return google_routes.handle_google_login(oauth)


# Verify Google's response before using its account details. / 使用 Google 账户资料前先验证回调。
@app.route("/auth/google/callback")
def google_callback():
    return google_routes.handle_google_callback(oauth, get_connection)


# Link Google only after the existing local password is checked. / 验证现有本地密码后才关联 Google。
@app.route("/auth/google/link", methods=["GET", "POST"])
def google_link():
    return google_routes.handle_google_link(get_connection)


# Password reset settings and request limits. / 密码重设设置与请求次数限制。
RESET_CONFIRMATION = password_routes.RESET_CONFIRMATION
_reset_request_times = password_routes._reset_request_times
_reset_request_lock = password_routes._reset_request_lock


# Check the site address and mail settings before creating a link. / 建立重设链接前检查网站地址及邮件设置。
def reset_delivery_config():
    return password_routes.reset_delivery_config()


# Send the reset link through the configured mail server. / 通过已配置的邮件服务器发送重设链接。
def send_reset_email(recipient, reset_url):
    return password_routes.send_reset_email(recipient, reset_url, reset_delivery_config)


# Limit repeated reset requests from one IP. / 限制同一 IP 重复申请重设链接。
def reset_request_allowed():
    return password_routes.reset_request_allowed()


# Handle first requests and resends with the same checks. / 首次申请与再次发送共用检查流程。
@app.post("/forgot-password/resend", endpoint="forgot_resend")
@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    return password_routes.handle_forgot_password(
        get_connection, reset_delivery_config, send_reset_email, reset_request_allowed)


# Show request status only in the submitting session. / 仅向提交请求的 session 显示状态页。
def forgot_status_page():
    return password_routes.forgot_status_page()


@app.route("/forgot-password/sent")
def forgot_sent():
    return password_routes.forgot_sent()


@app.route("/forgot-password/resent")
def forgot_resent():
    return password_routes.forgot_resent()


# Keep reset tokens out of referrers and browser caches. / 避免重设 token 进入 referrer 或浏览器缓存。
def reset_page(token=None, message=None, status=200):
    return password_routes.reset_page(token, message, status)


# Validate a reset link and save a new local password. / 验证重设链接并储存新的本地密码。
@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    return password_routes.handle_reset_password(token, get_connection)


# Show the signed-in student's Home page. / 显示已登录学生的 Home 页面。
@app.get("/home")
def student_home():
    return account_routes.handle_home(get_connection)


# Accept an authenticated upload for text extraction only. / 仅为已登录用户提取上传文件的文字。
@app.post("/upload")
def upload_document():
    if session.get("student_id") is None:
        return jsonify(message="Please sign in before uploading a document."), 401

    # Allow multipart overhead while enforcing the exact file limit below.
    # 允许少量表单开销，文件本身仍严格限制为 10 MB。
    request.max_content_length = MAX_FILE_BYTES + 64 * 1024
    # Werkzeug buffers 64 KiB chunks plus incomplete multipart boundaries.
    request.max_form_memory_size = 128 * 1024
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
        try:
            structured = process_document(
                data, storage.filename or "",
                CitationStyle.APA7 if style == "apa7" else CitationStyle.IEEE,
                secrets.token_hex(16),
            )
            app.logger.info("Step 0-3 processing: extraction=%s region=%s entries=%d",
                            structured.extraction_status.value,
                            structured.reference_region.status.value,
                            len(structured.reference_entries))
        except Exception:
            # Legacy text extraction remains available if the review-only pipeline fails.
            app.logger.exception("Step 0-3 processing failed after text extraction")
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
    return account_routes.handle_logout()



