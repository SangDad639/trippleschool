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
"""
import base64
import ctypes as ct
import hashlib
import json
import os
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


class UpdateError(Exception):
    pass


def data_root():
    if os.getenv("VDO_ENG_DATA_DIR"):
        return Path(os.environ["VDO_ENG_DATA_DIR"])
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
    return dpapi_decrypt(saved["token"]), device


def check(token, device, current):
    """Release info, or None when this account gets no update (not signed in / not bought / none published)."""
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
    return info if isinstance(info, dict) and info.get("latest") else None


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
    if (staging / "VERSION").read_text(encoding="utf-8-sig").strip() != latest:
        raise UpdateError("รุ่นในไฟล์ไม่ตรงกับที่ประกาศ")


def install_requirements(requirements):
    """New packages go in BEFORE the new code does: a failure here leaves the installed version untouched."""
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                            "-r", str(requirements)], cwd=HERE, stdin=subprocess.DEVNULL,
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
        if str(rel.as_posix()) == CMD:
            target = target.with_name(CMD + ".next")
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, target)


def running():
    """True when Auto Motion Post already serves on its port (e.g. started with Windows)."""
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def update():
    if os.getenv("VDO_ENG_NO_UPDATE") == "1" or (HERE / "build.py").exists():
        return None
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
        install_requirements(staging / "requirements.txt")
        swap(staging, HERE)
    finally:
        zip_path.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
    print(f"อัปเดตเป็นรุ่น {info['latest']} แล้ว")
    return info["latest"]


def main():
    try:
        update()
    except Exception as e:  # never block opening the installed version
        print(f"ตรวจรุ่นใหม่ไม่สำเร็จ ({e}) จะเปิดรุ่นเดิมก่อน")
    from launch_guard import main as launch_current
    return launch_current(open_browser="--open" in sys.argv)


if __name__ == "__main__":
    sys.exit(main())
