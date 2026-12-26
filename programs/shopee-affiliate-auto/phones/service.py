"""Saved phones, kept apart from what the latest scan saw.

Saved (in the engine state, as a ``ph`` account): the name the person gave it and the serial it is
bound to, so ``dest.ph.account`` keeps pointing at the same handset across unplugging, rescans and
restarts. Live (in memory only): what the latest scan of this launch said. A phone that is not on
the cable keeps its name and its place in every Flow; nothing is ever moved to another phone.

The screen only ever gets ids this service issued: an account id for a saved phone, an opaque token
for one that was found but not named yet. Serials stay on this side.

The live answer comes from three places: the page's scan, the background one (``watch.py``) and a post
that just found its phone gone or locked (``post_ended``), which is newer than any scan.
"""
import hashlib
import secrets
import threading
import time
import uuid
from datetime import datetime

import legs

from . import care, ime, selfcheck
from .adb import AdbError
from .discovery import CHECK_LABELS, TEXT, check
from .locks import PhoneLocks
from .watch import Watch

MAX_NAME = 40
BLIP_S = 12              # longer than two rounds of the queue (5 s each)
CARE_EVERY = 600         # seconds between two tries at the leftovers of one phone
SEEN_EVERY = 60          # seconds between "last seen" writes, so a 5 s scan does not rewrite the state
UNPLUGGED = ("ไม่พบเครื่องนี้ในการสแกนล่าสุด", "เสียบสายใหม่ ชื่อและปลายทางเดิมยังอยู่ ไม่มีการย้ายงานไปเครื่องอื่น")
NOT_SCANNED = ("ยังไม่ได้ตรวจในรอบนี้", "เปิดหน้าเชื่อมต่อมือถือ โปรแกรมจะตรวจให้")
NOT_BINDABLE = ("unauthorized", "offline", "no_permission", "special", "same_serial")


class PhoneError(ValueError):
    """A request about a phone that cannot be done. The message is for the person."""


