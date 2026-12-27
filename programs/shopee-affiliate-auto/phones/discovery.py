"""One scan: which phones are on the cable, and what each one is ready for.

A scan only looks. It never installs an app, switches the keyboard, unlocks the screen, opens Shopee
or restarts adb. The one thing it sends the phone is ``input keyevent KEYCODE_UNKNOWN``, a key that
does nothing (Triple Bot ``phone_input.can_inject``); it is how a phone that will refuse every tap
says so while the person is still looking at the list. Never the bare ``0``: Android 9 types a zero.

Every scan ends in an answer, with a reason, and two requests at once share one scan. A phone that a
post is driving right now (this program's or Triple Bot's, ``in_use``) is not asked anything: its row
keeps what the scan before it saw.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import re
import threading
import time

from . import adb as adb_mod
from . import usb as usb_mod
from .adb import AdbError, AdbMissing, AdbTimeout

SHOPEE = "com.shopee.th"
THAI_HELPER = "net.triplegen.tbime"          # Triple Bot's typing helper (ime.py)
INJECT_DENIED = "INJECT_EVENTS"
LOCK_MARKERS = ("mDreamingLockscreen", "mShowingLockscreen", "isStatusBarKeyguard")
_LOCK_GREP = "|".join(LOCK_MARKERS)
# One round trip per phone. Literals only: nothing from the screen or the phone is put into it.
PROBE = " ; ".join((
    "echo @@props", adb_mod.PROPS_COMMAND,
    "echo @@lock", f"L=$(dumpsys window policy | grep -E '{_LOCK_GREP}')",
    f"[ -z \"$L\" ] && L=$(dumpsys window | grep -E '{_LOCK_GREP}')", 'echo "$L"',
    "echo @@wake", "dumpsys power | grep -E 'mWakefulness='",
    "echo @@shopee", f"pm path {SHOPEE}", f"dumpsys package {SHOPEE} | grep -m1 versionName",
    "echo @@ime", "settings get secure default_input_method",
    "echo @@helper", f"pm path {THAI_HELPER}",
    "echo @@storage", "df -k /sdcard",
    "echo @@battery", "dumpsys battery | grep -E 'level:|status:|powered:'",
    "echo @@awake", "settings get global stay_on_while_plugged_in",
    "echo @@end",
))
PROBE_TIMEOUT = 20.0
INPUT_TIMEOUT = 12.0
WAIT_FOR_OTHER_SCAN = 60.0
MB = 1 << 20
STORAGE_FULL, STORAGE_LOW = 500 * MB, 1536 * MB        # below: no clip fits / soon none will
BATTERY_LOW = 15

# What the person reads. ``fix`` is always something they can do.
TEXT = dict(
    ready=("คอมควบคุมเครื่องนี้ได้แล้ว ข้อที่ยังไม่ผ่านด้านล่างต้องแก้ก่อนใช้ส่งงาน", ""),
    locked=("หน้าจอล็อกอยู่", "ปลดล็อกหน้าจอมือถือ โปรแกรมไม่ปลดล็อกให้ และจะตรวจใหม่เองในรอบถัดไป"),
    asleep=("จอมือถือดับอยู่", "กดปุ่มเปิดจอแล้วปลดล็อก โปรแกรมไม่เปิดจอให้ และจะตรวจใหม่เองในรอบถัดไป"),
    no_input=("เครื่องไม่รับคำสั่งแตะจากคอม",
              "เปิดสวิตช์ตัวที่สอง: ตัวเลือกสำหรับนักพัฒนา › “การแก้จุดบกพร่อง USB (การตั้งค่าความปลอดภัย)” "
              "แล้วถอดเสียบสายใหม่ เครื่อง Xiaomi / Redmi / POCO ต้องใส่ซิมและล็อกอิน Mi account ก่อนจึงจะเปิดได้"),
    unauthorized=("รออนุญาตบนมือถือ",
                  "ปลดล็อกหน้าจอมือถือ แล้วกด “อนุญาต” ที่หน้าต่าง Allow USB debugging ถ้าเป็นคอมของคุณเลือก "
                  "“อนุญาตจากคอมพิวเตอร์นี้เสมอ” ได้ ถ้าไม่มีหน้าต่างขึ้น ให้ถอดสายแล้วเสียบใหม่"),
    offline=("เครื่องไม่ตอบสนอง", "ปลดล็อกมือถือ ถอดแล้วเสียบสายใหม่ หรือลองพอร์ต USB อีกช่อง"),
    no_permission=("Windows ยังไม่ให้ใช้ USB ของเครื่องนี้", "ติดตั้งไดรเวอร์ USB ของผู้ผลิต แล้วเสียบสายใหม่"),
    no_debug=("เสียบสายแล้ว แต่ยังไม่ได้เปิด USB debugging",
              "เปิดตัวเลือกสำหรับนักพัฒนา แล้วเปิด “การแก้จุดบกพร่อง USB” ตามคู่มือยี่ห้อด้านล่าง"),
    no_debug_adb=("เปิด USB debugging แล้ว แต่ ADB ยังไม่เห็นเครื่อง",
                  "ปลดล็อกหน้าจอแล้วกด “อนุญาต” บนมือถือ หรือถอดสายเสียบใหม่ ถ้ายังไม่ขึ้นให้ติดตั้งไดรเวอร์ USB ของยี่ห้อ"),
    special=("มือถืออยู่ในโหมดพิเศษ ไม่ใช่ Android ปกติ", "รีสตาร์ตมือถือให้เข้าระบบปกติ แล้วเสียบสายใหม่"),
    same_serial=("มีมือถือ 2 เครื่องที่ใช้รหัสเครื่องเดียวกัน",
                 "เสียบทีละเครื่อง โปรแกรมแยกสองเครื่องนี้จากกันไม่ได้ จึงไม่ส่งงานเพื่อกันลงผิดเครื่อง"),
    silent=("มือถือไม่ตอบคำถามของโปรแกรม", "ปลดล็อกมือถือ แล้วกดค้นหาเครื่องใหม่ ถ้ายังไม่ได้ให้ถอดเสียบสายใหม่"),
)
CHECK_LABELS = dict(usb="เสียบสาย USB", adb="อนุญาต USB debugging", screen="ปลดล็อกหน้าจอ",
                    input="รับคำสั่งแตะ", shopeeApp="แอป Shopee", shopeeLogin="ล็อกอินในแอป Shopee",
                    thai="พิมพ์ภาษาไทยอัตโนมัติ", storage="พื้นที่ว่างในมือถือ", battery="แบตเตอรี่",
                    awake="เปิดจอค้างขณะเสียบสาย")
NO_PHONE = ("ยังไม่พบมือถือ", "เสียบสาย USB ที่ส่งข้อมูลได้ ปลดล็อกหน้าจอ แล้วเปิด USB debugging ตามคู่มือด้านล่าง")
LOGIN_UNKNOWN = "ยังไม่ได้ตรวจ · การสแกนไม่เปิดแอป Shopee จึงไม่รู้ว่าล็อกอินบัญชีไหน ให้ตรวจบนมือถือเอง"
IN_USE = "กำลังมีงานใช้มือถือเครื่องนี้อยู่ จึงไม่รบกวน · ผลตรวจด้านล่างเป็นของครั้งก่อน"


def _now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# ----- reading one phone (pure) ------------------------------------------------------------------

def sections(out):
    """``@@name`` markers -> {name: text}."""
    found, name = {}, None
    for line in (out or "").splitlines():
        text = line.strip()
        if text.startswith("@@"):
            name = text[2:]
            found[name] = []
        elif name:
            found[name].append(text)
    return {k: "\n".join(v).strip() for k, v in found.items()}


def lock_state(text):
    """True locked, False unlocked, None when the phone printed none of the markers. Pure."""
    seen = False
    for marker in LOCK_MARKERS:
        for match in re.finditer(rf"\b{marker}=(true|false)\b", text or ""):
            seen = True
            if match[1] == "true":
                return True
    return False if seen else None


def wake_state(text):
    match = re.search(r"mWakefulness=(\w+)", text or "")
    return match[1] if match else ""


def size_text(size):
    return f"{size / (1 << 30):.1f} GB" if size >= 1 << 30 else f"{size // MB} MB"


_DF = re.compile(r"\s\d+\s+\d+\s+(\d+)\s+\d+%")
_DF_OLD = re.compile(r"\s[\d.]+[KMGT]\s+[\d.]+[KMGT]\s+([\d.]+)([KMGT])\s+\d+\s*$", re.M)


def parse_free(out):
    """``df -k`` -> free bytes, or None when the phone did not say. Old Androids print "4.1G" columns. Pure."""
    found = _DF.search(out or "")
    if found:
        return int(found[1]) * 1024
    old = _DF_OLD.search(out or "")
    return int(float(old[1]) * 1024 ** ("KMGT".index(old[2]) + 1)) if old else None


def parse_battery(out):
    """(level or None, on power). Pure."""
    level = re.search(r"\blevel:\s*(\d+)", out or "")
    return int(level[1]) if level else None, bool(re.search(r"powered:\s*true|\bstatus:\s*[25]\b", out or ""))


def check(key, status, text, fix=""):
    """One line of a phone's card. ``status``: pass | warn | fail | unknown. A post stops only on a fail."""
    return dict(key=key, label=CHECK_LABELS[key], status=status, text=text, fix=fix)


