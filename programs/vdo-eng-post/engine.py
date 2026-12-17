import asyncio
import copy
import json
import logging
import os
import random
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import providers as api
import chat_agent
import studio_steps

ROOT = (Path(os.environ["VDO_ENG_DATA_DIR"]) if os.getenv("VDO_ENG_DATA_DIR")
        else Path(os.getenv("LOCALAPPDATA", Path.home())) / "TripleSchool" / "VdoEngPost")
BKK = timezone(timedelta(hours=7))
LEAD = 7200
WEEK = 7 * 86400
channels = {}
trash = {}
workers = {}
render_lock = asyncio.Lock()


def uid():
    return uuid.uuid4().hex


def save(c):
    folder = ROOT / c["id"]
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "state.tmp"
    tmp.write_text(json.dumps(c, ensure_ascii=False), encoding="utf8")
    tmp.replace(folder / "state.json")


def load():
    for path in ROOT.glob("*/state.json"):
        c = json.loads(path.read_text("utf8"))
        if c.get("deletedAt"):
            trash[c["id"]] = c
            continue
        channels[c["id"]] = c
        for task in c["tasks"]:
            if task.get("editor", {}).get("mode") == "resize":
                task["editor"].pop("retryAt", None)
            task.pop("stopRequested", None)
            task.pop("postAfterRender", None)
            # Recover completed local renders hidden by edits in earlier releases.
            if task["state"] == "queued" and not task.get("previousPath") and not task.get("file"):
                runs = path.parent / "chat-motion"
                old = (p for p in runs.glob("*/clip.mp4") if p.parent.name.startswith(task["id"] + "-")
                       and p.resolve().is_relative_to(path.parent.resolve()) and p.is_file() and p.stat().st_size)
                previous = max(old, key=lambda p: p.stat().st_mtime, default=None)
                if previous:
                    task["previousPath"] = str(previous)
            if task.get("preview") == "done" and task["state"] == "queued" and Path(task.get("previewPath", "")).is_file():
                task.update(state="ready", file=task["previewPath"])
            if task.get("preview") in ("working", "waiting", "pending"):
                task.update(preview="paused", previewNote="หยุดสร้างเมื่อปิดโปรแกรม")
            if task["state"] == "making":
                task["state"] = "queued"
            if task["state"] == "sending":
                task["state"] = "unknown"
                task["note"] = "ปิดเครื่องระหว่างส่ง ตรวจปลายทางก่อนโพสต์ซ้ำ"
                c.update(active=False, warning=task["note"])
        save(c)


def move_channel(channel, *, restore=False):
    """Keep renders and shared browser profiles in place, outside the active queue."""
    identifier = channel["id"]
    if channel["active"]:
        raise ValueError("กดหยุดช่องก่อนลบ")
    if (any(key[0] == identifier for key in workers) or
            any(t["state"] in ("making", "sending", "pending") or manual_render(t)
                or t.get("editor", {}).get("postAfterResize") for t in channel["tasks"])):
        raise ValueError("รอให้สร้างหรือส่งคลิปเสร็จ หรือหยุดงานก่อนลบช่อง")
    source, destination = (trash, channels) if restore else (channels, trash)
    updated = dict(channel, revision=channel["revision"] + 1)
    if restore:
        updated.pop("deletedAt")
    else:
        updated["deletedAt"] = time.time()
    save(updated)
    channel["revision"] = updated["revision"]
    if not restore:
        channel["deletedAt"] = updated["deletedAt"]
    del source[identifier]
    destination[identifier] = updated
    sync_stories()
    return updated


def slots(config, start, days=22):
    first = datetime.fromtimestamp(start, BKK).replace(hour=0, minute=0, second=0, microsecond=0)
    for offset in range(days):
        day = first + timedelta(days=offset)
        if day.weekday() in config["days"]:
            for clock in sorted(config["times"]):
                h, m = map(int, clock.split(":"))
                at = int(day.replace(hour=h, minute=m).timestamp())
                if at >= start:
                    yield at


