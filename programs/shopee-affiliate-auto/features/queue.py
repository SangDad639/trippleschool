"""Phase 5/8: the post queue (หน้าคิวโพสต์): a clip, a product, captions, destinations and an intent.

  queueAdd    {clip, product, captions, dest, intent, at?, requestId, aiLabel?}
              ``clip``: an uploaded clip id (features/media.py) or a task id whose clip is finished.
              ``aiLabel``: ask for the Shopee Video AI label on an upload. Generated clips always require it.
              ``product``: {"from": "selected"} (the product page's hand-over) or {"from": "task", "id"} (a product
              a Flow task already found). Product details and links are read on this side, never taken from the screen.
              ``intent``: hold (default, "เก็บไว้รอโพสต์") | draft (Shopee Video only) | publish.
              ``at``: "YYYY-MM-DDTHH:MM" Bangkok time for publish; none means now. Same ``requestId`` = same task.
  queueIntent {taskId, intent, at?}   what a person wants now. Never resends a destination that succeeded.
  queuePause / queueResume / queueCancel {taskId}
  queueEdit   {taskId, captions?}   captions of destinations not sent yet
  queueMove   {taskId, at}   another time, for work not sent anywhere yet
  queueNow    {taskId}   post as soon as it is ready, ahead of its time and of the room between posts

Each task keeps its clip in its own folder ``tasks/<id>/clip.mp4`` (the upload folder itself, or a hard link /
copy of a finished clip), because the posting steps only open files inside the task's folder.
See features/__init__.py for the contract.
"""
import copy
from datetime import datetime, timedelta
import os
from pathlib import Path
import re
import shutil
import uuid

import actions
import capabilities
import legs
import render_plan
from errors import ServiceError
from features import media
from rows import DESTS, needs_channel
from scheduler import BKK
import video_artifact

PH_CAPTION_MAX = 150          # phones/publish.py MAX_CAPTION: one line in Shopee Video
CAPTION_MAX = 2200
REQUESTS_KEPT = 200
_REQUEST_ID = re.compile(r"[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}")
_ID = re.compile(r"[a-f0-9]{32}")
_AT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
_PRODUCT_KEYS = ("name", "shopId", "itemId", "image", "price", "url", "productUrl")
INTENT_NAMES = dict(hold="เก็บไว้รอโพสต์", draft="บันทึกแบบร่าง", publish="โพสต์")


# ----- reading what the screen chose --------------------------------------------------------------

def _task(state, task_id):
    task = next((t for t in state["tasks"] if t["id"] == task_id), None)
    if not task:
        raise ValueError("ไม่พบงานนี้ในคิว")
    return task


def requires_ai_label(root, state, task, *, stored=None):
    """Whether Shopee Video must be marked as AI, for both queue selection and the phone's last check.

    Queue copies have video.source='queue'. Follow the original clip IDs for older tasks without aiLabel,
    including uploads whose first task shares their own ID. ``stored`` is optional preloaded media.info.
    """
    seen = set()
    while task:
        video = task.get("video")
        origin = video.get("source") if isinstance(video, dict) else None
        if task.get("aiLabel") is True or origin in ("meta", "render"):
            return True
        if stored is None:
            stored = media.info(root, task.get("id"))
        source = (stored or {}).get("source")
        if source in ("render", "meta"):
            return True
        # Older Flow clips can be recorded as a bare file name, with no source field.
        if (task.get("kind") != "manual" and (task.get("row") or task.get("clipTest"))
                and origin != "upload" and source != "upload"):
            return True
        seen.add(task.get("id"))
        clip = task.get("clip")
        if not isinstance(clip, str) or not _ID.fullmatch(clip) or clip in seen:
            break
        task = next((t for t in state.get("tasks", []) if t["id"] == clip), {"id": clip})
        stored = None
    return False


def _finished_clip(root, state, clip_id):
    """The MP4 file for ``clip_id``: an upload, or the clip a task already made."""
    task = next((t for t in state["tasks"] if t["id"] == clip_id), None)
    found = media.info(root, clip_id)
    if found:
        ai_label = requires_ai_label(root, state, task or {"id": clip_id}, stored=found)
        return media.folder(root, clip_id) / media.CLIP, dict(found, aiLabel=ai_label)
    if not task or not video_artifact.name_of(task):
        raise ValueError("ไม่พบคลิปนี้ เลือกไฟล์ MP4 ใหม่")
    try:
        path = video_artifact.resolve(root, task)
    except ServiceError as exc:
        raise ValueError(str(exc)) from exc
    return path, dict(id=clip_id, seconds=media.probe(path)["seconds"], source="task",
                      aiLabel=requires_ai_label(root, state, task, stored={}))


