"""Can the public really see a TikTok clip? Asked from outside, with no login.

Three checks have died here already, each by answering the same thing for every clip:

* ``https://www.tiktok.com/oembed?url=…`` — MEASURED 2026-11-05: 200 with a player for ANY video id,
  a made-up one included (2026-11-20: the same reply, not even a title, for a public clip, a deleted
  one and a made-up id).
* ``https://www.tiktok.com/embed/v2/<id>`` — MEASURED 2026-11-11: the same empty, client-rendered
  player shell for ANY id.
* the embed player's items API asked straight from Python (``player/v1/<id>`` for its embed token,
  then ``player/api/v1/items`` with the token) — worked 2026-11-11 to 11-13. MEASURED 2026-11-20:
  403 with an empty body for every id, public ones included. The player's own request now carries
  ``X-Bogus`` / ``X-Gnarly`` signatures its script adds, and only that is answered. Every public clip
  then kept "⏳ รอ TikTok ตรวจ" for good, and the takedown watch went blind with it: a clip TikTok
  deleted that afternoon read exactly like one under review.

So the look is TikTok's own embed player, opened in a cookie-less headless Chrome the way a third-party
page embeds it (``Referer: https://www.example.com/``). The player fetches its token and asks its items
API itself, signed by its own script — nothing here signs anything — and we read the reply TikTok gave
it. MEASURED 2026-11-20 that way: a public clip answered ``ok`` with the clip in ``items``; the clip
TikTok had deleted (its page: ``statusCode`` 10204 ``status_deleted``; gone from the owner's Posts list)
answered ``nil_core_data``. The video page itself is no way round: from Python it is a 1462-byte WAF
challenge for every id.

The reply: ``{"status_code": 0, "results": [{"id_str": <id>, "code": …}], "items": [...]}``. A clip the
public can watch: code ``ok`` and the clip in ``items``. Deleted or never existed: ``nil_core_data`` and
no ``items`` at all.

NOT measured: a private clip and one still under review (TikTok will not embed either; the embed/v2 page
answered 400 for both on 2026-11-05). If they ever come back in ``items``, this says "public" too early.

[[tiktok-post-truth-project-post-v1]]
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import re
import shutil
import subprocess
import time
import uuid
import weakref
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

from .cdp_login import _free_port, _kill_tree, _spawn_kwargs
from .chrome_temp import env_with_temp_inside
from .config import profile_data_dir
from .launcher import find_chrome, popen_chrome
from .native_host import clean_relaunch_env

log = logging.getLogger("triple_bot.tiktok_public")

PLAYER_URL = "https://www.tiktok.com/player/v1/{video_id}"
ITEMS_PATH = "/player/api/v1/items"
# The page the player is told it is embedded in. Any third-party host works; example.com is the one
# reserved for exactly this kind of stand-in. With no third-party Referer the items API answers
# 40302 "embed request rejected" for every id.
EMBEDDER = "https://www.example.com/"
# Per-clip codes in the items reply (``results[].code``), as the player's own bundle reads them.
RESULT_OK = "ok"
RESULT_GONE = "nil_core_data"
# One look, the Chrome's start included. MEASURED 2026-11-20: the player's items reply lands a few
# seconds after the navigation; a look that has heard nothing by then has nothing to hear.
LOOK_TIMEOUT_S = 30.0
# How long a fresh Chrome gets to open its DevTools page, and the page it opens with.
DEVTOOLS_WAIT_S = 15.0
BLANK_PAGE = "about:blank"
# One throwaway profile per look, under the active profile's data folder, removed with the look.
PROFILES_DIR = "public-check-profiles"
PROFILE_PREFIX = "look-"
# A look's profile older than this is what a crash or a kill left behind (a look lasts seconds).
STALE_PROFILE_S = 600.0
_VIDEO_ID_RE = re.compile(r"/video/(\d+)")
# One public-check Chrome at a time in this process, per event loop.
_TURNS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)
# Looks being ended (Chrome killed, profile removed), held so a cancelled look's ending runs to its end.
_ENDING: set[asyncio.Future] = set()


def _judge(video_id: str, body: object) -> bool | None:
    """The items reply → public / not / no answer. Only a clean ``status_code`` 0 says anything,
    and then only the ``results`` row for THIS id: ``ok`` with the clip in ``items`` is public,
    ``nil_core_data`` (TikTok has nothing it will show) is not. ``embed_banned`` (the owner turned
    embedding off), ``hdr_video``, a missing code or one never seen say nothing about the clip."""
    if not isinstance(body, dict) or type(body.get("status_code")) is not int:
        return None
    if body["status_code"] != 0:
        return None  # 40302 rejected, rate limits, anything else: says nothing about the clip
    extra = body.get("extra") if isinstance(body.get("extra"), dict) else {}
    fatal = extra.get("fatal_item_ids")
    if isinstance(fatal, list) and video_id in {str(i) for i in fatal}:
        return None  # TikTok could not fetch it this time
    results = body.get("results") if isinstance(body.get("results"), list) else []
    code = next(
        (
            r.get("code")
            for r in results
            if isinstance(r, dict) and str(r.get("id_str") or r.get("id")) == video_id
        ),
        None,
    )
    if code == RESULT_GONE:
        return False
    if code != RESULT_OK:
        return None
    items = body.get("items") if isinstance(body.get("items"), list) else []
    ids = {str(it.get("id_str") or it.get("id")) for it in items if isinstance(it, dict)}
    return True if video_id in ids else None


async def video_is_public(video_url: str, *, timeout: float = LOOK_TIMEOUT_S) -> bool | None:
    """One look at ``video_url`` from outside. Returns:

    - ``True``  — the public can watch this very clip.
    - ``False`` — TikTok shows the public nothing at that address (yet).
    - ``None``  — no answer (no Chrome, the player heard nothing, a reply it can't read): ask again
      later.

    Looks take turns (one Chrome at a time); ``timeout`` counts from this look's own turn. Never
    raises: Drama's slot check calls it bare, and an odd reply is no answer, not a crash."""
    found = _VIDEO_ID_RE.search(video_url or "")
    if found is None:
        return None
    video_id = found.group(1)
    try:
        chrome = find_chrome()
        if not chrome:
            log.info("public check %s: no Chrome on this machine", video_id)
            return None
        async with _turn():
            body = await asyncio.wait_for(_player_reply(chrome, video_id), timeout)
        answer = _judge(video_id, body)
    except asyncio.TimeoutError:
        log.info("public check %s: no reply within %ss", video_id, timeout)
        return None
    except OSError as e:  # the Chrome never opened, or its DevTools socket went: no answer
        log.info("public check %s: no browser to look with (%s)", video_id, e)
        return None
    except Exception:
        log.warning("public check crashed for %s", video_url, exc_info=True)
        return None
    if answer is None:
        log.info(
            "public check %s: no answer (status_code=%s)",
            video_id,
            body.get("status_code") if isinstance(body, dict) else "?",
        )
    return answer


def _turn() -> asyncio.Lock:
    """The lock looks take turns on, one per event loop (a lock is bound to the loop it waits in)."""
    loop = asyncio.get_running_loop()
    lock = _TURNS.get(loop)
    if lock is None:
        lock = _TURNS[loop] = asyncio.Lock()
    return lock


async def _player_reply(chrome: str, video_id: str) -> object | None:
    """Open TikTok's embed player for ``video_id`` in a fresh, cookie-less headless Chrome, as a
    third-party page embeds it, and return the JSON TikTok answered the player's own items call
    with — ``None`` when that call was refused, failed or came back unreadable. Nothing on the page
    is touched: it is opened and listened to. The Chrome and its profile go with the look, however
    the look ends (a timeout from outside included)."""
    root = profile_data_dir() / PROFILES_DIR
    await asyncio.to_thread(_sweep_stale_profiles, root)
    profile = root / f"{PROFILE_PREFIX}{uuid.uuid4().hex[:8]}"
    port = _free_port()
    # The launch thread goes on even when this look is cancelled while it runs, so the Chrome it
    # starts is taken from this future at the end, never from a local the cancel never assigned.
    launch = asyncio.ensure_future(asyncio.to_thread(_launch, chrome, profile, port))
    page: _Page | None = None
    try:
        proc = await asyncio.shield(launch)
        call = _ItemsCall(video_id)
        socket_url = await _page_socket_url(port, proc)
        page = _Page(await _connect(socket_url), call.on_event, call.give_up)
        await page.call("Network.enable")
        await page.call(
            "Page.navigate", url=PLAYER_URL.format(video_id=video_id), referrer=EMBEDDER
        )
        await call.ended.wait()
        if call.failed or call.status != 200 or call.request_id is None:
            log.info(
                "public check %s: the player's items call came back %s",
                video_id,
                "failed" if call.failed else call.status,
            )
            return None
        return _read_body(await page.call("Network.getResponseBody", requestId=call.request_id))
    finally:
        # Its own task, shielded: a second cancel (the caller's, after a timeout) must not stop it.
        ending = asyncio.ensure_future(_end_look(launch, page, profile))
        _ENDING.add(ending)
        ending.add_done_callback(_ENDING.discard)
        await asyncio.shield(ending)


async def _end_look(launch: asyncio.Future, page: _Page | None, profile: Path) -> None:
    """End a look: the Chrome first (killed — a wedged one would hold up its socket's close), then
    the socket, then the profile. Waits for a launch still under way. Never raises."""
    try:
        proc = await launch
    except Exception:  # noqa: BLE001 — no Chrome was started: nothing to kill
        proc = None
    if proc is not None:
        with contextlib.suppress(Exception):
            await asyncio.to_thread(_kill_tree, proc)
    if page is not None:
        await page.close()
    with contextlib.suppress(Exception):
        await asyncio.to_thread(_remove_profile, profile)


def _read_body(reply: dict) -> object | None:
    text = reply.get("body")
    if not isinstance(text, str):
        return None
    try:
        if reply.get("base64Encoded"):
            text = base64.b64decode(text).decode("utf-8")
        return json.loads(text)
    except ValueError:  # json and base64/utf-8 errors alike
        return None


def _is_items_call(url: str, video_id: str) -> bool:
    """Is ``url`` the player's items call (on TikTok's own host) asking about ``video_id``?"""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.path != ITEMS_PATH or not (host == "tiktok.com" or host.endswith(".tiktok.com")):
        return False
    asked = ",".join(parse_qs(parts.query).get("item_ids", []))
    return video_id in asked.split(",")


class _ItemsCall:
    """Follows the player's own items call for one clip through the page's Network events: which
    request it is, what status it got, and when it ended (finished or failed)."""

    def __init__(self, video_id: str) -> None:
        self._video_id = video_id
        self.request_id: str | None = None
        self.status: int | None = None
        self.failed = False
        self.ended = asyncio.Event()

    def on_event(self, msg: dict) -> None:
        params = msg.get("params")
        if not isinstance(params, dict):
            return
        method = msg.get("method")
        rid = params.get("requestId")
        if method == "Network.requestWillBeSent":
            request = params.get("request")
            url = request.get("url") if isinstance(request, dict) else None
            if self.request_id is None and isinstance(url, str):
                if _is_items_call(url, self._video_id):
                    self.request_id = rid
            return
        if rid is None or rid != self.request_id:
            return
        if method == "Network.responseReceived":
            response = params.get("response")
            status = response.get("status") if isinstance(response, dict) else None
            self.status = status if isinstance(status, int) else None
        elif method == "Network.loadingFinished":
            self.ended.set()
        elif method == "Network.loadingFailed":
            self.failed = True
            self.ended.set()

    def give_up(self) -> None:
        """The page's socket ended first: nothing more will come, so the look ends now rather than
        at its timeout."""
        if not self.ended.is_set():
            self.failed = True
            self.ended.set()


class _Page:
    """One DevTools page socket: replies matched to their command by id, every event handed to
    ``on_event`` as it arrives, and ``on_end`` told once the socket is done."""

    def __init__(
        self, ws: Any, on_event: Callable[[dict], None], on_end: Callable[[], None]
    ) -> None:
        self._ws = ws
        self._on_event = on_event
        self._on_end = on_end
        self._ended = False
        self._last_id = 0
        self._waiting: dict[int, asyncio.Future] = {}
        self._reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        try:
            async for raw in self._ws:
                msg = json.loads(raw)
                if not isinstance(msg, dict):
                    continue
                fut = self._waiting.pop(msg["id"], None) if "id" in msg else None
                if fut is not None:
                    if not fut.done():
                        fut.set_result(msg)
                elif msg.get("method"):
                    self._on_event(msg)
        except Exception:  # noqa: BLE001 — the socket closed or spoke nonsense: waiters learn below
            log.debug("public check: DevTools socket ended", exc_info=True)
        finally:
            self._ended = True
            for fut in self._waiting.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("DevTools socket closed"))
            self._waiting.clear()
            self._on_end()

    async def call(self, method: str, **params: Any) -> dict:
        if self._ended:
            raise ConnectionError("DevTools socket closed")
        self._last_id += 1
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._waiting[self._last_id] = fut
        await self._ws.send(json.dumps({"id": self._last_id, "method": method, "params": params}))
        msg = await fut
        if "error" in msg:
            raise ConnectionError(f"DevTools {method}: {msg['error']}")
        result = msg.get("result")
        return result if isinstance(result, dict) else {}

    async def close(self) -> None:
        self._reader.cancel()
        with contextlib.suppress(Exception):
            await self._ws.close()