def post_text(item):
    import re
    if item.get("postText"):
        return item["postText"]
    text = str(item.get("caption") or item.get("title") or "").strip()
    if "#" in text:
        return text[:1500]
    topic = re.sub(r"[^a-zA-Z0-9ก-๙]", "", (item.get("direction") or "").split(" · ")[0])[:32]
    tags = ("#" + topic + " " if topic else "") + "#เรื่องน่ารู้ #ชวนคุย"
    return text[:1400] + "\n\n" + tags


async def create_and_post(c, task):
    try:
        await preview(c, task)
        if task["state"] == "ready" and not task.get("stopRequested") and not task.get("editor"):
            await perform(c, "publish", task, manual=True)
    finally:
        task.pop("postAfterRender", None)
        save(c)


def skipped_slots(c):
    return {t["at"] for t in c["tasks"] if t["state"] == "cancelled"}


def new_tasks(config, topics, start, skipped=()):
    # Leave a deleted slot empty even when it was the last item in the queue.
    available = (at for at in slots(config, start, 22 + 7 * len(skipped)) if at not in skipped)
    return [dict(id=uid(), at=at, seconds=random.randint(config["low"], config["high"]),
                 title=item["title"], story=item["story"], postText=post_text(item), direction=item.get("direction", ""),
                 angle=item.get("angle", ""), state="queued", results={},
                 config=copy.deepcopy(config),
                 platforms=config["platforms"], profile=config["profile"], accounts=config.get("accounts"))
            for at, item in zip(available, topics)]


def has_motion_sample(c, task):
    """A reused library clip may have a completely different look from its Task."""
    if not task.get("file") or not task.get("config"):
        return False
    try:
        folder = ROOT / c["id"]
        source = Path(task["file"])
        expected = studio_steps.run_folder(folder, task_config(c, task), task) / "clip.mp4"
        return source == expected and source.is_file() and source.stat().st_size > 0
    except (KeyError, OSError, TypeError):
        return False


def public(c):
    out = {k: v for k, v in c.items() if k not in ("kie", "social", "ideas")}
    out["tasks"] = [{**{k: v for k, v in t.items() if k not in ("file", "script", "previewPath", "previousPath")},
                     "postText": post_text(t),
                     "hasClip": bool(t.get("file")),
                     "hasMotionSample": has_motion_sample(c, t),
                     "hasPrevious": bool(t.get("previousPath")),
                     "retryable": t["state"] in ("failed", "partial") and bool(t.get("request"))
                     and any(not r["ok"] and not r.get("draft") for r in t.get("results", {}).values())}
                    for t in c["tasks"] if t["state"] != "cancelled"]
    out["hasKey"] = bool(c.get("kie"))
    out["hasSocial"] = bool(c.get("social"))
    out["creditLow"] = c.get("balance") is not None and c["balance"] < c.get("creditFloor", 0)
    return out


def error(e):
    if any(word in str(e).lower() for word in ("เครดิต", "insufficient credit", "payment required")):
        return "เครดิต KIE ไม่เพียงพอ"
    if any(word in str(e).lower() for word in ("captcha", "เข้าสู่ระบบ", "login", "unauthorized", "401")):
        return "ตรวจสอบการเข้าสู่ระบบหรือยืนยันตัวตน"
    if isinstance(e, ValueError) and str(e) and any("ก" <= ch <= "๙" for ch in str(e)):
        return str(e)[:180]
    return "งานยังไม่เสร็จ อยู่ระหว่างตรวจสอบ"


def results(task, response):
    data = response.get("results") or {}
    if response.get("request_id"):
        task["request"] = response["request_id"]
    if isinstance(data, list):
        data = {r.get("platform"): r for r in data if isinstance(r, dict)}
    for platform in task["platforms"]:
        row = data.get(platform) or {}
        if isinstance(row.get("success"), bool) and row.get("message") != "Queued":
            draft = row.get("fallback_to_inbox") or row.get("post_url") == "Video sent to Inbox (No Public URL)"
            task["results"][platform] = dict(ok=row["success"] and not row.get("skipped") and not draft, draft=bool(draft),
                                             url=row.get("post_url") or row.get("url"),
                                             reason="ตรวจกล่องข้อความ TikTok เพื่อเผยแพร่" if draft else
                                             str(row.get("error") or row.get("message") or "")[:160])
    done = len(task["results"])
    if done == len(task["platforms"]):
        count = sum(bool(r["ok"]) for r in task["results"].values())
        task["state"] = "posted" if count == done else "partial" if count else "failed"
        task["resultAt"] = time.time()
        task.pop("retry_started", None)
    elif task.get("request") and response.get("status") not in ("failed", "completed"):
        task.update(state="pending", request=response.get("request_id") or task["request"])
    else:
        task.update(state="unknown", note="ไม่มีรหัสยืนยัน กรุณาตรวจโพสต์ที่ปลายทาง")


