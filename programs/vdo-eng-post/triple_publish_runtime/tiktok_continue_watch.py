"""Answer TikTok's "Continue to post?" in a TikTok window the app leaves to a person.

TikTok Studio asks "Continue to post? / We're still checking your video for potential issues…"
[Cancel] [Post now] whenever Post or Schedule is pressed while its content check is still running.
The app's own publish answers it (tiktok_post_flow). A window the app opens and LEAVES to a person
(ดูบัญชีของฉัน ▸ โปรไฟล์ / Posts / Drafts, and the showcase ① อัปคลิป review window) had nobody to
answer it but that person: a customer pressed Schedule on a draft there and waited for the app to
press Post now (2026-12-08). Operator, same day: "ให้ตัวแอปกด Post now ให้ทุกครั้งในกรณีที่มีป้ายนี้ขึ้นมา".

What is pressed, and nothing else:

* the button the shared finder (:data:`~.tiktok_confirm.CONFIRM_PRIMARY_JS`) would press: a known
  "post it" label, never inside a dialog about a violation, never the page's own Post button;
* looked for only inside the "Continue to post?" dialog itself. Every other dialog in a person's
  window is theirs to answer;
* never in a dialog that has been answered. A click on any of its buttons, by the person or by
  this app, marks the dialog for good: a pressed "Post now" lingers on screen for a moment
  (MEASURED 2026-11-03) and may come back to life if the call fails, and once a post call has left
  the browser nothing presses again unless TikTok itself refused it;
* once per appearance on top of that: a dialog TikTok draws again as a new element is only
  answered after the last one has been gone for ``CONTINUE_REARM_S``. A dialog that stays up with
  its button greyed out is still up.

Never in a window whose post the app pressed itself (stage() leaves one up when nobody can say
whether the post went): a second press there could post the clip twice.
[[tiktok-schedule-confirm-missing-post-now]] [[drafts-window-and-standby-label-misread-2026-12-08]]
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any, Protocol
from urllib.parse import urlsplit

import websockets

from .tiktok_confirm import with_confirm_helper
from .tiktok_post_flow import POST_BUTTON_SEL

log = logging.getLogger("triple_bot.cdp_publish")

# How often the window is looked at. The dialog waits for an answer, so this is only how long a
# person sees it before the app presses.
CONTINUE_POLL_S = 0.5
# How long a pressed dialog must be gone before a new one may be pressed.
CONTINUE_REARM_S = 3.0
# A look that gets no answer (a leave-page prompt holds every script of the tab) is given up on.
CONTINUE_LOOK_TIMEOUT_S = 5.0

# Reads the page and, with __PRESS__ true, presses the one button. Returns null when no "Continue
# to post?" is up; {answered: true} when the one up was answered already; else {label, pressed}
# (label "" = nothing in it may be pressed now, e.g. its button is greyed out).
_CONTINUE_JS = r"""
(function(){
  var SEL = __SEL__;
__CONFIRM_HELPER__
  var ASKS = /continue to post|still checking your video|โพสต์ต่อหรือไม่/i;
  var DLG = '[role="dialog"],[class*="TUXModal" i]';
  var MARK = 'data-tb-continue-answered';
  var markAround = function(el){
    for (; el; el = el.parentElement){ if(el.matches && el.matches(DLG)) el.setAttribute(MARK, '1'); }
  };
  if(!window.__tbContinueHook){
    window.__tbContinueHook = true;
    document.addEventListener('click', function(e){
      var b = e.target && e.target.closest && e.target.closest('button,[role="button"]');
      if(b && b.closest(DLG)) markAround(b);
    }, true);
  }
  var vis = function(el){
    var r = el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
  };
  var dlgs = document.querySelectorAll(DLG);
  for (var i=dlgs.length-1; i>=0; i--){
    var d = dlgs[i];
    if(!vis(d) || !ASKS.test(d.innerText||d.textContent||'')) continue;
    if(d.getAttribute(MARK)) return {answered: true};
    var pn = findConfirmPrimary(SEL, d);
    if(!pn) return {label: '', pressed: false};
    var label = ((pn.innerText||pn.textContent||'')).trim().slice(0,40);
    if(__PRESS__){
      markAround(pn);
      pn.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
    }
    return {label: label, pressed: __PRESS__};
  }
  return null;
})()
"""

Press = Callable[[str], Awaitable[None]]


class Cdp(Protocol):
    """The one call this needs from a CDP connection (cdp_publish._Conn)."""

    async def cmd(self, method: str, params: dict | None = None, *, session_id=None) -> dict: ...


def continue_to_post_js(*, press: bool) -> str:
    """The page script: find the "Continue to post?" dialog's Post now, and press it if ``press``."""
    flag = "true" if press else "false"
    js = _CONTINUE_JS.replace("__SEL__", json.dumps(POST_BUTTON_SEL)).replace("__PRESS__", flag)
    return with_confirm_helper(js)


def is_tiktok_page(url: str) -> bool:
    """Only TikTok's own pages are read: a person may open anything else in that window."""
    host = (urlsplit(url or "").hostname or "").lower()
    return host == "tiktok.com" or host.endswith(".tiktok.com")


@dataclass(frozen=True)
class _Tab:
    pressed: bool = False
    gone_since: float | None = None


