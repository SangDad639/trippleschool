"""Connect and check Shopee, Meta AI, Facebook and YouTube accounts, each in this program's own Chrome
profile at ``<data>/profiles/<account id>``. The person signs in by hand in a normal Chrome window;
nothing here types a password, posts, comments or generates.

What a check saves on the account, each part on its own:
  connected        signed in, from a real check only (engine.set_account stamps checkedAt, checkedBoot)
  checks           {signedIn, links (Shopee), make (Meta AI), post (Facebook, YouTube)}: {ok, reason, at}
  accountName      who is signed in; ``owner`` is the identity that must never change under the same id
  error, failedAt  why the latest check failed; checkedAt stays the time of the last successful one

One account is one profile. ``holding`` keeps two jobs from driving one profile at once: it takes
Provider.account_lock for the account and for the folder, and marks the folder's ``profile:`` key in
engine.busy the way scheduler.busy_keys does. Work that drives Chrome for an account goes through
``ready_profile``, which never trusts a result from an earlier launch or one older than FRESH_SECONDS.

The sign-in wait is ported from TB cdp_login.py; Google's sign-in page is not watched (see AWAY_HOSTS).
"""
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import time
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

import capabilities
import facebook_account
import meta_account
import shopee_api as api
import shopee_chrome as chrome
import shopee_portal
import youtube_account
from errors import ServiceError

MODULES = dict(ai=meta_account, fb=facebook_account, yt=youtube_account)
SERVICES = ("sp", "ai", "fb", "yt")
LOGIN_SECONDS = 600         # how long a sign-in window is waited for
POLL_SECONDS = 3
LOCK_SECONDS = 2
FRESH_SECONDS = 10 * 60     # a check older than this is done again before Chrome is used for work
CHECK_FAILED = "ตรวจบัญชีไม่สำเร็จ ลองใหม่ · "
BUSY = "โปรไฟล์ Chrome ของบัญชีนี้กำลังทำงานอื่นอยู่ รอให้จบแล้วลองใหม่"
MISSING = "ไม่พบบัญชีนี้แล้ว เลือกบัญชีใหม่ในหน้า Flow"
NOT_CONNECTED = "ยังไม่ได้เชื่อมบัญชีนี้ กดเข้าสู่ระบบที่หน้าเชื่อมต่อบัญชี"
STALE = "ผลตรวจบัญชีเก่าเกินไป กดเข้าสู่ระบบอีกครั้งที่หน้าเชื่อมต่อบัญชี"
SHARED_ONLY_IN_DEV = "บัญชีนี้ใช้โปรไฟล์ของโปรแกรมอื่น ใช้ได้เฉพาะโหมดพัฒนา เพิ่มบัญชีใหม่แล้วเข้าสู่ระบบในโปรแกรมนี้"
IDENTITY = "หน้าต่างนี้เข้าสู่ระบบเป็นบัญชีอื่น ({now}) ไม่ใช่ {before} เข้าสู่ระบบบัญชีเดิม หรือเพิ่มเป็นบัญชีใหม่"
UNCHECKED = dict(links="ยังไม่ได้ตรวจว่าสร้างลิงก์ได้", make="ยังไม่ได้ตรวจว่าสร้างคลิปได้", post="ยังไม่ได้ตรวจว่าโพสต์ได้")
_OK = dict(ok=True, reason="")


def refusal(provider, account):
    """Why this account cannot be connected by ``provider`` ("" when it can)."""
    service = account.get("service")
    if service == "ph":
        return capabilities.PHONE_CONNECT
    if service not in SERVICES:
        return "บริการนี้เชื่อมต่อไม่ได้"
    declare = getattr(provider, "capabilities", None)
    reason = capabilities.reason(declare() if declare else None, capabilities.CONNECT[service])
    own = getattr(provider, "connect_refusal", None)
    return reason or (own(account) if own else "")


# ----- one profile, one job at a time ------------------------------------------------------------

def profile_folder(provider, account):
    shared = account.get("sharedProfile")
    return Path(shared) if shared else provider.profile(account["id"])