def storage_check(free):
    if free is None:
        return check("storage", "unknown", "เครื่องนี้ไม่บอกพื้นที่ว่าง")
    said, fix = "เหลือ " + size_text(free), "ลบวิดีโอหรือแอปที่ไม่ใช้บนมือถือ ให้เหลืออย่างน้อย 2 GB"
    if free < STORAGE_FULL:
        return check("storage", "fail", said + " · เต็มแล้ว ส่งคลิปเข้าเครื่องไม่ได้", fix)
    if free < STORAGE_LOW:
        return check("storage", "warn", said + " · ใกล้เต็ม", fix)
    return check("storage", "pass", said)


def battery_check(level, on_power):
    if level is None:
        return check("battery", "unknown", "เครื่องนี้ไม่บอกระดับแบต")
    said = f"{level}%" + (" · กำลังชาร์จ" if on_power else " · ไม่ได้ชาร์จ")
    if level > BATTERY_LOW:
        return check("battery", "pass", said)
    return check("battery", "warn", said + " · แบตต่ำมาก เครื่องอาจดับกลางงาน",
                 "ปล่อยให้ชาร์จก่อน หรือเสียบพอร์ต USB ที่จ่ายไฟแรงกว่า")


def awake_check(text):
    """``stay_on_while_plugged_in`` is a sum: 1 charger, 2 USB, 4 wireless."""
    value = (text or "").strip()
    if not value.isdigit():
        return check("awake", "unknown", "เครื่องนี้ไม่บอกค่านี้")
    if int(value) & 2:
        return check("awake", "pass", "เปิดไว้แล้ว")
    return check("awake", "warn", "จอจะดับและล็อกเองระหว่างรอ แล้วงานจะรอจนกว่าจะปลดล็อก",
                 "เปิด “เปิดหน้าจอค้างไว้ (Stay awake)” ในตัวเลือกสำหรับนักพัฒนา")


