"""Commands from the screen. Each handler changes ``state`` in place for the engine to save."""
import copy
from datetime import datetime
import random
import re
import time
from urllib.parse import urlsplit
import uuid

import clip_store
from errors import ServiceError
import legs
import product_reserve
from phones import publish as phone_journal
from product_lists import Blacklist
import scheduler
import style_gate
from rows import DESTS, SERVICES, blank_row, ensure_ready, updated_row, validate_schedule

_CONTENT = ("sp", "productRules", "length", "designs", "styles", "custom")   # these change the clip itself
_REQUEST_ID = re.compile(r"[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}")


def initial_state():
    presets = [("ลงเบา ๆ", ["08:00", "13:00", "19:00"], 30),
               ("มาตรฐาน", ["07:00", "10:00", "13:00", "17:00", "20:00"], 60),
               ("เน้นขาย", [f"{7 + i:02}:00" for i in range(10)], 60)]
    return dict(rows=[], accounts=[], tasks=[], removedAccounts=[], holds={}, launchRequests=[],
                presets=[dict(id=uuid.uuid4().hex, name=n, times=t, lead=lead, jitter=0) for n, t, lead in presets],
                settings={"thread": "", "late": "skip"}, revision=0)


def holds_of(state, account_id):
    """The holds a working ``account_id`` clears: its own, and those on the Pages or channels it posts to."""
    return {k for k in state["holds"] if k == account_id or k.startswith(f"target:{account_id}:")}


def release(state, keys):
    """Clear the holds on ``keys`` and let the destinations that waited on them run again."""
    keys = {k for k in keys if k in state["holds"]}
    for key in keys:
        del state["holds"][key]
    for task in state["tasks"]:
        for dest, leg in task["legs"].items():
            if leg.get("holdKind") in ("late", "noPhone"):
                continue            # waits for a choice, not for an account
            if leg["state"] == "hold" and (leg.get("holdOn") or task["config"]["dest"][dest]["account"]) in keys:
                leg.update(state="retry", retryAt=0, note="")
                leg.pop("holdOn", None)
        if keys:
            task["retryAt"] = 0


def _row(state, row_id):
    row = next((r for r in state["rows"] if r["id"] == row_id), None)
    if not row:
        raise ValueError("ไม่พบชุดนี้")
    return row


def _running(state, row_id):
    return any(t.get("running") and t["row"] == row_id for t in state["tasks"])


def _add(engine, state, p):
    state["rows"].append(blank_row(uuid.uuid4().hex))


def _target(row, dest):
    item = row["dest"][dest]
    return item["on"], item["account"], item.get("page", ""), item.get("channel", "")


def row_for(state, task):
    """The Flow row of a task, or a stand-in for one queued by hand on the post queue page (it has no row).
    The stand-in's events are the task's own, so what happened stays with it."""
    if task.get("kind") == "manual":
        return dict(id="", name=task["name"], active=not task.get("paused"), dest=task["config"]["dest"],
                    events=task.setdefault("events", []))
    row = next((r for r in state["rows"] if r["id"] == task["row"]), None)
    if row is None and task["stage"] == "check":
        # Its set was deleted while a post was still unclear. A person may have it looked for; nothing else runs.
        return dict(id="", name=task.get("name") or "", active=False, gone=True, dest=task["config"]["dest"],
                    events=task.setdefault("events", []))
    return row


def _still_wanted(task, row):
    """An unsent task survives an edit when it still has a destination and its time slot still exists."""
    has_dest = any(row["dest"][k]["on"] for k in DESTS)
    if task["test"]:
        return has_dest
    if task.get("auto") or row["schedule"].get("auto"):
        # Automatic and manual times never both fill a row: switching one way drops the other's unsent work.
        return has_dest and bool(task.get("auto")) == bool(row["schedule"].get("auto"))
    return has_dest and task["slot"][11:16] in row["schedule"]["times"]


def _drop_retargeted(task, old, new):
    """A partly public task keeps its settings, but sends nothing to a destination that changed."""
    for dest in [k for k in task["legs"] if _target(old, k) != _target(new, k)]:
        leg = task["legs"][dest]
        if dest == "ph" and leg.get("holdKind") == "noPhone" and new["dest"]["ph"]["on"]:
            # First phone chosen for a kept clip: it waits for a person to send it, never goes by itself.
            task["config"]["dest"]["ph"] = copy.deepcopy(new["dest"]["ph"])
            leg["note"] = _PHONE_CHOSEN if new["dest"]["ph"]["account"] else legs.NO_PHONE
        elif leg.get("submitted") and not leg.get("receipt"):
            leg.update(checkOnly=True, retired=True)
        elif not leg.get("receipt") and leg["state"] not in ("done", "draft"):
            del task["legs"][dest]


_PHONE_CHOSEN = "เลือกมือถือแล้ว กดลองใหม่เฉพาะช่องนี้เพื่อส่ง"
# What each setting makes stale: the product (and its link), or only the script and the clip made from it.
_STALE = dict(sp="search", productRules="search", designs="creative", styles="creative", custom="creative",
              length="creative")
_ORDER = ("search", "creative", "render", "publish")
_OUTPUTS = dict(search=("product", "affiliate", "fromReserve"), creative=("creative",), render=("image", "video", "clip"))