class ContinueGate:
    """When a tab's "Continue to post?" may be pressed: once per appearance of the dialog."""

    def __init__(self, rearm_s: float = CONTINUE_REARM_S) -> None:
        self._rearm_s = rearm_s
        self._tabs: dict[str, _Tab] = {}

    def may_press(self, tab: str) -> bool:
        return not self._tabs.get(tab, _Tab()).pressed

    def saw(self, tab: str, *, asking: bool, pressed: bool, now: float) -> None:
        """Record one look at ``tab``: whether the dialog was up, and whether it was pressed."""
        seen = self._tabs.get(tab, _Tab())
        if pressed:
            self._tabs[tab] = _Tab(pressed=True)
        elif asking:
            self._tabs[tab] = replace(seen, gone_since=None)
        else:
            gone = seen.gone_since if seen.gone_since is not None else now
            rearmed = seen.pressed and now - gone >= self._rearm_s
            self._tabs[tab] = _Tab(pressed=seen.pressed and not rearmed, gone_since=gone)

    def forget(self, tab: str) -> None:
        self._tabs.pop(tab, None)


# The window itself is gone: nothing more to look at. (A TimeoutError is an OSError too: a look
# that timed out is caught before this.)
_GONE = (websockets.ConnectionClosed, OSError)


async def _tiktok_tabs(conn: Cdp) -> list[str]:
    infos = (await conn.cmd("Target.getTargets")).get("targetInfos", [])
    return [
        t["targetId"]
        for t in infos
        if t.get("type") == "page" and t.get("targetId") and is_tiktok_page(t.get("url", ""))
    ]


async def _attach(conn: Cdp, tab: str) -> str:
    reply = await asyncio.wait_for(
        conn.cmd("Target.attachToTarget", {"targetId": tab, "flatten": True}),
        CONTINUE_LOOK_TIMEOUT_S,
    )
    return reply["sessionId"]


async def _look(conn: Cdp, session: str, *, press: bool) -> dict[str, Any] | None:
    reply = await asyncio.wait_for(
        conn.cmd(
            "Runtime.evaluate",
            {"expression": continue_to_post_js(press=press), "returnByValue": True},
            session_id=session,
        ),
        CONTINUE_LOOK_TIMEOUT_S,
    )
    value = (reply.get("result") or {}).get("value")
    return value if isinstance(value, dict) else None


async def _let_go(conn: Cdp, session: str) -> None:
    """Detach from a tab that could not be read, so a tab that keeps failing leaves no sessions."""
    try:
        await asyncio.wait_for(
            conn.cmd("Target.detachFromTarget", {"sessionId": session}), CONTINUE_LOOK_TIMEOUT_S
        )
    except asyncio.TimeoutError:
        pass
    except _GONE:
        raise
    except Exception:  # noqa: BLE001 — already detached (the tab navigated or closed)
        pass


_UNREADABLE = object()


async def _read_tab(conn: Cdp, sessions: dict[str, str], tab: str, *, press: bool):
    """One look at ``tab`` (attached first if need be): what :func:`_look` says, or _UNREADABLE when
    the tab can't answer now, in which case it is let go and attached again next time."""
    try:
        if tab not in sessions:
            sessions[tab] = await _attach(conn, tab)
        return await _look(conn, sessions[tab], press=press)
    except asyncio.TimeoutError:
        log.debug("continue-to-post: tab %s did not answer", tab)
    except _GONE:
        raise
    except Exception:  # noqa: BLE001 — mid-navigation, closed: try it again next look
        log.debug("continue-to-post: tab %s unreadable", tab, exc_info=True)
    session = sessions.pop(tab, None)
    if session:
        await _let_go(conn, session)
    return _UNREADABLE


async def watch_continue_to_post(
    conn: Cdp,
    *,
    on_press: Press,
    keep_going: Callable[[], bool],
    poll_s: float = CONTINUE_POLL_S,
    rearm_s: float = CONTINUE_REARM_S,
) -> None:
    """Look at every TikTok tab of the browser behind ``conn`` and press "Post now" when "Continue
    to post?" asks. Runs while ``keep_going()``; ends when the browser goes away (that error is the
    caller's to expect). A tab that can't answer one look (mid-navigation, a leave-page prompt) is
    let go and attached again on the next."""
    gate = ContinueGate(rearm_s)
    sessions: dict[str, str] = {}
    while keep_going():
        tabs = await _tiktok_tabs(conn)
        for tab in [t for t in sessions if t not in tabs]:
            sessions.pop(tab)
            gate.forget(tab)
        for tab in tabs:
            seen = await _read_tab(conn, sessions, tab, press=gate.may_press(tab))
            if seen is _UNREADABLE:
                continue
            pressed = bool(seen and seen.get("pressed"))
            gate.saw(tab, asking=seen is not None, pressed=pressed, now=time.monotonic())
            if pressed:
                log.info("continue-to-post: pressed %r in a window left to a person", seen["label"])
                try:
                    await on_press(str(seen.get("label") or ""))
                except Exception:  # noqa: BLE001 — saying so is best-effort, the press is done
                    log.debug("continue-to-post: on_press failed", exc_info=True)
        await asyncio.sleep(poll_s)
