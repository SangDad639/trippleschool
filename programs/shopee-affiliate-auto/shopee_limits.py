"""One request budget per verified Shopee owner. Products and credentials stay on their own card."""
from contextlib import contextmanager
from datetime import datetime
import hashlib

from errors import ServiceError
from scheduler import BKK
import shopee_api as api

_REASONS = {
    "verify_traffic": "Shopee ส่งไปหน้าตรวจสอบการใช้งาน",
    "antibot": "Shopee ปฏิเสธคำขอด้วยรหัส 90309999",
    "http_429": "Shopee จำกัดจำนวนคำขอ (HTTP 429)",
}
_HOLDS = {"captcha": "Shopee ขอให้ยืนยันตัวตน ตรวจสถานะในหน้าบัญชี",
          "login": "กรุณาเข้าสู่ระบบ Shopee Affiliate อีกครั้งในหน้าบัญชี"}


def _owner(account):
    # A display label chosen by the user is never an identity.
    if not (account.get("owner") or account.get("connected") or account.get("checkedAt")):
        return ""
    value = (account.get("owner") or account.get("email") or "").strip().casefold()
    return "owner:" + hashlib.sha256(value.encode()).hexdigest() if value else ""


def _keys(account, state):
    key, owner = account["id"], _owner(account)
    if not owner:
        return (key,)
    return (key, owner, *(a["id"] for a in state["accounts"]
                          if a["service"] == "sp" and a["id"] != key and _owner(a) == owner))


def owner_lock(provider, account):
    return provider.account_lock("shopee:" + (_owner(account) or account["id"]))


def _until(stamp):
    return datetime.fromtimestamp(stamp, BKK).isoformat(timespec="seconds")


def message(until):
    end = datetime.fromtimestamp(until, BKK).strftime("%d/%m %H:%M:%S")
    return f"โปรแกรมจำกัดการใช้งาน Shopee ชั่วคราว ลองใหม่หลัง {end} น. (เวลาไทย)"


def blocker(provider, account, *, recheck=False, state=None):
    """Block probes even for direct API calls. Only visible login can resolve a challenge."""
    if account.get("service") != "sp" or not hasattr(provider, "cooldown"):
        return ""
    state = state if state is not None else provider.engine.snapshot()
    left, until, _ = provider.cooldown.window(_keys(account, state))
    if left:
        return message(until)
    if recheck:
        return _HOLDS.get(state.get("holds", {}).get(account["id"]), "")
    return ""


def wall(provider, account, reason, seconds, *, step="search"):
    keys = _keys(account, provider.engine.snapshot())
    wait = provider.cooldown.wall(keys[0], seconds, peers=keys[1:], cause=step + "/" + reason,
                                 escalate=reason != "http_429")
    note(provider, account, step, "unknown", "คำขอล่าสุดถูกจำกัด รอตรวจจากงานครั้งถัดไป")
    return wait


def calm(provider, account):
    keys = _keys(account, provider.engine.snapshot())
    provider.cooldown.calm(keys[0], peers=keys[1:])


def wait_text(provider, account, busy):
    return blocker(provider, account) or str(busy)


def note(provider, account, step, status, text):
    """Only direct observations in this launch. Never display an old login as a verified link."""
    if not hasattr(provider, "sho_results"):
        return
    event = dict(state=status, text=text, at=provider.engine.clock().isoformat())
    with provider.guard:
        provider.sho_results[account["id"], step] = event


def manual_verification(provider, account, state, saved):
    """Development test only, for a pending human check on the original account."""
    if (provider.MODE != "development" or account["service"] != "sp" or account.get("standIn")
            or state["holds"].get(account["id"]) != "captcha"):
        return 0
    from shopee_portal import WALL_PAUSE
    return provider.cooldown.verification_window(_keys(account, state), saved, WALL_PAUSE)


def release_for_verification(provider, account, state, expected):
    from shopee_portal import WALL_PAUSE
    keys = _keys(account, state)
    if any(key in provider.engine.busy for key in keys):
        raise ValueError("บัญชีนี้กำลังทำงานอยู่")
    until = manual_verification(provider, account, state, provider.cooldown._all())
    if not until or expected != _until(until):
        raise ValueError("ยังลองยืนยันไม่ได้ หรือสถานะการพักเปลี่ยนแล้ว")
    provider.cooldown.retry_verification(keys, WALL_PAUSE, until)


def describe(provider, state):
    """Annotate only a copy for the UI, never the saved accounts or Flow config."""
    if not hasattr(provider, "sho_results") or provider.MODE == "simulation":
        return
    saved = provider.cooldown._all()
    with provider.guard:
        events = provider.sho_results.copy()
    for account in state["accounts"]:
        if account["service"] != "sp":
            continue
        key = account["id"]
        keys = _keys(account, state)
        left, until, cause = provider.cooldown.window(keys, saved)
        hold = state.get("holds", {}).get(key, "")
        hold = hold if hold in _HOLDS else ""
        reason = _HOLDS.get(hold, "")
        step, _, code = cause.partition("/")
        if left:
            reason = _REASONS.get(code, "โปรแกรมยังอยู่ในช่วงพักที่บันทึกไว้ ไม่พบสาเหตุเดิม")
        status = dict(remaining=left, until=_until(until) if left else "", reason=reason,
                      shared=len(keys) > 2, hold=hold)
        if hold == "login" and api.listing_only_failure(account):
            status["listDenied"] = True
            if not left:
                status["reason"] = "อ่านรายการสินค้าใหม่ไม่ได้"
        if left and manual_verification(provider, account, state, saved):
            status["canVerifyNow"] = True
        for part in ("search", "link"):
            event = events.get((key, part), dict(state="unknown", text="ยังไม่ได้ตรวจในรอบนี้", at=""))
            if left:
                text = reason if part == step else ("พักการค้นหาชั่วคราว" if part == "search"
                                                   else "พักการสร้างลิงก์ใหม่ ยังใช้ลิงก์ที่ยืนยันไว้ได้")
                event = dict(state="wait", text=text, at="")
            elif hold:
                event = dict(state="wait", text=status["reason"], at="")
            status[part] = event
        account["spStatus"] = status


