"""Commands from the screen. Each handler changes ``state`` in place for the engine to save."""
import copy
from datetime import datetime
import random
import re
import time
import uuid

import legs
import scheduler
from rows import DESTS, SERVICES, blank_row, ensure_ready, updated_row, validate_schedule

_CONTENT = ("sp", "productRules", "length", "designs", "styles", "custom")   # these change the clip itself
_REQUEST_ID = re.compile(r"[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}")


def initial_state():
    presets = [("ลงเบา ๆ", ["08:00", "13:00", "19:00"], 30),
               ("มาตรฐาน", ["07:00", "10:00", "13:00", "17:00", "20:00"], 60),
               ("เน้นขาย", [f"{7 + i:02}:00" for i in range(10)], 60)]
    return dict(rows=[], accounts=[], tasks=[], removedAccounts=[], holds={}, launchRequests=[],
                presets=[dict(id=uuid.uuid4().hex, name=n, times=t, lead=lead, jitter=0) for n, t, lead in presets],
                settings={"template_url": "", "thread": ""}, revision=0)


def release(state, keys):
    """Clear the holds on ``keys`` and let the destinations that waited on them run again."""
    keys = {k for k in keys if k in state["holds"]}
    for key in keys:
        del state["holds"][key]
    for task in state["tasks"]:
        for dest, leg in task["legs"].items():
            if leg["state"] == "hold" and (task["config"]["dest"][dest]["account"] in keys
                                           or leg.get("holdOn") in keys):
                leg.update(state="retry", retryAt=0, note="")
                leg.pop("holdOn", None)
        if keys:
            task["retryAt"] = 0


def _row(state, row_id):
    row = next((r for r in state["rows"] if r["id"] == row_id), None)
    if not row:
        raise ValueError("ไม่พบ Row")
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
    return next((r for r in state["rows"] if r["id"] == task["row"]), None)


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
_OUTPUTS = dict(search=("product", "affiliate"), creative=("creative",), render=("image", "video", "clip"))
ARCHIVE_MAX = 300


def _stale_from(old, new):
    changed = [_STALE[k] for k in _CONTENT if old.get(k) != new.get(k)]
    return min(changed, key=_ORDER.index) if changed else None


def _archive(engine, state, task, why):
    """Work that will be made again: its record is kept apart, the files in tasks/<id>/ untouched."""
    state["archive"] = (state.get("archive") or []) + [dict(task, archivedAt=engine.clock().isoformat(),
                                                            archivedWhy=why)]
    del state["archive"][:-ARCHIVE_MAX]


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


def _follow_edit(engine, state, old, new):
    """Queued work follows the new settings. What may already be public is left as it is; what the change
    made stale is made again, the rest is kept."""
    if all(old.get(k) == new.get(k) for k in (*_CONTENT, "ai", "dest", "schedule")):
        return
    stale = _stale_from(old, new)
    kept = []
    for task in state["tasks"]:
        if task["row"] == new["id"] and task["stage"] not in legs.TERMINAL:
            if legs.sent(task):
                _drop_retargeted(task, old, new)
            elif stale == "search" or not _still_wanted(task, new):
                _archive(engine, state, task, "เปลี่ยนสินค้า เวลา หรือปลายทาง")
                continue
            else:
                if stale:
                    rewind(engine, task, stale)
                deadline = (datetime.fromisoformat(task["at"]) + legs.LATE_MAX).timestamp()
                task.update(config=copy.deepcopy(new), legs=_fresh_legs(task, new, deadline))
        kept.append(task)
    state["tasks"] = kept


def _edit(engine, state, p):
    row = _row(state, p.get("id"))
    if row["active"] or _running(state, row["id"]):
        raise ValueError("พัก Row ก่อนแก้การตั้งค่า")
    new = updated_row(state, row, p["value"])
    state["rows"][state["rows"].index(row)] = new
    _follow_edit(engine, state, row, new)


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
        kept.append(task)
    state["rows"] = [r for r in state["rows"] if r["id"] != p["id"]]
    state["tasks"] = kept
    engine.put("delete:" + p["id"], {})


def _cancel(engine, task):
    task.update(cancelledFrom=task["stage"], cancelledAt=engine.clock().isoformat(), stage="cancelled")


def _pause_row(engine, state, row):
    """Stops everything not yet started, including work that was started by hand."""
    row.update(active=False, pausedAt=engine.clock().isoformat())
    for task in state["tasks"]:
        if task["row"] == row["id"]:
            task["go"] = False
            for leg in task["legs"].values():
                leg.pop("forced", None)


