"""Local HTTP service and background scheduler."""
import argparse
import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import secrets
import socket
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
from urllib.parse import parse_qs, urlencode, urlsplit

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP / ".deps"))

import account_checks  # noqa: E402
import capabilities  # noqa: E402
import features  # noqa: E402
import feedback_host  # noqa: E402
import netcheck  # noqa: E402
import page_key  # noqa: E402
import updater  # noqa: E402
from desktop_auth import CHECK_SECONDS, DesktopAccount  # noqa: E402
from engine import Engine  # noqa: E402
from phones.discovery import Scanner  # noqa: E402
from phones.service import BusyScreen, PhoneError, PhoneService  # noqa: E402
from providers import Provider  # noqa: E402
from storage import FolderInUse, read  # noqa: E402

NAME = "Shopee Affiliate Auto"
PORT = 8875
PAGES = {"/", "/index.html", "/app.js", "/style.css", "/shopee.css"}
PRIVATE = ("/api/", "/media/", feedback_host.UPLOADS)      # answered only to a page the program opened (page_key.py)
# Nothing on the page may load code or send data anywhere but here. Inline handlers stay allowed for the shared chat
# kit (assets/feedback.html), so every text put into the page must still be escaped. Pictures come from Shopee.
PAGE_POLICY = ("default-src 'self'; script-src 'self'; script-src-attr 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
               "img-src 'self' data: blob: https:; media-src 'self' blob:; object-src 'none'; base-uri 'none'; "
               "form-action 'self'; frame-ancestors 'none'")
NEEDS_WORKERS = {"run", "test", "resume", "retryLeg", "connect", "reloadPages", "legNoPost",
                 "retryTask", "clipCreative", "clipRender", "clipFromProduct", "queueNow"}
RECHECK = {"run", "test", "resume", "retryLeg", "legNoPost", "queueAdd", "queueIntent", "queueResume", "clipQueue",
           "queueNow", "retryTask"}
_ID = re.compile(r"[a-f0-9]{32}")
MAX_BODY = 250000
SKIP_AT_MOST = 8 * 1024 * 1024      # bytes of a refused request that are read away
VERSION_MARK = "{{VERSION}}"      # index.html: the running version, in the header and after ?v=
UPDATE_FIRST_CHECK = 60           # seconds after opening
UPDATE_CHECK_EVERY = 6 * 3600
UPDATE_BUSY = "รอขั้นตอนที่กำลังทำอยู่ให้จบก่อน แล้วกดอัปเดตอีกครั้ง"
REOPENED = "SHOPEE_AUTO_REOPEN"   # set by updater.py: the page is already open and reloads by itself


class PortInUse(OSError):
    """Another program, or a copy with other data, already answers on this port."""


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False     # on Windows the default would let a second copy share the port
    request_queue_size = 64         # default 5: Windows refuses the rest while busy, and the page never finishes loading

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.login_status = {}
        self.shown_captchas = set()
        self.shopee_followups = set()
        self.login_cancel = {}
        self.ui_only = False
        self.page_key = ""              # build_server sets it; see page_key.py
        self.version = updater.current_version()
        self.feedback = None            # feedback_host.py opens it at the first question
        self.feedback_lock = threading.Lock()
        self.update_info = None         # a newer release from Triple School, see updater.py
        self.update_lock = threading.Lock()
        self.start_args = sys.argv[1:]  # the restarted copy opens the same way

    def handle_error(self, request, client_address):
        """A page that was closed or reloaded before its answer came is no problem; anything else is shown."""
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(request, client_address)

    def check_update(self):
        """Ask Triple School for a newer release. A development checkout never asks."""
        if not updater.updates_enabled():
            return None
        info = updater.check(self.account.token(), self.account.device, self.version)
        self.update_info = info if info and updater.is_newer(info["latest"], self.version) else None
        return self.update_info

    def update_busy(self):
        """Something a restart would cut off: a step, an account check, a keyboard install on a phone."""
        installs = list(getattr(self.phones, "installs", {}).values())
        with self.engine.lock:
            return bool(self.engine.busy or self.login_status or any(i.get("running") for i in installs))

    def update_status(self, result=None):
        info = self.update_info or {}
        return dict(current=self.version, latest=info.get("latest"), notes=str(info.get("notes") or "")[:2000],
                    busy=self.update_busy(), enabled=updater.updates_enabled(), result=result)

    def install_update(self):
        """Download and stage the release while still running, then hand over to updater.py and close."""
        info = self.update_info
        if not updater.updates_enabled() or not info:
            raise updater.UpdateError("ไม่มีรุ่นใหม่ให้อัปเดต")
        if self.update_busy():
            raise updater.UpdateError(UPDATE_BUSY)
        updater.prepare(info)
        with self.engine.lock:
            if self.update_busy():
                raise updater.UpdateError(UPDATE_BUSY)
            self.engine.paused = True       # no new step starts from here on
        try:
            updater.hand_over(info["latest"], self.start_args)
        except OSError:
            self.engine.paused = False
            raise updater.UpdateError("เปิดตัวอัปเดตไม่ได้") from None
        return info["latest"]


