"""Google desktop PKCE helpers copied from MV Studio tools/cloud.py."""
import base64
import hashlib
import json
import os
import re
import secrets
import urllib.parse
from pathlib import Path

class CloudError(ValueError):
    def __init__(self, message, code=""):
        super().__init__(message)
        self.code=code

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_CONFIG = Path(__file__).with_name("auth-config.local.json")
_CLIENT_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,256}\.apps\.googleusercontent\.com")
_CLIENT_SECRET_RE = re.compile(r"[A-Za-z0-9._~-]{1,512}")


def google_client():
    """(client_id, client_secret) of the public desktop OAuth client, or ("", "") when not configured."""
    cid = os.environ.get("AUTO_MOTION_GOOGLE_DESKTOP_CLIENT_ID", "").strip()
    secret = os.environ.get("AUTO_MOTION_GOOGLE_DESKTOP_CLIENT_SECRET", "").strip()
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
