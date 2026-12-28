"""Local TikTok/YouTube accounts, with public metadata kept apart from sealed sessions."""
from __future__ import annotations

import asyncio
import base64
import ctypes
import hashlib
import json
import os
import re
import sys
import time
import uuid
import weakref
from contextlib import asynccontextmanager
from pathlib import Path

import httpx

from core import read, write

PLATFORMS = ("tiktok", "youtube")
ACCOUNT_ID = r"[a-f0-9]{32}"
_LOCKS = weakref.WeakKeyDictionary()
_PUBLIC = ("id", "platform", "name", "targetId", "handle", "picture", "status", "checkedAt")


class AccountError(ValueError):
    """A safe account error that can be shown to the operator."""


class NeedsLogin(AccountError):
    pass


def _platform(platform):
    if platform not in PLATFORMS:
        raise AccountError("เลือกบัญชี TikTok หรือ YouTube")
    return platform


def storage_root(root):
    """Guide projects share the original connected accounts and login profiles."""
    import engine

    root = Path(root)
    if engine.GUIDE_SOURCE is not None and root.resolve() == Path(engine.ROOT).resolve():
        return Path(engine.GUIDE_SOURCE)
    return root


def _folder(root, account_id):
    if not isinstance(account_id, str) or not re.fullmatch(ACCOUNT_ID, account_id):
        raise AccountError("บัญชีปลายทางไม่ถูกต้อง")
    return storage_root(root) / "social-accounts" / account_id


def protect(value, decrypt=False):
    """User-scoped Windows DPAPI or Mac Keychain; session plaintext is never written to disk."""
    if sys.platform == "darwin":
        import mac_secrets
        try:
            return mac_secrets.decrypt(value) if decrypt else mac_secrets.encrypt(value)
        except mac_secrets.SecretError as exc:
            raise NeedsLogin(str(exc)) from exc
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("ptr", ctypes.c_void_p)]

    try:
        raw = base64.b64decode(value, validate=True) if decrypt else value.encode("utf-8")
        buf = ctypes.create_string_buffer(raw)
        source, result = Blob(len(raw), ctypes.addressof(buf)), Blob()
        lib = ctypes.windll.crypt32
        function = lib.CryptUnprotectData if decrypt else lib.CryptProtectData
        if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
            raise OSError("DPAPI failed")
        try:
            data = ctypes.string_at(result.ptr, result.size)
            return data.decode("utf-8") if decrypt else base64.b64encode(data).decode("ascii")
        finally:
            ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.ptr))
    except (AttributeError, OSError, ValueError, UnicodeError) as exc:
        raise NeedsLogin("เปิดเซสชันไม่ได้ กรุณาเชื่อมบัญชีใหม่ด้วยผู้ใช้ Windows เดิม") from exc


def _metadata(root, account_id):
    try:
        data = read(_folder(root, account_id) / "account.json")
    except (OSError, ValueError):
        raise AccountError("ไม่พบบัญชีปลายทาง กรุณาเชื่อมบัญชีใหม่") from None
    if not isinstance(data, dict) or data.get("id") != account_id:
        raise AccountError("ข้อมูลบัญชีปลายทางไม่ถูกต้อง")
    _platform(data.get("platform"))
    return data


def public(account):
    return {key: account[key] for key in _PUBLIC if key in account}


def inventory(root):
    rows = []
    for path in sorted((storage_root(root) / "social-accounts").glob("*/account.json")):
        if re.fullmatch(ACCOUNT_ID, path.parent.name):
            try:
                rows.append(public(_metadata(root, path.parent.name)))
            except AccountError:
                continue
    return rows


def get(root, account_id):
    data = _metadata(root, account_id)
    try:
        session = json.loads(protect(data.get("session", ""), True))
    except (TypeError, ValueError):
        raise NeedsLogin("เปิดเซสชันไม่ได้ กรุณาเชื่อมบัญชีใหม่") from None
    if not isinstance(session, dict) or not session.get("cookie"):
        raise NeedsLogin("บัญชีหลุดล็อกอิน กรุณาเชื่อมบัญชีใหม่")
    return {**data, **session}


def _save(root, account, cookie):
    saved = {key: value for key, value in account.items() if key not in ("cookie", "session")}
    saved["session"] = protect(json.dumps({"cookie": cookie}, ensure_ascii=False))
    write(_folder(root, saved["id"]) / "account.json", saved)


def set_status(root, account_id, status):
    data = _metadata(root, account_id)
    data.update(status=status, checkedAt=time.time())
    write(_folder(root, account_id) / "account.json", data)
    return public(data)


