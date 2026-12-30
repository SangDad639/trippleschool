"""Connect and check Shopee, Meta AI, Facebook and YouTube accounts, each in its Chrome profile: this
program's own at ``<data>/profiles/<account id>``, or for a shared account the one another Triple School
program signed in (``sharedProfile``, shared_logins.py). The person signs in by hand in a normal Chrome
window; nothing here types a password, posts, comments or generates.

What a check saves on the account, each part on its own:
  connected        signed in, from a real check only (engine.set_account stamps checkedAt, checkedBoot)
  checks           {signedIn, links (Shopee), make (Meta AI), post (Facebook, YouTube)}: {ok, reason, at}
  accountName      who is signed in; ``owner`` is the identity that must never change under the same id
  error, failedAt  why the latest check failed; checkedAt stays the time of the last successful one

One account is one profile. ``holding`` keeps two jobs from driving one profile at once: it takes
Provider.account_lock for the account and for the folder, and marks the folder's ``profile:`` key in
engine.busy the way scheduler.busy_keys does. For a shared account the queue has already reserved that key
for the step it starts, so the step says which keys are its own (``queue_keys``). Work that drives Chrome for
an account goes through ``ready_profile``, which never trusts a result from an earlier launch or one older
than FRESH_SECONDS. ``check_at_launch`` looks again at every account once when the program starts.

The sign-in wait is ported from TB cdp_login.py; Google's sign-in page is not watched (see AWAY_HOSTS).
"""
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

import capabilities
import chrome_session
import facebook_account
import meta_account
import shopee_api as api
import shopee_chrome as chrome
import shopee_limits
import shopee_portal
import youtube_account
from chrome_session import ProfileBusy
from errors import ServiceError
from rows import DESTS
from scheduler import busy_keys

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
    return capabilities.reason(declare() if declare else None, capabilities.CONNECT[service])


# ----- one profile, one job at a time ------------------------------------------------------------

def profile_folder(provider, account):
    shared = account.get("sharedProfile")
    return Path(shared) if shared else provider.profile(account["id"])


def profile_key(folder):
    """The same key scheduler.busy_keys reserves for a shared profile."""
    return "profile:" + str(Path(folder).resolve()).lower()


def queue_keys(task, state, step):
    """The keys the queue reserved in engine.busy for this very step and gives back itself when it ends.
    Empty outside the queue (the clip page): only the queue marks what it starts as ``running``."""
    started = task["legs"][step] if step in DESTS else task
    return busy_keys(state, task, step) if started.get("running") else frozenset()


