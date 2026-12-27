"""Typing THAI on the phone, through Triple Bot's own keyboard ("Triple Bot Input").

Ported from Triple Bot ``triple_bot_app/phone_ime.py`` (``ImeSession``, ``type_text``,
``release_stranded``, ``_ime_command``, the result codes). ``adb shell input text`` refuses anything
above U+007F, so Thai is committed by a keyboard with no keys: ``am broadcast`` carries the text as
base64 (it survives the Windows shell, the adb shell and Android's argument parser) and the
broadcast's result code is the receipt — 1 committed, 2 no field focused, 0 our keyboard is not the
selected one. Anything but 1 is a failure: a caption that silently did not land is the fault this
exists to end.

THE KEYBOARD ITSELF. Package ``net.triplegen.tbime``, one Java file targeting API 35, written and
signed in the Triple-Bot repo (source and build script: ``Triple-Bot/app/ime/``; signed APK:
``Triple-Bot/app/ime/dist/tb-ime.apk`` with its SHA-256 pin beside it). The sold package carries that
reviewed file as ``bin/ime/tb-ime.apk`` (put there by ``tools/ime_bundle.py``) and downloads nothing;
``apk_path`` uses it only when its SHA-256 equals ``APK_SHA256`` below (the
pin Triple Bot publishes in ``dist/manifest.json``). A phone Triple Bot already set up has the same
package and needs nothing.

WHEN IT IS INSTALLED: only by ``install(..., approved=Approval(...))``, from a person pressing the
button for that one phone while looking at it (a vendor's install page may need an answer on the
handset). A scan never installs, and a post never installs: a post that finds no keyboard stops
before anything is sent and says where to install it.

THE OPERATOR'S KEYBOARD COMES BACK. ``ImeSession`` remembers it, switches to ours, and puts theirs
back in ``finally`` — ``ime set <theirs>`` and ``ime disable <ours>`` as two separate steps, so one
that fails never skips the other. A phone left on a keyboard with no keys cannot be typed on, a
lock-screen password included; ``release_stranded`` puts right a phone a killed run left there.
"""
import base64
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import shlex

from .adb import first_line
from .input import InputRefused

APP = Path(__file__).resolve().parent.parent
PACKAGE = "net.triplegen.tbime"
IME_ID = "net.triplegen.tbime/.TbInputMethod"
ACTION_TEXT = "net.triplegen.tbime.TEXT"
ACTION_CLEAR = "net.triplegen.tbime.CLEAR"
RESULT_OK, RESULT_NO_FIELD = 1, 2
APK = APP / "bin" / "ime" / "tb-ime.apk"
APK_SHA256 = "9a77eaca993900cf333e0415a6ff2a3f32198b6835276923b6368356e5feb55d"   # Triple Bot dist/, v1
INSTALL_TIMEOUT = 120.0
TYPE_TRIES = 16          # `ime set` answers before the service is up; result 0 or 2 is waited out
TYPE_PAUSE_S = 0.5
_RESULT_RE = re.compile(r"result=(-?\d+)")
_COMPONENT = re.compile(r"[A-Za-z0-9_.]{1,150}/[A-Za-z0-9_.$]{1,150}")   # what the phone said its keyboard is

NOT_INSTALLED = ("ยังไม่มีตัวช่วยพิมพ์ไทยบนมือถือเครื่องนี้ จึงยังไม่ส่งคลิป · กดติดตั้งตัวช่วยพิมพ์ไทยที่หน้า "
                 "“เชื่อมต่อมือถือ” ขณะอยู่หน้าเครื่อง แล้วสั่งใหม่")
REFUSED = ("มือถือไม่ยอมสลับไปตัวช่วยพิมพ์ไทย · ColorOS/OPPO ให้ปิด “การตรวจสอบสิทธิ์” ในตัวเลือกสำหรับนักพัฒนา "
           "แล้วสั่งใหม่")


class ImeError(RuntimeError):
    """The keyboard could not carry the text. The message is Thai."""


class ImeRefused(ImeError):
    """The phone itself said no to our keyboard."""


@dataclass(frozen=True)
class Approval:
    """A person asked for the install on this one phone. Built only by the command behind the
    install button; nothing else in the program makes one."""
    serial: str
    by: str


