"""One phone, driven: shell commands that check their answer, taps, keys and ASCII text.

Ported from Triple Bot ``triple_bot_app/phone_input.py`` (``inject``, ``tap_px``, ``key``, ``text``,
``parse_current_size``, ``place_calibrated``, the INJECT_EVENTS help) and the unplug detection of
``phone_scrcpy.adb_unreachable``. Synchronous here: a queue worker thread runs one phone at a time.

Facts it leans on, measured by Triple Bot on real handsets:

* Every tap is a press: a zero-length ``input swipe`` of 150 ms, timed by the phone. ``input tap``
  is discarded by Shopee's media SDK on its primary buttons, and a hand-held DOWN/UP is read as a
  long press on the bottom tab bar.
* Every command's exit status is read. MIUI refuses ``INJECT_EVENTS`` until a second developer
  switch is on, and ignoring the status is how "nothing happened" had no sentence anywhere.
* ``input text`` is ASCII only. Thai goes through the keyboard in ``ime.py``, never through here.
* A node is pressed at its own pixels: uiautomator's bounds are already what ``input`` takes.

Every command is built here from literals and checked values. Nothing read off the screen is put
into a shell line except the numbers of a node's bounds.
"""
import re
import shlex

from .adb import AdbError, AdbTimeout, first_line

INJECT_DENIED = "INJECT_EVENTS"
INJECT_HELP = ("เครื่องนี้ไม่ยอมให้สั่งแตะ/พิมพ์จากคอม — เปิดสวิตช์ตัวที่สองบนมือถือ: ตัวเลือกสำหรับนักพัฒนา › "
               "“การแก้จุดบกพร่อง USB (การตั้งค่าความปลอดภัย)” แล้วเสียบสาย USB ใหม่")
KEYS = dict(back=4, home=3, enter=66, delete=67, menu=82, wakeup=224)
TAP_HOLD_MS = 150
GONE_WORDS = ("not found", "device offline", "no devices", "unauthorized", "device still authorizing",
              "closed", "protocol fault", "no emulators", "couldn't read from device", "connection reset")
GONE = "มือถือหลุดจากสาย USB หรือไม่ตอบ"
_CUR_SIZE_RE = re.compile(r"\bcur=(\d+)x(\d+)")
_DISPLAY_ID_RE = re.compile(r"Display: mDisplayId=(\d+)")
_SIZE_RE = re.compile(r"(?:Override|Physical) size:\s*(\d+)x(\d+)")
_DENSITY_RE = re.compile(r"(?:Override|Physical) density:\s*(\d+)")
CURRENT_SIZE_COMMAND = "dumpsys window displays | grep -E 'mDisplayId=|cur='"
EDGE_FRACTION = 0.15


class PhoneGone(AdbError):
    """adb itself says the phone is not there (unplugged, offline, no answer)."""


class InputRefused(AdbError):
    """The phone ran the command and said no."""


def gone_reason(rc, err):
    """adb's own words that the phone left, or "". Pure."""
    said = (err or "").lower()
    if rc != 0 and said.startswith(("error:", "adb: error:")) and any(w in said for w in GONE_WORDS):
        return GONE + " · " + first_line(err)[:120]
    return ""


def parse_current_size(out):
    display = ""
    for line in (out or "").splitlines():
        heading = _DISPLAY_ID_RE.search(line)
        if heading:
            display = heading.group(1)
        cur = _CUR_SIZE_RE.search(line)
        if cur and display in ("", "0") and int(cur.group(1)) > 0 and int(cur.group(2)) > 0:
            return int(cur.group(1)), int(cur.group(2))
    return None


def parse_size(out):
    found = _SIZE_RE.findall(out or "")
    return (int(found[-1][0]), int(found[-1][1])) if found else None


def parse_density(out):
    found = _DENSITY_RE.findall(out or "")
    return int(found[-1]) if found and int(found[-1]) > 0 else None


def to_device(x, y, size):
    w, h = size
    return (int(round(min(max(x, 0.0), 1.0) * max(w - 1, 0))), int(round(min(max(y, 0.0), 1.0) * max(h - 1, 0))))