def profile_key(folder):
    """The same key scheduler.busy_keys reserves for a shared profile."""
    return "profile:" + str(Path(folder).resolve()).lower()


@contextmanager
def holding(provider, account, wait=LOCK_SECONDS):
    """This account's profile for this job alone. Raises ServiceError when another job has it."""
    folder = profile_folder(provider, account)
    key, engine = profile_key(folder), provider.engine
    with engine.lock:
        if key in engine.busy:
            raise ServiceError("technical", BUSY, nothing_sent=True)
        engine.busy.add(key)
    taken = []
    try:
        for lock in (provider.account_lock(account["id"]), provider.account_lock(key)):
            if not lock.acquire(timeout=wait):
                raise ServiceError("technical", BUSY, nothing_sent=True)
            taken.append(lock)
        yield folder
    finally:
        for lock in reversed(taken):
            lock.release()
        with engine.lock:
            engine.busy.discard(key)


# ----- Chrome: a window for the person, or a look in the background ------------------------------

def _host(url):
    return urlsplit(str(url or "")).hostname or ""


def _tab_urls(address):
    """Where the window's tabs are, read without attaching to any of them."""
    try:
        with build_opener(ProxyHandler({})).open(address + "/json/list", timeout=2) as response:
            return [t.get("url", "") for t in json.load(response) if t.get("type") == "page"]
    except (OSError, ValueError):
        return []


def _look_round(address, module, progress, cancel):
    """Attach for one look, then let go. -> the verdict once a tab is signed in, else None."""
    from playwright.sync_api import Error as PlaywrightError, sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(address)
        for page in [p for context in browser.contexts for p in context.pages]:
            try:
                if not module.signed_in(page):
                    continue
            except PlaywrightError:
                continue                    # the page is still moving
            progress("checking")
            return module.inspect(page, progress, cancel)
    return None


def wait_signed_in(address, module, progress, cancel=None, *, seconds=LOGIN_SECONDS,
                   tabs=_tab_urls, look=_look_round, pause=POLL_SECONDS):
    """The verdict once the person has signed in. Nothing is attached while a tab is on a sign-in
    host the service is wary of. Raises when the window is closed or nobody signs in."""
    deadline, missing = time.monotonic() + seconds, 0
    while time.monotonic() < deadline:
        if cancel and cancel.is_set():
            raise InterruptedError()
        urls = tabs(address)
        missing = 0 if urls else missing + 1
        if missing > 3:
            raise ServiceError("login", f"หน้าต่าง {module.NAME} ถูกปิดก่อนเข้าสู่ระบบเสร็จ กดเข้าสู่ระบบอีกครั้ง")
        if urls and not any(_host(u) in module.AWAY_HOSTS for u in urls):
            found = look(address, module, progress, cancel)
            if found is not None:
                return found
        if cancel and cancel.wait(pause):
            raise InterruptedError()
        if not cancel:
            time.sleep(pause)
    raise ServiceError("login", f"ยังไม่พบการเข้าสู่ระบบ {module.NAME} กดเข้าสู่ระบบอีกครั้ง")


def _open_window(folder, url):
    address = chrome.endpoint(folder)
    if address is None:
        return chrome.launch(folder, url, hidden=False)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:       # an open window (perhaps off screen): show it to the person
        page = pw.chromium.connect_over_cdp(address).contexts[0].new_page()
        chrome._record(folder, hidden=False)
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        chrome._bring_up(page)
    return address


def _close_window(folder):
    """Quit the normal way, so the sign-in is saved in the profile."""
    address = chrome.endpoint(folder)
    if address is None:
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        chrome._close(pw.chromium.connect_over_cdp(address), folder)


def sign_in(folder, module, progress, cancel=None, *, seconds=LOGIN_SECONDS):
    """Show the window, wait for the person, check. The window closes after success or when the
    account is removed; an unfinished sign-in stays open for the person."""
    address = _open_window(folder, module.URL)
    progress("login")
    try:
        found = wait_signed_in(address, module, progress, cancel, seconds=seconds)
    except InterruptedError:
        _close_window(folder)
        raise
    _close_window(folder)
    return found


