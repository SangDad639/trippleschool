"""Triple School account + self-update for MV Studio.

Everyone installs the same free app. The user logs in with their Triple School account (POST /api/mvstudio/auth/login);
the server says whether the account owns the full edition (the "mv-studio" course). Two update channels, both served by
the school backend as {latest, url (presigned S3, 1 h), sha256, size}:
  /version/app  the app itself (any logged-in account)   zip entries "MV Studio/..."  -> this folder
  /version/pro  the full-edition pack (buyers only, 403)  zip entries "pro/..."        -> this folder/pro
User data is never touched by an update: .env (KIE key), .account.json, .venv, projects/, library/, bin/.

  py tools/cloud.py status | login <email> <password> | logout | sync
"""
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = os.environ.get("MVSTUDIO_API", "https://backend-production-0eef4.up.railway.app").rstrip("/") + "/api/mvstudio"
ACCOUNT_FILE = ROOT / ".account.json"
APP_VERSION_FILE = ROOT / "VERSION"
PRO_DIR = ROOT / "pro"
PRO_VERSION_FILE = PRO_DIR / "VERSION"
APP_TOP = "MV Studio/"  # top folder inside the app zip
KEEP_IN_ROOT = {".env", ".account.json", ".venv", "projects", "library", "bin", "pro", "build"}
KEEP_IN_PRO = {"bin"}  # yt-dlp download cache of pro/tools/fetch_ref.py
TIMEOUT = 20
DOWNLOAD_TIMEOUT = 120


class CloudError(Exception):
    def __init__(self, message, code="", status=0):
        super().__init__(message)
        self.code, self.status = code, status


# ---------- local state ----------

def read_version(f):
    try:
        return f.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def version_tuple(v):
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return ()


def is_newer(latest, current):
    return bool(latest) and version_tuple(latest) > version_tuple(current or "0")


def load_account():
    try:
        acc = json.loads(ACCOUNT_FILE.read_text(encoding="utf-8"))
        return acc if acc.get("token") else None
    except (OSError, ValueError):
        return None


def save_account(acc):
    ACCOUNT_FILE.write_text(json.dumps(acc, ensure_ascii=False, indent=1), encoding="utf-8")