class Handler(SimpleHTTPRequestHandler):
    page_file = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(APP), **kwargs)

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", PAGE_POLICY)
        if self.page_file:      # an update must not run with the page files of the version before it
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def reply(self, value, status=200):
        raw = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def valid_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def known_page(self):
        return page_key.known(self.headers, self.server.page_key, self.server.server_port)

    def open_from_icon(self):
        return self.refuse({"error": page_key.WHERE_TO_OPEN, "code": "PAGE_KEY"}, 401)

    def account_required(self):
        self.reply({"error": f"เข้าสู่ระบบและตรวจสิทธิ์ {NAME} ก่อนใช้งาน", "code": "ACCOUNT_REQUIRED"}, 401)

    def do_HEAD(self):
        self.send_error(405)

    def do_GET(self):
        if not self.valid_host():
            return self.reply({"error": "Host denied"}, 403)
        url = urlsplit(self.path)
        path = url.path
        if path.startswith(PRIVATE) and not self.known_page():
            return self.open_from_icon()
        if path == "/api/account":
            return self.reply(dict(self.server.account.public(), token=self.server.token,
                                   feedbackAs=feedback_host.identity(self.server.account)))
        if feedback_host.owns(path):        # answers people without access too: they may need help the most
            return feedback_host.get(self, path)
        if path == "/oauth/google/callback":
            return self.google_callback(parse_qs(url.query))
        if path.startswith(("/api/", "/media/")) and not self.server.account.allowed():
            return self.account_required()
        if path == "/api/state":
            return self.send_state()
        if path == "/api/catalog":
            return self.reply(self.server.engine.provider.catalog())
        if path == "/api/update":
            return self.reply(self.server.update_status(updater.read_result()))
        if path == "/api/product-preview":
            return self.product_preview(parse_qs(url.query).get("row", [""])[0])
        if path == "/api/phone-screen":
            return self.phone_screen(parse_qs(url.query).get("id", [""])[0])
        if path in self.server.features["gets"]:
            return self.server.features["gets"][path](self, parse_qs(url.query))
        if path.startswith("/media/"):
            return self.media(path)
        if path not in PAGES and not re.fullmatch(r"/assets/[A-Za-z0-9_.-]+", path):
            return self.reply({"error": "Not found"}, 404)
        self.page_file = True
        if path in {"/", "/index.html"}:
            return self.welcome(parse_qs(url.query))
        return super().do_GET()

    def welcome(self, query):
        """The address the program itself opens carries the key: keep it in a cookie, out of the address bar."""
        given = query.get("k", [""])[0]
        if not given:
            return self.index()
        self.send_response(302)
        self.send_header("Location", "/?" + urlencode({"v": self.server.version}))
        self.send_header("Content-Length", "0")
        self.send_header("Referrer-Policy", "no-referrer")
        if self.server.page_key and page_key.same(given, self.server.page_key):
            self.send_header("Set-Cookie", page_key.cookie(self.server.page_key, self.server.server_port))
        self.end_headers()

    def index(self):
        """The page, with this version written in: after an update every address in it is new."""
        raw = (APP / "index.html").read_text(encoding="utf-8").replace(VERSION_MARK, self.server.version).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def google_callback(self, query):
        try:
            self.server.account.finish_google(query)
            message, status = f"เข้าสู่ระบบแล้ว กลับไปที่ {NAME} ได้เลย", 200
        except (ValueError, OSError):
            message, status = f"เข้าสู่ระบบไม่สำเร็จ กรุณากลับไปลองอีกครั้งใน {NAME}", 400
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(message.encode())

    def send_state(self):
        engine = self.server.engine
        with engine.lock:
            state = engine.snapshot()
            state["version"] = self.server.version
            state["runtimeMode"] = "settings" if self.server.ui_only else "running"
            state["fault"] = engine.fault
            state["offline"] = engine.offline and engine.offline["since"]
            state["channel"] = capabilities.channel()
            for account in state["accounts"]:
                account["progress"] = self.server.login_status.get(account["id"])
            state["mode"] = getattr(engine.provider, "MODE", "production")
            state["capabilities"] = engine.capabilities() or capabilities.simulation()
            import shopee_limits
            shopee_limits.describe(engine.provider, state)
            import product_reserve
            product_reserve.describe(engine, state)
            state["phones"] = self.server.phones.public(state)
            state.update(features.public(self.server, state))
        for account in state["accounts"]:
            if account.get("serial"):
                account["serial"] = True        # the page only asks whether a phone was chosen
        return self.reply(dict(state=state, token=self.server.token))

    def phone_screen(self, ident):
        """A still of the phone's screen, taken only while someone is looking at it."""
        engine = self.server.engine
        refused = capabilities.reason(engine.capabilities(), "phoneView")
        if refused:
            return self.reply({"error": refused, "code": "NOT_AVAILABLE"}, 409)
        try:
            raw = self.server.phones.screen(ident, engine.snapshot())
        except BusyScreen as exc:
            return self.reply({"error": str(exc)}, 429)
        except (PhoneError, OSError) as exc:
            return self.reply({"error": str(exc)}, 409)
        except Exception as exc:        # adb failed: say why instead of a broken picture
            return self.reply({"error": "ดึงภาพหน้าจอไม่สำเร็จ · " + str(exc)[:200]}, 502)
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def product_preview(self, row_id):
        state = self.server.engine.snapshot()
        if not any(r["id"] == row_id for r in state["rows"]):
            return self.reply({"error": "ไม่พบชุดนี้"}, 404)
        for task in reversed(state["tasks"]):
            if task["row"] != row_id or not _ID.fullmatch(task["id"]):
                continue
            file = self.server.engine.root / "tasks" / task["id"] / "product-preview.json"
            try:
                if file.stat().st_size <= 2 * 1024 * 1024:
                    return self.reply(read(file))
            except (OSError, ValueError):
                continue
        return self.reply({"items": [], "updatedAt": None, "message": "ผลคัดสินค้าจะปรากฏเมื่อระบบค้นหาครั้งแรก"})

    def media(self, path):
        match = re.fullmatch(r"/media/([a-f0-9]{32})/image\.png", path)
        file = match and self.server.engine.root / "tasks" / match[1] / "image.png"
        if not file or not file.is_file():
            return self.reply({"error": "Not found"}, 404)
        raw = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if not self.valid_host() or self.headers.get("X-App-Token") != self.server.token:
            return self.refuse({"error": "Request denied"}, 403)
        if not self.known_page():
            return self.open_from_icon()
        path = urlsplit(self.path).path
        if feedback_host.owns(path):
            return feedback_host.post(self, path)
        if path in {"/api/update/check", "/api/update/apply"}:
            return self.update_command(path)
        account_action = re.fullmatch(r"/api/account/(login|recheck|google|logout)", path)
        stream = self.server.features["streams"].get(path)
        if not account_action and not stream and path != "/api/action":
            return self.refuse({"error": "Not found"}, 404)
        if not account_action and not self.server.account.allowed():
            self.skip_body()
            return self.account_required()
        if stream:
            try:
                return stream(self)
            except (ValueError, KeyError, TypeError) as exc:
                return self.reply({"error": str(exc)}, 400)
        try:
            payload = self.read_payload()
            if account_action:
                return self.account_command(account_action[1], payload)
            return self.run_action(payload)
        except (ValueError, KeyError, TypeError) as exc:
            return self.reply({"error": str(exc)}, 400)

    def refuse(self, value, status):
        self.skip_body()
        return self.reply(value, status)

    def skip_body(self):
        """Read and forget what came with a request that is refused. Closing with it unread makes Windows cut the
        connection, and the page would say "no connection" instead of the reason."""
        size = self.headers.get("Content-Length", "0")
        left = min(int(size), SKIP_AT_MOST) if size.isdigit() else 0
        waiting = self.connection.gettimeout()
        self.connection.settimeout(2)
        try:
            while left > 0:
                chunk = self.rfile.read1(min(left, 65536))
                if not chunk:
                    break
                left -= len(chunk)
        except OSError:
            pass                # it stopped sending: the answer goes out as it is
        finally:
            self.connection.settimeout(waiting)

    def read_payload(self):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size < MAX_BODY:
            raise ValueError("ข้อมูลใหญ่เกินไป")
        payload = json.loads(self.rfile.read(size))
        if not isinstance(payload, dict):
            raise ValueError("ข้อมูลไม่ถูกต้อง")
        return payload

    def update_command(self, path):
        server = self.server
        try:
            self.read_payload()
        except ValueError as exc:
            return self.reply({"error": str(exc)}, 400)
        if not server.account.allowed():
            return self.account_required()
        if not server.update_lock.acquire(blocking=False):
            return self.reply({"error": "กำลังอัปเดตอยู่ รอสักครู่"}, 409)
        handed = False
        try:
            if path == "/api/update/check":
                server.check_update()
                return self.reply(server.update_status())
            version = server.install_update()
            handed = True
        except updater.UpdateError as exc:
            return self.reply({"error": str(exc)}, 409)
        except (ValueError, OSError) as exc:        # not signed in / disk
            return self.reply({"error": str(exc) or "อัปเดตไม่สำเร็จ"}, 502)
        finally:
            if not handed:
                server.update_lock.release()
        # Close even when the page has gone meanwhile (reloaded, timed out): updater.py is waiting.
        threading.Timer(0.5, server.shutdown).start()
        try:
            self.reply({"ok": True, "version": version})
        except OSError:
            pass

    def account_command(self, name, payload):
        try:
            return self.reply(self.server.account.action(name, payload))
        except OSError:
            return self.reply({"error": "บันทึกข้อมูลบัญชีไม่ได้"}, 500)

    def run_action(self, payload):
        name = payload["action"]
        if self.server.ui_only and name in NEEDS_WORKERS:
            raise ValueError("ขณะนี้เปิดเฉพาะหน้าตั้งค่า คิวงานยังไม่เริ่มทำงาน")
        if name in RECHECK and not self.server.account.check()["allowed"]:
            return self.account_required()
        engine = self.server.engine
        snapshot, caps = engine.snapshot(), engine.capabilities()
        refused = capabilities.refusal(caps, payload, snapshot, getattr(engine.provider, "connect_refusal", None))
        feature_refusal = self.server.features["refusals"].get(name)
        if not refused and feature_refusal and caps is not None:
            refused = feature_refusal(caps, payload, snapshot)
        if refused:
            return self.reply({"error": refused, "code": "NOT_AVAILABLE"}, 409)
        if name in {"phoneScan", "phoneBind", "phoneAlias", "phoneKeyboardInstall"}:
            return self.phone_action(name, payload)
        if name in self.server.features["actions"]:
            return self.reply(self.server.features["actions"][name](self.server, payload))
        if name == "syncCatalog":
            return self.reply(self.server.engine.provider.sync_catalog())
        if name == "deleteAccount":
            return self.delete_account(payload)
        if name in {"connect", "reloadPages"}:
            return self.connect(payload)
        return self.reply(self.server.engine.action(payload))

    def phone_action(self, name, payload):
        phones = self.server.phones
        try:
            if name == "phoneScan":
                return self.reply(phones.request_scan())
            if name == "phoneBind":
                return self.reply(phones.bind(payload.get("device"), payload.get("name"), payload.get("account") or ""))
            if name == "phoneKeyboardInstall":
                return self.reply(phones.install_keyboard(payload.get("id")))
            return self.reply(phones.rename(payload.get("id"), payload.get("name")))
        except PhoneError as exc:
            return self.reply({"error": str(exc)}, 400)

    def delete_account(self, payload):
        key = payload.get("id")
        with self.server.engine.lock:
            if key in self.server.engine.busy and key not in self.server.login_cancel:
                raise ValueError("บัญชีนี้กำลังทำงาน กรุณารอขั้นตอนปัจจุบันจบ")
            result = self.server.engine.action(payload)
            cancellation = self.server.login_cancel.get(key)
            if cancellation:
                cancellation.set()
            self.server.login_status.pop(key, None)
        return self.reply(result)

    def connect(self, payload):
        import shopee_limits
        server = self.server
        engine = server.engine
        account = next((a for a in engine.snapshot()["accounts"] if a["id"] == payload.get("id")), None)
        if not account:
            raise ValueError("ไม่พบบัญชี")
        if payload["action"] == "reloadPages" and account["service"] != "fb":
            raise ValueError("เลือกบัญชี Facebook ที่ต้องการโหลดเพจ")
        if payload["action"] == "connect" and payload.get("verifyNow") is True:
            with engine.lock:
                state = engine.get("state")
                live = next((a for a in state["accounts"] if a["id"] == account["id"]), None)
                if not live or live["service"] != "sp" or server.ui_only or engine.paused:
                    raise ValueError("เปิดยืนยันบัญชีนี้ไม่ได้")
                shopee_limits.release_for_verification(engine.provider, live, state, payload.get("until"))
                open_connection(server, live, verification=True)
            return self.reply({"ok": True})
        blocked = shopee_limits.blocker(engine.provider, account)
        if blocked:
            raise ValueError(blocked)
        open_connection(server, account)
        return self.reply({"ok": True})


