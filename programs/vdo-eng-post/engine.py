import asyncio
import copy
import json
import logging
import os
import random
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import providers as api
import chat_agent
import studio_steps
import motion_presets
import voice_jobs
import native_publishing
import render_recovery



def data_root():
    """Customer data. launch.py and launch_guard.py find the same folder without importing this file."""
    if os.getenv("VDO_ENG_DATA_DIR"):
        return Path(os.environ["VDO_ENG_DATA_DIR"])
    if sys.platform == "darwin":
        import mac_env
        return mac_env.DATA_ROOT
    return Path(os.getenv("LOCALAPPDATA", Path.home())) / "TripleSchool" / "VdoEngPost"


ROOT = data_root()
GUIDE_SOURCE = None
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


def clean_draft(value):
    """API credentials belong only in the encrypted top-level channel fields."""
    if isinstance(value, dict):
        return {k: clean_draft(v) for k, v in value.items() if k.lower() not in {"kie", "social"}}
    if isinstance(value, list):
        return [clean_draft(v) for v in value]
    return value


def load():
    for path in ROOT.glob("*/state.json"):
        c = json.loads(path.read_text("utf8"))
        if c.get("draftStep"):
            clean = clean_draft(c["config"])
            if clean != c["config"]:
                c["config"] = clean
                save(c)
        if c.get("deletedAt"):
            trash[c["id"]] = c
            continue
        channels[c["id"]] = c
        for task in c["tasks"] + ([c["pilot"]] if c.get("pilot") else []):
            task.pop("deliveryClaimedAt", None)
            editor = task.get("editor", {})
            if editor.get("mode") == "resize":
                editor.pop("retryAt", None)
            # A one-off publish request must never be replayed after a restart.
            immediate = editor.pop("postAfterResize", False)
            if task.pop("postAfterRender", False) or immediate:
                c.update(active=False, warning="หยุดคำสั่งโพสต์ทันทีเมื่อปิดโปรแกรม ตรวจคลิปแล้วกดโพสต์ใหม่")
            if task["state"] == "reserve" and editor and editor.get("mode") != "draft":
                task["state"] = task.pop("heldState", "queued")
                c.update(active=False, warning="มีงานสำรองที่ค้างแก้ไข กรุณาตรวจเรื่องก่อนรันอีกครั้ง")
            if task["state"] in OPEN_STATES | {"reserve"} and not same_destination(c.get("config", {}), task.get("config")):
                if task["state"] == "reserve":
                    # The user must be able to see and cancel an unverified old task.
                    task["state"] = task.pop("heldState", "queued")
                if task["state"] in ("queued", "ready", "making"):
                    task["note"] = "ยืนยันเพจเดิมไม่ได้ · กรุณาลบ Task นี้ก่อนวางแผนใหม่"
                c.update(active=False, warning=DESTINATION_WARNING)
            stop_requested = task.pop("stopRequested", None)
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
            # Resume interrupted previews from their saved receipts. Never replay a post or user stop.
            legacy_voice = task.pop("voiceRetry", None)
            if (task is c.get("pilot") and task["state"] == "queued" and not stop_requested
                    and not task.get("renderRepair")
                    and ((legacy_voice and task.get("preview") == "paused" and task.get("previewError"))
                         or (task.get("preview") == "working" and "สร้างเสียงพากย์" in task.get("previewNote", "")))):
                task.pop("previewError", None)
                task.pop("pausedAt", None)
                task.update(preview="waiting", repairContinuation=True,
                            previewNote="สร้างเสียงพากย์ · กำลังตรวจงาน KIE เดิม")
            # Older builds sent failed audio retrieval to chat. Resume the saved job IDs instead.
            repair = task.get("renderRepair") or {}
            if (task.get("state") == "queued" and task.get("repairContinuation")
                    and task.get("preview") in ("working", "waiting", "pending")
                    and "สร้างเสียงพากย์" in repair.get("stage", "")
                    and repair.get("error", "").startswith(("รับเสียง ", "KIE แจ้งว่างานเสียง "))):
                task.pop("renderRepair", None)
                task.pop("renderRecovery", None)
                task.update(preview="waiting", previewNote="สร้างเสียงพากย์ · กำลังตรวจงาน KIE เดิม")
                task.pop("awaitingRepair", None)
            elif task.get("preview") in ("working", "waiting", "pending"):
                if task.get("repairContinuation"):
                    if "สร้างเสียงพากย์" not in task.get("previewNote", ""):
                        task.update(preview="waiting", previewNote="กำลังรับงานแก้จากแชทและทำต่อจากขั้นเดิม")
                else:
                    task.update(preview="paused", previewNote="หยุดสร้างเมื่อปิดโปรแกรม")
            if task["state"] == "making":
                task["state"] = "queued"
            if task.get("nativePublishing"):
                native_publishing.recover(path.parent, task.get("config") or c.get("config", {}), task)
                if any(native_publishing.row_state(r) == "unknown" for r in task.get("results", {}).values()):
                    flag_post_issue(task)
                continue
            if task["state"] in ("sending", "unknown"):
                proof = api.saved_facebook_post(path.parent, c.get("config", {}), task)
                if proof:
                    results(task, proof)
                    continue
            if task["state"] == "sending":
                task["state"] = "unknown"
                task["note"] = "ปิดเครื่องระหว่างส่ง ตรวจปลายทางก่อนโพสต์ซ้ำ"
                c.update(active=False, warning=task["note"])
                flag_post_issue(task)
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
        if not same_destination(c["config"], task.get("config")):
            task.update(preview="paused", previewNote=DESTINATION_WARNING)
            c.update(active=False, warning=DESTINATION_WARNING)
            return
        await preview(c, task)
        if task["state"] == "ready" and not task.get("stopRequested") and not task.get("editor"):
            await perform(c, "publish", task, manual=True)
    finally:
        task.pop("postAfterRender", None)
        save(c)


