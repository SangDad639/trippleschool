"""Open Auto Motion Post, updating it first when Triple School has a newer release (like MV Studio).

  VDO ENG Post.cmd and the start-with-Windows shortcut run this instead of start.py.

1. Read the signed-in account (desktop-account/account.json, written by desktop_auth.py).
2. GET /api/programs/vdo-eng-post/version  -> {latest, url (presigned zip), sha256, ...}.
3. Newer than VERSION: download, check sha256, unpack into build/staging (zip entries
   "vdo-eng-post/...", every name checked; .venv, build/ and the local runtime override are never
   shipped over). The staged VERSION must equal the announced one.
4. pip install the staged requirements, and only then move the files in, VERSION last: a failure
   before that leaves the installed version as it was, one during the swap is redone on the next
   open. Customer data lives in %LOCALAPPDATA%\\TripleSchool\\VdoEngPost and is never touched.
5. Run start.py from the files now on disk. While Auto Motion Post already runs (started with
   Windows), nothing is updated in place. The guard reuses the same build or replaces a verified idle older build.

Any failure only prints a Thai line and opens the version already installed. A source checkout
(build.py beside this file) never updates itself; neither does VDO_ENG_NO_UPDATE=1.
This file imports no program module: start.py must load the new files, not ones cached here.

Two ways 0.3.6 installs kept customers off updates, both repaired here on every open:
  * its start-with-Windows shortcut ran start.py directly, so the app was already running (and
    never updated) by the time the customer clicked the icon. start.py now hands itself to this
    file unless VDO_ENG_LAUNCHED is set, and fix_shortcuts() points that shortcut here.
  * a customer who unpacked a newer zip into another folder kept icons that open the old copy.
    fix_shortcuts() repoints Auto Motion shortcuts that open an older copy elsewhere.
"In-app" updates: start.py offers a restart; it launches this file with VDO_ENG_RESTART=1, which
waits for the old server to let go of the port before updating.

A Mac gets the same zip and the same steps. "VDO ENG Post.command" opens it, and mac_env.py and
mac_secrets.py hold what differs (the data folder, the saved login). A release made without the Mac
files is not installed there. That opener checks the program between the update and the opening, so
it runs this file twice: --update, then --open --no-update.
"""
import base64
import ctypes as ct
import hashlib
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
API = (os.getenv("VDO_ENG_API", "https://be-production-0eef4.up.railway.app").rstrip("/")
       + "/api/programs/vdo-eng-post/version")
PREFIX = "vdo-eng-post/"
KEEP = {".venv", "build", "install.log", "triple-viral-app.local.txt"}  # compared lower-case (NTFS)
CMD = "VDO ENG Post.cmd"  # cmd.exe is reading this file while we run: written beside it, swapped on next open
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
PORT = 8863  # start.py's fixed port
CHECK_TIMEOUT = 10
DOWNLOAD_TIMEOUT = 300
PIP_TIMEOUT = 900
SHA256_HEX = 64
RESTART_WAIT_S = 60  # an in-app restart: how long the old server may take to free the port
SHORTCUT_TIMEOUT = 30
APP_FILES = ("VERSION", "start.py", CMD)  # a folder holding these is an Auto Motion Post copy
RUNNABLE = {".command", ".sh"}  # a Mac opens these only with the right to run
NOT_FOR_MAC = "not-for-mac.txt"  # in build/: sha256 of the release this Mac found to have no Mac files


class UpdateError(Exception):
    pass