def open_connection(server, account, *, verification=False):
    """Use the same interactive sign-in, ownership check and cancellation path as the account card."""
    import shopee_limits
    engine, key = server.engine, account["id"]
    cancellation = threading.Event()
    screens = set()
    with engine.lock:
        if key in engine.busy:
            raise ValueError("บัญชีนี้กำลังทำงาน กรุณารอขั้นตอนปัจจุบันจบ")
        log_check = account["service"] == "sp" and (
            verification or engine.get("state")["holds"].get(key) in ("captcha", "login"))
        server.login_cancel[key] = cancellation
        server.login_status[key] = "verification" if verification else "opening"
        engine.busy.add(key)

    def progress(status):
        with engine.lock:
            if not cancellation.is_set():
                if status in ("challenge", "loginRequired"):
                    screens.add(status)
                elif verification:
                    status = "verification"
                server.login_status[key] = status

    def work():
        try:
            engine.provider.connect(account, progress, cancellation)
        finally:
            with engine.lock:
                server.login_status.pop(key, None)
                server.login_cancel.pop(key, None)
                engine.busy.discard(key)
                engine.wake.set()
                if account["service"] == "sp" and not engine.closed.is_set():
                    state = engine.get("state")
                    paused = bool(shopee_limits.blocker(engine.provider, account, state=state))
                    if state["holds"].get(key) in ("captcha", "login"):
                        server.shown_captchas.add(key)
                        # A timed refusal can interrupt an otherwise valid session check.
                        # Allow one follow-up after the timer, never shorten or clear it here.
                        if paused and not cancellation.is_set() and key not in server.shopee_followups:
                            server.shopee_followups.add(key)
                            server.shown_captchas.discard(key)
                    else:
                        server.shown_captchas.discard(key)
                        server.shopee_followups.discard(key)
                    if log_check and not cancellation.is_set():
                        shopee_limits.log_check(engine, state, key, screens, paused)

    threading.Thread(target=work, daemon=True).start()


