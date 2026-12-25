"""State of one clip on each destination. Every destination succeeds or fails on its own.

A task's ``intent`` says what a person asked for, apart from how far the work got (``stage``):
  preview  look only: ends at review, never sent anywhere
  hold     keep the clip ready; nothing is sent until a person says so ("เก็บไว้รอโพสต์")
  draft    save it as a draft in the app, never public ("บันทึกแบบร่าง")
  publish  post it at its time
A task with no clear intent (data from an earlier build) is held for a person, never turned into a post.

Before a destination is sent anything, ``leg["sent"]`` records once what is being sent (``kind``
publish | draft | comment, the intent, when). It is written in the same commit that claims the step,
so a cut-off program finds it and only looks for the result (``submitted``) instead of sending again.
"""
from datetime import timedelta
import re

from errors import ServiceError
from rows import DESTS

LATE_MAX = timedelta(hours=2)
MAX_ATTEMPTS = 5
COMMENT_WAIT = 60
HUMAN = {"login", "captcha", "credit", "phone", "target"}
TERMINAL = {"done", "partial", "missed", "review", "cancelled", "drafted"}
LEG_DONE = {"done", "failed", "missed", "draft"}
INTENTS = ("preview", "hold", "draft", "publish")
SENDING = ("draft", "publish")            # the intents that may send something
UNCLEAR = "งานจากรุ่นก่อนไม่ได้ระบุว่าจะโพสต์หรือไม่ พักไว้ให้ตรวจ กดส่งเองเมื่อพร้อม"
NO_PHONE = "ยังไม่ได้เลือกมือถือ เก็บคลิปไว้ เลือกมือถือในปลายทางแล้วกดลองใหม่"
_EVIDENCE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,80}")


def backoff(attempts):
    return min(900, 10 * 2 ** min(attempts, 6))


def new_legs(row, deadline):
    made = {}
    for key in DESTS:
        if not row["dest"][key]["on"]:
            continue
        made[key] = {"state": "wait", "attempts": 0, "retryAt": 0, "note": "", "deadline": deadline}
        if key == "ph" and not row["dest"]["ph"].get("account"):
            # Never chosen: the clip is still made, but nothing goes to a phone nobody picked.
            made[key].update(state="hold", holdKind="noPhone", note=NO_PHONE)
    return made


def intent_of(task):
    """The saved intent; old tasks are read the way ``settle_intent`` would set them."""
    if task.get("intent") in INTENTS:
        return task["intent"]
    return "preview" if task.get("test") and not task.get("publish") else "hold"


def settle_intent(task):
    """Give a task from an earlier build an intent, once. True when it changed.
    Looking only stays looking; anything else is held for a person and never becomes a post."""
    if task.get("intent") in INTENTS:
        return False
    task["intent"] = intent_of(task)
    if task["intent"] == "hold" and task["stage"] not in TERMINAL:
        # Held for review: no step runs until a person resumes it, and even then nothing is sent.
        task.update(intentNote=UNCLEAR, parked=UNCLEAR, go=False)
    return True


def sendable(task):
    return intent_of(task) in SENDING


def permitted(task, row, leg=None):
    """Someone still wants this to run: the schedule is on, or it was started by hand and not paused since.
    A task paused on its own (post queue) waits whatever its row does."""
    if task.get("paused"):
        return False
    return bool(row["active"] or task.get("go") or (leg or {}).get("forced"))


def lapsed(leg, now):
    """Past its time and certainly never public, so it must not be sent any more."""
    return now.timestamp() > leg["deadline"] and not leg.get("receipt") and not leg.get("submitted")


def sent(task):
    """Something of this task is, or may be, public (or in an app as a draft)."""
    return any(leg.get("receipt") or leg.get("submitted") or leg.get("running") or leg["state"] in ("done", "draft")
               for leg in task["legs"].values())


def kind_for(task, leg):
    """What sending this destination now would do."""
    if leg.get("receipt"):
        return "comment"
    return "draft" if intent_of(task) == "draft" else "publish"


def record_send(task, leg, now):
    """Write down, before anything is sent, what is about to be sent. Kept as it is while an earlier
    send is still unclear: the step must look for that one first."""
    if leg.get("sent") and leg.get("submitted"):
        return leg["sent"]
    leg["sent"] = dict(kind=kind_for(task, leg), intent=intent_of(task), at=now.isoformat(),
                       attempt=leg["attempts"] + 1)
    return leg["sent"]


def reopen(leg, now):
    """A person asked for this destination again: a fresh time window, and sending is allowed
    unless the destination was changed after the first try."""
    leg["deadline"] = (now + LATE_MAX).timestamp()
    if not leg.get("retired"):
        leg.pop("checkOnly", None)


