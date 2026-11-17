"""Configure CiteGuard routes, sessions and upload endpoints. / 配置 CiteGuard 路由、Session 与上传入口。

Account flows live in backend.web. / 账号流程由 backend.web 处理。
The legacy upload response remains extraction-only. / 旧上传响应仍只提供文字提取结果。
"""

import os
import smtplib
import token
import hmac
import secrets
from datetime import timedelta

from click import Path
from flask import Flask, jsonify, redirect, request, session, url_for
from dotenv import load_dotenv
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge
from authlib.integrations.flask_client import OAuth
from mysql.connector import Error

from db import get_connection
from document_extraction import ExtractionError, MAX_FILE_BYTES, extract_document
from backend.document_processing import process_document
from backend.checking_pipeline import check_document
from backend.citation_style_validation import CitationStyleMismatch
from backend.report_store import AccountNotFound, save_report
from backend.parsing.enums import CitationStyle
from backend.utils.email import is_valid_email
from backend.web import accounts as account_routes
from backend.web import google_auth as google_routes
from backend.web import password_reset as password_routes
from backend.web.profile_assets import avatar_path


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


@app.route("/")
def home():
    """Route guests to sign-in and signed-in users to Home. / 将访客引向登录页，已登录用户引向 Home。"""
    return redirect(url_for("student_home" if session.get("student_id") is not None else "login"))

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


@app.get("/profile")
def student_profile():
    return account_routes.handle_profile(get_connection)


@app.post("/profile/username")
def update_profile_username():
    return account_routes.handle_update_username(get_connection)


@app.route("/profile/picture", methods=["GET", "POST"])
def profile_picture():
    return account_routes.handle_profile_picture(get_connection)


@app.context_processor
def profile_picture_context():
    """Share one account avatar across headers, falling back to the initial. / 所有页面共用账户头像；没有图片时显示首字母。"""

    student_id = session.get("student_id")
    picture = avatar_path(app.instance_path, student_id) if student_id is not None else None
    return {"profile_picture_url": url_for("profile_picture") if picture and picture.is_file() else None}


@app.get("/history")
def student_history():
    return account_routes.handle_history(get_connection)


@app.post("/history/<int:check_id>/delete")
def delete_history_record(check_id):
    return account_routes.handle_delete_history(get_connection, check_id)


@app.get("/report/<int:check_id>")
def saved_report(check_id):
    return account_routes.handle_saved_report(get_connection, check_id)


# Accept an authenticated upload for text extraction only. / 仅为已登录用户提取上传文件的文字。
class _UploadRejected(Exception):
    """Return shared upload errors to routes without exposing file content. / 将共用上传错误交回路由，不泄漏文件内容。"""

    def __init__(self, message, status):
        self.message = message
        self.status = status


def _read_validated_upload():
    """Read upload bytes once and share auth, CSRF and limits across routes. / 只读取一次上传内容；两个路由共用认证、CSRF 和限制。"""

    if session.get("student_id") is None:
        raise _UploadRejected("Please sign in before uploading a document.", 401)
    request.max_content_length = MAX_FILE_BYTES + 64 * 1024
    request.max_form_memory_size = 128 * 1024
    request.max_form_parts = 3
    if request.content_length is not None and request.content_length > request.max_content_length:
        raise _UploadRejected("Choose a file no larger than 10 MB.", 413)
    storage = None
    try:
        form = request.form
        storage = request.files.get("document")
        expected = session.get("upload_csrf", "")
        received = form.get("csrf_token", "")
        if not expected or not hmac.compare_digest(received, expected):
            raise _UploadRejected("This upload session expired. Refresh the page and try again.", 403)
        style = form.get("citation_style", "")
        if style not in {"apa7", "ieee"}:
            raise _UploadRejected("Select APA 7th Edition or IEEE Style.", 400)
        if storage is None:
            raise _UploadRejected("Select a DOCX or PDF file.", 400)
        data = storage.stream.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise _UploadRejected("Choose a file no larger than 10 MB.", 413)
        return data, storage.filename or "", style
    finally:
        if storage is not None:
            storage.close()