def _cancel_task(engine, state, p):
    row = _row(state, p.get("id"))
    task = next((t for t in state["tasks"] if t["id"] == p.get("taskId") and t["row"] == row["id"]), None)
    if task is None:
        raise ValueError("ไม่พบงานของ Row นี้")
    if task["stage"] in legs.TERMINAL - {"cancelled"}:
        raise ValueError("งานนี้จบแล้ว")
    if task["stage"] != "cancelled":
        _cancel(engine, task)
        engine.event(row, "หยุดงานนี้แล้ว เก็บประวัติและหลักฐานเดิมไว้")
    _pause_row(engine, state, row)
    return {"ok": True, "taskId": task["id"], "stage": "cancelled"}


def _retry_leg(engine, state, p):
    """A person sends one destination again: a fresh 2-hour window from now, the others untouched."""
    task = next((t for t in state["tasks"] if t["id"] == p.get("taskId")), None)
    leg = task and task["legs"].get(p.get("dest"))
    if not leg or task["stage"] == "cancelled" or leg["state"] not in ("failed", "hold"):
        raise ValueError("ช่องทางนี้ไม่มีงานให้ลองใหม่")
    account = task["config"]["dest"][p["dest"]].get("account")
    if not account:
        raise ValueError("เลือกมือถือในปลายทางของชุดนี้ก่อน แล้วจึงลองใหม่")
    if not legs.sendable(task):
        raise ValueError("งานนี้เก็บไว้รอโพสต์ เลือกวิธีส่งที่หน้าคิวโพสต์ก่อน")
    release(state, {account})
    leg.update(state="retry", attempts=0, retryAt=0, note="", forced=True)
    for key in ("holdKind", "phoneGone", "device"):
        leg.pop(key, None)
    legs.reopen(leg, engine.clock())
    task["stage"] = "publish"
    engine.event(row_for(state, task) or _row(state, task["row"]), "ลองใหม่เฉพาะช่องทางที่ไม่สำเร็จ")


_INTENT_FILE = {"fb": "fb-post-intent.json", "yt": "yt-post-intent.json"}


def _leg_no_post(engine, state, p):
    """A person checked the page or channel and there is no post: the earlier unclear try is set aside (its intent
    file renamed, never deleted) and this destination may send again, with a fresh 2-hour window from now."""
    task = next((t for t in state["tasks"] if t["id"] == p.get("taskId")), None)
    dest = p.get("dest")
    leg = task and dest in _INTENT_FILE and task["legs"].get(dest)
    if not leg or task["stage"] == "cancelled" or leg["state"] not in ("failed", "hold") or leg.get("receipt"):
        raise ValueError("ช่องทางนี้ไม่มีงานที่ค้างว่าโพสต์ไปหรือยัง")
    if leg.get("running"):
        raise ValueError("กำลังส่งอยู่ รอให้ขั้นตอนนี้จบก่อน")
    if not legs.sendable(task):
        raise ValueError("งานนี้เก็บไว้รอโพสต์ เลือกวิธีส่งที่หน้าคิวโพสต์ก่อน")
    folder = engine.root / "tasks" / task["id"]
    intent = folder / _INTENT_FILE[dest]
    stamp = engine.clock().strftime("%Y%m%d-%H%M%S")
    if intent.is_file():
        intent.rename(folder / f"{dest}-post-intent.set-aside-{stamp}.json")
    if leg.get("sent"):
        leg.setdefault("setAside", []).append(dict(leg["sent"], at=engine.clock().isoformat()))
    for key in ("submitted", "checkOnly", "retired", "sent", "holdKind", "holdOn"):
        leg.pop(key, None)
    release(state, {task["config"]["dest"][dest]["account"]})
    leg.update(state="retry", attempts=0, retryAt=0, note="", forced=True)
    legs.reopen(leg, engine.clock())
    task["stage"] = "publish"
    engine.event(row_for(state, task) or task, "ยืนยันว่าไม่มีโพสต์จริง ส่งใหม่เฉพาะช่องทางนี้")


def _launch_request(row, p):
    request_id = p["requestId"]
    if not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id):
        raise ValueError("รหัสคำสั่งเริ่มงานไม่ถูกต้อง")
    intent = dict(action=p["action"], fresh=p.get("fresh") is True,
                  publish=p["action"] == "test" and p.get("publish") is True,
                  spread=p.get("spread") if p["action"] == "run" else None)
    return dict(row=row["id"], requestId=request_id.lower(), intent=intent)