def keep_cookie(root, account_id, original, fresh):
    """A late renewal must not overwrite a newer login (called while holding the account lock)."""
    if not fresh:
        return False
    current = get(root, account_id)
    if current["cookie"] != original:
        return False
    if current["platform"] == "youtube":
        from triple_publish_runtime.youtube_session import same_sign_in
        if not same_sign_in(original, fresh):
            return False
    _save(root, current, fresh)
    return True


def chrome():
    from triple_publish_runtime.launcher import find_chrome
    found = find_chrome()
    if not found:
        raise AccountError("กรุณาติดตั้ง Google Chrome ก่อนเชื่อมบัญชี")
    return str(found)


def login_driver(root):
    from triple_publish_runtime.cdp_login import CdpLogin
    return CdpLogin(chrome(), storage_root(root) / "social-accounts" / "login-profiles")


def profile(root, account):
    key = account.get("profileKey") or account["id"]
    if not re.fullmatch(ACCOUNT_ID, key):
        raise AccountError("โปรไฟล์บัญชีไม่ถูกต้อง กรุณาเชื่อมใหม่")
    from triple_publish_runtime.cdp_login import persist_profile_dir
    return persist_profile_dir(storage_root(root) / "social-accounts" / "login-profiles",
                               account["platform"], key)


def _cookie_header(blob, domain):
    try:
        cookies = json.loads(blob)
    except (TypeError, ValueError):
        raise NeedsLogin("เซสชันบัญชีไม่ถูกต้อง กรุณาเชื่อมใหม่") from None
    parts = []
    for cookie in cookies if isinstance(cookies, list) else []:
        if not isinstance(cookie, dict):
            continue
        host = str(cookie.get("domain", "")).lstrip(".").lower()
        name, value = str(cookie.get("name", "")), str(cookie.get("value", ""))
        if (host == domain or host.endswith("." + domain)) and name and not any(
                char in name + value for char in "\r\n;"):
            parts.append(name + "=" + value)
    if not parts:
        raise NeedsLogin("บัญชีหลุดล็อกอิน กรุณาเชื่อมบัญชีใหม่")
    return "; ".join(parts)


async def identity(platform, cookie):
    """Read the signed-in owner, without uploading media or modifying account state."""
    _platform(platform)
    if platform == "youtube":
        from triple_publish_runtime.youtube_innertube import YouTubeInnertubePublish
        try:
            info = await YouTubeInnertubePublish().channel_info(cookie)
        except Exception as exc:
            if getattr(exc, "status", None) in (401, 403):
                raise NeedsLogin("YouTube หลุดล็อกอิน กรุณาเชื่อมบัญชีใหม่") from None
            raise AccountError("ยังตรวจบัญชี YouTube ไม่ได้ กรุณาลองตรวจอีกครั้ง") from None
        target = str(info.get("channelId") or "")
        if not re.fullmatch(r"UC[A-Za-z0-9_-]{20,40}", target):
            raise AccountError("ยังยืนยันรหัสช่อง YouTube ไม่ได้ กรุณาเลือกช่องให้เรียบร้อย")
        return {"targetId": target, "name": str(info.get("name") or target)[:160],
                "picture": str(info.get("thumbnail") or "")[:2000]}
    header = _cookie_header(cookie, "tiktok.com")
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            reply = await client.get("https://www.tiktok.com/passport/web/account/info/",
                                     params={"aid": "1988"}, headers={
                                         "cookie": header,
                                         "referer": "https://www.tiktok.com/",
                                         "user-agent": "Mozilla/5.0 Chrome/131.0.0.0 Safari/537.36",
                                     })
        reply.raise_for_status()
        body = reply.json()
    except (httpx.HTTPError, ValueError):
        raise AccountError("ยังตรวจบัญชี TikTok ไม่ได้ กรุณาลองตรวจอีกครั้ง") from None
    data = body.get("data") if isinstance(body, dict) else None
    data = data if isinstance(data, dict) else {}
    if data.get("name") == "session_expired" or data.get("error_code") == 13:
        raise NeedsLogin("TikTok หลุดล็อกอิน กรุณาเชื่อมบัญชีใหม่")
    target = str(data.get("user_id_str") or data.get("user_id") or "")
    if not isinstance(body, dict) or body.get("message") != "success" or not re.fullmatch(r"\d{5,32}", target):
        raise AccountError("ยังยืนยันเจ้าของบัญชี TikTok ไม่ได้ กรุณาตรวจอีกครั้ง")
    handle = str(data.get("username") or data.get("unique_id") or "")[:100]
    return {"targetId": target, "name": str(data.get("nickname") or handle or target)[:160],
            "handle": handle, "picture": ""}