def grant(task, now):
    """A person asked for this task now: its unfinished destinations get a fresh time window."""
    task["go"] = True
    for leg in task["legs"].values():
        if leg["state"] not in LEG_DONE:
            reopen(leg, now)


def stand_down(leg):
    """A step that was claimed but never touched the service goes back to waiting."""
    if not leg.get("submitted"):
        leg.pop("sent", None)
    leg["state"] = "comment" if leg.get("receipt") else "retry" if leg["attempts"] else "wait"


def expire(task, now):
    """Drop work past its time. Possibly public posts are only looked for. True when anything was dropped.
    Kept clips and drafts never expire: a person decides when they go."""
    if task["stage"] in TERMINAL or intent_of(task) in ("preview", "hold", "draft"):
        return False
    stamp = now.timestamp()
    if task["stage"] != "publish":
        if task["running"] or any(stamp <= leg["deadline"] for leg in task["legs"].values()):
            return False
        for leg in task["legs"].values():
            leg["state"] = "missed"
        task["stage"] = "missed"
        return True
    dropped = False
    for leg in task["legs"].values():
        if leg.get("running") or leg["state"] in LEG_DONE or leg.get("receipt") or stamp <= leg["deadline"]:
            continue
        if not leg.get("submitted"):
            leg.update(state="missed", note="")
            dropped = True
        elif not leg.get("checkOnly"):
            leg.update(checkOnly=True, note="เลยเวลาแล้ว ตรวจว่าโพสต์ขึ้นไหมเท่านั้น ไม่ส่งใหม่")
    return dropped


def finish(task):
    """Close a publishing task once no destination has work left."""
    if task["stage"] != "publish":
        return False
    states = [leg["state"] for leg in task["legs"].values()]
    if not states or any(s not in LEG_DONE for s in states):
        return False
    for name in ("done", "missed", "draft"):
        if all(s == name for s in states):
            task["stage"] = {"draft": "drafted"}.get(name, name)
            return True
    task["stage"] = "partial"
    return True


def _evidence(leg, result):
    files = [f for f in result.get("evidence") or [] if isinstance(f, str) and _EVIDENCE.fullmatch(f)]
    if files:
        leg["evidence"] = (leg.get("evidence") or []) + files[:10]


def apply_result(leg, result, now):
    """Accept a connector's answer. Success needs proof from the service. A draft is never a post:
    its proof is kept apart from ``receipt``, which always means public."""
    state = result.get("state")
    _evidence(leg, result)
    if state == "absent" and leg.get("checkOnly"):
        leg.update(state="missed", note="", retryAt=0)
        leg.pop("submitted", None)
        leg.pop("sent", None)
        return
    if state == "draft":
        if not result.get("receipt"):
            raise ServiceError("technical", "ยังไม่มีหลักฐานยืนยันว่าบันทึกแบบร่างแล้ว")
        asked = (leg.get("sent") or {}).get("kind")
        leg.update(state="draft", draftReceipt=result["receipt"], draftUrl=result.get("url") or "",
                   note="" if asked == "draft" else "บันทึกเป็นแบบร่าง ยังไม่ได้โพสต์", attempts=0, retryAt=0)
        leg.pop("submitted", None)
        leg.pop("sent", None)
        return
    receipt = result.get("receipt") or leg.get("receipt")
    if state not in ("comment", "done") or not receipt:
        raise ServiceError("technical", "ยังไม่มีหลักฐานยืนยันการโพสต์")
    leg.update(state=state, receipt=receipt, url=result.get("url") or leg.get("url", ""),
               note=str(result.get("note") or "")[:300], attempts=0,
               retryAt=now.timestamp() + COMMENT_WAIT if state == "comment" else 0)
    if result.get("link") is not None:
        leg["link"] = result["link"]        # how placing the product link went, apart from the post itself
    leg.pop("sent", None)        # resolved; ``submitted`` stays as the record that it went out


def apply_error(leg, error, now):
    """Record a failed attempt. Returns the hold kind a person must clear, or None."""
    kind = getattr(error, "kind", "technical")
    if getattr(error, "nothing_sent", False):
        if not leg.get("submitted"):
            leg.pop("sent", None)
    else:
        leg["submitted"] = True
    leg["note"] = str(error)[:200]
    if kind in HUMAN:
        leg.update(state="hold", holdKind=kind)
        return kind
    wait = getattr(error, "wait", None)
    if wait and getattr(error, "nothing_sent", False):
        # Another program (Triple Bot) is using the phone: waiting is not a failed try.
        leg.update(state="retry", retryAt=now.timestamp() + wait)
        return None
    leg["attempts"] += 1
    if leg["attempts"] >= MAX_ATTEMPTS:
        leg["state"] = "failed"
    else:
        leg.update(state="retry", retryAt=now.timestamp() + backoff(leg["attempts"]))
    return None