def beside(name):
    """A helper of this folder, not kept in sys.modules: after an update the new release loads its own."""
    spec = importlib.util.spec_from_file_location("launch_" + name, HERE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def data_root():
    if os.getenv("VDO_ENG_DATA_DIR"):
        return Path(os.environ["VDO_ENG_DATA_DIR"])
    if sys.platform == "darwin":
        return beside("mac_env").DATA_ROOT
    return Path(os.getenv("LOCALAPPDATA", Path.home())) / "TripleSchool" / "VdoEngPost"


def version_tuple(text):
    try:
        return tuple(int(x) for x in str(text).strip().split("."))
    except ValueError:
        return ()


def is_newer(latest, current):
    return bool(version_tuple(latest)) and version_tuple(latest) > version_tuple(current)


def dpapi_decrypt(value):
    """Same Windows DPAPI scope as providers.secret(value, True); copied so no program module is imported."""
    class Blob(ct.Structure):
        _fields_ = [("size", ct.c_uint32), ("ptr", ct.c_void_p)]
    raw = base64.b64decode(value)
    buf = ct.create_string_buffer(raw)
    src, dst = Blob(len(raw), ct.addressof(buf)), Blob()
    if not ct.windll.crypt32.CryptUnprotectData(ct.byref(src), None, None, None, None, 1, ct.byref(dst)):
        raise UpdateError("เปิดข้อมูลบัญชีไม่ได้")
    try:
        return ct.string_at(dst.ptr, dst.size).decode()
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(dst.ptr))


def open_login(value):
    """The saved token, sealed by providers.secret(): with DPAPI on Windows, the Keychain on a Mac."""
    if sys.platform != "darwin":
        return dpapi_decrypt(value)
    try:
        return beside("mac_secrets").decrypt(value)
    except ValueError as exc:
        raise UpdateError(str(exc)) from None


def account():
    """(token, device id) of the signed-in Triple School account, or None before the first sign-in."""
    folder = data_root() / "desktop-account"
    try:
        saved = json.loads((folder / "account.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not saved.get("token"):
        return None
    try:
        device = json.loads((folder / "device.json").read_text(encoding="utf-8-sig")).get("id", "")
    except (OSError, ValueError):
        device = ""
    return open_login(saved["token"]), device


def check(token, device, current):
    """Release info, or None when this account gets no update (not signed in / not bought / none published)."""
    # One zip serves Windows and the Mac, and Triple School lists it under Windows' name.
    req = urllib.request.Request(API, headers={
        "Authorization": "Bearer " + token, "X-App-Version": current,
        "X-App-Platform": "win-x64", "X-Device-Id": device})
    try:
        with urllib.request.urlopen(req, timeout=CHECK_TIMEOUT) as r:
            info = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return None
        raise UpdateError(f"Triple School ตอบรหัส {e.code}") from None
    if not isinstance(info, dict) or not info.get("latest") or not_for_mac(info.get("sha256")):
        return None
    return info


def not_for_mac(sha256):
    """True once this Mac has refused that very file: it is neither offered nor downloaded again."""
    try:
        return (HERE / "build" / NOT_FOR_MAC).read_text(encoding="utf-8") == sha256
    except OSError:
        return False


def download(info, target):
    url, expected = info.get("url"), str(info.get("sha256") or "").lower()
    if not isinstance(url, str) or not url.startswith("https://"):
        raise UpdateError("ลิงก์รุ่นใหม่ไม่ถูกต้อง")
    if len(expected) != SHA256_HEX:
        raise UpdateError("รุ่นใหม่ไม่มีรหัสตรวจไฟล์")
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT) as r, open(target, "wb") as out:
        for chunk in iter(lambda: r.read(1 << 20), b""):
            digest.update(chunk)
            out.write(chunk)
    if digest.hexdigest() != expected:
        target.unlink(missing_ok=True)
        raise UpdateError("ไฟล์รุ่นใหม่เสียระหว่างดาวน์โหลด (sha256 ไม่ตรง)")


def safe_name(name):
    """A plain relative path: no backslash, drive or stream colon, empty/'.'/'..' part or device name."""
    parts = name.split("/")
    return ("\\" not in name and ":" not in name and not name.startswith("/")
            and all(p not in ("", ".", "..") and p.split(".")[0].upper() not in RESERVED for p in parts))


def members(z):
    """(member, relative path) of every file under PREFIX; refuses anything that could land outside (zip-slip)."""
    out = []
    for m in z.infolist():
        if m.is_dir() or not m.filename.startswith(PREFIX):
            continue
        name = m.filename[len(PREFIX):]
        if not safe_name(name):
            raise UpdateError("ไฟล์รุ่นใหม่ผิดรูปแบบ")
        out.append((m, PurePosixPath(name)))
    names = {str(rel) for _, rel in out}
    if not {"VERSION", "start.py", "launch.py"} <= names:
        raise UpdateError("ไฟล์รุ่นใหม่ไม่ครบ")
    return out


def inside(path, root):
    return path.resolve().is_relative_to(root.resolve())


def stage(zip_path, staging, latest):
    """Unpack the release into staging (never the live folder). Its VERSION must be the one announced."""
    shutil.rmtree(staging, ignore_errors=True)
    with zipfile.ZipFile(zip_path) as z:
        files = members(z)
        if z.testzip() is not None:
            raise UpdateError("ไฟล์รุ่นใหม่เสีย")
        for m, rel in files:
            if rel.parts[0].lower() in KEEP:
                continue
            target = staging / Path(*rel.parts)
            if not inside(target, staging):
                raise UpdateError("ไฟล์รุ่นใหม่ผิดรูปแบบ")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(m))
            if sys.platform == "darwin" and target.suffix in RUNNABLE:
                target.chmod(0o755)
    if (staging / "VERSION").read_text(encoding="utf-8-sig").strip() != latest:
        raise UpdateError("รุ่นในไฟล์ไม่ตรงกับที่ประกาศ")


