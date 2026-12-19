"""CDP network TAP — drive ONE real Studio upload and record the youtubei/scotty flow.

The engine behind experiment #3 (auto-mint) AND the tool that closes MODE B's `# ⚠ VERIFY` gaps:
it launches a real Chrome with the account's cookies, attaches a clip so Studio fires its own
``createvideo`` (real browser → BotGuard passes for free), and captures:
  • the ``createvideo`` request BODY → its ``context`` object = the reusable token bundle
    (``sessionInfo.token`` + attestation), valid ~1–7 days → replay over pure HTTP for many uploads.
    We intercept createvideo via the CDP ``Fetch`` domain and **ABORT it once the body is read**, so
    the throwaway mint upload never becomes a video on the channel (no leftover "Processing
    abandoned" draft to delete). Best-effort: if Fetch can't intercept we fall back to the passive
    ``Network`` tap and let createvideo complete (a private draft is left, the pre-fix behaviour).
  • every ``upload.youtube.com`` (scotty) request URL + headers → pins the resumable start/finalize
    flow so :mod:`youtube_innertube`'s MODE B can be finished.

Cookies + Authorization headers are REDACTED in the dumped capture (safe to share, unlike a raw
HAR). Reuses the proven launch/attach plumbing from :mod:`youtube_publish` /
:mod:`cdp_login`. [[youtube-innertube-pure-api-spike]]
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import subprocess
import time
from pathlib import Path
from typing import Awaitable, Callable

import httpx
import websockets

from .launcher import popen_chrome
from .cdp_login import (
    LAUNCH_ATTEMPTS,
    LAUNCH_TIMEOUT_S,
    _free_port,
    _kill_tree,
    _spawn_kwargs,
    _sweep_stale,
)
from .cdp_publish import cookie_blob_to_cdp
from .chrome_clean_exit import HIDE_CRASH_RESTORE_BUBBLE, mark_exited_cleanly
from .youtube_session import OnCookie, forget_youtube, read_back

log = logging.getLogger("triple_bot.youtube_capture")

# youtube.com/upload redirects to the Studio upload dialog; attaching a file triggers createvideo.
UPLOAD_URL = "https://www.youtube.com/upload?persist_gl=1&gl=US&persist_hl=1&hl=en"
# CDP Fetch pattern: intercept ONLY createvideo (so we can abort it after reading the token bundle —
# nothing else is paused, so the rest of the upload flows normally).
CREATEVIDEO_URL_PAT = "*upload/createvideo*"
CAPTURE_PROFILE_NAME = "youtube-capture-profile"
FILE_INPUT_SEL = "input[type=file]"
ATTACH_TIMEOUT_S = 15
STAGE_TIMEOUT_S = 120
CAPTURE_TIMEOUT_S = 180  # wait this long after attach for createvideo to fire
POLL_S = 1.0
# Request headers we NEVER keep in a dumped capture (full account credentials / fingerprint).
_REDACT = {"cookie", "authorization", "x-goog-authuser", "x-client-data", "x-goog-visitor-id"}


class YouTubeCaptureError(Exception):
    """The capture run failed (no Chrome, upload dialog never mounted, createvideo never seen)."""


def _redact_headers(h: dict | None) -> dict:
    return {k: ("<redacted>" if k.lower() in _REDACT else v) for k, v in (h or {}).items()}


def extract_capture(
    events: list[dict], post_map: dict[str, str],
    extra_info: list[dict] | None = None, scotty_post: dict[str, str] | None = None,
) -> dict:
    """PURE (unit-tested): from collected ``Network.requestWillBeSent`` param dicts + a
    requestId→postData map, pull the createvideo ``context`` bundle + the redacted scotty requests.
    ``extra_info`` (``requestWillBeSentExtraInfo`` params) supplies the FULL wire headers, and
    ``scotty_post`` the scotty request bodies — both needed to replicate the picky scotty START.

    Returns ``{context, channelId, createvideo:{url,headers}, scotty:[{url,method,headers,postData}]}``.
    ``context`` is None if createvideo's body wasn't captured."""
    extra = {e.get("requestId", ""): (e.get("headers") or {}) for e in (extra_info or [])}
    spost = scotty_post or {}
    out: dict = {"context": None, "channelId": None, "createvideo": None, "scotty": []}
    for p in events:
        req = p.get("request", {}) if isinstance(p, dict) else {}
        rid = p.get("requestId", "")
        url = req.get("url", "")
        if "createvideo" in url:
            pd = post_map.get(rid)
            out["createvideo"] = {"url": url, "headers": _redact_headers(req.get("headers"))}
            if pd:
                with contextlib.suppress(ValueError, TypeError):
                    body = json.loads(pd)
                    out["context"] = body.get("context")
                    out["channelId"] = body.get("channelId")
        elif "upload.youtube.com" in url:
            merged = {**(req.get("headers") or {}), **extra.get(rid, {})}
            out["scotty"].append({
                "url": url, "method": req.get("method"),
                "headers": _redact_headers(merged), "postData": spost.get(rid),
            })
    return out


def merge_intercepted_body(cap: dict, body: str | None) -> dict:
    """Fold a Fetch-intercepted ``createvideo`` body into the capture dict. When createvideo is
    aborted (so no channel video is created), its body never reaches the passive ``Network`` tap, so
    its ``context`` bundle + channelId are merged in here from the intercepted body instead. No-op if
    there's no body or the passive tap already resolved a context. PURE (unit-tested)."""
    if not body or cap.get("context") is not None:
        return cap
    with contextlib.suppress(ValueError, TypeError):
        parsed = json.loads(body)
        if isinstance(parsed, dict):
            cap["context"] = parsed.get("context")
            cap["channelId"] = cap.get("channelId") or parsed.get("channelId")
    return cap


