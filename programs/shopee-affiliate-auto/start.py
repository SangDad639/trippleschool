"""Local HTTP service and background scheduler."""
import argparse
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import secrets
import sys
import threading
import webbrowser
from urllib.parse import parse_qs, urlsplit

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP / ".deps"))

import capabilities  # noqa: E402
import features  # noqa: E402
from desktop_auth import CHECK_SECONDS, DesktopAccount  # noqa: E402
from engine import Engine  # noqa: E402
from phones.discovery import Scanner  # noqa: E402
from phones.service import BusyScreen, PhoneError, PhoneService  # noqa: E402
from providers import Provider  # noqa: E402
from storage import FolderInUse, read  # noqa: E402

NAME = "Shopee Affiliate Auto"
PORT = 8875
PAGES = {"/", "/index.html", "/app.js", "/style.css", "/shopee.css"}
NEEDS_WORKERS = {"run", "test", "resume", "retryLeg", "connect", "reloadPages", "legNoPost"}
RECHECK = {"run", "test", "resume", "retryLeg", "legNoPost", "queueAdd", "queueIntent", "queueResume", "clipQueue"}
_ID = re.compile(r"[a-f0-9]{32}")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False     # on Windows the default would let a second copy share the port

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.login_status = {}
        self.login_cancel = {}
        self.ui_only = False


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(APP), **kwargs)

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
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

    def account_required(self):
        self.reply({"error": f"เข้าสู่ระบบและตรวจสิทธิ์ {NAME} ก่อนใช้งาน", "code": "ACCOUNT_REQUIRED"}, 401)

    def do_HEAD(self):
        self.send_error(405)

    def do_GET(self):
        if not self.valid_host():
            return self.reply({"error": "Host denied"}, 403)
        url = urlsplit(self.path)
        path = url.path
        if path == "/api/account":
            return self.reply(dict(self.server.account.public(), token=self.server.token))
        if path == "/oauth/google/callback":
            return self.google_callback(parse_qs(url.query))
        if path.startswith(("/api/", "/media/")) and not self.server.account.allowed():
            return self.account_required()
        if path == "/api/state":
            return self.send_state()
        if path == "/api/catalog":
            return self.reply(self.server.engine.provider.catalog())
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
        return super().do_GET()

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
            state["runtimeMode"] = "settings" if self.server.ui_only else "running"
            for account in state["accounts"]:
                account["progress"] = self.server.login_status.get(account["id"])
            state["mode"] = getattr(engine.provider, "MODE", "production")
            state["capabilities"] = engine.capabilities() or capabilities.simulation()
            state["phones"] = self.server.phones.public(state)
            state.update(features.public(self.server, state))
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
            return self.reply({"error": "ไม่พบ Row"}, 404)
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
            return self.reply({"error": "Request denied"}, 403)
        path = urlsplit(self.path).path
        account_action = re.fullmatch(r"/api/account/(login|recheck|google|logout)", path)
        stream = self.server.features["streams"].get(path)
        if not account_action and not stream and path != "/api/action":
            return self.reply({"error": "Not found"}, 404)
        if not account_action and not self.server.account.allowed():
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

    def read_payload(self):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size < 250000:
            raise ValueError("ข้อมูลใหญ่เกินไป")
        payload = json.loads(self.rfile.read(size))
        if not isinstance(payload, dict):
            raise ValueError("ข้อมูลไม่ถูกต้อง")
        return payload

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
        server = self.server
        engine = server.engine
        account = next((a for a in engine.snapshot()["accounts"] if a["id"] == payload.get("id")), None)
        if not account:
            raise ValueError("ไม่พบบัญชี")
        if payload["action"] == "reloadPages" and account["service"] != "fb":
            raise ValueError("เลือกบัญชี Facebook ที่ต้องการโหลดเพจ")
        key = account["id"]
        cancellation = threading.Event()
        with engine.lock:
            if key in engine.busy:
                raise ValueError("บัญชีนี้กำลังทำงาน กรุณารอขั้นตอนปัจจุบันจบ")
            server.login_cancel[key] = cancellation
            server.login_status[key] = "opening"
            engine.busy.add(key)

        def progress(status):
            with engine.lock:
                if not cancellation.is_set():
                    server.login_status[key] = status

        def work():
            try:
                engine.provider.connect(account, progress, cancellation)
            finally:
                with engine.lock:
                    server.login_status.pop(key, None)
                    server.login_cancel.pop(key, None)
                    engine.busy.discard(key)

        threading.Thread(target=work, daemon=True).start()
        return self.reply({"ok": True})


def build_server(port, data, account_factory=DesktopAccount, provider_factory=Provider, scanner_factory=Scanner):
    engine = Engine(data)       # claims the data folder first, so a second copy stops here
    try:
        server = Server(("127.0.0.1", port), Handler)
    except OSError:
        engine.close()
        raise
    server.token = secrets.token_urlsafe(32)
    server.account = account_factory(data, server.server_port)
    engine.allowed = server.account.allowed
    engine.provider = provider_factory(engine)
    if getattr(engine.provider, "MODE", "production") != "simulation":
        capabilities.retire_unverified(engine)
    server.engine = engine
    server.phones = PhoneService(engine, scanner_factory())
    engine.phones = server.phones          # phone legs wait on the live scan, not on a saved flag
    server.features = features.load()
    return server


def show_running(port, open_browser):
    """A second double-click: bring up the copy that is already running."""
    url = f"http://127.0.0.1:{port}/"
    if open_browser:
        webbrowser.open(url)
    sys.stdout.write(f"{NAME} เปิดอยู่แล้ว {url}\n")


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
                return engine.loop()
            account.changed.wait(30)

    threading.Thread(target=refresh_account, daemon=True).start()
    if not server.ui_only:
        threading.Thread(target=queue, daemon=True).start()


def serve(server, open_browser):
    url = f"http://127.0.0.1:{server.server_port}/"
    if open_browser:
        webbrowser.open(url)
    sys.stdout.write(f"{NAME} {url}\n")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.phones.close()
        server.engine.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--ui-only", action="store_true", help="Serve settings and saved results without workers")
    parser.add_argument("--data", default=str(APP / "data"))
    args = parser.parse_args()
    try:
        server = build_server(args.port, args.data)
    except FolderInUse:
        return show_running(args.port, not args.no_browser)
    server.ui_only = args.ui_only
    start_workers(server)
    serve(server, not args.no_browser)


if __name__ == "__main__":
    main()
