"""Triple School account + self-update for MV Studio.

Everyone installs the same app. The user logs in with their Triple School account (POST /api/mvstudio/auth/login);
the server says whether that account may use MV Studio ("edition": "full", from the "mv-studio" course or a yearly
membership). Two update channels, both served by the school backend as {latest, url (presigned S3, 1 h), sha256, size}:
  /version/app  the app itself                          zip entries "MV Studio/..."  -> this folder
  /version/pro  the pro pack (accounts with access, 403) zip entries "pro/..."        -> this folder/pro
User data is never touched by an update: .env (KIE key), .account.json, .venv, projects/, library/, bin/.

  py tools/cloud.py status | login <email> <password> | logout | sync
"""
import base64
import datetime
import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import processutil as subprocess
import statusio
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRODUCTION = "https://be-production-0eef4.up.railway.app"
IS_DEV_COPY = (ROOT / "tests" / "harness.py").is_file()  # a repo checkout: releases never contain the tests (build.py)


def api_base(is_dev=IS_DEV_COPY):
    """MVSTUDIO_API picks another server (local test, staging) in a repo checkout only: installed copies always ask Triple School."""
    chosen = os.environ.get("MVSTUDIO_API") if is_dev else ""
    return (chosen or PRODUCTION).rstrip("/") + "/api/mvstudio"


API = api_base()
ACCOUNT_FILE = ROOT / ".account.json"
APP_VERSION_FILE = ROOT / "VERSION"
PRO_DIR = ROOT / "pro"
PRO_VERSION_FILE = PRO_DIR / "VERSION"
APP_TOP = "MV Studio/"  # top folder inside the app zip
KEEP_IN_ROOT = {".env", ".account.json", ".venv", "projects", "library", "bin", "pro", "build", "config.json", ".device_id",
                "feedback"}
KEEP_IN_PRO = {"bin"}  # yt-dlp download cache of pro/tools/fetch_ref.py
INSTALLED_MARK = ".installed"  # pro/.installed: the pack version whose packages and skills install.py finished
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
        acc = statusio.read(ACCOUNT_FILE, default={})  # retries while another process replaces the file
    except (OSError, ValueError):
        return None
    return acc if isinstance(acc, dict) and acc.get("token") else None


def save_account(acc):
    statusio.write(ACCOUNT_FILE, acc)  # atomic: the server and the tools read it at the same time


def forget_account(token):
    """Drop the saved login, but only while it is still this session (a newer login must survive)."""
    with statusio.lock(ACCOUNT_FILE):
        current = load_account()
        if current and current["token"] == token:
            ACCOUNT_FILE.unlink(missing_ok=True)


def note_edition(token, edition):
    with statusio.lock(ACCOUNT_FILE):
        current = load_account()
        if current and current["token"] == token and current.get("edition") != edition:
            save_account({**current, "edition": edition,
                          "checked": datetime.datetime.now().isoformat(timespec="seconds")})


DEVICE_FILE = ROOT / ".device_id"  # fallback id, kept so the same machine always sends the same id


def machine_guid():
    """Windows MachineGuid (like Triple Idol) or the macOS IOPlatformUUID; '' when neither can be read."""
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as k:
                return str(winreg.QueryValueEx(k, "MachineGuid")[0])
        except OSError:
            return ""
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], capture_output=True, text=True,
                                 timeout=10).stdout
            m = re.search(r'"IOPlatformUUID" = "([^"]+)"', out)
            return m.group(1) if m else ""
        except (OSError, subprocess.SubprocessError):
            return ""
    return ""


def device_id():
    """Stable per-machine id: sha256 of the machine GUID; else a random id saved once in .device_id."""
    guid = machine_guid()
    if guid:
        return hashlib.sha256(guid.encode()).hexdigest()[:32]
    try:
        saved = DEVICE_FILE.read_text(encoding="utf-8").strip()
        if saved:
            return saved
    except OSError:
        pass
    new = uuid.uuid4().hex
    DEVICE_FILE.write_text(new, encoding="utf-8")
    return new


# What every full pack must contain when it ships no FILES.json of its own (packs built before 2.0).
PACK_LIST = "FILES.json"
PACK_MINIMUM = ("PRO.md", "craft/beatmap.py", "craft/finalize.py", "craft/transcribe.py", "tools/shotmap.py",
                "tools/stems.py", "tools/sheet.py", "skills/mv-breakdown/SKILL.md", "requirements.txt")


def pack_problem(folder=None):
    """'' when the full pack is complete, else the first file that is missing."""
    folder = PRO_DIR if folder is None else Path(folder)
    try:
        listed = json.loads((folder / PACK_LIST).read_text(encoding="utf-8"))
        if not isinstance(listed, list):
            return PACK_LIST
        names = ["PRO.md", *[name for name in listed if isinstance(name, str)]]
    except FileNotFoundError:
        names = PACK_MINIMUM
    except (OSError, ValueError):
        return PACK_LIST
    return next((name for name in names if not (folder / name).is_file()), "")