class PhoneService:
    def __init__(self, engine, scanner, locks=None, clock=time.monotonic):
        self.engine, self.scanner, self.clock = engine, scanner, clock
        self.locks = locks or PhoneLocks(engine.root / "phone-locks")
        scanner.in_use = self.locks.in_use          # a scan asks nothing of a phone a post is driving
        self.watch, self.closed, self.scanned_at = None, False, None
        self.blips, self.learned, self.cared = {}, {}, {}
        self.salt = secrets.token_hex(16)
        self.live = None
        self.thread = None
        self.guard = threading.Lock()
        self.screens = {}
        self.installs = {}

    # ----- scanning ------------------------------------------------------------------------------

    def token(self, serial):
        return "d" + hashlib.sha256((self.salt + serial).encode()).hexdigest()[:24]

    def request_scan(self):
        """Start a scan in the background unless one is running. Returns at once."""
        with self.guard:
            if self.thread and self.thread.is_alive():
                return dict(ok=True, scanning=True)
            self.thread = threading.Thread(target=self.scan_now, daemon=True)
            self.thread.start()
        return dict(ok=True, scanning=True)

    def busy(self):
        return bool(self.scanner.scanning()) or bool(self.thread and self.thread.is_alive())

    def scan_now(self, quiet=False):
        """One scan, shared with whoever else asks meanwhile. ``quiet``: the background one. While Triple Bot keeps
        every phone still, the last answer stands."""
        if self.live and self.locks.gate_held():
            return self.live
        glance = getattr(self.scanner, "glance", None) if quiet else None
        result = (glance or self.scanner.scan)()
        self.scanned_at = self.clock()
        if result is not None and not self.closed:
            self._take_in(self._with_blips(result))
            self._record_seen(result)
        return result

    def _take_in(self, result):
        before, self.live = self._ready(self.live), result
        if self._ready(result) != before:
            self.engine.wake.set()          # a phone came or went: the queue looks now, not at its next round

    @staticmethod
    def _ready(live):
        return {d["serial"] for d in live["devices"] if d["state"] == "ready"} if live and live["ok"] else None

    def post_ended(self, serial, seen):
        """What a post learned about its phone. "signedIn" | "signedOut": the Shopee app, which no scan can see.
        Anything else is a state ("unplugged", "locked"…) it was stopped by: newer than the last scan. It stands
        for ``BLIP_S`` even when a scan finds the phone back, so the queue always sees it go and come back, and
        the work that waited for it goes on by itself."""
        if seen in ("signedIn", "signedOut"):
            self.learned[serial] = dict(signedIn=seen == "signedIn", at=self.engine.clock())
            return
        with self.guard:
            self.blips[serial] = (self.clock() + BLIP_S, seen)
        if self.live and self.live["ok"]:
            self._take_in(self._with_blips(self.live))
        else:
            self.scan_now(quiet=True)

    def _with_blips(self, result):
        with self.guard:
            self.blips = {s: b for s, b in self.blips.items() if b[0] > self.clock()}
            blips = {s: seen for s, (_, seen) in self.blips.items()}
        devices = []
        for device in result["devices"]:
            seen = blips.get(device["serial"])
            if seen == "unplugged":
                continue
            if seen in TEXT:
                device = dict(device, state="locked" if seen == "asleep" else seen, reason=TEXT[seen][0], fix=TEXT[seen][1])
            devices.append(device)
        return dict(result, devices=devices)

    def start_watch(self):
        """Look for the phones in the background from now on, until ``close``."""
        if self.watch is None:
            self.watch = Watch(self)
            self.watch.start()

    def look_after(self):
        """Leftovers of earlier runs on the saved phones that are here and idle (``care.py``)."""
        def wall():
            return self.engine.clock().timestamp()
        adb = getattr(self.scanner, "adb", None)
        saved = {a["serial"] for a in self._saved(self.engine.snapshot())}
        here = (self.live or {}).get("devices", []) if adb else []
        # A phone that left and came back does not wait out the pause: it may have been cut off in a run.
        self.cared = {d["serial"]: self.cared[d["serial"]] for d in here if d["serial"] in self.cared}
        for device in here:
            serial, last = device["serial"], self.cared.get(device["serial"])
            if (self.closed or serial not in saved or device["state"] != "ready" or device.get("inUse")
                    or (last is not None and self.clock() - last < CARE_EVERY)):
                continue
            if care.Book(self.engine.root, serial, wall).due():
                try:
                    if care.look_after(self.engine.root, adb, self.locks, serial, wall) is None:
                        continue        # taken a moment ago: next round
                except (AdbError, OSError):
                    pass        # it left or did not answer: the book still says what to do
                self.cared[serial] = self.clock()

    def _record_seen(self, result):
        """Remember the model and when each saved phone was last on the cable."""
        found = {d["serial"]: d for d in result["devices"] if not d["serial"].startswith("usb:")}
        now = self.engine.clock()
        with self.engine.lock:
            if self.closed:
                return
            state = self.engine.get("state")
            changed = False
            for account in self._saved(state):
                device = found.get(account["serial"])
                if not device:
                    continue
                last = account.get("lastSeenAt")
                stale = not last or (now - datetime.fromisoformat(last)).total_seconds() > SEEN_EVERY
                model = device["model"] or account.get("model", "")
                if stale or model != account.get("model"):
                    account.update(lastSeenAt=now.isoformat(), model=model,
                                   brand=device.get("brand") or account.get("brand", ""))
                    changed = True
            if changed:
                self.engine.commit(state)

    @staticmethod
    def _saved(state):
        return [a for a in state["accounts"] if a["service"] == "ph" and a.get("serial")]

    # ----- what the screen sees ------------------------------------------------------------------

    def public(self, state):
        live, waiting = self.live, self._waiting(state)
        devices = list(live["devices"]) if live else []
        rows = []
        for account in self._saved(state):
            device = self._take(devices, account["serial"])
            rows.append(self._row(account, device, live))
        gone = [r for r in rows if r["state"] == "unplugged"]
        rows += [dict(self._row(None, device, live), couldBe=self._could_be(device, gone)) for device in devices]
        models = [r["model"] for r in rows if r["present"] and r["model"]]
        for row in rows:
            row.update(waiting=waiting.get(row["id"], 0), twin=row["present"] and models.count(row["model"]) > 1)
        legacy = [dict(id=a["id"], name=a["name"], error=a.get("error", ""))
                  for a in state["accounts"] if a["service"] == "ph" and not a.get("serial")]
        scan = dict(scanning=self.busy(), simulated=bool(getattr(self.scanner, "simulated", False)))
        if live:
            scan.update({k: live[k] for k in ("ok", "code", "reason", "fix", "at", "took")})
        helper = ime.shipped()
        return dict(scan=scan, devices=rows, legacy=legacy, labels=CHECK_LABELS, helper=helper,
                    selfCheck=[] if scan["simulated"] else selfcheck.lines(live, helper))

    @staticmethod
    def _waiting(state):
        """{phone account id: how many jobs wait for that phone to be here and unlocked}"""
        found = {}
        for task in state["tasks"]:
            leg = task["legs"].get("ph")
            if leg and task["stage"] not in legs.TERMINAL and leg["state"] not in legs.SETTLED and (
                    leg.get("phoneWait") or (leg["state"] == "hold" and leg.get("holdKind") == "phone")):
                account = task["config"]["dest"]["ph"].get("account")
                found[account] = found.get(account, 0) + 1
        return found

    @staticmethod
    def _could_be(device, gone):
        """Saved phones of this model that are not here: the same handset after a repair or a factory reset gets a
        new serial. Only offered; a person says so when naming it (``bind``)."""
        return [dict(id=r["id"], name=r["name"]) for r in gone if device["model"] and r["model"] == device["model"]]

    @staticmethod
    def _take(devices, serial):
        """The live row for a saved serial: adb's own, or Windows' view of the same handset."""
        for match in (lambda d: d["serial"] == serial,
                      lambda d: d.get("instance") and serial.upper() in d["instance"].upper()):
            for device in devices:
                if match(device):
                    devices.remove(device)
                    return device
        return None

    def _row(self, account, device, live):
        row = dict(id=account["id"] if account else self.token(device["serial"]), saved=bool(account),
                   name=account["name"] if account else "", tail=self._tail(account, device),
                   model=(device or {}).get("model") or (account or {}).get("model", ""),
                   brand=(device or {}).get("brand") or (account or {}).get("brand", ""),
                   android=(device or {}).get("android", ""), lastSeenAt=(account or {}).get("lastSeenAt"),
                   checkedAt=live["at"] if live else None, present=bool(device), checks=[],
                   install=self.installs.get(account["id"]) if account else None)
        if device:
            row.update(state=device["state"], reason=device["reason"], fix=device["fix"], checks=self._checks(device),
                       usbOnly=device["serial"].startswith("usb:"), inUse=bool(device.get("inUse")),
                       asleep=bool(device.get("asleep")))
        elif live and live["ok"]:
            row.update(state="unplugged", reason=UNPLUGGED[0], fix=UNPLUGGED[1])
        elif live:
            row.update(state="unknown", reason=live["reason"], fix=live["fix"])
        else:
            row.update(state="unknown", reason=NOT_SCANNED[0], fix=NOT_SCANNED[1])
        return row

    def _checks(self, device):
        """The scan's lines, plus what only a post could see (signed in) and what this program can offer."""
        learned, helper = self.learned.get(device["serial"]), ime.shipped()
        checks = []
        for item in device["checks"]:
            if item["key"] == "shopeeLogin" and learned:
                when = learned["at"].strftime("%H:%M")
                item = check("shopeeLogin", "pass", f"ล็อกอินอยู่ตอนส่งงานล่าสุด {when} น. · โปรแกรมอ่านชื่อบัญชีไม่ได้ "
                             "ดูบนมือถือเองว่าเป็นบัญชีที่ต้องการ") if learned["signedIn"] else check(
                    "shopeeLogin", "warn", f"ยังไม่ได้ล็อกอินตอนส่งงานล่าสุด {when} น.",
                    "เปิดแอป Shopee บนมือถือ ล็อกอินบัญชีที่จะโพสต์ แล้วกดลองใหม่ที่งานนั้น")
            elif item["key"] == "thai" and item["status"] == "fail" and not helper:
                item = dict(item, fix=selfcheck.NO_HELPER_FILE)
            checks.append(item)
        return checks

    @staticmethod
    def _tail(account, device):
        """The last four characters of the serial: two phones of one model must be told apart."""
        serial = (account or {}).get("serial") or (device or {}).get("instance") or (device or {}).get("serial", "")
        serial = serial.split(":", 1)[-1]
        return serial[-4:] if serial else ""

    # ----- naming and binding --------------------------------------------------------------------

    def _live_device(self, ident):
        for device in (self.live or {}).get("devices", []):
            if self.token(device["serial"]) == ident:
                return device
        return None

    @staticmethod
    def _name(value):
        name = str(value or "").strip()
        if not 1 <= len(name) <= MAX_NAME:
            raise PhoneError(f"ตั้งชื่อเครื่อง 1 ถึง {MAX_NAME} ตัวอักษร")
        return name

    def bind(self, ident, name, account_id=""):
        """Save a phone the latest scan found, under ``name``. ``account_id`` names an entry that takes this
        device and keeps its id, so its Rows stay as they are: an older one with no device yet, or a saved phone
        of the same model that is not here (its serial changed). Work already meant for the old handset is not
        sent to the new one by itself: the queue asks a person first (``Engine._phone_target``)."""
        name = self._name(name)
        device = self._live_device(str(ident or ""))
        if not device:
            raise PhoneError("ไม่พบเครื่องนี้ในการสแกนล่าสุด กดค้นหาเครื่องใหม่แล้วลองอีกครั้ง")
        if device["serial"].startswith("usb:") or device["state"] in NOT_BINDABLE:
            raise PhoneError("ทำตามคำแนะนำของเครื่องนี้ให้ ADB อนุญาตก่อน แล้วจึงตั้งชื่อ")
        with self.engine.lock:
            state = self.engine.get("state")
            if any(a.get("serial") == device["serial"] for a in self._saved(state)):
                raise PhoneError("เครื่องนี้มีชื่ออยู่แล้ว เปลี่ยนชื่อจากการ์ดของเครื่องได้เลย")
            target = None
            if account_id:
                target = next((a for a in state["accounts"] if a["id"] == account_id and a["service"] == "ph"), None)
                if not target:
                    raise PhoneError("ไม่พบรายการมือถือเดิมที่เลือก")
                if target.get("serial"):
                    self._replaceable(state, target, device)
            else:
                target = dict(id=uuid.uuid4().hex, service="ph", pages=[])
                state["accounts"].append(target)
            target.update(name=name, serial=device["serial"], model=device["model"], brand=device.get("brand", ""),
                          error="", boundAt=self.engine.clock().isoformat(),
                          lastSeenAt=self.engine.clock().isoformat())
            target.pop("standIn", None)
            self.engine.commit(state)
        # "Connected" for a phone means bound to a handset a scan really found; never "ready to post".
        self.engine.set_account(target["id"], connected=True)
        return dict(ok=True, id=target["id"])

    def _replaceable(self, state, account, device):
        row = next(r for r in self.public(state)["devices"] if r["id"] == account["id"])
        if row["state"] != "unplugged":
            raise PhoneError("เครื่องเดิมยังเสียบอยู่หรือยังไม่ได้ตรวจ จึงแทนที่ไม่ได้ ถอดเครื่องเดิมแล้วค้นหาใหม่ก่อน")
        if row["model"] and row["model"] != device["model"]:
            raise PhoneError("เครื่องที่พบเป็นคนละรุ่นกับเครื่องเดิม จึงแทนที่ไม่ได้ ตั้งชื่อเป็นเครื่องใหม่แทน")

    def rename(self, account_id, name):
        name = self._name(name)
        with self.engine.lock:
            state = self.engine.get("state")
            account = next((a for a in self._saved(state) if a["id"] == account_id), None)
            if not account:
                raise PhoneError("ไม่พบมือถือนี้")
            account["name"] = name
            self.engine.commit(state)
        return dict(ok=True)

    # ----- looking at the screen -----------------------------------------------------------------

    def screen(self, ident, state):
        """One PNG of the phone's screen. Only looks: no tap, no key, nothing is opened."""
        account = next((a for a in self._saved(state) if a["id"] == ident), None)
        device = None
        if account:
            device = next((d for d in (self.live or {}).get("devices", []) if d["serial"] == account["serial"]), None)
        else:
            device = self._live_device(ident)
        if not device or device["state"] not in ("ready", "locked", "no_input"):
            raise PhoneError("ยังดูหน้าจอไม่ได้ เครื่องต้องเสียบอยู่และอนุญาต USB debugging แล้ว")
        serial = device["serial"]
        with self.guard:
            lock = self.screens.setdefault(serial, threading.Lock())
        if not lock.acquire(blocking=False):
            raise BusyScreen("กำลังดึงภาพหน้าจออยู่")
        try:
            return self.scanner.screen(serial)
        finally:
            lock.release()

    # ----- the Thai keyboard, only when a person presses the button ---------------------------

    def install_keyboard(self, account_id, installer=None):
        """Install the hash-checked Thai typing helper on one saved phone, in the background, holding
        the phone lock Triple Bot also uses. Never called by a scan or a post."""
        state = self.engine.snapshot()
        account = next((a for a in self._saved(state) if a["id"] == account_id), None)
        device = account and next((d for d in (self.live or {}).get("devices", [])
                                   if d["serial"] == account["serial"]), None)
        if not device or device["state"] != "ready":
            raise PhoneError("ติดตั้งได้เมื่อเครื่องเชื่อมต่อแล้วและปลดล็อกหน้าจออยู่")
        with self.guard:
            if account_id in self.installs and self.installs[account_id].get("running"):
                return dict(ok=True, running=True)
            self.installs[account_id] = dict(running=True, note="กำลังติดตั้งตัวช่วยพิมพ์ไทย…")
        threading.Thread(target=self._install, args=(account_id, account["serial"], installer), daemon=True).start()
        return dict(ok=True, running=True)

    def _install(self, account_id, serial, installer):
        from .input import Device
        try:
            if installer:
                note = installer(serial)
            else:
                lane = self.locks.take(serial, wait=30)
                try:
                    device = Device(self.scanner.adb, serial)
                    note = ime.install(device, ime.Approval(serial, "ผู้ใช้กดติดตั้งที่หน้าเชื่อมต่อมือถือ"))
                finally:
                    lane.release()
        except Exception as exc:        # the card says why; nothing else depends on it
            note = str(exc)[:200] or "ติดตั้งไม่สำเร็จ"
        with self.guard:
            self.installs[account_id] = dict(running=False, note=note)
        self.request_scan()

    def close(self):
        """No scan starts after this, and none still running touches the saved data."""
        self.closed = True
        close = getattr(self.scanner, "close", None)
        if close:
            close()
        if self.watch:
            self.watch.stop()
        with self.engine.lock:      # one that is saving right now finishes first
            pass


class BusyScreen(PhoneError):
    pass