def task_config(c, task):
    snapshot = task.get("config") or {}
    # Old snapshots predate the tone field. Never inject a later channel tone into an existing clip.
    defaults = {"tone": "", "channelIdea": ""} if snapshot else {}
    return {**c["config"], **defaults, **snapshot, **task.get("settings", {})}


async def produce(c, task):
    async with render_lock:
        if not c["active"]:
            return
        if time.time() >= task["at"]:
            task["state"] = "missed"
            return
        key = api.secret(c["kie"], True)
        c["balance"] = await api.balance(key)
        if not c["active"]:
            return
        if c["balance"] < api.estimate(task["seconds"]) and not (
                task.get("preview") == "done" and Path(task.get("previewPath", "")).is_file()):
            raise ValueError("เครดิต KIE ต่ำกว่าประมาณการ เติมเครดิตแล้วกด Run อีกครั้ง")
        task.pop("pausedAt", None)
        task.pop("preview", None)
        task["state"] = "making"
        save(c)
        rendered = await api.render(key, task_config(c, task), task, ROOT / c["id"], lambda: production_checkpoint(c, task))
        production_checkpoint(c, task)
        task["file"] = rendered
        task["state"] = "ready"
        task["note"] = "สร้างคลิปเสร็จแล้ว · รอเวลาโพสต์"
        try:
            c["balance"] = await api.balance(key)
        except Exception:
            logging.warning("Could not refresh KIE balance for %s", c["id"])


OPEN_STATES = {"queued", "making", "ready", "sending", "pending"}


def missing_tasks(c):
    cfg = c["config"]
    target = len(cfg["days"]) * len(cfg["times"])
    return max(0, target - sum(t["state"] in OPEN_STATES for t in c["tasks"]))


def append_ideas(c):
    count = missing_tasks(c)
    if not c["active"] or not count or not c["ideas"]:
        return
    last = max((t["at"] for t in c["tasks"] if t["state"] != "cancelled"), default=0)
    start = max(time.time() + LEAD, last + 1)
    tasks = new_tasks(c["config"], c["ideas"][:count], start, skipped_slots(c))
    c["tasks"].extend(tasks)
    del c["ideas"][:len(tasks)]


async def refill(c):
    if not c["active"] or not missing_tasks(c):
        return
    config = c["config"]
    if not c["ideas"]:
        key = api.secret(c["kie"], True)
        c["balance"] = await api.balance(key)
        if c["balance"] <= 0:
            raise ValueError("เครดิต KIE หมด")
        offset = c.get("directionOffset", 0)
        c["ideas"] = await api.topics(key, dict(config, directionOffset=offset, history=c["tasks"]), [t["title"] for t in c["tasks"]], 6)
        c["directionOffset"] = offset + len(c["ideas"])
    # Recount after awaiting AI because another post could have finished.
    append_ideas(c)


def manual_render(task):
    return task["state"] == "queued" and task.get("preview") in ("pending", "working", "waiting")


def flow_blocked(c):
    # A manual render keeps ownership of its task when Flow starts.
    allowed = {t["id"] for t in c["tasks"] if manual_render(t) and not t.get("stopRequested")}
    return any(channel == c["id"] and key not in allowed for channel, key in workers)