class _Tap:
    """A tiny event-aware CDP connection: matches command responses by id AND buffers events
    (the shared ``cdp_publish._Conn`` drops events, which is exactly what we need to keep here)."""

    def __init__(self, ws: "websockets.WebSocketClientProtocol") -> None:
        self._ws = ws
        self._id = 0
        self._events: list[dict] = []
        self._pending: dict[int, asyncio.Future] = {}
        self._task = asyncio.ensure_future(self._recv_loop())

    async def _recv_loop(self) -> None:
        with contextlib.suppress(Exception):
            async for raw in self._ws:
                msg = json.loads(raw)
                mid = msg.get("id")
                if mid is not None and mid in self._pending:
                    fut = self._pending.pop(mid)
                    if not fut.done():
                        fut.set_result(msg)
                elif msg.get("method"):
                    self._events.append(msg)

    async def cmd(self, method: str, params: dict | None = None, *, session_id: str | None = None,
                  timeout: float = 30.0) -> dict:
        self._id += 1
        mid = self._id
        payload: dict = {"id": mid, "method": method, "params": params or {}}
        if session_id:
            payload["sessionId"] = session_id
        fut: asyncio.Future = asyncio.get_event_loop().create_future()
        self._pending[mid] = fut
        await self._ws.send(json.dumps(payload))
        msg = await asyncio.wait_for(fut, timeout)
        if "error" in msg:
            raise YouTubeCaptureError(str(msg["error"]))
        return msg.get("result", {})

    def request_events(self) -> list[dict]:
        """The ``params`` of every ``Network.requestWillBeSent`` seen so far."""
        return [m.get("params", {}) for m in self._events if m.get("method") == "Network.requestWillBeSent"]

    def extra_info(self) -> list[dict]:
        """The ``params`` of every ``Network.requestWillBeSentExtraInfo`` — the FULL wire headers."""
        return [m.get("params", {}) for m in self._events if m.get("method") == "Network.requestWillBeSentExtraInfo"]

    def paused_events(self) -> list[dict]:
        """The ``params`` of every ``Fetch.requestPaused`` — a request held at the Request stage so
        we can read its body then abort/continue it."""
        return [m.get("params", {}) for m in self._events if m.get("method") == "Fetch.requestPaused"]

    def close(self) -> None:
        self._task.cancel()