def _chrome_args(chrome: str, profile: Path, port: int) -> list[str]:
    """A throwaway Chrome: headless, on an empty profile of its own, no account anywhere. No
    ``--remote-allow-origins``: our socket sends no Origin, and without the flag no web page open in
    any browser on this PC can drive this Chrome through its port (cdp_publish's LIVE window, too)."""
    return [
        chrome,
        f"--user-data-dir={profile}",
        f"--remote-debugging-port={port}",  # a fixed port: port 0 sets navigator.webdriver
        "--headless=new",
        "--disable-gpu",
        "--mute-audio",
        "--no-first-run",
        "--no-default-browser-check",
        BLANK_PAGE,
    ]


def _launch(chrome: str, profile: Path, port: int) -> subprocess.Popen:
    """Start the look's Chrome. Its temp files go inside its profile, so removing the profile takes
    them too (a killed Chrome never cleans its %TEMP% unpacks), and it starts from an environment
    without the frozen app's PyInstaller variables (see cdp_grok._launch_headless)."""
    profile.mkdir(parents=True, exist_ok=True)
    env = clean_relaunch_env()
    inside = env_with_temp_inside(profile)
    if inside is not None:
        env["TMP"], env["TEMP"] = inside["TMP"], inside["TEMP"]
    args = _chrome_args(chrome, profile, port)
    return popen_chrome(  # LaunchServices on macOS, with the session's own environment
        args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, **_spawn_kwargs()
    )