async def pause_clip(c, task):
    worker = workers.get((c["id"], task["id"]))
    auto = task["state"] == "making"
    if not worker or (not auto and not manual_render(task)):
        raise ValueError("คลิปนี้ไม่ได้กำลังสร้าง")
    # Stop-and-edit must also keep Flow from immediately restarting this clip.
    c.update(active=False)
    note = task.get("note" if auto else "previewNote", "")
    task["pausedAt"] = note
    # Let already submitted voice jobs and native render threads finish safely.
    if "สร้างเสียงพากย์" in note or "เรนเดอร์" in note:
        task["stopRequested"] = True
    else:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        task.update(state="queued", preview="paused", previewNote="หยุดสร้างแล้ว", note="หยุดสร้างแล้ว")
    save(c)


def production_checkpoint(c, task):
    if task.pop("stopRequested", False):
        task.update(state="queued", preview="paused", previewNote="หยุดสร้างแล้ว", note="หยุดสร้างแล้ว")
        save(c)
        raise asyncio.CancelledError()
    save(c)


def clear_preview(t):
    if t.get("file"):
        t["previousPath"] = t["file"]
    if t["state"] == "ready":
        t.update(state="queued", note="")
        for field in ("file", "caption", "script"):
            t.pop(field, None)
    for field in ("preview", "previewPath", "previewNote", "previewSpent", "pausedAt", "stopRequested"):
        t.pop(field, None)


async def preview(c, task):
    # Use the same content fingerprint as production, without touching publish state.
    token = chat_agent.scheduled.set(True)
    draft = dict(task, note="ตรวจเครดิตเสียงพากย์", _source=task)
    def checkpoint():
        task.update(preview="working", previewNote=draft["note"])
        production_checkpoint(c, task)
    try:
        key = api.secret(c["kie"], True)
        while True:
            try:
                async with render_lock:
                    checkpoint()
                    c["balance"] = await asyncio.wait_for(api.balance(key), 30)
                    if c["balance"] <= 0:
                        raise ValueError("เครดิต KIE หมด")
                    path = await api.render(key, task_config(c, task), draft, ROOT / c["id"], checkpoint)
                    production_checkpoint(c, task)
                    if not Path(path).is_file():
                        raise FileNotFoundError()
                    task.update(state="ready", file=str(path), caption=draft.get("caption", ""),
                                spent=draft.get("spent", ""), preview="done", previewPath=str(path),
                                previewNote="มีคลิปแล้ว · รอโพสต์", note="มีคลิปแล้ว · รอโพสต์")
                    return
            except chat_agent.WaitingForChat:
                task.update(preview="waiting", previewNote=draft["note"] + " · รอผลจากแชต")
                save(c)
                await asyncio.sleep(10)
    except asyncio.CancelledError:
        task.update(preview="paused", previewNote="หยุดสร้างคลิปแล้ว")
        raise
    except Exception as exc:
        task.pop("stopRequested", None)
        chat_agent.report("preview", exc)
        task.update(preview="paused", previewNote=error(exc) if isinstance(exc, ValueError)
                    else "สร้างคลิปไม่สำเร็จในขั้น" + draft["note"])
        if c["active"]:
            c.update(active=False, warning=task["previewNote"])
    finally:
        chat_agent.scheduled.reset(token)
        save(c)


def start_preview(c, task):
    key = (c["id"], task["id"])
    if c["active"] or task["state"] != "queued" or task.get("editor") or key in workers:
        raise ValueError("เลือกงานที่รอผลิตและสรุปเรื่องแล้ว")
    task.pop("stopRequested", None)
    task.pop("pausedAt", None)
    task.update(preview="pending", previewNote="เข้าคิวสร้างแล้ว")
    job = asyncio.create_task(preview(c, task))
    workers[key] = job
    job.add_done_callback(lambda _: workers.pop(key, None))