@asynccontextmanager
async def lock(root, account_id):
    """Serialize one profile across channels, event loops, and service processes."""
    # Metadata is sufficient for the lock; a broken/expired session still needs serialization.
    try:
        account = _metadata(root, account_id)
        key = account["platform"] + ":" + account["targetId"]
    except AccountError:
        key = str(account_id)
    loop = asyncio.get_running_loop()
    locks = _LOCKS.setdefault(loop, {})
    hashed = hashlib.sha256((str(Path(root).resolve()) + ":" + key).encode()).hexdigest()
    async with locks.setdefault(hashed, asyncio.Lock()):
        directory = Path(root) / "social-accounts" / "locks"
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / (hashed + ".lock")).open("a+b") as handle:
            handle.seek(0, os.SEEK_END)
            if not handle.tell():
                handle.write(b"0")
                handle.flush()
            deadline = time.monotonic() + 15
            while True:
                try:
                    handle.seek(0)
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise AccountError("บัญชีนี้กำลังทำงานในอีกหน้าต่าง กรุณารอแล้วลองใหม่") from None
                    await asyncio.sleep(0.2)
            try:
                yield
            finally:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_UN)


async def connect(root, platform, account_id=""):
    _platform(platform)
    # A reconnect captures into a NEW profile. A wrong account cannot replace the old warm profile.
    old = _metadata(root, account_id) if account_id else None
    if old and old["platform"] != platform:
        raise AccountError("แพลตฟอร์มของบัญชีไม่ตรงกัน")
    profile_key = uuid.uuid4().hex
    driver = login_driver(root)
    async with lock(root, "connect"):
        captured = await driver.capture_persistent(platform, profile_key)
        cookie = str(captured.get("cookie") or "")
        found = await identity(platform, cookie)
        if old and found["targetId"] != old["targetId"]:
            raise AccountError("บัญชีที่เชื่อมใหม่ไม่ใช่ปลายทางเดิม กรุณาเพิ่มเป็นบัญชีใหม่")
        duplicate = next((row for row in inventory(root) if row["platform"] == platform
                          and row["targetId"] == found["targetId"]), None)
        identifier = account_id or (duplicate or {}).get("id") or uuid.uuid4().hex
        async with lock(root, identifier):
            saved = {"id": identifier, "platform": platform, **found, "profileKey": profile_key,
                     "status": "ready", "checkedAt": time.time(), "sessionVersion": uuid.uuid4().hex}
            _save(root, saved, cookie)
        return public(saved)


async def verify(root, platform, account_id):
    _platform(platform)
    async with lock(root, account_id):
        account = get(root, account_id)
        if account["platform"] != platform:
            raise AccountError("แพลตฟอร์มของบัญชีไม่ตรงกัน")
        try:
            found = await identity(platform, account["cookie"])
        except NeedsLogin:
            set_status(root, account_id, "needs_login")
            raise
        if found["targetId"] != account["targetId"]:
            set_status(root, account_id, "needs_login")
            raise AccountError("บัญชีที่ตรวจไม่ตรงกับปลายทางเดิม กรุณาเชื่อมบัญชีใหม่")
        account.update(found, status="ready", checkedAt=time.time())
        _save(root, account, account["cookie"])
        return public(account)


async def validate_config(root, config, *, verify=False):
    """Validate selected local IDs; return a copy containing only safe destination metadata."""
    chosen = config.get("social_accounts") or {}
    targets = dict(config.get("social_targets") or {})
    labels = dict(config.get("accounts") or {})
    for platform in config.get("platforms", []):
        if platform not in PLATFORMS:
            continue
        account_id = chosen.get(platform, "")
        if not account_id:
            raise AccountError("กรุณาเลือกบัญชี " + ("TikTok" if platform == "tiktok" else "YouTube"))
        account = await globals()["verify"](root, platform, account_id) if verify else public(
            _metadata(root, account_id))
        if account["platform"] != platform:
            raise AccountError("แพลตฟอร์มของบัญชีไม่ตรงกัน")
        if account.get("status") != "ready":
            raise NeedsLogin("กรุณาเชื่อมบัญชี " + platform + " ใหม่ก่อนเริ่มงาน")
        if targets.get(platform) and targets[platform] != account["targetId"]:
            raise AccountError("บัญชีปลายทางเปลี่ยน กรุณาเลือกปลายทางใหม่")
        targets[platform] = account["targetId"]
        labels[platform] = account["name"]
    return {**config, "social_targets": targets, "accounts": labels}
