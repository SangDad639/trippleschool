"""Google desktop PKCE helpers copied from MV Studio tools/cloud.py."""
import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import urllib.parse
from pathlib import Path

class CloudError(ValueError):
    def __init__(self, message, code=""):
        super().__init__(message)
        self.code=code

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"


def chrome_command(url):
    """Open Chrome's normal Windows profile, independent of publishing profiles."""
    if not url.startswith(GOOGLE_AUTH_URL + "?"):
        raise ValueError("ลิงก์ Google ไม่ถูกต้อง")
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        folder = os.getenv(var)
        if not folder or not Path(folder).is_absolute():
            continue
        exe = Path(folder) / "Google/Chrome/Application/chrome.exe"
        if exe.is_file():
            break
    else:
        raise ValueError("ไม่พบ Google Chrome กรุณาติดตั้ง Chrome แล้วลองอีกครั้ง")
    args = [str(exe)]
    local = os.getenv("LOCALAPPDATA")
    if local and Path(local).is_absolute():
        data = Path(local) / "Google/Chrome/User Data"
        try:
            state = json.loads((data / "Local State").read_text(encoding="utf-8-sig"))
            profile = state.get("profile", {}).get("last_used")
            if (isinstance(profile, str) and re.fullmatch(r"Default|Profile [0-9]+", profile)
                    and (data / profile).is_dir()):
                args.append("--profile-directory=" + profile)
        except (OSError, ValueError, AttributeError):
            # Chrome can choose its own last-used profile on first run or while saving state.
            pass
    return [*args, "--new-tab", url]


def open_chrome(url):
    try:
        subprocess.Popen(chrome_command(url), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, shell=False)
    except OSError:
        raise ValueError("เปิด Google Chrome ไม่สำเร็จ กรุณาเปิด Chrome แล้วลองอีกครั้ง") from None

GOOGLE_CONFIG = Path(__file__).with_name("auth-config.local.json")
# Written by tools/package.py into the sold build: the public desktop client only, nothing else.
PACKAGED_CONFIG = Path(__file__).with_name("auth-config.json")
_CLIENT_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,256}\.apps\.googleusercontent\.com")
_CLIENT_SECRET_RE = re.compile(r"[A-Za-z0-9._~-]{1,512}")


def _config_file():
    for config in (GOOGLE_CONFIG, PACKAGED_CONFIG):
        if config.exists():
            return config
    if (GOOGLE_CONFIG.parent / "dev.py").is_file():
        # Development checkout shares Triple School's desktop OAuth client, never its session.
        # A sold build has no dev.py, so it never reads another program's folder.
        return GOOGLE_CONFIG.parent.parent / "vdo-eng-post" / GOOGLE_CONFIG.name
    return GOOGLE_CONFIG


def google_client():
    """(client_id, client_secret) of the public desktop OAuth client, or ("", "") when not configured."""
    cid = os.environ.get("SHOPEE_AFFILIATE_AUTO_GOOGLE_DESKTOP_CLIENT_ID", "").strip()
    secret = os.environ.get("SHOPEE_AFFILIATE_AUTO_GOOGLE_DESKTOP_CLIENT_SECRET", "").strip()
    if not cid or not secret:
        try:
            meta = json.loads(_config_file().read_text(encoding="utf-8-sig"))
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

