"""Saved keys and logins on a Mac.

Windows seals them with DPAPI, which only the signed-in user can open. The Mac's counterpart is the login
Keychain. It holds one random key made on this Mac, and everything saved on disk is encrypted with that key
(Fernet: AES with a check that the text was not changed). Nothing is ever saved unsealed: without the Keychain,
saving fails with a message.

The Keychain is reached through macOS's own `security` program: an item it makes is one it may read again
without asking, also after the app or its Python is updated. The key goes in through stdin, because other
programs can read a command line.
"""
import base64
import os
import re
import subprocess

from cryptography.fernet import Fernet, InvalidToken

SECURITY = "/usr/bin/security"
SERVICE = "com.triple-school.auto-motion-post"
ACCOUNT = "saved-data-key"
PREFIX = "mac1:"  # tells our text from Windows' DPAPI, for a data folder copied from a PC
NOT_FOUND = 44  # security's exit code for "no such item"
ANSWER_S = 120  # macOS may ask the customer for the Keychain's password
CLOSED = "เปิดพวงกุญแจ (Keychain) ของ Mac ไม่ได้ ปลดล็อก Mac แล้วลองใหม่อีกครั้ง"
_key = None


class SecretError(ValueError):
    """A message the customer can read."""


def forget():
    global _key
    _key = None


def _security(*args, command=None):
    try:
        return subprocess.run([SECURITY, *args], input=command, capture_output=True, text=True, timeout=ANSWER_S)
    except (OSError, subprocess.SubprocessError):
        raise SecretError(CLOSED) from None


def _stored():
    found = _security("find-generic-password", "-a", ACCOUNT, "-s", SERVICE, "-w")
    if found.returncode == NOT_FOUND:
        return None
    text = found.stdout.strip()
    if found.returncode or not re.fullmatch(r"[0-9a-f]{64}", text):
        raise SecretError(CLOSED)
    return text


def _fernet(create):
    global _key
    if _key is None:
        text = _stored()
        if text is None and create:
            # Never -U (replace): a copy of the app that got here first made the key, and it stays.
            _security("-i", command=f"add-generic-password -a {ACCOUNT} -s {SERVICE} -w {os.urandom(32).hex()}\n")
            text = _stored()
        if text is None:
            raise SecretError(CLOSED if create else "ไม่พบกุญแจของข้อมูลที่บันทึกไว้ในเครื่องนี้ กรุณาใส่คีย์หรือเข้าสู่ระบบใหม่")
        _key = text
    return Fernet(base64.urlsafe_b64encode(bytes.fromhex(_key)))


def encrypt(text):
    return PREFIX + _fernet(create=True).encrypt(text.encode("utf-8")).decode("ascii")


def decrypt(sealed):
    if not isinstance(sealed, str) or not sealed.startswith(PREFIX):
        raise SecretError("ข้อมูลที่บันทึกไว้ไม่ได้มาจาก Mac เครื่องนี้ กรุณาใส่คีย์หรือเข้าสู่ระบบใหม่")
    try:
        return _fernet(create=False).decrypt(sealed[len(PREFIX):].encode("utf-8")).decode("utf-8")
    except (InvalidToken, UnicodeError):
        raise SecretError("เปิดข้อมูลที่บันทึกไว้ไม่ได้ กรุณาใส่คีย์หรือเข้าสู่ระบบใหม่") from None