def prompt_shopee(server, state):
    """Reopen an existing session for pending work. Never enter credentials or approve a challenge."""
    import shopee_api
    import shopee_limits
    engine = server.engine
    held = {k for k, v in state["holds"].items() if v in ("captcha", "login")}
    server.shown_captchas.intersection_update(held)
    server.shopee_followups.intersection_update(held)
    if not held:
        return
    preferred = {r.get("sp") for r in state["rows"] if r["active"] or r.get("primeReserve")}
    preferred.update(t["config"].get("sp") for t in state["tasks"]
                     if t.get("go") and not t.get("paused") and t["stage"] == "search")
    pending = {k for k in held if state["holds"][k] == "captcha"}
    for a in state["accounts"]:
        key = a["id"]
        # A list request can ask for a login while Chrome still has the original
        # account. Never adopt an unknown, switched, or explicitly signed-out account.
        if (a["service"] == "sp" and key in held and key in preferred
                and not a.get("sharedProfile") and a.get("checkedAt") and a.get("email")
                and (a.get("owner") or a["email"]) == a["email"]
                and (a.get("connected") or shopee_api.listing_only_failure(a))):
            pending.add(key)
    if (not pending or server.ui_only or engine.closed.is_set() or engine.paused
            or getattr(engine.provider, "MODE", "simulation") == "simulation"
            or not capabilities.allowed(engine.capabilities(), "connectSp")):
        return
    for account in sorted(state["accounts"], key=lambda a: a["id"] not in preferred):
        key = account["id"]
        if (account["service"] != "sp" or account.get("standIn") or key not in pending
                or key in server.shown_captchas or key in engine.busy or key in server.login_status
                or shopee_limits.blocker(engine.provider, account, state=state)):
            continue
        keys = shopee_limits._keys(account, state)
        if any(k in server.login_status or k in engine.busy for k in keys):
            continue
        # Only one automatic verification window per owner, keeping other profiles on hold.
        server.shown_captchas.update(pending.intersection(keys))
        open_connection(server, account, verification=True)