def episode_seconds(config, *, draw=None):
    """Draw every whole-second target once in random order, then start a fresh cycle."""
    low, high = config["low"], config["high"]
    if type(low) is not int or type(high) is not int or not 15 <= low <= high <= 180:
        raise ValueError("กำหนดความยาวสั้นสุดและยาวสุด 15–180 วินาทีให้ถูกต้อง")
    draw = {} if draw is None else draw
    remaining = draw.get("remaining")
    valid = (draw.get("bounds") == [low, high] and isinstance(remaining, list)
             and all(type(value) is int and low <= value <= high for value in remaining)
             and len(remaining) == len(set(remaining)))
    choices = list(remaining) if valid else []
    if not choices:
        choices = list(range(low, high + 1))
        random.shuffle(choices)
        if len(choices) > 1 and choices[-1] == draw.get("last"):
            choices[0], choices[-1] = choices[-1], choices[0]
    seconds = choices.pop()
    draw.update(bounds=[low, high], remaining=choices, last=seconds)
    return seconds


def map_story(item):
    return {k: item[k] for k in ("title", "story", "opening", "turn", "question", "pins", "evidence") if k in item}


def new_episode(config, item, *, draw=None):
    return dict(id=uid(), seconds=episode_seconds(config, draw=draw),
                title=item["title"], story=item["story"], postText=post_text(item), direction=item.get("direction", ""),
                angle=item.get("angle", ""), state="queued", results={},
                **({"mapStory": map_story(item)} if item.get("evidence") else {}),
                config=copy.deepcopy(config),
                platforms=list(config["platforms"]), profile=config["profile"], accounts=copy.deepcopy(config.get("accounts")))


def new_tasks(config, topics, start):
    available = slots(config, start)
    draw = {}
    return [dict(new_episode(config, item, draw=draw), at=at) for at, item in zip(available, topics)]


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


def safe_retry(c, t):
    if t.get("state") not in ("unknown","failed") or t.get("publishStage")!="identity":
        return False
    legacy = t.get("state")=="unknown" and t.get("note","").startswith("สลับเพจไม่สำเร็จ ตรวจสิทธิ์บัญชี")
    return bool((t.get("notSubmitted") or legacy) and c["config"].get("method")=="chrome"
        and not any(t.get(k) for k in ("results","request","postId","facebookPostId","editor","url"))
        and same_destination(c["config"],t.get("config"))
        and not (ROOT/c["id"]/"receipts"/(t["id"]+".json")).exists()
        and Path(t.get("file") or "").resolve().is_relative_to((ROOT/c["id"]).resolve())
        and Path(t.get("file") or "").is_file())


def clip_version(task):
    """A finished render may be replaced in place without changing the task."""
    if task.get("file"):
        try:
            stat = Path(task["file"]).stat()
            return f"{stat.st_mtime_ns:x}-{stat.st_size:x}"
        except (OSError, ValueError, TypeError):
            pass
    return ""


def public(c):
    out = {k: v for k, v in c.items() if k not in ("kie", "social", "ideas", "pilot", "pilotVideos")}
    if pilot := c.get("pilot"):
        out["pilot"] = {k: pilot[k] for k in ("id", "index", "deck", "title", "story", "seconds", "state",
                         "preview", "previewNote", "pausedAt", "previewError", "renderRecovery", "stopRequested", "pilotNotes", "angle", "ideaVersion") if k in pilot}
        if pilot.get("file"):
            out["pilot"]["clipVersion"] = clip_version(pilot)
    out["tasks"] = [{**{k: v for k, v in t.items() if k not in ("file", "script", "previewPath", "previousPath", "renderRepair")},
                     **({"clipVersion": clip_version(t)} if t.get("file") else {}),
                     "postText": post_text(t),
                     "hasClip": bool(t.get("file")), "safeRetry":safe_retry(c,t),
                     "hasMotionSample": has_motion_sample(c, t),
                     "hasPrevious": bool(t.get("previousPath")),
                     "retryable": (any(native_publishing.retryable(r) for r in t.get("results", {}).values())
                         if t.get("nativePublishing") else t["state"] in ("failed", "partial") and bool(t.get("request"))
                         and any(not r["ok"] and not r.get("draft") for r in t.get("results", {}).values()))}
                    for t in c["tasks"] if t["state"] not in ("cancelled", "reserve")]
    out["reserveCount"] = sum(t["state"] == "reserve" for t in c["tasks"])
    try:
        ref = motion_presets.channel_profile(ROOT / c["id"])
        if ref:
            out["mapGuide"] = {k: ref[k] for k in ("name", "focus", "theme", "previous") if k in ref}
    except ValueError:
        out["mapGuideError"] = True
    out["hasKey"] = bool(c.get("kie"))
    out["hasSocial"] = bool(c.get("social"))
    out["creditLow"] = c.get("balance") is not None and c["balance"] < c.get("creditFloor", 0)
    return out


def error(e):
    if isinstance(e, ValueError) and str(e).startswith(("Codex ยังไม่พร้อมใช้งาน", "ไม่พบ Codex CLI", "ส่งงานเข้า Codex ไม่สำเร็จ")):
        return str(e)[:180]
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
    if task["state"] == "posted":
        task.pop("recovery", None)
        task.pop("note", None)
        if proof := response.get("facebookReceipt"):
            task.update(facebookPostId=proof["postId"], resultAt=proof["resultAt"])


def flag_post_issue(task, exc=None):
    if not task.get("id") or task.get("recovery") or task["state"] not in ("unknown", "failed", "partial"):
        return
    task["recovery"] = dict(id=uid(), status="waiting", attempts=0,
                            diagnostic=chat_agent.diagnostic(exc) if exc else None)


async def deliver_post_issue(c, task):
    issue = task["recovery"]
    # Mark before dispatch. Never replay an accepted message after a crash/timeout.
    issue.update(status="dispatching", attempts=issue["attempts"]+1)
    save(c)
    try:
        await chat_agent.queue_publish_issue(c["id"], task)
        issue["status"] = "sent"
    except (OSError, ValueError) as exc:
        issue.update(status="waiting" if issue["attempts"] < 3 else "unavailable",
                     retryAt=time.time()+60*issue["attempts"])
        chat_agent.report("publishChat", exc)
    except Exception as exc:
        issue["status"] = "unavailable"
        chat_agent.report("publishChat", exc)
    finally:
        if not c.get("deletedAt"):
            save(c)


recovery_jobs = set()


def schedule_post_issue(c, t, now):
    issue = t.get("recovery")
    if not issue or issue["status"]!="waiting" or issue.get("retryAt", 0)>now:
        return
    if t["state"] not in ("unknown", "failed", "partial") or issue["id"] in recovery_jobs:
        return
    recovery_jobs.add(issue["id"])
    job = asyncio.create_task(deliver_post_issue(c,t))
    job.add_done_callback(lambda _: recovery_jobs.discard(issue["id"]))


