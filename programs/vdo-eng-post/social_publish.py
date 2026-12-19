"""Thin adapters around Triple Bot publishers; an ambiguous commit is never retried here."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from contextlib import AsyncExitStack
from pathlib import Path

import social_accounts as accounts
from core import read, write
from triple_publish_runtime.youtube_hybrid import YouTubeHybridPublish
from triple_publish_runtime.youtube_innertube import YouTubeInnertubePublish, YouTubeTokenRefused
from triple_publish_runtime.youtube_wizard import DESCRIPTION_MAX, TITLE_MAX, clean_studio_text

log = logging.getLogger(__name__)


def result(state, *, post_id="", url="", reason="", retryable=False):
    return {"state": state, "ok": state == "posted", "postId": str(post_id), "url": str(url),
            "reason": reason, "retryable": bool(retryable), "checkedAt": time.time()}


class EncryptedTokenCache:
    """The upstream cache interface, with its token bundle encrypted at rest."""

    def __init__(self, path):
        self.path = Path(path)

    def get(self, account_id):
        if not self.path.exists():
            return None
        try:
            stored = read(self.path)
            data = json.loads(accounts.protect(stored["payload"], True))
            entry = data.get(account_id)
            return entry if isinstance(entry, dict) and entry.get("context") else None
        except (OSError, ValueError, KeyError, TypeError):
            # A cache is disposable; the session is not. A damaged cache requires a fresh mint.
            return None

    def put(self, account_id, context, *, now=None):
        data = {account_id: {"context": context, "mintedAt": time.time() if now is None else now}}
        write(self.path, {"payload": accounts.protect(json.dumps(data, ensure_ascii=False))})

    def invalidate(self, account_id):
        # Each cache file belongs to one local account. A fresh explicit attempt must mint again.
        write(self.path, {"payload": accounts.protect("{}")})


class _PostNotCreated(Exception):
    """The provider explicitly refused a request before returning any video ID."""


class _SingleUploadInnertube(YouTubeInnertubePublish):
    """Keep a created ID across ALL subsequent errors, including audience metadata updates."""

    async def _create_video(self, *args, **kwargs):
        video_id = await super()._create_video(*args, **kwargs)
        self._created_video_id = video_id
        return video_id

    async def upload_video(self, *args, **kwargs):
        self._created_video_id = ""
        try:
            return await super().upload_video(*args, **kwargs)
        except BaseException as exc:
            if self._created_video_id:
                exc.video_id = self._created_video_id
            raise


class _SingleUploadHybrid(YouTubeHybridPublish):
    """Reuse upstream minting, but never retry an entire real-clip upload inside one attempt."""

    async def publish(self, account_id, cookie_blob, media_path, title="", description="", *,
                      privacy="public", scheduled_time=None, on_step=None, on_cookie=None):
        title = clean_studio_text(title, TITLE_MAX)
        description = clean_studio_text(description, DESCRIPTION_MAX)
        async with self._sema:
            context = await self._token(account_id, cookie_blob, on_cookie=on_cookie)
            try:
                return await self._pub.upload_video(
                    self._current(cookie_blob), media_path, context, title, description,
                    privacy=privacy, scheduled_time=scheduled_time, is_draft=False, on_step=on_step,
                )
            except Exception as exc:
                # Invalidate a refused token for the NEXT explicit attempt; do not resend here.
                refused = getattr(exc, "status", None) in (401, 403) or isinstance(exc, YouTubeTokenRefused)
                if refused:
                    try:
                        self._cache.invalidate(account_id)
                    except (OSError, ValueError):
                        log.warning("Could not invalidate a refused YouTube token cache")
                if refused and not getattr(exc, "video_id", ""):
                    raise _PostNotCreated() from exc
                raise


class _BoundCapture:
    """A token minted in the wrong Brand Account must never upload the real clip."""

    def __init__(self, capture, target_id):
        self.capture_driver = capture
        self.target_id = target_id

    async def capture(self, cookie_blob, media_path, on_step=None, *, on_cookie=None):
        captured = await self.capture_driver.capture(cookie_blob, media_path, on_step,
                                                     on_cookie=on_cookie)
        if not isinstance(captured, dict) or captured.get("channelId") != self.target_id:
            raise accounts.AccountError("ช่อง YouTube ที่เตรียมการส่งไม่ตรงกับ Task")
        return captured


def _driver(root, account):
    directory = accounts._folder(root, account["id"])
    chrome = accounts.chrome()
    if account["platform"] == "tiktok":
        from triple_publish_runtime.cdp_publish import CdpPublish
        return CdpPublish(chrome, directory / "publish-profiles")
    from triple_publish_runtime.youtube_capture import YouTubeUploadCapture
    return _SingleUploadHybrid(
        _SingleUploadInnertube(), _BoundCapture(
            YouTubeUploadCapture(chrome, directory / "capture-profiles"), account["targetId"]),
        EncryptedTokenCache(directory / "youtube-tokens.json"), directory / "youtube-mint.mp4",
        max_concurrent=1,
    )


def _selected(root, config, platform):
    if platform not in accounts.PLATFORMS or platform not in config.get("platforms", []):
        raise accounts.AccountError("ไม่ได้เลือกแพลตฟอร์มนี้สำหรับงาน")
    identifier = (config.get("social_accounts") or {}).get(platform, "")
    account = accounts.get(root, identifier)
    target = (config.get("social_targets") or {}).get(platform)
    if account["platform"] != platform or not target or target != account.get("targetId"):
        raise accounts.AccountError("บัญชีปลายทางไม่ตรงกับ Task กรุณาตรวจบัญชีที่เลือก")
    return account


def _metadata(config, task, platform):
    data = (config.get("platform_metadata") or {}).get(platform) or {}
    if not isinstance(data, dict):
        raise accounts.AccountError("ข้อมูลแคปชันปลายทางไม่ถูกต้อง")
    # Public/Not Made for Kids is the implemented upstream route. Do not silently downgrade choices.
    if data.get("visibility", "public") != "public":
        raise accounts.AccountError("รุ่นนี้รองรับการโพสต์แบบสาธารณะเท่านั้น")
    if platform == "youtube" and any(data.get(key) for key in (
            "madeForKids", "made_for_kids", "containsSyntheticMedia", "syntheticMedia")):
        raise accounts.AccountError("ตัวโพสต์ YouTube รุ่นนี้ยังตั้งค่า audience/AI disclosure นี้ไม่ได้")
    return data


def _tiktok_result(data):
    post_id = str(data.get("post_item_id") or "")
    url = str(data.get("post_url") or "")
    if data.get("post_maybe_committed"):
        return result("unknown", post_id=post_id, url=url,
                      reason="อาจส่งไปแล้ว กรุณาตรวจผลใน TikTok ก่อนส่งซ้ำ")
    if data.get("publish_failed") or data.get("refused") or data.get("stalled"):
        return result("failed", post_id=post_id, url=url,
                      reason="TikTok ปฏิเสธหรือส่งคลิปไม่สำเร็จ ตรวจบัญชีและคลิปก่อนลองใหม่",
                      retryable=not bool(data.get("refused")))
    if data.get("posted"):
        if data.get("post_state") == "live" and data.get("post_confirmed") is not False:
            return result("posted", post_id=post_id, url=url)
        if post_id:
            return result("processing", post_id=post_id, url=url,
                          reason="TikTok รับคลิปแล้ว กำลังประมวลผลหรือตรวจเนื้อหา")
    return result("unknown", post_id=post_id, url=url,
                  reason="ยังยืนยันการเผยแพร่ไม่ได้ กรุณาตรวจในหน้า Posts ของ TikTok")


async def _youtube_state(cookie, post_id, url=""):
    from triple_publish_runtime.youtube_innertube import YouTubeInnertubePublish
    state = await YouTubeInnertubePublish().video_state(cookie, post_id)
    url = url or "https://www.youtube.com/watch?v=" + post_id
    if state.get("status") == "VIDEO_STATUS_FAILED":
        return result("failed", post_id=post_id, url=url,
                      reason="YouTube ประมวลผลคลิปไม่สำเร็จ", retryable=True)
    if (state.get("privacy") == "VIDEO_PRIVACY_PUBLIC"
            and state.get("status") == "VIDEO_STATUS_PROCESSED"
            and state.get("draftStatus") != "VIDEO_DRAFT_STATUS_DRAFT"):
        return result("posted", post_id=post_id, url=url)
    return result("processing", post_id=post_id, url=url,
                  reason="YouTube รับคลิปแล้ว รอยืนยันการประมวลผลและการเผยแพร่")


async def publish(root, folder, config, task, platform, on_progress=None):
    """Publish once. The caller persists an attempt fence before invoking this function."""
    try:
        account = _selected(root, config, platform)
        metadata = _metadata(config, task, platform)
        media = Path(task.get("file", ""))
        if not media.is_file() or not media.stat().st_size:
            raise accounts.AccountError("ไม่พบไฟล์คลิปที่พร้อมส่ง กรุณาตรวจคลิปอีกครั้ง")
    except accounts.NeedsLogin:
        return result("needs_login", reason="กรุณาเชื่อมบัญชีใหม่ก่อนส่งคลิป", retryable=True)
    except (accounts.AccountError, OSError, ValueError):
        return result("failed", reason="ตรวจคลิป การตั้งค่า และบัญชีปลายทางก่อนส่ง", retryable=True)
    async with AsyncExitStack() as stack:
        try:
            await stack.enter_async_context(accounts.lock(root, account["id"]))
        except (accounts.AccountError, OSError):
            return result("failed", reason="บัญชีนี้กำลังทำงานในอีกหน้าต่าง กรุณารอแล้วลองใหม่",
                          retryable=True)
        try:
            # Session may have changed while another channel held the same account.
            account = _selected(root, config, platform)
            found = await accounts.identity(platform, account["cookie"])
            if found["targetId"] != account["targetId"]:
                raise accounts.AccountError("เจ้าของบัญชีไม่ตรงกับ Task")
            driver = _driver(root, account)
        except accounts.NeedsLogin:
            accounts.set_status(root, account["id"], "needs_login")
            return result("needs_login", reason="บัญชีหลุดล็อกอิน กรุณาเชื่อมใหม่", retryable=True)
        except accounts.AccountError:
            return result("failed", reason="ยังตรวจบัญชีหรือเปิด Chrome ไม่ได้ กรุณาตรวจอีกครั้ง",
                          retryable=True)
        original = account["cookie"]
        expected = original
        session_warning = False

        def keep(fresh):
            nonlocal expected, session_warning
            try:
                if accounts.keep_cookie(root, account["id"], expected, fresh):
                    expected = fresh
            except (accounts.AccountError, OSError):
                # Session persistence is separate from publication; a landed post must keep its proof.
                session_warning = True
                log.warning("Could not save renewed session for social account %s", account["id"])

        def finish(row):
            if session_warning:
                row["accountWarning"] = "บันทึกเซสชันที่ต่ออายุไม่ได้ กรุณาเชื่อมบัญชีใหม่ก่อนส่งคลิปถัดไป"
            return row

        try:
            if platform == "tiktok":
                from triple_publish_runtime.cdp_publish import FINALIZE_POST
                data = await driver.stage(
                    original, media, str(metadata.get("caption") or task.get("caption")
                                         or task.get("postText") or task.get("title") or ""),
                    finalize=FINALIZE_POST, persist_profile=accounts.profile(root, account),
                    ai_label=True, on_step=on_progress,
                )
                if data.get("cookie"):
                    keep(data["cookie"])
                return finish(_tiktok_result(data))
            data = await driver.publish(
                account["id"] + ":" + account.get("sessionVersion", ""), original, media,
                str(metadata.get("title") or task.get("title") or ""),
                str(metadata.get("description") or task.get("caption") or task.get("postText") or ""),
                privacy="public", on_step=on_progress, on_cookie=keep,
            )
            post_id = str(data.get("post_id") or data.get("videoId") or "")
            url = str(data.get("url") or "")
            if post_id:
                try:
                    return finish(await _youtube_state(expected, post_id, url))
                except Exception:
                    return finish(result("processing", post_id=post_id, url=url,
                                         reason="YouTube รับคลิปแล้ว รอตรวจการเผยแพร่อีกครั้ง"))
            return result("unknown", reason="ยังไม่ได้รหัสวิดีโอ YouTube กรุณาตรวจก่อนส่งซ้ำ")
        except asyncio.CancelledError:
            raise
        except _PostNotCreated:
            return finish(result("failed", reason="YouTube ปฏิเสธเซสชันก่อนสร้างวิดีโอ กรุณาตรวจบัญชีแล้วลองใหม่",
                                 retryable=True))
        except Exception as exc:
            # A post can exist even if the response was lost. Do not fall back to another uploader.
            post_id = str(getattr(exc, "video_id", "") or "")
            return result("unknown", post_id=post_id,
                          url=("https://www.youtube.com/watch?v=" + post_id) if post_id else "",
                          reason="การส่งขาดการยืนยัน กรุณาตรวจโพสต์ที่ปลายทางก่อนส่งซ้ำ")


async def check(root, folder, config, task, platform, on_progress=None):
    """Read an existing post only. Never upload or mint a token from a Check action."""
    previous = (task.get("results") or {}).get(platform) or {}
    post_id = str(previous.get("postId") or "")
    url = str(previous.get("url") or "")
    if not post_id:
        return result("unknown", url=url, reason="ไม่มีรหัสโพสต์ กรุณาตรวจที่ปลายทางด้วยตนเอง")
    if not re.fullmatch(r"[A-Za-z0-9_-]{5,40}", post_id):
        return result("unknown", reason="รหัสโพสต์ไม่ถูกต้อง กรุณาตรวจที่ปลายทาง")
    try:
        account = _selected(root, config, platform)
        async with accounts.lock(root, account["id"]):
            if platform == "youtube":
                return await _youtube_state(accounts.get(root, account["id"])["cookie"], post_id, url)
            from triple_publish_runtime.tiktok_public import video_is_public
            if not url:
                return result("processing", post_id=post_id,
                              reason="TikTok รับคลิปแล้ว กรุณาตรวจในหน้า Posts")
            from urllib.parse import urlsplit
            link = urlsplit(url)
            if link.scheme != "https" or link.hostname not in ("www.tiktok.com", "tiktok.com"):
                return result("unknown", post_id=post_id, reason="ลิงก์ TikTok ไม่ถูกต้อง")
            if re.search(r"/video/" + re.escape(post_id) + r"(?:[/?#]|$)", link.path) is None:
                return result("unknown", post_id=post_id, reason="รหัสโพสต์ไม่ตรงกับลิงก์ TikTok")
            visible = await video_is_public(url)
            if visible is True:
                return result("posted", post_id=post_id, url=url)
            return result("processing", post_id=post_id, url=url,
                          reason="ยังไม่ยืนยันว่าคลิป TikTok เป็นสาธารณะ กรุณาตรวจในหน้า Posts")
    except accounts.NeedsLogin:
        return result("processing" if previous.get("state") == "processing" else "unknown",
                      post_id=post_id, url=url,
                      reason="เชื่อมบัญชีใหม่เพื่อตรวจผล โดยไม่ต้องส่งคลิปซ้ำ", retryable=False)
    except Exception:
        state = "processing" if previous.get("state") == "processing" else "unknown"
        return result(state, post_id=post_id, url=url,
                      reason="ยังตรวจผลไม่ได้ กรุณาลองตรวจอีกครั้ง โดยไม่ส่งคลิปซ้ำ")