def place_calibrated(point, size, dpi, measured_on):
    """A calibrated point (a fraction of the screen it was measured on) on THIS screen. Near the top
    or a side it keeps its distance in dp from that edge; never the bottom. Pure."""
    w, h = size
    w0, h0, dpi0 = measured_on
    fx, fy = point
    if (w, h) == (w0, h0) or not dpi or dpi0 <= 0:
        return to_device(fx, fy, size)
    k = dpi / dpi0
    x, y = to_device(fx, fy, size)
    if fx >= 1.0 - EDGE_FRACTION:
        x = round((w - 1) - (1.0 - fx) * (w0 - 1) * k)
    elif fx <= EDGE_FRACTION:
        x = round(fx * (w0 - 1) * k)
    if fy <= EDGE_FRACTION:
        y = round(fy * (h0 - 1) * k)
    return min(max(x, 0), max(w - 1, 0)), min(max(y, 0), max(h - 1, 0))


class Device:
    """``adb`` is a ``phones.adb.Adb``; ``serial`` was checked against adb's own list."""

    def __init__(self, adb, serial):
        self.adb, self.serial = adb, serial
        self.commands = 0

    def run(self, *args, timeout=20.0):
        """(rc, out, err). Raises PhoneGone when adb says the phone left or never answered."""
        self.commands += 1
        try:
            rc, out, err = self.adb.run(*args, serial=self.serial, timeout=timeout)
        except AdbTimeout as exc:
            raise PhoneGone(GONE + " · " + str(exc)) from None
        gone = gone_reason(rc, err)
        if gone:
            raise PhoneGone(gone)
        return rc, out, err

    def shell(self, command, timeout=20.0):
        return self.run("shell", command, timeout=timeout)

    def out(self, command, timeout=20.0):
        """The command's output; raises InputRefused when it failed on the phone."""
        rc, out, err = self.shell(command, timeout)
        if rc != 0:
            raise InputRefused(first_line(err) or first_line(out) or f"รหัส {rc}")
        return out

    def inject(self, command, timeout=20.0):
        rc, out, err = self.shell(command, timeout)
        if rc == 0:
            return
        if INJECT_DENIED in (err or "") or INJECT_DENIED in (out or ""):
            raise InputRefused(INJECT_HELP)
        raise InputRefused(first_line(err) or first_line(out) or f"เครื่องไม่รับคำสั่ง (รหัส {rc})")

    def tap_px(self, x, y):
        px, py = max(int(x), 0), max(int(y), 0)
        self.inject(f"input swipe {px} {py} {px} {py} {TAP_HOLD_MS}")

    def tap(self, node):
        self.tap_px(*node.center)

    def key(self, name):
        code = KEYS.get(name)
        if code is None:
            raise InputRefused(f"ปุ่มนี้ใช้ไม่ได้: {name}")
        self.inject(f"input keyevent {code}")

    def text(self, value):
        """ASCII only. Refuses anything else rather than writing rubbish into a live post."""
        value = str(value or "")
        if not value:
            return
        if not value.isascii() or any(c in value for c in "\r\n\t"):
            raise InputRefused("พิมพ์ผ่านคำสั่งนี้ได้เฉพาะภาษาอังกฤษบรรทัดเดียว")
        self.inject("input text " + shlex.quote(value), timeout=30.0)

    def size(self):
        """The screen as it is turned now; its natural size when the phone will not say."""
        for command, parse in ((CURRENT_SIZE_COMMAND, parse_current_size), ("wm size", parse_size)):
            try:
                size = parse(self.out(command))
            except InputRefused:
                size = None
            if size:
                return size
        raise InputRefused("อ่านขนาดหน้าจอของมือถือไม่ได้")

    def density(self):
        try:
            return parse_density(self.out("wm density"))
        except InputRefused:
            return None

    def tap_calibrated(self, point, measured_on):
        self.tap_px(*place_calibrated(point, self.size(), self.density(), measured_on))

    def keyboard_up(self):
        try:
            return "mInputShown=true" in self.out("dumpsys input_method | grep -m1 mInputShown")
        except InputRefused:
            return False

    def focus(self):
        """The focused window line of ``dumpsys window``, or ""."""
        try:
            return self.out("dumpsys window | grep -E 'mCurrentFocus'")
        except InputRefused:
            return ""

    def screencap(self):
        """PNG bytes. Raises PhoneGone when the phone left."""
        try:
            return self.adb.screencap(self.serial)
        except AdbTimeout as exc:
            raise PhoneGone(GONE + " · " + str(exc)) from None
        except AdbError as exc:
            if any(w in str(exc).lower() for w in GONE_WORDS):
                raise PhoneGone(GONE + " · " + str(exc)) from None
            raise