def _stale_from(old, new):
    changed = [_STALE[k] for k in _CONTENT if old.get(k) != new.get(k)]
    return min(changed, key=_ORDER.index) if changed else None


def _archive(engine, state, task, why):
    """Work that will be made again: its record is kept apart, the files in tasks/<id>/ untouched."""
    now = engine.clock()
    engine.history.keep(dict(task, archivedAt=now.isoformat(), archivedWhy=why), "replaced", now)


def rewind(engine, task, stage, why="เปลี่ยนการตั้งค่าแล้ว ทำใหม่ตั้งแต่ขั้นนี้"):
    """Go back to ``stage`` and keep what was made after it as history, so nothing made is lost."""
    if _ORDER.index(task["stage"]) <= _ORDER.index(stage):
        return
    made = {k: task.pop(k) for s in _ORDER[_ORDER.index(stage):-1] for k in _OUTPUTS[s] if k in task}
    task.setdefault("history", []).append(dict(at=engine.clock().isoformat(), stage=task["stage"], why=why,
                                               made=made))
    task.update(stage=stage, attempts=0, retryAt=0)
    task.pop("renderSubmitted", None)
    task.pop("parked", None)


def _fresh_legs(task, new, deadline):
    made = legs.new_legs(new, deadline)
    old = task["legs"].get("ph") or {}
    if task["stage"] == "publish" and old.get("holdKind") == "noPhone" and "ph" in made:
        made["ph"].update(state="hold", holdKind="noPhone",
                          note=_PHONE_CHOSEN if new["dest"]["ph"]["account"] else legs.NO_PHONE)
    return made


def _follow_kept(task, old, new, deadline):
    """A clip a person kept stays as it is, whatever the set looks for now. Only where it may go follows."""
    late = any(leg.get("holdKind") == "late" for leg in task["legs"].values())
    made = _fresh_legs(task, new, deadline)
    for dest, leg in made.items():
        if dest in task["legs"] and _target(old, dest) == _target(new, dest):
            made[dest] = task["legs"][dest]
        elif late and leg["state"] == "wait":
            leg.update(state="hold", holdKind="late", note=legs.KEPT_LATE)
    task.update(config=dict(task["config"], dest=copy.deepcopy(new["dest"])), legs=made)


def _follow_stopped(engine, task, new, stale, deadline):
    """A job that stopped goes on later with the settings of now, from the earliest step the change made stale."""
    stopped = task["stopped"]
    first = min(stopped["stage"], stale or stopped["stage"], key=_ORDER.index)
    task["stage"] = stopped["stage"]
    rewind(engine, task, first)
    task.update(stage="review", stopped=dict(stopped, stage=first), config=scheduler.config_of(new),
                legs=_fresh_legs(task, new, deadline))


def _follow_edit(engine, state, old, new):
    """Queued work follows the new settings. What may already be public is left as it is; what the change
    made stale is made again, the rest is kept."""
    same = all(old.get(k) == new.get(k) for k in (*_CONTENT, "ai", "dest", "schedule"))
    if same and all((old.get(k) or False) == (new.get(k) or False) for k in ("autoTemplates", "seenTemplates")):
        return
    stale = _stale_from(old, new)
    kept = []
    for task in state["tasks"]:
        deadline = (datetime.fromisoformat(task["at"]) + legs.LATE_MAX).timestamp()
        if task["row"] == new["id"] and task["stage"] == "review" and task.get("stopped") and not task.get("slim"):
            _follow_stopped(engine, task, new, stale, deadline)
        elif task["row"] == new["id"] and task["stage"] not in legs.TERMINAL:
            if legs.sent(task):
                _drop_retargeted(task, old, new)
            elif _kept(task):
                _follow_kept(task, old, new, deadline)
            elif stale == "search" or not _still_wanted(task, new):
                _archive(engine, state, task, "เปลี่ยนสินค้า เวลา หรือปลายทาง")
                continue
            else:
                if stale:
                    rewind(engine, task, stale)
                task.update(config=scheduler.config_of(new), legs=_fresh_legs(task, new, deadline))
        kept.append(task)
    state["tasks"] = kept


def _edit(engine, state, p):
    row = _row(state, p.get("id"))
    if row["active"] or _running(state, row["id"]):
        raise ValueError("พักชุดนี้ก่อนแก้การตั้งค่า")
    new = updated_row(state, row, p["value"])
    if new.get("reserveFallback", True) != row.get("reserveFallback", True):
        for task in state["tasks"]:
            if task["row"] == row["id"] and task.get("slot") and task["stage"] == "search":
                task["config"]["reserveFallback"] = new["reserveFallback"]
    if any(row.get(k) != new.get(k) for k in ("sp", "productRules", "reserveTarget", "primeReserve")):
        # A capacity change must not restart the account's refill clock.
        if new.get("reserveTarget") and row.get("reserveTarget") and all(
                row[k] == new[k] for k in ("sp", "productRules")):
            if new.get("reserveTarget") > row["reserveTarget"]:
                new.get("reserveCheck", {}).pop("full", None)
        else:
            new.pop("reserveCheck", None)
        if not new.get("reserveTarget") or any(row[k] != new[k] for k in ("sp", "productRules")):
            engine.sql.execute("DELETE FROM product_reserve WHERE flow=?", (row["id"],))
            engine.sql.execute("DELETE FROM reserve_candidates WHERE flow=?", (row["id"],))
        for task in state["tasks"]:
            if task["row"] == row["id"] and not task["test"] and task["stage"] == "search":
                task["config"]["reserveTarget"] = new.get("reserveTarget", 0)
                if new.get("reserveTarget"):
                    task["retryAt"] = 0
    state["rows"][state["rows"].index(row)] = new
    _follow_edit(engine, state, row, new)
    if row["designs"] != new["designs"]:
        release(state, {style_gate.hold_key(row["id"])})     # a style was chosen again