def _product(server, state, choice):
    """The product and its affiliate link, from what this program already holds."""
    choice = choice if isinstance(choice, dict) else {}
    if choice.get("from") == "selected":
        from features import products       # the product page's own reader of its hand-over
        chosen = getattr(products, "selected", lambda *a: None)(server, state)
        if not chosen or not chosen.get("ready") or not chosen.get("affiliate"):
            raise ValueError((chosen or {}).get("note") or "เลือกสินค้าและสร้างลิงก์ที่หน้าสินค้า Shopee ก่อน")
        product = {k: chosen.get(k) for k in _PRODUCT_KEYS if chosen.get(k) is not None}
        product["url"] = chosen.get("productUrl") or product.get("url", "")
        return product, chosen["affiliate"], chosen.get("account", "")
    if choice.get("from") == "task":
        source = _task(state, choice.get("id"))
        if not source.get("product") or not source.get("affiliate"):
            raise ValueError("งานนี้ยังไม่มีสินค้าและลิงก์")
        return copy.deepcopy(source["product"]), source["affiliate"], source["config"].get("sp", "")
    raise ValueError("เลือกสินค้าก่อน")


def _account(state, account_id, service):
    return next((a for a in state["accounts"] if a["id"] == account_id and a["service"] == service), None)


def _dest(state, value):
    value = value if isinstance(value, dict) else {}
    dest = {}
    for key in DESTS:
        given = value.get(key) if isinstance(value.get(key), dict) else {}
        item = dict(on=given.get("on") is True, account=str(given.get("account") or ""))
        if key != "ph":
            item["link"] = "caption"        # the link goes in the caption: no comment step for a hand-queued clip
        if key == "fb":
            item["page"] = str(given.get("page") or "")
        if key == "yt":
            item["channel"] = str(given.get("channel") or "")
        if item["on"]:
            account = _account(state, item["account"], key)
            if not account or not account.get("connected"):
                raise ValueError("เลือกบัญชีที่เชื่อมแล้วของ " + {"fb": "Facebook", "yt": "YouTube",
                                                                  "ph": "มือถือ"}[key])
            if key == "ph" and not account.get("serial"):
                raise ValueError("เลือกมือถือที่ผูกกับเครื่องจริงแล้ว ที่หน้าเชื่อมต่อมือถือ")
            if key == "fb" and not any(p["id"] == item["page"] for p in account.get("pages", [])):
                raise ValueError("เลือกเพจ Facebook")
            if key == "yt" and needs_channel(account, item):
                raise ValueError("บัญชี YouTube นี้มีหลายช่อง เลือกช่องที่จะโพสต์ก่อน")
            if key == "yt" and item["channel"] and not any(
                    c.get("id") == item["channel"] for c in account.get("channels") or []):
                raise ValueError("ช่องไม่อยู่ในบัญชี YouTube ที่เลือก")
        dest[key] = item
    if not any(d["on"] for d in dest.values()):
        raise ValueError("เปิดอย่างน้อย 1 ช่องทาง")
    return dest


def _captions(value, dest):
    value = value if isinstance(value, dict) else {}
    captions = {}
    for key in DESTS:
        text = value.get(key, "")
        if not isinstance(text, str) or len(text) > CAPTION_MAX:
            raise ValueError("แคปชันยาวเกินไป")
        text = text.strip()
        if dest[key]["on"] and not text:
            raise ValueError("เขียนแคปชันให้ทุกช่องทางที่เปิด")
        if key == "ph" and (len(text) > PH_CAPTION_MAX or "\n" in text or "\r" in text):
            raise ValueError(f"แคปชัน Shopee Video ต้องเป็นบรรทัดเดียว ไม่เกิน {PH_CAPTION_MAX} ตัวอักษร")
        captions[key] = text
    return captions