def story_config(c, cfg):
    return motion_presets.with_reference(ROOT / c["id"], cfg)


def task_config(c, task):
    snapshot = task.get("config") or {}
    # Old snapshots predate the tone field. Never inject a later channel tone into an existing clip.
    defaults = {"tone": "", "channelIdea": ""} if snapshot else {}
    return {**c["config"], **defaults, **snapshot, **task.get("settings", {})}


def render_progress(c, task):
    """Reuse only work belonging to the same production fingerprint."""
    if not task.get("id") or not c.get("config"):
        return False
    run = studio_steps.run_folder(ROOT / c["id"], task_config(c, task), task, production=True)
    return (run / "clip.mp4").is_file() or voice_jobs.has_progress(run)


async def produce(c, task):
    async with render_lock:
        if not c["active"]:
            return
        if time.time() >= task["at"] and not task.get("repairContinuation"):
            task["state"] = "missed"
            return
        if task.get("renderRepair"):
            await resolve_render_repair(c, task)
        key = api.secret(c["kie"], True)
        resume = render_progress(c, task)
        if not resume:
            c["balance"] = await api.balance(key)
            if not c["active"]:
                return
            if c["balance"] < api.estimate(task["seconds"]):
                raise ValueError("เครดิต KIE ต่ำกว่าประมาณการ เติมเครดิตแล้วกด Run อีกครั้ง")
        import operations
        await operations.check_story(c,task)
        if not c["active"]:
            return
        task.pop("pausedAt", None)
        task.pop("preview", None)
        task["state"] = "making"
        task.pop("voiceRetry", None)
        task.pop("previewError", None)
        save(c)
        rendered = await api.render(key, task_config(c, task), task, ROOT / c["id"], lambda: production_checkpoint(c, task))
        production_checkpoint(c, task)
        task["file"] = rendered
        task["state"] = "ready"
        task["note"] = "สร้างคลิปเสร็จแล้ว · รอเวลาโพสต์"
        clear_render_repair(task)
        if resume:
            return
        try:
            c["balance"] = await api.balance(key)
        except Exception:
            logging.warning("Could not refresh KIE balance for %s", c["id"])


OPEN_STATES = {"queued", "making", "ready", "sending", "pending"}
DESTINATION_WARNING = "มีงานที่ไม่พบรหัสเพจเดิมหรือรหัสเพจไม่ตรงกัน กรุณาตรวจและลบ Task ดังกล่าวก่อนวางแผนใหม่ คลิปเดิมยังอยู่ในคลัง"


def same_destination(settings, original):
    """Use the immutable page ID, not a display name that Facebook may change."""
    original = original or {}
    if settings.get("method") != "chrome":
        return original.get("method") != "chrome"
    if native_publishing.enabled(settings) or native_publishing.enabled(original):
        return native_publishing.same_destination(settings, original)
    page = settings.get("facebook_page")
    return bool(page) and original.get("method") == "chrome" and original.get("facebook_page") == page


def blocked_social_accounts(exclude=None):
    """An uncertain commit blocks more uploads on that account across content channels."""
    blocked = set()
    for channel in channels.values():
        for task in channel["tasks"]:
            if task is exclude:
                continue
            for platform, row in task.get("results", {}).items():
                if platform in native_publishing.SOCIAL and native_publishing.row_state(row) == "unknown":
                    blocked.add(native_publishing.account_key(task.get("config", {}), platform))
    return blocked


def check_queue_destination(c, settings):
    for task in c["tasks"]:
        unresolved = task.get("nativePublishing") and any(
            native_publishing.row_state(row) == "unknown" for row in task.get("results", {}).values())
        if (task["state"] in OPEN_STATES | {"reserve"} or unresolved) and not same_destination(
                settings, task.get("config")):
            raise ValueError(DESTINATION_WARNING)


def queue_size(config):
    return len(config["days"]) * len(config["times"])


def missing_tasks(c):
    return max(0, queue_size(c["config"]) - sum(t["state"] in OPEN_STATES for t in c["tasks"]))


def available_times(c, start, required=0):
    occupied = {t["at"] for t in c["tasks"] if t["state"] not in ("cancelled", "reserve") and t["at"] >= start}
    return (at for at in slots(c["config"], start, 14 + 7 * (len(occupied) + required)) if at not in occupied)


def needs_new_time(task, now):
    if task["state"] == "ready" or task.get("fixedTime"):
        return task["at"] <= now
    return task["at"] < now + LEAD


def align_queue(c, now, *, reschedule=False):
    """Move only unsent work. Preserve explicit overrides and clips already in production."""
    cfg = c["config"]
    waiting = sorted((t for t in c["tasks"] if t["state"] in ("queued", "ready")), key=lambda t:t["at"])
    movable = []
    for t in waiting:
        if (manual_render(t) or t.get("postAfterRender") or t.get("stopRequested")
                or not same_destination(cfg, t.get("config"))):
            continue
        if t.get("fixedTime") and not needs_new_time(t, now):
            continue
        if t["state"] == "ready" and not reschedule and now < t["at"] < now + LEAD:
            continue
        movable.append(t)
    capacity = max(0, queue_size(cfg) - sum(t["state"] in OPEN_STATES for t in c["tasks"]) + len(movable))
    movable_ids = {t["id"] for t in movable}
    fixed = [t for t in c["tasks"] if t["id"] not in movable_ids]
    remaining = available_times(dict(c, tasks=fixed), now + LEAD, required=len(movable))
    # A finished clip can reuse a near slot. Only unrendered work requires two hours.
    occupied = {t["at"] for t in fixed if t["state"] not in ("cancelled","reserve")}
    near = [at for at in slots(cfg, int(now) + 1, 2)
            if at < now + LEAD and at not in occupied] if reschedule else []
    # Keep open discussions visible, then use ready clips for imminent slots.
    selected = {t["id"] for t in movable if t.get("editor") and t["editor"].get("mode") != "draft"}
    ready = [t for t in movable if t["state"] == "ready"]
    for t in ready[:len(near)] + movable:
        if len(selected) >= capacity:
            break
        selected.add(t["id"])
    close = iter(near)
    assignments = {}
    for t in movable:
        if t["id"] in selected:
            at = next(close, None) if t["state"] == "ready" else None
            assignments[t["id"]] = at if at is not None else next(remaining)
    for t in movable:
        if t["id"] not in selected and t["at"] < now + LEAD:
            assignments[t["id"]] = next(remaining)
    for t in movable:
        t.pop("deliveryClaimedAt", None)
        if t.pop("fixedTime", False):
            c["warning"] = "เลยเวลาเฉพาะ Task ขณะพักช่อง ระบบเลื่อนเข้าตารางใหม่แล้ว"
        if t["id"] in assignments:
            t["at"] = assignments[t["id"]]
        if t["id"] not in selected:
            t["heldState"], t["state"] = t["state"], "reserve"
    c["tasks"].sort(key=lambda t:t["at"])


