"""Phase 6: หน้าทดลองสร้างคลิป. See features/__init__.py for the contract.

A trial works on a task that already has a product (a finished look-only test): write the script and
captions, edit them, make the clip with Meta AI, play and download it. Nothing here posts. The one
way into the post queue is ``clipQueue``, and only when the person presses it.

Codex and Meta AI run in a background thread. The task and the AI account are marked busy in
``engine.busy`` meanwhile, so the queue never works the same task or account at the same time.
"""
import copy
import json
import re
import threading
import time

import capabilities
import creative_plan
import legs
import meta_render
import render_plan
from rows import DESTS, LENGTHS
from steps import creative as creative_step
from storage import read

_ID = re.compile(r"[a-f0-9]{32}")
_PUBLISH = dict(fb="publishFb", yt="publishYt", ph="publishPh")
_TRIAL_STAGES = {"review"}
_IMAGE_TYPES = dict(png="image/png", jpg="image/jpeg", webp="image/webp")
_guard = threading.Lock()


def _jobs(server):
    with _guard:
        if not hasattr(server, "clip_jobs"):
            server.clip_jobs = {}
        return server.clip_jobs


def _folder(server, task_id):
    if not isinstance(task_id, str) or not _ID.fullmatch(task_id):
        raise ValueError("งานไม่ถูกต้อง")
    return server.engine.root / "tasks" / task_id


def _find(state, task_id):
    task = next((t for t in state["tasks"] if t["id"] == task_id), None)
    if not task or not (task.get("product") or {}).get("name"):
        raise ValueError("ไม่พบงานที่มีสินค้า เลือกสินค้าใหม่")
    return task


def _trial(state, task_id):
    task = _find(state, task_id)
    if task["stage"] not in _TRIAL_STAGES or task.get("running"):
        raise ValueError("งานนี้อยู่ในคิวแล้ว ทดลองได้เฉพาะงานที่ทดสอบเสร็จแล้ว")
    return task


def _save(server, task_id, change):
    """Apply ``change(task)`` to the saved task, under the engine lock. Never touches a service."""
    engine = server.engine
    with engine.lock:
        state = engine.get("state")
        task = next((t for t in state["tasks"] if t["id"] == task_id), None)
        if task is None:
            return None
        result = change(task, state)
        engine.commit(state)
        return result


def _set_creative(task, plan):
    if (task.get("creative") or {}).get("hash") != plan["hash"]:
        task.pop("video", None)       # the old clip no longer matches the words; its files stay as evidence
        task.pop("image", None)
    task["creative"] = plan


def _start(server, task_id, kind, work, keys):
    """Run ``work()`` in the background with ``keys`` marked busy. ``work`` returns (state, note)."""
    engine, jobs = server.engine, _jobs(server)
    with engine.lock:
        if (jobs.get(task_id) or {}).get("state") == "running":
            raise ValueError("งานนี้กำลังทำอยู่ รอให้เสร็จก่อน")
        if keys & engine.busy:
            raise ValueError("บัญชีหรืองานนี้กำลังทำงานในคิว รอขั้นตอนปัจจุบันจบก่อน")
        engine.busy.update(keys)
        jobs[task_id] = dict(kind=kind, state="running", note="", at=time.time())

    def run():
        try:
            state, note = work()
        except Exception as exc:          # shown on the page; the evidence files say the rest
            state, note = "error", str(exc)[:300] or type(exc).__name__
        finally:
            with engine.lock:
                engine.busy.difference_update(keys)
        with engine.lock:
            jobs[task_id] = dict(kind=kind, state=state, note=note, at=time.time())

    threading.Thread(target=run, daemon=True).start()
    return {"ok": True, "taskId": task_id, "job": kind}


# ----- actions ------------------------------------------------------------------------------------