def _intent(value, dest):
    intent = value or "hold"
    if intent not in ("hold", "draft", "publish"):
        raise ValueError("เลือกเก็บไว้รอโพสต์ บันทึกแบบร่าง หรือโพสต์")
    if intent == "draft" and (not dest["ph"]["on"] or dest["fb"]["on"] or dest["yt"]["on"]):
        raise ValueError("บันทึกแบบร่างทำได้เฉพาะ Shopee Video ในมือถือ ปิดช่องทางอื่นก่อน")
    return intent


def _when(engine, value):
    now = engine.clock()
    if not value:
        return now
    if not isinstance(value, str) or not _AT.fullmatch(value):
        raise ValueError("เวลาโพสต์ไม่ถูกต้อง")
    at = datetime.fromisoformat(value).replace(tzinfo=BKK)
    if at < now - timedelta(minutes=2):
        raise ValueError("เวลาโพสต์ผ่านไปแล้ว")
    return at


# ----- the task -----------------------------------------------------------------------------------

def _place_clip(root, state, task_id, source):
    """The clip inside the task's own folder (hard link when possible, so a big file is not copied)."""
    base = media.folder(root, task_id)
    base.mkdir(parents=True, exist_ok=True)
    target = base / media.CLIP
    if Path(source).resolve() != target.resolve():
        try:
            os.link(source, target)
        except OSError:
            shutil.copyfile(source, target)
        if not media.info(root, task_id):     # so /api/clip plays it by the task's id; not listed again as a clip to choose
            media.save_info(base, dict(id=task_id, name=media.CLIP, size=target.stat().st_size,
                                       seconds=media.probe(target)["seconds"], source="queue", at=""))
    info = render_plan.probe(target)
    if video_artifact.compatible(info):
        try:
            render_plan.make_playable(target)
        except RuntimeError as exc:
            raise ValueError(f"{video_artifact.compatible(info)} · {exc}") from exc
        info = render_plan.probe(target)
    return video_artifact.build(task_id, target, source="queue", info=info, url=f"/api/clip?id={task_id}")


def _task_id(engine, state, clip_id):
    """An upload no task uses yet becomes the task's own folder; otherwise the task gets a new one."""
    found = media.info(engine.root, clip_id) or {}
    if found.get("source") != "upload" or any(t["id"] == clip_id for t in state["tasks"]):
        return uuid.uuid4().hex
    with engine.lock:
        before = engine.history.full(clip_id)
    folder = engine.root / "tasks" / clip_id
    sent = (folder / "phone").exists() or any(folder.glob("*-post*.json"))
    # Queued before, maybe long ago: its receipts belong to that post and must not answer for a new one.
    return uuid.uuid4().hex if before or sent else clip_id


def _new_task(engine, task_id, p, product, link, sp, dest, captions, intent, at, clip_id, seconds, video):
    deadline = (at + legs.LATE_MAX).timestamp()
    config = dict(id="", name="", sp=sp, ai="", dest=dest, schedule=dict(times=[], lead=0, jitter=0), length="auto",
                  designs=[], styles=[], custom="", productRules=None, active=False)
    task = dict(id=task_id, key="manual:" + p["requestId"].lower(), kind="manual", row="",
                name=product.get("name") or "คลิปจากคิวโพสต์", at=at.isoformat(), start=at.isoformat(),
                stage="publish", slot=None, go=intent != "publish" or at <= engine.clock() + timedelta(minutes=1),
                test=False, publish=intent == "publish", intent=intent,
                config=config, legs=legs.new_legs(config, deadline), attempts=0, retryAt=0, running=False,
                design=None, style=None, product=product, affiliate=link, creative=dict(captions=captions),
                video=video, clip=clip_id, seconds=seconds, events=[])
    return task


