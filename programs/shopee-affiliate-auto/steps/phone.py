"""Phase 5: Shopee Video through the phone (``phones/publish.py``). Contract in providers.py.

``task["intent"]`` decides what happens on the phone: "draft" saves a Shopee draft, "publish" posts.
Anything else — missing, "hold", "preview", an old task — is refused before the phone is touched.

What the engine gets back:
  * ``{"state": "draft", "receipt": {...,"kind": "draft"}}`` — a draft saved in the Shopee app. NOT a
    post: it must never be counted or shown as "done".
  * ``{"state": "done", "receipt": {...,"kind": "post"}, "url": ""}`` — posted (Shopee shows no link).
  * ``{"state": "absent"}`` — ``checkOnly`` and this program never pressed send for this task.
  * ``PhoneWait`` (a ServiceError, ``nothing_sent=True``, ``.wait`` seconds) — nothing was sent and it
    clears by itself: kind "phone" when the phone is unplugged or locked (only this phone's leg is held
    until a scan sees it ready again), kind "technical" when Triple Bot is using the phone.
  * every fresh answer adds ``"evidence"``: screenshot names saved in tasks/<id>/.
  * ``ServiceError(..., nothing_sent=True)`` — refused with the reason; nothing reached Shopee.
    With ``withdrawn=True`` nobody wants it sent any more (paused, cancelled, too late).
  * ``ServiceError("phone", ...)`` without ``nothing_sent`` — send was pressed and the result is not
    known. A person must look in the Shopee app; it is never pressed again by itself.

What a post learns about the phone goes to the phone page too (``PhoneService.post_ended``): it is newer
than the last scan, and the only time this program sees whether the Shopee app is signed in.
"""
import capabilities
from errors import ServiceError
from phones.adb import Adb
from phones.publish import Publisher, Refused, Unsure

NEEDS = dict(draft="phoneDraft", publish="publishPh")
NO_INTENT = "งานนี้ยังไม่ได้เลือกว่าจะบันทึกแบบร่างหรือโพสต์ จึงไม่ส่งอะไรไปที่มือถือ"
WAIT_S = 120


class PhoneWait(ServiceError):
    """Nothing was sent; the phone is not available right now. ``wait`` is when to look again."""

    def __init__(self, message, kind="technical", wait=WAIT_S):
        super().__init__(kind, message, nothing_sent=True)
        self.wait = wait


def publisher(provider):
    """The provider's own (tests set ``provider.phone_publisher``), else one on the pinned adb."""
    found = getattr(provider, "phone_publisher", None)
    return found if found is not None else Publisher(Adb(), provider.engine.root)


def _still_wanted(provider, claimed, need):
    """Asked again right before the phone is taken and right before send is pressed. ``claimed`` is the
    copy of the task this step works with."""
    engine = provider.engine
    if engine.closed.is_set() or (engine.allowed and not engine.allowed()):
        return False
    if not capabilities.allowed(provider.capabilities(), need):
        return False
    with engine.lock:
        state = engine.get("state")
    task = next((t for t in state["tasks"] if t["id"] == claimed["id"]), None)
    if not task or task["stage"] == "cancelled" or task.get("intent") not in NEEDS:
        return False
    refuse = getattr(engine, "refuse_send", None)       # too late, held, or another phone chosen since
    return not (refuse and refuse(claimed, "ph"))


def _tell_phone_page(provider, task, state, seen):
    phones = getattr(provider.engine, "phones", None)
    if phones is None or not seen:
        return
    account = ((task.get("config") or {}).get("dest") or {}).get("ph") or {}
    serial = next((a.get("serial") for a in state["accounts"] if a["id"] == account.get("account")), "")
    if serial:
        phones.post_ended(serial, seen)


def perform(provider, task, state, step):
    intent = task.get("intent")
    if intent not in NEEDS:
        raise ServiceError("technical", NO_INTENT, nothing_sent=True)
    why = capabilities.reason(provider.capabilities(), NEEDS[intent])
    if why:
        raise ServiceError("technical", why, nothing_sent=True)
    leg = (task.get("legs") or {}).get(step) or {}
    try:
        done = publisher(provider).run(task, state, leg,
                                       still_wanted=lambda: _still_wanted(provider, task, NEEDS[intent]))
        if done.get("evidence"):        # really driven now, not answered from the journal
            _tell_phone_page(provider, task, state, "signedIn")
        return done
    except Refused as exc:
        _tell_phone_page(provider, task, state, exc.state)
        if exc.wait:
            raise PhoneWait(str(exc), exc.kind) from None
        raise ServiceError(exc.kind, str(exc), nothing_sent=True, withdrawn=exc.withdrawn) from None
    except Unsure as exc:
        raise ServiceError("phone", str(exc)) from None