def build_server(port, data, account_factory=DesktopAccount, provider_factory=Provider, scanner_factory=Scanner,
                 key_maker=lambda data: ""):
    engine = Engine(data)       # claims the data folder first, so a second copy stops here
    key = key_maker(data)       # before the port answers: a second copy that finds the port reads the new key
    try:
        server = Server(("127.0.0.1", port), Handler)
    except OSError as exc:
        engine.close()
        raise PortInUse(*exc.args) from None
    server.page_key = key
    if key:
        page_key.keep_port(data, server.server_port)
    server.token = secrets.token_urlsafe(32)
    server.account = account_factory(data, server.server_port)
    engine.allowed = server.account.allowed
    engine.provider = provider_factory(engine)
    if getattr(engine.provider, "center", None) is not None:      # คลัง Template กลาง ใช้บัญชีที่ล็อกอินอยู่
        import template_center
        engine.provider.center.credentials = template_center.credentials(server.account)
    if getattr(engine.provider, "MODE", "production") != "simulation":
        capabilities.retire_unverified(engine)
    server.engine = engine
    server.phones = PhoneService(engine, scanner_factory())
    engine.phones = server.phones          # phone legs wait on the live scan, not on a saved flag
    server.features = features.load()
    return server


def page_url(port, key=""):
    """The version makes a new address after each update, so the browser cannot reuse the old page."""
    return f"http://127.0.0.1:{port}/?v={updater.current_version()}" + (f"&k={key}" if key else "")