def add(server, payload):
    engine = server.engine
    request_id = payload.get("requestId")
    if not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id):
        raise ValueError("รหัสคำสั่งไม่ถูกต้อง")
    state = engine.snapshot()
    known = next((r for r in state.get("queueRequests") or [] if r["requestId"] == request_id.lower()), None)
    if known:
        return {"ok": True, "taskId": known["taskId"], "reused": True}
    source, found = _finished_clip(engine.root, state, payload.get("clip"))
    if not isinstance(payload.get("aiLabel", False), bool):
        raise ValueError("เลือกว่าจะเปิดป้ายเนื้อหาจาก AI หรือไม่")
    product, link, sp = _product(server, state, payload.get("product"))
    dest = _dest(state, payload.get("dest"))
    captions = _captions(payload.get("captions"), dest)
    intent = _intent(payload.get("intent"), dest)
    at = _when(engine, payload.get("at"))
    task_id = _task_id(engine, state, payload["clip"])
    video = _place_clip(engine.root, state, task_id, source)     # file work stays outside engine.lock
    with engine.lock:
        state = engine.get("state")
        known = next((r for r in state.get("queueRequests") or [] if r["requestId"] == request_id.lower()), None)
        if known:
            return {"ok": True, "taskId": known["taskId"], "reused": True}
        if any(t["id"] == task_id for t in state["tasks"]):
            raise ValueError("คลิปนี้เพิ่งถูกใช้ในงานอื่น กรุณากดเพิ่มเข้าคิวอีกครั้ง")
        task = _new_task(engine, task_id, payload, product, link, sp, dest, captions, intent, at,
                         payload["clip"], found["seconds"], video)
        task["aiLabel"] = found["aiLabel"] or payload.get("aiLabel") is True
        engine.event(task, "เพิ่มเข้าคิวโพสต์ · " + INTENT_NAMES[intent])
        state["tasks"].append(task)
        state["queueRequests"] = ((state.get("queueRequests") or [])
                                  + [dict(requestId=request_id.lower(), taskId=task["id"])])[-REQUESTS_KEPT:]
        engine.commit(state)
        engine.wake.set()
    return {"ok": True, "taskId": task["id"]}


def _change(server, payload, change):
    """Apply ``change(engine, state, task)`` to one task under the lock, then save."""
    engine = server.engine
    with engine.lock:
        state = engine.get("state")
        task = _task(state, payload.get("taskId"))
        if task["stage"] == "cancelled":
            raise ValueError("งานนี้หยุดแล้ว")
        with engine.nothing_half_done():
            answer = change(engine, state, task, payload) or {}
        engine.commit(state)
        if change in (_resume, _now) or (change is _set_intent and payload.get("intent") in legs.SENDING):
            engine.start_waiting(task_id=task["id"])     # opened with --wait-for-run: the person asked for this one
        engine.wake.set()
    return {"ok": True, **answer}


def _set_intent(engine, state, task, p):
    intent = p.get("intent")
    if intent not in ("hold", "draft", "publish"):
        raise ValueError("เลือกเก็บไว้รอโพสต์ บันทึกแบบร่าง หรือโพสต์")
    if legs.intent_of(task) == "preview":
        raise ValueError("งานทดสอบนี้ดูอย่างเดียว เริ่มงานใหม่เพื่อโพสต์")
    if task.get("slim"):
        raise ValueError("งานนี้เก่าเกิน 30 วันแล้ว เลือกคลิปเดิมแล้วเพิ่มเข้าคิวใหม่")
    if task["stage"] == "check":
        raise ValueError("ตรวจก่อนว่าโพสต์เดิมขึ้นหรือยัง แล้วกดพบหรือไม่พบโพสต์")
    if task.get("running") and any(l.get("running") for l in task["legs"].values()):
        raise ValueError("กำลังส่งอยู่ รอให้ขั้นตอนนี้จบก่อน")
    _check_new_intent(state, task, intent)
    if intent == "draft":
        _intent(intent, task["config"]["dest"])
    now = engine.clock()
    at = _when(engine, p.get("at")) if intent == "publish" else now
    task.update(intent=intent, publish=intent == "publish")
    task.pop("intentNote", None)
    task.pop("parked", None)        # parked again at once if this build cannot do it
    if task["stage"] == "drafted" and intent == "publish":
        task["stage"] = "publish"
        for leg in task["legs"].values():
            if leg["state"] == "draft":
                leg.update(state="wait", note="โพสต์จากแบบร่างเดิม ไม่สร้างแบบร่างใหม่")
    if intent in legs.SENDING:
        # A time later than now waits for it; now, or a draft, goes as soon as the destination is free.
        task["go"] = intent == "draft" or at <= now + timedelta(minutes=1)
        if task["stage"] == "publish":
            task["at"] = max(at, now).isoformat()
        for leg in task["legs"].values():
            if leg["state"] not in legs.SETTLED:
                leg["deadline"] = (max(at, now) + legs.LATE_MAX).timestamp()
                if not leg.get("retired"):
                    leg.pop("checkOnly", None)
    engine.event(_event_target(state, task), "เปลี่ยนเป็น " + INTENT_NAMES[intent])