def thai_check(part):
    keyboard = part.get("ime", "").splitlines()[0] if part.get("ime") else ""
    now = " · คีย์บอร์ดตอนนี้ " + keyboard.split("/")[0] if keyboard and keyboard != "null" else ""
    if "package:" in part.get("helper", ""):
        return check("thai", "pass", "มีตัวช่วยพิมพ์ไทยแล้ว · อ่านกลับมาตรวจทุกครั้งที่พิมพ์" + now)
    return check("thai", "fail", "ยังไม่มีตัวช่วยพิมพ์ไทยบนเครื่องนี้ · แคปชันภาษาไทยต้องใช้" + now,
                 "กด “ติดตั้งตัวช่วยพิมพ์ไทย” ที่การ์ดนี้ ขณะอยู่หน้าเครื่อง")


def read_probe(out):
    """What one probe answered -> device facts, the checks it settles, and "locked" | "asleep" | "". Pure."""
    part = sections(out)
    props = adb_mod.parse_props(part.get("props", ""))
    locked, wake = lock_state(part.get("lock")), wake_state(part.get("wake"))
    asleep = wake in ("Asleep", "Dozing")
    away = "locked" if locked else "asleep" if asleep else ""
    if away:
        screen = check("screen", "fail", TEXT[away][0], TEXT[away][1])
    elif locked is False:
        screen = check("screen", "pass", "ปลดล็อกแล้ว")
    else:
        screen = check("screen", "unknown", "เครื่องนี้ไม่บอกสถานะล็อกจอ")
    shopee = part.get("shopee", "")
    version = re.search(r"versionName=(\S+)", shopee)
    if "package:" in shopee:
        app = check("shopeeApp", "pass", "ติดตั้งแล้ว" + (" · เวอร์ชัน " + version[1] if version else ""))
    elif "shopee" in part:
        app = check("shopeeApp", "fail", "ยังไม่ได้ติดตั้งแอป Shopee บนเครื่องนี้",
                    "ติดตั้งแอป Shopee จาก Play Store แล้วล็อกอินบัญชีที่จะโพสต์")
    else:
        app = check("shopeeApp", "unknown", "ยังไม่ได้ตรวจ")
    facts = dict(model=adb_mod.pick_name(props), code=props.get(adb_mod.MODEL_PROP, ""),
                 brand=(props.get(adb_mod.BRAND_PROP) or props.get(adb_mod.MANUFACTURER_PROP) or "").lower(),
                 android=props.get(adb_mod.ANDROID_PROP, ""))
    return facts, [screen, app, check("shopeeLogin", "unknown", LOGIN_UNKNOWN), thai_check(part),
                   storage_check(parse_free(part.get("storage"))), battery_check(*parse_battery(part.get("battery"))),
                   awake_check(part.get("awake"))], away


