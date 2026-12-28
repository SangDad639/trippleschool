"""Offline stand-ins for MV Studio tests: a fake Triple School backend and a throw-away account/pack folder.

Nothing here talks to the real server, KIE or the customer's own files.
"""
import base64
import hashlib
import io
import json
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import cloud  # noqa: E402
import entitlement  # noqa: E402

PACK_FILES = ["PRO.md", "craft/beatmap.py", "craft/finalize.py", "craft/transcribe.py", "tools/shotmap.py",
              "tools/stems.py", "tools/sheet.py", "skills/mv-breakdown/SKILL.md", "requirements.txt"]


def make_token(email, lifetime_s=7 * 86400, serial=0):
    """A JWT-shaped token (unsigned): the app only reads its expiry, the fake server only its own table."""
    part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{part({'alg': 'none'})}.{part({'email': email, 'exp': int(time.time() + lifetime_s), 'n': serial})}.sig"


def pack_bytes(files=PACK_FILES, extra=None, top="pro/"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name in files:
            z.writestr(top + name, f"# content of {name}\n")
        for name, text in (extra or {}).items():
            z.writestr(top + name, text)
    return buffer.getvalue()


def write_pack(folder, files=PACK_FILES, finished=True):
    for name in files:
        path = Path(folder) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# content of {name}\n", encoding="utf-8")
    if finished:
        finish_install(folder)


def finish_install(folder=None):
    """What install.py leaves behind when it succeeded."""
    folder = cloud.PRO_DIR if folder is None else Path(folder)
    (folder / cloud.INSTALLED_MARK).write_text(cloud.read_version(folder / "VERSION") + "\n", encoding="utf-8")


class School:
    """/api/mvstudio/* as the app sees it. Change users/flags between requests to simulate the real world."""

    def __init__(self):
        self.users, self.tokens, self.files, self.feeds, self.hits = {}, {}, {}, {}, []
        self.down = False          # every request answers 503
        self.on_me = None          # runs while /auth/me is answering (account switches mid-check)
        self.serial = 0
        school = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, code, body, raw=False):
                data = body if raw else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                school.route(self, "GET")

            def do_POST(self):
                school.route(self, "POST")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.api = self.url + "/api/mvstudio"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def add_user(self, email, edition="free", enrollment=None, password="secret", lifetime_s=7 * 86400):
        self.users[email] = dict(password=password, edition=edition, enrollment=enrollment, device_changed=False,
                                 lifetime_s=lifetime_s)
        return self.issue(email, lifetime_s)

    def issue(self, email, lifetime_s=7 * 86400):
        self.serial += 1
        token = make_token(email, lifetime_s, self.serial)
        self.tokens[token] = email
        return token

    def publish(self, channel, latest, data):
        name = f"{channel}-{latest}.zip"
        self.files[name] = data
        self.feeds[channel] = {"latest": latest, "url": f"{self.url}/files/{name}", "size": len(data),
                               "sha256": hashlib.sha256(data).hexdigest()}

    def route(self, h, method):
        path = h.path
        length = int(h.headers.get("Content-Length") or 0)
        body = json.loads(h.rfile.read(length) or b"{}") if method == "POST" and length else {}
        self.hits.append((method, path))
        if self.down:
            return h.reply(503, {"error": "down"})
        if path.startswith("/files/"):
            return h.reply(200, self.files.get(path[7:], b""), raw=True)
        if path == "/api/mvstudio/auth/login":
            user = self.users.get(body.get("email", ""))
            if not user or user["password"] != body.get("password"):
                return h.reply(401, {"error": "bad login", "code": "INVALID_CREDENTIALS"})
            return h.reply(200, {"token": self.issue(body["email"]), "user": self.user(body["email"])})
        token = (h.headers.get("Authorization") or "").replace("Bearer ", "")
        email = self.tokens.get(token)
        if path == "/api/mvstudio/auth/logout":
            return h.reply(200, {"ok": True})
        if not email or self.users[email]["device_changed"]:
            return h.reply(401, {"error": "logged in elsewhere", "code": "DEVICE_CHANGED"})
        if path == "/api/mvstudio/auth/me":
            if self.on_me:
                self.on_me()
            return h.reply(200, {"user": self.user(email)})
        if path == "/api/mvstudio/auth/refresh":
            return h.reply(200, {"token": self.issue(email), "user": self.user(email)})
        if path == "/api/mvstudio/product":
            return h.reply(200, {"loggedIn": True, "owned": self.users[email]["edition"] == "full",
                                 "enrollment": self.users[email]["enrollment"]})
        if path.startswith("/api/mvstudio/version/"):
            channel = path.rsplit("/", 1)[1]
            if channel == "pro" and self.users[email]["edition"] != "full":
                return h.reply(403, {"error": "no", "code": "NOT_PURCHASED"})
            if channel not in self.feeds:
                return h.reply(404, {"error": "none", "code": "NO_RELEASE"})
            return h.reply(200, self.feeds[channel])
        return h.reply(404, {"error": "unknown"})

    def user(self, email):
        return {"id": 1, "email": email, "edition": self.users[email]["edition"]}

    def count(self, path_part):
        return sum(path_part in path for _, path in self.hits)


class Sandbox:
    """Point cloud/entitlement at a temporary folder and a fake school for one test."""

    def __init__(self, case, online=True):
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.account = self.root / ".account.json"
        self.pro = self.root / "pro"
        self.school = School()
        case.addCleanup(self.school.stop)
        api = self.school.api if online else "http://127.0.0.1:9/api/mvstudio"
        for target, name, value in (
                (cloud, "API", api), (cloud, "ACCOUNT_FILE", self.account), (cloud, "PRO_DIR", self.pro),
                (cloud, "PRO_VERSION_FILE", self.pro / "VERSION"), (cloud, "DEVICE_FILE", self.root / ".device_id"),
                (cloud, "APP_VERSION_FILE", self.root / "VERSION"), (cloud, "device_id", lambda: "test-device"),
                (entitlement, "RETRY_DELAY_S", 0)):
            patcher = patch.object(target, name, value)
            patcher.start()
            case.addCleanup(patcher.stop)
        entitlement.forget()
        case.addCleanup(entitlement.forget)

    def sign_in(self, email="buyer@example.com", edition="full", enrollment=None, pack=True, lifetime_s=7 * 86400):
        token = self.school.add_user(email, edition, enrollment, lifetime_s=lifetime_s)
        self.account.write_text(json.dumps({"token": token, "email": email, "edition": edition}), encoding="utf-8")
        if pack:
            write_pack(self.pro)
        return token


def entitled(case):
    """For tests about something else: pretend the account is entitled."""
    patcher = patch.object(entitlement, "require", lambda action="": {"state": "ready", "message": "", "email": ""})
    patcher.start()
    case.addCleanup(patcher.stop)
