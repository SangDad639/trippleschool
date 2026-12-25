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
  * ``ServiceError("phone", ...)`` without ``nothing_sent`` — send was pressed and the result is not
    known. A person must look in the Shopee app; it is never pressed again by itself.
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


def _still_wanted(provider, task_id, need):
    """Asked again right before the phone is taken and right before send is pressed."""
    engine = provider.engine
    if engine.closed.is_set() or (engine.allowed and not engine.allowed()):
        return False
    if not capabilities.allowed(provider.capabilities(), need):
        return False
    with engine.lock:
        state = engine.get("state")
    task = next((t for t in state["tasks"] if t["id"] == task_id), None)
    return bool(task) and task["stage"] != "cancelled" and task.get("intent") in NEEDS


def perform(provider, task, state, step):
    intent = task.get("intent")
    if intent not in NEEDS:
        raise ServiceError("technical", NO_INTENT, nothing_sent=True)
    why = capabilities.reason(provider.capabilities(), NEEDS[intent])
    if why:
        raise ServiceError("technical", why, nothing_sent=True)
    leg = (task.get("legs") or {}).get(step) or {}
    try:
        return publisher(provider).run(task, state, leg,
                                       still_wanted=lambda: _still_wanted(provider, task["id"], NEEDS[intent]))
    except Refused as exc:
        if exc.wait:
            raise PhoneWait(str(exc), exc.kind) from None
        raise ServiceError(exc.kind, str(exc), nothing_sent=True) from None
    except Unsure as exc:
        raise ServiceError("phone", str(exc)) from None
