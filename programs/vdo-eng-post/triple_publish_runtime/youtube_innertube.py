"""YouTube upload via the INTERNAL ``youtubei`` API (cookie auth, NO Data-API quota).

The third YouTube publish surface, next to :mod:`youtube_data_api` (official Data API v3,
quota-walled) and :mod:`youtube_publish` (CDP browser automation). This one replicates what
studio.youtube.com's own web client does — the ``youtubei/v1`` internal endpoints + the
"scotty" resumable upload — authenticated with the account's LOGIN COOKIES (SAPISIDHASH),
NOT an OAuth API key. Because it's the SAME surface the browser uses, it is **not** subject to
the Data API's 10,000-unit/day quota (that quota belongs to ``googleapis.com/youtube/v3``).

⚠️ TWO HONESTY CAVEATS — read before trusting this file:
  1. **Anti-bot is the real wall here, not quota.** youtubei has bot-detection; a headless
     (non-browser) call can be challenged/403'd/flagged (the same fight as grok/labs). This is
     why :meth:`probe` exists — run it FIRST to learn whether headless auth even works before
     investing in the upload path. (grok tried a pure-internal-API path and REVERTED to CDP for
     exactly this reason.)
  2. **The UPLOAD endpoints + payloads below are UNDOCUMENTED and reconstructed — they need
     LIVE VERIFICATION against a real Studio upload (a HAR capture).** Everything marked
     ``# ⚠ VERIFY`` is a best-effort guess. The AUTH (:func:`build_authorization`) and the
     ytcfg harvest (:meth:`fetch_context`) are stable/known-correct and fully tested.

ToS: this drives an undocumented endpoint for accounts the operator controls — same posture as
the rest of this repo (see CLAUDE.md). Personal-tool use only.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import time
import uuid
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import quote

import httpx

log = logging.getLogger("triple_bot.youtube_innertube")

STUDIO_ORIGIN = "https://studio.youtube.com"
STUDIO_URL = "https://studio.youtube.com/"
YOUTUBEI_BASE = "https://studio.youtube.com/youtubei/v1"
# Metadata editor update (VERIFIED live): sets made-for-kids, privacy, schedule + removes the draft
# state. The full publish flow is createvideo(draft) → metadata_update(madeForKids) →
# metadata_update(privacy/schedule). [[youtube-innertube-pure-api-spike]]
METADATA_UPDATE_URL = f"{YOUTUBEI_BASE}/video_manager/metadata_update"
# ⚠ VERIFY: the scotty resumable-upload servlet Studio POSTs the video bytes to. This path is a
# best-effort reconstruction — confirm the exact URL + query from a real upload HAR.
UPLOAD_INIT_URL = "https://upload.youtube.com/upload/studio"
# What get_creator_videos says of a finished upload: UPLOADED while YouTube works on it, then
# PROCESSED, or FAILED for a clip it could not process. Short clips settle within a minute.
VIDEO_STATUS_UPLOADED = "VIDEO_STATUS_UPLOADED"
VIDEO_STATUS_FAILED = "VIDEO_STATUS_FAILED"
PROCESSING_TRIES = 10
PROCESSING_WAIT_S = 6.0
# The row's words for that outcome. Not a failed leg: the post exists, and a re-upload of the same
# file ends the same way.
NOTE_NOT_PROCESSED = "YouTube ประมวลผลคลิปนี้ไม่สำเร็จ (ไฟล์อาจเสีย) — ตรวจไฟล์แล้วโพสต์ใหม่"
REQUEST_TIMEOUT_S = 120.0
# A recent Chrome UA — youtubei correlates the UA with the ytcfg client version; keep them plausible.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class YouTubeInnertubeError(Exception):
    """A youtubei publish/probe failure. ``status`` carries the HTTP code when it was an API
    error (401/403 → the anti-bot / auth wall; the hub can then fall back to CDP)."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status
        # Set when the call that makes a video public (or sets its time) is the one that failed: the video exists,
        # and without a clear refusal (a 4xx) that call may have landed.
        self.video_id = ""