def _check_new_intent(state, task, intent):
    """Not while an earlier send is unclear: it would be forgotten. And never to a destination the set left behind."""
    open_legs = {k: leg for k, leg in task["legs"].items() if leg["state"] not in legs.SETTLED or leg["state"] == "draft"}
    if any(leg.get("submitted") and not leg.get("receipt") for leg in open_legs.values()):
        raise ValueError("ช่องทางหนึ่งอาจโพสต์ไปแล้ว กดทำต่อเพื่อให้โปรแกรมตรวจก่อน แล้วจึงเปลี่ยน")
    moved = next(filter(None, (actions._moved(state, task, k) for k in open_legs)), "") if intent in legs.SENDING else ""
    if moved:
        raise ValueError(moved + actions.SEND_ELSEWHERE)


def _event_target(state, task):
    return actions.row_for(state, task) or task


def _pause(engine, state, task, p):
    task.update(go=False, paused=True)
    for leg in task["legs"].values():
        leg.pop("forced", None)
    engine.event(_event_target(state, task), "พักงานนี้หลังจบขั้นตอนปัจจุบัน")


def _resume(engine, state, task, p):
    if task["stage"] in legs.TERMINAL:
        raise ValueError("งานนี้จบแล้ว")
    task.update(retryAt=0)
    task.pop("paused", None)
    task.pop("parked", None)
    now = engine.clock()
    if task["test"]:
        legs.grant(task, now)
    elif datetime.fromisoformat(task["at"]) <= now or legs.intent_of(task) != "publish":
        if task.get("kind") == "manual":
            task["go"] = True
        else:
            legs.grant(task, now)
    elif task.get("kind") != "manual" and not actions.row_for(state, task)["active"]:
        raise ValueError("ชุดของงานนี้พักอยู่ กดเริ่มที่หน้า Flow เพื่อโพสต์ตามเวลา หรือเลือกโพสต์ตอนนี้")
    for leg in task["legs"].values():
        leg["retryAt"] = 0
    engine.event(_event_target(state, task), "ทำงานนี้ต่อ")


def _cancel(engine, state, task, p):
    if task["stage"] in legs.TERMINAL:
        raise ValueError("งานนี้จบแล้ว")
    task.update(cancelledFrom=task["stage"], cancelledAt=engine.clock().isoformat(), stage="cancelled", go=False)
    legs.close(task, engine.clock())
    engine.event(_event_target(state, task), "หยุดงานนี้แล้ว เก็บประวัติและหลักฐานเดิมไว้")


def _unsent(task):
    if task["stage"] in legs.TERMINAL or legs.sent(task):
        raise ValueError("งานนี้จบแล้วหรือส่งไปแล้วบางช่องทาง เปลี่ยนเวลาไม่ได้")


def _move(engine, state, task, p):
    """Another time for work that has not been sent anywhere. Its place in the schedule stays taken."""
    _unsent(task)
    if legs.intent_of(task) == "preview" or not p.get("at"):
        raise ValueError("เลือกวันและเวลาใหม่")
    at = _when(engine, p["at"])
    lead = datetime.fromisoformat(task["at"]) - datetime.fromisoformat(task["start"])
    task.update(at=at.isoformat(), start=(at - max(lead, timedelta())).isoformat(), go=False)
    for leg in task["legs"].values():
        leg["deadline"] = (at + legs.LATE_MAX).timestamp()
        leg.pop("forced", None)
        if leg.pop("spaced", None):
            leg.update(retryAt=0, note="")
    engine.event(_event_target(state, task), f"เลื่อนเวลาโพสต์เป็น {at:%d/%m %H:%M} น.")