async def perform(c, action, task, manual=False):
    token = chat_agent.scheduled.set(True)
    owner = task if task is not None else c
    try:
        if action != "poll" and not c["active"] and not (manual and action == "publish"):
            return
        if action == "produce":
            await produce(c, task)
        elif action == "refill":
            await refill(c)
        elif action == "publish":
            task["caption"] = post_text(task)
            task["sentAt"] = time.time()
            task["state"] = "sending"
            save(c)
            if c["config"].get("method") == "chrome":
                response = await api.facebook_publish(ROOT / c["id"], c["config"], task)
            else:
                response = await api.publish(api.secret(c["social"], True), c["config"], task)
            results(task, response)
        else:
            response = await api.status(api.secret(c["social"], True), task["request"])
            results(task, response)
        if action in ("publish", "poll") and task["state"] == "posted" and c["active"]:
            launch(c, "refill")
        owner.pop("resumeAt", None)
        owner.pop("attempts", None)
        if task and task["state"] in ("unknown", "failed", "partial"):
            c["warning"] = "ตรวจสอบผลการส่งใน Report"
            if task["state"] == "unknown":
                c["active"] = False
    except chat_agent.WaitingForChat:
        owner["resumeAt"] = time.time() + 30
        if task:
            task.update(state="queued", note="กำลังเตรียมเนื้อหา")
    except Exception as e:
        if task and task.get("stopRequested"):
            production_checkpoint(c, task)
        requires_user = error(e) in ("เครดิต KIE ไม่เพียงพอ", "ตรวจสอบการเข้าสู่ระบบหรือยืนยันตัวตน")
        if not requires_user:
            chat_agent.report(action, e)
        safe = action == "refill" or (action == "produce" and
                (task["state"] == "queued" or task.get("note", "").startswith(("Codex", "กำลังเรนเดอร์"))))
        if safe and not requires_user:
            owner["attempts"] = min(6, owner.get("attempts", 0) + 1)
            owner["resumeAt"] = time.time() + min(600, 15 * 2 ** owner["attempts"])
            if task:
                task.update(state="queued", note="กำลังเตรียมคลิปต่อ")
            return
        if action == "poll" and time.time() - task.get("retry_started", task["at"]) < 3600:
            task["note"] = "รอตรวจผลอีกครั้ง"
        else:
            c.update(active=False, warning=error(e))
            if action in ("publish", "poll"):
                task.update(state="unknown", note="ตรวจปลายทางก่อนส่งซ้ำ")
            elif action == "produce":
                task.update(state="queued", note=c["warning"])
    finally:
        chat_agent.scheduled.reset(token)
        save(c)


def launch(c, action, task=None):
    if (task if task is not None else c).get("resumeAt", 0) > time.time():
        return
    key = (c["id"], task["id"] if task else action)
    if key not in workers:
        job = asyncio.create_task(perform(c, action, task))
        workers[key] = job
        job.add_done_callback(lambda _: workers.pop(key, None))


def tick(c, now):
    publishing = any(t["state"] == "sending" for t in c["tasks"])
    for t in c["tasks"]:
        state = t["state"]
        if state == "pending" and now >= t.get("poll", 0):
            t["poll"] = now + 45
            if now - t.get("retry_started", t["at"]) > 86400:
                t.update(state="unknown", note="ปลายทางไม่ยืนยันภายใน 24 ชั่วโมง")
                c.update(active=False, warning=t["note"])
                save(c)
            else:
                launch(c, "poll", t)
        if not c["active"] or state not in ("queued", "making", "ready"):
            continue
        if manual_render(t):
            continue
        if state != "making" and now > t["at"] + (300 if state == "ready" else 0):
            t.update(state="missed", note="เลยเวลาโพสต์แล้ว")
            save(c)
            continue
        if state == "ready" and now >= t["at"] and not publishing:
            launch(c, "publish", t)
            publishing = True
        elif state == "queued" and now >= t["at"] - LEAD:
            launch(c, "produce", t)
    # Recover short queues after startup, missed slots or an interrupted refill.
    if c["active"] and missing_tasks(c):
        launch(c, "refill")


def request_story(task, mode):
    task["editor"] = {"job": uid(), "mode": mode}


STORY_DESK = chat_agent.APP / "build" / "story-desk"


def sync_stories():
    try:
        story_queue(STORY_DESK)
    except Exception as exc:
        chat_agent.report("storyQueue", exc)