class YouTubeTokenRefused(YouTubeInnertubeError):
    """createvideo refused the minted token without saying so: HTTP 200 whose body holds nothing
    but ``responseContext``. Measured 12-09 on the test channel with a token minted 8 hours earlier
    (well inside the cache's TTL); no video was made, so minting a new token and sending again
    cannot post twice."""


# --------------------------------------------------------------------------------------------
# AUTH — SAPISIDHASH. This is the STABLE, load-bearing part (Google's standard cookie-auth
# scheme). The header proves possession of the SAPISID cookie without sending it. Format:
#   Authorization: SAPISIDHASH <ts>_<sha1(f"{ts} {SAPISID} {origin}")>
# Modern YouTube also sends 1P/3P variants from the __Secure-1PAPISID / __Secure-3PAPISID
# cookies, space-joined. Origin for Studio = https://studio.youtube.com.
# --------------------------------------------------------------------------------------------
def parse_cookies(blob: str) -> dict[str, str]:
    """Turn a saved cookie blob into a ``{name: value}`` map. Accepts the 'Cookie Exporter'
    JSON array (``[{name,value,...}]``) or a plain ``k=v; k=v`` header string."""
    text = (blob or "").strip()
    if not text:
        return {}
    if text.startswith("["):
        try:
            items = json.loads(text)
        except (ValueError, TypeError):
            return {}
        out: dict[str, str] = {}
        for c in items if isinstance(items, list) else []:
            if isinstance(c, dict) and c.get("name"):
                out[str(c["name"])] = str(c.get("value", ""))
        return out
    out = {}
    for part in text.split(";"):
        if "=" in part:
            k, _, v = part.strip().partition("=")
            if k:
                out[k] = v
    return out


def _hash(secret: str, origin: str, ts: int) -> str:
    return hashlib.sha1(f"{ts} {secret} {origin}".encode("utf-8")).hexdigest()


def build_authorization(
    cookies: dict[str, str], origin: str = STUDIO_ORIGIN, now: int | None = None
) -> str:
    """Build the ``Authorization: SAPISIDHASH …`` header from login cookies. Emits the 1P/3P
    variants when those cookies are present (modern YouTube). Raises if no SAPISID is available
    (not logged in). ``now`` is injectable for deterministic tests."""
    ts = int(now if now is not None else time.time())
    sapisid = cookies.get("SAPISID") or cookies.get("__Secure-3PAPISID")
    if not sapisid:
        raise YouTubeInnertubeError("cookie ไม่มี SAPISID — ล็อกอิน YouTube ใหม่", status=401)
    parts = [f"SAPISIDHASH {ts}_{_hash(sapisid, origin, ts)}"]
    p1 = cookies.get("__Secure-1PAPISID")
    if p1:
        parts.append(f"SAPISID1PHASH {ts}_{_hash(p1, origin, ts)}")
    p3 = cookies.get("__Secure-3PAPISID")
    if p3:
        parts.append(f"SAPISID3PHASH {ts}_{_hash(p3, origin, ts)}")
    return " ".join(parts)


def _cookie_header(cookies: dict[str, str]) -> str:
    return "; ".join(f"{k}={v}" for k, v in cookies.items())


# --------------------------------------------------------------------------------------------
# createvideo body — matches the REAL captured payload structure (from the operator's HAR), so
# the HYBRID (browser mints the token bundle → we POST createvideo over HTTP) sends exactly what
# Studio sends. The load-bearing anti-bot part is ``context`` (the minted bundle: it carries
# ``context.request.sessionInfo.token`` + the BotGuard attestation). We inject that VERBATIM and
# only swap our own resourceId / frontendUploadId / metadata. [[youtube-innertube-pure-api-spike]]
# --------------------------------------------------------------------------------------------
_PRIVACY_ENUM = {"public": "PUBLIC", "private": "PRIVATE", "unlisted": "UNLISTED"}


def generate_frontend_upload_id() -> str:
    """A fresh client-side upload id, matching Studio's format ``innertube_studio:<UUID>:0``."""
    return f"innertube_studio:{str(uuid.uuid4()).upper()}:0"