def say(text):
    """stderr: Thai text there cannot crash on a redirected non-Thai code page."""
    print(text, file=sys.stderr, flush=True)


def show_running(port, open_browser, key=""):
    """A second double-click: bring up the copy that is already running."""
    url = f"http://127.0.0.1:{port}/"
    try:
        socket.create_connection(("127.0.0.1", port), timeout=3).close()
    except OSError:     # that copy is still finishing a step after closing, or uses another port
        raise SystemExit(f"มีโปรแกรมใช้ข้อมูลชุดนี้อยู่ แต่ไม่ได้เปิดหน้าที่ {url} "
                         "อาจกำลังจบขั้นตอนที่ค้าง รอสักครู่แล้วเปิดใหม่") from None
    if open_browser:
        webbrowser.open(page_url(port, key))
    say(f"{NAME} เปิดอยู่แล้ว {url}")


class _Stay(urllib.request.HTTPRedirectHandler):
    """The answer to our own key is a redirect: read it instead of following it."""
    def redirect_request(self, *args):
        return None


def takes_key(port, key):
    """Is it this copy that answers on the port? Only the copy that made the key gives a cookie for it."""
    ask = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay)
    try:
        with ask.open(page_url(port, key), timeout=3) as answer:
            return bool(answer.headers.get("Set-Cookie"))
    except urllib.error.HTTPError as answer:
        with answer:
            return bool(answer.headers.get("Set-Cookie"))
    except OSError:
        return False


def print_link(data):
    """For an AI that shows the page in its own window (AGENTS.md). Starts nothing and opens nothing."""
    key, port = page_key.read(data), page_key.port_of(data, PORT)
    if not key or not takes_key(port, key):
        raise SystemExit(f"{NAME} ในโฟลเดอร์นี้ยังไม่ได้เปิด หรือกำลังติดตั้งอยู่ เปิดโปรแกรมก่อนแล้วลองอีกครั้ง")
    print(page_url(port, key), flush=True)