def _now(engine, state, task, p):
    """Post as soon as it is ready, without waiting for its time or for room after the last post."""
    if task["stage"] in legs.TERMINAL or legs.intent_of(task) == "preview":
        raise ValueError("งานนี้จบแล้ว หรือเป็นงานทดสอบที่ไม่โพสต์")
    if legs.intent_of(task) != "publish":
        raise ValueError("เลือกโพสต์จริงก่อน แล้วจึงกดโพสต์ตอนนี้")
    task.pop("paused", None)
    legs.grant(task, engine.clock())
    for leg in task["legs"].values():
        if leg["state"] in ("wait", "retry"):
            leg.update(forced=True, retryAt=0)
    engine.event(_event_target(state, task), "สั่งโพสต์ตอนนี้")


def _edit(engine, state, task, p):
    if task.get("kind") != "manual":
        raise ValueError("แก้แคปชันของงานจาก Flow ที่หน้า Flow อัตโนมัติ")
    old = (task.get("creative") or {}).get("captions") or {}
    new = _captions({**old, **(p.get("captions") or {})}, task["config"]["dest"])
    for key, leg in task["legs"].items():
        if new[key] != old.get(key) and (legs.sent({"legs": {key: leg}}) or leg["state"] in legs.LEG_DONE):
            raise ValueError("ช่องทางนี้ส่งไปแล้ว แก้แคปชันไม่ได้")
    task["creative"] = dict(task.get("creative") or {}, captions=new)
    engine.event(_event_target(state, task), "แก้แคปชันแล้ว")


def _refuse_intent(caps, payload, state):
    """A post or a draft needs this build to be able to send it."""
    intent = payload.get("intent") or "hold"
    if intent not in legs.SENDING:
        return ""
    dest = payload.get("dest")
    if payload.get("action") != "queueAdd":
        task = next((t for t in state["tasks"] if t["id"] == payload.get("taskId")), None)
        dest = task and task["config"]["dest"]
    keys = [capabilities.send_key(intent, k) for k in DESTS if isinstance(dest, dict) and (dest.get(k) or {}).get("on")]
    return capabilities.first_missing(caps, keys)


def _refuse_resume(caps, payload, state):
    task = next((t for t in state["tasks"] if t["id"] == payload.get("taskId")), None)
    return capabilities.first_missing(caps, capabilities.needs(task)) if task else ""


def public(server, state):
    """Clips that can be queued, and products a task already found with their links (read only)."""
    root = server.engine.root
    tasks = {task["id"]: task for task in state["tasks"]}
    clips = [dict(c, kind="upload", aiLabel=requires_ai_label(root, state, tasks.get(c["id"], c), stored=c))
             for c in media.listing(root, 40)]
    shown = {c["id"] for c in clips}
    for task in reversed(state["tasks"]):
        if video_artifact.usable(task) and task["id"] not in shown and task.get("kind") != "manual" and _ID.fullmatch(task["id"]):
            clips.append(dict(id=task["id"], name=(task.get("product") or {}).get("name") or task["name"],
                              kind="task", at=task["at"], aiLabel=requires_ai_label(root, state, task, stored={})))
            shown.add(task["id"])
    products, seen = [], set()
    for task in reversed(state["tasks"]):
        product = task.get("product") or {}
        key = (str(product.get("shopId")), str(product.get("itemId")), task.get("affiliate"))
        if task.get("affiliate") and product.get("name") and key not in seen and task.get("kind") != "manual":
            seen.add(key)
            products.append(dict(task=task["id"], name=product["name"], affiliate=task["affiliate"]))
    return {"postQueue": {"clips": clips[:60], "products": products[:60], "limits": dict(
        maxMb=media.MAX_BYTES // (1024 * 1024), minSeconds=media.MIN_SECONDS, maxSeconds=media.MAX_SECONDS,
        phCaption=PH_CAPTION_MAX)}}


ACTIONS = {"queueAdd": add,
           "queueIntent": lambda server, p: _change(server, p, _set_intent),
           "queuePause": lambda server, p: _change(server, p, _pause),
           "queueResume": lambda server, p: _change(server, p, _resume),
           "queueCancel": lambda server, p: _change(server, p, _cancel),
           "queueEdit": lambda server, p: _change(server, p, _edit),
           "queueMove": lambda server, p: _change(server, p, _move),
           "queueNow": lambda server, p: _change(server, p, _now)}
GETS = {}
STREAMS = {}
REFUSALS = {"queueAdd": _refuse_intent, "queueIntent": _refuse_intent, "queueResume": _refuse_resume, "queueNow": _refuse_resume}