def change_schedule(c, checked, now):
    """Commit via save() first, keeping task objects held by in-flight story writers."""
    staged = dict(c, config=dict(c["config"], days=checked["days"], times=checked["times"]),
                  tasks=[dict(task) for task in c["tasks"]], ideas=list(c.get("ideas", [])),
                  durationDraw=copy.deepcopy(c.get("durationDraw", {})),
                  rolling=True, revision=c["revision"] + 1)
    # Reconsider reserved clips together with visible tasks, before assigning near slots.
    for task in staged["tasks"]:
        if task["state"] == "reserve":
            task["state"] = task.pop("heldState")
    align_queue(staged, now, reschedule=True)
    fill_queue(staged, now)
    save(staged)
    previous = {task["id"]: task for task in c["tasks"]}
    for i, task in enumerate(staged["tasks"]):
        if task["id"] in previous:
            existing = previous[task["id"]]
            existing.clear()
            existing.update(task)
            staged["tasks"][i] = existing
    c["tasks"][:] = staged.pop("tasks")
    c.update(staged)


def fill_queue(c, now, *, drafts=True):
    """Fill holes first, then extend the tail. A reserved episode keeps its render and ID."""
    count = missing_tasks(c)
    if not count:
        return []
    cfg = c["config"]
    times = available_times(c, now + LEAD)
    reserve = [t for t in c["tasks"] if t["state"] == "reserve"]
    for task in reserve[:count]:
        task.update(state=task.pop("heldState"), at=next(times))
        if task.get("editor") and task["editor"].get("mode") != "draft" and c["active"]:
            c.update(active=False, warning="มีงานสำรองที่ค้างแก้ไข กรุณาตรวจเรื่องก่อนรันอีกครั้ง")
    count = missing_tasks(c)
    ideas = c.setdefault("ideas", [])
    cursor = c.get("durationCursor", 0)
    draw = copy.deepcopy(c.get("durationDraw", {}))
    added = [dict(new_episode(cfg, item, draw=draw), at=next(times)) for item in ideas[:count]]
    for task, item in zip(added, ideas):
        if item.get("pilotNotes"):
            task["stepNotes"] = {"ข้อแก้ต้นแบบ": item["pilotNotes"]}
        if item.get("script"):
            task["adaptedScript"] = dict(title=task["title"], story=task["story"],
                                         seconds=task["seconds"], text=item["script"])
    del ideas[:len(added)]
    if drafts and len(added) < count:
        offset = c.get("directionOffset", 0)
        for direction, angle in api.episode_slots(dict(cfg, directionOffset=offset), count - len(added)):
            item = dict(title="กำลังคิดตอนใหม่ · " + (angle or direction.split(" · ")[0])[:90],
                        story="", direction=direction, angle=angle)
            task = dict(new_episode(cfg, item, draw=draw), at=next(times))
            request_story(task, "draft")
            added.append(task)
            offset += 1
        c["directionOffset"] = offset
    c["durationCursor"] = cursor + len(added)
    c["durationDraw"] = draw
    c["tasks"].extend(added)
    c["tasks"].sort(key=lambda t:t["at"])
    return added


def maintain_paused(c, now):
    if c["active"] or c.get("draftStep") or c.get("deletedAt") or not c.get("rolling"):
        return
    overdue = any(t["state"] in ("queued", "ready") and same_destination(c["config"], t.get("config"))
                  and not manual_render(t) and not t.get("postAfterRender")
                  and not t.get("stopRequested") and needs_new_time(t, now)
                  for t in c["tasks"])
    if overdue or missing_tasks(c):
        if overdue:
            align_queue(c, now)
        fill_queue(c, now)
        c["revision"] += 1
        save(c)


def append_ideas(c):
    if c["active"]:
        fill_queue(c, time.time(), drafts=False)


async def refill(c):
    if not c["active"] or not missing_tasks(c):
        return
    config = c["config"]
    if c.get("ideas") or any(t["state"] == "reserve" for t in c["tasks"]):
        append_ideas(c)
        return
    # Let a stop or shutdown in this tick cancel the refill before starting Codex.
    await asyncio.sleep(0)
    if not c["active"] or not missing_tasks(c):
        return
    offset = c.get("directionOffset", 0)
    idea_key = api.secret(c["kie"], True) if api.uses_reference(config) else None
    ideas = await api.topics(idea_key, dict(story_config(c, config), directionOffset=offset, history=c["tasks"]), [t["title"] for t in c["tasks"]], 6)
    if not c["active"] or c.get("directionOffset", 0) != offset:
        return
    c["ideas"] = ideas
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
    if not worker and task.get("repairContinuation"):
        c.update(active=False)
        for field in ("repairContinuation", "awaitingRepair", "renderRecovery", "stopRequested"):
            task.pop(field, None)
        task.update(state="queued", preview="paused", previewNote="หยุดสร้างแล้ว", note="หยุดสร้างแล้ว")
        save(c)
        return
    if not worker or (not auto and not manual_render(task)):
        raise ValueError("คลิปนี้ไม่ได้กำลังสร้าง")
    # Stop-and-edit must also keep Flow from immediately restarting this clip.
    c.update(active=False)
    task.pop("repairContinuation", None)
    task.pop("awaitingRepair", None)
    task.pop("previewError", None)
    task.pop("renderRecovery", None)
    note = task.get("note" if auto else "previewNote", "")
    task["pausedAt"] = note
    # Let already submitted voice jobs and native render threads finish safely.
    if not task.get("renderRepair") and ("สร้างเสียงพากย์" in note or "เรนเดอร์" in note):
        task["stopRequested"] = True
    else:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        task.update(state="queued", preview="paused", previewNote="หยุดสร้างแล้ว", note="หยุดสร้างแล้ว")
    save(c)