def _preset(engine, state, p):
    item = dict(p["value"])
    item.update(validate_schedule(item))
    if not isinstance(item.get("name"), str) or not 1 <= len(item["name"].strip()) <= 60:
        raise ValueError("ระบุชื่อ Preset")
    item["id"] = item.get("id") or uuid.uuid4().hex
    if any(x["name"] == item["name"] and x["id"] != item["id"] for x in state["presets"]):
        raise ValueError("ชื่อ Preset ซ้ำ")
    state["presets"] = [x for x in state["presets"] if x["id"] != item["id"]] + [item]


def _delete_preset(engine, state, p):
    state["presets"] = [x for x in state["presets"] if x["id"] != p["id"]]


def _challenge(engine, state, p):
    row = _row(state, p.get("id"))
    code = str(random.SystemRandom().randrange(1000, 10000))
    engine.put("delete:" + row["id"], dict(code=code, expires=time.time() + 120))
    return {"code": code}


def _delete(engine, state, p):
    saved = engine.get("delete:" + p["id"]) or {}
    if saved.get("code") != p.get("code") or saved.get("expires", 0) < time.time():
        raise ValueError("รหัสไม่ถูกต้องหรือหมดอายุ")
    if _running(state, p["id"]):
        raise ValueError("กำลังจบขั้นตอนปัจจุบัน กรุณาพักก่อนลบ")
    kept = []
    for task in state["tasks"]:
        if task["row"] == p["id"]:
            if not (legs.sent(task) or task["stage"] in ("done", "partial", "cancelled")):
                continue
            if task["stage"] not in legs.TERMINAL:
                _cancel(engine, task)    # keeps the proof of what was posted
            task["go"] = False           # an unclear post is looked for only when a person asks
            for leg in task["legs"].values():
                leg.pop("forced", None)
        kept.append(task)
    state["rows"] = [r for r in state["rows"] if r["id"] != p["id"]]
    engine.sql.execute("DELETE FROM product_reserve WHERE flow=?", (p["id"],))
    engine.sql.execute("DELETE FROM reserve_candidates WHERE flow=?", (p["id"],))
    state["tasks"] = kept
    engine.put("delete:" + p["id"], {})


def _cancel(engine, task):
    task.update(cancelledFrom=task["stage"], cancelledAt=engine.clock().isoformat(), stage="cancelled")
    legs.close(task, engine.clock())        # what may be public already stays open until that is known


def _pause_row(engine, state, row):
    """Stops everything not yet started, including work that was started by hand."""
    row.update(active=False, pausedAt=engine.clock().isoformat())
    row.pop("primeReserve", None)
    for task in state["tasks"]:
        if task["row"] == row["id"]:
            task["go"] = False
            for leg in task["legs"].values():
                leg.pop("forced", None)


def _cancel_task(engine, state, p):
    row = _row(state, p.get("id"))
    task = next((t for t in state["tasks"] if t["id"] == p.get("taskId") and t["row"] == row["id"]), None)
    if task is None:
        raise ValueError("ไม่พบงานของชุดนี้")
    if task["stage"] in legs.TERMINAL - {"cancelled"}:
        raise ValueError("งานนี้จบแล้ว")
    if task["stage"] != "cancelled":
        _cancel(engine, task)
        engine.event(row, "หยุดงานนี้แล้ว เก็บประวัติและหลักฐานเดิมไว้")
    _pause_row(engine, state, row)
    return {"ok": True, "taskId": task["id"], "stage": task["stage"]}


def _moved(state, task, dest):
    """Why this job may no longer send to its destination, or ""."""
    if task.get("kind") == "manual":
        return ""
    row = row_for(state, task)
    if not row or row.get("gone"):
        return "ชุดของงานนี้ถูกลบแล้ว"
    return "" if _target(row, dest) == _target(task["config"], dest) else "ปลายทางของชุดนี้เปลี่ยนไปแล้ว"


def _whole(engine, task):
    """A job finished days ago is kept short in the live state: read it back in full before it works again."""
    if task.get("slim"):
        saved = engine.history.full(task["id"]) or {}
        if not saved.get("creative"):
            raise ValueError("ไม่พบแคปชันของงานนี้แล้ว จึงส่งซ้ำไม่ได้")
        for key in ("config", "product"):
            task[key] = saved.get(key) or task.get(key)
        for key, value in saved.items():
            task.setdefault(key, value)
        del task["slim"]
    video = task.get("video")
    if isinstance(video, dict) and video.get("status") == "deleted":
        raise ValueError("คลิปของงานนี้ถูกลบออกจากเครื่องแล้ว จึงส่งซ้ำไม่ได้")


