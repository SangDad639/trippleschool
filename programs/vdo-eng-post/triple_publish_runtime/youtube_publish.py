"""YouTube publishing by driving studio.youtube.com via CDP. [[multi-platform-publish]]

Mirrors :mod:`cdp_publish`: launch a throwaway-but-warm Chrome, INJECT a saved YouTube
account's cookies over DevTools, open the Studio upload dialog (so the page is the
logged-in channel), attach the local clip to the file input, fill title/description, set
visibility, and (when ``auto_post``) advance through the wizard and publish. Deliberately
NOT the official Data API — that forces unverified uploads to private and caps a project
at ~6 uploads/day; the CDP path posts public immediately, consistent with TikTok here.

Reuses the CDP plumbing from :mod:`cdp_publish` / :mod:`cdp_login` (``_Conn``,
``cookie_blob_to_cdp``, the launch/port/kill helpers) so only the YouTube-specific DOM
steps live here.

SELECTORS: cross-verified (2026-06) against the maintained gold-standard
fawazahmed0/youtube-uploader (Puppeteer, commit 2026-01) + linouk23's Selenium constants —
NOT live-inspected here, so if uploads start failing re-check against the real dialog (the
TikTok/grok "Selectors are TODO" caveat in CLAUDE.md applies). Two findings shape this file:
(1) Studio is Polymer "Shady DOM", NOT native shadow DOM — every node resolves from the FLAT
document, so no shadow-piercing is needed. (2) The title/description are contenteditable DIVs
that SHARE id="textbox"; Polymer ignores a naive textContent= assignment, so text is committed
via a real key-input event (Input.insertText). Auto-publish remains best-effort until the
operator confirms it on a live channel.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import subprocess
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import NamedTuple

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
from .cdp_publish import _Conn, cookie_blob_to_cdp
from .chrome_clean_exit import HIDE_CRASH_RESTORE_BUBBLE, mark_exited_cleanly
from .youtube_innertube import YouTubeInnertubePublish
from .youtube_session import OnCookie, forget_youtube, read_back
from .youtube_wizard import (
    DESCRIPTION_MAX,
    MAX_WIZARD_CLICKS,
    TITLE_MAX,
    WIZARD_STATE_JS,
    clean_studio_text,
    is_upload_limit,
    step_title,
    upload_percent,
    video_id_in,
    wizard_problem,
)

log = logging.getLogger("triple_bot.youtube_publish")

# YouTube redirects this to the Studio upload dialog (which mounts a hidden file input)
# for the logged-in channel. Cookies are injected BEFORE we navigate here. The locale pin
# (gl/hl=en) keeps the UI in English so the id-based selectors below stay valid regardless
# of the account language (the gold-standard fawazahmed0/youtube-uploader does the same).
YOUTUBE_UPLOAD_URL = "https://www.youtube.com/upload?persist_gl=1&gl=US&persist_hl=1&hl=en"
YOUTUBE_PROFILE_NAME = "youtube-publish-profile"  # one warm profile (cookies/session persist)


def _watch_url(video_id: str) -> str:
    """The public watch URL for a captured videoId (drives the "เปิดโพสต์" link + oEmbed verify)."""
    return f"https://www.youtube.com/watch?v={video_id}" if video_id else ""
ATTACH_TIMEOUT_S = 15
STAGE_TIMEOUT_S = 120  # wait for the upload dialog's file input to mount
TEXTBOX_WAIT_S = 20  # wait for a (title/description) #textbox to mount before typing
POLL_S = 1.0
# Pause between wizard clicks — let the dialog advance/render before the next step.
STEP_DELAY_S = 1.5

# --- Selectors VERIFIED against the maintained 2026 gold standard
# (fawazahmed0/youtube-uploader, Puppeteer) + linouk23 Selenium constants. studio.youtube.com
# is Polymer "Shady DOM" (NOT native shadow DOM) → these all resolve from the FLAT document
# with a plain querySelector; no shadow-piercing needed. Re-verify if uploads start failing.
# [[multi-platform-publish]]
FILE_INPUT_SEL = "input[type=file]"  # hidden <input type=file>; set via DOM.setFileInputFiles
# Title + description are contenteditable DIVs that SHARE id="textbox" — query the pair and
# index in: [0]=title, [1]=description (description mounts slightly later). querySelector
# alone returns only the title, so callers use querySelectorAll('[id="textbox"]').
TEXTBOX_SEL = '[id="textbox"]'
NOT_MADE_FOR_KIDS_SEL = "tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']"
VISIBILITY_PUBLIC_SEL = '#privacy-radios *[name="PUBLIC"]'
VISIBILITY_PRIVATE_SEL = '#privacy-radios *[name="PRIVATE"]'  # safety baseline for the schedule path
NEXT_BUTTON_SEL = "#next-button"  # clicked until Visibility shows; the step count differs per channel
DONE_BUTTON_SEL = "#done-button"  # final Publish/Save; aria-disabled=true ⇒ not ready/an error, wait
NEXT_READY_TIMEOUT_S = 90   # YouTube keeps Next disabled until made-for-kids is set + the step renders
DONE_READY_TIMEOUT_S = 240  # the final Publish/Schedule button is gated on the upload check finishing
STEP_MOVE_TIMEOUT_S = 15    # a Next click showing on the stepper; past this the click was lost
STATE_READ_TRIES = 4        # a read of the wizard that lands mid-render, before it counts as empty
UPLOAD_STALL_S = 300        # the progress line unchanged this long: the line has died
UPLOAD_MAX_S = 1800         # the ceiling on one upload, however steadily it moves
SERVER_CHECK_TRIES = 4      # reading the video back after Publish: YouTube can lag a few seconds
SERVER_CHECK_WAIT_S = 5

# --- SCHEDULED PUBLISH (Visibility step → "Schedule") -----------------------------------------
# NET-NEW and NOT yet live-verified against Studio's DOM (no gold-standard reference for the
# schedule controls). The driver below tries several selector + text strategies for the Schedule
# radio and the date/time fields, and the caller BAILS SAFELY (never clicks Done) unless the
# Schedule radio is confirmed — so a selector miss leaves the upload mid-wizard for a manual
# schedule, never an accidental publish-now. Re-verify the selectors on a live channel.
# [[drama-schedule-post-existing-clip]] [[multi-platform-publish]]
_YT_SCHEDULE_JS = r"""
(function(){
  var DATE = __DATE__, TIME = __TIME__;   // DATE "YYYY-MM-DD", TIME "HH:MM" (24h local)
  var sleep=function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
  var vis=function(el){ if(!el) return false; var r=el.getBoundingClientRect(); return r.width>0 && r.height>0; };
  // PLAIN .click() only. A synthetic mousedown BEFORE a click makes Polymer's gesture layer treat
  // the click as a suppressed "ghost click" (stopImmediatePropagation) — that's exactly why the
  // calendar day / final button weren't registering. A bare .click() carries no mousedown so it
  // activates ytcp/paper controls cleanly.
  var click=function(el){ if(!el) return; try{ el.click(); }catch(e){} };
  var txt=function(el){ return ((el&&(el.innerText||el.textContent))||'').trim(); };
  var dp=DATE.split('-'); var ty=+dp[0], tm=+dp[1], tdd=+dp[2];
  var dObj=new Date(ty, tm-1, tdd);
  var dayStr=String(tdd);
  var monthLabel=dObj.toLocaleDateString('en-US',{month:'short',year:'numeric'});            // "Jul 2026"
  var monthLong=dObj.toLocaleDateString('en-US',{month:'long',year:'numeric'});              // "July 2026"
  var yStr=String(ty);
  // tolerant: accept the month block whose label matches EITHER "Jul 2026" or "July 2026"
  var labelMatches=function(s){ s=(s||'').trim(); return s===monthLabel||s===monthLong; };
  var dateStr=dObj.toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'}); // "Jul 4, 2026"
  var labelsSeen=[];   // every .calendar-month-label text we walk past (surfaced to the Log)
  // EXACT time — YT's time field is free-typeable, so type the minute the operator set (8:19),
  // do NOT snap to a 15-min listbox option (that's what was turning 8:19 into 8:30).
  var H=+TIME.split(':')[0], Mi=+TIME.split(':')[1];
  var timeStr=((H%12)||12)+':'+('0'+Mi).slice(-2)+' '+(H>=12?'PM':'AM');                       // "8:19 AM"
  var trig=function(){ return document.querySelector('#datepicker-trigger'); };
  var trigText=function(){ var t=document.querySelector('#datepicker-trigger .dropdown-trigger-text'); return t?txt(t):''; };
  var timeInput=function(){ var c=document.querySelector('#time-of-day-container'); return c?c.querySelector('input'):null; };
  // The date input inside the open picker: prefer one whose value already looks like a date
  // ("Jun 30, 2026"); else the first visible input in the date picker. Selector-agnostic so it
  // survives YT markup drift (ytcp-datetime-picker / ytcp-date-picker / tp-yt-paper-input).
  var dateInput=function(){
    var cands=[].slice.call(document.querySelectorAll(
      'ytcp-date-picker input,#datepicker-trigger input,ytcp-datetime-picker tp-yt-paper-input input'));
    for(var i=0;i<cands.length;i++){ var v=(cands[i].value||'').trim();
      if(vis(cands[i]) && /[A-Za-z]{3,}\s+\d{1,2},?\s*\d{4}/.test(v)) return cands[i]; }
    for(var k=0;k<cands.length;k++){ if(vis(cands[k])) return cands[k]; }
    return null;
  };
  // "Schedule" is a TOGGLE mode (#second-container) vs "Save or publish" (#first-container). It's
  // engaged once the date trigger is shown. Click #second-container-expand-button to switch to it.
  // "shown" is stricter than vis(): offsetParent==null when the element (or an ancestor) is
  // display:none, so a #datepicker-trigger that's still in the COLLAPSED Schedule card doesn't
  // count as "we're in Schedule mode" (that false-positive would skip the toggle silently).
  var shown=function(el){ return vis(el) && el.offsetParent!==null; };
  var inScheduleMode=function(){ var t=trig(); return !!(t && shown(t)); };
  var pickDay=function(){
    var months=[].slice.call(document.querySelectorAll('.calendar-month'));
    for(var i=0;i<months.length;i++){
      var lbl=months[i].querySelector('.calendar-month-label');
      var lt=txt(lbl); if(lt && labelsSeen.indexOf(lt)<0) labelsSeen.push(lt);
      if(!lbl || !labelMatches(lt)) continue;
      var days=[].slice.call(months[i].querySelectorAll('span.calendar-day'));
      for(var j=0;j<days.length;j++){
        if(/invisible|disabled/.test(days[j].className||'')) continue;
        if(txt(days[j])===dayStr){ days[j].scrollIntoView({block:'center'}); click(days[j]); return true; }
      }
    }
    return false;
  };
  var pickTime=function(){
    var items=[].slice.call(document.querySelectorAll('ytcp-time-of-day-picker tp-yt-paper-item,tp-yt-paper-dialog tp-yt-paper-item'));
    for(var i=0;i<items.length;i++){
      if(txt(items[i]).toUpperCase()===timeStr.toUpperCase()){ items[i].scrollIntoView({block:'center'}); click(items[i]); return true; }
    }
    return false;
  };
  return (async function(){
    var out={ok:true, scheduleRadio:false, dateSet:false, timeSet:false, dateStr:dateStr, timeStr:timeStr};
    try{
      // 1) Switch to Schedule mode. The mode toggle is #second-container-expand-button, but the
      //    whole "Schedule" header row is clickable too — poke EVERY plausible target each round
      //    (chevron, header, "Schedule" title, the container) + a keyboard Enter on the focused
      //    button. Diagnostics (toggleSeen/lastClicked) surface in the Log if it still won't switch.
      var SCHED_TARGETS=['#second-container-expand-button',
                         '#second-container .early-access-header',
                         '#second-container .early-access-header-title',
                         '#second-container #visibility-title',
                         '#second-container'];
      out.toggleSeen=false;
      out.trigBefore=inScheduleMode();   // true here = mode-detection false-positive smell
      for(var a=0; a<50 && !inScheduleMode(); a++){
        for(var ti=0; ti<SCHED_TARGETS.length; ti++){
          var e=document.querySelector(SCHED_TARGETS[ti]);
          if(e && vis(e)){ out.toggleSeen=true; out.lastClicked=SCHED_TARGETS[ti]; click(e); }
        }
        var tg=document.querySelector('#second-container-expand-button');
        if(tg && vis(tg)){ try{ tg.focus();
          ['keydown','keyup'].forEach(function(k){ tg.dispatchEvent(new KeyboardEvent(k,{bubbles:true,key:'Enter',code:'Enter',keyCode:13,which:13})); });
        }catch(e){} }
        await sleep(500);
      }
      var sc=document.querySelector('#second-container');
      out.secondState=sc?String((sc.getAttribute('aria-expanded')||sc.getAttribute('aria-selected')||sc.className||'')).slice(0,80):'no-#second-container';
      if(!inScheduleMode()){
        out.ok=false;
        out.error='could not enter Schedule mode — toggleSeen='+out.toggleSeen+' lastClicked='+(out.lastClicked||'-')+' second='+out.secondState+' (selectors may have changed)';
        return out;
      }
      out.scheduleRadio=true; out.curDate=trigText(); await sleep(400);
      // 2) DATE — the field is TYPEABLE (the calendar popup has a date input showing e.g.
      //    "Jun 30, 2026"). TYPE the target date — the same reliable path the time uses — because
      //    clicking calendar cells is unreliable (YT can ignore synthetic cell clicks, so it kept
      //    YT's default "tomorrow"). Click the day cell only as a fallback.
      out.dateMethod='';
      if(trigText()!==dateStr){
        click(trig()); await sleep(900);
        var di=dateInput();
        if(di){
          out.dateMethod='type'; out.dateInVal0=(di.value||'').trim();
          try{di.focus();}catch(e){}
          var sv=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value');
          try{ sv.set.call(di,''); }catch(e){ di.value=''; }
          di.dispatchEvent(new Event('input',{bubbles:true})); await sleep(150);
          try{ sv.set.call(di,dateStr); }catch(e){ di.value=dateStr; }
          di.dispatchEvent(new Event('input',{bubbles:true}));
          di.dispatchEvent(new Event('change',{bubbles:true}));
          await sleep(500);
          ['keydown','keyup'].forEach(function(k){ try{ di.dispatchEvent(new KeyboardEvent(k,{bubbles:true,key:'Enter',code:'Enter',keyCode:13,which:13})); }catch(e){} });
          try{ di.blur(); }catch(e){}
          await sleep(700);
          out.dateInVal=(di.value||'').trim();
        }
        // fallback: click the calendar day cell if typing didn't land
        if(trigText()!==dateStr){
          out.dateMethod=(out.dateMethod?out.dateMethod+'+cell':'cell');
          for(var b=0; b<8 && trigText()!==dateStr; b++){ pickDay(); await sleep(500); }
        }
        await sleep(400);
      } else { out.dateMethod='already'; }
      out.labelsSeen=labelsSeen.join('|');   // what month labels the calendar actually showed
      out.trigAfter=trigText();
      out.dateSet=(trigText()===dateStr);
      // 3) TIME — the field is TYPEABLE: type the time straight in (more reliable than scrolling a
      //    96-row listbox), then confirm by clicking the matching option, else Enter + blur.
      var ti=timeInput();
      if(ti){
        click(ti); try{ti.focus();}catch(e){} await sleep(500);
        var setVal=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value');
        try{ setVal.set.call(ti, ''); }catch(e){ ti.value=''; }
        ti.dispatchEvent(new Event('input',{bubbles:true})); await sleep(200);
        try{ setVal.set.call(ti, timeStr); }catch(e){ ti.value=timeStr; }
        ti.dispatchEvent(new Event('input',{bubbles:true}));
        ti.dispatchEvent(new Event('change',{bubbles:true}));
        await sleep(700);
        var pk=pickTime();   // an exact-match option in the filtered listbox → click it
        if(!pk){
          ['keydown','keypress','keyup'].forEach(function(k){
            try{ ti.dispatchEvent(new KeyboardEvent(k,{bubbles:true,key:'Enter',code:'Enter',keyCode:13,which:13})); }catch(e){}
          });
          try{ ti.blur(); }catch(e){}
        }
        await sleep(500);
        out.timeRead=(ti.value||'').trim();
        out.timeSet = pk || out.timeRead.toUpperCase().replace(/\s/g,'')===timeStr.toUpperCase().replace(/\s/g,'');
      }
      return out;
    }catch(e){ out.ok=false; out.error=String((e&&e.message)||e); return out; }
  })();
})()
"""


def _yt_schedule_js(date_str: str, time_str: str) -> str:
    """Substitute the "YYYY-MM-DD"/"HH:MM" placeholders into :data:`_YT_SCHEDULE_JS`."""
    return _YT_SCHEDULE_JS.replace("__DATE__", json.dumps(str(date_str))).replace(
        "__TIME__", json.dumps(str(time_str))
    )


class YouTubePublishError(Exception):
    """A non-recoverable YouTube publish failure (no usable cookies, no Chrome, the
    Studio upload dialog never mounted, real selector drift) — the hub records it as a
    FAILED leg and never crashes the job."""


class WizardOutcome(NamedTuple):
    """How a run of the publish wizard ended. ``why`` is '' only when ``published``."""

    published: bool
    video_id: str
    why: str
    state: dict
    clicked: bool = False  # Publish was pressed, whether or not YouTube answered in time


class YouTubePublish:
    """CDP-driven studio.youtube.com publisher (cookie account, like TikTok)."""

    def __init__(self, chrome_path: str, profiles_root: Path) -> None:
        self._chrome = chrome_path
        self._profiles_root = Path(profiles_root)
        self._server = YouTubeInnertubePublish()
        _sweep_stale(self._profiles_root)  # reclaim publish-*/login-* profiles left behind

    async def stage(
        self,
        cookie_blob: str,
        media_path: Path | str,
        title: str = "",
        description: str = "",
        *,
        visibility: str = "public",
        auto_post: bool = True,
        schedule_at: str = "",
        on_step: Callable[[str], Awaitable[None]] | None = None,
        report_dir: Path | str | None = None,
        on_cookie: OnCookie | None = None,
    ) -> dict:
        """Upload ``media_path`` to the saved channel. Returns ``{ok, posted, note}``
        (plus ``stalled`` when the wizard never reached a published state, and ``refused`` when
        YouTube turned the upload down for the day). ``posted`` is
        True only when ``auto_post`` drove the wizard to Publish. ``schedule_at``
        ("YYYY-MM-DDTHH:MM", naive local) drives Studio's "Schedule" visibility instead of
        publishing now (``posted`` then means "scheduled"). Raises :class:`YouTubePublishError`
        on a catastrophic failure; on any failure the just-launched Chrome is killed (warm
        profile dir kept). ``report_dir``: where a stalled wizard leaves its ``youtube-fail-*``
        report — the row's folder; defaults to beside the clip. Studio renews the session it was
        opened with: the renewed cookies go to ``on_cookie`` before Chrome is killed, and the
        server check after it rides them (:mod:`youtube_session`)."""
        cookies = cookie_blob_to_cdp(cookie_blob)
        if not cookies:
            raise YouTubePublishError("บัญชี YouTube ที่บันทึกไว้ไม่มีคุกกี้ที่ใช้ได้")
        title = clean_studio_text(title, TITLE_MAX)
        description = clean_studio_text(description, DESCRIPTION_MAX)
        media_path = Path(media_path)
        if not media_path.is_file():
            raise YouTubePublishError(f"ไม่พบไฟล์สื่อ: {media_path}")
        profile = self._profiles_root / YOUTUBE_PROFILE_NAME
        last_err: Exception | None = None
        for _ in range(LAUNCH_ATTEMPTS):
            port = _free_port()
            proc = await asyncio.to_thread(self._launch, profile, port)
            try:
                ws_url = await self._browser_ws(port)
            except YouTubePublishError as e:
                last_err = e
                await asyncio.to_thread(_kill_tree, proc)  # KEEP the warm profile
                continue
            cleared = False
            try:
                cleared = await forget_youtube(ws_url)  # the profile is shared by every channel
                res = await self._stage(
                    ws_url, cookies, media_path, title, description, visibility,
                    auto_post, schedule_at, on_step, report_dir=report_dir,
                )
                break
            finally:
                try:
                    if cleared:
                        cookie_blob = await read_back(ws_url, cookies, on_cookie) or cookie_blob
                finally:
                    # YouTube has no "review window" model (unlike TikTok) — close the Chrome
                    # once the wizard finishes; the warm profile dir persists for next time.
                    await asyncio.to_thread(_kill_tree, proc)
        else:
            raise last_err or YouTubePublishError("เปิดเบราว์เซอร์ดีบักไม่สำเร็จ")
        if visibility == "public" and not schedule_at:
            return await self._confirm_on_server(cookie_blob, res, on_step)
        return res

    async def processing_outcome(self, cookie_blob: str, video_id: str) -> str:
        """YouTube's verdict on a posted clip. Up to a minute, so the hub asks after it has let go
        of the publish lock: nothing else may queue behind this wait."""
        return await self._server.processing_outcome(cookie_blob, video_id)

    # ---- launch / connect (mirrors cdp_publish) ----
    def _launch(self, profile: Path, port: int) -> subprocess.Popen:
        profile.mkdir(parents=True, exist_ok=True)
        mark_exited_cleanly(profile)  # its last Chrome was killed (chrome_clean_exit)
        args = [
            self._chrome,
            f"--user-data-dir={profile}",
            f"--remote-debugging-port={port}",
            "--remote-allow-origins=*",
            "--no-first-run",
            "--no-default-browser-check",
            HIDE_CRASH_RESTORE_BUBBLE,
            # Keep the renderer full-speed even unfocused (the publish window opens behind
            # the app) — same rationale as the TikTok publish launch flags.
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            "--window-size=1280,900",
            "about:blank",  # inject cookies BEFORE navigating to the (authed) upload page
        ]
        log.info("launching youtube publish Chrome on port %d: %s", port, profile.name)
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
                try:
                    resp = await client.get(url)
                    if resp.status_code == 200:
                        ws = resp.json().get("webSocketDebuggerUrl")
                        if ws:
                            return ws
                except (httpx.HTTPError, ValueError):
                    pass  # debug server not up yet
                await asyncio.sleep(0.3)
        raise YouTubePublishError("Chrome ไม่เปิด endpoint สำหรับดีบัก")

    async def _stage(
        self,
        ws_url: str,
        cookies: list[dict],
        media_path: Path,
        title: str,
        description: str,
        visibility: str,
        auto_post: bool,
        schedule_at: str,
        on_step: Callable[[str], Awaitable[None]] | None,
        *,
        report_dir: Path | str | None = None,
    ) -> dict:
        try:
            async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
                conn = _Conn(ws)
                await conn.cmd("Storage.setCookies", {"cookies": cookies})
                session = await self._attach_page(conn)
                with contextlib.suppress(Exception):
                    await conn.cmd("Page.enable", session_id=session)
                await self._narrate(on_step, "🌐 เปิดหน้าอัปโหลด YouTube Studio…")
                await conn.cmd("Page.navigate", {"url": YOUTUBE_UPLOAD_URL}, session_id=session)
                with contextlib.suppress(Exception):
                    await conn.cmd("Page.bringToFront", session_id=session)
                node = await self._wait_file_input(conn, session)
                if not node:
                    raise YouTubePublishError(
                        "ไม่พบหน้าอัปโหลด YouTube / ช่องไฟล์ (ตรวจ selector กับ DOM จริง)"
                    )
                await self._narrate(on_step, "📎 กำลังอัปโหลดคลิป…")
                await conn.cmd(
                    "DOM.setFileInputFiles",
                    {"files": [str(media_path)], "nodeId": node},
                    session_id=session,
                )
                await self._narrate(on_step, "📝 กำลังกรอกชื่อ/รายละเอียด…")
                if title:
                    await self._set_textbox(conn, session, 0, title)  # [0] = title
                if description:
                    await self._set_textbox(conn, session, 1, description)  # [1] = description
                if schedule_at:
                    scheduled, note = await self._schedule_publish_wizard(
                        conn, session, schedule_at, on_step
                    )
                    vid = await self._capture_video_id(conn, session)
                    return {"ok": True, "posted": scheduled, "note": note,
                            "url": _watch_url(vid), "post_id": vid}
                if not auto_post:
                    vid = await self._capture_video_id(conn, session)
                    return {
                        "ok": True,
                        "posted": False,
                        "note": "อัปโหลดคลิปขึ้น YouTube แล้ว — ตั้งค่าและกดเผยแพร่เอง",
                        "url": _watch_url(vid), "post_id": vid,
                    }
                outcome = await self._run_publish_wizard(conn, session, visibility, on_step)
                video_id = outcome.video_id or await self._capture_video_id(conn, session)
                why = outcome.why
                if why:  # the page is still up: this is the only moment it can be recorded
                    why += await self._leave_report(
                        conn, session, Path(report_dir or media_path.parent), why, outcome.state
                    )
        except YouTubePublishError:
            raise
        except Exception as e:  # _Conn raises CdpPublishError; surface it as ours
            raise YouTubePublishError(str(e)) from e
        if outcome.published or (outcome.clicked and video_id):
            # A click YouTube did not answer in time may still have landed, and a stalled leg is
            # uploaded again: that is how a clip goes out twice. The server settles it, see
            # _confirm_on_server. With no id to ask about, it stays a stall.
            return {"ok": True, "posted": True, "note": "เผยแพร่คลิปขึ้น YouTube แล้ว",
                    "url": _watch_url(video_id), "post_id": video_id,
                    "unconfirmed": not outcome.published}
        return {
            "ok": True,
            "posted": False,
            "stalled": True,
            "refused": is_upload_limit(outcome.state),
            "note": why,
            "url": _watch_url(video_id), "post_id": video_id,
        }

    async def _confirm_on_server(
        self,
        cookie_blob: str,
        res: dict,
        on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> dict:
        """Ask YouTube itself whether a "published" video is public, instead of trusting a dialog.

        A video that reads back as not public is reported as uploaded-not-public, deliberately not
        as a failure: a failed leg is re-uploaded, and this video exists. A read that fails proves
        nothing, so a confirmed result stands and an unconfirmed one is not called posted.
        [[multi-platform-publish]]"""
        video_id = str(res.get("post_id") or "")
        if not res.get("posted") or not video_id:
            return res
        privacy = ""
        for attempt in range(SERVER_CHECK_TRIES):
            with contextlib.suppress(Exception):
                privacy = str((await self._server.video_state(cookie_blob, video_id)).get("privacy") or "")
            if privacy == "VIDEO_PRIVACY_PUBLIC":
                await self._narrate(on_step, "✅ YouTube ยืนยันแล้วว่าคลิปเป็นสาธารณะ")
                return res
            if attempt < SERVER_CHECK_TRIES - 1:
                await asyncio.sleep(SERVER_CHECK_WAIT_S)
        if not privacy:
            log.info("youtube video %s: could not read its privacy back", video_id)
            if not res.get("unconfirmed"):
                return res
            return {**res, "posted": False,
                    "note": "กดเผยแพร่แล้วแต่ยังยืนยันไม่ได้ — ตรวจใน YouTube Studio ก่อนโพสต์ใหม่"}
        return {**res, "posted": False,
                "note": f"อัปคลิปแล้วแต่ YouTube ยังไม่ขึ้นเป็นสาธารณะ ({privacy}) — ตรวจใน YouTube Studio"}

    async def _capture_video_id(self, conn: _Conn, session: str) -> str:
        """YouTube's videoId, from wherever this page holds it: the link under the upload dialog
        (a Short's only home — the URL never carries it), the Studio URL, or #share-url.
        Best-effort: '' on any miss, so a capture failure never disturbs the publish.
        [[drama-schedule-post-existing-clip]]"""
        js = (
            "(function(){var o=[location.href||''];"
            "var a=document.querySelectorAll('ytcp-uploads-dialog a[href]');"
            "for(var i=0;i<a.length;i++)o.push(a[i].href||'');"
            "var e=document.querySelector('#share-url');"
            "if(e)o.push(e.value||e.textContent||e.getAttribute('href')||'');"
            "return JSON.stringify(o);})()"
        )
        try:
            links = json.loads(str(await self._eval(conn, session, js) or "[]"))
        except Exception:  # noqa: BLE001 — capture is best-effort
            return ""
        return next((vid for vid in map(video_id_in, links) if vid), "")[:32]

    async def _leave_report(
        self, conn: _Conn, session: str, folder: Path, why: str, state: dict
    ) -> str:
        """What the wizard looked like when it stopped: a screenshot and Studio's state, in the
        row's folder. Returns the tail the row's note carries. The customer's machine is the only
        place this can be seen, and it stops existing when Chrome closes. Best-effort: a report
        never replaces the real reason."""
        from . import __version__

        base = folder / f"youtube-fail-{time.strftime('%Y%m%d-%H%M%S')}"
        report = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "app_version": __version__,
                  "why": why, "state": state}
        with contextlib.suppress(Exception):
            folder.mkdir(parents=True, exist_ok=True)
            shot = await conn.cmd("Page.captureScreenshot", {"format": "png"}, session_id=session)
            base.with_suffix(".png").write_bytes(base64.b64decode(shot["data"]))
        try:
            base.with_suffix(".json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as e:
            log.info("youtube failure report not written: %s", e)
            return ""
        return f" · ภาพหน้าจอ: {base.name}.png"

    async def _attach_page(self, conn: _Conn) -> str:
        deadline = time.monotonic() + ATTACH_TIMEOUT_S
        while time.monotonic() < deadline:
            infos = (await conn.cmd("Target.getTargets")).get("targetInfos", [])
            page = next((t for t in infos if t.get("type") == "page"), None)
            if page:
                attached = await conn.cmd(
                    "Target.attachToTarget", {"targetId": page["targetId"], "flatten": True}
                )
                sid = attached.get("sessionId")
                if sid:
                    return sid
            await asyncio.sleep(0.3)
        raise YouTubePublishError("ไม่พบแท็บหน้าเพจให้ควบคุม")

    async def _wait_file_input(self, conn: _Conn, session: str) -> int | None:
        deadline = time.monotonic() + STAGE_TIMEOUT_S
        while time.monotonic() < deadline:
            with contextlib.suppress(Exception):  # DOM mid-navigation — keep polling
                doc = await conn.cmd("DOM.getDocument", {"depth": 0}, session_id=session)
                root = doc.get("root", {}).get("nodeId")
                if root:
                    qs = await conn.cmd(
                        "DOM.querySelector",
                        {"nodeId": root, "selector": FILE_INPUT_SEL},
                        session_id=session,
                    )
                    if qs.get("nodeId"):
                        return qs["nodeId"]
            await asyncio.sleep(POLL_S)
        return None

    # ---- DOM helpers (Runtime.evaluate) ----
    async def _eval(
        self, conn: _Conn, session: str, expression: str, *, await_promise: bool = False
    ) -> object:
        res = await conn.cmd(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": await_promise},
            session_id=session,
        )
        return (res.get("result") or {}).get("value")

    async def _click_selector(self, conn: _Conn, session: str, selector: str) -> bool:
        """Click the first element matching ``selector`` (flat DOM). Returns False if it
        didn't resolve. Used for the privacy radio + made-for-kids."""
        expr = (
            "(function(sel){var el=document.querySelector(sel);"
            "if(!el)return false;el.click();return true;})(" + json.dumps(selector) + ")"
        )
        return bool(await self._eval(conn, session, expr))

    async def _set_textbox(self, conn: _Conn, session: str, index: int, text: str) -> bool:
        """Commit text to the nth contenteditable #textbox (0=title, 1=description).

        The boxes share id="textbox", so we query the PAIR with querySelectorAll and index
        in (description mounts after the title — we poll for it). Polymer ignores a naive
        ``textContent=`` assignment, so we focus the box then commit via a REAL key-input
        event (``Input.insertText`` — what the maintained gold-standard relies on), with a
        Shady-DOM ``__shady_native_textContent`` fallback only if the keystroke didn't land.
        Best-effort: returns False if the box never mounted. [[multi-platform-publish]]"""
        i = str(int(index))
        focus_js = (
            "(function(i){var b=document.querySelectorAll(" + json.dumps(TEXTBOX_SEL) + ");"
            "if(b.length<=i)return false;var el=b[i];el.focus();"
            "try{el.__shady_native_textContent='';}catch(e){}"  # Shady-DOM native clear
            "el.textContent='';return true;})(" + i + ")"
        )
        deadline = time.monotonic() + TEXTBOX_WAIT_S
        focused = False
        while time.monotonic() < deadline:
            if await self._eval(conn, session, focus_js):
                focused = True
                break
            await asyncio.sleep(0.5)
        if not focused:
            return False
        # Real key-input event into the focused box (fires the input/keyup Polymer binds to).
        with contextlib.suppress(Exception):
            await conn.cmd("Input.insertText", {"text": text}, session_id=session)
        # Fallback ONLY if the keystroke didn't land, then nudge the binding to commit.
        commit_js = (
            "(function(i,t){var b=document.querySelectorAll(" + json.dumps(TEXTBOX_SEL) + ");"
            "if(b.length<=i)return;var el=b[i];"
            "if((el.textContent||'').trim()===''&&t){"
            "try{el.__shady_native_textContent=t;}catch(e){el.textContent=t;}}"
            "el.dispatchEvent(new Event('input',{bubbles:true}));"
            "el.dispatchEvent(new Event('change',{bubbles:true}));})("
            + i + "," + json.dumps(text) + ")"
        )
        await self._eval(conn, session, commit_js)
        await asyncio.sleep(STEP_DELAY_S)
        return True

    async def _set_not_for_kids(self, conn: _Conn, session: str) -> bool:
        """Click 'No, it's not made for kids' and VERIFY it stuck. YouTube blocks Next until this
        is declared, and a single best-effort click sometimes missed (the radio mounts a beat late),
        so POLL up to ~30s, clicking until it reads checked. Returns True once confirmed."""
        sel = json.dumps(NOT_MADE_FOR_KIDS_SEL)
        js = (
            "(function(s){var r=document.querySelector(s);if(!r)return false;"
            "var on=function(){return r.getAttribute('aria-checked')==='true'||r.hasAttribute('checked')||r.hasAttribute('active');};"
            "if(!on()){r.click();}return on();})(" + sel + ")"
        )
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            with contextlib.suppress(Exception):
                if await self._eval(conn, session, js):
                    return True
            await asyncio.sleep(0.8)
        return False

    async def _click_when_ready(
        self, conn: _Conn, session: str, selector: str, timeout: float
    ) -> str:
        """Poll until ``selector`` exists AND is ENABLED, then click it. Returns 'clicked',
        'missing' (never appeared), or 'timeout' (appeared but stayed disabled). Used for Next and
        the final Publish/Schedule — YouTube keeps them disabled while the upload is still checking,
        so we WAIT (step-by-step) instead of racing a fixed sleep."""
        # Click with a PLAIN host .click() — the proven activation for ytcp-button. Do NOT precede it
        # with a synthetic mousedown: Polymer's gesture layer treats a click that follows a synthetic
        # mousedown as a "ghost click" and SUPPRESSES it (stopImmediatePropagation), so the button's
        # own handler never fires — which is the "the Publish/Schedule button doesn't get pressed"
        # regression. A bare .click() carries no preceding mousedown, so it's not suppressed.
        js = (
            "(function(sel){var n=document.querySelector(sel);"
            "if(!n)return 'missing';"
            "if(n.getAttribute('aria-disabled')==='true'||n.disabled||n.hasAttribute('hidden'))"
            "return 'disabled';"
            "n.click();"
            "return 'clicked';})(" + json.dumps(selector) + ")"
        )
        deadline = time.monotonic() + timeout
        seen = False
        while time.monotonic() < deadline:
            r = "missing"
            with contextlib.suppress(Exception):
                r = await self._eval(conn, session, js)
            if r == "clicked":
                return "clicked"
            if r != "missing":
                seen = True
            await asyncio.sleep(1.0)
        return "timeout" if seen else "missing"

    async def _wait_finalized(self, conn: _Conn, session: str, timeout: float = 45) -> bool:
        """After clicking Publish/Schedule, WAIT for YouTube to actually COMMIT it before returning —
        the upload dialog transitions to a success/processing confirmation, or the final button
        disappears. Without this the caller kills Chrome before YouTube saves, leaving only the
        auto-saved DRAFT (the bug where scheduled videos showed as 'Draft'). [[multi-platform-publish]]"""
        # Each poll also DISMISSES YouTube's "We're still checking your content" warning — the
        # SCHEDULE variant has one "Got it" button, the PUBLISH variant has "Publish anyway" / "Go
        # back". For clips with a copyright/content-ID claim YT gates the final commit behind it, so
        # we click the PROCEED button (matched by substring, e.g. "publish anyway") and NEVER the
        # cancel ("Go back"/"Cancel"). Without this the schedule never finalizes → stays a draft.
        js = (
            "(function(){"
            "var OK=['got it','anyway','continue','confirm','เข้าใจแล้ว','รับทราบ','ตกลง','ดำเนินการต่อ'];"
            "var NO=['go back','back','cancel','keep','ยกเลิก','กลับ','แก้ไข','edit','review','ตรวจ'];"
            "var bs=document.querySelectorAll('ytcp-confirmation-dialog ytcp-button,"
            "ytcp-checks-warning-dialog ytcp-button,tp-yt-paper-dialog ytcp-button,ytcp-dialog ytcp-button,"
            "[role=alertdialog] ytcp-button,ytcp-confirmation-dialog tp-yt-paper-button,"
            "tp-yt-paper-dialog tp-yt-paper-button,[role=alertdialog] tp-yt-paper-button');"
            "for(var i=0;i<bs.length;i++){var b=bs[i];var br=b.getBoundingClientRect();"
            "if(br.width===0&&br.height===0)continue;"
            "if(b.getAttribute('aria-disabled')==='true'||b.disabled)continue;"
            "var bt=((b.innerText||b.textContent)||'').trim().toLowerCase();if(!bt)continue;"
            "var deny=false;for(var d=0;d<NO.length;d++){if(bt.indexOf(NO[d])>=0){deny=true;break;}}"
            "if(deny)continue;"
            "var ok=false;for(var k=0;k<OK.length;k++){if(bt.indexOf(OK[k])>=0){ok=true;break;}}"
            "if(ok){try{b.click();}catch(e){}}}"
            "var confirm=document.querySelector('ytcp-uploads-still-processing-dialog,"
            "ytcp-video-share-dialog,ytcp-uploads-success-dialog,#share-url');"
            "if(confirm)return 'done';"
            "var done=document.querySelector('#done-button');"
            "if(!done)return 'done';"
            "var r=done.getBoundingClientRect();"
            "if(r.width===0&&r.height===0)return 'done';"
            "return 'pending';})()"
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            r = "pending"
            with contextlib.suppress(Exception):
                r = await self._eval(conn, session, js)
            if r == "done":
                await asyncio.sleep(2.5)  # let YouTube flush the commit before Chrome is killed
                return True
            await asyncio.sleep(1.0)
        return False

    async def _wizard_state(self, conn: _Conn, session: str) -> dict:
        """What Studio is showing right now (see :data:`WIZARD_STATE_JS`). A read that fails
        mid-render ("execution context destroyed") says nothing about the wizard, so it is read
        again; only one that never answers comes back empty."""
        for attempt in range(STATE_READ_TRIES):
            with contextlib.suppress(Exception):
                state = json.loads(str(await self._eval(conn, session, WIZARD_STATE_JS) or "{}"))
                if state.get("steps"):
                    return state
            if attempt < STATE_READ_TRIES - 1:
                await asyncio.sleep(0.5)
        return {}

    async def _wait_step_moved(self, conn: _Conn, session: str, was: object) -> dict:
        """The state once the stepper leaves step ``was``, or the last read when it never does: a
        click is not an advance, and on a slow machine the next one landing mid-transition is
        lost. The caller reads the result and clicks again."""
        deadline = time.monotonic() + STEP_MOVE_TIMEOUT_S
        state: dict = {}
        while time.monotonic() < deadline:
            state = await self._wizard_state(conn, session)
            if state.get("selected", was) != was or state.get("visibility") or state.get("error"):
                break
            await asyncio.sleep(0.25)
        return state

    async def _walk_to_visibility(
        self, conn: _Conn, session: str, on_step: Callable[[str], Awaitable[None]] | None = None
    ) -> dict:
        """From Details to the Visibility step: declare NOT-made-for-kids, then click Next until
        Visibility is ON SCREEN, reading the stepper after every click. Returns the last state;
        :func:`wizard_problem` says what it means. Shared by the publish-now and schedule paths.

        Three fixed clicks is what a plain channel needs, and what this did: a channel with more
        steps was left short of Visibility with Publish shut, 240 s of "timeout" and no reason.
        It stops early on Studio's own error, or on a step flagged in error with Next shut, where
        waiting cannot help."""
        await self._narrate(on_step, "👶 ตั้ง 'ไม่ได้ทำเพื่อเด็ก'…")
        await self._set_not_for_kids(conn, session)
        state = await self._wizard_state(conn, session)
        for _ in range(MAX_WIZARD_CLICKS):
            steps = state.get("steps") or []
            index = state.get("selected", -1)
            if state.get("visibility") or state.get("error"):
                break
            if 0 <= index < len(steps) and steps[index].get("state") == "error" and (
                (state.get("next") or {}).get("disabled")
            ):
                break
            await self._narrate(
                on_step, f"➡️ ไปขั้นถัดไป ({index + 1}/{len(steps)} {step_title(state)})…"
            )
            r = await self._click_when_ready(conn, session, NEXT_BUTTON_SEL, NEXT_READY_TIMEOUT_S)
            if r != "clicked":
                return await self._wizard_state(conn, session)
            state = await self._wait_step_moved(conn, session, index)
        return state

    async def _choose_public(self, conn: _Conn, session: str) -> bool:
        """Pick Public and read it back. The click was never checked: a radio that did not take
        leaves the video private under a job that says public."""
        js = (
            "(function(s){var r=document.querySelector(s);if(!r)return false;"
            "if(r.getAttribute('aria-checked')!=='true')r.click();"
            "return r.getAttribute('aria-checked')==='true';})("
            + json.dumps(VISIBILITY_PUBLIC_SEL) + ")"
        )
        deadline = time.monotonic() + TEXTBOX_WAIT_S
        while time.monotonic() < deadline:
            with contextlib.suppress(Exception):
                if await self._eval(conn, session, js):
                    return True
            await asyncio.sleep(0.5)
        return False

    async def _wait_upload_finished(
        self, conn: _Conn, session: str, on_step: Callable[[str], Awaitable[None]] | None = None
    ) -> dict:
        """Hold the wizard until the bytes are up, and return the state.

        Publish is open from 13% on, and pressing it then asks to "keep this browser tab open
        until uploading completes" — but the driver closes Chrome right after, which left the video
        VIDEO_STATUS_UPLOADED, unfinished, under a job reading published (measured). A slow line
        is not a failure, so this waits as long as the percent moves."""
        deadline = time.monotonic() + UPLOAD_MAX_S
        moved_at = time.monotonic()
        last, told = None, -1
        while True:
            state = await self._wizard_state(conn, session)
            if not state.get("uploading") or state.get("error"):
                return state
            percent = upload_percent(state)
            now = time.monotonic()
            if state.get("progress") != last:
                last, moved_at = state.get("progress"), now
            if now - moved_at > UPLOAD_STALL_S or now > deadline:
                return {**state, "uploadStuck": True}
            if percent >= told + 10:
                told = percent
                await self._narrate(on_step, f"⏫ กำลังส่งคลิปขึ้น YouTube {percent}%…")
            await asyncio.sleep(POLL_S)

    async def _run_publish_wizard(
        self, conn: _Conn, session: str, visibility: str,
        on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> WizardOutcome:
        """Publish-now path: walk to Visibility, pick PUBLIC, let the upload finish, then click
        Publish and wait for YouTube to take it. ``published`` is True only when it did; anything
        else names why, in Studio's words where it gave any. [[multi-platform-publish]]"""
        state = await self._walk_to_visibility(conn, session, on_step)
        video_id = video_id_in(state.get("link"))
        why = wizard_problem(state)
        if why:
            return WizardOutcome(False, video_id, why, state)
        if visibility == "public":
            await self._narrate(on_step, "🔓 ตั้งเป็นสาธารณะ…")
            if not await self._choose_public(conn, session):
                why = "เลือก “สาธารณะ” ไม่ติด จึงไม่กดเผยแพร่ (กันคลิปค้างเป็นส่วนตัว)"
                return WizardOutcome(False, video_id, why, state)
        state = await self._wait_upload_finished(conn, session, on_step)
        video_id = video_id or video_id_in(state.get("link"))
        why = wizard_problem(state)
        if why:
            return WizardOutcome(False, video_id, why, state)
        await self._narrate(on_step, "⏳ รอปุ่มเผยแพร่พร้อม (YouTube ตรวจไฟล์อยู่)…")
        r = await self._click_when_ready(conn, session, DONE_BUTTON_SEL, DONE_READY_TIMEOUT_S)
        await self._narrate(on_step, f"🔘 กดปุ่ม Publish → {r}")
        if r != "clicked":
            state = await self._wizard_state(conn, session)
            why = wizard_problem(state) or f"ปุ่มเผยแพร่ไม่เปิดให้กด ({r})"
            return WizardOutcome(False, video_id, why, state)
        await self._narrate(on_step, "⏳ รอ YouTube ยืนยันการเผยแพร่…")
        fin = await self._wait_finalized(conn, session)  # only True once YT actually commits (not a draft)
        await self._narrate(on_step, f"{'✅' if fin else '⚠'} YouTube {'ยืนยันแล้ว' if fin else 'ยังไม่ยืนยัน (อาจเป็น draft)'}")
        why = "" if fin else "กดเผยแพร่แล้วแต่ YouTube ยังไม่ยืนยัน (อาจเป็น draft)"
        return WizardOutcome(fin, video_id, why, state, clicked=True)

    async def _schedule_publish_wizard(
        self, conn: _Conn, session: str, schedule_at: str,
        on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> tuple[bool, str]:
        """Drive Studio's Visibility-step "Schedule" (separate collapsible card). SAFETY FIRST: set
        PRIVATE as a baseline so a failed schedule leaves the video PRIVATE — it can NEVER post
        publicly by accident — and never click the final button unless the Schedule controls
        confirmed. Schedule-control selectors still NEED LIVE VERIFICATION. Returns (scheduled,
        note). [[drama-schedule-post-existing-clip]]"""
        date_part, _, time_part = schedule_at.partition("T")
        if not date_part or not time_part:
            return False, "เวลาที่ตั้งไม่ถูกต้อง — ตั้งเวลาเองในหน้าต่าง"
        state = await self._walk_to_visibility(conn, session, on_step)
        why = wizard_problem(state)
        if why:
            return False, f"{why} — ยังไม่ได้ตั้งเวลา ตั้งเวลาเองในหน้าต่าง"
        # NB: do NOT pre-click a Private radio — "Schedule" is a TOGGLE MODE vs "Save or publish",
        # so selecting Private would switch OUT of Schedule mode and fight the driver below. If the
        # Schedule toggle can't engage, the driver bails + we never click the final button, so the
        # upload is left as a private DRAFT — never published (safety is preserved by the bail).
        await self._narrate(on_step, f"🗓 กำลังเข้าโหมด Schedule + ตั้งวัน/เวลา ({schedule_at})…")
        try:
            res = await self._eval(
                conn, session, _yt_schedule_js(date_part, time_part[:5]), await_promise=True
            )
        except Exception as e:  # _Conn raises CdpPublishError; treat any eval failure as a soft miss
            return False, f"ตั้งเวลา YouTube ผิดพลาด ({e}) — อัปไว้แบบ private แล้ว ตั้งเวลา/เผยแพร่เองในหน้าต่าง"
        if not (isinstance(res, dict) and res.get("scheduleRadio")):
            err = res.get("error") if isinstance(res, dict) else "?"
            return False, (
                f"ตั้งเวลา YouTube ไม่สำเร็จ (เปิด/หา กล่อง 'Schedule' ไม่ได้ [{err}]) — "
                "อัปคลิปไว้แบบ private แล้ว (ไม่ได้โพสต์สาธารณะ) ตั้งเวลาเองในหน้าต่าง"
            )
        # Surface the date/time outcome to the Log (pinpoints a calendar miss vs a time miss).
        await self._narrate(
            on_step,
            f"📅 วันที่ {'✓' if res.get('dateSet') else '✗'} "
            f"(วิธี:{res.get('dateMethod') or '-'} | เป้า:{res.get('dateStr') or '-'} | "
            f"ได้:{res.get('trigAfter') or '-'} | เห็นเดือน:{res.get('labelsSeen') or '-'}) · "
            f"เวลา {'✓' if res.get('timeSet') else '✗'} (เป้า:{res.get('timeStr') or '-'} | "
            f"ได้:{res.get('timeRead') or '-'})",
        )
        await asyncio.sleep(STEP_DELAY_S)
        state = await self._wait_upload_finished(conn, session, on_step)
        if state.get("error") or state.get("uploadStuck"):
            return False, f"{wizard_problem(state)} — ยังไม่ได้ตั้งเวลา ตั้งเวลาเองในหน้าต่าง"
        await self._narrate(on_step, "⏳ รอปุ่ม Schedule พร้อม (YouTube ตรวจไฟล์อยู่)…")
        r = await self._click_when_ready(conn, session, DONE_BUTTON_SEL, DONE_READY_TIMEOUT_S)
        await self._narrate(on_step, f"🔘 กดปุ่ม Schedule → {r}")
        if r != "clicked":
            return False, "กดปุ่ม Schedule ไม่ได้ (อาจติด error/กำลังตรวจไฟล์) — อัปไว้แบบ private แล้ว ตรวจในหน้าต่าง"
        await self._narrate(on_step, "⏳ รอ YouTube ยืนยันการตั้งเวลา…")
        if not await self._wait_finalized(conn, session):
            # The Schedule button was clicked but YouTube never confirmed → it kept only the DRAFT.
            return False, "กด Schedule แล้วแต่ YouTube ยังไม่ยืนยัน (ได้เป็น draft) — ลองใหม่ หรือกด Schedule เองในหน้าต่าง"
        warn = "" if (res.get("dateSet") and res.get("timeSet")) else " ⚠ วันที่/เวลาอาจตั้งไม่ครบ — ตรวจในหน้าต่าง"
        if res.get("trigBefore"):
            warn += " ⚠ (ตรวจพบโหมด Schedule อาจไม่ได้สลับจริง — ถ้าได้เป็น draft ให้แจ้ง)"
        return True, f"ตั้งเวลาโพสต์ YouTube {schedule_at} แล้ว{warn}"

    @staticmethod
    async def _narrate(on_step: Callable[[str], Awaitable[None]] | None, msg: str) -> None:
        if on_step is not None:
            with contextlib.suppress(Exception):
                await on_step(msg)