def creative(server, payload):
    task_id = payload.get("taskId")
    length = payload.get("length", "auto")
    if length not in LENGTHS:
        raise ValueError("ความยาวคลิปไม่ถูกต้อง")
    engine = server.engine
    if getattr(engine.provider, "MODE", "") == "simulation" and not getattr(engine.provider, "creative_ai", None):
        raise ValueError("โหมดจำลองไม่เรียก Codex จริง ทดลองเขียนบทได้ในโหมดพัฒนาหรือโปรแกรมจริง")
    task = copy.deepcopy(_trial(engine.snapshot(), task_id))
    task["config"]["length"] = length
    folder = _folder(server, task_id)

    def work():
        ask = creative_step.ai_for(engine.provider)
        try:
            plan = creative_plan.create_creative(task, engine.provider.catalog(), ask, folder)
        except creative_plan.CreativeRejected as exc:
            return "stopped", str(exc) + " · แก้บทเองได้ในช่องด้านล่าง"

        def keep(live, state):
            live["config"]["length"] = length
            _set_creative(live, plan)
        _save(server, task_id, keep)
        return "done", f"เขียนบท {plan['length']} วินาทีและแคปชันแล้ว"
    return _start(server, task_id, "creative", work, {"task:" + task_id})


def edit(server, payload):
    task_id, value = payload.get("taskId"), payload.get("creative")
    if not isinstance(value, dict):
        raise ValueError("ข้อมูลบทไม่ถูกต้อง")
    folder = _folder(server, task_id)

    def change(task, state):
        if task["stage"] not in _TRIAL_STAGES or task.get("running"):
            raise ValueError("งานนี้อยู่ในคิวแล้ว แก้บทไม่ได้")
        base = dict(task.get("creative") or {})
        base.update({k: value[k] for k in ("style", "scene", "presenter", "voice", "length", "parts", "captions")
                     if k in value})
        if base.get("length") in LENGTHS:
            task["config"]["length"] = base["length"]
        plan = creative_plan.accept_edit(task, base, folder)
        _set_creative(task, plan)
        return plan
    with server.engine.lock:
        if (_jobs(server).get(task_id) or {}).get("state") == "running":
            raise ValueError("งานนี้กำลังทำอยู่ รอให้เสร็จก่อน")
        _find(server.engine.snapshot(), task_id)
        plan = _save(server, task_id, change)
    return {"ok": True, "creative": plan}


def render(server, payload):
    task_id = payload.get("taskId")
    engine = server.engine
    snapshot = engine.snapshot()
    task = copy.deepcopy(_trial(snapshot, task_id))
    if not (task.get("creative") or {}).get("parts"):
        raise ValueError("เขียนบทก่อนสร้างคลิป")
    account = task["config"].get("ai")
    if not any(a["id"] == account and a["service"] == "ai" for a in snapshot["accounts"]):
        raise ValueError("ชุดนี้ยังไม่ได้เลือกบัญชี Meta AI")

    def work():
        result = engine.provider.perform(task, engine.snapshot(), "render")
        if result.get("video"):
            def keep(live, state):
                live.update(video=result["video"], image=result.get("image"))
            _save(server, task_id, keep)
            return "done", result.get("note") or "สร้างคลิปแล้ว"
        if result.get("wait"):
            return "waiting", result.get("note") or "Meta AI ยังทำอยู่ กดตรวจผลอีกครั้งภายหลัง"
        return "stopped", result.get("note") or "ยังสร้างคลิปไม่สำเร็จ"
    return _start(server, task_id, "render", work, {"task:" + task_id, account})


def abandon(server, payload):
    task_id = payload.get("taskId")
    _find(server.engine.snapshot(), task_id)
    with server.engine.lock:
        if "task:" + task_id in server.engine.busy:
            raise ValueError("งานนี้กำลังทำอยู่ รอให้เสร็จก่อน")
        meta_render.abandon(_folder(server, task_id), payload.get("requestId"))
    return {"ok": True}