@app.post("/upload")
def upload_document():
    """Validate the protected upload and retain its extraction-only response. / 验证受保护的上传，并保持仅文字提取的响应契约。"""

    try:
        data, filename, style = _read_validated_upload()
        result = extract_document(data, filename)
        try:
            structured = process_document(
                data, filename,
                CitationStyle.APA7 if style == "apa7" else CitationStyle.IEEE,
                secrets.token_hex(16),
            )
            app.logger.info("Step 0-3 processing: extraction=%s region=%s entries=%d",
                            structured.extraction_status.value,
                            structured.reference_region.status.value,
                            len(structured.reference_entries))
        except Exception:
            # Preserve the legacy upload response if structured processing fails; log the failure. / 结构化处理失败时保留旧上传响应，并记录错误供排查。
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
    except _UploadRejected as error:
        return jsonify(message=error.message), error.status
    except RequestEntityTooLarge:
        return jsonify(message="Choose a file no larger than 10 MB."), 413
    except BadRequest:
        return jsonify(message="The upload request is invalid. Please try again."), 400
    except ExtractionError as error:
        return jsonify(message=str(error)), 400
    except (OSError, ValueError) as error:
        app.logger.warning("Upload failed: %s", type(error).__name__)
        return jsonify(message="The document could not be read. Please try another file."), 400


@app.post("/check")
def check_uploaded_document():
    """Run structured checking and try saving this user's report in the same request. / 执行结构化检查，并在同一请求内尝试保存当前用户报告。"""

    try:
        data, filename, style = _read_validated_upload()
        if not filename.lower().endswith((".docx", ".pdf")) or not data:
            return jsonify(message="Choose a non-empty DOCX or PDF file."), 400
        report = check_document(
            data, filename, CitationStyle.APA7 if style == "apa7" else CitationStyle.IEEE,
            secrets.token_hex(16), verify_crossref=True,
            contact_email=os.getenv("CROSSREF_CONTACT_EMAIL"))
        if report["document"]["processing_status"] == "FAILED":
            return jsonify(message="The document could not be read. Choose a valid DOCX or selectable-text PDF."), 400
        try:
            check_id = save_report(get_connection, session["student_id"], report)
        except AccountNotFound:
            session.clear()
            return jsonify(message="Your session expired. Please sign in again."), 401
        except (Error, OSError, ValueError, TypeError) as error:
            app.logger.warning("Report save failed: %s (errno=%s)",
                               type(error).__name__, getattr(error, "errno", None))
            response = jsonify(message="Checking complete, but saving the report could not be confirmed. "
                                      "Keep this page open to review it.", report=report, saved=False)
            response.headers["Cache-Control"] = "no-store"
            return response
        response = jsonify(message="Checking complete and report saved.", report=report,
                           saved=True, check_id=check_id)
        response.headers["Cache-Control"] = "no-store"
        return response
    except CitationStyleMismatch as error:
        return jsonify(message=str(error), error_code="CITATION_STYLE_MISMATCH",
                       detected_style=error.detected.value.lower()), 422
    except _UploadRejected as error:
        return jsonify(message=error.message), error.status
    except RequestEntityTooLarge:
        return jsonify(message="Choose a file no larger than 10 MB."), 413
    except BadRequest:
        return jsonify(message="The upload request is invalid. Please try again."), 400
    except (OSError, ValueError):
        app.logger.warning("Checking failed while reading the upload")
        return jsonify(message="The document could not be read. Please try another file."), 400
    except Exception:
        app.logger.exception("Checking failed")
        return jsonify(message="Checking could not be completed. Please try again."), 500


# End the current session through POST. / 通过 POST 结束当前 session。
@app.post("/logout")
def logout():
    return account_routes.handle_logout()



