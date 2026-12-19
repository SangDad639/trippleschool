"""Keep the app's copy of a YouTube session current after a browser of ours has opened it.

Google renews a signed-in YouTube session in any browser tab that has YouTube open: "YouTube
rotates account cookies frequently on open YouTube browser tabs as a security measure" (yt-dlp's
wiki, "Exporting YouTube cookies", read 2026-12-09), and a copy that was not renewed stops
working. The app keeps ONE copy, saved at Browser Login from a throwaway window that is closed
right after, as that recipe asks. Three Chromes of ours then open YouTube with that copy injected:
the token mint (youtube_capture: about once in five days, and after a refused token), the Studio
publisher (youtube_publish) and the comment fallback (youtube_comment_cdp). Each renewed the
session inside its own profile and was killed with the renewal in it, so the app went on with the
copy Google had just retired: the upload straight after still went through, the comment minutes
later found the channel signed out. A customer, 2026-12-09: "บางครั้งจะคอมเม้นต์แต่กลายเป็นว่ามัน
หลุดล็อคอิน สำหรับ YouTube". The same happened to Flow's session when a mint injected its cookies
([[cloning-a-google-profile-invalidates-the-original]]).

So each of those Chromes has its youtube.com cookies read back before it is killed, and they are
handed to ``on_cookie``; the hub keeps them on the account, the way TikTok's saved cookie follows
its browser ([[tiktok-post-step-logout-cookie-overwrite]]). Nothing is handed back unless it is the
SAME signed-in session that was put in and something in it changed: a signed-out jar must never
replace one that works. The profiles are shared by every channel, so each Chrome's youtube.com
cookies are cleared before a channel's jar goes in (``forget_youtube``): what is read back is then
that jar and what YouTube made of it, never a cookie another channel left in the profile.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable

import websockets

from .cdp_login import cdp_cookie_to_blob, cookie_wanted
from .cdp_publish import cookie_blob_to_cdp

log = logging.getLogger("triple_bot.youtube_session")

YOUTUBE_DOMAINS = ("youtube.com",)  # what Browser Login keeps (cdp_login PROVIDERS["youtube"])
SIGNED_IN = "LOGIN_INFO"  # on .youtube.com only while signed in (Browser Login's own signal)
# The sign-in's own ids. They stay put for the life of a sign-in; only its timestamps and checks
# (…PSIDTS, …PSIDCC) are renewed. Different ids mean a different sign-in.
SESSION_IDS = ("SID", "__Secure-1PSID", "__Secure-3PSID")
READ_TIMEOUT_S = 5.0  # the browser is killed right after: a read must not hold that up
FORGET_TIMEOUT_S = 5.0  # before the page opens: a fresh Chrome answers in well under a second
EXPIRED = 1  # an expiry in the past: Storage.setCookies deletes the cookie (MEASURED, Chrome)

OnCookie = Callable[[str], None]


def _youtube_cookies(cookies: list) -> list[dict]:
    return [
        c for c in cookies
        if isinstance(c, dict) and c.get("name") and c.get("value")
        and cookie_wanted(c, YOUTUBE_DOMAINS)
    ]


def _jar(cookies: list[dict]) -> dict[tuple[str, str, str], str]:
    return {
        (str(c["name"]), str(c.get("domain") or ""), str(c.get("path") or "/")): str(c["value"])
        for c in cookies
    }


def renewed_blob(browser: list, injected: list) -> str:
    """The browser's youtube.com cookies as a saved blob, or "" unless they are still the signed-in
    session ``injected`` carried and something in it changed. PURE: ``browser`` is what
    ``Storage.getCookies`` answered, ``injected`` the ``Storage.setCookies`` params."""
    held = _youtube_cookies(browser)
    if not any(c["name"] == SIGNED_IN for c in held):
        return ""  # signed out, or a sign-in wall: what we have is no worse
    put = _youtube_cookies(injected)
    ids_put = {c["name"]: c["value"] for c in put if c["name"] in SESSION_IDS}
    ids_held = {c["name"]: c["value"] for c in held if c["name"] in SESSION_IDS}
    if not ids_put or any(ids_held.get(name) != value for name, value in ids_put.items()):
        return ""  # another sign-in, or nothing to tell it by
    if _jar(held) == _jar(put):
        return ""  # nothing was renewed
    return json.dumps([cdp_cookie_to_blob(c) for c in held])


def _ids(blob: str) -> dict[str, str]:
    return {
        c["name"]: c["value"] for c in _youtube_cookies(cookie_blob_to_cdp(blob))
        if c["name"] in SESSION_IDS
    }


def same_sign_in(saved_blob: str, fresh_blob: str) -> bool:
    """True when two saved cookie blobs carry the same sign-in (the same session ids): a renewal
    of one sign-in must never replace another one, e.g. a channel signed in again meanwhile."""
    a, b = _ids(saved_blob), _ids(fresh_blob)
    return bool(a) and a == {name: b.get(name) for name in a}


def sign_in_key(blob: str) -> str:
    """What tells this blob's sign-in from another: its session ids, which a renewal keeps; the
    blob itself when it carries none. A mint that failed on a sign-in is not paid for again
    because a browser renewed that sign-in meanwhile."""
    ids = _ids(blob)
    return json.dumps(sorted(ids.items())) if ids else blob


async def _call(ws, msg_id: int, method: str, params: dict | None = None) -> dict:
    await ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(await ws.recv())
        if msg.get("id") == msg_id:
            break
    if "error" in msg:
        raise RuntimeError(str(msg["error"]))
    return msg.get("result") or {}


def _listed(result: dict) -> list:
    cookies = result.get("cookies")
    return cookies if isinstance(cookies, list) else []


async def _browser_cookies(ws_url: str) -> list:
    async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
        return _listed(await _call(ws, 1, "Storage.getCookies"))


def _expired(cookie: dict) -> dict:
    gone = {
        "name": cookie["name"], "value": "", "domain": cookie.get("domain") or "",
        "path": cookie.get("path") or "/", "secure": bool(cookie.get("secure")),
        "httpOnly": bool(cookie.get("httpOnly")), "expires": EXPIRED,
    }
    if cookie.get("partitionKey"):  # a partitioned cookie is only matched with its partition
        gone["partitionKey"] = cookie["partitionKey"]
    return gone


async def _forget(ws_url: str) -> None:
    async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
        held = [
            c for c in _listed(await _call(ws, 1, "Storage.getCookies"))
            if isinstance(c, dict) and c.get("name") and cookie_wanted(c, YOUTUBE_DOMAINS)
        ]
        if held:
            await _call(ws, 2, "Storage.setCookies", {"cookies": [_expired(c) for c in held]})


async def forget_youtube(ws_url: str) -> bool:
    """Delete every youtube.com cookie of the Chrome at ``ws_url`` (its browser endpoint), before
    a channel's jar goes in. True once that is done. NEVER raises: False means the profile may
    still hold another channel's cookies, so nothing may be read back from this browser — it then
    works as it did before the read-back existed."""
    try:
        await asyncio.wait_for(_forget(ws_url), FORGET_TIMEOUT_S)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 — best-effort, see above
        log.info("could not clear the profile's YouTube cookies", exc_info=True)
        return False
    return True


async def read_back(ws_url: str, injected: list, on_cookie: OnCookie | None) -> str:
    """Read the youtube.com cookies of the still-running Chrome at ``ws_url`` (its browser
    endpoint) and hand a renewed session to ``on_cookie``. Returns it, "" for none. NEVER raises:
    a read that fails leaves the saved copy as it was, which is all the app had before."""
    try:
        cookies = await asyncio.wait_for(_browser_cookies(ws_url), READ_TIMEOUT_S)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 — best-effort, see above
        log.info("could not read the YouTube cookies back from the browser", exc_info=True)
        return ""
    fresh = renewed_blob(cookies, injected)
    if not fresh:
        return ""
    log.info("youtube: the browser renewed the session; keeping the renewed cookies")
    if on_cookie is not None:
        try:
            on_cookie(fresh)
        except Exception:  # noqa: BLE001 — the browser's work must not fail on the bookkeeping
            log.warning("could not keep the renewed YouTube cookies", exc_info=True)
    return fresh
