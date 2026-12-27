"""Run the real screen and queue with pretend services. Development only, not part of the sold program.

No login, no browser, no network and no USB: nothing is searched, generated or posted, and the
phones are pretend ones, labelled so on the screen.
    python simulate.py
"""
import argparse
import uuid
import struct
import threading
import time
import zlib
from datetime import datetime

import capabilities
from errors import ServiceError
from phones.discovery import TEXT, check
from providers import Provider
from start import APP, build_server, serve, show_running, start_workers
from storage import FolderInUse, write

PORT = 8876
DELAY = 2.0
_COLORS = [(196, 122, 44), (44, 128, 120), (132, 84, 168), (184, 72, 88)]


def png(color, width=90, height=160):
    """A plain 9:16 picture standing in for a clip."""
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = (b"\x00" + bytes(color) * width) * height
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


class LocalAccount:
    """Stands in for the Triple School login; unlocks pretend work only."""
    def __init__(self, data, port):
        self.changed = threading.Event()

    def allowed(self):
        return True

    def public(self):
        return dict(allowed=True, loggedIn=True, email="โหมดทดลอง · ไม่โพสต์จริง", error="",
                    saved=False, googleReady=False)

    def check(self):
        return self.public()

    def action(self, name, body):
        return self.public()


class SimScanner:
    """Two pretend phones. Never starts adb or reads the USB list."""
    simulated = True
    PHONES = (("sim-0001", "มือถือจำลอง A", "ready"), ("sim-0002", "มือถือจำลอง B", "locked"))

    def __init__(self):
        self.last = None

    def scan(self):
        devices = []
        for serial, model, state in self.PHONES:
            reason, fix = TEXT[state]
            checks = [check("usb", "pass", "จำลอง"), check("adb", "pass", "จำลอง"),
                      check("screen", "fail" if state == "locked" else "pass", "จำลอง"),
                      check("input", "pass", "จำลอง"), check("shopeeApp", "pass", "จำลอง"),
                      check("shopeeLogin", "unknown", "จำลอง"), check("thai", "pass", "จำลอง")]
            devices.append(dict(serial=serial, model=model, code="SIM", brand="", android="", state=state,
                                reason="จำลอง · " + reason, fix=fix, checks=checks))
        self.last = dict(ok=True, code="ok", reason="", fix="", took=0, devices=devices,
                         at=datetime.now().astimezone().isoformat(timespec="seconds"))
        return self.last

    def scanning(self):
        return False

    def screen(self, serial):
        return png(_COLORS[sum(map(ord, serial)) % len(_COLORS)])


class SimProvider(Provider):
    MODE = "simulation"
    delay = DELAY

    def capabilities(self):
        return capabilities.simulation()

    def connect(self, account, progress, cancel=None):
        progress("checking")
        time.sleep(self.delay)
        found = dict(connected=True, error="")
        if account["service"] == "fb":
            found["pages"] = [dict(id="100001", name="เพจทดลอง 1"), dict(id="100002", name="เพจทดลอง 2")]
        if account["service"] == "ph":
            found.update(usb=True, unlocked=True, shopee=True)
        self.engine.set_account(account["id"], **found)
        self.engine.clear_hold(account["id"])

    def perform(self, task, state, step):
        time.sleep(self.delay)
        if step in ("fb", "yt", "ph"):
            return self._post(task, state, step)
        return getattr(self, "_" + step)(task)

    def _search(self, task):
        rules = task["config"]["productRules"]
        name = "สินค้าทดลอง · " + (rules["terms"] or "ทุกหมวด")
        item = dict(name=name, price=259, rate=12, payout=31.08, extra=False, url="sim",
                    relevance=dict(matched=True, terms=[rules["terms"]]))
        write(self.engine.root / "tasks" / task["id"] / "product-preview.json",
              dict(updatedAt=datetime.now().astimezone().isoformat(), items=[item]))
        return dict(product=dict(name=name), affiliate="https://s.shopee.co.th/simulated")

    def _creative(self, task):
        text = "ตัวอย่างแคปชันจากโหมดทดลอง"
        return dict(creative=dict(captions=dict(fb=text, yt=text, ph=text)))

    def _render(self, task):
        folder = self.engine.root / "tasks" / task["id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "image.png").write_bytes(png(_COLORS[int(task["id"], 16) % len(_COLORS)]))
        return dict(image=f"/media/{task['id']}/image.png")

    def _post(self, task, state, step):
        if task["legs"][step].get("checkOnly"):
            return dict(state="absent")
        account_id = task["config"]["dest"][step]["account"]
        account = next(a for a in state["accounts"] if a["id"] == account_id)
        if step == "ph" and not account.get("unlocked"):
            raise ServiceError("phone", "ปลดล็อกหน้าจอมือถือ แล้วกดตรวจมือถืออีกครั้ง", nothing_sent=True)
        if task.get("intent") == "draft":
            return dict(state="draft", receipt=f"sim-draft-{step}-{task['id']}")
        return dict(state="done", receipt=f"sim-{step}-{task['id']}", url="")

    def incident(self, task, kind):
        pass


def _add_phone(engine, name):
    """A pretend phone, saved the way a found one is, so the queue can be tried with no USB."""
    with engine.lock:
        state = engine.get("state")
        account = dict(id=uuid.uuid4().hex, service="ph", name=name, pages=[], connected=False,
                       serial=SimScanner.PHONES[0][0], model=SimScanner.PHONES[0][1], simulated=True)
        state["accounts"].append(account)
        engine.commit(state)
    return account


def seed(engine):
    """Ready-made accounts so the flow can be tried straight away. The phone starts locked."""
    if engine.snapshot()["accounts"]:
        return
    names = dict(sp="ร้านทดลอง", ai="Meta AI ทดลอง", fb="Facebook ทดลอง", yt="ช่องทดลอง", ph="มือถือทดลอง")
    for service, name in names.items():
        if service == "ph":
            account = _add_phone(engine, name)
        else:
            account = engine.action(dict(action="account", service=service, name=name))
        extra = dict(connected=True)
        if service == "fb":
            extra["pages"] = [dict(id="100001", name="เพจทดลอง 1"), dict(id="100002", name="เพจทดลอง 2")]
        if service == "ph":
            extra.update(usb=True, unlocked=False, shopee=True)
        engine.set_account(account["id"], **extra)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--data", default=str(APP / ".test-data" / "simulate"))
    args = parser.parse_args()
    try:
        server = build_server(args.port, args.data, account_factory=LocalAccount, provider_factory=SimProvider,
                              scanner_factory=SimScanner)
    except FolderInUse:
        return show_running(args.port, not args.no_browser)
    seed(server.engine)
    start_workers(server)
    serve(server, not args.no_browser)


if __name__ == "__main__":
    main()
