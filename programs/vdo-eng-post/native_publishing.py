"""Durable delivery of one finished clip to independently tracked destinations."""
import asyncio
import copy
import hashlib
import json
import re
import time
import uuid
import weakref
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from core import read, write

SOCIAL = {"tiktok", "youtube"}
IN_FLIGHT = {"uploading", "submitting"}
_locks = weakref.WeakKeyDictionary()


def _lock(*key):
    locks = _locks.setdefault(asyncio.get_running_loop(), {})
    return locks.setdefault(key, asyncio.Lock())


def enabled(config):
    return config.get("method") == "chrome" and bool(SOCIAL.intersection(config.get("platforms", [])))


def account_key(config, platform):
    account = (config.get("social_accounts") or {}).get(platform, "")
    return f"{platform}:{account}"


def destinations(config):
    out = {}
    for platform in config.get("platforms", []):
        if platform == "facebook":
            out[platform] = ("", str(config.get("facebook_page") or ""))
        elif platform in SOCIAL:
            out[platform] = ((config.get("social_accounts") or {}).get(platform, ""),
                             (config.get("social_targets") or {}).get(platform, ""))
    return out


def same_destination(config, original):
    original = original or {}
    selected = destinations(config)
    return (original.get("method") == "chrome" and bool(selected)
            and len(selected) == len(config.get("platforms", []))
            and all(target and (platform == "facebook" or account)
                    for platform, (account, target) in selected.items())
            and selected == destinations(original))


def row_state(row):
    return row.get("state") or ("posted" if row.get("ok") else "failed")


def retryable(row):
    return (bool(row) and row_state(row) in {"failed", "needs_login"}
            and bool(row.get("retryable", row_state(row) == "failed")))


def aggregate(task):
    rows = [task.get("results", {}).get(p, {"state": "queued"}) for p in task["platforms"]]
    states = [row_state(row) for row in rows]
    if all(state == "posted" for state in states):
        task["state"] = "posted"
        task["resultAt"] = max((r.get("checkedAt", time.time()) for r in rows), default=time.time())
        task.pop("note", None)
    elif "processing" in states:
        task.update(state="pending", poll=time.time() + 45)
    elif any(state == "posted" for state in states):
        task["state"] = "partial"
    elif any(state in IN_FLIGHT | {"unknown"} for state in states):
        task["state"] = "unknown"
    else:
        task["state"] = "failed"
    task["nativePublishing"] = True


def _path(folder, task, platform):
    if not re.fullmatch(r"[a-f0-9]{32}", task["id"]) or platform not in {"facebook", *SOCIAL}:
        raise ValueError("รหัสงานหรือแพลตฟอร์มไม่ถูกต้อง")
    return Path(folder) / "receipts" / f"{task['id']}.{platform}.json"


def _identity(config, platform):
    return list(destinations(config)[platform])


def _record(folder, config, task, platform):
    write(_path(folder, task, platform), dict(version=1, task=task["id"], platform=platform,
          destination=_identity(config, platform), asset=task.get("publishAsset"),
          metadata=task.get("publishMetadataHash"), result=task["results"][platform]))


