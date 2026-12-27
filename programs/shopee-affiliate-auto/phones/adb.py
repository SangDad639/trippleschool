"""Talking to adb. Every parser is a pure function, so the tests need no phone.

Rules carried over from Triple Bot (``triple_bot_app/phone_adb.py``), each made against a real fault:

* Arguments go out as a list, never through a shell on this computer, and every device call names
  its serial. A serial comes from adb's own list and is checked against ``SERIAL`` before use.
* Our adb server listens on 15037, never 5037: a client of another version restarts the server it
  finds, and 5037 belongs to whatever Android tool the person also runs. Triple Bot uses 15037 with
  the same pinned adb build (``tools/adb_bundle.py``), so the two programs share one server instead of
  fighting over the phones. This program never kills or restarts that server.
* Only the adb this program ships, checked against its pinned hash, is used. An adb found on PATH may
  be another version, and starting it would restart the server under Triple Bot mid-post.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading

APP = Path(__file__).resolve().parent.parent
SERVER_PORT = int(os.environ.get("SHOPEE_AUTO_ADB_PORT", "") or 15037)
FOLDER = APP / "bin" / "adb"
STAMP = "bundle.json"
SERIAL = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
DEVICES_TIMEOUT = 15.0
SHELL_TIMEOUT = 12.0

MISSING = "ไม่พบเครื่องมือ ADB ของโปรแกรม จึงยังตรวจมือถือไม่ได้"
MISSING_FIX = "ปิดโปรแกรม แล้วเปิดไฟล์ติดตั้งอีกครั้งเพื่อติดตั้งทับ ข้อมูลเดิมอยู่ครบ"
WRONG_BUILD = "ไฟล์ ADB ในโฟลเดอร์ bin\\adb ไม่ตรงรุ่นที่รับรอง จึงไม่ใช้ เพื่อไม่ให้ไปรบกวนโปรแกรมอื่นที่ใช้มือถืออยู่"


class AdbError(RuntimeError):
    """An adb call that failed. The message is Thai and meant for the person."""


class AdbMissing(AdbError):
    def __init__(self, message=MISSING, fix=MISSING_FIX):
        super().__init__(message)
        self.fix = fix


class AdbTimeout(AdbError):
    """adb did not answer in time. Not the same news as a refusal."""


# ----- parsing (pure) -----------------------------------------------------------------------------

_DEVICE_LINE = re.compile(
    r"^(?P<serial>\S+)\s+(?P<state>device|offline|unauthorized|authorizing|recovery|sideload|bootloader"
    r"|no permissions\b.*?)(?:\s+(?P<rest>.*))?$")
_KV = re.compile(r"(\w+):(\S+)")


def parse_devices(out):
    """``adb devices -l`` -> [(serial, raw state, model code)]. Banners and chatter are skipped,
    never guessed at: an error line must never be counted as a phone."""
    found = []
    for raw in (out or "").splitlines():
        line = raw.strip()
        if not line or line.lower().startswith(("list of devices", "* daemon", "adb server")):
            continue
        match = _DEVICE_LINE.match(line)
        if not match or not SERIAL.match(match["serial"]):
            continue
        state = match["state"].strip()
        state = "no permissions" if state.startswith("no permissions") else state
        model = dict(_KV.findall(match["rest"] or "")).get("model", "").replace("_", " ").strip()
        found.append((match["serial"], state, model))
    return found


# The name a person reads on the phone, not adb's factory code ("23021RAAEG"). Best first; Samsung
# has none of these, which is what the brand fallback is for.
NAME_PROPS = ("ro.product.marketname", "ro.vendor.oplus.market.name", "ro.config.marketing_name",
              "ro.product.vendor.marketname", "ro.product.odm.marketname")
BRAND_PROP, MODEL_PROP, MANUFACTURER_PROP = "ro.product.brand", "ro.product.model", "ro.product.manufacturer"
ANDROID_PROP = "ro.build.version.release"
_PROPS = (*NAME_PROPS, BRAND_PROP, MODEL_PROP, MANUFACTURER_PROP, ANDROID_PROP)
PROPS_COMMAND = " ; ".join(f'echo "{p}=$(getprop {p})"' for p in _PROPS)
_PROP_LINE = re.compile(r"^(?P<key>[\w.]+)=(?P<value>.*)$")


def parse_props(out):
    props = {}
    for raw in (out or "").splitlines():
        match = _PROP_LINE.match(raw.strip())
        if match and match["value"].strip():
            props[match["key"]] = match["value"].strip()
    return props


def pick_name(props, fallback=""):
    for key in NAME_PROPS:
        if props.get(key, "").strip():
            return props[key].strip()[:60]
    model = (props.get(MODEL_PROP) or fallback).strip()
    brand = props.get(BRAND_PROP, "").strip()
    if brand and model and not model.lower().startswith(brand.lower()):
        return f"{brand.title()} {model}"[:60]
    return model[:60]


def without_serial(text, serial):
    """adb's own words may end up on the page, which is only ever shown the last four characters. Pure."""
    return text.replace(f"'{serial}'", f"'…{serial[-4:]}'") if serial else text


