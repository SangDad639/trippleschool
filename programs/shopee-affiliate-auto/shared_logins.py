"""Reuse the Facebook and Meta AI sign-ins that other Triple School programs hold on this computer.

Finds what Thaimart Affiliate Auto 0.1.5 finds (programs/affiliate-link-post/shared_accounts.py):
  Shopee to Facebook Ads  the program folder next to this one, or where its data-root.local.txt points, with
                          the names, Pages and "disabled" it notes in profiles/connections-state.json
  Auto Motion Post        VDO_ENG_DATA_DIR, or its folder in LOCALAPPDATA: one Chrome profile per account

The profile folder is used where it is, never copied (chrome_session.py), and checked with the same checks as
an own profile. What the source program noted fills the card until the first check here; it never makes an
account read as connected, and never replaces what a check here found. Nothing is posted or generated.
"""
import hashlib
import json
import os
from pathlib import Path
import re

import account_checks
from errors import ServiceError
from facebook_account import normalize_pages

PROGRAMS = Path(__file__).resolve().parent.parent
ADS, MOTION = "Shopee to Facebook Ads", "Auto Motion Post"
NAMES = dict(fb="Facebook", ai="Meta AI")
_ACCOUNT_ID = re.compile("[a-f0-9]{32}")
_NOTED = ("name", "pages", "owner")     # from the source, only until this program has looked itself


def _read(path):
    """A source program's file as a dict; {} when it is missing or half written."""
    try:
        value = json.loads(Path(path).read_text("utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _dict(value):
    return value if isinstance(value, dict) else {}


def _ads_profiles(program):
    try:
        configured = Path((program / "data-root.local.txt").read_text("utf-8-sig").strip())
    except (OSError, ValueError):
        configured = program
    return (configured if configured.is_absolute() else program) / "profiles"


def _motion_root():
    given = os.environ.get("VDO_ENG_DATA_DIR")
    local = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(given) if given else Path(local) / "TripleSchool" / "VdoEngPost"


class _Found:
    """One entry per service and profile folder, however many programs know it."""

    def __init__(self):
        self.accounts = {}

    def add(self, service, folder, noted, source, connected):
        folder = Path(folder).resolve()
        if not (folder / "Default").is_dir():
            return
        # The id of an account must never change: saved Rows point at it.
        key = hashlib.sha256((service + ":" + os.path.normcase(str(folder))).encode()).hexdigest()[:32]
        before = self.accounts.get(key) or dict(pages=[], owner="", source=source, sourceConnected=False)
        owner = str(noted.get("owner") or before["owner"])
        listed = noted.get("pages") if isinstance(noted.get("pages"), list) else []
        pages = {p["id"]: p for p in before["pages"] + normalize_pages(map(_dict, listed), owner)}
        name = str(noted.get("person") or before.get("name") or f"{NAMES[service]} จาก {source}")[:120]
        self.accounts[key] = dict(
            id=key, service=service, name=name, source=before["source"], sharedProfile=str(folder), connected=False,
            sourceConnected=connected or before["sourceConnected"], pages=list(pages.values()), owner=owner, error="")


def discover(program=PROGRAMS / "shopee-to-facebook-ads-affiliate", motion=None):
    """The accounts whose Chrome profile exists and whose own program has not disconnected them.
    Whether they are still signed in is only known after a check."""
    profiles, motion = _ads_profiles(Path(program)), Path(motion or _motion_root())
    meta, ads = profiles / "persist-meta_ai-studio", profiles / "ads"
    facebook = ads if (ads / "Default").is_dir() else meta
    state, found = _read(profiles / "connections-state.json"), _Found()
    noted = {service: _dict(state.get(key)) for service, key in (("fb", "ads"), ("ai", "meta"))}
    for service, folder in (("fb", facebook), ("ai", meta)):
        if not noted[service].get("disabled"):
            found.add(service, folder, noted[service], ADS, noted[service].get("connected") is True)
    cached = _read(motion / "facebook-pages-cache.json")        # the same profile, seen by Auto Motion Post
    if isinstance(cached.get("profile"), str) and not noted["fb"].get("disabled") \
            and Path(cached["profile"]).resolve() == facebook.resolve():
        found.add("fb", facebook, _dict(cached.get("account")), MOTION, True)
    for path in sorted([*motion.glob("facebook-accounts/*/account.json"), *motion.glob("*/account.json")]):
        if _ACCOUNT_ID.fullmatch(path.parent.name):
            found.add("fb", path.parent / "facebook-chrome", _read(path), MOTION, True)
    return list(found.accounts.values())


def add_to(engine, accounts):
    """Add the ones not there yet and refresh what the sources note about the rest. An account the person
    removed stays removed, and what a check here found is kept. -> the ones added."""
    with engine.lock:
        state = engine.get("state")
        known = {a["id"]: a for a in state["removedAccounts"] + state["accounts"]}
        removed = {a["id"] for a in state["removedAccounts"]}
        new = [a for a in accounts if a["id"] not in known]
        changed = bool(new)
        for account in accounts:
            saved = known.get(account["id"])
            if saved is None or account["id"] in removed:
                continue
            looked = saved.get("checkedAt") or saved.get("failedAt")
            keys = ("source", "sourceConnected") + (() if looked else _NOTED)
            fresh = {k: account[k] for k in keys if saved.get(k) != account[k]}
            saved.update(fresh)
            changed = changed or bool(fresh)
        if changed:
            state["accounts"].extend(new)
            engine.commit(state)
    return new


def check(account, progress, cancel=None):
    """What the live page says about this account. Raises ServiceError when it is signed out."""
    source, name = account.get("source") or ADS, NAMES[account["service"]]
    if not any((a["id"], a["sharedProfile"]) == (account["id"], account["sharedProfile"]) for a in discover()):
        raise ServiceError("login", f"{source} ไม่ได้เชื่อมบัญชี {name} นี้แล้ว เชื่อมใหม่ที่ {source} แล้วกดตรวจอีกครั้ง")
    try:
        return account_checks.look(Path(account["sharedProfile"]), account_checks.MODULES[account["service"]],
                                   progress, cancel)
    except ServiceError as exc:
        if exc.kind != "login":
            raise
        raise ServiceError("login", f"{name} หลุดจากระบบ เข้าสู่ระบบใหม่ที่ {source} แล้วกดตรวจอีกครั้ง") from exc