def claim(port, data, **factories):
    """build_server, but a port in use ends with a sentence a person can act on instead of a traceback."""
    try:
        return build_server(port, data, **factories)
    except PortInUse:
        raise SystemExit(f"เปิดไม่ได้ พอร์ต {port} มีโปรแกรมอื่นใช้อยู่ ถ้า {NAME} "
                         "เปิดค้างไว้ในอีกหน้าต่าง ให้ปิดหน้าต่างเดิมแล้วเปิดใหม่") from None


def check_accounts(server):
    """Look at the saved sign-ins once per launch, in the background. Pretend accounts have nothing to check."""
    look = getattr(account_checks, "check_at_launch", None)
    if look and getattr(server.engine.provider, "MODE", "production") != "simulation":
        threading.Thread(target=look, args=(server,), daemon=True).start()


def watch_updates(server):
    """Know about a newer release without being asked, so the button can say so."""
    closed = server.engine.closed
    if closed.wait(UPDATE_FIRST_CHECK):
        return
    while not closed.is_set():
        if server.account.allowed():
            try:
                server.check_update()
            except (updater.UpdateError, ValueError, OSError):
                pass        # offline: the button asks again
        closed.wait(UPDATE_CHECK_EVERY)


def start_workers(server):
    """Keep the login fresh, and start the queue once the account is verified."""
    engine, account = server.engine, server.account

    def refresh_account():
        while not engine.closed.is_set():
            account.check()
            engine.closed.wait(CHECK_SECONDS)

    def queue():
        while not engine.closed.is_set():
            account.changed.clear()
            if account.allowed():
                check_accounts(server)
                return engine.loop()
            account.changed.wait(30)

    threading.Thread(target=refresh_account, daemon=True).start()
    if updater.updates_enabled():
        threading.Thread(target=watch_updates, args=(server,), daemon=True).start()
    if not server.ui_only:
        if getattr(engine.provider, "MODE", "production") != "simulation":
            engine.online = netcheck.online
            engine.prompt_shopee = lambda state: prompt_shopee(server, state)
        threading.Thread(target=queue, daemon=True).start()
        server.phones.start_watch()     # so a phone plugged back in is noticed with its page closed
    # The catalog is read-only and has its own sign-in and entitlement checks.
    # It must stay current even while the posting queue is stopped.
    start_catalog_sync(engine)


def start_catalog_sync(engine):
    provider = engine.provider
    if getattr(provider, "MODE", "production") == "simulation":
        return
    if os.environ.get("TRIPLE_TEMPLATE_CENTER", "").lower() == "off":
        return
    center = getattr(provider, "center", None)
    if center is not None and capabilities.allowed(provider.capabilities(), "syncCatalog"):
        from template_catalog import start_background
        start_background(center, stop=engine.closed)


def serve(server, open_browser):
    if getattr(server, "watch_entry", None):
        import recovery
        recovery.arm(server.watch_entry, server.start_args)
    url = f"http://127.0.0.1:{server.server_port}/"
    if open_browser:
        webbrowser.open(page_url(server.server_port, server.page_key))
    sys.stdout.write(f"{NAME} {url}\n")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if server.engine.busy:
            say("กำลังรอขั้นตอนที่ทำอยู่ให้จบ อย่าเพิ่งปิดหน้าต่างนี้")
        server.phones.close()
        server.engine.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--link", action="store_true", help="Print the address of the copy that is open, for an AI's own window")
    parser.add_argument("--ui-only", action="store_true", help="Serve settings and saved results without workers")
    parser.add_argument("--wait-for-run", action="store_true",
                        help="Keep saved work idle until Run, Test or Resume is pressed")
    parser.add_argument("--data", default=str(APP / "data"))
    args = parser.parse_args()
    if args.link:
        return print_link(args.data)
    reopened = os.environ.pop(REOPENED, None) == "1"
    # After an update the open page goes on with the key it has. One from a version without keys has none: open a new page.
    kept = page_key.read(args.data) if reopened else ""
    try:
        server = claim(args.port, args.data, key_maker=lambda data: kept or page_key.make(data))
    except FolderInUse:
        return show_running(args.port, not args.no_browser, page_key.read(args.data))
    server.ui_only = args.ui_only
    if not args.ui_only:
        server.watch_entry = "start.py"
    if args.wait_for_run:
        server.engine.wait_for_run = True
    start_workers(server)
    serve(server, not args.no_browser and not kept)


if __name__ == "__main__":
    main()