def has_pro():
    return not pack_problem()


def install_finished():
    """The installer ran to the end for the pack on disk. An interrupted or failed one is run again by sync()."""
    try:
        return (PRO_DIR / INSTALLED_MARK).read_text(encoding="utf-8").strip() == read_version(PRO_VERSION_FILE)
    except OSError:
        return False


# ---------- HTTP ----------

def request(method, path, body=None, token=None):
    # no X-App-Platform: one cross-platform zip serves Windows and macOS (the server's main manifest)
    headers = {"Content-Type": "application/json", "X-Device-Id": device_id(),
               "X-App-Version": read_version(APP_VERSION_FILE)}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            answer = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read() or b"{}")
        except ValueError:
            err = {}
        err = err if isinstance(err, dict) else {}
        raise CloudError(err.get("error") or f"เซิร์ฟเวอร์ตอบ {e.code}", err.get("code", ""), e.code) from e
    except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
        raise CloudError("ต่ออินเทอร์เน็ต/เซิร์ฟเวอร์ Triple School ไม่ได้", "OFFLINE") from e
    except ValueError as e:  # a wifi login page or a proxy answered instead of the server
        raise CloudError("อินเทอร์เน็ตนี้ยังไม่ให้ผ่าน เปิดเว็บเบราว์เซอร์เพื่อเข้าสู่ระบบ wifi ก่อน", "OFFLINE") from e
    if not isinstance(answer, dict):
        raise CloudError("เซิร์ฟเวอร์ Triple School ตอบผิดรูปแบบ ลองใหม่อีกครั้ง", "OFFLINE")
    return answer


def _store(token, user):
    acc = {"token": token, "email": user.get("email", ""), "edition": user.get("edition", "free"),
           "device_id": device_id(), "checked": datetime.datetime.now().isoformat(timespec="seconds")}
    save_account(acc)
    return acc


def remember(token, user):
    with statusio.lock(ACCOUNT_FILE):
        return _store(token, user)


def login(email, password):
    res = request("POST", "/auth/login", {"email": email.strip(), "password": password, "device_id": device_id()})
    return remember(res["token"], res.get("user") or {})


# ---------- Google sign-in (desktop OAuth client shared with Triple Idol: PKCE + loopback callback) ----------
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_CONFIG = Path(__file__).with_name("auth-config.json")
_CLIENT_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,256}\.apps\.googleusercontent\.com")
_CLIENT_SECRET_RE = re.compile(r"[A-Za-z0-9._~-]{1,512}")


def google_client():
    """(client_id, client_secret) of the public desktop OAuth client, or ("", "") when not configured."""
    cid = os.environ.get("MVSTUDIO_GOOGLE_DESKTOP_CLIENT_ID", "").strip()
    secret = os.environ.get("MVSTUDIO_GOOGLE_DESKTOP_CLIENT_SECRET", "").strip()
    if not cid or not secret:
        try:
            meta = json.loads(GOOGLE_CONFIG.read_text(encoding="utf-8-sig"))
            if meta.get("schema_version") == 1 and meta.get("client_type") == "google-desktop-public":
                cid = cid or str(meta.get("google_desktop_client_id") or "")
                secret = secret or str(meta.get("google_desktop_client_secret") or "")
        except (OSError, ValueError, AttributeError):
            pass
    if not (_CLIENT_ID_RE.fullmatch(cid) and _CLIENT_SECRET_RE.fullmatch(secret)):
        return "", ""
    return cid, secret


def google_start(redirect_uri):
    """-> (authorization URL to open, state, PKCE verifier). The caller keeps state -> verifier until the callback."""
    cid, _ = google_client()
    if not cid:
        raise CloudError("โปรแกรมรุ่นนี้ยังไม่ได้ตั้งค่าเข้าสู่ระบบด้วย Google — ใช้อีเมลและรหัสผ่านแทน", "GOOGLE_NOT_CONFIGURED")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    state = secrets.token_urlsafe(24)
    query = urllib.parse.urlencode({"client_id": cid, "redirect_uri": redirect_uri, "response_type": "code",
                                    "scope": "openid email", "state": state, "code_challenge": challenge,
                                    "code_challenge_method": "S256", "prompt": "select_account"})
    return f"{GOOGLE_AUTH_URL}?{query}", state, verifier


def google_finish(code, verifier, redirect_uri):
    """Exchange the code for a Google ID token, then log in to Triple School with it."""
    cid, secret = google_client()
    form = urllib.parse.urlencode({"code": code, "client_id": cid, "client_secret": secret, "code_verifier": verifier,
                                   "redirect_uri": redirect_uri, "grant_type": "authorization_code"}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(GOOGLE_TOKEN_URL, data=form), timeout=TIMEOUT) as r:
            id_token = json.loads(r.read()).get("id_token")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise CloudError("Google ไม่ยืนยันการเข้าสู่ระบบ ลองใหม่อีกครั้ง", "GOOGLE_FAILED") from e
    if not id_token:
        raise CloudError("Google ไม่ส่งข้อมูลบัญชีกลับมา ลองใหม่อีกครั้ง", "GOOGLE_FAILED")
    res = request("POST", "/auth/google", {"credential": id_token, "device_id": device_id()})
    return remember(res["token"], res.get("user") or {})