def production_checkpoint(c, task):
    if task.pop("stopRequested", False):
        task.update(state="queued", preview="paused", previewNote="หยุดสร้างแล้ว", note="หยุดสร้างแล้ว")
        task.pop("repairContinuation", None)
        task.pop("awaitingRepair", None)
        task.pop("renderRecovery", None)
        save(c)
        raise asyncio.CancelledError()
    save(c)


def pause_voice(c, task, issue):
    """Preserve completed audio after automatic recovery has been exhausted."""
    for key in ("renderRepair", "renderRecovery", "repairContinuation", "awaitingRepair", "voiceRetry",
                "postAfterRender", "resumeAt", "stopRequested"):
        task.pop(key, None)
    message = str(issue)
    task.update(state="queued", preview="paused", previewError=True, pausedAt="สร้างเสียงพากย์",
                previewNote=message, note=message)
    if c["active"]:
        c.update(active=False, warning=message)


def clear_preview(t):
    t.pop("voiceRetry", None)
    if t.get("file"):
        t["previousPath"] = t["file"]
    if t["state"] == "ready":
        t.update(state="queued", note="")
        for field in ("file", "caption", "script"):
            t.pop(field, None)
    for field in ("preview", "previewPath", "previewNote", "previewSpent", "pausedAt", "stopRequested", "reviewedRun",
                  "previewError", "renderRecovery", "renderRepair", "repairContinuation", "awaitingRepair"):
        t.pop(field, None)


def clear_render_repair(task):
    for name in ("renderRepair", "renderRecovery", "repairContinuation", "awaitingRepair", "previewError"):
        task.pop(name, None)


def waiting_for_repair(c, task):
    cfg = task_config(c, task)
    run = studio_steps.run_folder(ROOT / c["id"], cfg, task, production=True)
    stage = "render" if task.get("renderRepair") else "plan"
    summary = render_recovery.metadata(run, stage)
    note = "รอแชทแก้ไข แล้วทำต่อจากขั้นเดิมอัตโนมัติ"
    if summary and summary.get("delivery") not in ("sent", "queued"):
        note = "กำลังส่งงานเข้าแชทเพื่อแก้ไข · ระบบจะลองส่งต่อให้อัตโนมัติ"
    task.update(awaitingRepair=True, repairContinuation=True, preview="waiting", previewNote=note,
                renderRecovery=dict(status="waiting", stage=stage, phase=task.get("renderRepair", {}).get("stage", ""),
                                    attempts=(summary or {}).get("attempts", 0), note=note))
    task.pop("previewError", None)
    save(c)


async def resolve_render_repair(c, task, exc=None, stage_note=""):
    cfg = task_config(c, task)
    run = studio_steps.run_folder(ROOT / c["id"], cfg, task, production=True)
    if exc is not None:
        task["renderRepair"] = dict(error=error(exc), stage=stage_note, diagnostic=chat_agent.diagnostic(exc))
    repair = task["renderRepair"]
    task["repairContinuation"] = True
    task["awaitingRepair"] = True
    save(c)
    # A repair can change source/artifacts, but only the renderer can certify a finished video.
    schema = dict(type="object", required=["action"], additionalProperties=False,
                  properties=dict(action=dict(type="string", enum=["retry"])))
    extra = {}
    if (run / "map-reference.json").is_file():
        settings = story_config(c, cfg)
        if settings.get("_mapReference"):
            extra.update(original=motion_presets.reference_brief(settings), board=str(settings["_mapSheet"]),
                         mapRules="Preserve the opening and closing map. Match photos to verified pins. "
                                  "Use print or panorama angles over the map. Keep the saved voice and script.")
            cfg = dict(cfg, narration=settings["narration"], tone=settings["tone"])
    if studio_steps.directed(cfg) and ("แผนที่" in repair["stage"] or "แผนที่" in repair["error"]):
        extra["mapAssets"] = dict(
            file="map-assets.json", bounds="match plan.json director.map.bounds", image="satellite JPEG/PNG data URI",
            photos={"<pin id>": dict(image="real local JPEG/PNG data URI", credit="author", source="source URL")},
            hero="opening pin id", heading="place name", question="episode question",
            angles="For long stays, add distinct real views under photos[pin].angles as a list of image/credit/source objects.",
            cutaways="Optional sorted non-overlapping {pin, angle, start, end, layout, label} rows. "
                     "Use 0-based shots [start,end), angle 0 for the main photo or 1+ for angles. "
                     "Choose wide, detail, panorama, print or fact. Match the spoken topic and preserve the route.",
            zones="optional array of verified GeoJSON Polygon coordinates", zoneCredit="required with zones",
            output="Use ref_stage and the original run folder. Leave final encoding and clip.mp4 to the app.")
    result = await render_recovery.exchange(run, stage="render", context=dict(
        channelId=c["id"], taskId=task["id"], title=task["title"], story=task["story"],
        seconds=task["seconds"], step=repair["stage"], diagnostic=repair["diagnostic"],
        config=clean_draft(cfg), sourceFolder=str(api.HERE), runFolder=str(run), **extra),
        candidate=repair.get("candidate"), error=repair["error"],
        schema=schema, checkpoint=lambda: production_checkpoint(c, task))
    if result != {"action": "retry"}:
        repair.update(error="ตอบ action=retry หลังแก้และตรวจแล้วเท่านั้น", candidate=result)
        render_recovery.reject(run, stage="render", error=repair["error"], candidate=result)
        save(c)
        raise chat_agent.WaitingForChat()
    render_recovery.mark_consumed(run, "render")
    task.pop("renderRepair", None)
    task.pop("awaitingRepair", None)
    task.pop("previewError", None)
    task["renderRecovery"] = dict(status="fixing", stage="render", note="แชทแก้แล้ว กำลังทำต่อจากขั้นเดิม")
    save(c)