def _used_keys(row):
    return {row["sp"], row["ai"], "codex"} | {row["dest"][k]["account"] for k in DESTS}


def _restart(engine, state, row, result):
    open_tasks = [t for t in state["tasks"] if t["row"] == row["id"] and t["stage"] not in legs.TERMINAL]
    for task in open_tasks:
        _cancel(engine, task)
    row.update(active=False, flowGeneration=uuid.uuid4().hex)
    result.update(fresh=True, cancelledCount=len(open_tasks), flowGeneration=row["flowGeneration"])
    engine.event(row, "เริ่ม Flow ใหม่ตั้งแต่ค้นหาสินค้า เก็บประวัติงานเดิมไว้")


def _test(engine, state, row, p, result):
    pending = next((t for t in state["tasks"]
                    if t["row"] == row["id"] and t["test"] and t["stage"] not in legs.TERMINAL), None)
    publish = p.get("publish") is True
    if pending and pending["publish"] != publish:
        raise ValueError("มีงานทดสอบอีกโหมดค้างอยู่ กรุณาดูผลลัพธ์หรือทำงานเดิมต่อก่อน")
    result["reused"] = pending is not None
    if pending:
        pending.update(retryAt=0)
        pending.pop("parked", None)
        legs.grant(pending, engine.clock())
    else:
        pending = scheduler.new_task(row, engine.clock(), test=True, publish=publish)
        state["tasks"].append(pending)
    result["taskId"] = pending["id"]


def _choose_spread(engine, state, row, spread):
    """Manual times or the Auto Agent's spread, chosen when the Flow starts. Unsent work of the other way is dropped."""
    if not isinstance(spread, bool) or bool(row["schedule"].get("auto")) == spread:
        return
    old = copy.deepcopy(row)
    row["schedule"]["auto"] = spread
    _follow_edit(engine, state, old, row)


def _start(engine, state, p):
    row = _row(state, p.get("id"))
    request = _launch_request(row, p) if "requestId" in p else None
    if request:
        previous = next((e for e in state["launchRequests"]
                         if e["row"] == row["id"] and e["requestId"] == request["requestId"]), None)
        if previous:
            if previous["intent"] != request["intent"]:
                raise ValueError("รหัสคำสั่งนี้ถูกใช้เริ่มงานอีกแบบแล้ว")
            return copy.deepcopy(previous["result"])
    ensure_ready(state, row, look_only=p["action"] == "test" and p.get("publish") is not True)
    result = {"ok": True}
    if p.get("fresh") is True:
        _restart(engine, state, row, result)
    release(state, _used_keys(row))
    if p["action"] == "run":
        _choose_spread(engine, state, row, p.get("spread"))
        row["active"] = True
        engine.event(row, "ทำงานตามตาราง · " + ("เกลี่ยเวลาอัตโนมัติรวมทุกชุด" if row["schedule"].get("auto")
                                                else "เวลาที่ตั้งเอง"))
    else:
        _test(engine, state, row, p, result)
        engine.event(row, "เริ่มทดสอบ 1 ครั้ง")
    if request:
        request["result"] = copy.deepcopy(result)
        state["launchRequests"] = (state["launchRequests"] + [request])[-100:]
    return result


def _resume(engine, state, p):
    row = _row(state, p.get("id"))
    release(state, _used_keys(row))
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


def _settings(engine, state, p):
    state["settings"] = {k: str(p["value"].get(k, ""))[:2000] for k in ("template_url", "thread")}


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
        raise ValueError("บัญชีนี้ใช้อยู่ใน Flow กรุณาเปลี่ยนบัญชีใน Row นั้นก่อนลบ")
    state["removedAccounts"].append({**account, "connected": False, "error": "",
                                     "removedAt": engine.clock().isoformat()})
    state["accounts"].remove(account)
    state["holds"].pop(account["id"], None)


def _restore_account(engine, state, p):
    account = next((a for a in state["removedAccounts"] if a["id"] == p.get("id")), None)
    if not account:
        raise ValueError("ไม่พบบัญชีที่ลบ")
    state["removedAccounts"].remove(account)
    state["accounts"].append({k: v for k, v in account.items() if k != "removedAt"})


_HANDLERS = {"add": _add, "row": _edit, "preset": _preset, "deletePreset": _delete_preset,
             "challenge": _challenge, "delete": _delete, "cancelTask": _cancel_task, "retryLeg": _retry_leg,
             "legNoPost": _leg_no_post,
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