def queue(server, payload):
    """The person chose to post this clip: it enters the queue with fresh times for the set's destinations."""
    task_id = payload.get("taskId")
    folder = _folder(server, task_id)
    intent = payload.get("intent", "hold")
    if intent not in ("hold", "publish"):
        raise ValueError("เลือกเก็บไว้รอโพสต์ หรือโพสต์")

    def change(task, state):
        if task["stage"] not in _TRIAL_STAGES or task.get("running"):
            raise ValueError("งานนี้อยู่ในคิวแล้ว")
        creative = task.get("creative") or {}
        if not render_plan.require_receipt(folder, creative.get("hash")):
            raise ValueError("ยังไม่มีคลิปที่ตรงกับบทล่าสุด สร้างคลิปก่อน")
        row = next((r for r in state["rows"] if r["id"] == task["row"]), None)
        if not row or not any(row["dest"][k]["on"] for k in DESTS):
            raise ValueError("ชุดนี้ยังไม่ได้เลือกปลายทาง ตั้งปลายทางที่หน้า Flow ก่อน")
        now = server.engine.clock()
        task["config"]["dest"] = copy.deepcopy(row["dest"])
        task.update(stage="publish", publish=True, intent=intent, go=intent == "publish", retryAt=0, attempts=0, queuedAt=now.isoformat(),
                    legs=legs.new_legs(row, (now + legs.LATE_MAX).timestamp()))
        server.engine.event(row, "ส่งคลิปที่ทดลองเข้าคิวโพสต์แล้ว" if intent == "publish"
                            else "เก็บคลิปที่ทดลองไว้ในคิว รอคุณสั่งโพสต์")
        return True
    with server.engine.lock:
        if "task:" + task_id in server.engine.busy:
            raise ValueError("งานนี้กำลังทำอยู่ รอให้เสร็จก่อน")
        _find(server.engine.snapshot(), task_id)
        _save(server, task_id, change)
        if intent == "publish":
            server.engine.start_waiting(task_id=task_id)
        server.engine.wake.set()
    return {"ok": True}


_PRODUCT_KEYS = ("shopId", "itemId", "name", "image", "shop", "price", "priceMax", "rate", "payout", "sold",
                 "rating", "extra")


def selected_product(server):
    """The product the สินค้า Shopee page handed over (features/products.py), or None."""
    try:
        from features import products
        return products.selected(server)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        return None


def from_product(server, payload):
    """A new trial for one Flow set, from the product chosen on the สินค้า Shopee page and its link."""
    import scheduler
    chosen = selected_product(server)
    if not chosen:
        raise ValueError("ยังไม่ได้เลือกสินค้า เลือกที่หน้าสินค้า Shopee ก่อน")
    if not chosen.get("ready") or not chosen.get("affiliate"):
        raise ValueError(chosen.get("note") or "สินค้านี้ยังไม่มีลิงก์ Affiliate")
    if chosen.get("simulated") and getattr(server.engine.provider, "MODE", "production") != "simulation":
        raise ValueError("สินค้านี้มาจากโหมดจำลอง ใช้สร้างคลิปจริงไม่ได้")
    engine = server.engine

    def make(state):
        row = next((r for r in state["rows"] if r["id"] == payload.get("rowId")), None)
        if not row:
            raise ValueError("เลือกชุดใน Flow ที่จะใช้แนวคลิปและบัญชี Meta AI")
        if not creative_plan.freeze_styles(row["designs"], engine.provider.catalog()):
            raise ValueError("ชุดนี้ยังไม่ได้เปิดแนวคลิปที่ใช้ได้ เปิดที่หน้า Flow ก่อน")
        task = scheduler.new_task(row, engine.clock(), test=True)
        product = {k: chosen.get(k) for k in _PRODUCT_KEYS}
        product["url"] = chosen.get("productUrl") or ""
        task.update(stage="review", go=False, trial=True, intent="preview", product=product, affiliate=chosen["affiliate"])
        state["tasks"].append(task)
        engine.event(row, "เริ่มทดลองสร้างคลิปจากสินค้าที่เลือก")
        return task["id"]
    with engine.lock:
        state = engine.get("state")
        task_id = make(state)
        engine.commit(state)
    return {"ok": True, "taskId": task_id}


