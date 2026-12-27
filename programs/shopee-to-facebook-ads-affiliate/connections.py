"""Observe account login in the background and expose non-sensitive UI status."""

import threading
import accounts
import browser
from core import read, write
from triple_bridge import PROFILES

LOCK = threading.Lock()
STATES = {key: dict(connected=False, label="ยังไม่เชื่อมต่อ") for key in browser.SERVICES}
CACHE = browser.ROOT / "profiles" / "connections-state.json"
if CACHE.exists():
    saved = read(CACHE)
    for service in STATES:
        if isinstance(saved.get(service),dict) and isinstance(saved[service].get("connected"),bool):
            STATES[service].update({key:value for key,value in saved[service].items()
                                   if key in ("connected","label","pages","accounts","note","disabled")})
STARTED = set()
WAKE = {key: threading.Event() for key in browser.SERVICES}
PROFILE_LOCKS = {folder: threading.Lock() for folder, _ in browser.SERVICES.values()}


def remember():
    """Caller holds LOCK. Cache only verified UI metadata, never authentication data."""
    write(CACHE,{service:{key:value for key,value in state.items()
                         if key in ("connected","label","pages","accounts","note","disabled")}
                 for service,state in STATES.items()})


def observe(service):
    profile = PROFILES / browser.SERVICES[service][0]

    def authenticated():
        with LOCK:
            STATES[service].update(connected=True, label="เชื่อมแล้ว")
            STATES[service].pop("detail", None)
            remember()

    while True:
        with LOCK:
            connected = STATES[service].get("connected", False)
            disabled = STATES[service].get("disabled", False)
        if disabled:
            WAKE[service].wait(3)
            WAKE[service].clear()
            continue
        if not (profile / "Default").exists():
            WAKE[service].wait(3)
            WAKE[service].clear()
            continue
        if service == "meta":
            with LOCK:
                facebook_ready = STATES["ads"].get("connected", False)
                if not facebook_ready:
                    STATES["meta"] = dict(connected=False, label="เชื่อม Facebook ก่อน")
            if not facebook_ready:
                WAKE[service].wait(3)
                WAKE[service].clear()
                continue
        if not browser.remote(service):
            WAKE[service].wait(3)
            WAKE[service].clear()
            continue
        try:
            with PROFILE_LOCKS[browser.SERVICES[service][0]]:
                with LOCK:
                    if STATES[service].get("disabled"):
                        continue
                if not browser.remote(service):
                    continue
                result = None
                if connected:
                    if browser.remote(service):
                        with browser.session(service, inspect=True) as page:
                            accounts.assert_connected(page, service)
                            if service == "ads" and accounts.on_page_list(page):
                                pages = accounts.read_pages(page)
                                if pages:
                                    with LOCK:
                                        existing = {
                                            p["id"]: p
                                            for p in STATES[service].get("pages", [])
                                        }
                                    existing.update({p["id"]: p for p in pages})
                                    result = dict(
                                        pages=list(existing.values()), note=""
                                    )
                    else:
                        # A closed window retains the last verified sign-in.
                        WAKE[service].wait(3)
                        WAKE[service].clear()
                        continue
                else:
                    result = accounts.scan(service, on_authenticated=authenticated)
            if result is not None:
                with LOCK:
                    if STATES[service].get("disabled"):
                        continue
                    STATES[service] = dict(STATES[service], **result)
                    STATES[service].update(connected=True, label="เชื่อมแล้ว")
                    remember()
                if service != "ads" or (result.get("pages") and result.get("accounts")):
                    browser.close_setup_tab(service)
        except browser.MissingTab:
            pass
        except ValueError as exc:
            with LOCK:
                if STATES[service].get("disabled"):
                    continue
                STATES[service] = dict(connected=False, label="รอเข้าสู่ระบบ")
                if not str(exc).startswith("รอเข้าสู่ระบบ"):
                    STATES[service]["detail"] = str(exc)
        except (OSError, browser.PlaywrightError):
            with LOCK:
                if STATES[service].get("disabled"):
                    continue
                STATES[service] = dict(
                    connected=False, label="กำลังเชื่อมต่อ", detail="กำลังรอหน้าบัญชีโหลด"
                )
        except Exception:
            with LOCK:
                if STATES[service].get("disabled"):
                    continue
                STATES[service] = dict(
                    connected=False,
                    label="เชื่อมต่อไม่สำเร็จ",
                    detail="กดเข้าสู่ระบบเพื่อลองอีกครั้ง",
                )
        WAKE[service].wait(3 if not connected else 10)
        WAKE[service].clear()


def status():
    with LOCK:
        for service in browser.SERVICES:
            if service not in STARTED:
                STARTED.add(service)
                threading.Thread(target=observe, args=(service,), daemon=True).start()
        return {key: dict(value) for key, value in STATES.items()}


def login(service):
    if service == "meta":
        with LOCK:
            if not STATES["ads"].get("connected", False):
                raise ValueError("เชื่อม Facebook ให้เสร็จก่อน แล้วค่อยเข้าสู่ระบบ Meta AI")
    with PROFILE_LOCKS[browser.SERVICES[service][0]]:
        with LOCK:
            reset=STATES[service].get("disabled",False)
        if reset:
            browser.login(service,reset=True)
        else:
            browser.login(service)
        with LOCK:
            STATES[service] = dict(connected=False, label="รอเข้าสู่ระบบ")
            remember()
    status()
    WAKE[service].set()


def disconnect(service):
    if service not in browser.SERVICES:
        raise ValueError("ไม่พบบริการ")
    with PROFILE_LOCKS[browser.SERVICES[service][0]], LOCK:
        affected={service}
        if service=="ads":
            affected.add("meta")
        if service=="meta" and browser.SERVICES["ads"][0]==browser.SERVICES[service][0]:
            affected.add("ads")
        for key in affected:
            STATES[key]=dict(connected=False,label="ยกเลิกการเชื่อมต่อแล้ว",disabled=True)
            WAKE[key].set()
        remember()
    return {"services":sorted(affected)}


def reload_pages():
    with PROFILE_LOCKS[browser.SERVICES["ads"][0]]:
        with LOCK:
            if not STATES["ads"].get("connected"):
                raise ValueError("เชื่อม Facebook ก่อน")
        with browser.session("ads") as page:
            accounts.visit(page,browser.SERVICES["ads"][1],"ads")
            accounts.assert_connected(page,"ads")
            result=accounts.facebook_assets(page)
        with LOCK:
            STATES["ads"].update(result)
            remember()
    return result


def refresh(service):
    with LOCK:
        STATES[service] = dict(connected=False, label="กำลังเชื่อมต่อ")
    status()
    WAKE[service].set()