async def _page_socket_url(port: int, proc: subprocess.Popen) -> str:
    """The DevTools socket of the blank page our fresh Chrome opened. Only an ``about:blank`` page
    is taken: the port was free when picked, but if something else got it before our Chrome did,
    whatever page that Chrome holds (a publish window, say) is never the one navigated. A Chrome
    that has exited ends the wait at once. (Chrome writes no DevToolsActivePort for a fixed port —
    MEASURED 2026-11-20 — so the port can't be tied to the profile that way.)"""
    deadline = time.monotonic() + DEVTOOLS_WAIT_S
    async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
        while True:
            if proc.poll() is not None:
                raise ConnectionError(f"Chrome exited ({proc.returncode}) before DevTools opened")
            with contextlib.suppress(httpx.HTTPError, ValueError):
                targets = (await client.get(f"http://127.0.0.1:{port}/json/list")).json()
                for target in targets if isinstance(targets, list) else []:
                    if not isinstance(target, dict) or target.get("type") != "page":
                        continue
                    url = target.get("webSocketDebuggerUrl")
                    if target.get("url") == BLANK_PAGE and isinstance(url, str) and url:
                        return url
            if time.monotonic() >= deadline:
                raise ConnectionError(f"Chrome opened no DevTools page within {DEVTOOLS_WAIT_S}s")
            await asyncio.sleep(0.25)


async def _connect(url: str) -> Any:
    import websockets

    # A short close: the Chrome is killed before the socket is closed, so there is nobody to wait for.
    return await websockets.connect(url, max_size=None, close_timeout=1, proxy=None)


def _remove_profile(profile: Path, *, attempts: int = 5, pause_s: float = 0.3) -> None:
    """Remove a look's profile. Right after the kill Chrome can still hold a file for a beat, so a
    few short retries; never raises (this only runs on the way out)."""
    for _ in range(attempts):
        shutil.rmtree(profile, ignore_errors=True)
        if not profile.exists():
            return
        time.sleep(pause_s)


def _sweep_stale_profiles(root: Path) -> None:
    """Remove looks' profiles a crash or a kill left behind — never one young enough to be in use."""
    cutoff = time.time() - STALE_PROFILE_S
    try:
        for old in root.glob(f"{PROFILE_PREFIX}*"):
            with contextlib.suppress(OSError):
                if old.stat().st_mtime < cutoff:
                    shutil.rmtree(old, ignore_errors=True)
    except OSError:
        pass