def first_line(out):
    """adb likes to put daemon chatter in front of a one-line answer."""
    for line in (out or "").splitlines():
        text = line.strip()
        if text and not text.lower().startswith(("* daemon", "adb server")):
            return text
    return ""


# ----- the binary ---------------------------------------------------------------------------------

_verified = {}
_verified_guard = threading.Lock()


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _matches_stamp(folder):
    """Every file the stamp lists is there and hashes as recorded (checked once per process)."""
    key = str(folder)
    with _verified_guard:
        if key in _verified:
            return _verified[key]
    try:
        files = json.loads((folder / STAMP).read_text("utf-8"))["files"]
        from tools.adb_bundle import pinned_files
        ok = files == pinned_files() and all(_sha256(folder / name) == digest for name, digest in files.items())
    except (OSError, ValueError, KeyError, TypeError):
        ok = False
    with _verified_guard:
        _verified[key] = ok
    return ok


def find_adb(folder=FOLDER):
    """The adb to run. Raises AdbMissing with what to do about it."""
    override = os.environ.get("SHOPEE_AUTO_ADB", "").strip()
    if override:
        if Path(override).is_file():
            return override
        raise AdbMissing(f"ไม่พบ ADB ที่ตั้งไว้ใน SHOPEE_AUTO_ADB ({override})")
    exe = Path(folder) / ("adb.exe" if os.name == "nt" else "adb")
    if not exe.is_file():
        raise AdbMissing()
    if not _matches_stamp(Path(folder)):
        raise AdbMissing(WRONG_BUILD, MISSING_FIX)
    return str(exe)


def _no_window():
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


# ----- running it ---------------------------------------------------------------------------------

class Adb:
    """One adb binary and server port. ``runner`` is injectable so tests never start a process."""

    def __init__(self, exe=None, port=SERVER_PORT, runner=None, folder=FOLDER):
        self.exe, self.port, self.folder = exe, port, Path(folder)
        self.runner = runner or subprocess.run
        self.slot = None

    def binary(self):
        return self.exe or find_adb(self.folder)

    def run(self, *args, serial="", timeout=SHELL_TIMEOUT, text=True):
        argv = [self.binary(), "-P", str(self.port)]
        if serial:
            if not SERIAL.match(serial):
                raise AdbError("รหัสเครื่องไม่ถูกต้อง")
            argv += ["-s", serial]
        argv += list(args)
        try:
            done = self.runner(argv, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                               **_no_window())
        except subprocess.TimeoutExpired:
            raise AdbTimeout(f"มือถือหรือ ADB ไม่ตอบภายใน {timeout:.0f} วินาที") from None
        except OSError as exc:
            raise AdbMissing(f"เปิด ADB ไม่สำเร็จ · {exc}") from None
        out, err = done.stdout or b"", done.stderr or b""
        if text:
            out, err = out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
            err = without_serial(err, serial)
        return done.returncode or 0, out, err

    def start_server(self):
        """Idempotent: an adb server already on this port (ours or Triple Bot's) is left as it is."""
        self.binary()           # nothing is claimed for an adb that is not there
        self._claim()
        rc, _, err = self.run("start-server", timeout=30.0)
        if rc != 0:
            raise AdbError("เปิด ADB ไม่สำเร็จ · " + (first_line(err) or "ไม่ทราบสาเหตุ"))

    def devices(self):
        rc, out, err = self.run("devices", "-l", timeout=DEVICES_TIMEOUT)
        if rc != 0:
            raise AdbError("อ่านรายชื่อมือถือไม่สำเร็จ · " + (first_line(err) or "ADB ไม่ตอบ"))
        return parse_devices(out)

    def shell(self, serial, command, timeout=SHELL_TIMEOUT):
        """``command`` is built here from literals only; nothing from the screen reaches it."""
        return self.run("shell", command, serial=serial, timeout=timeout)

    def screencap(self, serial, timeout=10.0):
        rc, out, err = self.run("exec-out", "screencap", "-p", serial=serial, timeout=timeout, text=False)
        if rc != 0 or not out.startswith(b"\x89PNG\r\n\x1a\n"):
            said = [without_serial(part[:400].decode("utf-8", "replace"), serial) for part in (err, out)]
            reason = first_line(said[0]) or first_line(said[1])
            raise AdbError("ดึงภาพหน้าจอไม่สำเร็จ" + (" · " + reason if reason else ""))
        return out

    # Triple Bot reaps the shared server when the last of ITS processes leaves, counting PID files in
    # this folder. Leaving ours there keeps it from killing the server while this program uses it.
    def _claim(self):
        if self.slot or self.runner is not subprocess.run:       # no adb is really run: no server to keep
            return
        try:
            folder = Path(tempfile.gettempdir()) / f"triplebot-adb-{self.port}"
            folder.mkdir(parents=True, exist_ok=True)
            self.slot = folder / f"{os.getpid()}.pid"
            self.slot.write_text(str(os.getpid()), encoding="utf-8")
        except OSError:
            self.slot = None

    def release(self):
        """Drop the claim. The server itself keeps running for whoever else uses it."""
        if self.slot:
            try:
                self.slot.unlink()
            except OSError:
                pass
            self.slot = None