@contextmanager
def holding(provider, account, wait=LOCK_SECONDS, *, reserved=frozenset()):
    """This account's profile for this job alone. Raises ProfileBusy when another job has it. ``reserved``:
    keys already taken in engine.busy for this same job. The locks still keep out anyone else."""
    folder = profile_folder(provider, account)
    key, engine = profile_key(folder), provider.engine
    with engine.lock:
        take = key not in engine.busy
        if not take and key not in reserved:
            raise ProfileBusy(BUSY)
        engine.busy.add(key)
    taken = []
    try:
        for lock in (provider.account_lock(account["id"]), provider.account_lock(key)):
            if not lock.acquire(timeout=wait):
                raise ProfileBusy(BUSY)
            taken.append(lock)
        yield folder
    finally:
        for lock in reversed(taken):
            lock.release()
        if take:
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
    with chrome_session.tab(folder) as page:
        page.goto(module.URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(module.SETTLE_MS)
        if not module.signed_in(page):
            raise ServiceError("login", module.SIGNED_OUT)
        return module.inspect(page, progress, cancel)


def _shopee_look(folder, progress):
    progress("checking")
    with chrome.background_tab(folder, show_verification=True) as page:
        page.goto(shopee_portal.OFFER_PAGE, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(shopee_portal.SETTLE_LIST * 1000)
        shopee_portal.require(page)
        name = shopee_portal.profile_name(page)
    if not name:
        raise ServiceError("login", "กรุณาเข้าสู่ระบบ Shopee Affiliate อีกครั้ง")
    return name


def _shopee(provider, account, folder, progress, cancel, recheck):
    # A profile look is not a product search or a link check. Probe the list only
    # on first sign-in or when the user is resolving a pending verification.
    with provider.engine.lock:
        held = provider.engine.get("state")["holds"].get(account["id"])
    check_access = not recheck and (held in ("captcha", "login") or not account.get("checkedAt")
                                    or not account.get("connected"))

    def probe_allowed(name):
        # A new card may turn out to belong to an owner who is already paused.
        before = account.get("checkedAt") and (account.get("owner") or account.get("email"))
        if before and name != before:
            return False
        resolved = dict(account, owner=name, email=name)
        if shopee_limits.blocker(provider, resolved):
            return False
        # A pending challenge must be shown in the visible sign-in, never cleared
        # by a profile-only result. Ordinary duplicate cards can skip this probe.
        return held in ("captcha", "login") or not shopee_limits.probe_wait(provider, resolved)

    try:
        name, refused = (_shopee_look(folder, progress), "") if recheck else \
            shopee_portal.sign_in(folder, progress, cancel, check_access=check_access, probe_allowed=probe_allowed)
    except api.ShopeeBusy as busy:
        if getattr(busy, "checked_owner", "") and getattr(busy, "step", "") == "link":
            name, refused = busy.checked_owner, "link/" + busy.reason
        else:
            shopee_limits.wall(provider, account, busy.reason, busy.seconds)
            raise ServiceError("technical", str(busy)) from busy
    # Record the result only after record() has verified the owner. A successful
    # sign-in never proves that a real affiliate link can be made.
    return dict(name=name, owner=name, email=name, checks=dict(signedIn=_OK),
                _spProbe=refused or ("passed" if check_access else "profile"))


def _save_shopee_probe(provider, account, result):
    if result == "profile":
        return
    shopee_limits.record_probe(provider, account)
    step = "search"
    if result.startswith("link/"):
        step, result = result.split("/", 1)
        shopee_limits.note(provider, account, "search", "ok", "ตรวจรายการสินค้าแล้ว")
    if result in ("verify_traffic", "antibot", "http_429"):
        seconds = shopee_portal.RATE_PAUSE if result == "http_429" else shopee_portal.WALL_PAUSE
        shopee_limits.wall(provider, account, result, seconds, step=step)
    elif result == "passed":
        shopee_limits.note(provider, account, "search", "ok", "ตรวจรายการสินค้าแล้ว")
    elif result != "captcha":
        text = ("เชื่อมต่อ Shopee ไม่สำเร็จ" if result == "network" else
                "อ่านผลตรวจรายการสินค้าไม่ได้" if result == "unreadable" else "ตรวจรายการสินค้าไม่สำเร็จ")
        shopee_limits.note(provider, account, "search", "error", text)


def _check(provider, account, folder, progress, cancel, recheck):
    """-> the verdict of one live check. The slow part: never called under engine.lock."""
    if account.get("sharedProfile"):
        import shared_logins        # it imports this module too
        return shared_logins.check(account, progress, cancel)
    if account["service"] == "sp":
        return _shopee(provider, account, folder, progress, cancel, recheck)
    module = MODULES[account["service"]]
    return (look if recheck else sign_in)(folder, module, progress, cancel)


# ----- what a check found, saved ---------------------------------------------------------------

def _live(engine, account_id):
    with engine.lock:
        return next((a for a in engine.get("state")["accounts"] if a["id"] == account_id), None)


def _hold(engine, account_id, values, kind="login"):
    """Save ``values`` and stop the work waiting on this account until it is signed in again."""
    with engine.lock:
        state = engine.get("state")
        account = next((a for a in state["accounts"] if a["id"] == account_id), None)
        if account is None:
            return
        account.update(values)
        state["holds"][account_id] = kind
        engine.commit(state)


def record(engine, account, found):
    """Save a signed-in verdict. Returns False when nothing was saved: the account is gone, or the
    window is signed in as someone else, which must never inherit this account's work."""
    key, now = account["id"], engine.clock().isoformat()
    with engine.lock:
        live = _live(engine, key)
        if live is None:
            return False
        # What a source program noted before the first check here (shared_logins.py) is not this program's evidence.
        before = live.get("checkedAt") and (live.get("owner") or (live["service"] == "sp" and live.get("email"))) or ""
        owner = str(found.get("owner") or "")
        if owner and before and owner != before:
            reason = IDENTITY.format(now=found.get("name") or owner, before=live.get("accountName") or before)
            _hold(engine, key, dict(connected=False, error=reason, failedAt=now,
                                    checks=dict(signedIn=dict(ok=False, reason=reason, at=now))))
            return False
        module = MODULES.get(live["service"])
        values = module.merge(live, found) if module else dict(found)
        probe = values.pop("_spProbe", None)
        checks = dict({"signedIn": _OK}, **(values.pop("checks", None) or {}))
        if probe:
            _save_shopee_probe(engine.provider, dict(live, owner=owner, email=owner), probe)
            checks["links"] = dict(ok=None, reason=UNCHECKED["links"])
        for gone in ("connected", "name", "owner", "checkedAt", "checkedBoot"):
            values.pop(gone, None)
        values.update(checks={k: dict(v, at=now) for k, v in checks.items()}, error="", failedAt="")
        if owner:
            values["owner"] = owner
        if found.get("name"):
            values["accountName"] = str(found["name"])[:120]
        if probe == "captcha":
            _hold(engine, key, dict(values, connected=True, checkedAt=now, checkedBoot=engine.boot), "captcha")
            return True
        engine.set_account(key, connected=True, **values)
        # Only a successful access check can clear a CAPTCHA. A verified sign-in
        # followed by a timed refusal resolves login alone. Leave the cooldown,
        # retries and any pending destination decisions unchanged.
        if not probe or probe == "passed":
            engine.clear_hold(key)
        elif (owner and live["service"] == "sp" and probe.removeprefix("link/") in
              ("verify_traffic", "antibot", "http_429")):
            state = engine.get("state")
            if state["holds"].get(key) == "login":
                del state["holds"][key]
                engine.commit(state)
    return True


def record_failure(engine, account, error):
    """A signed-out answer holds the account; any other failure only says why, so a working
    account is not dropped because Chrome or the network failed once."""
    now = engine.clock().isoformat()
    if account.get("service") == "sp" and isinstance(error, ServiceError) and error.kind == "captcha":
        _hold(engine, account["id"], dict(error=str(error)[:300], failedAt=now), "captcha")
        return
    if isinstance(error, ServiceError) and error.kind == "login" and not engine.cut_off():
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
    except ProfileBusy:
        raise                       # nothing was looked at, so nothing was learned about the account
    except Exception as exc:        # noqa: BLE001 - every failure is saved on the account card
        if not (cancel and cancel.is_set()):
            record_failure(engine, account, exc)
        return False
    if cancel and cancel.is_set():
        return False                # removed while checking: nothing more is written
    return record(engine, account, found)


def connect(provider, account, progress, cancel=None, *, recheck=False):
    """Sign in (or, with ``recheck``, look in the background) and save the result."""
    if account.get("service") == "sp" and shopee_limits.blocker(provider, account, recheck=recheck):
        return
    try:
        with holding(provider, account) as folder:
            if account.get("service") == "sp" and shopee_limits.blocker(provider, account, recheck=recheck):
                return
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
    now, or ``("", "")``. ``target`` is the Facebook Page or YouTube channel a Row posts to; one that is gone
    answers kind "target", for the person to choose again."""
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
    if need == "post" and (target or account["service"] == "fb"):
        return MODULES[account["service"]].post_problem(account, target)
    if not check.get("ok"):
        return check.get("reason") or UNCHECKED.get(need, STALE), check.get("kind", "technical")
    return "", ""


@contextmanager
def ready_profile(provider, account_id, need, target=None, *, reserved=frozenset()):
    """For a queue step about to drive Chrome: ``(account, profile folder)`` held for this step
    alone, checked again first unless the last check is fresh. Raises ServiceError with
    ``nothing_sent=True`` when the account cannot do ``need``; only that part waits.
    A step the queue started passes ``reserved=queue_keys(task, state, step)``."""
    engine = provider.engine
    account = _live(engine, account_id)
    if account is None:
        raise ServiceError("technical", MISSING, nothing_sent=True)
    with holding(provider, account, reserved=reserved) as folder:
        if account.get("service") == "sp" and (blocked := shopee_limits.blocker(provider, account, recheck=True)):
            raise ServiceError("technical", blocked, nothing_sent=True)
        if stale(account, engine.boot, engine.clock()):
            run_check(engine, account, lambda: _check(provider, account, folder, lambda s: None, None, True))
            account = _live(engine, account_id)
        reason, kind = readiness(account, need, target)
        if not reason and stale(account, engine.boot, engine.clock()):
            reason, kind = account.get("error") or STALE, "technical"
        if reason:
            raise ServiceError(kind, reason, nothing_sent=True)
        yield account, folder


# ----- once, when the program starts --------------------------------------------------------------

def _look_at_launch(provider, account):
    """Connected before, or a shared sign-in its own program says is connected. Never a service this
    build cannot connect, and never Shopee while it asked for a pause."""
    if not (account.get("connected") or (account.get("sharedProfile") and account.get("sourceConnected"))):
        return False
    if account["service"] not in SERVICES or account.get("standIn") or refusal(provider, account):
        return False
    return not (account["service"] == "sp" and shopee_limits.blocker(provider, account, recheck=True))


def _recheck(server, account):
    """One background look, with the bookkeeping of start.Handler.connect, so the card shows it and removing
    the account stops it. An account or profile at work is left alone: its own step checks it."""
    engine, key, cancellation = server.engine, account["id"], threading.Event()
    folder = profile_key(profile_folder(engine.provider, account))
    with engine.lock:
        live = _live(engine, key)
        if live is None or not stale(live, engine.boot, engine.clock()) or {key, folder} & engine.busy:
            return
        server.login_cancel[key], server.login_status[key] = cancellation, "checking"
        engine.busy.add(key)

    def progress(status):
        with engine.lock:
            if not cancellation.is_set():
                server.login_status[key] = status

    try:
        engine.provider.connect(account, progress, cancellation, recheck=True)
    finally:
        with engine.lock:
            server.login_status.pop(key, None)
            server.login_cancel.pop(key, None)
            engine.busy.discard(key)


def _recover_timed_logins(engine):
    """Older builds kept a login hold even after a successful interactive sign-in.
    Require the same card's recorded sign-in, list probe and refusal to coincide.
    A prior login, a sibling's timer or a background profile check is insufficient.
    """
    from shopee_search import WALK_GAP, _ESCALATE
    provider = engine.provider
    if not getattr(provider, "pace", None) or not hasattr(provider, "cooldown"):
        return
    with engine.lock:
        state = engine.get("state")
        changed = False
        for account in state["accounts"]:
            key = account["id"]
            signed = (account.get("checks") or {}).get("signedIn") or {}
            if (account["service"] != "sp" or state["holds"].get(key) != "login"
                    or not account.get("connected") or account.get("standIn") or account.get("error")
                    or not account.get("owner") or account["owner"] != account.get("email")
                    or signed.get("ok") is not True or not signed.get("at")):
                continue
            try:
                stamp = datetime.fromisoformat(signed["at"]).timestamp()
                checked = datetime.fromisoformat(account["checkedAt"]).timestamp()
            except (TypeError, ValueError, KeyError, OverflowError, OSError):
                continue
            left, until, cause = provider.cooldown.window([key])
            step, _, reason = cause.partition("/")
            if (not left or step not in ("search", "link")
                    or reason not in ("verify_traffic", "antibot", "http_429")):
                continue
            delays = ((shopee_portal.RATE_PAUSE,) if reason == "http_429" else
                      tuple(shopee_portal.WALL_PAUSE * n for n in _ESCALATE))
            probe = provider.pace.window([key])[1] - WALK_GAP
            if (abs(checked - stamp) <= 3 and abs(probe - stamp) <= 3
                    and any(abs(until - stamp - delay) <= 3 for delay in delays)):
                del state["holds"][key]
                changed = True
        if changed:
            engine.commit(state)


def _launch_round(server):
    import shared_logins
    engine = server.engine

    def stopped():
        return engine.closed.is_set() or engine.paused or not server.account.allowed()
    if stopped():
        return
    shared_logins.add_to(engine, shared_logins.discover())
    _recover_timed_logins(engine)
    state = engine.snapshot()
    # Prefer the card a Flow uses and avoid opening the same Shopee account twice on startup.
    used = {r.get("sp") for r in state["rows"] if r["active"] or r.get("primeReserve")}
    checked = set()
    for account in sorted(state["accounts"], key=lambda a: a["id"] not in used):
        if stopped():
            return
        if account["service"] == "sp":
            keys = shopee_limits._keys(account, state)
            if checked.intersection(keys):
                continue
            checked.update(keys)
            # A recent login or reserve fill needs no extra visit to the product page.
            # Do not mark the account fresh or clear any holds on this basis.
            last = max((r.get("reserveCheck", {}).get("last", 0)
                        for r in state["rows"] if r.get("sp") in keys), default=0)
            for a in state["accounts"]:
                if a["id"] in keys and a.get("checkedAt"):
                    last = max(last, datetime.fromisoformat(a["checkedAt"]).timestamp())
            if engine.clock().timestamp() - last < FRESH_SECONDS:
                continue
        if _look_at_launch(engine.provider, account):
            _recheck(server, account)


def check_at_launch(server):
    """Take over the sign-ins other programs hold, then look again at each account that was connected before,
    one at a time in the background. Never waits for a sign-in and never shows a window. Call it once, when the
    Triple School account is allowed: it stops when that ends or the program closes. -> the thread, or None in
    simulation, where nothing is real."""
    if getattr(server.engine.provider, "MODE", "production") == "simulation":
        return None
    thread = threading.Thread(target=_launch_round, args=(server,), daemon=True)
    thread.start()
    return thread