def input_check(rc, out, err):
    if rc != 0 and (INJECT_DENIED in (err or "") or INJECT_DENIED in (out or "")):
        return check("input", "fail", "เครื่องไม่ยอมให้สั่งแตะหรือพิมพ์จากคอม", TEXT["no_input"][1])
    if rc != 0:
        return check("input", "unknown", "ยังตรวจไม่ได้ · " + (adb_mod.first_line(err) or f"รหัส {rc}"))
    return check("input", "pass", "รับคำสั่งได้")


# ----- the scan ----------------------------------------------------------------------------------

def _device(serial, state, model="", **extra):
    reason, fix = TEXT[state if state in TEXT else "silent"]
    return dict(serial=serial, model=model, code="", brand="", android="", state=state,
                reason=extra.pop("reason", reason), fix=extra.pop("fix", fix), checks=[], **extra)


_ADB_STATE = dict(unauthorized="unauthorized", offline="offline", authorizing="offline",
                  recovery="special", sideload="special", bootloader="special")
_ADB_STATE["same serial"] = "same_serial"
_ADB_TEXT = dict(unauthorized="ยังไม่ได้กดอนุญาตบนมือถือ", offline="ADB เห็นเครื่องแต่เครื่องไม่ตอบ",
                 special="เครื่องไม่ได้อยู่ในระบบปกติ")
_ADB_TEXT.update(no_permission="Windows ไม่ให้สิทธิ์ USB", same_serial="รหัสเครื่องซ้ำกับอีกเครื่อง")


