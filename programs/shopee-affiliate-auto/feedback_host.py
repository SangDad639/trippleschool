"""Shopee Affiliate Auto adapter for the shared MV Studio feedback widget and team inbox (ported from Thaimart's
feedback_host.py). The chat, its history, claims and reports are feedback_service.py and feedback_original/, copied
unchanged by programs/desktop-feedback/sync.py.

The chat stays on this computer. A report leaves it only when the person presses ส่งให้ทีมงาน, with the signed-in
Triple School account. A development run (dev.py, simulate.py) has a stand-in account: the chat works and keeps its
history, and sending says that a real sign-in is needed.

Beside the shared routes, GET /api/feedback/issues lists the problems the program wrote down by itself
(issue_report.py) for assets/feedback-issues.js to offer inside the chat.
"""
import hashlib
import json
from mimetypes import guess_type
import os

import httpx

from feedback_service import FeedbackService
import issue_report

NAME = "Shopee Affiliate Auto"
SLUG = "shopee-affiliate-auto"
REMOTE = os.getenv("SHOPEE_AUTO_API", "https://be-production-0eef4.up.railway.app").rstrip("/") + "/api/mvstudio"
STAND_IN = "development"        # whose chat it is when nobody can sign in (one history per data folder)
UPLOADS = "/library/uploads/"
MAX_UPLOAD, MAX_BODY = 6 * 1024 * 1024, 32 * 1024

NEEDS_SIGN_IN = ("โหมดพัฒนาส่งให้ทีมงานไม่ได้ ต้องเปิดโปรแกรมจริงแล้วเข้าสู่ระบบ Triple School ก่อน "
                 "ข้อความยังเก็บไว้ในเครื่องนี้")
CHANGED = "บัญชีเปลี่ยนไป กรุณาเปิดแชทอีกครั้ง"
NOT_READY = "ทีมงานยังไม่พร้อมรับรายงาน ลองใหม่อีกครั้ง"
NOT_SENT = "ส่งรายงานไม่สำเร็จ"


def owns(path):
    return path == "/api/feedback" or path.startswith(("/api/feedback/", UPLOADS))


def identity(account):
    """Whose chat this is: the signed-in email, the stand-in of a development run, or "" for nobody."""
    public = account.public()
    if not public.get("loggedIn"):
        return ""
    return public.get("email", "") if hasattr(account, "token") else STAND_IN


def _remote(account):
    """Talk to the team inbox as the account whose chat it is, and as nobody else."""
    def same_account(scope):
        email = identity(account)
        if not email or scope != hashlib.sha256(email.strip().casefold().encode()).hexdigest():
            raise ValueError(CHANGED)

    def ask(method, path, payload):
        return httpx.request(method, REMOTE + path, json=payload, timeout=30, follow_redirects=False,
                             headers={"Authorization": "Bearer " + account.token()})

    def remote(method, path, payload, scope):
        if not hasattr(account, "token"):
            raise ValueError(NEEDS_SIGN_IN)
        with account.lock:
            same_account(scope)
            response = ask(method, path, payload)
            if response.status_code == 401:     # the token aged out: refresh it once, for the same person
                account.check()
                same_account(scope)
                response = ask(method, path, payload)
        try:
            data = response.json()
        except ValueError:
            raise ValueError(NOT_READY) from None
        if not response.is_success:
            raise ValueError(data.get("error", NOT_SENT) if isinstance(data, dict) else NOT_SENT)
        return data

    return remote


def service(server):
    with server.feedback_lock:
        if server.feedback is None:
            server.feedback = FeedbackService(server.engine.root, name=NAME, slug=SLUG, version=server.version,
                                              identity=lambda: identity(server.account), remote=_remote(server.account))
        return server.feedback


def _send_image(handler, chat, identifier):
    data = chat.image(chat.scope(), identifier)
    handler.send_response(200)
    handler.send_header("Content-Type", guess_type(identifier)[0] or "application/octet-stream")
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(data)


def get(handler, path):
    try:
        chat = service(handler.server)
        if path == "/api/feedback":
            return handler.reply(chat.state())
        if path == "/api/feedback/remote":
            return handler.reply(chat.remote_status())
        if path == "/api/feedback/issues":
            return handler.reply(dict(issue_report.public(handler.server, {}), scope=chat.scope()))
        for prefix in (UPLOADS, "/api/feedback/image/"):
            if path.startswith(prefix):
                return _send_image(handler, chat, path.removeprefix(prefix))
        return handler.reply({"error": "Not found"}, 404)
    except (ValueError, OSError, httpx.HTTPError):
        return handler.reply({"error": "อ่านแชทไม่ได้ กรุณาเข้าสู่ระบบและลองใหม่"}, 400)


def post(handler, path):
    try:
        size = int(handler.headers.get("Content-Length", "0"))
        if not 0 < size <= (MAX_UPLOAD if path == "/api/feedback/upload" else MAX_BODY):
            raise ValueError("ข้อมูลใหญ่เกินไป")
        body = json.loads(handler.rfile.read(size))
        if not isinstance(body, dict):
            raise ValueError("ข้อมูลไม่ถูกต้อง")
        chat = service(handler.server)
        actions = {"/api/feedback": chat.add_user, "/api/feedback/upload": chat.upload,
                   "/api/feedback/send": chat.send}
        if path not in actions:
            return handler.reply({"error": "Not found"}, 404)
        return handler.reply(actions[path](body))
    except ValueError as exc:
        return handler.reply({"error": str(exc)}, 400)
    except (OSError, httpx.HTTPError):
        return handler.reply({"error": "บันทึกหรือส่งรายงานไม่สำเร็จ กรุณาลองใหม่"}, 503)