async def preview(c, task, preview_key=None):
    # Use the same content fingerprint as production, without touching publish state.
    token = chat_agent.scheduled.set(True)
    previous_phase = (task.get("renderRepair") or {}).get("stage") or task.get("previewNote", "")
    draft = dict(task, note=previous_phase if task.get("repairContinuation") and previous_phase
                 else "ตรวจเครดิตเสียงพากย์", _source=task)
    def checkpoint():
        task.update(preview="working", previewNote=draft["note"])
        task.pop("awaitingRepair", None)
        production_checkpoint(c, task)
    try:
        while True:
            try:
                async with render_lock:
                    if task.get("renderRepair"):
                        await resolve_render_repair(c, task)
                    checkpoint()
                    key = preview_key or api.secret(c["kie"], True)
                    if not render_progress(c, task):
                        c["balance"] = await asyncio.wait_for(api.balance(key), 30)
                        if c["balance"] <= 0:
                            raise ValueError("เครดิต KIE หมด")
                    import operations
                    await operations.check_story(c,task)
                    checkpoint()
                    draft["_renderStarted"] = True
                    path = await api.render(key, task_config(c, task), draft, ROOT / c["id"], checkpoint)
                    production_checkpoint(c, task)
                    if not Path(path).is_file():
                        raise FileNotFoundError()
                    ready_note = "เก็บต้นแบบในคลังแล้ว" if task is c.get("pilot") else "มีคลิปแล้ว · รอโพสต์"
                    task.update(state="ready", file=str(path), caption=draft.get("caption", ""),
                                spent=draft.get("spent", ""), preview="done", previewPath=str(path),
                                previewNote=ready_note, note=ready_note)
                    task.pop("resumeAt", None)
                    task.pop("attempts", None)
                    clear_render_repair(task)
                    return
            except chat_agent.WaitingForChat:
                waiting_for_repair(c, task)
                await asyncio.sleep(10)
            except voice_jobs.VoiceIssue:
                raise
            except Exception as exc:
                if not studio_steps.directed(task_config(c, task)) or not draft.get("_renderStarted"):
                    raise
                chat_agent.report("preview", exc)
                try:
                    await resolve_render_repair(c, task, exc, draft["note"])
                except chat_agent.WaitingForChat:
                    waiting_for_repair(c, task)
                    await asyncio.sleep(10)
    except voice_jobs.VoiceIssue as exc:
        pause_voice(c, task, exc)
    except asyncio.CancelledError:
        if task.get("repairContinuation"):
            task.update(preview="waiting", previewNote="รอแชทแก้ไขและทำต่อเมื่อเปิดโปรแกรม")
        else:
            task.update(preview="paused", previewNote="หยุดสร้างคลิปแล้ว")
        raise
    except Exception as exc:
        task.pop("stopRequested", None)
        chat_agent.report("preview", exc)
        task.update(preview="paused", previewError=True, previewNote=error(exc) if isinstance(exc, ValueError)
                    else "สร้างคลิปไม่สำเร็จในขั้น" + draft["note"])
        if c["active"]:
            c.update(active=False, warning=task["previewNote"])
    finally:
        chat_agent.scheduled.reset(token)
        save(c)


def start_preview(c, task, preview_key=None):
    key = (c["id"], task["id"])
    if c["active"] or task["state"] != "queued" or task.get("editor") or key in workers:
        raise ValueError("เลือกงานที่รอผลิตและสรุปเรื่องแล้ว")
    task.pop("stopRequested", None)
    task.pop("pausedAt", None)
    task.pop("previewError", None)
    if not task.get("repairContinuation"):
        task.update(preview="pending", previewNote="เข้าคิวสร้างแล้ว")
    task.pop("voiceRetry", None)
    job = asyncio.create_task(preview(c, task, preview_key))
    workers[key] = job
    job.add_done_callback(lambda _: workers.pop(key, None))


