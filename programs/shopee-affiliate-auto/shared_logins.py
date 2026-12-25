"""Reuse the Facebook and Meta AI sign-ins that "Shopee to Facebook Ads" already holds.

Development only (dev.py): the sold program refuses these accounts (Provider.connect_refusal), and
each account there signs in in its own profile (account_checks.py). The profile folder is used where it
is, never copied, and only looked at with the same checks as an own profile (meta_account.py,
facebook_account.py). Nothing is posted or generated.
"""
from contextlib import contextmanager
import hashlib
import importlib.util
import os
from pathlib import Path
import threading

import account_checks
import shopee_chrome
from errors import ServiceError
from storage import write

PROGRAMS = Path(__file__).resolve().parent.parent
SOURCE = "Shopee to Facebook Ads"
NAMES = dict(fb="Facebook", ai="Meta AI")
_SETTLE_MS = 2500
_one_at_a_time = threading.Lock()       # both services can live in the same Chrome profile


def _thaimart(name):
    """A helper from Thaimart Affiliate Auto, loaded by path because the two share module names."""
    spec = importlib.util.spec_from_file_location(
        "_thaimart_" + name, PROGRAMS / "affiliate-link-post" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ads_root(program):
    pointer = program / "data-root.local.txt"
    if pointer.is_file():
        configured = Path(pointer.read_text("utf-8-sig").strip())
        if configured.is_absolute():
            return configured
    return program


def discover(program=PROGRAMS / "shopee-to-facebook-ads-affiliate"):
    """Accounts whose Chrome profile exists. Whether they are still signed in is checked on connect."""
    profiles = _ads_root(Path(program)) / "profiles"
    meta = profiles / "persist-meta_ai-studio"
    ads = profiles / "ads"
    folders = dict(ai=meta, fb=ads if (ads / "Default").is_dir() else meta)
    found = []
    for service, folder in folders.items():
        if not (folder / "Default").is_dir():
            continue
        folder = folder.resolve()
        key = hashlib.sha256((service + ":" + os.path.normcase(str(folder))).encode()).hexdigest()[:32]
        found.append(dict(id=key, service=service, name=f"{NAMES[service]} จาก {SOURCE}", source=SOURCE,
                          sharedProfile=str(folder), connected=False, pages=[], error=""))
    return found


def add_to(engine, accounts):
    """Add the ones not there yet. An account the person removed stays removed."""
    with engine.lock:
        state = engine.get("state")
        known = {a["id"] for a in state["accounts"] + state["removedAccounts"]}
        new = [a for a in accounts if a["id"] not in known]
        if new:
            state["accounts"].extend(new)
            engine.commit(state)
    return new


def _open_address(folder):
    """The debugging address of the Chrome already open on this profile, if any."""
    live = _thaimart("chrome_session").endpoint(folder)
    if live:
        return live
    try:
        port, browser = (Path(folder) / "DevToolsActivePort").read_text("utf-8").split()[:2]
        # The browser id guards against a leftover file whose port another Chrome has taken since.
        probed = shopee_chrome._probe(int(port), f"ws://127.0.0.1:{int(port)}{browser}")
    except (OSError, ValueError):
        return None
    return probed[0] if probed else None


def _open_chrome(folder):
    """Open the profile the way the other program does: a normal window, recorded where that program
    looks, so it can join in at any time. A profile open without a debugging port raises."""
    address = shopee_chrome.launch(folder, "about:blank", hidden=False)
    saved = shopee_chrome._saved(folder)
    write(Path(folder) / "studio-browser.json", dict(port=saved["port"], browser=saved["browser"]))
    return address


@contextmanager
def _tab(folder):
    """One extra tab, closed afterwards. Chrome itself stays open: the other program may be using it."""
    from playwright.sync_api import sync_playwright
    address = _open_address(folder) or _open_chrome(folder)
    with sync_playwright() as pw:
        page = pw.chromium.connect_over_cdp(address).contexts[0].new_page()
        try:
            yield page
        finally:
            if not page.is_closed():
                page.close()


def check(account, progress, cancel=None):
    """What the live page says about this account. Raises ServiceError when it is signed out."""
    folder = Path(account["sharedProfile"])
    if not any(a["id"] == account["id"] and a["sharedProfile"] == str(folder) for a in discover()):
        raise ServiceError("technical", f"ไม่พบโปรไฟล์ Chrome ของ {SOURCE}")
    module = account_checks.MODULES[account["service"]]
    progress("checking")
    with _one_at_a_time, _tab(folder) as page:
        page.goto(module.URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(_SETTLE_MS)
        if not module.signed_in(page):
            raise ServiceError("login", f"{NAMES[account['service']]} หลุดจากระบบ เข้าสู่ระบบใหม่ที่ {SOURCE}")
        return module.inspect(page, progress, cancel)


def connect(engine, account, progress, cancel=None):
    """Check and save, the same way as an account in this program's own profile."""
    account_checks.run_check(engine, account, lambda: check(account, progress, cancel), cancel)
