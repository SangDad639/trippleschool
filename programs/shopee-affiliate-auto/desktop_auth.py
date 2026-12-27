"""Triple School desktop session for Shopee Affiliate Auto. Only a fresh server check unlocks work."""
import base64
import ctypes as ct
import hashlib
import threading
import time
import uuid
from pathlib import Path

import httpx

import desktop_google
from storage import write, read

SLUG = "shopee-affiliate-auto"     # same key as desktopPrograms in server/src/services/autoMotionPost.ts
API = f"https://be-production-0eef4.up.railway.app/api/programs/{SLUG}/auth"
NOT_OPEN = "ระบบเข้าสู่ระบบ Shopee Affiliate Auto ยังไม่เปิดให้บริการ"
CHECK_SECONDS = 60
MAX_AGE = 90
GOOGLE_TTL = 600


class Blob(ct.Structure):
    _fields_ = [("size", ct.c_uint32), ("ptr", ct.c_void_p)]


def secret(value, decrypt=False):
    """Same Windows user-scoped DPAPI storage as Auto Motion Post."""
    raw = base64.b64decode(value, validate=True) if decrypt else value.encode()
    buf = ct.create_string_buffer(raw)
    src, dst = Blob(len(raw), ct.addressof(buf)), Blob()
    lib = ct.windll.crypt32
    fn = lib.CryptUnprotectData if decrypt else lib.CryptProtectData
    if not fn(ct.byref(src), None, None, None, None, 1, ct.byref(dst)):
        raise ValueError("เปิดข้อมูลบัญชีไม่ได้ กรุณาเข้าสู่ระบบใหม่")
    try:
        result = ct.string_at(dst.ptr, dst.size)
        return result.decode() if decrypt else base64.b64encode(result).decode()
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(dst.ptr))


def device_id(directory):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
            identifier = winreg.QueryValueEx(key, "MachineGuid")[0]
    except (ImportError, OSError):
        path = directory / "device.json"
        if not path.exists():
            write(path, {"id": str(uuid.uuid4())})
        identifier = read(path)["id"]
    return hashlib.sha256(str(identifier).encode()).hexdigest()


class DesktopAccount:
    def __init__(self, root, port):
        directory = Path(root) / "desktop-account"
        self.file = directory / "account.json"
        self.device = device_id(directory)
        self.redirect = f"http://127.0.0.1:{port}/oauth/google/callback"
        self.lock = threading.RLock()
        self.pending = None
        self.user = None
        self.checked = 0
        self.error = ""
        self.changed = threading.Event()

    def allowed(self):
        user = self.user
        return bool(user and user["edition"] == "full" and time.monotonic() - self.checked < MAX_AGE)

    def public(self):
        with self.lock:
            active = self.user and time.monotonic() - self.checked < MAX_AGE
            return dict(allowed=self.allowed(), loggedIn=bool(active),
                        email=self.user["email"] if active else "", error=self.error,
                        saved=self.file.is_file(), googleReady=bool(desktop_google.google_client()[0]))

    def remote(self, path, body=None, token=None):
        headers = {"X-Device-Id": self.device}
        if token:
            headers["Authorization"] = "Bearer " + token
        try:
            response = httpx.post(API + path, headers=headers, json=body, timeout=20, follow_redirects=False)
        except httpx.HTTPError:
            raise ValueError("ติดต่อ Triple School ไม่สำเร็จ กรุณาลองอีกครั้ง") from None
        # A route the server does not have yet answers with Express's HTML 404 page, not JSON.
        if response.status_code == 404:
            raise ValueError(NOT_OPEN)
        try:
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError()
        except ValueError:
            raise ValueError("ติดต่อ Triple School ไม่สำเร็จ กรุณาลองอีกครั้ง") from None
        if not response.is_success:
            raise ValueError(str(data.get("error") or "ตรวจสิทธิ์ไม่สำเร็จ กรุณาเข้าสู่ระบบใหม่"))
        return data

    def accept(self, data):
        user, token = data.get("user"), data.get("token")
        if (not isinstance(user, dict) or type(user.get("id")) is not int
                or not isinstance(user.get("email"), str) or user.get("edition") not in ("free", "full")
                or not isinstance(token, str) or not token):
            raise ValueError("ข้อมูลสิทธิ์จาก Triple School ไม่ครบ")
        write(self.file, {"token": secret(token)})
        self.pending = None
        self.user = user
        self.checked = time.monotonic()
        self.error = "" if self.allowed() else "บัญชีนี้ยังไม่มีสิทธิ์ใช้ Shopee Affiliate Auto"
        self.changed.set()
        return self.public()

    def token(self):
        data = read(self.file)
        if not isinstance(data, dict) or not isinstance(data.get("token"), str):
            raise ValueError("กรุณาเข้าสู่ระบบใหม่")
        return secret(data["token"], True)

    def check(self):
        with self.lock:
            try:
                if self.file.is_file():
                    return self.accept(self.remote("/refresh", token=self.token()))
                self.user = None
            except (OSError, ValueError) as exc:
                self.user = None
                self.error = str(exc) if isinstance(exc, ValueError) else "อ่านข้อมูลบัญชีไม่ได้"
            return self.public()

    def action(self, name, body):
        with self.lock:
            if name == "recheck":
                return self.check()
            if name == "logout":
                self.pending = self.user = None
                self.error = ""
                self.changed.set()
                if self.file.is_file():
                    try:
                        token = self.token()
                    except (ValueError, OSError):
                        token = None
                    self.file.unlink(missing_ok=True)
                    if token:
                        try:
                            self.remote("/logout", token=token)
                        except ValueError:
                            self.error = "ออกจากเครื่องนี้แล้ว แต่ติดต่อเซิร์ฟเวอร์ไม่ได้"
                return self.public()
            if name == "login":
                email, password = body.get("email"), body.get("password")
                if (not isinstance(email, str) or "@" not in email or len(email)>254
                        or not isinstance(password, str) or not 1 <= len(password) <= 512):
                    raise ValueError("กรอกอีเมลและรหัสผ่าน Triple School")
                return self.accept(self.remote("/login", dict(email=email.strip(), password=password, device_id=self.device)))
            if name == "google":
                url, state, verifier = desktop_google.google_start(self.redirect)
                desktop_google.open_chrome(url)
                self.pending = (state, verifier, time.monotonic())
                return {"opened": True}
            raise ValueError("ไม่พบคำสั่งบัญชี")

    def finish_google(self, query):
        with self.lock:
            if not self.pending or query.get("state") != [self.pending[0]]:
                raise ValueError("คำขอไม่ถูกต้อง")
            _, verifier, issued = self.pending
            self.pending = None
            if time.monotonic() - issued > GOOGLE_TTL or not query.get("code") or query.get("error"):
                raise ValueError("กรุณาเข้าสู่ระบบด้วย Google ใหม่")
            cid, client_secret = desktop_google.google_client()
            try:
                response = httpx.post(desktop_google.GOOGLE_TOKEN_URL, timeout=20, follow_redirects=False,
                                      data=dict(code=query["code"][0], client_id=cid, client_secret=client_secret,
                                                code_verifier=verifier, redirect_uri=self.redirect,
                                                grant_type="authorization_code"))
                credential = response.json()["id_token"]
                if not response.is_success or not isinstance(credential, str) or not credential:
                    raise ValueError()
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                raise ValueError("Google ไม่ยืนยันบัญชี กรุณาลองใหม่") from None
            return self.accept(self.remote("/google", dict(credential=credential, device_id=self.device)))