def apk_path(path=APK):
    """The reviewed APK, or None when it is missing or not the pinned build."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return Path(path) if hashlib.sha256(data).hexdigest() == APK_SHA256 else None


_checked = {}


def shipped(path=None):
    """Does this program carry the reviewed APK? Hashed once per version of the file: the page asks often."""
    path = Path(path or APK)
    try:
        stat = path.stat()
    except OSError:
        return False
    mark = (str(path), stat.st_mtime_ns, stat.st_size)
    if mark not in _checked:
        _checked[mark] = apk_path(path) is not None
    return _checked[mark]


def installed(device):
    """Is our keyboard on this phone? None when the phone would not say. (``pm path`` exits 1 for a
    package that is not there; PhoneGone goes up to the caller.)"""
    rc, out, _ = device.shell(f"pm path {PACKAGE}")
    return "package:" in (out or "") if rc in (0, 1) else None


def install(device, approved, path=APK):
    """Install the keyboard on the phone a person approved. Returns the Thai sentence for the row."""
    if not isinstance(approved, Approval) or approved.serial != device.serial or not approved.by:
        raise ImeError("ติดตั้งตัวช่วยพิมพ์ไทยได้เฉพาะเมื่อกดติดตั้งเองที่เครื่องนี้")
    apk = apk_path(path)
    if apk is None:
        raise ImeError("ไม่พบไฟล์ตัวช่วยพิมพ์ไทยที่ตรวจแล้ว (bin\\ime\\tb-ime.apk) จึงไม่ติดตั้ง")
    rc, out, err = device.run("install", "-r", str(apk), timeout=INSTALL_TIMEOUT)
    said = f"{out}\n{err}"
    if rc != 0 or "Success" not in said:
        why = first_line(err) or first_line(out) or f"รหัส {rc}"
        if "INSTALL_FAILED_USER_RESTRICTED" in said:
            why = "เปิด “ติดตั้งผ่าน USB” ในตัวเลือกสำหรับนักพัฒนาก่อน"
        raise ImeError("ติดตั้งตัวช่วยพิมพ์ไทยไม่ผ่าน · " + why)
    return "ติดตั้งตัวช่วยพิมพ์ไทยแล้ว"


def _is_ours(component):
    return (component or "").strip().split("/", 1)[0] == PACKAGE


def current(device):
    return first_line(device.out("settings get secure default_input_method")).strip()


def _ime_command(device, command):
    rc, out, err = device.shell(command, timeout=15.0)
    said = f"{out or ''}\n{err or ''}"
    if "SecurityException" in said or "unknown input method" in said.casefold():
        raise ImeRefused(REFUSED)
    if rc != 0:
        raise ImeError("สลับไปตัวช่วยพิมพ์ไทยไม่ได้ · " + (first_line(err) or first_line(out) or f"รหัส {rc}"))
    return out or ""


def _restore_step(device, command):
    try:
        device.shell(command, timeout=15.0)
    except Exception:       # one restore step that fails must not stop the next one
        pass


def a_persons(component):
    """Is this a keyboard a phone can be given back: a component name, and not ours? Pure."""
    return isinstance(component, str) and bool(_COMPONENT.fullmatch(component)) and not _is_ours(component)


def _give_back(device, previous):
    if a_persons(previous):
        _restore_step(device, "ime set " + shlex.quote(previous))
    _restore_step(device, f"ime disable {IME_ID}")


def release_stranded(device, previous=""):
    """A phone an interrupted run left on our keyboard gets the person's own back (``previous``, from the phone's
    book), or whatever else it has. A keyboard they chose since is left alone. True only when the phone itself
    says ours is not the one in use. Never raises."""
    try:
        if _is_ours(current(device)):
            _give_back(device, previous)
            return not _is_ours(current(device))
        return True
    except Exception:
        return False


class ImeSession:
    """``with ImeSession(device):`` — our keyboard inside the block, the operator's after it. ``remember`` is
    told which one that was before anything is switched, for a run that is cut off in between."""

    def __init__(self, device, remember=lambda previous: None):
        self.device, self.previous, self.remember = device, "", remember

    def __enter__(self):
        try:
            self.previous = current(self.device)
        except InputRefused as exc:
            raise ImeError("อ่านคีย์บอร์ดที่มือถือใช้อยู่ไม่ได้ · " + str(exc)) from exc
        if self.previous in ("", "null"):
            self.previous = ""
        if a_persons(self.previous):
            self.remember(self.previous)
        try:
            _ime_command(self.device, f"ime enable {IME_ID}")
            said = _ime_command(self.device, f"ime set {IME_ID}")
        except BaseException:
            self.restore()
            raise
        if "selected" not in said:
            self.restore()
            raise ImeRefused(REFUSED)
        return self

    def __exit__(self, *exc):
        self.restore()

    def restore(self):
        _give_back(self.device, self.previous)


def _broadcast(device, action, *extras):
    out = device.out(" ".join(["am broadcast", "-a", action, *extras]))
    found = _RESULT_RE.search(out or "")
    return int(found.group(1)) if found else 0


def _when_ready(device, sleep, action, *extras):
    code = 0
    for _ in range(TYPE_TRIES):
        code = _broadcast(device, action, *extras)
        if code not in (0, RESULT_NO_FIELD):
            break
        sleep(TYPE_PAUSE_S)
    return code


def type_text(device, text, sleep):
    """Commit ``text`` into the focused field. Raises ImeError unless the keyboard said it did."""
    if not text:
        return
    b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
    code = _when_ready(device, sleep, ACTION_TEXT, "--es", "b64", b64)
    if code == RESULT_OK:
        return
    if code == RESULT_NO_FIELD:
        raise ImeError("ตัวช่วยพิมพ์ไทยพร้อม แต่ไม่มีช่องข้อความที่เลือกไว้ จึงไม่ได้พิมพ์")
    if code == 0:
        raise ImeError("ตัวช่วยพิมพ์ไทยไม่ตอบ จึงไม่ได้พิมพ์")
    raise ImeError(f"ตัวช่วยพิมพ์ไทยไม่รับข้อความ (รหัส {code})")


def clear_field(device, sleep):
    if _when_ready(device, sleep, ACTION_CLEAR) != RESULT_OK:
        raise ImeError("ล้างช่องข้อความไม่ได้")