def install_requirements(requirements):
    """New packages go in BEFORE the new code does: a failure here leaves the installed version untouched."""
    try:
        # A Mac: only ready-made packages, as in mac_setup.py.
        ready_made = ["--only-binary=:all:"] if sys.platform == "darwin" else []
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                            *ready_made, "-r", str(requirements)], cwd=HERE, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=PIP_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise UpdateError("ติดตั้งส่วนเสริมของรุ่นใหม่นานเกินไป") from None
    if r.returncode != 0:
        raise UpdateError("ติดตั้งส่วนเสริมของรุ่นใหม่ไม่สำเร็จ")


def swap(staging, dest):
    """Move every staged file into dest, VERSION last: an interrupted swap keeps the old VERSION, so the
    next open downloads and applies the release again. The .cmd waits beside itself (see CMD)."""
    files = sorted((p for p in staging.rglob("*") if p.is_file()), key=lambda p: p.name == "VERSION")
    for src in files:
        rel = src.relative_to(staging)
        target = dest / rel
        if str(rel.as_posix()) == CMD and sys.platform != "darwin":
            target = target.with_name(CMD + ".next")
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, target)


def running():
    """True when Auto Motion Post already serves on its port (e.g. started with Windows)."""
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def wait_for_port(seconds=RESTART_WAIT_S, sleep=None):
    """After an in-app restart the old server is still shutting down: give it time to free the port."""
    import time
    sleep = sleep or time.sleep
    for _ in range(int(seconds * 2)):
        if not running():
            return True
        sleep(0.5)
    return False


def updates_enabled():
    return os.getenv("VDO_ENG_NO_UPDATE") != "1" and not (HERE / "build.py").exists()


def app_version(folder):
    """The version of an Auto Motion Post copy in folder, or None when folder is not one."""
    try:
        folder = Path(folder)
        if not all((folder / name).is_file() for name in APP_FILES):
            return None
        return (folder / "VERSION").read_text(encoding="utf-8-sig").strip()
    except (OSError, ValueError):
        return None


def _same(a, b):
    try:
        return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))
    except (OSError, ValueError):
        return False


PYTHONS = {"python.exe", "pythonw.exe"}
SCRIPTS = {"start.py", "launch.py"}


def _folders(link):
    """The Auto Motion Post copy a shortcut launches, as [folder], else [].

    Only launchers count: the copy's VDO ENG Post.cmd, or a python running its start.py/launch.py.
    A shortcut to any other file inside a copy (a guide, an export) is not ours to change."""
    target = Path(link.get("target") or "")
    if target.name.lower() == CMD.lower():
        folder = target.parent
    elif target.name.lower() in PYTHONS:
        scripts = [Path(a) for a in re.findall(r'"([^"]+)"', link.get("args") or "")
                   if Path(a).name.lower() in SCRIPTS]
        if not scripts:
            return []
        folder = scripts[0].parent
    else:
        return []
    return [folder] if app_version(folder) is not None else []