def build_createvideo_body(
    channel_id: str,
    scotty_resource_id: str,
    frontend_upload_id: str,
    title: str,
    description: str,
    privacy: str,
    context_bundle: dict,
    *,
    scheduled_time: int | None = None,
    is_draft: bool = False,
) -> dict:
    """Assemble the ``createvideo`` request body (mirrors the captured real payload).

    ``context_bundle`` is the minted ``context`` object (client + request{token,attestation} +
    user) captured from a live browser createvideo — injected verbatim because it holds the
    BotGuard-derived session token the server enforces. Scheduling forces PRIVATE + a
    ``scheduledPublishing`` (field name still ``# ⚠ VERIFY`` against a scheduled-upload HAR)."""
    privacy_enum = _PRIVACY_ENUM.get(privacy, "PUBLIC")
    if scheduled_time is not None or is_draft:
        privacy_enum = "PRIVATE"  # a scheduled video / draft must be private (else INVALID_ARGUMENT)
    initial: dict = {
        "title": {"newTitle": (title or "Video")[:100]},
        "privacy": {"newPrivacy": privacy_enum},
    }
    if description:
        initial["description"] = {"newDescription": description}
    if is_draft:
        initial["draftState"] = {"isDraft": True}
    if scheduled_time is not None:
        initial["scheduledPublishing"] = {"set": {"timeSec": str(int(scheduled_time))}}  # ⚠ VERIFY
    return {
        "channelId": channel_id,
        "resourceId": {"scottyResourceId": {"id": scotty_resource_id}},
        "frontendUploadId": frontend_upload_id,
        "initialMetadata": initial,
        "contentLevelProtection": {"enableRequiresContentLevelProtection": False},
        "context": context_bundle,  # ← the minted token bundle (BotGuard sessionInfo.token lives here)
        "presumedShort": False,
    }


def _extract_scotty_id(body: dict) -> str:
    """Pull the scottyResourceId out of the scotty finalize response. ⚠ VERIFY the exact nesting
    against a real finalize response — several plausible shapes are tried."""
    if not isinstance(body, dict):
        return ""
    return str(
        (((body.get("resourceId") or {}).get("scottyResourceId") or {}).get("id"))
        or ((body.get("scottyResourceId") or {}).get("id") if isinstance(body.get("scottyResourceId"), dict) else body.get("scottyResourceId"))
        or body.get("encryptedBlobId")
        or ""
    )


# ytcfg extractor — pulls the constants the youtubei calls need out of the Studio SPA shell.
_YTCFG_RE = re.compile(r"ytcfg\.set\(\s*(\{.*?\})\s*\)\s*;", re.DOTALL)
_KV_RES = {
    "api_key": re.compile(r'"INNERTUBE_API_KEY"\s*:\s*"([^"]+)"'),
    "client_version": re.compile(r'"INNERTUBE_CONTEXT_CLIENT_VERSION"\s*:\s*"([^"]+)"'),
    "visitor": re.compile(r'"VISITOR_DATA"\s*:\s*"([^"]+)"'),
    "delegated": re.compile(r'"DELEGATED_SESSION_ID"\s*:\s*"([^"]+)"'),
    "channel_id": re.compile(r'"CHANNEL_ID"\s*:\s*"([^"]+)"'),
    "logged_in": re.compile(r'"LOGGED_IN"\s*:\s*(true|false)'),
}


