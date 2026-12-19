"""Hybrid YouTube publisher — browser mints the token ONCE, pure-HTTP uploads MANY (quota-free).

Ties together the two proven pieces:
  • :class:`youtube_capture.YouTubeUploadCapture` — drives a real Studio upload over CDP to MINT
    the createvideo token bundle (BotGuard ``sessionInfo.token`` + attestation). Runs rarely —
    we cache it and re-mint before the TTL lapses, or as soon as YouTube refuses it (measured
    12-09: a token minted 8 hours earlier was refused, so the clock alone is not enough).
  • :class:`youtube_innertube.YouTubeInnertubePublish` — does the actual byte-upload + createvideo
    over PURE HTTP, REPLAYING the cached token. No Data-API quota, no BotGuard fight per upload.

The token bundle is cached per account in a JSON file (same trust posture as the cookie already
stored in accounts.json). On a 401/403, or a createvideo that answers 200 with nothing in it
(:class:`YouTubeTokenRefused`, made no video), we force one re-mint + retry.
PROVEN end-to-end 2026-07-01. [[youtube-innertube-pure-api-spike]]
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import time
from pathlib import Path
from typing import Awaitable, Callable

from .youtube_capture import YouTubeUploadCapture
from .youtube_innertube import (
    NOTE_NOT_PROCESSED,
    VIDEO_STATUS_FAILED,
    YouTubeInnertubeError,
    YouTubeInnertubePublish,
    YouTubeTokenRefused,
)
from .youtube_mint_clip import ensure_mint_clip
from .youtube_session import OnCookie, sign_in_key
from .youtube_wizard import DESCRIPTION_MAX, TITLE_MAX, clean_studio_text

# Re-mint before the server-side ~1–7 day validity lapses (5 days keeps a safety margin while
# amortising the one throwaway mint-draft over many days of HTTP uploads).
TOKEN_TTL_S = 5 * 24 * 3600
# Cap concurrent hybrid uploads to ONE account so a batch of N clips posting at once doesn't hammer
# YouTube (rapid parallel uploads risk server-side throttling / anti-abuse). Excess uploads queue
# and run as slots free up — nothing is dropped. [[youtube-innertube-pure-api-spike]]
MAX_CONCURRENT_UPLOADS = 3
# A mint that failed is not tried again for this long. It can run minutes before giving up, and
# without this every clip in a batch would pay that before falling through to the browser.
MINT_RETRY_AFTER_S = 3600


class YouTubeHybridError(Exception):
    """A hybrid publish couldn't proceed (no token + no way to mint one)."""


class TokenCache:
    """Persist minted token bundles per account (``{account_id: {context, mintedAt}}``) to JSON.
    The context holds a session token — treat like the cookie (local-only, never to the UI)."""

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)

    def _load(self) -> dict:
        with contextlib.suppress(Exception):
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        return {}

    def get(self, account_id: str) -> dict | None:
        entry = self._load().get(account_id)
        return entry if isinstance(entry, dict) and entry.get("context") else None

    def put(self, account_id: str, context: dict, *, now: float | None = None) -> None:
        data = self._load()
        data[account_id] = {"context": context, "mintedAt": now if now is not None else time.time()}
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def is_stale(entry: dict, ttl: float = TOKEN_TTL_S, *, now: float | None = None) -> bool:
    try:
        return ((now if now is not None else time.time()) - float(entry.get("mintedAt", 0))) > ttl
    except (TypeError, ValueError):
        return True