def logout():
    acc = load_account()
    with statusio.lock(ACCOUNT_FILE):  # local first: a login made while the server answers must survive
        ACCOUNT_FILE.unlink(missing_ok=True)
    if acc:
        try:
            request("POST", "/auth/logout", {}, acc["token"])
        except CloudError:
            pass  # logging out locally must always work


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
            forget_account(acc["token"])
            return load_account()
        return acc
    with statusio.lock(ACCOUNT_FILE):
        current = load_account()
        if not current or current["token"] != acc["token"]:
            return current  # logged out or switched while we asked: leave that alone
        return _store(res.get("token") or acc["token"], res.get("user") or {})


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
    """Build the new pack beside the old one, check it, then swap folders: a bad download never damages the old one."""
    staging, previous = PRO_DIR.with_name(PRO_DIR.name + ".new"), PRO_DIR.with_name(PRO_DIR.name + ".old")
    for folder in (staging, previous):
        shutil.rmtree(folder, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        extract(zip_path, "pro/", staging, KEEP_IN_PRO)
        missing = pack_problem(staging)
        if missing:
            raise CloudError(f"ไฟล์ตัวโปรแกรมไม่ครบ ({missing}) ลองติดตั้งใหม่อีกครั้ง", "BAD_PACK")
        swap_pack(staging, previous)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def swap_pack(staging, previous):
    try:
        if PRO_DIR.exists():
            os.replace(PRO_DIR, previous)
        try:
            os.replace(staging, PRO_DIR)
        except OSError:
            if previous.exists():
                os.replace(previous, PRO_DIR)
            raise
    except OSError as e:
        raise CloudError("ติดตั้งไม่ได้เพราะมีโปรแกรมเปิดไฟล์อยู่ ปิดโปรแกรมที่ใช้ MV Studio แล้วลองใหม่", "PACK_BUSY") from e
    for name in KEEP_IN_PRO:
        if (previous / name).exists():
            shutil.rmtree(PRO_DIR / name, ignore_errors=True)
            os.replace(previous / name, PRO_DIR / name)
    shutil.rmtree(previous, ignore_errors=True)


def run_installer():
    """Re-install skills (new paths/text) and any new Python packages into this app's venv."""
    r = subprocess.run([sys.executable, str(ROOT / "install.py"), "--update"], cwd=ROOT)
    if r.returncode != 0:
        raise CloudError("ติดตั้งอัปเดตไม่สำเร็จ ลองรันตัวติดตั้งใหม่ (install.bat / install.command)", "INSTALL_FAILED")


def _still_wanted(acc, edition=None):
    """Nothing downloaded for a logged-out or different account gets installed."""
    now = load_account()
    return bool(now) and now.get("email") == acc.get("email") and edition in (None, now.get("edition"))


def _fetch(info, acc, apply, edition=None):
    """Download, then install unless the account changed meanwhile. The installed version, or None."""
    z = download(info)
    try:
        if not _still_wanted(acc, edition):
            return None
        apply(z)
    finally:
        z.unlink(missing_ok=True)
    return info["latest"]


def sync(include_app=True, log=print):
    """Bring the app (and the pro pack, for buyers) up to date. Returns {"app": ver|None, "pro": ver|None}."""
    acc = refresh()
    if not acc:
        return {"app": None, "pro": None}
    try:
        with statusio.lock(PRO_DIR):  # one install at a time on this computer
            return _sync(acc, include_app, log)
    except TimeoutError as e:
        raise CloudError("กำลังติดตั้งอยู่แล้วในอีกหน้าต่าง รอให้เสร็จแล้วลองใหม่", "PACK_BUSY") from e


def _sync(acc, include_app, log):
    done = {"app": None, "pro": None}
    if include_app:
        info = channel("app", acc["token"])
        if info and is_newer(info["latest"], read_version(APP_VERSION_FILE)):
            log(f"กำลังอัปเดต MV Studio เป็นเวอร์ชัน {info['latest']} ...")
            done["app"] = _fetch(info, acc, apply_app)
    if acc.get("edition") == "full":
        if has_pro() and not install_finished():  # the last installer stopped half way
            log("กำลังติดตั้งส่วนที่ค้างไว้ให้เสร็จ ...")
        info = channel("pro", acc["token"])
        if info and (not has_pro() or is_newer(info["latest"], read_version(PRO_VERSION_FILE))):
            log(f"กำลังติดตั้งส่วนเสริม เวอร์ชัน {info['latest']} ...")
            done["pro"] = _fetch(info, acc, apply_pro, edition="full")
    pack_waiting = acc.get("edition") == "full" and has_pro() and not install_finished()
    if done["app"] or done["pro"] or (pack_waiting and _still_wanted(acc)):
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