def device_id():
    """Stable per-machine id (sha256 of the Windows MachineGuid, like Triple Idol); random id as a fallback."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as k:
            guid = winreg.QueryValueEx(k, "MachineGuid")[0]
        return hashlib.sha256(guid.encode()).hexdigest()[:32]
    except (ImportError, OSError):
        acc = load_account() or {}
        return acc.get("device_id") or uuid.uuid4().hex


def has_pro():
    return (PRO_DIR / "PRO.md").exists()


# ---------- HTTP ----------

def request(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json", "X-Device-Id": device_id(), "X-App-Platform": "win-x64",
               "X-App-Version": read_version(APP_VERSION_FILE)}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read() or b"{}")
        except ValueError:
            err = {}
        raise CloudError(err.get("error") or f"เซิร์ฟเวอร์ตอบ {e.code}", err.get("code", ""), e.code) from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise CloudError("ต่ออินเทอร์เน็ต/เซิร์ฟเวอร์ Triple School ไม่ได้", "OFFLINE") from e


def _remember(token, user):
    acc = {"token": token, "email": user.get("email", ""), "edition": user.get("edition", "free"),
           "device_id": device_id(), "checked": datetime.datetime.now().isoformat(timespec="seconds")}
    save_account(acc)
    return acc


def login(email, password):
    res = request("POST", "/auth/login", {"email": email.strip(), "password": password, "device_id": device_id()})
    return _remember(res["token"], res.get("user") or {})


def logout():
    acc = load_account()
    if acc:
        try:
            request("POST", "/auth/logout", {}, acc["token"])
        except CloudError:
            pass  # logging out locally must always work
    ACCOUNT_FILE.unlink(missing_ok=True)


def refresh():
    """Renew the token and re-read the edition. Returns the account, or None when the user must log in again.
    Offline keeps the saved account so the app still works without internet."""
    acc = load_account()
    if not acc:
        return None
    try:
        res = request("POST", "/auth/refresh", {}, acc["token"])
    except CloudError as e:
        if e.status == 401:  # expired, or DEVICE_CHANGED (logged in on another machine)
            ACCOUNT_FILE.unlink(missing_ok=True)
            return None
        return acc
    return _remember(res.get("token") or acc["token"], res.get("user") or {})


# ---------- updates ----------

def channel(name, token):
    """{latest, url, sha256, size} of a channel, or None (no release yet / not purchased)."""
    try:
        info = request("GET", f"/version/{name}", token=token)
    except CloudError as e:
        if e.code == "NOT_PURCHASED" or e.status == 403:
            return None
        raise
    return info if info.get("latest") and info.get("url") else None


def download(info):
    fd, tmp = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    h = hashlib.sha256()
    with urllib.request.urlopen(info["url"], timeout=DOWNLOAD_TIMEOUT) as r, open(tmp, "wb") as out:
        for chunk in iter(lambda: r.read(1 << 20), b""):
            h.update(chunk)
            out.write(chunk)
    if info.get("sha256") and h.hexdigest().lower() != info["sha256"].lower():
        os.unlink(tmp)
        raise CloudError("ไฟล์อัปเดตเสียระหว่างดาวน์โหลด (sha256 ไม่ตรง) ลองใหม่อีกครั้ง", "BAD_HASH")
    return Path(tmp)


def safe_members(z, prefix):
    """(member, relative path) under prefix, refusing absolute paths and '..' (zip-slip)."""
    for m in z.infolist():
        if m.is_dir() or not m.filename.startswith(prefix):
            continue
        rel = Path(m.filename[len(prefix):])
        if rel.is_absolute() or ".." in rel.parts or not rel.parts:
            raise CloudError("ไฟล์อัปเดตผิดรูปแบบ", "BAD_ZIP")
        yield m, rel


def extract(zip_path, prefix, dest, keep):
    with zipfile.ZipFile(zip_path) as z:
        members = list(safe_members(z, prefix))
        if not members:
            raise CloudError("ไฟล์อัปเดตว่างเปล่า", "BAD_ZIP")
        for m, rel in members:
            if rel.parts[0] in keep:
                continue
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)


def apply_app(zip_path):
    extract(zip_path, APP_TOP, ROOT, KEEP_IN_ROOT)


def apply_pro(zip_path):
    """Replace pro/ with the new pack (old files removed, pro/bin kept)."""
    if PRO_DIR.exists():
        for child in PRO_DIR.iterdir():
            if child.name in KEEP_IN_PRO:
                continue
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    PRO_DIR.mkdir(exist_ok=True)
    extract(zip_path, "pro/", PRO_DIR, KEEP_IN_PRO)


def run_installer():
    """Re-install skills (new paths/text) and any new Python packages into this app's venv."""
    r = subprocess.run([sys.executable, str(ROOT / "install.py"), "--update"], cwd=ROOT)
    if r.returncode != 0:
        raise CloudError("ติดตั้งอัปเดตไม่สำเร็จ ลองรัน install.bat ใหม่", "INSTALL_FAILED")


def sync(include_app=True, log=print):
    """Bring the app (and the pro pack, for buyers) up to date. Returns {"app": ver|None, "pro": ver|None}."""
    acc = refresh()
    done = {"app": None, "pro": None}
    if not acc:
        return done
    token = acc["token"]
    if include_app:
        info = channel("app", token)
        if info and is_newer(info["latest"], read_version(APP_VERSION_FILE)):
            log(f"กำลังอัปเดต MV Studio เป็นเวอร์ชัน {info['latest']} ...")
            z = download(info)
            try:
                apply_app(z)
            finally:
                z.unlink(missing_ok=True)
            done["app"] = info["latest"]
    if acc.get("edition") == "full":
        info = channel("pro", token)
        if info and (not has_pro() or is_newer(info["latest"], read_version(PRO_VERSION_FILE))):
            log(f"กำลังติดตั้งตัวเต็ม เวอร์ชัน {info['latest']} ...")
            z = download(info)
            try:
                apply_pro(z)
            finally:
                z.unlink(missing_ok=True)
            done["pro"] = info["latest"]
    if done["app"] or done["pro"]:
        run_installer()
    return done


def status():
    acc = load_account() or {}
    return {"loggedIn": bool(acc), "email": acc.get("email", ""), "edition": acc.get("edition", "free"),
            "pro": has_pro(), "version": read_version(APP_VERSION_FILE), "proVersion": read_version(PRO_VERSION_FILE)}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    try:
        if cmd == "login" and len(sys.argv) == 4:
            print(json.dumps(login(sys.argv[2], sys.argv[3]) and status(), ensure_ascii=False))
        elif cmd == "logout":
            logout()
            print("logged out")
        elif cmd == "sync":
            print(json.dumps(sync(), ensure_ascii=False))
        else:
            print(json.dumps(status(), ensure_ascii=False))
    except CloudError as e:
        sys.exit(f"{e.code or 'ERROR'}: {e}")