def _queue_refusal(caps, payload, state):
    task = next((t for t in state["tasks"] if t["id"] == payload.get("taskId")), None)
    row = task and next((r for r in state["rows"] if r["id"] == task["row"]), None)
    dests = [k for k in DESTS if row and row["dest"][k]["on"]]
    return capabilities.first_missing(caps, [_PUBLISH[k] for k in dests])


ACTIONS = dict(clipCreative=creative, clipEdit=edit, clipRender=render, clipAbandon=abandon, clipQueue=queue,
               clipFromProduct=from_product)
REFUSALS = dict(clipCreative=lambda caps, p, s: capabilities.reason(caps, "creative"),
                clipRender=lambda caps, p, s: capabilities.reason(caps, "render"),
                clipQueue=_queue_refusal)


# ----- reading back -------------------------------------------------------------------------------

def _first(query, key):
    return (query.get(key) or [""])[0]


def status(handler, query):
    server = handler.server
    try:
        folder = _folder(server, _first(query, "task"))
    except ValueError as exc:
        return handler.reply({"error": str(exc)}, 400)
    checks = []
    try:
        attempts = read(folder / "creative-validation.json").get("attempts", [])
        checks = attempts[-1].get("errors", []) if attempts else []
    except (OSError, ValueError, AttributeError):
        pass
    with server.engine.lock:
        job = dict(_jobs(server).get(folder.name) or {})
    return handler.reply(dict(render=meta_render.describe(folder), checks=checks[:8], job=job))


def _file(folder, kind, part):
    if kind == "clip":
        return folder / render_plan.CLIP, "video/mp4"
    if kind == "part" and part in ("1", "2", "3"):
        return folder / f"part-{part}.mp4", "video/mp4"
    if kind == "image":
        image = (render_plan.load_ledger(folder) or {}).get("image") or {}
        name = str(image.get("file") or "")
        match = re.fullmatch(r"start\.(png|jpg|webp)", name)
        if match:
            return folder / name, _IMAGE_TYPES[match[1]]
    return None, None


def clip_file(handler, query):
    """A clip, part or start picture of one task, with HTTP Range so the player can seek."""
    try:
        folder = _folder(handler.server, _first(query, "task"))
    except ValueError as exc:
        return handler.reply({"error": str(exc)}, 400)
    path, kind = _file(folder, _first(query, "kind"), _first(query, "part"))
    if not path or not path.is_file():
        return handler.reply({"error": "ยังไม่มีไฟล์นี้"}, 404)
    name = f"shopee-clip-{folder.name[:8]}{path.suffix}" if _first(query, "download") == "1" else None
    send_file(handler, path, kind, name)


def _range(header, size):
    """(start, end) of a single byte range, None for the whole file, or False when it cannot be served."""
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not match or not (match[1] or match[2]):
        return None
    if match[1]:
        start = int(match[1])
        end = min(int(match[2]) if match[2] else size - 1, size - 1)
    else:
        start, end = max(0, size - int(match[2])), size - 1
    return (start, end) if start <= end < size else False


def send_file(handler, path, kind, download=None):
    size = path.stat().st_size
    span = _range(handler.headers.get("Range"), size)
    if span is False:
        handler.send_response(416)
        handler.send_header("Content-Range", f"bytes */{size}")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return
    start, end = span or (0, size - 1)
    handler.send_response(206 if span else 200)
    handler.send_header("Content-Type", kind)
    handler.send_header("Accept-Ranges", "bytes")
    handler.send_header("Content-Length", str(end - start + 1))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    if span:
        handler.send_header("Content-Range", f"bytes {start}-{end}/{size}")
    if download:
        handler.send_header("Content-Disposition", f'attachment; filename="{download}"')
    handler.end_headers()
    try:
        with open(path, "rb") as source:
            source.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = source.read(min(65536, left))
                if not chunk:
                    break
                handler.wfile.write(chunk)
                left -= len(chunk)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
        pass        # the player moved on to another range


GETS = {"/api/clip-file": clip_file, "/api/clip-status": status}
STREAMS = {}


def public(server, state):
    with _guard:
        jobs = json.loads(json.dumps(getattr(server, "clip_jobs", {})))
    return {"clipJobs": jobs}