def plan_shortcuts(links, here, version_of=None):
    """New (target, args, workdir) for each shortcut that should open the copy in here.

    links: [{path, kind: startup|desktop, target, args, workdir}]. A shortcut is changed only when it
    opens an Auto Motion Post copy and either that copy is elsewhere and not newer than here, or it is
    a start-with-Windows shortcut that runs start.py directly (skipping the updater)."""
    version_of = version_of or app_version
    mine = version_of(here)
    if mine is None:
        return []
    pythonw = Path(here) / ".venv" / "Scripts" / "pythonw.exe"
    plans = []
    for link in links:
        folders = _folders(link)
        if not folders:
            continue
        folder = folders[0]
        elsewhere = not _same(folder, here)
        if elsewhere and version_tuple(version_of(folder) or "") >= version_tuple(mine):
            continue  # a copy elsewhere as new as this one keeps its icon (no tug of war)
        skips_updater = (link["kind"] == "startup"
                         and re.search(r'start\.py"?\s*$', link.get("args") or "", re.I) is not None)
        if not (elsewhere or skips_updater):
            continue
        if link["kind"] == "startup":
            if not pythonw.is_file():
                continue
            new = (str(pythonw), f'"{Path(here) / "launch.py"}"', str(here))
        else:
            new = (str(Path(here) / CMD), "", str(here))
        if (link.get("target"), link.get("args") or "", link.get("workdir")) != new:
            plans.append({"path": link["path"], "target": new[0], "args": new[1], "workdir": new[2]})
    return plans


_READ_LINKS = r"""
$ErrorActionPreference = 'Stop'
$sh = New-Object -ComObject WScript.Shell
$out = @()
foreach ($pair in @(@('startup', [Environment]::GetFolderPath('Startup')),
                    @('desktop', [Environment]::GetFolderPath('Desktop')),
                    @('desktop', [Environment]::GetFolderPath('CommonDesktopDirectory')))) {
  if (-not $pair[1] -or -not (Test-Path -LiteralPath $pair[1])) { continue }
  foreach ($f in Get-ChildItem -LiteralPath $pair[1] -Filter *.lnk -File) {
    try { $l = $sh.CreateShortcut($f.FullName) } catch { continue }
    $out += [pscustomobject]@{ path = $f.FullName; kind = $pair[0]; target = $l.TargetPath;
                              args = $l.Arguments; workdir = $l.WorkingDirectory }
  }
}
ConvertTo-Json -InputObject @($out) -Compress
"""

_WRITE_LINKS = r"""
$ErrorActionPreference = 'Stop'
$sh = New-Object -ComObject WScript.Shell
foreach ($p in (Get-Content -LiteralPath $env:VDO_LINK_PLAN -Raw -Encoding UTF8 | ConvertFrom-Json)) {
  try {
    $l = $sh.CreateShortcut($p.path); $l.TargetPath = $p.target; $l.Arguments = $p.args
    $l.WorkingDirectory = $p.workdir; $l.Save()
  } catch { }
}
"""


def _powershell(script, env=None):
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script],
                       capture_output=True, timeout=SHORTCUT_TIMEOUT, stdin=subprocess.DEVNULL,
                       env={**os.environ, **(env or {})},
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise UpdateError("อ่านหรือแก้ทางลัดไม่ได้")
    return r.stdout.decode("utf-8-sig", "replace")


def fix_shortcuts(today=None):
    """Point Auto Motion Post's icons and start-with-Windows shortcut at this copy (see module doc).
    Runs at most once a day per version: PowerShell costs a second or two on a slow PC."""
    import datetime
    if sys.platform != "win32" or not updates_enabled():
        return []
    stamp = f"{(HERE / 'VERSION').read_text(encoding='utf-8-sig').strip()} {today or datetime.date.today()}"
    marker = HERE / "build" / "shortcuts-checked.txt"
    try:
        if marker.read_text(encoding="utf-8") == stamp:
            return []
    except OSError:
        pass
    links = json.loads(_powershell(_READ_LINKS) or "[]")
    plans = plan_shortcuts([x for x in links if isinstance(x, dict) and x.get("path")], HERE)
    if plans:
        plan_file = HERE / "build" / "shortcuts.json"
        plan_file.parent.mkdir(parents=True, exist_ok=True)
        plan_file.write_text(json.dumps(plans, ensure_ascii=False), encoding="utf-8")
        try:
            _powershell(_WRITE_LINKS, {"VDO_LINK_PLAN": str(plan_file)})
        finally:
            plan_file.unlink(missing_ok=True)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(stamp, encoding="utf-8")
    return plans