def story_queue(folder):
    """Export only editorial data. Job IDs expire on cancellation or replanning."""
    pending = []
    for c in channels.values():
        if c["active"]:
            continue
        history = None
        for t in c["tasks"]:
            edit = t.get("editor")
            if edit and edit["mode"] == "resize":
                continue
            if (t["state"] not in ("queued", "ready") and not t.get("stopRequested")) or not edit or edit.get("proposal"):
                continue
            job = edit["job"]
            if len(job) != 32 or any(ch not in "0123456789abcdef" for ch in job):
                continue
            if edit["mode"] == "discuss":
                edit["seen"] = (folder / (job + ".seen")).is_file()
            reply = folder / (job + ".json")
            if reply.is_file() and reply.stat().st_size <= 16000:
                try:
                    data = json.loads(reply.read_text(encoding="utf-8-sig"))
                except (ValueError, OSError):
                    data = None
                if (isinstance(data, dict) and all(isinstance(data.get(k), str) and
                        0 < len(data[k].strip()) <= size for k, size in (("title", 120), ("story", 1200)))):
                    result = {k: data[k].strip() for k in ("title", "story")}
                    if edit["mode"] == "discuss" and isinstance(data.get("changes"), str) and data["changes"].strip():
                        result["changes"] = data["changes"].strip()[:2000]
                    if edit["mode"] == "draft":
                        history = history or api.EpisodeHistory(c["tasks"])
                        if history.repeated(result["title"], result["story"]):
                            reply.unlink(missing_ok=True)
                            edit["retryAt"] = 0
                            continue
                        history.remember(result["title"], result["story"])
                        t.update(result)
                        t["postText"] = post_text({**result,"caption":data.get("caption"),"direction":t.get("direction")})
                        t.pop("editor")
                    else:
                        edit["proposal"] = result
                    save(c)
                    reply.unlink(missing_ok=True)
                    continue
            pending.append(dict(job=job, mode=edit["mode"], step=edit.get("step", "เรื่อง"), task=t["id"], channelId=c["id"], channel=c["config"]["name"],
                                narration=task_config(c, t).get("narration", ""), tone=task_config(c, t).get("tone", ""),
                                direction=t.get("direction") or task_config(c, t).get("theme", ""),
                                idea=chat_agent.idea_brief(task_config(c, t)), angle=t.get("angle", ""),
                                title=t["title"], story=t["story"], seconds=t["seconds"]))
    inbox = folder / "inbox.json"
    if not pending and not inbox.exists():
        return
    folder.mkdir(parents=True, exist_ok=True)
    data = json.dumps(pending, ensure_ascii=False, indent=2)
    if not inbox.exists() or inbox.read_text(encoding="utf8") != data:
        tmp = inbox.with_suffix(".tmp")
        tmp.write_text(data, encoding="utf8")
        tmp.replace(inbox)


draft_jobs = {}


