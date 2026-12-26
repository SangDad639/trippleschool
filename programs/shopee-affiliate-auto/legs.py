"""State of one clip on each destination. Every destination succeeds or fails on its own.

A task's ``intent`` says what a person asked for, apart from how far the work got (``stage``):
  preview  look only: ends at review, never sent anywhere
  hold     keep the clip ready; nothing is sent until a person says so ("เก็บไว้รอโพสต์")
  draft    save it as a draft in the app, never public ("บันทึกแบบร่าง")
  publish  post it at its time
A task with no clear intent (data from an earlier build) is held for a person, never turned into a post.

When the answer of a send never became clear, the destination ends as ``check`` ("รอตรวจสอบ"): it may be public.
It is looked for a few more times, further and further apart, and never sent again until a person says there is no
post (``review`` holds how far that went). A task whose other destinations are finished rests in stage ``check``.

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
NOTE_MAX = 600          # a finished post may carry several remarks for a person to check
COMMENT_WAIT = 60
HUMAN = {"login", "captcha", "credit", "phone", "target"}
TERMINAL = {"done", "partial", "missed", "review", "cancelled", "drafted", "check"}
LEG_DONE = {"done", "failed", "missed", "draft"}
SETTLED = LEG_DONE | {"check"}            # nothing more is sent by itself
LOOK_AFTER = (1800, 3600, 2 * 3600, 4 * 3600, 8 * 3600)      # seconds between looks for an unclear post
KEPT_LATE = "เลยเวลาแล้ว เก็บคลิปไว้ให้ กดลองใหม่เฉพาะช่องนี้เมื่อต้องการโพสต์"
NO_COMMENT = "โพสต์แล้ว หยุดงานก่อนแปะลิงก์ในคอมเมนต์"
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


def lapsed(task, leg, now):
    """Past its time and certainly never public, so it must not be sent any more. A draft has no time to miss."""
    if intent_of(task) == "draft":
        return False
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
    leg.pop("seen", None)
    leg["deadline"] = (now + LATE_MAX).timestamp()
    if not leg.get("retired"):
        leg.pop("checkOnly", None)


def grant(task, now):
    """A person asked for this task now: its unfinished destinations get a fresh time window."""
    task["go"] = True
    for leg in task["legs"].values():
        if leg["state"] not in SETTLED:
            reopen(leg, now)


def stand_down(leg):
    """A step that was claimed but never touched the service goes back to waiting."""
    if leg.get("review"):
        leg.update(state="check", retryAt=0)        # nobody wants it looked for now: a person decides
        return
    if not leg.get("submitted"):
        leg.pop("sent", None)
    leg["state"] = "comment" if leg.get("receipt") else "retry" if leg["attempts"] else "wait"


def review(leg, now, auto=True):
    """It may be public and nobody can tell. ``auto``: the service can be read, so look again later."""
    leg.update(state="check", attempts=0, checkOnly=True, review=dict(since=now.isoformat(), looks=0, auto=auto),
               retryAt=now.timestamp() + LOOK_AFTER[0] if auto else 0)
    leg.pop("forced", None)


def close(task, now):
    """A person stopped this job: nothing more is sent. While something may be public, the job stays open as ``check``
    until that is known; otherwise its stage is left alone. A leg still running is settled when it answers."""
    if any(leg.get("running") for leg in task["legs"].values()):
        return
    for dest, leg in task["legs"].items():
        if leg.get("submitted") and not leg.get("receipt") and leg["state"] not in SETTLED:
            review(leg, now, auto=dest != "ph")
    if not any(leg["state"] == "check" for leg in task["legs"].values()):
        return
    for leg in task["legs"].values():
        if leg["state"] == "comment":
            leg.update(state="done", note=NO_COMMENT)
        elif leg["state"] not in SETTLED:
            leg.update(state="missed", note="หยุดงานนี้ก่อนโพสต์")
    task["stage"] = "check"


def settle_stopped(leg, result, error, now):
    """The step that was running when a person stopped the job: what it did is still told as it is."""
    if error is None:
        try:
            return apply_result(leg, result, now)
        except ServiceError as exc:
            error = exc
    if not (getattr(error, "nothing_sent", False) or getattr(error, "withdrawn", False)):
        leg["submitted"] = True


def look_later(leg, now):
    """Looked and still unclear. After the last look only a person can settle it."""
    seen = leg["review"]
    seen["looks"] += 1
    more = seen["auto"] and seen["looks"] < len(LOOK_AFTER)
    leg.update(state="check", retryAt=now.timestamp() + LOOK_AFTER[seen["looks"]] if more else 0)
    leg.pop("forced", None)


def look_due(leg, now):
    return leg["state"] == "check" and not leg.get("running") and 0 < leg.get("retryAt", 0) <= now.timestamp()


def end_review(leg):
    leg.pop("review", None)
    if not leg.get("retired"):
        leg.pop("checkOnly", None)


def expire(task, now, keep=False):
    """Drop work past its time. Possibly public posts are only looked for. True when anything was dropped.
    Kept clips and drafts never expire: a person decides when they go. ``keep``: a finished clip that came too late
    is held for a person instead of being passed over."""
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
        if (leg.get("running") or leg["state"] in SETTLED or leg.get("receipt") or leg.get("holdKind") == "late"
                or stamp <= leg["deadline"]):
            continue
        if not leg.get("submitted"):
            if keep:
                leg.update(state="hold", holdKind="late", note=KEPT_LATE)
            else:
                leg.pop("spaced", None)
                leg["state"] = "missed"         # its note stays: it says what kept it from being sent
            dropped = True
        elif not leg.get("checkOnly"):
            leg.update(checkOnly=True, note="เลยเวลาแล้ว ตรวจว่าโพสต์ขึ้นไหมเท่านั้น ไม่ส่งใหม่")
    return dropped


def finish(task):
    """Close a publishing task once no destination has work left."""
    if task["stage"] not in ("publish", "check"):
        return False
    if task.get("cancelledAt"):
        for leg in task["legs"].values():
            if leg["state"] == "comment":
                leg.update(state="done", note=NO_COMMENT)
    states = [leg["state"] for leg in task["legs"].values()]
    if not states or any(s not in SETTLED for s in states):
        task["stage"] = "publish"       # a look found the post and its link comment is still to do
        return False
    if "check" in states:
        task["stage"] = "check"
        return True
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
    if state == "absent" and leg.get("review"):
        look_later(leg, now)
        return
    if state == "absent" and leg.get("checkOnly") and result.get("pressed"):
        # The button had been pressed, and one look is no proof: the page may show the post later.
        review(leg, now)
        return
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
        end_review(leg)
        return
    receipt = result.get("receipt") or leg.get("receipt")
    if state not in ("comment", "done") or not receipt:
        raise ServiceError("technical", "ยังไม่มีหลักฐานยืนยันการโพสต์")
    end_review(leg)
    leg.setdefault("postedAt", (leg.get("sent") or {}).get("at") or now.isoformat())
    leg.update(state=state, receipt=receipt, url=result.get("url") or leg.get("url", ""),
               note=str(result.get("note") or "")[:NOTE_MAX], attempts=0,
               retryAt=now.timestamp() + COMMENT_WAIT if state == "comment" else 0)
    if result.get("link") is not None:
        leg["link"] = result["link"]        # how placing the product link went, apart from the post itself
    leg.pop("sent", None)        # resolved; ``submitted`` stays as the record that it went out


def apply_error(leg, error, now):
    """Record a failed attempt. Returns the hold kind a person must clear, or None."""
    kind = getattr(error, "kind", "technical")
    if leg.get("review"):               # only a look: nothing was sent, and it is still unclear
        leg["note"] = str(error)[:200]
        if getattr(error, "offline", False):
            leg.update(state="check", retryAt=now.timestamp() + error.wait)     # it could not look: no look is used up
        else:
            look_later(leg, now)
        return None
    if getattr(error, "nothing_sent", False):
        if not leg.get("submitted"):
            leg.pop("sent", None)
    else:
        leg["submitted"] = True
    leg["note"] = str(error)[:200]
    if kind == "phone" and not getattr(error, "nothing_sent", False):
        review(leg, now, auto=False)    # the button was pressed; the app shows nothing this program can read back
        return None
    if kind in HUMAN:
        leg.update(state="hold", holdKind=kind)
        return kind
    wait = getattr(error, "wait", None)
    if wait and (getattr(error, "nothing_sent", False) or getattr(error, "offline", False)):
        # Another program (Triple Bot) is using the phone, or the internet is gone: waiting is not a failed try.
        leg.update(state="retry", retryAt=now.timestamp() + wait)
        return None
    leg["attempts"] += 1
    if leg["attempts"] >= MAX_ATTEMPTS and leg.get("submitted") and not leg.get("receipt"):
        review(leg, now)
    elif leg["attempts"] >= MAX_ATTEMPTS:
        leg["state"] = "failed"
    else:
        leg.update(state="retry", retryAt=now.timestamp() + backoff(leg["attempts"]))
    return None