def look(folder, module, progress, cancel=None):
    """Check in the background, without waiting for anyone. Raises ServiceError when signed out."""
    progress("checking")
    with chrome.background_tab(folder) as page:
        page.goto(module.URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(module.SETTLE_MS)
        if not module.signed_in(page):
            raise ServiceError("login", module.SIGNED_OUT)
        return module.inspect(page, progress, cancel)


def _shopee_look(folder, progress):
    progress("checking")
    with chrome.background_tab(folder) as page:
        page.goto(shopee_portal.OFFER_PAGE, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(shopee_portal.SETTLE_LIST * 1000)
        shopee_portal.require(page)
        name = shopee_portal.profile_name(page)
    if not name:
        raise ServiceError("login", "กรุณาเข้าสู่ระบบ Shopee Affiliate อีกครั้ง")
    return name


def _shopee(provider, account, folder, progress, cancel, recheck):
    key = account["id"]
    try:
        name, refused = (_shopee_look(folder, progress), "") if recheck else \
            shopee_portal.sign_in(folder, progress, cancel)
    except api.ShopeeBusy as busy:
        provider.cooldown.wall(key, busy.seconds)
        raise ServiceError("technical", str(busy)) from busy
    # A running pause is never lifted here: the sign-in check cannot test every wall.
    if refused in ("verify_traffic", "antibot", "captcha"):
        provider.cooldown.wall(key, shopee_portal.WALL_PAUSE)
    elif refused == "http_429":
        provider.cooldown.start(key, shopee_portal.RATE_PAUSE)
    links = dict(ok=False, reason="Shopee พักการใช้งานบัญชีนี้ชั่วคราว จะลองใหม่เอง") if refused else _OK
    return dict(name=name, owner=name, email=name, checks=dict(signedIn=_OK, links=links))


def _check(provider, account, folder, progress, cancel, recheck):
    """-> the verdict of one live check. The slow part: never called under engine.lock."""
    if account.get("sharedProfile"):
        import shared_logins        # development only; it imports this module too
        return shared_logins.check(account, progress, cancel)
    if account["service"] == "sp":
        return _shopee(provider, account, folder, progress, cancel, recheck)
    module = MODULES[account["service"]]
    return (look if recheck else sign_in)(folder, module, progress, cancel)


# ----- what a check found, saved ---------------------------------------------------------------

def _live(engine, account_id):
    with engine.lock:
        return next((a for a in engine.get("state")["accounts"] if a["id"] == account_id), None)


def _hold(engine, account_id, values):
    """Save ``values`` and stop the work waiting on this account until it is signed in again."""
    with engine.lock:
        state = engine.get("state")
        account = next((a for a in state["accounts"] if a["id"] == account_id), None)
        if account is None:
            return
        account.update(values)
        state["holds"][account_id] = "login"
        engine.commit(state)


def record(engine, account, found):
    """Save a signed-in verdict. Returns False when nothing was saved: the account is gone, or the
    window is signed in as someone else, which must never inherit this account's work."""
    key, now = account["id"], engine.clock().isoformat()
    with engine.lock:
        live = _live(engine, key)
        if live is None:
            return False
        before = live.get("owner") or (live.get("email") if live["service"] == "sp" else "") or ""
        owner = str(found.get("owner") or "")
        if owner and before and owner != before:
            reason = IDENTITY.format(now=found.get("name") or owner, before=live.get("accountName") or before)
            _hold(engine, key, dict(connected=False, error=reason, failedAt=now,
                                    checks=dict(signedIn=dict(ok=False, reason=reason, at=now))))
            return False
        module = MODULES.get(live["service"])
        values = module.merge(live, found) if module else dict(found)
        checks = dict({"signedIn": _OK}, **(values.pop("checks", None) or {}))
        for gone in ("connected", "name", "owner", "checkedAt", "checkedBoot"):
            values.pop(gone, None)
        values.update(checks={k: dict(v, at=now) for k, v in checks.items()}, error="", failedAt="")
        if owner:
            values["owner"] = owner
        if found.get("name"):
            values["accountName"] = str(found["name"])[:120]
        engine.set_account(key, connected=True, **values)
    engine.clear_hold(key)
    return True


def record_failure(engine, account, error):
    """A signed-out answer holds the account; any other failure only says why, so a working
    account is not dropped because Chrome or the network failed once."""
    now = engine.clock().isoformat()
    if isinstance(error, ServiceError) and error.kind == "login":
        text = str(error)[:300]
        _hold(engine, account["id"], dict(connected=False, error=text, failedAt=now,
                                          checks=dict(signedIn=dict(ok=False, reason=text, at=now))))
        return
    text = str(error) if isinstance(error, ServiceError) else CHECK_FAILED + str(error)[:200]
    engine.set_account(account["id"], error=text[:300], failedAt=now)


def run_check(engine, account, work, cancel=None):
    """Run ``work`` (-> verdict) and save what it says. True when the account is signed in."""
    try:
        found = work()
    except InterruptedError:
        return False
    except Exception as exc:        # noqa: BLE001 - every failure is saved on the account card
        if not (cancel and cancel.is_set()):
            record_failure(engine, account, exc)
        return False
    if cancel and cancel.is_set():
        return False                # removed while checking: nothing more is written
    return record(engine, account, found)


def connect(provider, account, progress, cancel=None, *, recheck=False):
    """Sign in (or, with ``recheck``, look in the background) and save the result."""
    try:
        with holding(provider, account) as folder:
            run_check(provider.engine, account,
                      lambda: _check(provider, account, folder, progress, cancel, recheck), cancel)
    except Exception as exc:        # noqa: BLE001 - the profile is busy or its folder is not valid
        record_failure(provider.engine, account, exc)


# ----- may this account be used for work now? ---------------------------------------------------

def stale(account, boot, now):
    """True unless the account was checked in this launch, recently, and nothing failed since."""
    at = account.get("checkedAt")
    if not at or account.get("checkedBoot") != boot:
        return True
    if account.get("failedAt") and account["failedAt"] > at:
        return True
    return (now - datetime.fromisoformat(at)).total_seconds() > FRESH_SECONDS


def readiness(account, need, target=None):
    """``(reason, kind)`` why ``account`` cannot do ``need`` ("signedIn", "links", "make" or "post")
    now, or ``("", "")``. ``target`` is the Facebook Page a Row posts to."""
    if not account:
        return MISSING, "technical"
    if account.get("standIn"):
        return capabilities.STAND_IN_NOTE, "login"
    if not account.get("connected"):
        return account.get("error") or NOT_CONNECTED, "login"
    if need == "signedIn":
        return "", ""
    check = (account.get("checks") or {}).get(need)
    if not check:
        return UNCHECKED.get(need, STALE), "technical"
    if not check.get("ok"):
        return check.get("reason") or UNCHECKED.get(need, STALE), check.get("kind", "technical")
    if need == "post" and account["service"] == "fb":
        reason = facebook_account.page_reason(account, target)
        if reason:
            return reason, "technical"
    return "", ""


@contextmanager
def ready_profile(provider, account_id, need, target=None):
    """For a queue step about to drive Chrome: ``(account, profile folder)`` held for this step
    alone, checked again first unless the last check is fresh. Raises ServiceError with
    ``nothing_sent=True`` when the account cannot do ``need``; only that part waits."""
    engine = provider.engine
    account = _live(engine, account_id)
    if account is None:
        raise ServiceError("technical", MISSING, nothing_sent=True)
    with holding(provider, account) as folder:
        if stale(account, engine.boot, engine.clock()):
            run_check(engine, account, lambda: _check(provider, account, folder, lambda s: None, None, True))
            account = _live(engine, account_id)
        reason, kind = readiness(account, need, target)
        if not reason and stale(account, engine.boot, engine.clock()):
            reason, kind = STALE, "technical"
        if reason:
            raise ServiceError(kind, reason, nothing_sent=True)
        yield account, folder