LOCK_WAIT_S = 30 * 60  # another updater may be in pip (PIP_TIMEOUT) plus the download
LOCK_STALE_S = 60 * 60  # a lock older than this was left by a crash


class update_lock:
    """At login the start-with-Windows launch and an icon click can both start updating the same
    folder. The second waits for the first, then finds the update already done."""

    def __init__(self, path, wait=LOCK_WAIT_S, sleep=None):
        import time
        self.path, self.wait, self.sleep, self.time = path, wait, sleep or time.sleep, time.time

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = self.time() + self.wait
        while True:
            try:
                os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                try:
                    if self.time() - self.path.stat().st_mtime > LOCK_STALE_S:
                        self.path.unlink(missing_ok=True)
                        continue
                except OSError:
                    continue
                if self.time() >= deadline:
                    raise UpdateError("มีการอัปเดตอีกตัวค้างอยู่") from None
                self.sleep(1)

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)
        return False


def update():
    if not updates_enabled():
        return None
    with update_lock(HERE / "build" / "update.lock"):
        return _update()


def _update():
    if not API.startswith("https://"):
        raise UpdateError("ที่อยู่ตรวจรุ่นใหม่ต้องเป็น https")
    if running():  # files of a live server are never swapped; start.py just opens the running one
        return None
    signed_in = account()
    if not signed_in:
        return None
    current = (HERE / "VERSION").read_text(encoding="utf-8-sig").strip()
    info = check(*signed_in, current)
    if not info or not is_newer(info["latest"], current):
        return None
    print(f"กำลังอัปเดต Auto Motion Post เป็นรุ่น {info['latest']} ...")
    zip_path, staging = HERE / "build" / "update.zip", HERE / "build" / "staging"
    try:
        download(info, zip_path)
        stage(zip_path, staging, info["latest"])
        if sys.platform == "darwin" and not (staging / "mac_setup.py").is_file():
            (HERE / "build" / NOT_FOR_MAC).write_text(info["sha256"], encoding="utf-8")
            raise UpdateError(f"รุ่น {info['latest']} ยังใช้บน Mac ไม่ได้")
        install_requirements(staging / "requirements.txt")
        swap(staging, HERE)
    finally:
        zip_path.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
    print(f"อัปเดตเป็นรุ่น {info['latest']} แล้ว")
    return info["latest"]


def main():
    if sys.platform == "darwin":
        mac = beside("mac_env")
        if mac.sandboxed():
            print(mac.SANDBOX_NOTE)
            return mac.SANDBOX_EXIT
    if os.environ.pop("VDO_ENG_RESTART", None) == "1" and not wait_for_port():
        print("เวอร์ชั่นเดิมยังไม่ปิด จึงยังอัปเดตไม่ได้ ปิดโปรแกรมแล้วเปิดใหม่อีกครั้ง")
    if "--no-update" not in sys.argv:
        try:
            update()
        except Exception as e:  # never block opening the installed version
            print(f"ตรวจรุ่นใหม่ไม่สำเร็จ ({e}) จะเปิดรุ่นเดิมก่อน")
    if "--update" in sys.argv:
        return 0
    try:
        fix_shortcuts()
    except Exception as e:  # icons are a convenience: never block opening
        print(f"แก้ทางลัดไม่สำเร็จ ({e})")
    os.environ["VDO_ENG_LAUNCHED"] = "1"  # start.py (run by the guard): the updater already ran
    from launch_guard import main as launch_current
    # --no-browser: an AI that shows the page in its own window (AGENTS.md).
    return launch_current(open_browser="--open" in sys.argv and "--no-browser" not in sys.argv)


if __name__ == "__main__":
    sys.exit(main())