def log_check(engine, state, key, screens, paused):
    """Keep only the observed screen types and final outcome in the Flow history."""
    rows = [r for r in state["rows"] if r.get("sp") == key]
    if not rows:
        return
    parts = ["ตรวจบัญชี Shopee"]
    if "loginRequired" in screens:
        parts.append("พบหน้าเข้าสู่ระบบ")
    if "challenge" in screens:
        parts.append("พบ CAPTCHA")
    if paused:
        parts.append("พักตามเวลาที่แสดงในหน้าบัญชี")
    elif key in state["holds"]:
        parts.append("ยังตรวจไม่ผ่าน")
    else:
        parts.append("ตรวจผ่าน" if screens else "ตรวจผ่านโดยไม่พบหน้าล็อกอินหรือ CAPTCHA")
    for row in rows:
        engine.event(row, " · ".join(parts))
    engine.commit(state)


def probe_wait(provider, account):
    if provider.pace is None:
        return 0
    return provider.pace.window(_keys(account, provider.engine.snapshot()))[0]


def record_probe(provider, account):
    from shopee_search import WALK_GAP
    if provider.pace is not None:
        keys = _keys(account, provider.engine.snapshot())
        provider.pace.start(keys[0], WALK_GAP, peers=keys[1:])


class _Pace:
    """Both pasted product lookups and keyword searches share the same spacing."""
    def __init__(self, pace, keys):
        self.pace, self.keys = pace, keys

    def remaining(self, key):
        return self.pace.window(self.keys)[0]

    def start(self, key, seconds):
        self.pace.start(key, seconds, peers=self.keys[1:])


@contextmanager
def requests(provider, account):
    """Serialize aliases. Re-read timers inside the lock, before opening any portal."""
    with owner_lock(provider, account), provider.account_lock(account["id"]):
        state = provider.engine.snapshot()
        keys = _keys(account, state)
        left, _, _ = provider.cooldown.window(keys)
        if left:
            raise api.ShopeeBusy("paused", left)
        hold = state.get("holds", {}).get(account["id"])
        if hold in _HOLDS:
            raise ServiceError(hold, _HOLDS[hold], nothing_sent=True)
        yield _Pace(provider.pace, keys) if provider.pace and provider.MODE != "simulation" else None


class ObservedPortal:
    """Observe real portal calls only. A cached result never resets the refusal counter."""
    def __init__(self, provider, account, portal):
        self.provider, self.account, self.portal = provider, account, portal
        self.asked = False

    def __getattr__(self, name):
        work = getattr(self.portal, name)
        if name not in ("image", "resolve"):
            return work

        def checked(*args, **kwargs):
            # An image or redirect can be throttled too. Its success is not a search/link probe.
            try:
                return work(*args, **kwargs)
            except api.ShopeeBusy as busy:
                busy.seconds = wall(self.provider, self.account, busy.reason, busy.seconds, step="link")
                raise
        return checked

    def _call(self, step, work, *args):
        self.asked = True
        try:
            return work(*args)
        except api.ShopeeBusy as busy:
            busy.seconds = wall(self.provider, self.account, busy.reason, busy.seconds, step=step)
            raise
        except Exception as exc:
            reason = _HOLDS.get(getattr(exc, "kind", ""))
            if not reason:
                reason = ("อ่านรายการสินค้าไม่สำเร็จ" if step == "search" else "สร้างลิงก์สำหรับสินค้านี้ไม่สำเร็จ")
            note(self.provider, self.account, step, "error", reason)
            raise

    def fetch(self, groups):
        found = self._call("search", self.portal.fetch, groups)
        note(self.provider, self.account, "search", "ok", "อ่านรายการสินค้าจาก Shopee ได้")
        return found

    def link(self, shop_id, item_id):
        link = self._call("link", self.portal.link, shop_id, item_id)
        if api.is_short_link(link):
            note(self.provider, self.account, "link", "unknown", "ได้ลิงก์แล้ว รอตรวจปลายทาง")
        return link

    def link_checked(self, result):
        if result == "same":
            note(self.provider, self.account, "link", "ok", "ตรวจลิงก์ Affiliate แล้ว ตรงกับสินค้า")
        elif result == "different":
            note(self.provider, self.account, "link", "error", "ลิงก์เปิดไปสินค้าอื่น")
        else:
            note(self.provider, self.account, "link", "unknown", "ได้ลิงก์แล้ว ยังยืนยันปลายทางไม่ได้")