SEND_ELSEWHERE = " งานนี้จึงไม่ส่งไปที่เดิม ถ้ายังต้องการลงคลิปนี้ ดาวน์โหลดจากคลังวิดีโอ แล้วเพิ่มที่หน้าคิวโพสต์"


def _wanted_again(task):
    """A person asked this job to go on: it is no longer stopped or paused."""
    for key in ("cancelledAt", "paused"):
        task.pop(key, None)


def _retry_leg(engine, state, p):
    """A person sends one destination again: a fresh 2-hour window from now, the others untouched."""
    task = next((t for t in state["tasks"] if t["id"] == p.get("taskId")), None)
    leg = task and task["legs"].get(p.get("dest"))
    if not leg or task["stage"] == "cancelled" or leg["state"] not in ("failed", "hold", "check"):
        raise ValueError("ช่องทางนี้ไม่มีงานให้ลองใหม่")
    if leg["state"] == "check":
        return _look_again(engine, state, task, p["dest"])
    account = task["config"]["dest"][p["dest"]].get("account")
    if not account:
        raise ValueError("เลือกมือถือในปลายทางของชุดนี้ก่อน แล้วจึงลองใหม่")
    if not legs.sendable(task):
        raise ValueError("งานนี้เก็บไว้รอโพสต์ เลือกวิธีส่งที่หน้าคิวโพสต์ก่อน")
    moved = _moved(state, task, p["dest"])
    if moved and not leg.get("submitted"):
        raise ValueError(moved + SEND_ELSEWHERE)
    if not leg.get("submitted") and not leg.get("receipt"):
        _refuse_blocked(engine, task, "publish")
    if moved and not leg.get("receipt"):        # it may be public on the old page: look there, never send there
        leg.update(retired=True, checkOnly=True)
    _whole(engine, task)
    _wanted_again(task)
    release(state, {account, scheduler.target_key(task["config"], p["dest"])})
    leg.update(state="retry", attempts=0, retryAt=0, note="", forced=True)
    for key in ("holdKind", "holdOn", "phoneGone", "device"):
        leg.pop(key, None)
    legs.reopen(leg, engine.clock())
    task["stage"] = "publish"
    engine.event(row_for(state, task) or _row(state, task["row"]), "ลองใหม่เฉพาะช่องทางที่ไม่สำเร็จ")


def _look_again(engine, state, task, dest):
    """Only looks for the unclear post now. Nothing is sent."""
    leg = task["legs"][dest]
    if dest == "ph":
        raise ValueError("โปรแกรมอ่านผลจากแอป Shopee ไม่ได้ เปิดแอปดูวิดีโอของคุณ แล้วกดว่าพบหรือไม่พบโพสต์")
    release(state, {task["config"]["dest"][dest]["account"], scheduler.target_key(task["config"], dest)})
    if (row_for(state, task) or {}).get("gone"):
        task.setdefault("cancelledAt", engine.clock().isoformat())      # found or not, nothing more is sent for it
    task.pop("paused", None)
    leg["review"]["looks"] = 0
    leg.update(retryAt=engine.clock().timestamp(), forced=True)
    engine.event(row_for(state, task) or task, "ตรวจหาโพสต์ที่ยังไม่แน่ใจอีกครั้ง ไม่ส่งซ้ำ")


def _unclear(state, p):
    """The task and destination a person is settling: it may or may not be public."""
    task = next((t for t in state["tasks"] if t["id"] == p.get("taskId")), None)
    dest = p.get("dest")
    leg = task and dest in DESTS and task["legs"].get(dest)
    if not leg or task["stage"] == "cancelled" or leg["state"] not in ("failed", "hold", "check") or leg.get("receipt"):
        raise ValueError("ช่องทางนี้ไม่มีงานที่ค้างว่าโพสต์ไปหรือยัง")
    if leg.get("running"):
        raise ValueError("กำลังส่งอยู่ รอให้ขั้นตอนนี้จบก่อน")
    if not legs.sendable(task):
        raise ValueError("งานนี้เก็บไว้รอโพสต์ เลือกวิธีส่งที่หน้าคิวโพสต์ก่อน")
    return task, dest, leg


_POST_HOSTS = dict(fb=("facebook.com", "fb.watch"), yt=("youtube.com", "youtu.be"), ph=("shopee.co.th", "shp.ee"))


def _post_url(dest, value):
    """The link a person pasted as their post, or "" when none was given."""
    value = str(value or "").strip()
    if not value:
        return ""
    try:
        parts = urlsplit(value)
    except ValueError:
        parts = urlsplit("")
    host = (parts.hostname or "").lower()
    if (parts.scheme != "https" or len(value) > 500 or parts.username or parts.password
            or not any(host == h or host.endswith("." + h) for h in _POST_HOSTS[dest])):
        raise ValueError("ลิงก์โพสต์ไม่ถูกต้อง คัดลอกจากช่องทางนี้โดยตรง หรือเว้นว่างไว้")
    return value