async def draft_stories(c, batch):
    try:
        history = api.EpisodeHistory(c["tasks"])
        rows = [dict(job=t["editor"]["job"], title=t["title"] if t["editor"]["mode"] == "resize" else "",
                     angle=t.get("angle", ""),
                     direction=t.get("direction") or task_config(c, t).get("theme", ""),
                     idea=chat_agent.idea_brief(task_config(c, t)),
                     narration=task_config(c, t).get("narration", ""),
                     tone=task_config(c, t).get("tone", ""),
                     seconds=t["seconds"],
                     resize=t["editor"]["mode"] == "resize",
                     originalSeconds=t["editor"].get("originalSeconds"),
                     originalStory=t["editor"].get("originalStory"),
                     originalScript=t["editor"].get("originalScript"),
                     story=t["story"] if t["editor"]["mode"] == "resize" else "") for t in batch]
        answer = await chat_agent.ask_json(
            'เขียนเรื่องย่อไทยไม่เกิน 1200 ตัวอักษรต่อคลิป ให้เห็นเหตุเปิด สิ่งที่ทำ ข้อมูลใหม่กลางเรื่องที่มีผลต่อคำตอบ และตอนจบที่รับกับตอนเปิด '
            + chat_agent.story_guide("\n".join(row["direction"] for row in rows)) +
            chat_agent.EPISODE_RULES +
            'ยึดโจทย์ idea กับวิธีเล่า narration ของแต่ละงาน ใช้ tone ของงานนั้นกำหนดคำพูด จังหวะ มุก และแคปชัน สรุปให้เห็นคำตอบจริง เว้นแต่โจทย์ให้คนดูตอบเอง ไม่ต้องเขียนบทเต็ม '
            'สำหรับรายการ resize=true ให้ปรับเรื่องเดิมตาม originalStory และ originalScript รักษาหัวข้อ ตัวละคร เหตุการณ์หลัก คำตอบและมุก '
            'ห้ามเปลี่ยนเรื่องใหม่ ให้ย่อหรือขยายตาม seconds และวิธีเล่า narration ใช้ชื่อเดิม '
            'เพิ่มช่อง script เฉพาะรายการ resize เป็นบทพากย์เต็มที่อ่านต่อเนื่องเข้าใจทันที ไม่มีคำกำกับภาพ '
            'ความยาวประมาณ (seconds-6)*11 ตัวอักษรรวมเว้นวรรค เผื่อการ์ดจบ 6 วินาที ไม่ใส่คำชวนติดตามท้าย '
            'แต่ละเรื่องแตกต่างกัน ห้ามแต่งแหล่งข้อมูล ตอบ {"stories":[{"job":"รหัสเดิม","title":"ชื่อ","story":"เรื่องย่อ","script":"บทพากย์สำหรับ resize เท่านั้น","caption":"แคปชันไทยชวนคุยพร้อมแฮชแท็กเฉพาะเรื่อง 3 คำ"}]}',
            json.dumps(dict(tasks=rows, recentEpisodes=history.brief()), ensure_ascii=False))
        results = {r["job"]: r for r in answer["stories"]}
        if c.get("deletedAt"):
            return
        for task, row in zip(batch, rows):
            if c["active"] or task["state"] != "queued" or task.get("editor", {}).get("job") != row["job"]:
                continue
            item = results.get(row["job"], {})
            resizing = row["resize"]
            if resizing and not (isinstance(item.get("script"), str) and 10 <= len(item["script"].strip()) <= 6000):
                continue
            if all(isinstance(item.get(k), str) and item[k].strip() for k in ("title","story")):
                if not resizing:
                    title, story = item["title"].strip()[:120], item["story"].strip()[:1200]
                    if history.repeated(title, story):
                        task["editor"]["retryAt"] = time.time() + 15
                        continue
                    history.remember(title, story)
                publish_after = task["editor"].get("postAfterResize", False)
                task.update(title=row["title"] if resizing else item["title"].strip()[:120], story=item["story"].strip()[:1200])
                if resizing:
                    task["adaptedScript"] = dict(title=task["title"], story=task["story"], seconds=task["seconds"], text=item["script"].strip())
                else:
                    task["postText"] = post_text({**item,"direction":task.get("direction")})
                task.pop("editor")
                c["revision"] = c.get("revision", 0) + 1
                if resizing and publish_after:
                    task.update(preview="pending", postAfterRender=True, previewNote="สร้างแล้วโพสต์ทันที")
                    work_key = (c["id"],task["id"])
                    work = asyncio.create_task(create_and_post(c, task))
                    workers[work_key] = work
                    work.add_done_callback(lambda _, key=work_key: workers.pop(key, None))
        save(c)
        sync_stories()
    except Exception as exc:
        chat_agent.report("draftStories", exc)
    finally:
        draft_jobs.pop(c["id"], None)


def schedule_drafts(c):
    if c["active"] or c["id"] in draft_jobs:
        return
    batch = [t for t in c["tasks"] if t["state"] == "queued" and
             t.get("editor", {}).get("mode") in ("draft", "resize") and t["editor"].get("retryAt", 0) <= time.time()][:7]
    if batch:
        for task in batch:
            task["editor"]["retryAt"] = time.time() + 120
        draft_jobs[c["id"]] = asyncio.create_task(draft_stories(c, batch))


async def scheduler():
    while True:
        for c in list(channels.values()):
            try:
                tick(c, time.time())
                schedule_drafts(c)
            except Exception:
                logging.exception("scheduler %s", c["id"])
        sync_stories()
        await asyncio.sleep(5)