def _receipt(folder, config, task, platform):
    try:
        data = read(_path(folder, task, platform))
        if (data.get("version") == 1 and data.get("task") == task["id"]
                and data.get("platform") == platform and data.get("destination") == _identity(config, platform)
                and data.get("asset") == task.get("publishAsset")
                and data.get("metadata") == task.get("publishMetadataHash")
                and isinstance(data.get("result"), dict)):
            return data["result"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _facebook_receipt(folder, config, task):
    """The existing Facebook adapter saves its proof before cleanup or returning to us."""
    if not task.get("sentAt"):
        return None
    try:
        proof = read(Path(folder) / "receipts" / (task["id"] + ".json"))
        if (proof.get("postId") and proof.get("url") and proof.get("page") == config.get("facebook_page")
                and proof.get("sentAt") == task["sentAt"] and isinstance(proof.get("resultAt"), (int, float))):
            return dict(_normalize(dict(state="posted", postId=proof["postId"], url=proof["url"])),
                        checkedAt=proof["resultAt"])
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def recover(folder, config, task):
    if not enabled(config) or not task.get("nativePublishing"):
        return
    interrupted = task.get("state") == "sending"
    for platform in task["platforms"]:
        row = _receipt(folder, config, task, platform) or task.setdefault("results", {}).get(platform)
        if platform == "facebook" and (not row or row_state(row) != "posted"):
            confirmed = _facebook_receipt(folder, config, task)
            if confirmed:
                task["results"][platform] = confirmed
                _record(folder, config, task, platform)
                task["facebookPostId"] = confirmed["postId"]
                row = confirmed
        if row is None:
            if interrupted:
                task["results"][platform] = dict(state="failed", ok=False, retryable=True,
                                                 reason="ยังไม่ได้เริ่มส่งก่อนปิดโปรแกรม")
            continue
        row = dict(row)
        if row_state(row) in IN_FLIGHT:
            row.update(state="unknown", ok=False, retryable=False,
                       reason="ปิดโปรแกรมระหว่างส่ง ตรวจปลายทางก่อนส่งซ้ำ")
        elif interrupted and row_state(row) == "queued":
            row.update(state="failed", ok=False, retryable=True, reason="ยังไม่ได้เริ่มส่งก่อนปิดโปรแกรม")
        task["results"][platform] = row
    aggregate(task)


async def _send_social(root, folder, config, task, platform, on_progress=None):
    from social_publish import publish
    return await publish(root, folder, config, task, platform, on_progress=on_progress)


async def _check_social(root, folder, config, task, platform):
    from social_publish import check
    return await check(root, folder, config, task, platform)


def _fingerprint(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _normalize(row):
    state = row.get("state", "unknown")
    if state not in {"posted", "processing", "unknown", "failed", "needs_login", "cancelled"}:
        state = "unknown"
    result = dict(state=state, ok=state == "posted", url=str(row.get("url") or "")[:2000],
                postId=str(row.get("postId") or "")[:128], reason=str(row.get("reason") or "")[:240],
                retryable=state in {"failed", "needs_login"} and bool(row.get("retryable", state == "failed")),
                checkedAt=time.time())
    if row.get("accountWarning"):
        result["accountWarning"] = str(row["accountWarning"])[:240]
        result["reason"] = " · ".join(filter(None, (result["reason"], result["accountWarning"])))
    return result


async def _deliver_one(folder, snapshot, task, name, facebook_sender, checkpoint, blocked_accounts):
    blocked = blocked_accounts() if callable(blocked_accounts) else blocked_accounts
    if name in SOCIAL and account_key(snapshot, name) in blocked:
        task["results"][name] = _normalize(dict(state="needs_login", retryable=True,
            reason="บัญชีนี้มีงานรอตรวจผล ตรวจงานเดิมก่อนส่งเพิ่ม"))
        _record(folder, snapshot, task, name)
        checkpoint()
        return
    attempt = uuid.uuid4().hex
    task["results"][name] = dict(state="submitting", ok=False, retryable=False,
                                  reason="กำลังส่ง", attemptId=attempt, startedAt=time.time())
    _record(folder, snapshot, task, name)
    checkpoint()

    async def progress(message):
        current = task["results"][name]
        if current.get("attemptId") == attempt and row_state(current) in IN_FLIGHT:
            current["reason"] = str(message)[:180]
            checkpoint()

    frozen = dict(task, **{k: v for k, v in task["publishMetadata"].items() if k != "platform_metadata"})
    frozen_config = dict(snapshot, platform_metadata=task["publishMetadata"]["platform_metadata"])
    try:
        if name == "facebook":
            response = await facebook_sender(folder, frozen_config, frozen)
            value = response.get("results", {}).get("facebook", {})
            row = dict(state="posted" if value.get("success") else "unknown",
                       url=value.get("url") or value.get("post_url"), reason=value.get("error"))
            proof = response.get("facebookReceipt") or {}
            row["postId"] = proof.get("postId", "")
            if proof:
                task["facebookPostId"] = proof["postId"]
        else:
            row = await _send_social(Path(folder).parent, folder, frozen_config, frozen, name, on_progress=progress)
    except asyncio.CancelledError:
        task["results"][name] = _normalize(dict(state="unknown", reason="การส่งถูกหยุด ตรวจปลายทางก่อนส่งซ้ำ"))
        _record(folder, snapshot, task, name)
        checkpoint()
        raise
    except Exception:
        row = dict(state="unknown", reason="ยังยืนยันผลการส่งไม่ได้ ตรวจปลายทางก่อนส่งซ้ำ")
    if name == "facebook" and row.get("state") != "posted":
        row = _facebook_receipt(folder, snapshot, task) or row
    task["results"][name] = dict(_normalize(row), attemptId=attempt)
    _record(folder, snapshot, task, name)
    checkpoint()


async def publish(folder, config, task, facebook_sender, checkpoint, *, platform=None, retry=False,
                  blocked_accounts=()):
    async with _lock("task", str(folder), task["id"]):
        snapshot = task.get("config") or {}
        if not same_destination(config, snapshot):
            raise ValueError("ปลายทางเปลี่ยนแล้ว กรุณาตรวจบัญชีของ Task ก่อนส่ง")
        selected = list(snapshot["platforms"])
        task.setdefault("platforms", selected)
        if platform is not None and platform not in selected:
            raise ValueError("แพลตฟอร์มนี้ไม่ได้อยู่ใน Task")
        if retry and (platform is None or not retryable(task.get("results", {}).get(platform, {"state": "unknown"}))):
            raise ValueError("ส่งใหม่ได้เฉพาะปลายทางที่ยืนยันว่าล้มเหลวแล้ว")
        asset = await asyncio.to_thread(_fingerprint, task["file"])
        if task.get("publishAsset") and task["publishAsset"] != asset:
            raise ValueError("ไฟล์คลิปเปลี่ยนหลังเริ่มส่ง กรุณาสร้าง Task ใหม่")
        task["publishAsset"] = asset
        if "publishMetadata" not in task:
            task["publishMetadata"] = dict(title=task["title"], caption=task.get("caption", ""),
                                           platform_metadata=copy.deepcopy(snapshot.get("platform_metadata", {})))
            task["publishMetadataHash"] = hashlib.sha256(json.dumps(
                task["publishMetadata"], sort_keys=True, ensure_ascii=False).encode("utf8")).hexdigest()
        task["nativePublishing"] = True
        task.setdefault("results", {})
        for name in selected:
            proof = _receipt(folder, snapshot, task, name)
            if proof:
                task["results"][name] = proof
            task["results"].setdefault(name, dict(state="queued", ok=False, reason="รอส่ง"))
        task["state"] = "sending"
        checkpoint()
        async def deliver(name):
            current = task["results"][name]
            if not (retryable(current) if retry else row_state(current) == "queued"):
                return
            # Hold this lock through the durable receipt, then re-evaluate uncertain earlier jobs.
            async with _lock("account", str(Path(folder).parent), account_key(snapshot, name)):
                await _deliver_one(folder, snapshot, task, name, facebook_sender, checkpoint, blocked_accounts)

        # Keep the task lock until every sender has saved its own outcome. A failure or
        # cancellation on one platform must not mark a sibling as safe to resend.
        targets = [platform] if platform else selected
        try:
            outcomes = await asyncio.gather(*(deliver(name) for name in targets), return_exceptions=True)
            for outcome in outcomes:
                if isinstance(outcome, BaseException):
                    raise outcome
        except asyncio.CancelledError:
            recover(folder, snapshot, task)
            checkpoint()
            raise
        aggregate(task)
        checkpoint()


async def check(folder, config, task, checkpoint, *, platform=None):
    async with _lock("task", str(folder), task["id"]):
        snapshot = task.get("config") or {}
        if not same_destination(config, snapshot):
            raise ValueError("ปลายทางเปลี่ยนแล้ว ตรวจบัญชีเดิมของ Task ก่อน")
        selected = [platform] if platform else task["platforms"]
        for name in selected:
            if name not in task["platforms"]:
                raise ValueError("แพลตฟอร์มนี้ไม่ได้อยู่ใน Task")
            previous = task.get("results", {}).get(name, {})
            if name == "facebook" and row_state(previous) == "unknown":
                confirmed = _facebook_receipt(folder, snapshot, task)
                if confirmed:
                    task["results"][name] = confirmed
                    _record(folder, snapshot, task, name)
                    checkpoint()
                continue
            if name not in SOCIAL or row_state(previous) not in {"processing", "unknown"}:
                continue
            if not previous.get("postId"):
                continue  # Without a provider ID a read must not turn into a new upload.
            try:
                row = await _check_social(Path(folder).parent, folder, snapshot, task, name)
            except Exception:
                continue  # Preserve the durable receipt when a read-only check is unavailable.
            task["results"][name] = dict(_normalize({**previous, **row}), attemptId=previous.get("attemptId", ""))
            _record(folder, snapshot, task, name)
            checkpoint()
        aggregate(task)
        checkpoint()


def resolve_not_found(folder, config, task, platform, checkpoint):
    """An explicit operator decision after inspecting Studio, never an automatic retry."""
    row = task.get("results", {}).get(platform, {})
    if (not same_destination(config, task.get("config")) or platform not in task["platforms"]
            or row_state(row) != "unknown" or row.get("postId")):
        raise ValueError("ยืนยันได้เฉพาะงานที่ยังไม่มีรหัสโพสต์ กรุณาตรวจผลจากปลายทางก่อน")
    task["results"][platform] = dict(_normalize(dict(state="failed", retryable=True,
        reason="ผู้ใช้ตรวจหน้า Posts/Studio แล้ว ไม่พบโพสต์ · ส่งใหม่ได้เมื่อกดสั่งเอง")),
        resolvedByUserAt=time.time())
    _record(folder, task["config"], task, platform)
    aggregate(task)
    checkpoint()


def resolve_found(folder, config, task, platform, url, checkpoint):
    """Record explicit operator confirmation and its permalink, without making a new post."""
    previous = task.get("results", {}).get(platform, {})
    if (not same_destination(config, task.get("config")) or platform not in task["platforms"]
            or row_state(previous) != "unknown" or previous.get("postId")):
        raise ValueError("ใช้ได้เฉพาะงานที่ยังไม่มีรหัสโพสต์และตรวจผลไม่ได้")
    if not isinstance(url, str) or len(url) > 2000:
        raise ValueError("วางลิงก์โพสต์ที่ตรวจพบให้ถูกต้อง")
    link = urlsplit(url.strip())
    if link.scheme != "https" or link.username or link.password or link.port not in (None, 443):
        raise ValueError("ใช้ลิงก์ HTTPS ของแพลตฟอร์มที่เลือก")
    post_id = ""
    canonical = ""
    if platform == "tiktok" and link.hostname in ("tiktok.com", "www.tiktok.com"):
        match = re.fullmatch(r"/(@[A-Za-z0-9._]{1,100})/video/(\d{10,32})/?", link.path)
        if match:
            post_id = match[2]
            canonical = f"https://www.tiktok.com/{match[1]}/video/{post_id}"
    elif platform == "youtube":
        if link.hostname == "youtu.be":
            post_id = link.path.strip("/")
        elif link.hostname in ("youtube.com", "www.youtube.com"):
            if link.path == "/watch":
                post_id = parse_qs(link.query).get("v", [""])[0]
            elif link.path.startswith("/shorts/"):
                post_id = link.path.removeprefix("/shorts/").strip("/")
        if re.fullmatch(r"[A-Za-z0-9_-]{6,40}", post_id):
            canonical = "https://www.youtube.com/watch?v=" + post_id
    elif platform == "facebook" and link.hostname in ("facebook.com", "www.facebook.com"):
        match = re.fullmatch(r"/reel/(\d{5,40})/?", link.path)
        if match:
            post_id = match[1]
            canonical = "https://www.facebook.com/reel/" + post_id
    if not canonical:
        raise ValueError("ลิงก์โพสต์ไม่ตรงกับแพลตฟอร์มหรือยังไม่มีรหัสโพสต์ในลิงก์")
    task["results"][platform] = dict(_normalize(dict(state="posted", postId=post_id, url=canonical,
        reason="ผู้ใช้ยืนยันว่าเป็นคลิปนี้ในบัญชีที่เลือกและเผยแพร่แล้ว พร้อมลิงก์หลักฐาน")),
        confirmedBy="operator", resolvedByUserAt=time.time())
    _record(folder, task["config"], task, platform)
    aggregate(task)
    checkpoint()