def _leg_posted(engine, state, p):
    """A person saw the post. It counts as posted, marked as their word and not as something the program read."""
    task, dest, leg = _unclear(state, p)
    if not leg.get("submitted"):
        raise ValueError("ช่องทางนี้ยังไม่เคยส่งอะไรออกไป กดลองใหม่เพื่อโพสต์")
    url, now = _post_url(dest, p.get("url")), engine.clock()
    kept = phone_journal.confirm_press(engine.root, task["id"], legs.intent_of(task)) if dest == "ph" else None
    if isinstance(kept, dict) and kept.get("kind") == "draft":
        return _confirmed_draft(engine, state, task, leg, kept)
    leg.update(state="done", receipt=kept or f"person:{now.isoformat()}", confirmedBy="person", url=url, attempts=0,
               retryAt=0, note="คุณยืนยันว่าโพสต์แล้ว"
               + (" · ลิงก์สินค้าในคอมเมนต์ยังไม่ได้แปะ" if task["config"]["dest"][dest].get("link") == "comment" else ""))
    leg.setdefault("postedAt", (leg.get("sent") or {}).get("at") or now.isoformat())
    legs.end_review(leg)
    for key in ("sent", "holdKind", "holdOn", "forced"):
        leg.pop(key, None)
    if task["stage"] not in ("publish", "check"):
        task["stage"] = "publish"
    legs.finish(task)
    engine.event(row_for(state, task) or task, "คุณยืนยันว่าโพสต์แล้ว บันทึกเป็นสำเร็จโดยไม่ส่งซ้ำ")


def _confirmed_draft(engine, state, task, leg, kept):
    """The phone was asked to save a draft: the person saw a draft, and that never counts as a public post."""
    leg.setdefault("sent", {})["kind"] = "draft"
    legs.apply_result(leg, dict(state="draft", receipt=kept), engine.clock())
    leg.update(confirmedBy="person", note="คุณยืนยันว่ามีแบบร่างในแอปแล้ว")
    for key in ("holdKind", "holdOn", "forced"):
        leg.pop(key, None)
    if task["stage"] not in ("publish", "check"):
        task["stage"] = "publish"
    legs.finish(task)
    engine.event(row_for(state, task) or task, "คุณยืนยันว่าบันทึกแบบร่างแล้ว โปรแกรมไม่ส่งซ้ำ")


def _leg_no_post(engine, state, p):
    """A person checked the page, channel or app and there is no post: the earlier unclear try is set aside (its
    intent file renamed, never deleted) and this destination may send again, with a fresh 2-hour window from now."""
    task, dest, leg = _unclear(state, p)
    moved = _moved(state, task, dest)
    if moved:           # settled, and nothing is sent to a place nobody chooses any more
        legs.end_review(leg)
        for key in ("submitted", "sent", "holdKind", "holdOn"):
            leg.pop(key, None)
        leg.update(state="missed", retryAt=0, note="คุณยืนยันว่าไม่มีโพสต์ · " + moved)
        task["stage"] = "publish"
        legs.finish(task)
        return {"ok": True, "closed": moved + SEND_ELSEWHERE}
    _whole(engine, task)
    _wanted_again(task)
    folder = engine.root / "tasks" / task["id"]
    stamp = engine.clock().strftime("%Y%m%d-%H%M%S")
    if dest == "ph":
        phone_journal.forget_press(engine.root, task["id"], legs.intent_of(task))
    elif (folder / f"{dest}-post-intent.json").is_file():
        (folder / f"{dest}-post-intent.json").rename(folder / f"{dest}-post-intent.set-aside-{stamp}.json")
    if leg.get("sent"):
        leg.setdefault("setAside", []).append(dict(leg["sent"], at=engine.clock().isoformat()))
    for key in ("submitted", "checkOnly", "retired", "sent", "holdKind", "holdOn", "review"):
        leg.pop(key, None)
    release(state, {task["config"]["dest"][dest]["account"], scheduler.target_key(task["config"], dest)})
    leg.update(state="retry", attempts=0, retryAt=0, note="", forced=True)
    legs.reopen(leg, engine.clock())
    task["stage"] = "publish"
    engine.event(row_for(state, task) or task, "ยืนยันว่าไม่มีโพสต์จริง ส่งใหม่เฉพาะช่องทางนี้")


def _task_seen(engine, state, p):
    """A person has read what did not go out: it leaves the list of things to look at. Nothing is retried or removed,
    and a post that is still unclear stays on the list until someone says what became of it."""
    task = next((t for t in state["tasks"] if t["id"] == p.get("taskId")), None)
    if not task:
        raise ValueError("ไม่พบงานนี้")
    for leg in task["legs"].values():
        if leg["state"] == "failed" or leg.get("holdKind") == "late":
            leg["seen"] = True
    if task.get("stopped"):
        task["stopped"]["seen"] = True


def _refuse_blocked(engine, task, stage):
    """A product put on the blacklist after this job chose it is not worked on again."""
    product = task.get("product") or {}
    if stage == "search" or not (product.get("shopId") and product.get("itemId")):
        return
    try:
        hit = Blacklist(engine.root).checker()(product)
    except ServiceError as exc:             # the list cannot be read: never taken as "nothing is blocked"
        raise ValueError(str(exc)) from exc
    if hit:
        raise ValueError(hit[1] + " เอาออกจากบัญชีดำก่อน หรือยกเลิกงานนี้")


