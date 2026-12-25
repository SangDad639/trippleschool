"""Thaimart adapter for the shared MV Studio feedback widget and team inbox."""
import hashlib
from pathlib import Path

import httpx

from feedback_service import FeedbackService

APP = Path(__file__).resolve().parent
REMOTE = "https://be-production-0eef4.up.railway.app/api/mvstudio"


def service(server):
    with server.feedback_lock:
        if server.feedback is not None:
            return server.feedback

        def identity():
            public = server.account.public()
            return public.get("email", "") if public.get("loggedIn") else ""

        def remote(method, path, payload, scope):
            with server.account.lock:
                def same_account():
                    email = identity()
                    actual = hashlib.sha256(email.strip().casefold().encode()).hexdigest()
                    if not email or scope != actual:
                        raise ValueError("บัญชีเปลี่ยนไป กรุณาเปิดแชทอีกครั้ง")
                same_account()
                for attempt in range(2):
                    response = httpx.request(method, REMOTE + path, json=payload,
                                             headers={"Authorization": "Bearer " + server.account.token()},
                                             timeout=30, follow_redirects=False)
                    if response.status_code != 401 or attempt:
                        break
                    server.account.check()
                    same_account()
                try:
                    data = response.json()
                except ValueError:
                    raise ValueError("ทีมงานยังไม่พร้อมรับรายงาน ลองใหม่อีกครั้ง") from None
                if not response.is_success:
                    raise ValueError(data.get("error", "ส่งรายงานไม่สำเร็จ") if isinstance(data, dict) else "ส่งรายงานไม่สำเร็จ")
                return data

        server.feedback = FeedbackService(server.engine.root, name="Thaimart Affiliate Auto", slug="affiliate-link-post",
                                          version=(APP / "VERSION").read_text(encoding="utf8").strip(),
                                          identity=identity, remote=remote)
        return server.feedback


def get(handler, path):
    chat = service(handler.server)
    try:
        if path == "/api/feedback":
            return handler.reply(chat.state())
        if path == "/api/feedback/remote":
            return handler.reply(chat.remote_status())
        if path.startswith("/api/feedback/image/"):
            data = chat.image(chat.scope(), path.removeprefix("/api/feedback/image/"))
            handler.send_response(200)
            handler.send_header("Content-Type", "image/jpeg")
            handler.send_header("Content-Length", str(len(data)))
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("X-Content-Type-Options", "nosniff")
            handler.end_headers()
            handler.wfile.write(data)
            return
        if path.startswith("/library/uploads/"):
            from mimetypes import guess_type
            identifier=path.removeprefix("/library/uploads/")
            data=chat.image(chat.scope(),identifier)
            handler.send_response(200)
            handler.send_header("Content-Type",guess_type(identifier)[0] or "application/octet-stream")
            handler.send_header("Content-Length",str(len(data)))
            handler.send_header("Cache-Control","no-store")
            handler.send_header("X-Content-Type-Options","nosniff")
            handler.end_headers()
            handler.wfile.write(data)
            return
        return handler.reply({"error": "Not found"}, 404)
    except (ValueError, OSError, httpx.HTTPError):
        return handler.reply({"error": "อ่านแชทไม่ได้ กรุณาเข้าสู่ระบบและลองใหม่"}, 400)


def post(handler, path):
    import json
    try:
        size = int(handler.headers.get("Content-Length", "0"))
        limit = 6 * 1024 * 1024 if path == "/api/feedback/upload" else 32 * 1024
        if not 0 < size <= limit:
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
