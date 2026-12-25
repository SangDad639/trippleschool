"""Saved phones, kept apart from what the latest scan saw.

Saved (in the engine state, as a ``ph`` account): the name the person gave it and the serial it is
bound to, so ``dest.ph.account`` keeps pointing at the same handset across unplugging, rescans and
restarts. Live (in memory only): what the latest scan of this launch said. A phone that is not on
the cable keeps its name and its place in every Flow; nothing is ever moved to another phone.

The screen only ever gets ids this service issued: an account id for a saved phone, an opaque token
for one that was found but not named yet. Serials stay on this side.
"""
import hashlib
import secrets
import threading
import uuid
from datetime import datetime

from .discovery import CHECK_LABELS

MAX_NAME = 40
SEEN_EVERY = 60          # seconds between "last seen" writes, so a 5 s scan does not rewrite the state
UNPLUGGED = ("ไม่พบเครื่องนี้ในการสแกนล่าสุด", "เสียบสายใหม่ ชื่อและปลายทางเดิมยังอยู่ ไม่มีการย้ายงานไปเครื่องอื่น")
NOT_SCANNED = ("ยังไม่ได้ตรวจในรอบนี้", "เปิดหน้าเชื่อมต่อมือถือ โปรแกรมจะตรวจให้")


class PhoneError(ValueError):
    """A request about a phone that cannot be done. The message is for the person."""


class PhoneService:
    def __init__(self, engine, scanner):
        self.engine, self.scanner = engine, scanner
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

    def scan_now(self):
        result = self.scanner.scan()
        if result is not None:
            self.live = result
            self._record_seen(result)
        return result

    def _record_seen(self, result):
        """Remember the model and when each saved phone was last on the cable."""
        found = {d["serial"]: d for d in result["devices"] if not d["serial"].startswith("usb:")}
        now = self.engine.clock()
        with self.engine.lock:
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
        live = self.live
        devices = list(live["devices"]) if live else []
        rows = []
        for account in self._saved(state):
            device = self._take(devices, account["serial"])
            rows.append(self._row(account, device, live))
        rows += [self._row(None, device, live) for device in devices]
        legacy = [dict(id=a["id"], name=a["name"], error=a.get("error", ""))
                  for a in state["accounts"] if a["service"] == "ph" and not a.get("serial")]
        scan = dict(scanning=bool(self.scanner.scanning()) or bool(self.thread and self.thread.is_alive()),
                    simulated=bool(getattr(self.scanner, "simulated", False)))
        if live:
            scan.update({k: live[k] for k in ("ok", "code", "reason", "fix", "at", "took")})
        return dict(scan=scan, devices=rows, legacy=legacy, labels=CHECK_LABELS)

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
            row.update(state=device["state"], reason=device["reason"], fix=device["fix"], checks=device["checks"],
                       usbOnly=device["serial"].startswith("usb:"))
        elif live and live["ok"]:
            row.update(state="unplugged", reason=UNPLUGGED[0], fix=UNPLUGGED[1])
        elif live:
            row.update(state="unknown", reason=live["reason"], fix=live["fix"])
        else:
            row.update(state="unknown", reason=NOT_SCANNED[0], fix=NOT_SCANNED[1])
        return row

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
        """Save a phone the latest scan found, under ``name``. ``account_id`` names an older phone
        entry with no device yet: it takes this device and keeps its id, so its Rows stay as they are."""
        name = self._name(name)
        device = self._live_device(str(ident or ""))
        if not device:
            raise PhoneError("ไม่พบเครื่องนี้ในการสแกนล่าสุด กดค้นหาเครื่องใหม่แล้วลองอีกครั้ง")
        if device["serial"].startswith("usb:") or device["state"] in ("unauthorized", "offline", "no_permission",
                                                                        "special"):
            raise PhoneError("ทำตามคำแนะนำของเครื่องนี้ให้ ADB อนุญาตก่อน แล้วจึงตั้งชื่อ")
        with self.engine.lock:
            state = self.engine.get("state")
            if any(a.get("serial") == device["serial"] for a in self._saved(state)):
                raise PhoneError("เครื่องนี้มีชื่ออยู่แล้ว เปลี่ยนชื่อจากการ์ดของเครื่องได้เลย")
            target = None
            if account_id:
                target = next((a for a in state["accounts"]
                               if a["id"] == account_id and a["service"] == "ph" and not a.get("serial")), None)
                if not target:
                    raise PhoneError("ไม่พบรายการมือถือเดิมที่เลือก")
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
        from . import ime
        from .input import Device
        from .locks import PhoneLocks
        try:
            if installer:
                note = installer(serial)
            else:
                lane = PhoneLocks(self.engine.root / "phone-locks").take(serial, wait=30)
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
        close = getattr(self.scanner, "close", None)
        if close:
            close()


class BusyScreen(PhoneError):
    pass