class Scanner:
    """Real phones over real adb. ``usb_lister`` is injectable so tests touch no registry."""

    def __init__(self, adb=None, usb_lister=usb_mod.list_usb_phones, clock=time.monotonic):
        self.adb = adb or adb_mod.Adb()
        self.usb_lister, self.clock = usb_lister, clock
        self.in_use = lambda serial: False      # PhoneService sets it: is a post driving this phone now?
        self.last = None
        self.closed = False
        self.typed = {}         # serial -> its last tap test, so a background look need not send the key again
        self._guard = threading.Lock()
        self._running = None
        self.started_server = False

    def glance(self):
        """The background scan: the same questions, but a phone already known to take taps is sent no key."""
        return self.scan(quiet=True)

    def scan(self, quiet=False):
        """Run one scan, or wait for the one already running and return its answer."""
        if self.closed:
            return self.last
        with self._guard:
            running, owner = self._running, self._running is None
            if owner:
                running = self._running = threading.Event()
        if not owner:
            running.wait(WAIT_FOR_OTHER_SCAN)
            return self.last
        try:
            result = self._scan(quiet)
        except Exception as exc:       # every scan ends in an answer, never a spinner
            result = self._failed("adb_failed", "ตรวจมือถือไม่สำเร็จ · " + str(exc)[:200],
                                  "กดค้นหาเครื่องใหม่อีกครั้ง ถ้ายังไม่ได้ให้ปิดแล้วเปิดโปรแกรมใหม่", 0)
        with self._guard:
            self.last = result
            self._running = None
        running.set()
        return result

    def scanning(self):
        return self._running is not None

    def _failed(self, code, reason, fix, started):
        return dict(ok=False, code=code, reason=reason, fix=fix, at=_now(),
                    took=int((self.clock() - started) * 1000) if started else 0, devices=[])

    def _scan(self, quiet=False):
        started = self.clock()
        try:
            if not self.started_server:
                self.adb.start_server()
                self.started_server = True
            listed = self.adb.devices()
        except AdbMissing as exc:
            return self._failed("adb_missing", str(exc), exc.fix, started)
        except AdbTimeout as exc:
            return self._failed("timeout", str(exc), "ถอดสายมือถือแล้วเสียบใหม่ แล้วกดค้นหาเครื่องใหม่", started)
        except AdbError as exc:
            return self._failed("adb_failed", str(exc), "กดค้นหาเครื่องใหม่อีกครั้ง", started)
        serials = [serial for serial, _, _ in listed]
        self.typed = {s: seen for s, seen in self.typed.items() if s in serials}
        each = {item[0]: item if serials.count(item[0]) == 1 else (item[0], "same serial", item[2]) for item in listed}
        with ThreadPoolExecutor(max_workers=4) as pool:
            devices = list(pool.map(lambda item: self._one(*item, quiet), each.values()))
        devices += self._usb_only(serials)
        reason, fix = ("", "") if devices else NO_PHONE
        return dict(ok=True, code="ok", reason=reason, fix=fix, at=_now(),
                    took=int((self.clock() - started) * 1000), devices=devices)

    def _usb_only(self, adb_serials):
        try:
            waiting = usb_mod.unseen_by_adb(self.usb_lister(), adb_serials)
        except Exception:      # a hint must never cost the list
            return []
        found = []
        for phone in waiting:
            state = "no_debug_adb" if phone.has_adb_interface else "no_debug"
            device = _device(usb_mod.usb_key(phone.instance_id), state, phone.name, instance=phone.instance_id)
            device["state"] = "no_debug"
            device["checks"] = [check("usb", "pass", "Windows เห็นเครื่องนี้"),
                                check("adb", "fail", TEXT[state][0])]
            found.append(device)
        return found

    def _one(self, serial, raw, code, quiet=False):
        if raw != "device":
            state = _ADB_STATE.get(raw, "no_permission")
            device = _device(serial, state, code)
            device["checks"] = [check("usb", "pass", "เสียบอยู่"), check("adb", "fail", _ADB_TEXT[state])]
            return device
        if self.in_use(serial):
            return self._driven(serial, code)
        try:
            _, out, _ = self.adb.shell(serial, PROBE, timeout=PROBE_TIMEOUT)
        except AdbError as exc:
            device = _device(serial, "silent", code, reason="มือถือไม่ตอบคำถามของโปรแกรม · " + str(exc)[:120])
            device["checks"] = [check("usb", "pass", "เสียบอยู่"), check("adb", "pass", "อนุญาตแล้ว")]
            return device
        facts, checks, away = read_probe(out)
        typed = self.typed.get(serial) if quiet else None
        if not typed or typed["status"] != "pass":
            typed = self.typed[serial] = self._input(serial)
        state = "locked" if away else "no_input" if typed["status"] == "fail" else "ready"
        reason, fix = TEXT[away or state]
        device = _device(serial, state, facts.pop("model") or code, reason=reason, fix=fix, asleep=away == "asleep")
        device.update(facts)
        device["checks"] = [check("usb", "pass", "เสียบอยู่"), check("adb", "pass", "อนุญาตแล้ว"),
                            checks[0], typed, *checks[1:]]
        return device

    def _driven(self, serial, code):
        """A post holds this phone: it is there and unlocked, and nothing is asked of it."""
        known = next((d for d in (self.last or {}).get("devices", []) if d["serial"] == serial and d["checks"]), None)
        state = "no_input" if known and known["state"] == "no_input" else "ready"
        device = dict(known or _device(serial, state, code), state=state, reason=IN_USE, fix="", inUse=True, asleep=False)
        checks = [c for c in device["checks"] if c["key"] not in ("usb", "adb", "screen")]
        device["checks"] = [check("usb", "pass", "เสียบอยู่"), check("adb", "pass", "อนุญาตแล้ว"),
                            check("screen", "unknown", "ไม่ตรวจระหว่างมีงานใช้เครื่อง"), *checks]
        return device

    def _input(self, serial):
        try:
            return input_check(*self.adb.shell(serial, "input keyevent KEYCODE_UNKNOWN", timeout=INPUT_TIMEOUT))
        except AdbError as exc:
            return check("input", "unknown", "ยังตรวจไม่ได้ · " + str(exc)[:120])

    def screen(self, serial):
        return self.adb.screencap(serial)

    def close(self):
        self.closed = True
        self.adb.release()