async def perform(c, action, task, manual=False, *, platform=None, retry=False):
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
            if not same_destination(c["config"], task.get("config")):
                if task["state"] == "sending":
                    task["state"] = "ready"
                task["note"] = DESTINATION_WARNING
                c.update(active=False, warning=DESTINATION_WARNING)
                return
            task.pop("deliveryClaimedAt", None)
            task["caption"] = post_text(task)
            task.pop("notSubmitted",None)
            task["publishStage"] = "publish"
            task["sentAt"] = time.time()
            task["state"] = "sending"
            save(c)
            if native_publishing.enabled(c["config"]):
                await native_publishing.publish(ROOT / c["id"], c["config"], task,
                    api.facebook_publish, lambda: save(c), platform=platform, retry=retry,
                    blocked_accounts=lambda: blocked_social_accounts(exclude=task))
            elif c["config"].get("method") == "chrome":
                response = await api.facebook_publish(ROOT / c["id"], c["config"], task)
            else:
                response = await api.publish(api.secret(c["social"], True), c["config"], task)
            if not native_publishing.enabled(c["config"]):
                results(task, response)
        else:
            if task.get("nativePublishing"):
                await native_publishing.check(ROOT / c["id"], c["config"], task, lambda: save(c), platform=platform)
            else:
                response = await api.status(api.secret(c["social"], True), task["request"])
                results(task, response)
        if action in ("publish", "poll") and task["state"] == "posted":
            if c["active"]:
                launch(c, "refill")
            else:
                maintain_paused(c, time.time())
        owner.pop("resumeAt", None)
        owner.pop("attempts", None)
        if task and task["state"] in ("unknown", "failed", "partial"):
            flag_post_issue(task)
            c["warning"] = "ตรวจสอบผลการส่งใน Report"
            if task["state"] == "unknown" and not task.get("nativePublishing"):
                c["active"] = False
    except chat_agent.WaitingForChat:
        if task:
            production_checkpoint(c, task)
        owner["resumeAt"] = time.time() + 30
        if task:
            task.update(state="queued", note="กำลังเตรียมเนื้อหา")
            if action == "produce" or task.get("renderRepair") or task.get("repairContinuation"):
                waiting_for_repair(c, task)
    except voice_jobs.VoiceIssue as exc:
        pause_voice(c, task, exc)
    except Exception as e:
        if task and task.get("stopRequested"):
            production_checkpoint(c, task)
        if action == "produce" and task and task["state"] == "making" and studio_steps.directed(task_config(c,task)) and not task.get("editor"):
            try:
                await resolve_render_repair(c, task, e, task.get("note", "กำลังสร้างคลิป"))
            except chat_agent.WaitingForChat:
                task.update(state="queued", resumeAt=time.time() + 30)
                waiting_for_repair(c, task)
                return
            task.update(state="queued", resumeAt=time.time() + 1)
            return
        requires_user = error(e) in ("เครดิต KIE ไม่เพียงพอ", "ตรวจสอบการเข้าสู่ระบบหรือยืนยันตัวตน")
        if not requires_user:
            chat_agent.report(action, e)
        safe = (action == "refill" and not api.uses_reference(c["config"])) or (action == "produce" and not isinstance(e, ValueError) and
                (task["state"] == "queued" or task.get("note", "").startswith(("Codex", "กำลังเรนเดอร์"))))
        if safe and not requires_user:
            owner["attempts"] = min(6, owner.get("attempts", 0) + 1)
            owner["resumeAt"] = time.time() + min(600, 15 * 2 ** owner["attempts"])
            if task:
                task.update(state="queued", note="กำลังเตรียมคลิปต่อ")
            return
        if task and task.get("nativePublishing") and action in ("publish", "poll"):
            native_publishing.recover(ROOT / c["id"], task.get("config", {}), task)
            if task["state"] != "posted":
                flag_post_issue(task, e)
                c["warning"] = "ตรวจผลแยกแพลตฟอร์มก่อนส่งซ้ำ"
        elif action in ("publish","poll") and task["state"] == "posted":
            c.update(active=False, warning="โพสต์แล้ว · ตรวจการเติมคิว")
        elif action == "poll" and time.time() - task.get("retry_started", task.get("sentAt",task["at"])) < 3600:
            task["note"] = "รอตรวจผลอีกครั้ง"
        else:
            c.update(active=False, warning=error(e))
            if action in ("publish", "poll"):
                note = "ตรวจปลายทางก่อนส่งซ้ำ"
                if action == "publish" and c["config"].get("method") == "chrome":
                    stage = task.get("publishStage", "publish")
                    note = str(e) if isinstance(e, api.UnconfirmedPost) else f"ยังยืนยันโพสต์ไม่ได้ ({stage}) ตรวจเพจก่อนส่งซ้ำ"
                    c["warning"] = note
                task.update(state="failed" if task.get("notSubmitted") else "unknown", note=note, resultAt=time.time())
                if not requires_user and not task.get("notSubmitted"):
                    flag_post_issue(task, e)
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
    maintain_paused(c, now)
    pilot = c.get("pilot")
    for candidate in ([pilot] if pilot else []) + ([] if c["active"] else c["tasks"]):
        if (candidate.get("repairContinuation") and candidate.get("preview") == "waiting"
                and candidate["state"] == "queued" and not candidate.get("editor")
                and (c["id"], candidate["id"]) not in workers and not c["active"]):
            start_preview(c, candidate)
    publishing = any(t["state"] == "sending" for t in c["tasks"])
    for t in c["tasks"]:
        state = t["state"]
        if state == "pending" and now >= t.get("poll", 0):
            t["poll"] = now + 45
            if t.get("nativePublishing"):
                launch(c, "poll", t)
                continue
            if now - t.get("retry_started", t.get("sentAt", t["at"])) > 86400:
                t.update(state="unknown", note="ปลายทางไม่ยืนยันภายใน 24 ชั่วโมง")
                flag_post_issue(t)
                c.update(active=False, warning=t["note"])
                save(c)
            else:
                launch(c, "poll", t)
        if not c["active"] or state not in ("queued", "making", "ready"):
            continue
        if not same_destination(c["config"], t.get("config")):
            c.update(active=False, warning=DESTINATION_WARNING)
            save(c)
            continue
        if t.get("editor") and t["editor"].get("mode") != "draft":
            c.update(active=False, warning="กรุณาตรวจเรื่องที่ยังค้างแก้ไขก่อนรันอีกครั้ง")
            save(c)
            continue
        if manual_render(t) and not t.get("repairContinuation"):
            continue
        if (native_publishing.enabled(c["config"]) and state == "ready" and not t.get("editor")
                and t["at"] <= now <= t["at"] + 300 and not t.get("deliveryClaimedAt")):
            t["deliveryClaimedAt"] = now
            save(c)
        if state != "making" and not t.get("deliveryClaimedAt") and not t.get("repairContinuation") and now > t["at"] + (300 if state == "ready" else 0):
            t.update(state="missed", note="เลยเวลาโพสต์แล้ว")
            t.pop("editor", None)
            save(c)
            continue
        if t.get("editor"):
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


def read_idea_batch(reply):
    """Only stage a complete, unambiguous set in its original order."""
    try:
        if not reply.is_file() or reply.stat().st_size > 160000:
            return None
        data = json.loads(reply.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        return None
    rows = data.get("items") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) != 10:
        return None
    ordered = [None] * 10
    for row in rows:
        index = row.get("index") if isinstance(row, dict) else None
        if type(index) is not int or not 1 <= index <= 10 or ordered[index - 1] is not None:
            return None
        if not all(isinstance(row.get(k), str) and 0 < len(row[k].strip()) <= size
                   for k, size in (("title", 120), ("story", 1200))):
            return None
        result = {k: row[k].strip() for k in ("title", "story")}
        if isinstance(row.get("changes"), str):
            result["changes"] = row["changes"].strip()[:1200]
        ordered[index - 1] = result
    return ordered


def editorial_context(c, cfg):
    settings = story_config(c, cfg)
    idea = chat_agent.idea_brief(settings)
    if settings.get("_mapReference"):
        idea += motion_presets.MAP_STORY + json.dumps(motion_presets.reference_brief(settings), ensure_ascii=False)
    return dict(narration=settings.get("narration", ""), tone=settings.get("tone", ""), idea=idea)


def queue_idea_batch(folder, c, pending):
    lab = c.get("pilotLab", {})
    edit = lab.get("editor")
    if not edit or edit.get("proposal"):
        return
    job = edit["job"]
    if len(job) != 32 or any(ch not in "0123456789abcdef" for ch in job):
        return
    reply = folder / (job + ".json")
    proposal = read_idea_batch(reply)
    if proposal:
        edit["proposal"] = proposal
        save(c)
        reply.unlink(missing_ok=True)
        return
    import ref_flow
    cfg = lab["config"]
    pending.append(dict(job=job, mode="discuss", scope="all", step="เรื่อง", channelId=c["id"],
                        channel=cfg["name"], **editorial_context(c, dict(cfg, referenceStudio=ref_flow.idea_studio(lab, cfg))),
                        seconds=cfg["high"], items=edit["items"]))