def _retry_task(engine, state, p):
    """Go on with a job that stopped, from the very step that stopped it. What was made before it is kept."""
    task = next((t for t in state["tasks"] if t["id"] == p.get("taskId")), None)
    stopped = task and task.get("stopped")
    if not stopped or task["stage"] != "review" or task.get("running") or task.get("slim"):
        raise ValueError("งานนี้ไม่มีขั้นตอนที่หยุดไว้ให้ทำต่อ")
    row = row_for(state, task)
    if not row:
        raise ValueError("ชุดของงานนี้ถูกลบแล้ว")
    if row.get("id"):
        look, clip = legs.intent_of(task) == "preview", bool(task.get("clipTest"))
        ensure_ready(state, row, look_only=look and not clip, clip_only=clip,
                     local_stock=scheduler.local_search(state, row))
        _release_flow(engine, state, row, needs_product=stopped["stage"] == "search")
    _refuse_blocked(engine, task, stopped["stage"])
    task.update(stage=stopped["stage"], attempts=0, retryAt=0)
    for key in ("stopped", "error", "parked", "paused"):
        task.pop(key, None)
    legs.grant(task, engine.clock())
    engine.event(row, "ทำงานที่หยุดไว้ต่อจากขั้นเดิม")


def _launch_request(row, p):
    request_id = p["requestId"]
    if not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id):
        raise ValueError("รหัสคำสั่งเริ่มงานไม่ถูกต้อง")
    intent = dict(action=p["action"], fresh=p.get("fresh") is True,
                  publish=p["action"] == "test" and p.get("publish") is True, clip=_clip_test(p),
                  spread=p.get("spread") if p["action"] == "run" else None)
    if "verifiedTask" in p:
        intent["verifiedTask"] = p["verifiedTask"]
    return dict(row=row["id"], requestId=request_id.lower(), intent=intent)


def _used_keys(row):
    return ({row["sp"], row["ai"], "codex", style_gate.hold_key(row["id"])} | {row["dest"][k]["account"] for k in DESTS}
            | {scheduler.target_key(row, k) for k in DESTS})


def _release_flow(engine, state, row, *, needs_product=True):
    # Play and resume are not proof of a completed Shopee challenge.
    hold = state["holds"].get(row["sp"])
    local = scheduler.local_search(state, row) and (not needs_product or product_reserve.available(engine, state, row))
    if hold == "captcha" and not local and needs_product:
        from shopee_limits import blocker
        account = next((a for a in state["accounts"] if a["id"] == row["sp"]), None)
        if account and (wait := blocker(engine.provider, account, state=state)):
            raise ValueError("ไม่มีสินค้าสำรองพร้อมใช้ · " + wait)
        raise ValueError("Shopee ขอให้ยืนยันตัวตน ไปที่หน้าบัญชีแล้วกดเข้าสู่ระบบอีกครั้งก่อนเริ่ม Flow")
    if hold == "login" and not local:
        raise ValueError("ไปที่หน้าบัญชีแล้วเข้าสู่ระบบ Shopee Affiliate อีกครั้งก่อนเริ่ม Flow")
    release(state, _used_keys(row) - {row["sp"]})


def _kept(task):
    """A finished clip the person asked to keep for later. Starting the Flow again never throws it away."""
    return task["stage"] == "publish" and (legs.intent_of(task) == "hold" or any(
        leg.get("holdKind") == "late" for leg in task["legs"].values()))


def _restart(engine, state, row, result):
    open_tasks = [t for t in state["tasks"] if t["row"] == row["id"] and t["stage"] not in legs.TERMINAL
                  and not _kept(t)]
    for task in open_tasks:
        _cancel(engine, task)
    row.update(active=False, flowGeneration=uuid.uuid4().hex)
    result.update(fresh=True, cancelledCount=len(open_tasks), flowGeneration=row["flowGeneration"])
    engine.event(row, "เริ่ม Flow ใหม่ตั้งแต่ค้นหาสินค้า เก็บประวัติงานเดิมไว้")


def _clip_test(p):
    """A test that makes the script and the clip but posts nothing (Thaimart's "ดูภาพและแคปชัน")."""
    return p.get("action") == "test" and p.get("clip") is True and p.get("publish") is not True


def _test(engine, state, row, p, result):
    pending = next((t for t in state["tasks"]
                    if t["row"] == row["id"] and t["test"] and t["stage"] not in legs.TERMINAL), None)
    publish, clip = p.get("publish") is True, _clip_test(p)
    if pending and (pending["publish"] != publish or bool(pending.get("clipTest")) != clip):
        raise ValueError("มีงานทดสอบอีกโหมดค้างอยู่ กรุณาดูผลลัพธ์หรือทำงานเดิมต่อก่อน")
    result["reused"] = pending is not None
    if pending:
        pending.update(retryAt=0)
        pending.pop("parked", None)
        legs.grant(pending, engine.clock())
    else:
        pending = scheduler.new_task(row, engine.clock(), test=True, publish=publish)
        if clip:
            pending["clipTest"] = True
        state["tasks"].append(pending)
    result["taskId"] = pending["id"]