class YouTubeHybridPublish:
    """Cache-aware hybrid publisher. ``capture`` (the CDP minter) may be None on a machine without
    Chrome — then it can only use an already-cached token. ``mint_clip`` is a tiny throwaway video
    the mint uploads (as a private draft) purely to elicit + capture a fresh createvideo token."""

    def __init__(
        self,
        publisher: YouTubeInnertubePublish,
        capture: YouTubeUploadCapture | None,
        cache: TokenCache,
        mint_clip: Path | str,
        *,
        ttl: float = TOKEN_TTL_S,
        max_concurrent: int = MAX_CONCURRENT_UPLOADS,
    ) -> None:
        self._pub = publisher
        self._capture = capture
        self._cache = cache
        self._mint_clip = Path(mint_clip)
        self._ttl = ttl
        # Cap concurrent uploads (excess queue on the semaphore). See MAX_CONCURRENT_UPLOADS.
        self._sema = asyncio.Semaphore(max(1, max_concurrent))
        # Serialize minting: N clips posting AT ONCE (a batch runs siblings concurrently) must NOT
        # each launch a browser to mint. The first caller mints; the rest wait on this lock and then
        # reuse the freshly-cached token. Only the mint is serialized — the HTTP uploads stay
        # concurrent. [[youtube-innertube-pure-api-spike]]
        self._mint_lock = asyncio.Lock()
        self._mint_failed: dict[str, tuple[float, int]] = {}  # account → (when, which sign-in)
        # The mint's Studio renews the session it is opened with, and the copy it was given stops
        # working minutes later (youtube_session). hash(given cookie) → the renewed one, so the
        # upload after a mint, and a clip that queued on the mint holding the old copy, ride it.
        self._renewed: dict[int, str] = {}

    def _current(self, cookie_blob: str) -> str:
        """``cookie_blob`` as the last mint left it (itself when no mint renewed it)."""
        for _ in range(len(self._renewed)):  # a chain of renewals, never a loop
            nxt = self._renewed.get(hash(cookie_blob))
            if nxt is None:
                break
            cookie_blob = nxt
        return cookie_blob

    async def _token(
        self, account_id: str, cookie_blob: str, *, force: bool = False,
        on_cookie: OnCookie | None = None,
    ) -> dict:
        """Return a usable token bundle: the cached one if fresh, else mint a new one via CDP and
        cache it. ``force`` skips the cache (used after a 401/403). Mint is serialized + double-
        checked so concurrent callers mint at most once. A mint's renewed cookies are kept here
        (see :meth:`_current`) and handed to ``on_cookie`` — whether or not the mint worked."""
        entry = None if force else self._cache.get(account_id)
        if entry and not is_stale(entry, self._ttl):
            return entry["context"]
        if self._capture is None:  # can't mint — fall back to a stale cached token if we have one
            if entry and entry.get("context"):
                return entry["context"]
            raise YouTubeHybridError("ไม่มี token ที่ mint ไว้ และเครื่องนี้ mint ไม่ได้ (ไม่มี Chrome)")
        async with self._mint_lock:
            # Double-check under the lock: a concurrent publish may have just minted + cached one.
            if not force:
                entry = self._cache.get(account_id)
                if entry and not is_stale(entry, self._ttl):
                    return entry["context"]
            cookie_blob = self._current(cookie_blob)
            failed_at, failed_sign_in = self._mint_failed.get(account_id, (None, None))
            if (
                failed_at is not None
                and failed_sign_in == hash(sign_in_key(cookie_blob))  # a new login: try
                and time.monotonic() - failed_at < MINT_RETRY_AFTER_S
            ):
                raise YouTubeHybridError("mint token ล้มเมื่อไม่นานนี้ — ใช้ทางเบราว์เซอร์ไปก่อน")
            given = cookie_blob

            def renewed(fresh: str) -> None:
                self._renewed[hash(given)] = fresh
                if on_cookie is not None:
                    on_cookie(fresh)

            try:
                res = await self._capture.capture(
                    cookie_blob, ensure_mint_clip(self._mint_clip), on_cookie=renewed
                )
                ctx = res.get("context") if isinstance(res, dict) else None
                if not ctx:
                    raise YouTubeHybridError("mint token ไม่สำเร็จ (จับ createvideo bundle ไม่ได้)")
            except Exception:
                # Marked on the sign-in, which outlives every renewal of it: a browser that
                # renews it meanwhile (the Studio fallback) is no new login.
                self._mint_failed[account_id] = (time.monotonic(), hash(sign_in_key(given)))
                raise
            self._mint_failed.pop(account_id, None)
            self._cache.put(account_id, ctx)
            return ctx

    async def publish(
        self,
        account_id: str,
        cookie_blob: str,
        media_path: Path | str,
        title: str = "",
        description: str = "",
        *,
        privacy: str = "public",
        scheduled_time: int | None = None,
        on_step: Callable[[str], Awaitable[None]] | None = None,
        on_cookie: OnCookie | None = None,
    ) -> dict:
        """Publish ``media_path`` via the hybrid path. Same ``{ok, posted, url, post_id, note}``
        contract as the other YouTube publishers. Concurrency-capped (``self._sema``) so a batch
        posting at once doesn't hammer YouTube. On a 401/403 or a silently refused token
        (:class:`YouTubeTokenRefused`) forces one re-mint + retry; other errors propagate. A mint run for this call hands the session cookies it
        renewed to ``on_cookie``, and everything after it here rides them."""
        title = clean_studio_text(title, TITLE_MAX)
        description = clean_studio_text(description, DESCRIPTION_MAX)
        res = await self._publish(
            account_id, cookie_blob, media_path, title, description,
            privacy=privacy, scheduled_time=scheduled_time, on_step=on_step, on_cookie=on_cookie,
        )
        # Outside the upload slots: waiting on YouTube's processing needs no upload capacity.
        video_id = str(res.get("post_id") or "")
        if res.get("posted") and video_id and scheduled_time is None:
            status = await self._pub.processing_outcome(self._current(cookie_blob), video_id)
            if status == VIDEO_STATUS_FAILED:
                return {**res, "posted": False, "note": NOTE_NOT_PROCESSED}
        return res

    async def video_state(self, cookie_blob: str, video_id: str) -> dict:
        """What YouTube itself says about ``video_id`` (privacy / status / draftStatus), {} when it no longer lists
        it — YouTubeInnertubePublish.video_state. Raises on an HTTP failure."""
        return await self._pub.video_state(cookie_blob, video_id)

    async def _publish(
        self,
        account_id: str,
        cookie_blob: str,
        media_path: Path | str,
        title: str,
        description: str,
        *,
        privacy: str,
        scheduled_time: int | None,
        on_step: Callable[[str], Awaitable[None]] | None,
        on_cookie: OnCookie | None = None,
    ) -> dict:
        async with self._sema:
            ctx = await self._token(account_id, cookie_blob, on_cookie=on_cookie)
            try:
                return await self._pub.upload_video(
                    self._current(cookie_blob), media_path, ctx, title, description,
                    privacy=privacy, scheduled_time=scheduled_time, is_draft=False, on_step=on_step,
                )
            except YouTubeInnertubeError as e:
                refused = e.status in (401, 403) or isinstance(e, YouTubeTokenRefused)
                if not refused or self._capture is None:
                    raise  # 400/other = payload issue, not a token issue → don't re-mint
                ctx = await self._token(account_id, cookie_blob, force=True, on_cookie=on_cookie)
                return await self._pub.upload_video(
                    self._current(cookie_blob), media_path, ctx, title, description,
                    privacy=privacy, scheduled_time=scheduled_time, is_draft=False, on_step=on_step,
                )