class YouTubeUploadCapture:
    """Drives one real Studio upload over CDP and taps the network (see module docstring)."""

    def __init__(self, chrome_path: str, profiles_root: Path) -> None:
        self._chrome = chrome_path
        self._profiles_root = Path(profiles_root)
        _sweep_stale(self._profiles_root)

    async def capture(
        self, cookie_blob: str, media_path: Path | str,
        on_step: Callable[[str], Awaitable[None]] | None = None,
        *,
        on_cookie: OnCookie | None = None,
    ) -> dict:
        """Launch → inject cookies → attach ``media_path`` → capture createvideo + scotty. Returns
        the :func:`extract_capture` dict (``context`` = the reusable token bundle). Studio renews
        the session it was opened with: whatever happens, the renewed cookies go to ``on_cookie``
        before Chrome is killed (:mod:`youtube_session`)."""
        cookies = cookie_blob_to_cdp(cookie_blob)
        if not cookies:
            raise YouTubeCaptureError("บัญชี YouTube ไม่มีคุกกี้ที่ใช้ได้")
        media_path = Path(media_path)
        if not media_path.is_file():
            raise YouTubeCaptureError(f"ไม่พบไฟล์สื่อ: {media_path}")
        profile = self._profiles_root / CAPTURE_PROFILE_NAME
        last: Exception | None = None
        for _ in range(LAUNCH_ATTEMPTS):
            port = _free_port()
            proc = await asyncio.to_thread(self._launch, profile, port)
            try:
                ws_url = await self._browser_ws(port)
            except YouTubeCaptureError as e:
                last = e
                await asyncio.to_thread(_kill_tree, proc)
                continue
            cleared = False
            try:
                cleared = await forget_youtube(ws_url)  # the profile is shared by every channel
                return await self._capture(ws_url, cookies, media_path, on_step)
            finally:
                try:
                    if cleared:
                        await read_back(ws_url, cookies, on_cookie)
                finally:
                    await asyncio.to_thread(_kill_tree, proc)
        raise last or YouTubeCaptureError("เปิดเบราว์เซอร์ดีบักไม่สำเร็จ")

    def _launch(self, profile: Path, port: int) -> subprocess.Popen:
        profile.mkdir(parents=True, exist_ok=True)
        mark_exited_cleanly(profile)  # its last Chrome was killed (chrome_clean_exit)
        args = [
            self._chrome, f"--user-data-dir={profile}", f"--remote-debugging-port={port}",
            "--remote-allow-origins=*", "--no-first-run", "--no-default-browser-check",
            HIDE_CRASH_RESTORE_BUBBLE,
            "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
            # Token minting is a background step (~once/5d) — keep the window OFF-SCREEN so it never
            # pops up in the operator's face (the flags above keep the renderer full-speed unfocused).
            "--disable-renderer-backgrounding", "--window-position=-32000,-32000",
            "--window-size=1000,700", "about:blank",
        ]
        log.info("launching youtube capture Chrome on port %d", port)
        # LaunchServices on macOS; elsewhere the plain Popen this has always been (no DLL guard).
        return popen_chrome(
            args, dll_guard=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            **_spawn_kwargs()
        )

    async def _browser_ws(self, port: int) -> str:
        url = f"http://127.0.0.1:{port}/json/version"
        deadline = time.monotonic() + LAUNCH_TIMEOUT_S
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            while time.monotonic() < deadline:
                with contextlib.suppress(httpx.HTTPError, ValueError):
                    resp = await client.get(url)
                    if resp.status_code == 200:
                        ws = resp.json().get("webSocketDebuggerUrl")
                        if ws:
                            return ws
                await asyncio.sleep(0.3)
        raise YouTubeCaptureError("Chrome ไม่เปิด endpoint สำหรับดีบัก")

    async def _capture(
        self, ws_url: str, cookies: list[dict], media_path: Path,
        on_step: Callable[[str], Awaitable[None]] | None,
    ) -> dict:
        async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
            tap = _Tap(ws)
            try:
                await tap.cmd("Storage.setCookies", {"cookies": cookies})
                session = await self._attach(tap)
                await tap.cmd("Network.enable", {}, session_id=session)
                # Intercept ONLY createvideo so we can abort it after reading the token bundle — this
                # stops the throwaway upload from ever becoming a channel video. Best-effort: if Fetch
                # can't enable we fall back to the passive tap (createvideo completes, a draft is left).
                fetch_on = False
                with contextlib.suppress(Exception):
                    await tap.cmd(
                        "Fetch.enable",
                        {"patterns": [{"urlPattern": CREATEVIDEO_URL_PAT, "requestStage": "Request"}]},
                        session_id=session,
                    )
                    fetch_on = True
                with contextlib.suppress(Exception):
                    await tap.cmd("Page.enable", {}, session_id=session)
                await self._narrate(on_step, "🌐 เปิดหน้าอัปโหลด YouTube…")
                await tap.cmd("Page.navigate", {"url": UPLOAD_URL}, session_id=session)
                node = await self._wait_file_input(tap, session)
                if not node:
                    raise YouTubeCaptureError("ไม่พบช่องไฟล์อัปโหลด (ตรวจ selector กับ DOM จริง)")
                await self._narrate(on_step, "📎 แนบไฟล์ → รอ Studio ยิง createvideo…")
                await tap.cmd(
                    "DOM.setFileInputFiles", {"files": [str(media_path)], "nodeId": node},
                    session_id=session,
                )
                # Preferred: intercept + abort createvideo (returns its body; no video is created).
                cv_body = None
                if fetch_on:
                    cv_body = await self._intercept_and_abort_createvideo(tap, session, on_step)
                # Fallback: Fetch missed / couldn't read the body → passive capture (createvideo runs
                # to completion, a private draft is left — the pre-fix behaviour, still yields a token).
                post_map = {} if cv_body else await self._wait_createvideo(tap, session, on_step)
                # Resolve the scotty START body (needed to replicate the picky resumable start).
                scotty_post: dict[str, str] = {}
                for p in tap.request_events():
                    u = (p.get("request") or {}).get("url", "")
                    rid = p.get("requestId", "")
                    if rid and "upload.youtube.com" in u and "upload/studio" in u:
                        with contextlib.suppress(Exception):
                            pd = await tap.cmd(
                                "Network.getRequestPostData", {"requestId": rid}, session_id=session
                            )
                            if pd.get("postData"):
                                scotty_post[rid] = pd["postData"]
                cap = extract_capture(tap.request_events(), post_map, tap.extra_info(), scotty_post)
                return merge_intercepted_body(cap, cv_body)
            finally:
                tap.close()

    async def _attach(self, tap: _Tap) -> str:
        deadline = time.monotonic() + ATTACH_TIMEOUT_S
        while time.monotonic() < deadline:
            infos = (await tap.cmd("Target.getTargets")).get("targetInfos", [])
            page = next((t for t in infos if t.get("type") == "page"), None)
            if page:
                r = await tap.cmd("Target.attachToTarget", {"targetId": page["targetId"], "flatten": True})
                sid = r.get("sessionId")
                if sid:
                    return sid
            await asyncio.sleep(0.3)
        raise YouTubeCaptureError("ไม่พบแท็บหน้าเพจให้ควบคุม")

    async def _wait_file_input(self, tap: _Tap, session: str) -> int | None:
        deadline = time.monotonic() + STAGE_TIMEOUT_S
        while time.monotonic() < deadline:
            with contextlib.suppress(Exception):
                doc = await tap.cmd("DOM.getDocument", {"depth": 0}, session_id=session)
                root = doc.get("root", {}).get("nodeId")
                if root:
                    qs = await tap.cmd(
                        "DOM.querySelector", {"nodeId": root, "selector": FILE_INPUT_SEL},
                        session_id=session,
                    )
                    if qs.get("nodeId"):
                        return qs["nodeId"]
            await asyncio.sleep(POLL_S)
        return None

    async def _wait_createvideo(
        self, tap: _Tap, session: str, on_step: Callable[[str], Awaitable[None]] | None,
    ) -> dict[str, str]:
        """Poll the tapped events until the ``createvideo`` request appears, then resolve its POST
        body via ``Network.getRequestPostData``. Returns {requestId: postData}."""
        deadline = time.monotonic() + CAPTURE_TIMEOUT_S
        post_map: dict[str, str] = {}
        while time.monotonic() < deadline:
            cv = [
                p for p in tap.request_events()
                if "createvideo" in p.get("request", {}).get("url", "")
            ]
            if cv:
                rid = cv[-1].get("requestId", "")
                if rid and rid not in post_map:
                    with contextlib.suppress(Exception):
                        pd = await tap.cmd(
                            "Network.getRequestPostData", {"requestId": rid}, session_id=session
                        )
                        if pd.get("postData"):
                            post_map[rid] = pd["postData"]
                            await self._narrate(on_step, "✓ จับ createvideo token bundle ได้")
                            return post_map
            await asyncio.sleep(POLL_S)
        return post_map

    async def _intercept_and_abort_createvideo(
        self, tap: _Tap, session: str, on_step: Callable[[str], Awaitable[None]] | None,
    ) -> str | None:
        """Wait for the Fetch-paused ``createvideo`` request, read its body (the token bundle), then
        ABORT it — so YouTube never creates the throwaway mint video (no "Processing abandoned" draft
        to clean up). Returns the createvideo POST body (JSON string), or None if it never paused /
        the body couldn't be read (caller then falls back to the passive capture, which lets
        createvideo complete). We only abort ONCE the body is in hand: a request we can't read is
        continued, never aborted, so a read hiccup never costs us the token."""
        deadline = time.monotonic() + CAPTURE_TIMEOUT_S
        while time.monotonic() < deadline:
            for p in tap.paused_events():
                fid = p.get("requestId")
                if not fid:
                    continue
                url = (p.get("request") or {}).get("url", "")
                if "createvideo" not in url:
                    # Not ours (our pattern shouldn't match anything else) — let it proceed so we
                    # never stall an unrelated request.
                    with contextlib.suppress(Exception):
                        await tap.cmd("Fetch.continueRequest", {"requestId": fid}, session_id=session)
                    continue
                # Read the FULL body. The inline ``request.postData`` on the pause event is CAPPED by
                # Chrome and can be TRUNCATED for a large body (the token bundle + BotGuard attestation
                # can be multi-KB), so prefer ``Network.getRequestPostData`` — the CDP-documented way
                # to get the complete body. ``networkId`` is populated here only because ``Network`` is
                # enabled BEFORE ``Fetch`` (see ``_capture``); keep that order. Inline is the fallback.
                nid = p.get("networkId")
                body = None
                if nid:
                    with contextlib.suppress(Exception):
                        pd = await tap.cmd(
                            "Network.getRequestPostData", {"requestId": nid}, session_id=session
                        )
                        body = pd.get("postData")
                if not body:
                    body = (p.get("request") or {}).get("postData")
                    if not nid:
                        log.info("createvideo pause had no networkId — using inline postData (may cap)")
                if body:
                    with contextlib.suppress(Exception):
                        await tap.cmd(
                            "Fetch.failRequest",
                            {"requestId": fid, "errorReason": "Aborted"}, session_id=session,
                        )
                    await self._narrate(on_step, "✓ จับ createvideo token bundle ได้ (ยกเลิกไม่ให้ขึ้นคลิป)")
                    return body
                # Couldn't read the body → let createvideo COMPLETE (draft left, pre-fix) so the
                # passive tap still captures the token; don't abort a request we didn't read.
                with contextlib.suppress(Exception):
                    await tap.cmd("Fetch.continueRequest", {"requestId": fid}, session_id=session)
                return None
            await asyncio.sleep(POLL_S)
        return None

    @staticmethod
    async def _narrate(on_step: Callable[[str], Awaitable[None]] | None, msg: str) -> None:
        if on_step is not None:
            with contextlib.suppress(Exception):
                await on_step(msg)