def _choose_spread(engine, state, row, spread):
    """Manual times or the Auto Agent's spread, chosen when the Flow starts. Unsent work of the other way is dropped."""
    if not isinstance(spread, bool) or bool(row["schedule"].get("auto")) == spread:
        return
    if any(t.get("running") and t["row"] == row["id"] and t["stage"] in ("creative", "render") for t in state["tasks"]):
        raise ValueError("กำลังเขียนบทหรือทำคลิปของชุดนี้อยู่ รอให้จบก่อน แล้วจึงเปลี่ยนวิธีวางเวลา")    # paid work
    old = copy.deepcopy(row)
    row["schedule"]["auto"] = spread
    _follow_edit(engine, state, old, row)


def _verified_product(engine, state, row, p):
    """An explicit one-shot choice from this Flow. Keep the account's search pause intact."""
    import shopee_search as search

    if (p.get("action") != "test" or p.get("publish") is not True or p.get("fresh") is not True
            or not p.get("requestId") or row.get("active") or any(
                t["row"] == row["id"] and (t.get("running") or t["stage"] not in legs.TERMINAL)
                for t in state["tasks"])):
        raise ValueError("ใช้สินค้าเดิมได้กับการโพสต์ครั้งเดียวเมื่อชุดนี้ไม่มีงานค้าง")
    source = next((t for t in state["tasks"] if t["id"] == p["verifiedTask"] and t["row"] == row["id"]
                   and t["config"].get("sp") == row["sp"] and not t.get("slim")), None)
    product = (source or {}).get("product") or {}
    owner = search.owner_of(state, row["sp"])
    url = phone_journal.product_url(product)
    if not owner or not url or url != product.get("url") or product.get("linkCheck") != "same":
        raise ValueError("ยังยืนยันสินค้าและบัญชีเจ้าของลิงก์เดิมไม่ได้")
    proof = search.LinkMemory(engine.root).get(row["sp"], owner, product)
    if not proof or proof["checked"] != "same" or proof["link"] != source.get("affiliate"):
        raise ValueError("ไม่มีลิงก์ที่ยืนยันแล้วของบัญชีและสินค้านี้")
    _refuse_blocked(engine, source, "creative")
    return dict(product=copy.deepcopy(product), affiliate=proof["link"], verifiedTask=source["id"])


def _start(engine, state, p):
    row = _row(state, p.get("id"))
    request = _launch_request(row, p) if "requestId" in p else None
    if request:
        previous = next((e for e in state["launchRequests"]
                         if e["row"] == row["id"] and e["requestId"] == request["requestId"]), None)
        if previous:
            if {"clip": False, **previous["intent"]} != request["intent"]:
                raise ValueError("รหัสคำสั่งนี้ถูกใช้เริ่มงานอีกแบบแล้ว")
            return copy.deepcopy(previous["result"])
    look = p["action"] == "test" and p.get("publish") is not True
    ensure_ready(state, row, look_only=look and not _clip_test(p), clip_only=_clip_test(p),
                 local_stock=scheduler.local_search(state, row) and "verifiedTask" not in p)
    styles = style_gate.read(engine.provider)
    if style_gate.verdict(row, styles) == "gone":
        raise ValueError(style_gate.GONE)
    result = {"ok": True}
    selected = _verified_product(engine, state, row, p) if "verifiedTask" in p else None
    if selected and style_gate.verdict(row, styles) != "ready":
        raise ValueError(style_gate.WAITING)
    if p.get("fresh") is True and not selected:
        _restart(engine, state, row, result)
    if not selected:
        _release_flow(engine, state, row)
    if p["action"] == "run":
        _choose_spread(engine, state, row, p.get("spread"))
        row["active"] = True
        row.pop("primeReserve", None)
        engine.event(row, "ทำงานตามตาราง · " + ("เกลี่ยเวลาอัตโนมัติรวมทุกชุด" if row["schedule"].get("auto")
                                                else "เวลาที่ตั้งเอง"))
    else:
        _test(engine, state, row, p, result)
        if selected:
            task = next(t for t in state["tasks"] if t["id"] == result["taskId"])
            task.update(selected, stage="creative")
            style_gate.freeze(task, styles)
            engine.event(row, "ใช้สินค้าและลิงก์ที่ยืนยันแล้ว · สร้างคลิปใหม่โดยไม่ค้นหาซ้ำ")
        engine.event(row, "เริ่มทดสอบ 1 ครั้ง")
    if request:
        request["result"] = copy.deepcopy(result)
        state["launchRequests"] = (state["launchRequests"] + [request])[-100:]
    return result


def _resume(engine, state, p):
    row = _row(state, p.get("id"))
    pending = [t for t in state["tasks"] if t["row"] == row["id"] and t["stage"] not in legs.TERMINAL]
    _release_flow(engine, state, row, needs_product=not pending or any(t["stage"] == "search" for t in pending))
    for task in state["tasks"]:
        if task["row"] == row["id"]:
            task["retryAt"] = 0
            task.pop("parked", None)     # parked again at once if this build still cannot do it
            if task["test"] and task["stage"] not in legs.TERMINAL:
                legs.grant(task, engine.clock())
            for leg in task["legs"].values():
                leg["retryAt"] = 0
    engine.event(row, "ทำงานเดิมต่อ")