class YouTubeInnertubePublish:
    """youtubei internal-API uploader (cookie account). ``transport`` is injected in tests."""

    def __init__(
        self, *, timeout: float = REQUEST_TIMEOUT_S, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._timeout = timeout
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self._timeout, transport=self._transport, follow_redirects=True
        )

    def _headers(self, cookies: dict[str, str], *, json_body: bool = True) -> dict[str, str]:
        """Common headers for a youtubei call: SAPISIDHASH auth + cookies + the origin echoes +
        the visitor/authuser hints that keep the request looking like the real web client."""
        h = {
            "Authorization": build_authorization(cookies),
            "Cookie": _cookie_header(cookies),
            "Origin": STUDIO_ORIGIN,
            "X-Origin": STUDIO_ORIGIN,
            "Referer": STUDIO_URL,
            "User-Agent": USER_AGENT,
            "X-Goog-AuthUser": "0",
        }
        if json_body:
            h["Content-Type"] = "application/json"
        return h

    async def fetch_context(self, cookie_blob: str) -> dict:
        """GET the Studio shell and harvest ytcfg (INNERTUBE_API_KEY, client version, visitor id,
        delegated session id, channel id, LOGGED_IN). Raises if not logged in / no ytcfg. This is
        also the cheapest auth check — a valid cookie set returns a logged-in ytcfg. STABLE."""
        cookies = parse_cookies(cookie_blob)
        if not cookies:
            raise YouTubeInnertubeError("บัญชี YouTube ไม่มีคุกกี้ที่ใช้ได้", status=401)
        async with self._client() as client:
            try:
                r = await client.get(
                    STUDIO_URL,
                    headers={"Cookie": _cookie_header(cookies), "User-Agent": USER_AGENT},
                )
            except httpx.HTTPError as e:
                raise YouTubeInnertubeError(f"เปิดหน้า Studio ไม่สำเร็จ: {e}") from e
        html = r.text or ""
        ctx = self._extract_ytcfg(html)
        if not ctx.get("api_key"):
            raise YouTubeInnertubeError(
                "อ่าน ytcfg ไม่ได้ (อาจถูกเด้งไปหน้า login / คุกกี้หมดอายุ)", status=r.status_code
            )
        if ctx.get("logged_in") is False:
            raise YouTubeInnertubeError("คุกกี้ไม่ได้ล็อกอิน — ล็อกอิน YouTube ใหม่", status=401)
        ctx["cookies"] = cookies
        return ctx

    @staticmethod
    def _extract_ytcfg(html: str) -> dict:
        out: dict = {}
        for key, rx in _KV_RES.items():
            m = rx.search(html)
            if m:
                val = m.group(1)
                out[key] = (val == "true") if key == "logged_in" else val
        return out

    def _innertube_context(self, ctx: dict) -> dict:
        """The ``context`` envelope every youtubei call wraps its body in."""
        client = {"clientName": "WEB_CREATOR", "clientVersion": ctx.get("client_version") or "1.0"}
        if ctx.get("visitor"):
            client["visitorData"] = ctx["visitor"]
        body: dict = {"context": {"client": client}}
        if ctx.get("delegated"):
            body["context"]["user"] = {"onBehalfOfUser": ctx["delegated"]}
        return body

    async def probe(self, cookie_blob: str) -> dict:
        """THE ANTI-BOT SPIKE — run this FIRST. Harvests ytcfg (proves cookie→page auth), then
        makes ONE authenticated youtubei read (``get_creator_channels``) to prove the internal API
        accepts our headless SAPISIDHASH. Returns ``{ok, stage, status, channelId, note}`` — never
        raises, so a caller can branch on the result. ``ok=True`` == headless youtubei works →
        the upload path is worth finishing; ``ok=False`` with status 401/403 == the anti-bot/auth
        wall (fall back to CDP, like grok)."""
        try:
            ctx = await self.fetch_context(cookie_blob)
        except YouTubeInnertubeError as e:
            return {"ok": False, "stage": "ytcfg", "status": e.status, "note": str(e)}
        cookies = ctx["cookies"]
        body = self._innertube_context(ctx)
        # get_creator_channels: a cheap authenticated Studio read. If SAPISIDHASH is accepted and
        # no bot-challenge fires, this returns the channel list.
        url = f"{YOUTUBEI_BASE}/creator/get_creator_channels"
        payload = {**body, "channelIds": [ctx.get("channel_id")] if ctx.get("channel_id") else [],
                   "mask": {"channelId": True, "title": True}}
        try:
            async with self._client() as client:
                r = await client.post(
                    url, params={"alt": "json"},  # Studio youtubei auths via SAPISIDHASH, no key=
                    headers=self._headers(cookies), json=payload,
                )
        except httpx.HTTPError as e:
            return {"ok": False, "stage": "youtubei", "status": None, "note": f"เชื่อมต่อไม่ได้: {e}"}
        ok = r.status_code == 200 and b"error" not in r.content[:200].lower()
        note = (
            "headless youtubei ผ่าน ✓ — ทำ upload path ต่อได้"
            if ok
            else f"youtubei ตอบ {r.status_code} (น่าจะ anti-bot/auth wall — พิจารณา fallback CDP)"
        )
        return {
            "ok": ok, "stage": "youtubei", "status": r.status_code,
            "channelId": ctx.get("channel_id"), "clientVersion": ctx.get("client_version"),
            "loggedIn": ctx.get("logged_in"), "note": note,
        }

    async def channel_info(self, cookie_blob: str) -> dict:
        """Fetch the authenticated channel's real name + subscriber count via youtubei (cookie
        auth) — backs the account label. Returns ``{name, subscribers, channelId, thumbnail}``
        (``subscribers`` may be None). Raises :class:`YouTubeInnertubeError` on failure.
        VERIFIED live: get_creator_channels + a ``metric`` mask returns title + subscriberCount.
        [[youtube-innertube-pure-api-spike]]"""
        ctx = await self.fetch_context(cookie_blob)
        cookies = ctx["cookies"]
        ch = ctx.get("channel_id")
        payload = {
            **self._innertube_context(ctx),
            "channelIds": [ch] if ch else [],
            "mask": {"channelId": True, "title": True, "metric": {"all": True},
                     "thumbnailDetails": {"all": True}},
        }
        async with self._client() as client:
            r = await client.post(
                f"{YOUTUBEI_BASE}/creator/get_creator_channels",
                params={"alt": "json"}, headers=self._headers(cookies), json=payload,
            )
        if r.status_code != 200:
            raise YouTubeInnertubeError(
                f"get_creator_channels HTTP {r.status_code}", status=r.status_code
            )
        data = r.json() if r.content else {}
        chans = data.get("channels") if isinstance(data, dict) else None
        if not chans:
            raise YouTubeInnertubeError("ไม่พบช่องในบัญชีนี้")
        first = chans[0] if isinstance(chans[0], dict) else {}
        subs = None
        with contextlib.suppress(TypeError, ValueError):
            raw = (first.get("metric") or {}).get("subscriberCount")
            subs = int(raw) if raw is not None else None
        thumbs = (first.get("thumbnailDetails") or {}).get("thumbnails") or []
        thumb = str(thumbs[-1].get("url") or "") if thumbs else ""
        return {
            "name": str(first.get("title") or ""), "subscribers": subs,
            "channelId": str(first.get("channelId") or ch or ""), "thumbnail": thumb,
        }

    async def video_state(self, cookie_blob: str, video_id: str) -> dict:
        """What YouTube itself says about ``video_id``: ``{privacy, status, draftStatus}`` with
        the API's enums (VIDEO_PRIVACY_PUBLIC, VIDEO_STATUS_PROCESSED, …), {} when it does not
        list it. The one reading that does not depend on a page. Raises on an HTTP failure."""
        ctx = await self.fetch_context(cookie_blob)
        payload = {
            **self._innertube_context(ctx),
            "videoIds": [video_id],
            "mask": {"videoId": True, "privacy": True, "status": True, "draftStatus": True},
            "criticalRead": True,
        }
        async with self._client() as client:
            r = await client.post(
                f"{YOUTUBEI_BASE}/creator/get_creator_videos",
                params={"alt": "json"}, headers=self._headers(ctx["cookies"]), json=payload,
            )
        if r.status_code != 200:
            raise YouTubeInnertubeError(
                f"get_creator_videos HTTP {r.status_code}", status=r.status_code
            )
        videos = (r.json() if r.content else {}).get("videos") or []
        return videos[0] if videos and isinstance(videos[0], dict) else {}

    async def processing_outcome(
        self, cookie_blob: str, video_id: str, *,
        tries: int = PROCESSING_TRIES, wait_s: float = PROCESSING_WAIT_S,
    ) -> str:
        """The video's status once YouTube is done with it, or the last one read when it is still
        working ('' when it could not be read at all). A clip YouTube cannot process is only known
        here: Publish takes it first, and "Processing abandoned" comes ~35 s later (measured)."""
        status = ""
        for attempt in range(tries):
            with contextlib.suppress(Exception):
                status = str((await self.video_state(cookie_blob, video_id)).get("status") or "")
            if status and status != VIDEO_STATUS_UPLOADED:
                break
            if attempt < tries - 1:
                await asyncio.sleep(wait_s)
        return status

    async def upload_video(
        self,
        cookie_blob: str,
        media_path: Path | str,
        context_bundle: dict,
        title: str = "",
        description: str = "",
        *,
        privacy: str = "public",
        scheduled_time: int | None = None,
        is_draft: bool = False,
        made_for_kids: bool = False,
        on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> dict:
        """HYBRID upload — the quota-free path. Scotty byte-upload (cookie-auth, NO BotGuard) +
        ``createvideo`` using a ``context_bundle`` MINTED FROM A REAL BROWSER (it carries
        ``context.request.sessionInfo.token`` + the BotGuard attestation the server enforces).
        Same result contract as the Data-API publisher.

        ``context_bundle`` is REQUIRED (createvideo is BotGuard-gated, so a pure-HTTP client can't
        forge it — the browser mints it once, valid ~1–7 days, and we replay it over HTTP for many
        uploads). Get one via :meth:`mint_token_bundle_via_cdp` or ``youtube_hybrid_probe.py``.
        [[youtube-innertube-pure-api-spike]]"""
        if not isinstance(context_bundle, dict) or not context_bundle.get("request"):
            raise YouTubeInnertubeError(
                "ต้องมี context bundle (token ที่ mint จากเบราว์เซอร์) — createvideo ถูก BotGuard บังคับ",
                status=401,
            )
        media_path = Path(media_path)
        if not media_path.is_file():
            raise YouTubeInnertubeError(f"ไม่พบไฟล์สื่อ: {media_path}")
        data = await asyncio.to_thread(media_path.read_bytes)
        if not data:
            raise YouTubeInnertubeError("ไฟล์สื่อว่างเปล่า")
        await self._narrate(on_step, "อ่านค่า Studio (ytcfg)…")
        ctx = await self.fetch_context(cookie_blob)
        cookies = ctx["cookies"]
        channel_id = (
            (context_bundle.get("user") or {}).get("delegationContext", {}).get("externalChannelId")
            or ctx.get("channel_id")
            or ""
        )
        await self._narrate(on_step, "อัปโหลดไฟล์ (scotty resumable)…")
        # The frontendUploadId is generated FIRST and shared: scotty START carries it in its body,
        # and createvideo references the SAME id (that's how YouTube ties the bytes to the video).
        frontend_id = generate_frontend_upload_id()
        scotty_id = await self._scotty_upload(cookies, data, media_path.name, frontend_id)
        # createvideo ALWAYS creates a private DRAFT (matches the browser). made-for-kids + the real
        # privacy/schedule are then applied via metadata_update calls (verified against a live HAR).
        body = build_createvideo_body(
            channel_id, scotty_id, frontend_id, title, description, "private", context_bundle,
            is_draft=True,
        )
        await self._narrate(on_step, "สร้างวิดีโอ (createvideo draft)…")
        video_id = await self._create_video(cookies, body)
        # 1) made-for-kids declaration (COPPA) — always set (default = NOT made for kids).
        await self._narrate(on_step, "ตั้ง Made for Kids…")
        await self._metadata_update(cookies, context_bundle, video_id, {
            "madeForKids": {
                "operation": "MDE_MADE_FOR_KIDS_UPDATE_OPERATION_SET",
                "newMfk": "MDE_MADE_FOR_KIDS_TYPE_MFK" if made_for_kids else "MDE_MADE_FOR_KIDS_TYPE_NOT_MFK",
            }
        })
        scheduled = scheduled_time is not None
        if is_draft:  # leave it as a private draft (no publish/schedule step)
            note, published = "บันทึกเป็น draft (private) แล้ว", False
        else:
            # 2) take it live: publish now, or schedule (private until publishAt).
            await self._narrate(on_step, "ตั้งเวลาโพสต์…" if scheduled else "เผยแพร่…")
            try:
                await self._publish_or_schedule(cookies, context_bundle, video_id, privacy, scheduled_time)
            except YouTubeInnertubeError as e:
                e.video_id = video_id
                raise
            published = not scheduled
            note = "ตั้งเวลาโพสต์แล้ว" if scheduled else "เผยแพร่ผ่าน youtubei (hybrid) แล้ว"
        return {
            "ok": True, "posted": published, "confirmed": False,
            "url": f"https://www.youtube.com/watch?v={video_id}" if video_id else "",
            "post_id": video_id, "videoId": video_id, "note": note,
        }

    async def _metadata_update(self, cookies: dict, context_bundle: dict, video_id: str, fields: dict) -> dict:
        """POST ``video_manager/metadata_update`` with ``fields`` (madeForKids / privacyState /
        scheduledPublishing / draftState). VERIFIED against a live HAR: the token bundle's BotGuard
        attestation goes at the TOP LEVEL here (unlike createvideo, which nests it in
        ``context.request``). [[youtube-innertube-pure-api-spike]]"""
        body = {
            "encryptedVideoId": video_id,
            "flowType": "MDE_FLOW_TYPE_UPLOAD",
            "context": context_bundle,
            **fields,
        }
        att = (context_bundle.get("request") or {}).get("attestationResponseData")
        if att:
            body["attestationResponseData"] = att
        async with self._client() as client:
            r = await client.post(
                METADATA_UPDATE_URL, params={"alt": "json"}, headers=self._headers(cookies), json=body
            )
        if r.status_code >= 400:
            raise YouTubeInnertubeError(
                f"metadata_update: HTTP {r.status_code} — {r.text[:200]}", status=r.status_code
            )
        return r.json() if r.content else {}

    async def _publish_or_schedule(
        self, cookies: dict, context_bundle: dict, video_id: str, privacy: str, scheduled_time: int | None
    ) -> None:
        """Take the draft live: publish NOW (privacyState) or SCHEDULE (scheduledPublishing, private
        until publishAt). Removes the draft state either way."""
        privacy_enum = _PRIVACY_ENUM.get(privacy, "PUBLIC")
        remove_draft = {"draftState": {"operation": "MDE_DRAFT_STATE_UPDATE_OPERATION_REMOVE_DRAFT_STATE"}}
        if scheduled_time is not None:
            fields = {
                "privacyState": {"newPrivacy": "PRIVATE"},
                "scheduledPublishing": {"set": {"timeSec": str(int(scheduled_time)), "privacy": privacy_enum}},
                **remove_draft,
            }
        else:
            fields = {"privacyState": {"newPrivacy": privacy_enum}, **remove_draft}
        await self._metadata_update(cookies, context_bundle, video_id, fields)

    async def _scotty_upload(self, cookies: dict, data: bytes, filename: str, frontend_upload_id: str) -> str:
        """Resumable byte upload to scotty. COOKIE-AUTH ONLY (matches the real capture — no
        Authorization header, no BotGuard). START → x-goog-upload-url → upload+finalize →
        scottyResourceId. The START url + the id field in the finalize response are ``# ⚠ VERIFY``
        (pin from a real HAR / the CDP capture)."""
        base = {
            "Cookie": _cookie_header(cookies),
            "Origin": STUDIO_ORIGIN,
            "Referer": STUDIO_URL,
            "User-Agent": USER_AGENT,
        }
        fname = quote(filename or "video.mp4")
        # VERIFIED against a live CDP capture: START body is JSON {frontendUploadId} (labelled
        # form-urlencoded), NOT empty — the missing body was the REJECTED_INVALID_REQUEST cause.
        start_body = json.dumps({"frontendUploadId": frontend_upload_id})
        async with self._client() as client:
            start = await client.post(
                f"{UPLOAD_INIT_URL}?authuser=0",
                headers={
                    **base,
                    "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                    "x-goog-upload-command": "start",
                    "x-goog-upload-protocol": "resumable",
                    "x-goog-upload-file-name": fname,
                    "x-goog-upload-header-content-length": str(len(data)),
                },
                content=start_body.encode("utf-8"),
            )
            if start.status_code >= 400:
                raise YouTubeInnertubeError(
                    f"scotty start: HTTP {start.status_code} — {start.text[:200]}",
                    status=start.status_code,
                )
            upload_url = start.headers.get("x-goog-upload-url")
            if not upload_url:
                raise YouTubeInnertubeError("scotty ไม่คืน x-goog-upload-url (ตรวจ start URL กับ HAR)")
            fin = await client.post(
                upload_url,
                headers={
                    **base,
                    "x-goog-upload-command": "upload, finalize",
                    "x-goog-upload-file-name": fname,
                    "x-goog-upload-offset": "0",
                    "Content-Type": "application/x-www-form-urlencoded;charset=utf-8",
                },
                content=data,
            )
            if fin.status_code >= 400:
                raise YouTubeInnertubeError(
                    f"scotty upload: HTTP {fin.status_code}", status=fin.status_code
                )
            try:
                body = fin.json()
            except ValueError:
                body = {}
            rid = _extract_scotty_id(body)
            if not rid:
                raise YouTubeInnertubeError(
                    "หา scottyResourceId จาก finalize ไม่เจอ (ตรวจ response กับ HAR/CDP capture)"
                )
            return rid

    async def post_createvideo(self, cookie_blob: str, body: dict) -> str:
        """Replay a full ``createvideo`` body VERBATIM over HTTP (experiment #2a — isolates whether
        a browser-minted token bundle is accepted, no scotty upload needed). Returns the videoId, or
        raises with the HTTP status (401/403 = token rejected → hybrid won't work). The account
        cookies supply SAPISIDHASH; the token/attestation come from ``body.context.request``."""
        cookies = parse_cookies(cookie_blob)
        if not cookies:
            raise YouTubeInnertubeError("บัญชีไม่มีคุกกี้ที่ใช้ได้", status=401)
        return await self._create_video(cookies, body)

    async def _create_video(self, cookies: dict, body: dict) -> str:
        """POST the prebuilt createvideo body (with the minted token bundle). Returns the top-level
        ``videoId``. Studio youtubei auth = SAPISIDHASH + cookies; the URL uses ``?alt=json`` only
        (no ``key=``, per the real capture)."""
        url = f"{YOUTUBEI_BASE}/upload/createvideo"
        async with self._client() as client:
            r = await client.post(
                url, params={"alt": "json"}, headers=self._headers(cookies), json=body
            )
        if r.status_code >= 400:
            raise YouTubeInnertubeError(
                f"createvideo: HTTP {r.status_code} — {r.text[:300]}", status=r.status_code
            )
        try:
            data = r.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise YouTubeInnertubeError(
                f"createvideo ไม่คืน videoId — {r.text[:200]}", status=r.status_code
            )
        vid = data.get("videoId") or (
            ((data.get("contents") or {}).get("uploadFeedbackItemRenderer") or {})
            .get("id", {})
            .get("videoId")
        )
        if vid:
            return str(vid)
        if set(data) <= {"responseContext"}:
            raise YouTubeTokenRefused(
                "YouTube ไม่รับ token อัปโหลด (createvideo ตอบกลับว่าง ไม่มี videoId)",
                status=r.status_code,
            )
        raise YouTubeInnertubeError(
            f"createvideo ไม่คืน videoId — {str(data)[:200]}", status=r.status_code
        )

    async def mint_token_bundle_via_cdp(self, cookie_blob: str) -> dict:  # noqa: ARG002
        """⚠ NOT IMPLEMENTED YET (experiment #3). Drive a real Studio upload over CDP, intercept the
        outgoing ``createvideo`` request via ``Network.enable``, and return its ``context`` object
        (the reusable token bundle) — so the hybrid needs a browser only ~once/day. Until built, get
        the bundle manually (``youtube_hybrid_probe.py`` explains how). [[youtube-innertube-pure-api-spike]]"""
        raise YouTubeInnertubeError(
            "mint_token_bundle_via_cdp ยังไม่ทำ (experiment #3) — ใช้ youtube_hybrid_probe.py หา bundle ก่อน"
        )

    @staticmethod
    async def _narrate(on_step: Callable[[str], Awaitable[None]] | None, msg: str) -> None:
        if on_step is not None:
            with contextlib.suppress(Exception):
                await on_step(msg)