def story_queue(folder):
    """Export only editorial data. Job IDs expire on cancellation or replanning."""
    pending = []
    for c in channels.values():
        if c["active"]:
            continue
        queue_idea_batch(folder, c, pending)
        history = None
        for t in c["tasks"] + [item for item in c.get("pilotLab", {}).get("items", []) if item.get("editor")]:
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
                                **editorial_context(c, task_config(c, t)),
                                direction=t.get("direction") or task_config(c, t).get("theme", ""), angle=t.get("angle", ""),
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
    jobs = {t["id"]: t["editor"]["job"] for t in batch}
    paid = api.uses_reference(task_config(c, batch[0]))
    try:
        history = api.EpisodeHistory(c["tasks"] + list(c.get("pilotVideos", {}).values()))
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
        cfg = story_config(c, task_config(c, batch[0]))
        if cfg.get("_mapReference"):
            for row, task in zip(rows, batch):
                settings = story_config(c, task_config(c, task))
                row.update(narration=settings["narration"], tone=settings["tone"])
        idea_key = api.secret(c["kie"], True) if api.uses_reference(cfg) else None
        length_rule = ('ความยาวประมาณ seconds*10 ตัวอักษรรวมเว้นวรรค จบในฉากตามโจทย์ ไม่เติมการ์ดหรือคำชวนติดตาม '
                       if studio_steps.directed(cfg) else
                       'ความยาวประมาณ (seconds-6)*11 ตัวอักษรรวมเว้นวรรค เผื่อการ์ดจบ 6 วินาที ไม่ใส่คำชวนติดตามท้าย ')
        if cfg.get("_mapReference") and all(not row["resize"] for row in rows):
            slots = [(row["direction"], row["angle"]) for row in rows]
            stories = await api.map_topics(idea_key, cfg, api.EpisodeHistory(c["tasks"]), slots)
            answer = dict(stories=[dict(item, job=row["job"]) for row, item in zip(rows, stories)])
        else:
            answer = await api.story_request(idea_key, cfg,
                'เขียนเรื่องย่อไทยไม่เกิน 1200 ตัวอักษรต่อคลิป ให้เห็นเหตุเปิด สิ่งที่ทำ ข้อมูลใหม่กลางเรื่องที่มีผลต่อคำตอบ และตอนจบที่รับกับตอนเปิด '
                + chat_agent.story_guide("\n".join(row["direction"] for row in rows)) +
                chat_agent.EPISODE_RULES +
                'ยึดโจทย์ idea กับวิธีเล่า narration ของแต่ละงาน ใช้ tone ของงานนั้นกำหนดคำพูด จังหวะ มุก และแคปชัน สรุปให้เห็นคำตอบจริง เว้นแต่โจทย์ให้คนดูตอบเอง ไม่ต้องเขียนบทเต็ม '
                'สำหรับรายการ resize=true ให้ปรับเรื่องเดิมตาม originalStory และ originalScript รักษาหัวข้อ ตัวละคร เหตุการณ์หลัก คำตอบและมุก '
                'ห้ามเปลี่ยนเรื่องใหม่ ให้ย่อหรือขยายตาม seconds และวิธีเล่า narration ใช้ชื่อเดิม '
                'เพิ่มช่อง script เฉพาะรายการ resize เป็นบทพากย์เต็มที่อ่านต่อเนื่องเข้าใจทันที ไม่มีคำกำกับภาพ '
                + length_rule +
                'แต่ละเรื่องแตกต่างกัน ห้ามแต่งแหล่งข้อมูล ตอบ {"stories":[{"job":"รหัสเดิม","title":"ชื่อ","story":"เรื่องย่อ","script":"บทพากย์สำหรับ resize เท่านั้น","caption":"แคปชันไทยชวนคุยพร้อมแฮชแท็กเฉพาะเรื่อง 3 คำ"}]}',
                json.dumps(dict(tasks=rows, recentEpisodes=history.brief()), ensure_ascii=False))
        results = {r["job"]: r for r in answer["stories"]}
        if c.get("deletedAt"):
            return
        for task, row in zip(batch, rows):
            if (c["active"] and row["resize"]) or task["state"] != "queued" or task.get("editor", {}).get("job") != row["job"]:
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
                    if item.get("evidence"):
                        task["mapStory"] = map_story(item)
                    task["postText"] = post_text({**item,"direction":task.get("direction")})
                task.pop("editor")
                c["revision"] = c.get("revision", 0) + 1
                if resizing and publish_after:
                    if not same_destination(c["config"], task.get("config")):
                        c.update(active=False, warning=DESTINATION_WARNING)
                        task["note"] = DESTINATION_WARNING
                        continue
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
        # Missing, malformed and duplicate results must not trigger unbounded paid retries.
        if paid and not c.get("deletedAt"):
            unfinished = [t for t in batch if t.get("editor", {}).get("job") == jobs[t["id"]]
                          and t["state"] == "queued" and t in c["tasks"]]
            if unfinished:
                c.update(active=False, warning="KIE ส่งเรื่องไม่ครบหรือซ้ำ ตรวจประวัติ KIE ก่อนลองใหม่")
                for task in unfinished:
                    task["editor"]["failed"] = True
                    task["editor"].pop("postAfterResize", None)
                c["revision"] += 1
                save(c)


def schedule_drafts(c):
    if c["id"] in draft_jobs:
        return
    batch = [t for t in c["tasks"] if t["state"] == "queued" and
             not t.get("editor", {}).get("failed") and
             (not c["active"] or t.get("editor", {}).get("mode") == "draft") and
             t.get("editor", {}).get("mode") in ("draft", "resize") and t["editor"].get("retryAt", 0) <= time.time()][:7]
    if batch:
        def source(t):
            cfg = task_config(c, t)
            return (api.uses_reference(cfg), cfg.get("motionReference"), cfg.get("referenceIds"), studio_steps.directed(cfg),
                    cfg.get("theme"), cfg.get("template"), cfg.get("narration"), cfg.get("tone"), t["editor"]["mode"])
        batch = [t for t in batch if source(t) == source(batch[0])]
        for task in batch:
            task["editor"]["retryAt"] = time.time() + 120
        draft_jobs[c["id"]] = asyncio.create_task(draft_stories(c, batch))


async def scheduler():
    while True:
        for c in list(channels.values()):
            try:
                tick(c, time.time())
                schedule_drafts(c)
                for task in c["tasks"]:
                    schedule_post_issue(c, task, time.time())
            except Exception:
                logging.exception("scheduler %s", c["id"])
        sync_stories()
        await asyncio.sleep(5)