def _pause(engine, state, p):
    row = _row(state, p.get("id"))
    _pause_row(engine, state, row)
    engine.event(row, "พักงานหลังจบขั้นตอนปัจจุบัน")


def _limit(value, dest):
    """{"gap": minutes, "perDay": posts} for one kind of destination, checked."""
    value = value if isinstance(value, dict) else {}
    clean = {}
    for key, high in (("gap", scheduler.GAP_MAX), ("perDay", scheduler.DAY_MAX)):
        number = value.get(key, scheduler.LIMITS[dest][key])
        if type(number) is not int or not 0 <= number <= high:
            raise ValueError("ระยะห่างระหว่างโพสต์ใช้ได้ 0–720 นาที และจำนวนโพสต์ต่อวัน 0–200")
        clean[key] = number
    return clean


def _settings(engine, state, p):
    """Only the settings that were sent change."""
    value, saved = p.get("value") or {}, dict(state.get("settings") or {})
    if "thread" in value:
        saved["thread"] = str(value["thread"])[:2000]
    if "late" in value:
        if value["late"] not in ("skip", "keep"):
            raise ValueError("เลือกว่าจะข้ามหรือเก็บงานที่เลยเวลา")
        saved["late"] = value["late"]
    if "keepClips" in value:
        if value["keepClips"] not in clip_store.KEEP_CHOICES or type(value["keepClips"]) is not int:
            raise ValueError("เลือกจำนวนวันที่เก็บคลิป")
        saved["keepClips"] = value["keepClips"]
    if "limits" in value:
        given = value["limits"] if isinstance(value["limits"], dict) else {}
        saved["limits"] = {k: _limit(given.get(k), k) for k in DESTS}
    saved.pop("template_url", None)     # never read by anything
    state["settings"] = saved


def _account_limits(engine, state, p):
    """Room between posts for one account, instead of the general setting. ``value`` None goes back to general."""
    account = next((a for a in state["accounts"] if a["id"] == p.get("id") and a["service"] in DESTS), None)
    if not account:
        raise ValueError("ไม่พบบัญชี")
    if p.get("value") is None:
        account.pop("limits", None)
    else:
        account["limits"] = _limit(p["value"], account["service"])


def _add_account(engine, state, p):
    name = str(p.get("name", "")).strip()
    if p.get("service") not in SERVICES:
        raise ValueError("บริการไม่ถูกต้อง")
    if p["service"] == "ph":
        raise ValueError("เพิ่มมือถือได้ที่หน้าเชื่อมต่อมือถือ เมื่อโปรแกรมตรวจพบเครื่องจริงแล้ว")
    if not name or len(name) > 80:
        raise ValueError("ระบุชื่อบัญชี")
    account = dict(id=uuid.uuid4().hex, service=p["service"], name=name, connected=False, pages=[])
    state["accounts"].append(account)
    return account


def _delete_account(engine, state, p):
    account = next((a for a in state["accounts"] if a["id"] == p.get("id")), None)
    if not account:
        raise ValueError("ไม่พบบัญชี")
    if any(account["id"] in _used_keys(r) for r in state["rows"]):
        raise ValueError("บัญชีนี้ใช้อยู่ใน Flow กรุณาเปลี่ยนบัญชีในชุดนั้นก่อนลบ")
    if any((t["stage"] not in legs.TERMINAL or t["stage"] == "check") and account["id"] in _used_keys(dict(t["config"], id=t["row"]))
           for t in state["tasks"]):
        raise ValueError("มีงานในคิวที่ยังใช้บัญชีนี้ รอให้เสร็จหรือหยุดงานนั้นก่อนลบ")
    state["removedAccounts"].append({**account, "connected": False, "error": "",
                                     "removedAt": engine.clock().isoformat()})
    state["accounts"].remove(account)
    for key in holds_of(state, account["id"]):
        del state["holds"][key]


def _restore_account(engine, state, p):
    account = next((a for a in state["removedAccounts"] if a["id"] == p.get("id")), None)
    if not account:
        raise ValueError("ไม่พบบัญชีที่ลบ")
    state["removedAccounts"].remove(account)
    state["accounts"].append({k: v for k, v in account.items() if k != "removedAt"})


_HANDLERS = {"add": _add, "row": _edit, "preset": _preset, "deletePreset": _delete_preset,
             "challenge": _challenge, "delete": _delete, "cancelTask": _cancel_task, "retryLeg": _retry_leg,
             "legNoPost": _leg_no_post, "legPosted": _leg_posted, "retryTask": _retry_task,
             "taskSeen": _task_seen,
             "accountLimits": _account_limits,
             "run": _start, "test": _start, "resume": _resume, "pause": _pause, "settings": _settings,
             "account": _add_account, "deleteAccount": _delete_account, "restoreAccount": _restore_account}
_READ_ONLY = {"challenge"}


def perform(engine, state, payload):
    """-> (answer for the screen, whether ``state`` must be saved)."""
    handler = _HANDLERS.get(payload["action"])
    if not handler:
        raise ValueError("คำสั่งไม่ถูกต้อง")
    result = handler(engine, state, payload)
    return result or {"ok": True}, payload["action"] not in _READ_ONLY
