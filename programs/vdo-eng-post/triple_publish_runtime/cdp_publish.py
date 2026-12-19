"""Stage a TikTok upload SERVER-SIDE as a saved account, via CDP.

Mirrors :mod:`cdp_login`: launch a throwaway Chrome with a fixed
``--remote-debugging-port``, but instead of capturing a fresh sign-in this
*injects the saved account's cookies* over the DevTools protocol, opens TikTok
Studio's upload page (so the page authenticates AS that account), attaches the
already-downloaded media file to the file input, and types the caption.

It then finalizes per the operator's chosen delivery method (``finalize``): post
publicly, post "Only me" (private), Save draft, or Schedule for a future time —
and ALWAYS leaves the window OPEN so a step that didn't land can be finished by
hand. ``finalize=""`` stages only (the manual showcase ① review path). This is the
"use the saved account to publish" path, the publishing analogue of how
labs.google accounts drive generation.

The live DOM steps (file input, caption editor) depend on TikTok Studio's markup;
the file-input selector is verified in the extension, the caption editor is the
Draft.js div. They may need re-verification when TikTok changes its DOM.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import random
import re
import subprocess
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import websockets

from .cdp_login import (
    LAUNCH_ATTEMPTS,
    LAUNCH_TIMEOUT_S,
    LAUNCH_TIMEOUT_VISIBLE_S,
    TIKTOK_LANG_COOKIES,
    TIKTOK_UI_ACCEPT_LANGUAGE,
    TIKTOK_UI_LOCALE,
    _TIKTOK_ACCOUNT_JS,
    _free_port,
    _kill_tree,
    _no_window,
    _posix_reap_by_token,
    _spawn_kwargs,
    _sweep_stale,
    cdp_cookie_to_blob,
    cookie_wanted,
    keep_tiktok_session,
    kept_tiktok_session,
)
from .chrome_clean_exit import HIDE_CRASH_RESTORE_BUBBLE, mark_exited_cleanly
from .chrome_window_icon import apply_async as _brand_chrome_window
from .launcher import popen_chrome
from .models import parse_schedule_at
from .text_sanitize import strip_special_chars
from .facebook_cdp_dom import release_unload_js
from .tiktok_continue_watch import Press, watch_continue_to_post
from .tiktok_post_flow import (
    POST_WAIT_S,
    PostCommit,
    PostFlow,
    PostVerdict,
    UploadRef,
    judge_item,
)
from .tiktok_post_truth import PostWatch
from .tiktok_schedule import schedule_js

log = logging.getLogger("triple_bot.cdp_publish")

# `?from=webapp` mimics how TikTok's own web app enters the uploader. Some sessions hit the
# generic "Something went wrong" init failure on the bare URL, so we navigate WITH the source
# param (used for the initial open AND every reload/recovery). [[tiktok-something-went-wrong-upload-retry]]
TIKTOK_UPLOAD_URL = "https://www.tiktok.com/tiktokstudio/upload?from=webapp"
TIKTOK_ORIGIN = "https://www.tiktok.com"
# The operator's OWN TikTok pages, opened on demand from Settings ▸ บัญชี TikTok so they can look
# at the account the app actually posts as (:meth:`CdpPublish.open_page`). The two Studio pages
# are fixed routes; "profile" is per-account (``/@handle``) and is resolved at open time.
# ⚠ Drafts is the SAME route as Posts — the ``?tab=draft`` query IS the tab, so it must survive
# any URL handling; drop it and the button silently opens Posts again.
TIKTOK_POSTS_URL = "https://www.tiktok.com/tiktokstudio/content"
TIKTOK_DRAFTS_URL = "https://www.tiktok.com/tiktokstudio/content?tab=draft"
TIKTOK_PAGES = ("profile", "posts", "drafts")
# TikTok's LIVE Manager — where a creator / affiliate goes live from the computer (the camera and
# the microphone are picked in the page; Go LIVE is pressed there by the operator).
LIVE_MANAGER_URL = "https://shop.tiktok.com/streamer"
# How often a publish that waits on an open LIVE Manager window looks again, and how often it says
# so again in the job's log while it waits.
LIVE_WAIT_POLL_S = 3.0
LIVE_WAIT_REMIND_S = 600.0
# A just-launched LIVE Manager Chrome has no window for a moment: it counts as open for this long
# before its first window shows (after that, no window means it was closed).
LIVE_FIRST_WINDOW_S = 20.0
# How long open_page waits for the live @handle read before falling back to the saved label.
# It is one SSR field on an already-loading page, so this only has to cover the first paint.
HANDLE_READ_TIMEOUT_S = 20.0
# A TikTok username: 2-24 of [A-Za-z0-9._]. Used to tell a real @handle from a hand-typed
# account label (Settings ▸ ✎ แก้ไขชื่อ lets the operator rename a row to anything), so a renamed
# row never builds a bogus /@… URL. [[tiktok-account-shows-generic-label]]
_HANDLE_RE = re.compile(r"^@?([A-Za-z0-9._]{1,24})$")
STAGE_TIMEOUT_S = 120  # wait for the upload page + its file input to appear
ATTACH_TIMEOUT_S = 15  # wait for a page target to drive
POLL_S = 1.0
# TikTok Studio's upload page sometimes renders a generic "Something went wrong / Retry" screen
# instead of the uploader (a transient server/throttle blip — the session is still valid). We
# recover it in place: click TikTok's Retry, else reload the page. Bounded so a genuinely broken
# page still fails with a clear message rather than looping forever.
UPLOAD_ERROR_RETRIES = 3          # how many Retry/reload passes before giving up
UPLOAD_ERROR_CHECK_EVERY_S = 4.0  # min gap between error-screen checks while waiting for the input
UPLOAD_ERROR_BACKOFF_S = 3.0      # base pause after a Retry/reload (a jitter is added on top)
UPLOAD_ERROR_REMOUNT_S = 45.0     # extra time granted a freshly-recovered page to mount the input
# A DISTINCT signal from the transient "Something went wrong" blip above: TikTok's
# "Too many uploading attempts. Try again later." toast is a server-side UPLOAD RATE-LIMIT.
# Retrying/reloading only ADDS to its attempt counter, so on detection the whole publish
# flow ABORTS (raises CdpThrottleError) with a wait-and-retry message rather than hammering
# it. [[tiktok-too-many-uploading-attempts-rate-limit]]
THROTTLE_MESSAGE = (
    "TikTok จำกัดการอัปโหลดชั่วคราว — ขึ้นข้อความ ‘Too many uploading attempts. Try again later.’ "
    "(อัปโหลดถี่เกินไป) ระบบหยุดลองใหม่อัตโนมัติแล้ว: พักสัก 15 นาที–2–3 ชั่วโมง (บางครั้งถึง 24 ชม.) "
    "ค่อยกด ‘โพสต์ใหม่’ อีกครั้ง · ลดจำนวนที่โพสต์พร้อมกันลง หรือโพสต์เองบางคลิปจะช่วยได้"
)
# TikTok sits behind Akamai, which can serve its OWN "Access Denied" interstitial before the
# request ever reaches TikTok — a bare error page with a "Reference #..." id and no TikTok UI at
# all. LIVE-OBSERVED 2026-08-11 on /setting while /upload and /content stayed fine, so it is
# per-PATH bot scoring, not a ban. It matters because the page looks like a slow load: without
# this the uploader just waits out its 90 s button poll and reports a generic miss, giving the
# operator no idea an edge block happened. [[tiktok-studio-ui-language-is-account-bound]]
EDGE_BLOCK_MESSAGE = (
    "TikTok (ผ่าน Akamai) บล็อกคำขอนี้ — ขึ้นหน้า ‘Access Denied’ ก่อนถึง TikTok เลย "
    "ไม่ใช่บัญชีโดนแบน และไม่ใช่เน็ตเสีย · มักหายเองใน 10–30 นาที: พักแล้วกด ‘โพสต์ใหม่’ อีกครั้ง "
    "· ถ้าเจอบ่อย ให้ลดการเปิด/ปิดหน้าต่างถี่ๆ หรือเข้า TikTok ด้วยเบราว์เซอร์ปกติสักครั้งก่อน"
)
# Product-image scrape, the fallback behind tiktok_shop.fetch_list_gallery: the PDP is a
# JS-rendered SPA (a raw fetch gets only an empty shell), so render it in a real (headed)
# Chrome and read the gallery from the live DOM. It must be HEADED — TikTok detects headless
# and serves a stripped 2-image preview; a real browser fully hydrates (~13s, via a client
# redirect). The window is placed off-screen so it never disturbs the operator.
PDP_SCRAPE_URLS = (
    "https://shop.tiktok.com/view/product/{pid}",
    "https://shop.tiktok.com/th/pdp/{pid}",
)
PDP_RENDER_TIMEOUT_S = 25  # normal wait for the interstitial→full-PDP redirect + hydrate
PDP_POLL_S = 0.8
# The stripped preview DOM is ~11 KB; the fully-hydrated PDP is ~300 KB. Only trust the
# gallery as "complete" (return early) once the DOM has grown past this — otherwise keep
# waiting (so we don't return the 2-image preview when the full 12 are still loading).
PDP_HYDRATED_LEN = 50_000
# If the page hasn't hydrated by here it's almost certainly an anti-bot captcha — bring
# the (otherwise off-screen) window to the front so the operator can solve the slider,
# then keep waiting this much longer for them to finish. We never auto-solve it.
PDP_CAPTCHA_REVEAL_S = 7
PDP_SOLVE_TIMEOUT_S = 90
# TikTok can answer a product page with a bare JSON document instead of a page:
# {"message":"The product is not currently available in your country or region."}. Seen on a
# customer's machine 2026-11-07, right after the slider was solved, for a product on their own
# showcase. Why TikTok said so there is not known. A JSON document never redirects or loads
# anything, so the scrape stops at it instead of waiting out PDP_SOLVE_TIMEOUT_S. The operator
# gets TikTok's own words: another JSON answer may mean something else entirely.
PDP_REFUSED_MESSAGE = (
    "TikTok ไม่เปิดหน้าสินค้านี้ให้ ({reason}) — ใช้รูปปกเดิมไปก่อน หรือกดแนบรูปจากเครื่อง"
)
PDP_NO_REASON = "TikTok ไม่ได้บอกเหตุผล"
_PDP_JSON_MESSAGE_RE = re.compile(r'"message"\s*:\s*"([^"]{1,200})"')
# The file input is verified in the extension (content/tiktok.js): a hidden
# input[type=file] in the top document (no iframe).
FILE_INPUT_SEL = "input[type=file]"
# Finalize actions — how the staged clip is delivered once it's uploaded. Maps 1:1 to the
# UI's เลือกวิธีลงคลิป (hub._FINALIZE_BY_MODE): "" = stage only (manual showcase review),
# POST = post publicly, PRIVATE = set "Only me" then post, DRAFT = Save draft, SCHEDULE =
# set date+time then Schedule. POST/PRIVATE/SCHEDULE all click the (single) finalize button;
# DRAFT clicks Save draft instead. [[publish-mode-selector]]
FINALIZE_NONE = ""
FINALIZE_POST = "post"
FINALIZE_PRIVATE = "private"
FINALIZE_DRAFT = "draft"
FINALIZE_SCHEDULE = "schedule"
# Every finalize action that ends in a published/scheduled clip on TikTok (i.e. not a draft
# and not stage-only) — used to gate the "block finalize if the requested product didn't tag"
# rule, which must NOT block a draft (a draft is reviewable before it ever posts).
_FINALIZE_PUBLISHES = frozenset({FINALIZE_POST, FINALIZE_PRIVATE, FINALIZE_SCHEDULE})
# How many times each PRE-POST step is attempted before it's given up on. WHY these exist:
# every one of these steps used to run EXACTLY ONCE, and a miss on any of them is a GATE —
# a failed product tag / unverified AI-label / unverified Disclose / unset "Only you" SKIPS
# the Post click, which the hub records as STAGED and the grid paints ✕ "โพสต์ไม่สำเร็จ". So a
# single flaky frame (a late-mounting modal, a React re-render that swallowed a synthetic
# click) cost the whole row, even though the retry costs nothing but seconds and can't
# double-post (nothing has been published yet at this point). Each step is re-attempted as a
# WHOLE — the product retry re-opens the Add-product modal from scratch (a half-finished modal
# is CLOSED first, see _close_product_modal), and the disclosure / privacy JS are idempotent
# (they read the switch state and only click when it's OFF), so a re-run of an
# already-satisfied step is a verified no-op rather than a toggle-back-off.
PRODUCT_TAG_ATTEMPTS = 3
DISCLOSURE_ATTEMPTS = 3
PRIVACY_ATTEMPTS = 3
# The caption is NOT a gate (a missed caption is flagged, never blocks Post) but it is part of
# "ทำครบทุกขั้นตอน", and re-inserting is safe: _caption_js does selectAll+insertText, i.e. it
# REPLACES the editor contents rather than appending, so a retry can't duplicate the text.
CAPTION_ATTEMPTS = 2
# How long leaving a page may hold Page.navigate before a leave-page prompt is looked for.
_LEAVE_TIMEOUT_S = 15.0
# A saved draft is given a moment before the window closes, so its trailing request finishes.
POST_SETTLE_S = 6
# After attaching the clip, wait this long for TikTok to INGEST it — the post editor
# (caption box, Add-product, Post button) only renders once the upload is accepted.
# Firing the later steps before that left the dropzone spinning + every step "not
# found". A real upload accepts in seconds; a long stall = a flagged/throttled session.
UPLOAD_ACCEPT_TIMEOUT_S = 120
# SLOW-NET: a flat deadline can't tell "the connection is slow" from "the upload is dead", and
# on a slow line a large clip legitimately needs longer than UPLOAD_ACCEPT_TIMEOUT_S — which
# reported `stalled` → publish FAILED on an upload that was still happily sending bytes
# (operator: "ถ้าเน็ตช้า ก็อยากให้รอไปเลย"). So the wait is PROGRESS-AWARE: while TikTok's
# uploader percentage keeps ADVANCING, the deadline is pushed forward by
# UPLOAD_PROGRESS_GRACE_S each time, bounded by UPLOAD_ACCEPT_HARD_CAP_S so a genuinely wedged
# upload still ends. Progress that STOPS advancing falls back to the ordinary deadline, so a
# frozen 37% is still caught as a stall rather than waited on for the full cap.
UPLOAD_PROGRESS_GRACE_S = 90
UPLOAD_ACCEPT_HARD_CAP_S = 900
# SLOW-NET (same rule, product flow): TikTok's product search is a network call, so on a slow
# line the filtered row arrives well after the old flat 12s. These are the ceilings the
# product-tag JS waits on — generous, and the row wait additionally EXTENDS itself while the
# modal is still visibly loading (see _PRODUCT_SELECT_JS findRow), capped at
# PRODUCT_ROW_HARD_CAP_S. Combined with PRODUCT_TAG_ATTEMPTS this is the "รอไปเลย" behaviour.
# THE step the operator pointed at: the id has been typed and we're waiting for TikTok's
# product list to come back so the row can be ticked ("กำลังรอสินค้าขึ้น เพื่อติ๊กปัก"). On a slow
# line that fetch is simply slow, so the wait EXTENDS itself while there's evidence the list is
# still working — see _await_product_row, which polls _PRODUCT_ROW_READY_JS and narrates the
# wait into the job log so it doesn't look hung.
PRODUCT_ROW_WAIT_S = 60          # base budget for the searched product's row to appear
PRODUCT_ROW_HARD_CAP_S = 240     # ...extended this far while the list is still working
PRODUCT_ROW_POLL_S = 1.0         # how often the row-ready read-back is polled
PRODUCT_ROW_SAY_EVERY_S = 10.0   # how often the wait is narrated ("รออยู่ 25 วิ…")
# QUIESCENCE, not appearance: the search counts as ANSWERED once the list has stopped changing
# for this long AND differs from the pre-typing baseline (i.e. the filter actually applied) AND
# the browser reports no in-flight requests. No markup or wording is involved in that decision.
PRODUCT_ROW_SETTLE_S = 6.0
# The 0-row state is genuinely ambiguous — "TikTok cleared the list and is still fetching" and
# "the search came back with nothing" look identical in the DOM. So it needs a LONGER stretch of
# total stillness before it counts as answered. TikTok's own "no products found" wording, when
# it happens to be recognised, merely collapses this back to PRODUCT_ROW_SETTLE_S: it's an
# accelerator, never the basis of the decision.
PRODUCT_ROW_EMPTY_SETTLE_S = 25.0
PRODUCT_LIST_WAIT_S = 30         # for the modal / showcase list / search box to mount
PRODUCT_STEP_WAIT_S = 20         # for a modal footer action (Next / Add) to enable
# How many times _switch_to_showcase re-locates + trusted-clicks the Showcase tab. The
# PRODUCT_LIST_WAIT_S budget for the list to mount is spread across these tries.
_SHOWCASE_CLICK_TRIES = 5
# Random human-like pause before each EXECUTED TikTok post-flow step (caption → product
# → disclosure → Post). TikTok throttles sessions that fire actions back-to-back, so each
# step that actually runs waits a random interval in this range first. Mirrored in the
# extension fallback (content/tiktok.js, stepDelay). [[tiktok-publish-upload-stall]]
POST_STEP_DELAY_MIN_S = 4.0
POST_STEP_DELAY_MAX_S = 7.5
# "ไถฟีด + สุ่มกดหัวใจ" feed-warm (CdpPublish.warm_feed) — browsed BETWEEN posts while the
# inter-row delay counts down, so a posting account also shows normal viewing/engagement.
TIKTOK_FEED_URL = "https://www.tiktok.com/foryou"
# The web feed hydrates SLOWLY (~15-20s LIVE-VERIFIED) — poll for a video/card up to this long
# so warm_feed never starts the Feed-Activity engine against a blank page.
FEED_HYDRATE_MAX_S = 26
# The publish Chrome reuses ONE persistent profile so the TikTok session warms up
# (cookies / device tokens persist) — a cold throwaway profile per job got its UPLOAD
# stalled by anti-bot. Named OFF the publish-* sweep glob so it survives restarts, like
# the scrape profile. One publish Chrome uses it at a time (hub publish lock +
# reclaim-before-launch).
PUBLISH_PROFILE_NAME = "tiktok-publish-profile"
# Closing the staged window CLEANLY (CDP Browser.close) before the kill fallback, so Chrome flushes
# its in-memory cookies to the profile's on-disk store. MEASURED 2026-11-05: a taskkill /F drops a
# cookie written within ~30s (Chrome's commit timer), while Browser.close commits it at once — so a
# device-trust cookie the operator just earned by passing "Verify it's really you" survives into the
# next row's Chrome instead of being lost, which is what made the check recur every row.
# [[tiktok-post-step-logout-cookie-overwrite]]
BROWSER_CLOSE_TIMEOUT_S = 4.0   # wait this long for the Browser.close ack


def _carries_session(profile: Path | None) -> bool:
    """Whether a profile's TikTok session cookies go from one launch of it to the next: an
    account's own profile does. The shared cookie-only profile does not — several accounts take
    turns in it, each injecting its own cookies. [[tiktok-verify-every-post-session-cookies]]"""
    return profile is not None and Path(profile).name != PUBLISH_PROFILE_NAME
GRACEFUL_CLOSE_STEPS = 15       # poll the process this many times after Browser.close…
GRACEFUL_CLOSE_POLL_S = 0.2     # …this far apart (→ up to ~3s for the clean flush)
# Injected before the upload page loads: hide the automation tell TikTok keys off
# (navigator.webdriver) so it doesn't stall the upload of a session it flags as a bot.
_STEALTH_JS = (
    "try{Object.defineProperty(navigator,'webdriver',{get:function(){return undefined;}});}"
    "catch(e){}"
)


# GROUND-TRUTH network probe — the answer to "is TikTok still working, or has it answered?"
# WITHOUT guessing at markup.
#
# Every wait in this file used to infer "still loading" from appearance (a spinner's class name,
# a "no results" string). Both are guesses: TikTok renames a class and the signal silently reads
# false. This instead wraps the two STANDARD transport APIs — ``XMLHttpRequest`` and ``fetch`` —
# so the counters come from the browser's own behaviour, not from how the page happens to look:
#
#   inflight   — requests started and not yet finished. > 0 ⇒ it IS still working, definitively.
#   done       — completed requests. A CHANGE means a round-trip landed since the last poll.
#   upBytes    — CUMULATIVE upload bytes across every request, summed from ``xhr.upload``
#                progress deltas. LIVE-VERIFIED 2026-07-30 that this must be cumulative: TikTok
#                sends the clip in ~1 MiB CHUNKS, one XHR each, and unrelated telemetry uploads
#                run before ours. A per-request high-water mark therefore sat at 1048576 before
#                our clip even started, so a smaller clip's own progress never moved it and the
#                whole grace mechanism silently did nothing. Summing deltas rises whenever ANY
#                upload actually sends bytes, which is exactly the "is it advancing?" question.
#   upLoaded   — the largest single request's loaded/total. Kept only for diagnostics: with a
#   upTotal      CHUNKED upload these describe one chunk, so they are NOT a file percentage
#                (the caller derives the real percent from upBytes ÷ the file size it knows).
#
# Injected via ``Page.addScriptToEvaluateOnNewDocument`` BEFORE the page loads (same slot as
# _STEALTH_JS) so it wraps the originals before TikTok can capture references to them. It's
# idempotent, it never swallows an error (originals are always called and their result/exception
# passed through), and every wrapper is individually try/caught — a failure to install leaves the
# page completely untouched and the callers fall back to their DOM-based signals.
_NET_PROBE_JS = r"""
(function(){
  try{
    if (window.__tbNet) return;
    var S = {inflight:0, done:0, upBytes:0, upLoaded:0, upTotal:0, ok:true};
    window.__tbNet = S;
    try{
      var OX = window.XMLHttpRequest;
      if (OX && OX.prototype && OX.prototype.send){
        var osend = OX.prototype.send;
        OX.prototype.send = function(){
          var self = this;
          S.inflight++;
          var fin = function(){
            if (self.__tbFin) return;
            self.__tbFin = 1; S.inflight--; S.done++;
          };
          try{
            self.addEventListener('loadend', fin);
            // Real upload progress from the browser — no DOM reading involved. Accumulated as
            // PER-REQUEST DELTAS: the clip goes up in ~1 MiB chunks (one XHR each), so a global
            // high-water mark would be pinned by whichever chunk/telemetry upload was biggest
            // and would never move for the rest. Summing deltas rises on any real send.
            if (self.upload && self.upload.addEventListener){
              var prev = 0;
              self.upload.addEventListener('progress', function(e){
                if (!e) return;
                var l = e.loaded || 0;
                if (l > prev){ S.upBytes += (l - prev); prev = l; }
                // Diagnostics only — one CHUNK's loaded/total, never a file percentage.
                if (e.lengthComputable && e.total >= S.upTotal){ S.upTotal = e.total; S.upLoaded = l; }
              });
            }
          }catch(e){}
          try{ return osend.apply(self, arguments); }
          catch(err){ fin(); throw err; }
        };
      }
    }catch(e){ S.xhr = String((e&&e.message)||e); }
    try{
      var ofetch = window.fetch;
      if (typeof ofetch === 'function'){
        window.fetch = function(){
          S.inflight++;
          var settle = function(){ S.inflight--; S.done++; };
          var p;
          try{ p = ofetch.apply(this, arguments); }
          catch(err){ settle(); throw err; }
          if (!p || typeof p.then !== 'function'){ settle(); return p; }
          return p.then(
            function(r){ settle(); return r; },
            function(e){ settle(); throw e; }
          );
        };
      }
    }catch(e){ S.fetch = String((e&&e.message)||e); }
  }catch(e){}
})()
"""

# Read the ground-truth probe above. Returns ``{}`` when the probe isn't installed (an old page,
# a failed injection) so every caller can tell "no ground truth available" from "zero in-flight"
# and fall back to its DOM signals instead of silently treating an absent probe as "idle".
_NET_STATE_JS = (
    "(function(){var s=window.__tbNet;return s?"
    "{inflight:s.inflight,done:s.done,upBytes:s.upBytes,"
    "upLoaded:s.upLoaded,upTotal:s.upTotal,probe:true}"
    ":{probe:false};})()"
)
# True once the feed has hydrated: a <video> or a preview card is present.
_FEED_READY_JS = ('!!(document.querySelector('
                  '\'video, [data-e2e="feed-video"], [data-e2e="like-icon"]\'))')
# The shared "Feed Activity" engine, injected into the (real, logged-in persist-profile) page and
# driven by warm_feed. Exposes window.__tbFeed.{start,stop,state}. Same human-like watch → random-
# like → next-video loop as the extension — KEEP IN SYNC with extension/src/content/tiktok.js
# (feed-activity block). The humanClick ceremony (scrollIntoView + curved path + full
# mouseenter→over→[hesitation]→down→up→click) is what makes a synthetic like register via TikTok's
# own React handler. Bounded by maxSeconds; likeProb is 0..1. Best-effort — self-contained, never
# throws out. [[sora-suite-tiktok-feed-activity-reference]]
_FEED_ACTIVITY_JS = r"""
(function(){
  if (window.__tbFeed) return;
  var S = { running:false, done:false, watched:0, liked:0 };
  var SEL = {
    like: '[data-e2e="like-icon"], [data-e2e="browse-like-icon"]',
    likeSpan: 'span[data-e2e="like-icon"]',
    likeAria: 'button[aria-label*="Like"]',
    arrowDownStart: 'm24 27.76', chevronDown1: '27.76', arrowDown35: '35.18',
    navContainers: '[class*="FeedNavigation"], [class*="Navigation"]'
  };
  function sleep(ms){ return new Promise(function(r){ setTimeout(r, ms); }); }
  function gauss(min,max){ var u1=Math.random()||1e-9, u2=Math.random();
    var g=Math.sqrt(-2*Math.log(u1))*Math.cos(2*Math.PI*u2);
    return sleep(Math.floor(Math.max(min,Math.min(max,(min+max)/2+g*((max-min)/6))))); }
  function pathPts(sx,sy,ex,ey,steps){ var p=[]; for(var i=0;i<=steps;i++){ var t=i/steps,
    c=Math.sin(t*Math.PI)*(Math.random()*30-15); p.push({x:sx+(ex-sx)*t+c,y:sy+(ey-sy)*t+c*0.5}); } return p; }
  async function humanClick(el){ if(!el) return false;
    el.scrollIntoView({behavior:'smooth',block:'center'}); await gauss(800,2000);
    var r=el.getBoundingClientRect();
    var tx=r.left+r.width/2+(Math.random()*20-10), ty=r.top+r.height/2+(Math.random()*10-5);
    var sx=tx+(Math.random()*100-50), sy=ty+(Math.random()*100-50);
    var pts=pathPts(sx,sy,tx,ty,5);
    for(var i=0;i<pts.length;i++){ document.dispatchEvent(new MouseEvent('mousemove',{bubbles:true,clientX:pts[i].x,clientY:pts[i].y})); await gauss(30,80); }
    var o={bubbles:true,cancelable:true,clientX:tx,clientY:ty};
    el.dispatchEvent(new MouseEvent('mouseenter',o)); await gauss(100,200);
    el.dispatchEvent(new MouseEvent('mouseover',o)); await gauss(150,300);
    if(Math.random()<0.15){ document.dispatchEvent(new MouseEvent('mousemove',{bubbles:true,clientX:tx+(Math.random()*30-15),clientY:ty+(Math.random()*20-10)})); await gauss(150,400);
      document.dispatchEvent(new MouseEvent('mousemove',{bubbles:true,clientX:tx,clientY:ty})); await gauss(100,200); }
    el.dispatchEvent(new MouseEvent('mousedown',o)); await gauss(80,200);
    el.dispatchEvent(new MouseEvent('mouseup',o)); await gauss(20,50);
    el.dispatchEvent(new MouseEvent('click',o)); await gauss(400,800); return true; }
  function findLike(){ var s=document.querySelector(SEL.likeSpan);
    return document.querySelector(SEL.like) || (s&&s.closest('button')) || document.querySelector(SEL.likeAria); }
  function findNext(){ var ps=document.querySelectorAll('svg path');
    for(var i=0;i<ps.length;i++){ var d=(ps[i].getAttribute('d')||'').toLowerCase();
      if(d.indexOf(SEL.arrowDownStart)===0 || (d.indexOf(SEL.chevronDown1)!==-1 && d.indexOf(SEL.arrowDown35)!==-1)){ var b=ps[i].closest('button'); if(b) return b; } }
    var cs=document.querySelectorAll(SEL.navContainers);
    for(var j=0;j<cs.length;j++){ var bt=cs[j].querySelectorAll('button'); if(bt.length>=2) return bt[1]; }
    return null; }
  async function watch(ms){ var n=Math.max(1,Math.floor(ms/3000)); for(var i=0;i<n&&S.running;i++) await gauss(2500,3500); }
  async function start(opt){ opt=opt||{}; var likeProb=(opt.likeProb!=null?opt.likeProb:0.4), maxSeconds=(opt.maxSeconds||60);
    S.running=true; S.done=false; S.watched=0; S.liked=0;
    var deadline=Date.now()+Math.max(1,maxSeconds)*1000;
    try{
      await gauss(2000,3000);
      while(S.running && Date.now()<deadline){
        S.watched++;
        await watch(5000+Math.random()*15000);
        if(!S.running || Date.now()>=deadline) break;
        if(Math.random()<likeProb){ var b=findLike(); if(b && b.getAttribute('aria-pressed')!=='true'){ await humanClick(b); S.liked++; } }
        if(!S.running || Date.now()>=deadline) break;
        var nx=findNext(); if(nx){ await humanClick(nx); } else { document.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',code:'ArrowDown',keyCode:40,bubbles:true})); }
        if(location.href.indexOf('/live')!==-1){ location.href='https://www.tiktok.com/'; break; }
        if(Math.random()<0.1) await gauss(5000,15000);
        await gauss(1000,2000);
      }
    }catch(e){}
    S.running=false; S.done=true; return S;
  }
  window.__tbFeed = { start:start, stop:function(){ S.running=false; }, state:function(){ return {watched:S.watched, liked:S.liked, running:S.running, done:S.done}; } };
})()
"""
# TikTok shows "A video you were editing wasn't saved. Continue editing?" when the warm
# profile carries a leftover DRAFT from a prior (incomplete) upload — it conflicts with
# the fresh upload and leaves the dropzone spinning. Clearing it takes one or two Discard
# clicks (the banner's Discard opens a "Discard this post?" confirm modal whose own Discard
# actually clears it), so the JS clicks EVERY visible Discard — with a realistic pointer
# sequence, since a bare click left the confirm modal open — until the dropzone is clean.
# Returns 0=no draft, 1=discard seen but never cleared, 2=fully discarded. awaitPromise=true.
_DISMISS_DRAFT_JS = r"""
(function(){
  var sleep = function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
  var isVisible = function(el){
    if(!el) return false;
    var r = el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
  };
  // A click that actually drives a TUX modal button. A bare click()/click-dispatch FOUND
  // the "Discard this post?" Discard but left the modal OPEN (LIVE-VERIFIED: inModal=true,
  // clicked, modal still present) — TUX buttons react to the pointer/mouse sequence, so
  // fire the WHOLE sequence at the button's center.
  var click = function(el){
    var r = el.getBoundingClientRect();
    var o = {bubbles:true, cancelable:true, view:window,
             clientX:r.left+r.width/2, clientY:r.top+r.height/2, button:0};
    var seq = ['pointerover','pointerenter','pointermove','pointerdown','mousedown',
               'pointerup','mouseup','click'];
    for (var i=0;i<seq.length;i++){
      var t = seq[i];
      var C = (t.indexOf('pointer')===0 && window.PointerEvent) ? window.PointerEvent : MouseEvent;
      try{ el.dispatchEvent(new C(t, o)); }catch(e){
        try{ el.dispatchEvent(new MouseEvent(t, o)); }catch(e2){}
      }
    }
    try{ el.click(); }catch(e){}
  };
  var DISCARD = /^\s*discard\s*$|^\s*ลบทิ้ง\s*$|^\s*ละทิ้ง\s*$/i;
  var byText = function(re){
    var bs = document.querySelectorAll('button,[role="button"]');
    for (var i=0;i<bs.length;i++){
      var t=(bs[i].innerText||bs[i].textContent||'').trim();
      if (re.test(t) && isVisible(bs[i])) return bs[i];
    }
    return null;
  };
  return (async function(){
    // The warm profile may carry a leftover DRAFT — TikTok offers to restore it ("...wasn't
    // saved. Continue editing?") and, on navigate, a "Discard this post?" confirm. Clearing
    // it can be ONE or TWO Discard clicks (banner -> confirm modal), and the modal may even
    // appear on its own. So just click EVERY visible Discard until none remain and the
    // upload dropzone is clean. Returns 0=no draft, 1=discard seen but never cleared,
    // 2=fully discarded. Best-effort; the heavy SDK init means the prompt lands a few
    // seconds in, hence the 15s budget.
    var dl = Date.now() + 9000, sawDiscard = false, clean = 0;
    while (Date.now() < dl){
      var d = byText(DISCARD);
      if (d){
        sawDiscard = true; clean = 0;
        click(d);
        await sleep(700);
        continue;
      }
      if (document.querySelector('input[type=file]')){
        clean++;
        if (clean >= 3) return sawDiscard ? 2 : 0;  // dropzone up & no Discard = settled
      }
      await sleep(350);
    }
    return sawDiscard ? 1 : 0;
  })();
})()
"""


# Locate the visible leftover-draft Discard button and return its viewport-center
# coordinates so Python can fire a TRUSTED CDP mouse click there (a synthetic dispatch —
# even a full pointer sequence — was LIVE-VERIFIED to leave the "Discard this post?"
# confirm OPEN). Resolves {found, x, y}.
_DISCARD_COORDS_JS = r"""
(function(){
  var DISCARD = /^\s*discard\s*$|^\s*ลบทิ้ง\s*$|^\s*ละทิ้ง\s*$/i;
  var bs = document.querySelectorAll('button,[role="button"]');
  for (var i=0;i<bs.length;i++){
    var t=(bs[i].innerText||bs[i].textContent||'').trim();
    if (!DISCARD.test(t)) continue;
    var r = bs[i].getBoundingClientRect();
    if (r.width>0 && r.height>0 && getComputedStyle(bs[i]).visibility!=='hidden')
      return {found:true, x:Math.round(r.left+r.width/2), y:Math.round(r.top+r.height/2)};
  }
  return {found:false};
})()
"""


class CdpPublishError(Exception):
    """Server-side TikTok staging could not be completed."""


# What a best-effort session keep / put-back swallows: no browser, a dropped or garbled socket.
# [[tiktok-verify-every-post-session-cookies]]
_SESSION_IO_ERRORS = (
    OSError, websockets.WebSocketException, CdpPublishError, asyncio.TimeoutError, ValueError,
)


class PdpRefusedError(Exception):
    """TikTok answered a product page with a JSON document instead of the page. Not a
    CdpPublishError on purpose: that one launches Chrome again, and this answer won't change."""


@dataclass
class _LiveWindow:
    """The account's LIVE Manager Chrome: its process, its profile, its DevTools port (0 = none),
    when it was launched, and whether a window of it has been seen yet."""

    proc: subprocess.Popen
    profile: Path
    port: int = 0
    started: float = field(default_factory=time.monotonic)
    seen: bool = False
    # The pid in the window's identity (live_window), read ONCE, here. A Chrome macOS started
    # through LaunchServices (mac_chrome) can learn its pid a moment after the launch; read live,
    # the identity would change under the comment reader and stop it as "another window".
    pid: int | None = None

    def __post_init__(self) -> None:
        if self.pid is None:
            self.pid = getattr(self.proc, "pid", None)


class LiveWindowOpen(CdpPublishError):
    """The account's LIVE Manager window is open on the profile this call needs. Chrome locks a
    user-data-dir to one browser, and the live must not be closed under the operator, so the call
    is refused instead (the publish waits instead — see :meth:`CdpPublish.stage`)."""


class ProfileBusy(CdpPublishError):
    """Another Chrome of ours holds the profile this call needs (a feed-warm, a staged review, a
    "ดูบัญชีของฉัน" window). Launching would reap it, so the call is refused: try again later."""


class NoLiveManagerTab(CdpPublishError):
    """No LIVE Manager page came up in the Chrome that was asked (closed, or sent elsewhere —
    a signed-out account lands on TikTok's login instead)."""


class CdpThrottleError(CdpPublishError):
    """TikTok refused the upload with a server-side RATE-LIMIT — its
    "Too many uploading attempts. Try again later." toast. DISTINCT from a transient
    "Something went wrong" blip: retrying/reloading only adds to TikTok's attempt
    counter and makes the block last longer, so the publish flow must STOP and surface a
    wait-and-retry message instead of auto re-uploading. Subclasses ``CdpPublishError``
    so existing ``except CdpPublishError`` sites still degrade gracefully (they show the
    message); the hub catches it explicitly to SUPPRESS the auto-retry loop.
    [[tiktok-too-many-uploading-attempts-rate-limit]]"""


class CdpEdgeBlockError(CdpThrottleError):
    """Akamai served its OWN "Access Denied" page instead of TikTok — the request never reached
    TikTok, so nothing about the account or the clip is wrong.

    Subclasses :class:`CdpThrottleError` deliberately: the hub catches that type to SUPPRESS the
    auto-retry loop, and suppressing is exactly right here too (re-requesting through a hostile
    edge worsens its bot score). Making it a sibling would have let the generic handler auto-retry
    — the opposite of what an edge block needs. The separate type keeps the CAUSE honest so the
    operator gets "wait for the edge to cool off", not "you hit an upload quota".
    LIVE-OBSERVED 2026-08-11. [[tiktok-studio-ui-language-is-account-bound]]"""


def cookie_blob_to_cdp(blob: str) -> list[dict]:
    """Map a saved 'Cookie Exporter' cookie array to CDP ``Storage.setCookies`` params.

    Skips entries without a name or domain; keeps the expiry when present so the
    injected session lasts as long as the captured one.
    """
    try:
        items = json.loads(blob or "[]")
    except (ValueError, TypeError):
        return []
    if not isinstance(items, list):
        return []
    out: list[dict] = []
    for c in items:
        if not isinstance(c, dict):
            continue
        name = c.get("name")
        domain = (c.get("domain") or "").strip()
        if not name or not domain:
            continue
        cookie: dict = {
            "name": name,
            "value": c.get("value", ""),
            "domain": domain,
            "path": c.get("path") or "/",
            "secure": bool(c.get("secure", True)),
            "httpOnly": bool(c.get("httpOnly", False)),
        }
        exp = c.get("expirationDate")
        if isinstance(exp, (int, float)) and exp > 0:
            cookie["expires"] = exp
        out.append(cookie)
    return out


def tiktok_handle(label: str) -> str:
    """The ``@handle`` inside a TikTok account label, or ``""`` when it isn't one.

    A TikTok account row's label is the @handle READ AT LOGIN — but the operator can rename
    it by hand (Settings ▸ ✎ แก้ไขชื่อ) to anything at all, so it can't be trusted to build a
    ``tiktok.com/@…`` URL. This is the gate: it returns a handle only for a label that really
    is one, so a renamed row falls back to the live read instead of opening a 404.
    Accepts the label with or without its leading ``@``; always returns it WITH one.
    """
    m = _HANDLE_RE.match((label or "").strip())
    return f"@{m.group(1)}" if m else ""


def _bring_to_front(pid: int) -> bool:
    """Restore and raise the browser windows of ``pid`` (Windows; best-effort, False elsewhere)."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        from .chrome_window_icon import _find_windows_for_pid

        user32 = ctypes.windll.user32
        hwnds = _find_windows_for_pid(pid)
        for hwnd in hwnds:
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
        return bool(hwnds)
    except Exception:
        log.debug("bring LIVE Manager to front failed", exc_info=True)
        return False


def tiktok_page_url(page: str, handle: str = "") -> str:
    """The URL of one of the operator's own TikTok pages (``TIKTOK_PAGES``).

    "profile" needs the account's @handle; without a usable one it falls back to tiktok.com
    itself (the operator lands signed in and one click from their profile) rather than
    guessing a ``/@…`` that would 404. Raises ValueError for an unknown page.
    """
    if page == "posts":
        return TIKTOK_POSTS_URL
    if page == "drafts":
        return TIKTOK_DRAFTS_URL
    if page != "profile":
        raise ValueError(f"unknown TikTok page: {page!r}")
    h = tiktok_handle(handle)
    return f"{TIKTOK_ORIGIN}/{h}" if h else f"{TIKTOK_ORIGIN}/"


# The trailing block of space-separated hashtags in a caption (e.g. "#a #b #c" at the
# very end). TikTok's Draft.js caption editor has a hashtag plugin that re-scans the
# "#..." tokens and DUPLICATES this run when the caption is inserted programmatically
# (the body, carrying no "#", is left untouched) — so the inserter collapses any
# consecutive repeats of exactly this run after typing. Hashtags reaching here are
# already cleaned (alphanumerics/Thai/underscore only), so the captured run is
# regex-safe to embed as a plain JS string literal.
_HASHTAG_RUN_RE = re.compile(r"(?:^|\s)(#[^\s#]+(?:\s+#[^\s#]+)*)\s*$")


def _caption_hashtag_run(caption: str) -> str:
    """The trailing hashtag run of ``caption`` ('#a #b #c'), or '' when it doesn't end in
    hashtags. See :data:`_HASHTAG_RUN_RE` for why the inserter needs it."""
    m = _HASHTAG_RUN_RE.search(caption or "")
    return m.group(1) if m else ""


# Separators that can sit between (or after) hashtag tokens: ASCII whitespace PLUS the
# sneaky non-ASCII ones TikTok's editor / small LLMs emit — NBSP and the zero-width
# family. A duplicated run can be glued by any of these, or by nothing at all (the
# "#c#a" jam), so the de-duper treats them all as gaps.
_ZW = "\u00a0\u200b\u200c\u200d\ufeff"  # NBSP + zero-width family
_TAG_SEP = rf"[\s{_ZW}]"
# A single hashtag token: '#' then a run of chars that are neither '#' nor a separator,
# so "#a#b" and "#a #b" both split into two tokens.
_TAG_TOKEN = rf"#[^#\s{_ZW}]+"
_TAG_TOKEN_RE = re.compile(_TAG_TOKEN)
# The trailing block of hashtag tokens at the very end of a caption. Tokens may be
# separated by zero-or-more separators (catches "#a #b" AND the "#a#b" jam). Anchored to
# start at string-start or just after a separator, so a "word#tag" inside the body is
# never swallowed.
_TRAILING_TAG_BLOCK_RE = re.compile(
    rf"(?:^|{_TAG_SEP})({_TAG_TOKEN}(?:{_TAG_SEP}*{_TAG_TOKEN})*){_TAG_SEP}*$"
)
_TAG_SEP_CHARS = " \t\n\r\f\v\u00a0\u200b\u200c\u200d\ufeff"


def dedupe_caption_hashtags(caption: str) -> str:
    """Collapse a duplicated trailing hashtag run to ONE copy of each tag (first-seen
    order kept), so the typed caption is single-copy BEFORE it ever reaches TikTok.

    Deterministic compose-time guard against every doubling shape we've seen: the
    space-separated double ("#a #b #c #a #b #c"), the jammed "#a #b #c#a #b #c" (which
    TikTok's Draft.js plugin AND small LLMs at high temperature both emit), an
    NBSP/zero-width-glued boundary, and the same tag appearing in BOTH the caption body's
    trailing run and the appended hashtag list ([[tiktok-hashtag-duplicate]]). The
    downstream post-insert collapse (:func:`_caption_js`) is a fragile ~2s DOM poll and
    its greedy run-capture no-ops on a pre-baked double, so the real fix lives here.

    Returns ``caption`` UNCHANGED when the trailing run has no repeat (non-duplicated
    captions keep their exact formatting). Body text before the trailing block is never
    touched (a tag spelled out as plain words in the body is left alone)."""
    if not caption or "#" not in caption:
        return caption
    m = _TRAILING_TAG_BLOCK_RE.search(caption)
    if not m:
        return caption
    tokens = _TAG_TOKEN_RE.findall(m.group(1))
    seen: set[str] = set()
    unique: list[str] = []
    for tok in tokens:
        key = tok[1:].lower()  # the tag without '#', case-folded
        if key not in seen:
            seen.add(key)
            unique.append(tok)
    if len(unique) == len(tokens):
        return caption  # no duplicate in the trailing run — leave formatting as-is
    body = caption[: m.start(1)].rstrip(_TAG_SEP_CHARS)
    tag_str = " ".join(unique)
    return f"{body} {tag_str}" if body else tag_str


def _caption_js(caption: str) -> str:
    """JS that focuses the Draft.js caption editor, inserts the caption, and VERIFIES it
    actually landed — execCommand can be ignored by a strict rich editor, so on a miss it
    falls back to a direct textContent set. Returns true ONLY if the editor really holds
    the text (so the caller's caption_ok is honest). Mirrors the extension's
    ``typeContentEditable``.

    Two anti-duplication measures (TikTok's hashtag plugin doubled the "#..." tail):
    - no redundant synthetic ``input`` event after ``execCommand('insertText')`` (that
      already fires a native input; the extra one made the plugin re-scan + re-append
      the tags), and
    - a read-back that COLLAPSES any consecutive repeat of the known hashtag run."""
    cap = json.dumps(caption)  # safely-escaped JS string literal
    run = json.dumps(_caption_hashtag_run(caption))  # cleaned tags → regex-free literal
    # Async IIFE (awaitPromise=true): TikTok's hashtag plugin re-scans the trailing "#..."
    # run and DUPLICATES it a beat AFTER the insert (ASYNC) — a synchronous dedupe ran before
    # the double landed and missed it (LIVE-VERIFIED: a Thai caption posted "…#a #b#a #b").
    # So insert, then POLL-and-collapse for ~2s so the late double is caught. Holds for Thai
    # tags too (the run is matched as a literal, not a regex).
    return (
        "(function(){"
        "var el=document.querySelector('.public-DraftEditor-content')"
        "||document.querySelector('div[contenteditable=\"true\"][data-e2e*=\"caption\" i]')"
        "||document.querySelector('div[contenteditable=\"true\"]');"
        "var want=" + cap + ";var run=" + run + ";"
        "var probe=want.slice(0,Math.min(12,want.length));"
        "var sleep=function(ms){return new Promise(function(r){setTimeout(r,ms);});};"
        "var got=function(){return (el.innerText||el.textContent||'');};"
        # Strip leading whitespace without a regex (keeps run-matching exact).
        "var lstrip=function(x){var i=0;while(i<x.length){var c=x.charCodeAt(i);"
        "if(c===32||c===9||c===10||c===13){i++;}else{break;}}return x.slice(i);};"
        # Collapse consecutive copies of the known hashtag run back to a single one.
        "var dedupe=function(s){if(!run)return s;var i=s.indexOf(run);if(i===-1)return s;"
        "var head=s.slice(0,i+run.length);var tail=s.slice(i+run.length);"
        "while(true){var t=lstrip(tail);"
        "if(t.slice(0,run.length)===run){tail=t.slice(run.length);}else{break;}}"
        "return head+tail;};"
        # Insert WITHOUT a trailing synthetic 'input' event (execCommand already fired a
        # native one; the extra dispatch is what re-triggered the hashtag plugin).
        "var insert=function(t){el.focus();try{document.execCommand('selectAll',false,null);"
        "document.execCommand('insertText',false,t);}catch(e){}};"
        "return (async function(){"
        "if(!el)return false;"
        "insert(want);"
        # Poll for the late hashtag-plugin double and collapse it (each pass re-checks because
        # the double can land after the first insert settles).
        "if(run){for(var k=0;k<8;k++){await sleep(250);"
        "var cur=got();var fixed=dedupe(cur);if(fixed!==cur){insert(fixed);}}}"
        # execCommand fully ignored → last-resort direct set (Draft.js usually overrides this,
        # hence the caller's caption_ok check), then a final collapse pass.
        "var didFallback=false;"
        "if(got().indexOf(probe)===-1){didFallback=true;try{el.textContent=want;"
        "el.dispatchEvent(new InputEvent('input',{inputType:'insertText',data:want,bubbles:true}));}"
        "catch(e){}}"
        # After the raw textContent fallback, Draft.js reconciles from its OWN EditorState a tick
        # later and can WIPE the direct set — wait for that reconcile BEFORE the honesty read, else
        # we'd report the transient raw value as 'landed' and the clip posts with a blank caption.
        "if(didFallback){await sleep(300);}"
        "if(run){var c=got();var f=dedupe(c);if(f!==c){insert(f);}}"
        "return got().indexOf(probe)!==-1;})();})()"
    )


# Read-back of the caption editor's current text — used to verify the typed hashtags landed.
_CAPTION_TEXT_JS = (
    "(function(){var el=document.querySelector('.public-DraftEditor-content')"
    "||document.querySelector('div[contenteditable=\"true\"][data-e2e*=\"caption\" i]')"
    "||document.querySelector('div[contenteditable=\"true\"]');"
    "return el?(el.innerText||el.textContent||''):'';})()"
)

# Focus the caption editor and drop the caret at the END, so the trusted key events that type
# the hashtags APPEND after the already-inserted body (rather than overwriting it or typing at
# the top). Returns whether the editor was found.
_CAPTION_FOCUS_END_JS = (
    "(function(){var el=document.querySelector('.public-DraftEditor-content')"
    "||document.querySelector('div[contenteditable=\"true\"][data-e2e*=\"caption\" i]')"
    "||document.querySelector('div[contenteditable=\"true\"]');"
    "if(!el)return false;el.focus();try{var r=document.createRange();"
    "r.selectNodeContents(el);r.collapse(false);var s=window.getSelection();"
    "s.removeAllRanges();s.addRange(r);}catch(e){}return true;})()"
)

# The leading hashtag token of TikTok's autocomplete popover's FIRST item (e.g. '#กระเป๋า' out of
# '#กระเป๋า 4.0M posts'), or '' when no popover is showing. Selecting that item (Enter) is the ONLY
# thing that COMMITS a typed '#tag' into a real clickable hashtag entity (span.mention) — LIVE-
# DIAGNOSED: a trailing space merely DECORATES the token (plain <span>, no `mention` class) so it
# posts as non-clickable text; Enter upgrades it to `<span class="mention" data-testid="mentionText">`.
# [[tiktok-hashtags-not-clickable-bulk-insert-no-draftjs-entity]]
_MENTION_FIRST_JS = (
    "(function(){var p=document.querySelector('.mention-list-popover');"
    "if(!p)return '';var t=(p.innerText||'').replace(/^\\s+/,'');"
    "return t.split(/\\s/)[0]||'';})()"
)


# Pinning a Shop product runs in TWO JS phases around a CDP-Input typing step, because
# TikTok's React product-search ignores a synthetic value-set (the id never landed, so
# the list never filtered and the row was never found). PHASE 1 (_PRODUCT_OPEN_JS):
# click "+ Add" → advance the modal (Products default → Next) → focus the search box.
# Then Python types the id via the browser Input domain (real key events) + Enter.
# PHASE 2 (_PRODUCT_SELECT_JS): wait for the filtered row, tick its radio, confirm
# (Next). Each resolves ``{ok}`` / ``{ok:false,error,...}`` — never throws. Helpers
# mirror dom.js. Evaluated with awaitPromise=true.
_PRODUCT_OPEN_JS = r"""
(function(){
  var sleep = function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
  var isVisible = function(el){
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
  };
  var labelOf = function(b){
    return (b.innerText||b.textContent||'')+' '+(b.getAttribute('aria-label')||'')+' '
      +(b.title||'')+' '+(b.value||'');
  };
  var findButton = function(re){
    var btns = Array.prototype.slice.call(
      document.querySelectorAll('button,[role="button"],input[type="submit"]'));
    for (var i=0;i<btns.length;i++){
      var b = btns[i];
      if (b.disabled || b.getAttribute('aria-disabled')==='true') continue;
      if (!isVisible(b)) continue;
      if (re.test(labelOf(b))) return b;
    }
    return null;
  };
  var waitForButton = async function(re, timeout){
    var deadline = Date.now() + (timeout||__STEPWAIT__);
    while (Date.now() < deadline){ var b = findButton(re); if (b) return b; await sleep(200); }
    return null;
  };
  var waitFor = async function(sel, timeout){
    var deadline = Date.now() + (timeout||__STEPWAIT__);
    while (Date.now() < deadline){
      var el = document.querySelector(sel);
      if (el && isVisible(el)) return el;
      await sleep(200);
    }
    return null;
  };
  var click = function(el){
    el.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
  };
  // ---- STRUCTURAL (language-INDEPENDENT) helpers (mirror _PRODUCT_SELECT_JS) ---------
  var pickModal = function(){
    // the product modal's BODY (search box / radios / name field) = the dialog ANCESTOR of
    // the visible footer. A bare [class*="modal"] match grabs the FOOTER itself (its class
    // "common-modal-footer" contains "modal") — which holds none of the body. CONFIRMED live.
    var foots = document.querySelectorAll('[class*="modal-footer" i]'), foot = null;
    for (var i=foots.length-1;i>=0;i--){ if (isVisible(foots[i])){ foot = foots[i]; break; } }
    if (foot){
      var p = foot.parentElement, hops = 0;
      while (p && hops < 10){
        if ((p.getAttribute && p.getAttribute('role') === 'dialog')
            || (/dialog|modal/i.test(p.className||'') && !/footer/i.test(p.className||''))) return p;
        p = p.parentElement; hops++;
      }
      return foot.parentElement || foot;
    }
    var ms = document.querySelectorAll('[role="dialog"],[class*="TUXModal" i],[class*="modal" i]');
    for (var j=ms.length-1;j>=0;j--){ if (isVisible(ms[j]) && !/footer|header/i.test(ms[j].className||'')) return ms[j]; }
    return null;
  };
  // The modal's PRIMARY action button (primary class, else LAST enabled — Cancel is first),
  // language-independent. `hint` (EN/TH regex) is only a soft preference, never required.
  var footerPrimary = function(hint){
    var foots = document.querySelectorAll('[class*="modal-footer" i]');
    for (var f=foots.length-1; f>=0; f--){
      if (!isVisible(foots[f])) continue;
      // enabled, NON-Cancel/secondary candidates only — never fall back to a Cancel/Back
      // (CONFIRMED live: Cancel=TUXButton--secondary, the action=TUXButton--primary).
      var bs = Array.prototype.slice.call(foots[f].querySelectorAll('button,[role="button"]'))
        .filter(function(b){ return isVisible(b) && !b.disabled && b.getAttribute('aria-disabled')!=='true'
          && !/secondary|cancel|ghost|back|dismiss/i.test(b.className||''); });
      if (!bs.length) continue;
      if (hint){ var h = bs.filter(function(b){ return hint.test(labelOf(b)); }); if (h.length) return h[h.length-1]; }
      var prim = bs.filter(function(b){ return /primary/i.test(b.className||''); });
      if (prim.length) return prim[prim.length-1];
      return bs[bs.length-1];
    }
    return null;
  };
  var actionBtn = function(hint){ return footerPrimary(hint) || (hint ? findButton(hint) : null); };
  var waitAction = async function(hint, timeout){
    var dl = Date.now() + (timeout||__STEPWAIT__);
    while (Date.now() < dl){ var b = actionBtn(hint); if (b) return b; await sleep(300); }
    return null;
  };
  // The product SEARCH box found STRUCTURALLY: the visible text input inside the open modal
  // (any placeholder language). A fallback to the EN/TH placeholder selector below.
  var modalSearchInput = function(){
    var sc = pickModal(); if (!sc) return null;
    var inps = sc.querySelectorAll('input[class*="TUXTextInputCore-input" i],input[type="search"],input[type="text"]');
    for (var i=0;i<inps.length;i++){ if (isVisible(inps[i])) return inps[i]; }
    return null;
  };
  // Force the "Showcase products" (EN) / "นำเสนอสินค้า" (TH) tab before searching. The
  // Add-product-links ("เพิ่มลิงก์สินค้า") modal can open on another source tab depending on
  // account state, and the id only filters the SHOWCASE list when this tab is active (else
  // the row is never found → "product not in results"). LIVE-VERIFIED DOM (2026-06-17):
  // TikTok renders the modal tabs as `button.TUXTabBar-itemTitle` inside a `.TUXTabBar`
  // (the active one carries `--active`) — there is NO `[role="tab"]` (roleTabs=[]). So match
  // those buttons; keep `[role="tab"]` as a generic/future-proof first selector, and a leaf-
  // text match as a last-ditch fallback. Pick the button whose text matches showcase/นำเสนอ
  // (prefer a <button>); else the FIRST candidate. Clicking an already-active tab is a no-op.
  // Returns 'showcase' | 'first' | 'none'.
  var SHOWCASE_RE = /showcase|นำเสนอสินค้า|นำเสนอ/i;
  var tabIsActive = function(el){
    return /--active|is-active|(^|[^-])\bactive\b/i.test(el.className||'')
      || el.getAttribute('aria-selected') === 'true';
  };
  // Find the visible tab candidates in the modal. The "Add product links" modal renders the
  // My shop / Showcase tabs as `button.TUXTabBar-itemTitle` (LIVE 2026-06-17/06-20, active one
  // has `--active`), `[role="tab"]`, or plain clickable <div>s. Match tab-SPECIFIC classes only.
  // DO NOT add a bare [class*="tab" i] — it ALSO matches "table", so a live probe showed it
  // dragging in the whole product TABLE, its header cells and the pagination. The SHOWCASE_RE
  // text filter saved correctness, but the noise is fragile; plain-<div> tabs (no tab class) are
  // caught by the short-text fallback in showcaseBtn() instead.
  var findTabButtons = function(sc){
    return Array.prototype.slice.call(sc.querySelectorAll(
      '[role="tab"], button[class*="TUXTabBar-item" i], [class*="TabBar-item" i], [class*="TUXTabBar" i]'))
      .filter(function(t){ return isVisible(t); });
  };
  // Lift a matched node to the nearest element that behaves like a clickable tab (a <button>,
  // role=tab/button, or a tab-classed container) so the synthetic/trusted click lands on the
  // real hit area, not a bare inner <span> that doesn't switch the tab.
  var clickableTab = function(el){
    var p = el, hops = 0;
    while (p && hops < 6){
      var role = p.getAttribute && p.getAttribute('role');
      if (p.tagName === 'BUTTON' || role === 'tab' || role === 'button'
          || /tabbar-item|tab-item|\btab\b/i.test(p.className||'')) return p;
      p = p.parentElement; hops++;
    }
    return el;
  };
  // The Showcase tab. Among text-matching candidates the SHORTEST text is the tab label itself
  // (a wrapper carries the whole row's text → longer), so sort shortest-first; prefer a real
  // <button>, else lift the shortest match to its clickable tab ancestor. FALLBACK (plain-div
  // tabs with no tab class): the shortest SHORT-text element whose text matches the showcase
  // label, lifted — short-text (< 40) excludes the product table / list containers.
  var showcaseBtn = function(sc){
    var bs = findTabButtons(sc).filter(function(t){ return SHOWCASE_RE.test(t.textContent||''); });
    bs.sort(function(a,b){ return (a.textContent||'').length - (b.textContent||'').length; });
    for (var i=0;i<bs.length;i++){ if (bs[i].tagName==='BUTTON') return bs[i]; }
    if (bs.length) return clickableTab(bs[0]);
    var cands = Array.prototype.slice.call(sc.querySelectorAll('button,a,div,span,li'))
      .filter(function(t){ return isVisible(t)
        && SHOWCASE_RE.test(t.textContent||'') && (t.textContent||'').trim().length < 40; });
    cands.sort(function(a,b){ return (a.textContent||'').length - (b.textContent||'').length; });
    return cands.length ? clickableTab(cands[0]) : null;
  };
  // LOCATE the "Showcase products"/"นำเสนอสินค้า" tab — do NOT click it here. The actual switch
  // is performed by Python with a TRUSTED CDP click + a CONTENT-based verify (product rows
  // appear). WHY (fixes the flaky "บางครั้งกดติด บางครั้งไม่กด"): the OLD code did an in-page
  // synthetic click() then confirmed the switch by the tab's 'active' CLASS, and only asked
  // Python for a trusted click when that said "not switched". Both signals are NONDETERMINISTIC
  // run-to-run — TikTok's React sometimes honours a synthetic click and the 'active' class
  // flickers on/off during the re-render — so some runs reported switched=true while the panel
  // was still the EMPTY "My shop" list → trusted click skipped → 0 rows. We now NEVER trust
  // either: locate the tab + its centre, hand it up, and let Python switch+verify every time.
  // Still WAIT for the tab to mount (re-pick the modal FRESH each loop — right after "Next"
  // pickModal briefly returns the OLD link-type modal mid-swap). Returns
  // {clicked:'showcase', x, y, active:bool} or {clicked:'none'}.
  var clickShowcaseTab = async function(){
    var btn = null, sc = null, dlB = Date.now() + __LISTWAIT__;
    while (Date.now() < dlB){
      sc = pickModal();
      btn = sc ? showcaseBtn(sc) : null;
      if (btn) break;
      await sleep(200);
    }
    // Does this modal have a source-tab strip at all? A single-panel account (the modal shows the
    // product list directly, no My-shop/Showcase tabs) legitimately has nothing to switch; a
    // multi-tab account ALWAYS needs the Showcase tab clicked. hasTabs lets Python force the
    // switch for EVERY multi-tab modal — not only when the label match happened to resolve this
    // run (the locate is flaky → that was the intermittent "บางครั้งกดติด บางครั้งไม่กด").
    sc = sc || pickModal();
    var tabs = sc ? findTabButtons(sc) : [];
    var hasTabs = tabs.length > 0;
    if (!btn){
      // Label match failed (timing / language / markup drift). STRUCTURAL fallback: on a 2-tab
      // modal the NON-active tab is the Showcase one (My shop is the default-active tab), so hand
      // its centre up. Ambiguous for >2 tabs → leave it to Python's _SHOWCASE_LOCATE_JS re-locate.
      var inactive = tabs.filter(function(t){ return !tabIsActive(t); });
      if (tabs.length === 2 && inactive.length === 1){ btn = clickableTab(inactive[0]); }
    }
    if (!btn) return {clicked:'none', hasTabs:hasTabs};
    btn.scrollIntoView({block:'center'});
    await sleep(120);
    var rc = btn.getBoundingClientRect();
    return {clicked:'showcase', hasTabs:hasTabs, active:tabIsActive(btn),
            x:Math.round(rc.left + rc.width/2), y:Math.round(rc.top + rc.height/2)};
  };
  // The "+ Add" product-link OPENER, found STRUCTURALLY via its stable container
  // (CONFIRMED live: div[data-e2e="anchor_container"] holds it) → language-independent.
  // Falls back to the EN/TH text button only if the container is absent.
  var openAddBtn = function(){
    var anchor = document.querySelector('div[data-e2e="anchor_container"]');
    if (anchor){
      var bs = Array.prototype.slice.call(anchor.querySelectorAll('button,[role="button"]'))
        .filter(function(b){ return isVisible(b) && !b.disabled && b.getAttribute('aria-disabled')!=='true'; });
      if (bs.length){
        var hit = bs.filter(function(b){ return /add|เพิ่ม/i.test(b.innerText||b.textContent||''); });
        var pool = hit.length ? hit : bs;
        return pool[pool.length-1];
      }
    }
    return findButton(/^[\s+]*add(\s+links?)?\s*$|^[\s+]*เพิ่ม\s*(ลิงก์|ลิงค์)?\s*$/i);
  };
  // ---- Link-type step: Products vs Games ----------------------------------------------
  // When the account has MORE THAN ONE link type, the "Add link" modal opens with an
  // UNSELECTED "Link type" dropdown (placeholder "Select"/"เลือก") and Next stays DISABLED
  // until a type is picked. Open it and choose "Products". When Products is the only/default
  // type the dropdown is pre-filled and Next is already enabled → no-op. Best-effort and
  // language-independent (placeholder + option text matched loosely, EN+TH); the dropdown
  // options can render in a body-level portal, so options are searched document-wide.
  // NEEDS LIVE VERIFICATION against TikTok Studio's link-type dropdown DOM.
  var SELECT_PLACEHOLDER_RE = /^(select|เลือก)$/i;
  var PRODUCTS_OPTION_RE = /^(products?|สินค้า)$/i;
  var linkTypeTrigger = function(sc){
    if (!sc) return null;
    var els = Array.prototype.slice.call(sc.querySelectorAll('*')).filter(function(el){
      return el.children.length === 0 && isVisible(el)
        && SELECT_PLACEHOLDER_RE.test((el.textContent||'').trim());
    });
    return els[0] || null;  // the unselected placeholder leaf
  };
  var openCombo = function(leaf){
    var target = leaf, p = leaf, hops = 0;
    while (p && hops < 6){
      if (p.getAttribute && (p.getAttribute('role') === 'combobox'
          || p.getAttribute('aria-haspopup')
          || /select|dropdown|combobox/i.test(p.className||''))){ target = p; break; }
      p = p.parentElement; hops++;
    }
    click(target);
  };
  var productsOption = function(){
    var opts = Array.prototype.slice.call(document.querySelectorAll(
      '[role="option"],li,[class*="option" i],[class*="Option" i],[class*="item" i]'))
      .filter(function(el){
        var t = (el.textContent||'').trim();
        return isVisible(el) && t.length < 30 && PRODUCTS_OPTION_RE.test(t) && !/game|เกม/i.test(t);
      });
    opts.sort(function(a,b){ return (a.textContent||'').length - (b.textContent||'').length; });
    return opts[0] || null;
  };
  // Returns 'preselected' | 'chose-products' | 'no-trigger' | 'timeout'. Never throws.
  var chooseLinkTypeProducts = async function(){
    // Wait for the "Add link" modal to mount (Cancel is its always-enabled marker).
    var md = Date.now() + __LISTWAIT__;
    while (Date.now() < md){
      if (findButton(/^\s*cancel\s*$|^\s*ยกเลิก\s*$/i)) break;
      await sleep(150);
    }
    var deadline = Date.now() + __LISTWAIT__, opened = false;
    while (Date.now() < deadline){
      // Next enabled ⇒ a link type is set (Products preselected, or we just chose it).
      if (actionBtn(/^\s*next\s*$|^\s*ถัดไป\s*$/i)) return opened ? 'chose-products' : 'preselected';
      var sc = pickModal();
      if (!opened){
        var leaf = sc ? linkTypeTrigger(sc) : null;
        if (leaf){ openCombo(leaf); opened = true; await sleep(450); continue; }
      } else {
        var opt = productsOption();
        if (opt){ click(opt); await sleep(550); continue; }
      }
      await sleep(250);
    }
    return opened ? 'timeout' : 'no-trigger';
  };
  // Is some OTHER modal sitting over the editor? LIVE-DIAGNOSED 2026-07-30: a "Discard this
  // post?" confirm was up, so pickModal() resolved THAT dialog, the product search box was of
  // course not inside it, and the whole open reported the useless
  // 'product search box not found (tab=none)' only after burning the full mount budget — then
  // did it twice more on retry. Detect it up front instead: a visible dialog carrying none of
  // the product-modal markers (no radios, no search box) is a blocker, and the caller dismisses
  // it with its SAFE option before retrying.
  var blockingDialog = function(){
    var ms = document.querySelectorAll('[role="dialog"],[class*="TUXModal" i]');
    for (var i=ms.length-1;i>=0;i--){
      var m = ms[i];
      if (!isVisible(m) || /footer|header|overlay/i.test(m.className||'')) continue;
      if (m.querySelector('input[type="radio"]')) continue;          // product list = not a blocker
      if (m.querySelector('input[class*="TUXTextInputCore-input" i],input[type="text"]')) continue;
      var btns = [];
      m.querySelectorAll('button,[role="button"]').forEach(function(b){
        var t = (b.innerText||b.textContent||'').trim();
        if (isVisible(b) && t) btns.push(t.slice(0,40));
      });
      if (!btns.length) continue;
      return {head:(m.innerText||m.textContent||'').trim().slice(0,120), buttons:btns.slice(0,6)};
    }
    return null;
  };
  return (async function(){
    try {
      var blocker = blockingDialog();
      if (blocker){
        return {ok:false, blocked:true,
                error:'blocked by dialog: ' + blocker.head.replace(/\s+/g,' '),
                buttons:blocker.buttons};
      }
      // The Add-product section renders below the fold / lazily — scroll so it mounts,
      // then WAIT for the "+ Add" button (tolerate a "+" icon / "Add link(s)" label).
      window.scrollTo(0, document.body.scrollHeight);
      await sleep(600);
      var addBtn = null, dlA = Date.now() + __LISTWAIT__;
      while (Date.now() < dlA){ addBtn = openAddBtn(); if (addBtn) break; await sleep(300); }
      if (!addBtn) return {ok:false, error:'Add-link button not found'};
      click(addBtn);
      // Some accounts expose >1 link type → the modal forces choosing one (Products vs Games)
      // before Next enables. Pick Products. No-op when Products is the only/default type.
      await chooseLinkTypeProducts();
      // Advance the link-type modal — STRUCTURAL primary button (Next), EN/TH only a hint.
      var next1 = await waitAction(/^\s*next\s*$|^\s*ถัดไป\s*$/i, 8000);
      if (!next1) return {ok:false, error:'Add-link Next not found'};
      click(next1);
      await sleep(400);  // let the link-type modal begin swapping to "Add product links"
      // Land on the "Showcase products"/"นำเสนอสินค้า" tab BEFORE resolving the search box, so the
      // showcase list (and thus the id search) is the one that filters. We LOCATE the tab here and
      // ALWAYS hand it to Python for a TRUSTED CDP click + CONTENT verify — never an in-page
      // synthetic click nor the flaky 'active' class (that combo caused the intermittent miss).
      // A trusted click on an already-active tab is a harmless no-op, so this is a single uniform
      // path for both multi-tab and showcase-only accounts. Short-circuit when a tab exists.
      var tabRes = await clickShowcaseTab();
      var tabPick = tabRes ? tabRes.clicked : 'none';
      var hasTabs = !!(tabRes && tabRes.hasTabs);
      // A multi-tab modal (My shop + Showcase) ALWAYS needs the Showcase switch — hand it to
      // Python for a TRUSTED click + CONTENT verify. Send coords when the tab was located; when
      // the in-page locate missed this run (hasTabs but clicked:'none'), STILL set needTabClick
      // with null coords so Python re-locates via _SHOWCASE_LOCATE_JS and clicks anyway. This is
      // what makes the Showcase click unconditional instead of gated on one 9s locate succeeding.
      if (hasTabs){
        return {ok:true, needTabClick:true, hasTabs:true,
                tabX:(tabRes.x != null ? tabRes.x : null),
                tabY:(tabRes.y != null ? tabRes.y : null),
                tab:tabPick, tabActive:!!tabRes.active};
      }
      // No source-tab strip → single-panel account; the product list is already the active list.
      // Fall through to resolve the search box directly.
      // Resolve the search box STRUCTURALLY (modal-scoped) FIRST; the EN/TH placeholder
      // selector is only a fallback. WHY: 'ค้นหา' just means "search", so the broad
      // placeholder selector's FIRST document match can be a PAGE search input (the global
      // studio search) that precedes the modal box in DOM order — in Thai UI that wrong box
      // got focused+typed and the product box stayed empty (English worked only because its
      // box is the lone input carrying the distinctive 'product' token). modalSearchInput()
      // is scoped to the open modal via pickModal(), so it can't grab a stray page input.
      var PLACEHOLDER_SEL = 'input[placeholder*="search product" i], input[placeholder*="product" i],'
        + ' input[placeholder*="ค้นหาสินค้า" i], input[placeholder*="สินค้า" i]';
      var search = null, dlS = Date.now() + __LISTWAIT__;
      while (Date.now() < dlS){
        search = modalSearchInput();                     // modal-scoped, language-independent — PREFERRED
        if (!search) search = document.querySelector(PLACEHOLDER_SEL);   // fallback
        if (search && isVisible(search)) break;
        search = null;
        await sleep(300);
      }
      if (!search) return {ok:false, error:'product search box not found (tab='+tabPick+')'};
      // TAG the EXACT box so every later focus/read/type targets THIS element, not a stray
      // 'ค้นหา' page input. document.querySelector first-match is ambiguous in Thai UI; a
      // unique marker is not. Clear any stale marker from a prior job/iteration first.
      try {
        var prevMk = document.querySelectorAll('[data-tb-search]');
        for (var pmi=0; pmi<prevMk.length; pmi++) prevMk[pmi].removeAttribute('data-tb-search');
      } catch(e){}
      try { search.setAttribute('data-tb-search','1'); } catch(e){}
      // Return the box CENTRE so Python can focus it with a REAL CDP mouse click — a JS
      // .focus() alone didn't make it the Input target (diagnostics showed typed='').
      // scrollIntoView so the centre is on-screen for the click.
      search.scrollIntoView({block:'center'});
      await sleep(250);
      search.focus();
      try { search.select(); } catch(e) {}
      var r = search.getBoundingClientRect();
      return {ok:true, x:Math.round(r.left + r.width/2), y:Math.round(r.top + r.height/2), tab:tabPick};
    } catch (e) {
      return {ok:false, error: String((e && e.message) || e)};
    }
  })();
})()
"""

_PRODUCT_SELECT_JS = r"""
(function(){
  var ID = __PID__;
  var CTA = __CTA__;   // "Product name" shown on the video (a CTA); '' = keep TikTok's default
  var sleep = function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
  var isVisible = function(el){
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
  };
  var labelOf = function(b){
    return (b.innerText||b.textContent||'')+' '+(b.getAttribute('aria-label')||'')+' '
      +(b.title||'')+' '+(b.value||'');
  };
  var findButton = function(re){
    var btns = Array.prototype.slice.call(
      document.querySelectorAll('button,[role="button"],input[type="submit"]'));
    for (var i=0;i<btns.length;i++){
      var b = btns[i];
      if (b.disabled || b.getAttribute('aria-disabled')==='true') continue;
      if (!isVisible(b)) continue;
      if (re.test(labelOf(b))) return b;
    }
    return null;
  };
  var waitForButton = async function(re, timeout){
    var deadline = Date.now() + (timeout||__STEPWAIT__);
    while (Date.now() < deadline){ var b = findButton(re); if (b) return b; await sleep(200); }
    return null;
  };
  var click = function(el){
    el.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
  };
  // The product search box, addressed by the marker _PRODUCT_OPEN_JS/_PRODUCT_RETAG_JS stamped.
  // Trust the marker ONLY while it is inside the LIVE product modal: the marker is not cleared
  // when the modal closes, so a stale marked node left visible after a successful Add would
  // otherwise read as "modal still open" and falsely fail the tag (LIVE-DIAGNOSED, bug class 3).
  // If a remount dropped the marker, fall back to the modal-scoped input. NEVER a broad
  // placeholder: 'ค้นหา' also matches the page's location box (ค้นหาตำแหน่งที่ตั้ง), visible after
  // the modal closes. No modal up ⇒ no product search box ⇒ return null.
  var searchBox = function(){
    var sc = pickModal();
    var mk = document.querySelector('input[data-tb-search="1"]');
    if (mk && isVisible(mk) && sc && sc.contains(mk)) return mk;
    if (!sc) return null;
    var inps = sc.querySelectorAll('input[class*="TUXTextInputCore-input" i],input[type="search"],input[type="text"]');
    for (var i=0;i<inps.length;i++){ if (isVisible(inps[i])) return inps[i]; }
    return null;
  };
  // The list is <tr class="product-tb-row"> rows. The id shows as text in ONE cell, but
  // the radio lives in a DIFFERENT cell — so find the id as a leaf's text, then walk UP
  // to the ancestor ROW that actually contains the radio <input> (LIVE-VERIFIED: clicking
  // that input sets input.checked; searching the id-cell alone found no radio).
  // Is the modal still visibly FETCHING (spinner / skeleton / progressbar)? While this is true
  // the product search hasn't answered yet, so findRow keeps waiting past its base deadline —
  // that's what makes a slow connection wait rather than fail (operator: "ถ้าเน็ตช้า ก็อยากให้รอ
  // ไปเลย"). Class-name based, so a markup drift just makes it read false → the base deadline
  // applies, i.e. exactly the old behaviour. NEEDS LIVE VERIFICATION of TikTok's loading markup.
  var modalLoading = function(){
    var sc = pickModal();
    if (!sc) return false;
    var els = sc.querySelectorAll(
      '[class*="loading" i],[class*="spinner" i],[class*="skeleton" i],[class*="Loading" i],[role="progressbar"]');
    for (var i=0;i<els.length;i++){ if (isVisible(els[i])) return true; }
    return false;
  };
  var findRow = async function(id, timeout, hardCap){
    var started = Date.now();
    var deadline = started + (timeout||__ROWWAIT__);
    var cap = started + (hardCap||__ROWCAP__);
    while (Date.now() < deadline){
      var all = document.querySelectorAll('*'), cell = null;
      for (var i=0;i<all.length;i++){
        var el = all[i];
        if (el.children.length===0 && isVisible(el) && (el.textContent||'').indexOf(id) !== -1){ cell = el; break; }
      }
      if (cell){
        var row = cell;
        for (var up=0; up<10 && row; up++){
          if (row.querySelector('input[type="radio"]')) return row;
          row = row.parentElement;
        }
      }
      // Still fetching → grant more time (bounded by the hard cap), so a slow product search is
      // waited out. A list that has STOPPED loading without our row gets no extension, so a
      // genuinely-absent product still fails at the base deadline instead of hanging.
      if (modalLoading() && deadline < cap){
        // EXTEND only — never shrink (Math.max), so an early loading frame can't pull the
        // deadline in below the base budget.
        deadline = Math.min(cap, Math.max(deadline, Date.now() + (timeout||__ROWWAIT__)));
      }
      await sleep(500);
    }
    return null;
  };
  // Find an ENABLED button matching `re` INSIDE a modal footer (class ...modal-footer).
  // Scoping to the footer avoids a phantom enabled "Next"/"Add" elsewhere on the page
  // (a stray "Next" there made the OLD code "succeed" + post WITHOUT a product).
  var modalBtn = function(re){
    var footers = document.querySelectorAll('[class*="modal-footer" i]');
    for (var f=0; f<footers.length; f++){
      if (!isVisible(footers[f])) continue;
      var bs = footers[f].querySelectorAll('button,[role="button"]');
      for (var j=0;j<bs.length;j++){
        var t=(bs[j].innerText||bs[j].textContent||'').trim();
        if (re.test(t) && isVisible(bs[j])
            && !bs[j].disabled && bs[j].getAttribute('aria-disabled')!=='true') return bs[j];
      }
    }
    return null;
  };
  var waitModalBtn = async function(re, timeout){
    var dl = Date.now() + (timeout||__STEPWAIT__);
    while (Date.now() < dl){ var b = modalBtn(re); if (b) return b; await sleep(300); }
    return null;
  };
  // ---- STRUCTURAL (language-INDEPENDENT) helpers -------------------------------------
  // The topmost VISIBLE modal/dialog. Used to scope every structural lookup so a stray
  // control elsewhere on the page can never read as part of the product flow.
  var pickModal = function(){
    // the product modal's BODY (search box / radios / name field) = the dialog ANCESTOR of
    // the visible footer. A bare [class*="modal"] match grabs the FOOTER itself (its class
    // "common-modal-footer" contains "modal") — which holds none of the body. CONFIRMED live.
    var foots = document.querySelectorAll('[class*="modal-footer" i]'), foot = null;
    for (var i=foots.length-1;i>=0;i--){ if (isVisible(foots[i])){ foot = foots[i]; break; } }
    if (foot){
      var p = foot.parentElement, hops = 0;
      while (p && hops < 10){
        if ((p.getAttribute && p.getAttribute('role') === 'dialog')
            || (/dialog|modal/i.test(p.className||'') && !/footer/i.test(p.className||''))) return p;
        p = p.parentElement; hops++;
      }
      return foot.parentElement || foot;
    }
    var ms = document.querySelectorAll('[role="dialog"],[class*="TUXModal" i],[class*="modal" i]');
    for (var j=ms.length-1;j>=0;j--){ if (isVisible(ms[j]) && !/footer|header/i.test(ms[j].className||'')) return ms[j]; }
    return null;
  };
  // The modal's PRIMARY action button (Next / Add) WITHOUT relying on its localized text:
  // TikTok's TUX footer is [secondary Cancel/Back] [primary action]; take the button with
  // a *primary* class, else the LAST enabled button (Cancel is first). `hint` (an EN/TH
  // regex) is only a soft preference to disambiguate — never required — so this resolves
  // the right button in ANY UI language without guessing the word.
  var footerPrimary = function(hint){
    var foots = document.querySelectorAll('[class*="modal-footer" i]');
    for (var f=foots.length-1; f>=0; f--){
      if (!isVisible(foots[f])) continue;
      // enabled, NON-Cancel/secondary candidates only — never fall back to a Cancel/Back
      // (CONFIRMED live: Cancel=TUXButton--secondary, the action=TUXButton--primary).
      var bs = Array.prototype.slice.call(foots[f].querySelectorAll('button,[role="button"]'))
        .filter(function(b){ return isVisible(b) && !b.disabled && b.getAttribute('aria-disabled')!=='true'
          && !/secondary|cancel|ghost|back|dismiss/i.test(b.className||''); });
      if (!bs.length) continue;
      if (hint){ var h = bs.filter(function(b){ return hint.test(labelOf(b)); }); if (h.length) return h[h.length-1]; }
      var prim = bs.filter(function(b){ return /primary/i.test(b.className||''); });
      if (prim.length) return prim[prim.length-1];
      return bs[bs.length-1];
    }
    return null;
  };
  // Structural footer-primary first, then a footer text match on the hint as a fallback.
  var actionBtn = function(hint){ return footerPrimary(hint) || (hint ? modalBtn(hint) : null); };
  var waitAction = async function(hint, timeout){
    var dl = Date.now() + (timeout||__STEPWAIT__);
    while (Date.now() < dl){ var b = actionBtn(hint); if (b) return b; await sleep(300); }
    return null;
  };
  // Are product-list radios still visible IN THE MODAL? true ⇒ the SEARCH step (vs the
  // name step). This is how the search→name transition is detected without any label.
  var modalHasRadios = function(){
    var sc = pickModal(); if (!sc) return false;
    var rs = sc.querySelectorAll('input[type="radio"]');
    for (var i=0;i<rs.length;i++){ if (isVisible(rs[i])) return true; }
    return false;
  };
  // The TUXTextInputCore-input box — once the search step is past, the only one is the
  // "Product name" field. Fill it via the native setter (TikTok's React input).
  var setInput = function(el, val){
    el.focus();
    var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
    setter.call(el, '');
    el.dispatchEvent(new Event('input',{bubbles:true}));
    setter.call(el, val);
    el.dispatchEvent(new Event('input',{bubbles:true}));
    el.dispatchEvent(new Event('change',{bubbles:true}));
  };
  // The product-add modal is open while its OWN markers are visible — the search box,
  // the "Product name" label, or the "Add product links" title. Detecting it by label
  // (LIVE-VERIFIED) instead of by a generic input class means a stray
  // TUXTextInputCore-input elsewhere on the page can't read as "still open" and
  // falsely block the post.
  var productModalOpen = function(){
    if (modalHasRadios()) return true;                 // search step (product list up) — structural
    if (findNameInput()) return true;                  // name step (CTA field up) — structural
    var box = searchBox();
    if (box && isVisible(box)) return true;            // search box still visible — structural
    var nodes = document.querySelectorAll('span,label,p,h1,h2,h3');   // text markers = extra safety
    for (var i=0;i<nodes.length;i++){
      var el = nodes[i];
      if (el.children.length !== 0 || !isVisible(el)) continue;
      var t = (el.textContent||'').trim();
      if (/^product name$/i.test(t) || /add product link/i.test(t)
          || /^ชื่อสินค้า$/.test(t) || /เพิ่มลิงก์(สินค้า|ผลิตภัณฑ์)/.test(t)) return true;
    }
    return false;
  };
  var modalGone = function(){ return !productModalOpen(); };
  // The "Product name" (CTA) field is the visible TUXTextInputCore-input that is NOT the
  // product search box (they share the class!). Skip any input whose placeholder mentions
  // search/product so the CTA can never land in the search box (LIVE-VERIFIED: once it did,
  // because the unscoped lookup grabbed the search box before the step advanced).
  var findNameInput = function(){
    var sc = pickModal();
    if (!sc) return null;                               // no modal up → no name step
    if (modalHasRadios()) return null;                  // product list still up → search step
    var inps = sc.querySelectorAll('input[class*="TUXTextInputCore-input" i],input[type="text"]');
    for (var i=0;i<inps.length;i++){
      var el = inps[i];
      if (!isVisible(el)) continue;
      var ph = (el.getAttribute('placeholder')||'').toLowerCase();   // belt-and-braces EN/TH skip
      if (ph.indexOf('search') !== -1 || ph.indexOf('product') !== -1
          || ph.indexOf('ค้นหา') !== -1 || ph.indexOf('สินค้า') !== -1) continue;
      return el;
    }
    return null;
  };
  return (async function(){
    try {
      await sleep(1800);  // let the search filter the list after the id was typed
      // SLOW-NET: __ROWWAIT__ ms base, self-extending to __ROWCAP__ while the modal is still
      // fetching — the product search is a network call, so a slow line legitimately needs far
      // longer than the old flat 12s (which reported "product row not found" on a search that
      // simply hadn't come back yet).
      var row = await findRow(ID, __ROWWAIT__, __ROWCAP__);
      if (!row) {
        var box = searchBox();
        var rws = document.querySelectorAll('tr,[role="row"],li');
        // DUMP a sample of what TikTok actually returned (id + name snippet per row) so a
        // miss is debuggable from the log: did the target id show at all, or not surface?
        var sample = [];
        for (var si=0; si<rws.length && sample.length<8; si++){
          if (!isVisible(rws[si])) continue;
          var rt = (rws[si].textContent||'').replace(/\s+/g,' ').trim();
          if (!rt) continue;
          var idm = rt.match(/\d{15,}/);
          sample.push((idm?('#'+idm[0]+' '):'')+rt.slice(0,50));
        }
        return {ok:false, error:'product row (with radio) not found',
                typed:(box ? (box.value||'') : '(no box)'), rows:rws.length, sample:sample};
      }
      // 1) Tick the radio <input> (VERIFIED to set input.checked); retry via TUX wrapper.
      var radio = row.querySelector('input[type="radio"]');
      click(radio);
      await sleep(400);
      if (!(radio && radio.checked)){
        var alt = row.querySelector('.TUXRadioStandalone, .TUXRadio, label');
        if (alt){ click(alt); await sleep(400); }
      }
      if (!(radio && radio.checked)) return {ok:false, error:'product radio not selected'};
      // 2) Click the modal's PRIMARY action (Next) — resolved STRUCTURALLY (primary/last
      //    footer button), so it works in ANY UI language; the EN/TH regex is only a hint.
      var next = await waitAction(/^\s*next\s*$|^\s*ถัดไป\s*$/i, __STEPWAIT__);
      if (!next) return {ok:false, error:'modal Next not enabled after radio'};
      click(next);
      // 3) Advance to the "Product name" step — detected STRUCTURALLY (product radios gone +
      //    a non-search input present in the modal), NOT by a localized label. DON'T early-
      //    succeed on a transient blank frame — that would post WITHOUT attaching the product.
      // Accept "modal already closed = product added" as success, BUT when a CTA is still pending
      // require the gone-reading to hold across TWO polls — a single transient blank/re-render
      // frame between Next and the name step must NOT bypass the fill (that left ชื่อสินค้า on
      // TikTok's own pre-fill on some runs → the operator's "บางทีใส่ บางไม่ใส่").
      var val = CTA ? String(CTA).slice(0,30) : '';
      var nameInput = null, dlN = Date.now() + __LISTWAIT__, goneStreak = 0;
      while (Date.now() < dlN){
        nameInput = findNameInput();
        if (nameInput) break;
        if (modalGone()){
          if (!val) return {ok:true};                    // nothing to type → closed = added
          if (++goneStreak >= 2) return {ok:true};        // stayed gone two polls → genuinely added
        } else { goneStreak = 0; }
        await sleep(250);
      }
      // 4) Fill the "Product name" field with the CTA (the step that ACTUALLY attaches the
      //    product — verified in sora-creator-suite: cta || productName → click Add), then VERIFY
      //    it stuck: React can silently drop a synthetic value-set (as it does for the search box),
      //    so read el.value back and re-apply a few times before moving on.
      if (val && nameInput){
        for (var fi=0; fi<4; fi++){
          setInput(nameInput, val);
          await sleep(300);
          if ((nameInput.value||'') === val) break;
          nameInput = findNameInput() || nameInput;      // node may be replaced on re-render
        }
      }
      // 5) Click the PRIMARY action again (Add) — structural, re-queried after the re-render.
      var addBtn2 = await waitAction(/^\s*add\s*$|^\s*เพิ่ม\s*$/i, __STEPWAIT__);
      if (addBtn2) click(addBtn2);
      else {
        await sleep(800);
        if (modalGone()) return {ok:true};
        return {ok:false, error:'Product name step (Add) never appeared after Next'};
      }
      // 6) VERIFY the whole modal closed = product really added (else block the post). Add runs
      //    TikTok's title check first, and the modal closes on its reply. MEASURED 2026-11-05: with
      //    the clip still filling the uplink that took far longer than a flat 1.5 s, and the post
      //    was skipped over a product that was on its way.
      var dlAdd = Date.now() + __STEPWAIT__;
      await sleep(1500);
      while (!modalGone() && Date.now() < dlAdd) await sleep(300);
      if (!modalGone()) return {ok:false, error:'product modal still open after Add'};
      return {ok:true};
    } catch (e) {
      return {ok:false, error: String((e && e.message) || e)};
    }
  })();
})()
"""


# CLOSE a half-finished Add-product modal so the next PRODUCT_TAG_ATTEMPTS retry can re-open it
# from scratch. Needed because _PRODUCT_OPEN_JS starts by scrolling to and clicking the "+ Add"
# button — with a modal still up that button is covered/off-layout, so a blind retry would just
# report 'Add-link button not found' forever.
#
# Closes via the modal's own Cancel / close-icon ONLY — deliberately NEVER Escape (on TikTok's
# date picker Escape REVERTS the picked value, so it's banned here too — see the schedule driver
# in :mod:`tiktok_schedule`).
# Reuses the SAME structural modal detection as _PRODUCT_SELECT_JS (radios / name input / search
# box / title text) so "is it still open" is decided the same way in both places, and the same
# live-derived EN/TH Cancel labels as _PRODUCT_OPEN_JS's chooseLinkTypeProducts.
# Resolves {wasOpen, closed}. Best-effort — never throws.
_PRODUCT_MODAL_CLOSE_JS = r"""
(function(){
  var sleep = function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
  var isVisible = function(el){
    if(!el) return false;
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
  };
  var click = function(el){
    el.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
  };
  var pickModal = function(){
    var ms = document.querySelectorAll('[role="dialog"],[class*="TUXModal" i],[class*="modal" i]');
    for (var j=ms.length-1;j>=0;j--){
      if (isVisible(ms[j]) && !/footer|header/i.test(ms[j].className||'')) return ms[j];
    }
    return null;
  };
  // Same markers _PRODUCT_SELECT_JS uses for productModalOpen(): a visible radio row (search
  // step), a non-search text input (Product-name step), a product search box, or the modal title.
  var productModalOpen = function(){
    var sc = pickModal();
    if (!sc) return false;
    var rs = sc.querySelectorAll('input[type="radio"]');
    for (var i=0;i<rs.length;i++){ if (isVisible(rs[i])) return true; }
    var inps = sc.querySelectorAll('input[class*="TUXTextInputCore-input" i],input[type="text"]');
    for (var k=0;k<inps.length;k++){ if (isVisible(inps[k])) return true; }
    var nodes = sc.querySelectorAll('span,label,p,h1,h2,h3');
    for (var n=0;n<nodes.length;n++){
      var el = nodes[n];
      if (el.children.length !== 0 || !isVisible(el)) continue;
      var t = (el.textContent||'').trim();
      if (/^product name$/i.test(t) || /add product link/i.test(t) || /^link type$/i.test(t)
          || /^ชื่อสินค้า$/.test(t) || /เพิ่มลิงก์(สินค้า|ผลิตภัณฑ์)/.test(t) || /^ประเภทลิงก์$/.test(t))
        return true;
    }
    return false;
  };
  var closer = function(sc){
    var btns = sc.querySelectorAll('button,[role="button"],[class*="close" i],[aria-label]');
    var icon = null;
    for (var i=0;i<btns.length;i++){
      var b = btns[i];
      if (!isVisible(b) || b.disabled) continue;
      var t = (b.innerText||b.textContent||'').trim();
      if (/^\s*cancel\s*$|^\s*ยกเลิก\s*$/i.test(t)) return b;   // preferred: explicit Cancel
      var al = (b.getAttribute('aria-label')||'') + ' ' + (b.className||'');
      if (!icon && /close|dismiss|ปิด/i.test(al) && !/closed/i.test(al)) icon = b;
    }
    return icon;   // fallback: the ✕ icon
  };
  return (async function(){
    try{
      if (!productModalOpen()) return {wasOpen:false, closed:true};
      for (var a=0;a<3;a++){
        var sc = pickModal();
        var btn = sc ? closer(sc) : null;
        if (!btn) break;
        click(btn);
        for (var p=0;p<8;p++){
          await sleep(250);
          if (!productModalOpen()) return {wasOpen:true, closed:true};
        }
      }
      return {wasOpen:true, closed:!productModalOpen()};
    }catch(e){ return {wasOpen:true, closed:false, error:String((e&&e.message)||e)}; }
  })();
})()
"""


# Dismiss a modal blocking the editor using its SAFE, NON-DESTRUCTIVE option.
#
# LIVE-DIAGNOSED 2026-07-30: a "Discard this post? / [Not now] [Discard]" confirm was sitting
# over the upload editor, which made the Add-product open fail with an unrelated-looking
# 'product search box not found'. The clip is ALREADY uploaded at that point, so the one thing
# we must never click is Discard — that would throw the upload away. This clicks only the
# keep-what-I-have option, and clicks NOTHING when it can't positively identify one (better a
# reported blocker than a destroyed upload).
#
# Note this is the opposite intent from _DISMISS_DRAFT_JS, which deliberately DISCARDS a stale
# draft BEFORE anything is uploaded. Keep the two straight.
_DISMISS_BLOCKING_DIALOG_JS = r"""
(function(){
  var sleep = function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
  var isVisible = function(el){
    if(!el) return false;
    var r = el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
  };
  var click = function(el){
    el.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
  };
  // KEEP wording, EN + TH. "Not now" is TikTok's live label (captured 2026-07-30).
  var KEEP = /^(not now|cancel|continue editing|keep|back|no)$/i;
  var KEEP_TH = /^(ไม่ใช่ตอนนี้|ยกเลิก|แก้ไขต่อ|เก็บไว้|กลับ|ไม่)$/;
  // NEVER click these, whatever else matches.
  var DESTROY = /discard|delete|remove|ลบ|ทิ้ง|ยกเลิกโพสต์/i;
  var pick = function(){
    var ms = document.querySelectorAll('[role="dialog"],[class*="TUXModal" i]');
    for (var i=ms.length-1;i>=0;i--){
      var m = ms[i];
      if (!isVisible(m) || /footer|header|overlay/i.test(m.className||'')) continue;
      if (m.querySelector('input[type="radio"]')) continue;      // the product modal — leave it
      var bs = m.querySelectorAll('button,[role="button"]');
      for (var j=0;j<bs.length;j++){
        var b = bs[j];
        if (!isVisible(b) || b.disabled) continue;
        var t = (b.innerText||b.textContent||'').trim();
        if (!t || DESTROY.test(t)) continue;
        if (KEEP.test(t) || KEEP_TH.test(t)) return {btn:b, label:t};
      }
    }
    return null;
  };
  return (async function(){
    var hit = pick();
    if (!hit) return {ok:false, error:'no safe dismiss button'};
    click(hit.btn);
    await sleep(600);
    return {ok:!pick(), clicked:hit.label};
  })();
})()
"""


# READ-BACK (clicks nothing): has TikTok's product list come back with ``__PID__`` yet?
#
# This is the step the operator pointed at — the id is typed and we are waiting for the row so it
# can be ticked. On a slow connection that list is a slow FETCH, so the caller
# (:meth:`CdpPublish._await_product_row`) must be able to tell "still working" from "answered, and
# your product isn't in it". This returns all four facts it needs:
#
#   ready   — the id's row is present AND has a radio to tick (the only success signal)
#   rows    — how many product rows are visible. 0 means the list has painted NOTHING yet, so the
#             fetch cannot have completed — the strongest "still loading" evidence there is, and it
#             needs no class-name guessing at all.
#   sig     — the visible row ids, joined. A CHANGE between polls means the list is still updating
#             (also guess-free: pure DOM content).
#   loading — a spinner/skeleton is visible. A nice-to-have third signal; class-name based, so it
#             may silently read false. The caller never depends on it alone.
#   empty   — TikTok's explicit "no products found" empty state. LIVE-VERIFIED 2026-07-30 that
#             TikTok Studio renders NO such message at all: an unmatched search leaves the table
#             headers with ZERO rows and nothing else (probed for 17s — rows:0, empty:false
#             throughout). So this reads false in practice and PRODUCT_ROW_EMPTY_SETTLE_S is what
#             actually ends that wait — which is precisely why the design must not depend on it.
#             Kept as an accelerator in case a future TikTok build adds one.
#
# Guess-free by design where it matters: only `loading` and `empty` depend on markup/text, and
# both fail SAFE (an undetected spinner just loses one extension; an undetected empty state means
# we wait longer, which is what the operator asked for).
_PRODUCT_ROW_READY_JS = r"""
(function(){
  var ID = String(__PID__);
  var isVisible = function(el){
    if(!el) return false;
    var r = el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
  };
  // The product modal's BODY — same resolution as _PRODUCT_SELECT_JS.pickModal.
  var pickModal = function(){
    var foots = document.querySelectorAll('[class*="modal-footer" i]'), foot = null;
    for (var i=foots.length-1;i>=0;i--){ if (isVisible(foots[i])){ foot = foots[i]; break; } }
    if (foot){
      var p = foot.parentElement, hops = 0;
      while (p && hops < 10){
        if ((p.getAttribute && p.getAttribute('role') === 'dialog')
            || (/dialog|modal/i.test(p.className||'') && !/footer/i.test(p.className||''))) return p;
        p = p.parentElement; hops++;
      }
      return foot.parentElement || foot;
    }
    var ms = document.querySelectorAll('[role="dialog"],[class*="TUXModal" i],[class*="modal" i]');
    for (var j=ms.length-1;j>=0;j--){
      if (isVisible(ms[j]) && !/footer|header/i.test(ms[j].className||'')) return ms[j];
    }
    return null;
  };
  var sc = pickModal();
  // ready: the id as a leaf's text, whose ancestor row carries a radio (mirrors findRow).
  var ready = false;
  var all = document.querySelectorAll('*');
  for (var i=0;i<all.length && !ready;i++){
    var el = all[i];
    if (el.children.length!==0 || !isVisible(el)) continue;
    if ((el.textContent||'').indexOf(ID) === -1) continue;
    var row = el;
    for (var up=0; up<10 && row; up++){
      if (row.querySelector('input[type="radio"]')){ ready = true; break; }
      row = row.parentElement;
    }
  }
  // rows + sig: the visible radio-bearing rows and the ids they show (guess-free progress).
  var rows = 0, ids = [];
  if (sc){
    var rs = sc.querySelectorAll('input[type="radio"]');
    for (var k=0;k<rs.length;k++){
      if (!isVisible(rs[k])) continue;
      rows++;
      var host = rs[k];
      for (var h=0; h<6 && host; h++){
        var t = (host.textContent||'');
        var m = t.match(/\d{15,}/);
        if (m){ ids.push(m[0]); break; }
        host = host.parentElement;
      }
    }
  }
  var loading = false;
  if (sc){
    var ls = sc.querySelectorAll(
      '[class*="loading" i],[class*="spinner" i],[class*="skeleton" i],[class*="Loading" i],[role="progressbar"]');
    for (var q=0;q<ls.length && !loading;q++){ if (isVisible(ls[q])) loading = true; }
  }
  // empty: TikTok's explicit no-results state (EN + TH). Only trusted when NOTHING is loading,
  // so a spinner rendered over a stale "no results" line can't stop the wait early.
  var empty = false;
  if (sc && !loading && rows === 0){
    var nodes = sc.querySelectorAll('span,div,p,h1,h2,h3');
    for (var n=0;n<nodes.length && !empty;n++){
      var e = nodes[n];
      if (e.children.length!==0 || !isVisible(e)) continue;
      var s = (e.textContent||'').trim();
      if (s.length>60) continue;
      if (/no (products?|results?|items?)( found)?|not found|ไม่พบ|ไม่มีสินค้า|ไม่มีรายการ/i.test(s)) empty = true;
    }
  }
  return {ready:ready, rows:rows, sig:ids.sort().join(','), loading:loading, empty:empty};
})()
"""


# READ-BACK (clicks nothing): is ``__PID__`` ALREADY attached to this post? Used ONLY to
# disambiguate the one product-tag failure that is genuinely ambiguous — 'product modal still open
# after Add', where the Add click may well have landed and only the modal lingered. Blindly
# retrying that case would pin the product TWICE; blindly trusting it would post untagged. So we
# ask the page: the id must appear inside the anchor (product-link) container that
# _PRODUCT_OPEN_JS already resolves the "+ Add" button from (data-e2e="anchor_container", live
# CONFIRMED). Matching on the ID — a 15+ digit number — not on a card's presence, so a leftover
# card from another product can't read as success.
# NEEDS LIVE VERIFICATION: whether the attached row renders the raw product id in its text is
# unconfirmed. A miss here is SAFE by construction: `tagged:false` just means the retry runs.
_PRODUCT_TAGGED_JS = r"""
(function(){
  var ID = String(__PID__);
  var anchor = document.querySelector('div[data-e2e="anchor_container"]');
  if (!anchor || !ID) return {tagged:false, found:false};
  var txt = (anchor.innerText||anchor.textContent||'');
  var html = anchor.innerHTML||'';
  return {tagged:(txt.indexOf(ID)!==-1 || html.indexOf(ID)!==-1), found:true};
})()
"""


def _is_posted_path(path: object) -> bool:
    """True when ``location.pathname`` signals a finalized post: the editor has LEFT the
    ``/upload`` page AND did NOT bounce to ``/login``. A dead/kicked TikTok session redirects the
    uploader to ``/login`` on the Post click — that is a LOGOUT, not a successful post — so
    treating "any path that isn't /upload" as posted mis-reported a logged-out non-post as POSTED.
    Only a saved draft still goes by this: a post goes by TikTok's own answer (tiktok_post_flow).
    [[tiktok-post-step-logout-cookie-overwrite]]"""
    return isinstance(path, str) and "/upload" not in path and "/login" not in path


# Read the logged-in account's @handle off the page (for building the URL from a bare id). Prefer
# a profile anchor, fall back to any /@user/video/ href in the DOM. Returns '' when not present.
_HANDLE_JS = r"""
(function(){
  var a = document.querySelector('a[href^="/@"]');
  if (a){ var m=(a.getAttribute('href')||'').match(/^\/@([\w.\-]+)/); if(m) return m[1]; }
  var m2 = ((document.body && document.body.innerHTML) || '').match(/\/@([\w.\-]+)\/video\//);
  return m2 ? m2[1] : '';
})()
"""
# Network domain buffer sizes (bytes), so the post reply and the Posts list stay readable through
# Network.getResponseBody.
_NET_BUFFER_TOTAL = 10_000_000
_NET_BUFFER_RESOURCE = 5_000_000


# Detect TikTok Studio's generic "Something went wrong / Retry" uploader-failure screen and locate
# its Retry button for a TRUSTED click. Guard: if the real file input is present we are NOT on the
# error screen (so a normal uploader that merely contains the phrase somewhere never false-fires).
# Matches EN + the Thai equivalents. Returns {error, hasRetry?, x?, y?}; evaluated returnByValue.
# Detect TikTok's "Too many uploading attempts. Try again later." rate-limit toast
# (server-side UPLOAD throttle). Scans visible leaf text for the EN string + Thai variants.
# Kept SEPARATE from _UPLOAD_ERROR_JS because a throttle toast can co-exist with a working
# uploader (file input present) — so it must be checked independently of the file-input
# guard. Returns true iff the throttle text is showing. [[tiktok-too-many-uploading-attempts-rate-limit]]
_THROTTLE_JS = r"""
(function(){
  var TXT = /too many upload(ing)? attempts|too many attempts[^.]*upload|อัปโหลด(บ่อย|มาก)เกินไป|พยายามอัปโหลด(มาก|บ่อย)เกินไป|ลองอัปโหลด(ใหม่|อีกครั้ง)ภายหลัง/i;
  var nodes = document.querySelectorAll('div,span,p,strong,li,h1,h2,h3');
  for (var i=0;i<nodes.length;i++){
    var el = nodes[i];
    if (el.children.length!==0) continue;                 // leaf text only
    var r = el.getBoundingClientRect();
    if (r.width<=0 || r.height<=0) continue;              // visible only
    if (TXT.test(el.textContent||'')) return true;
  }
  return false;
})()
"""


# Detect Akamai's edge "Access Denied" interstitial (served INSTEAD of TikTok). Two signals must
# BOTH hold so a TikTok page that merely contains the words can't false-fire: the deny wording,
# and the absence of any TikTok app chrome (the real Studio always has a file input, a nav, or a
# tiktok asset reference). The "Reference #" id is returned so it can be logged — that id is what
# an Akamai/TikTok support ticket needs. [[tiktok-studio-ui-language-is-account-bound]]
_EDGE_BLOCK_JS = r"""
(function(){
  var body = (document.body && document.body.innerText || '').replace(/\s+/g,' ').trim();
  if(!body) return {blocked:false};
  var DENY = /access denied|you don't have permission to access|forbidden|request blocked/i;
  if(!DENY.test(body)) return {blocked:false};
  // A real TikTok page is never this bare — if any app chrome is present it's NOT the edge page.
  if(document.querySelector('input[type=file],[data-e2e],#app,#main-content')) return {blocked:false};
  if(body.length > 600) return {blocked:false};            // a real page that merely says "denied"
  var ref = (body.match(/Reference\s*#\s*[\w.]+/i)||[''])[0];
  return {blocked:true, ref:ref, url:location.href, text:body.slice(0,160)};
})()
"""


_UPLOAD_ERROR_JS = r"""
(function(){
  var isVisible = function(el){
    if(!el) return false;
    var r = el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
  };
  // A working uploader has the file input — then it's definitely not the error screen.
  if (document.querySelector('input[type=file]')) return {error:false};
  var TXT = /something went wrong|please try again|เกิดข้อผิดพลาด|โปรดลองอีกครั้ง|ลองอีกครั้ง|ลองใหม่/i;
  var seenErr = false;
  var nodes = document.querySelectorAll('h1,h2,h3,p,span,div');
  for (var i=0;i<nodes.length;i++){
    var el = nodes[i];
    if (el.children.length!==0 || !isVisible(el)) continue;   // leaf text only
    if (TXT.test(el.textContent||'')){ seenErr = true; break; }
  }
  if (!seenErr) return {error:false};
  var RETRY = /^\s*(retry|try again|reload|ลองอีกครั้ง|ลองใหม่(อีกครั้ง)?|โหลดใหม่)\s*$/i;
  var btns = document.querySelectorAll('button,[role="button"],a');
  for (var j=0;j<btns.length;j++){
    var b = btns[j];
    if (!isVisible(b)) continue;
    if (RETRY.test((b.innerText||b.textContent||'').trim())){
      var rc = b.getBoundingClientRect();
      return {error:true, hasRetry:true,
              x:Math.round(rc.left+rc.width/2), y:Math.round(rc.top+rc.height/2)};
    }
  }
  return {error:true, hasRetry:false};
})()
"""


# The post editor is "ready" once the caption (Draft.js) editor is rendered AND visible — a
# stronger gate than the Post button alone (which appears in a skeleton first). Shared by the
# ingest wait and the post-recovery settle. Returns a bool (returnByValue).
_EDITOR_READY_JS = (
    "(function(){"
    "var cap=document.querySelector('.public-DraftEditor-content')"
    "||document.querySelector('div[contenteditable=\"true\"][data-e2e*=\"caption\" i]');"
    "if(!cap)return false;var r=cap.getBoundingClientRect();"
    "return r.width>0&&r.height>0;})()"
)


# Pure READ-BACK (clicks nothing): how far along is the clip upload? Feeds the PROGRESS-AWARE
# ingest wait — while this ADVANCES, the deadline is pushed forward, so a slow connection is
# waited out instead of being reported as a stall (operator: "ถ้าเน็ตช้า ก็อยากให้รอไปเลย").
#
# Two independent signals, HIGHEST wins:
#   - an ARIA progressbar's aria-valuenow (the semantic, language-independent one), and
#   - the largest "NN%" that appears in a small text leaf (TikTok's uploader renders the
#     percentage as plain text next to the thumbnail).
# Returns {pct: -1|0..100, has: bool}. `pct:-1` = no progress signal readable, which the caller
# treats as "no extension" (it falls back to the ordinary flat deadline) — so a selector drift
# here can only lose the grace, never invent it.
# MEASURED 2026-11-05: Studio shows "42.95%" above "2.2MB/5.12MB" while the clip uploads.
_UPLOAD_PROGRESS_JS = r"""
(function(){
  var isVisible = function(el){
    if(!el) return false;
    var r = el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
  };
  var best = -1;
  var bars = document.querySelectorAll('[role="progressbar"][aria-valuenow]');
  for (var i=0;i<bars.length;i++){
    if(!isVisible(bars[i])) continue;
    var v = parseFloat(bars[i].getAttribute('aria-valuenow'));
    if(!isNaN(v) && v>best) best = v;
  }
  // Percent TEXT — only small leaf nodes, so a paragraph mentioning "100%" elsewhere can't win.
  var all = document.querySelectorAll('span,div,p,b,strong');
  for (var j=0;j<all.length;j++){
    var el = all[j];
    if(el.children.length!==0 || !isVisible(el)) continue;
    var t = (el.textContent||'').trim();
    if(t.length>12) continue;
    var m = t.match(/(\d{1,3}(?:\.\d+)?)\s*%/);
    if(m){ var n = parseFloat(m[1]); if(n>=0 && n<=100 && n>best) best = n; }
  }
  return {pct: best, has: best >= 0};
})()
"""


# Async IIFE that sets TikTok Studio's "Who can watch this video" visibility to "Only me"
# (the PRIVATE delivery mode), run BEFORE clicking Post. The privacy control is a TUX Select;
# open it and click the Only-me option, then re-read the displayed value to confirm. Resolves
# ``{ok, set, note?}`` (set = verified Only-me) — never throws. LIVE-VERIFICATION PENDING:
# matched by label text + option text, no stable data-e2e confirmed against TikTok Studio.
_PRIVACY_JS = r"""
(function(){
  var sleep = function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
  var isVisible = function(el){
    if(!el) return false;
    var r = el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
  };
  var click = function(el){ el.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window})); };
  // LIVE-VERIFIED 2026-06-18 (TikTok Studio): the privacy control is a TUX Select whose
  // trigger is `.Select__trigger[role="combobox"]` (reads the current value e.g. "Everyone"),
  // and the options are `.Select__item[role="option"]`. The "Only me" choice is labelled
  // **"Only you"** (NOT "only me"); "Friends" reads "Friends\nFollowers you follow back" so
  // options are matched on the FIRST text line.
  // LIVE-VERIFIED Thai UI 2026-06-18: "Only you" = "เฉพาะคุณเท่านั้น" (NOT "เฉพาะฉัน"!),
  // "Who can see this post" = "ใครสามารถเห็นโพสต์นี้". Match both EN + the real TH labels.
  var ONLY = /^(only you|only me|private|เฉพาะคุณเท่านั้น|เฉพาะคุณ|เฉพาะฉัน|ส่วนตัว)$/i;
  var WHO = /who can (watch|see) this|ใครสามารถ(ดู|เห็น)|ใครเห็นโพสต์|ใครดูวิดีโอ/i;
  var firstLine = function(el){ return ((el.textContent||'').trim().split('\n')[0] || '').trim(); };
  var leafWith = function(re, maxLen){
    var all = document.querySelectorAll('span,label,p,div,button');
    for(var i=0;i<all.length;i++){
      var el = all[i], t = (el.textContent||'').trim();
      if(el.children.length===0 && t && re.test(t) && isVisible(el) && (!maxLen || t.length<=maxLen)) return el;
    }
    return null;
  };
  var findOption = function(){
    var items = document.querySelectorAll('.Select__item,[role="option"],[class*="select-option" i]');
    for(var i=0;i<items.length;i++){ if(isVisible(items[i]) && ONLY.test(firstLine(items[i]))) return items[i]; }
    return null;
  };
  return (async function(){
    try{
      // locate the privacy combobox: `.Select__trigger` nearest the "who can watch" label
      // (NOT the page's first Select — that's the "Search locations" box).
      var combo = null, lbl = leafWith(WHO, 60);
      if(lbl){
        var p = lbl.parentElement, hops=0;
        while(p && hops<5 && !combo){
          combo = p.querySelector('.Select__trigger,[role="combobox"]');
          p = p.parentElement; hops++;
        }
      }
      var opt = findOption();
      if(!opt && combo){ click(combo); await sleep(700); opt = findOption(); }
      if(!opt) return {ok:true, set:false, note:'"Only you" option not found'};
      click(opt);
      // POLL for the re-render instead of ONE fixed 600ms wait: TikTok's React updates the Select
      // trigger's text a beat AFTER the option click, sometimes later than 600ms — reading the OLD
      // value ("Everyone"/"ทุกคน") too early returned set:false and WRONGLY aborted a post whose
      // privacy DID land (the operator's "ตั้งส่วนตัวไม่สำเร็จ" false-negative). Re-read THIS combo's
      // value (the chosen option), not a global Select, and break the instant it reads "Only you".
      // If we never found the privacy combobox we CANNOT verify the value landed — set:false so the
      // caller's fail-safe aborts rather than claiming an unverified success (which risked leaving
      // it PUBLIC). The Thai WHO label is LIVE-VERIFIED 2026-06-18 ("ใครสามารถเห็นโพสต์นี้").
      var setOk = false;
      if(combo){
        for(var k=0;k<12;k++){ await sleep(250); if(ONLY.test(firstLine(combo))){ setOk = true; break; } }
      }
      return {ok:true, set: combo ? setOk : false,
              note: combo ? undefined : 'privacy combobox not found — cannot verify'};
    }catch(e){ return {ok:false, error:String((e&&e.message)||e)}; }
  })();
})()
"""


# Async IIFE that clicks TikTok Studio's "Save draft" button (the SAVE_DRAFT delivery mode),
# polling up to __WAIT__ ms for it to appear, accepting any confirm modal, then verifying the
# draft saved (left /upload or a "saved to drafts" toast). Resolves ``{ok, drafted, error?}`` —
# never throws. LIVE-VERIFIED 2026-06-18: the button is `button[data-e2e="save_draft_button"]`
# (text fallback kept for resilience).
_DRAFT_JS = r"""
(function(){
  var sleep = function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
  var isVisible = function(el){
    if(!el) return false;
    var r = el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
  };
  var click = function(el){ el.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window})); };
  var DRAFT = /^\s*(save draft|drafts?|save to drafts|บันทึกฉบับร่าง|บันทึกแบบร่าง|บันทึกร่าง|ฉบับร่าง)\s*$/i;
  var findDraftBtn = function(){
    var b = document.querySelector('button[data-e2e="save_draft_button"]');  // verified selector
    if(b && isVisible(b) && !b.disabled) return b;
    var btns = document.querySelectorAll('button,[role="button"]');
    for(var i=0;i<btns.length;i++){
      var x = btns[i];
      if(!isVisible(x) || x.disabled) continue;
      if(DRAFT.test((x.innerText||x.textContent||'').trim())) return x;
    }
    return null;
  };
  return (async function(){
    try{
      var deadline = Date.now() + __WAIT__, btn=null;
      while(Date.now()<deadline){ btn = findDraftBtn(); if(btn) break; await sleep(400); }
      if(!btn) return {ok:false, error:'Save draft button not found'};
      click(btn);
      // LIVE-VERIFIED 2026-06-18: clicking Save draft while the copyright check is still
      // running opens a "Save draft?" confirm whose PRIMARY button is "Save anyway" — must
      // click it (an earlier ^save$/ok match missed "Save anyway" and the draft never saved).
      // Poll up to 7s (the modal appears once the check ticks), confirm, never Cancel.
      var CONFIRM = /save anyway|save draft|\bsave\b|post anyway|confirm|^ok$|got it|บันทึก|ตกลง|ยืนยัน/i;
      var confirmed=false, cd = Date.now()+7000;
      while(Date.now()<cd && !confirmed){
        var modal = document.querySelector('[role="dialog"],[class*="TUXModal" i]');
        if(modal && isVisible(modal)){
          var mb = modal.querySelectorAll('button,[role="button"]');
          for(var i=0;i<mb.length;i++){
            var mt=(mb[i].innerText||mb[i].textContent||'').trim();
            if(CONFIRM.test(mt) && !/cancel|ยกเลิก/i.test(mt)){ click(mb[i]); confirmed=true; break; }
          }
        }
        if(!confirmed) await sleep(300);
      }
      // Verify the draft saved: the editor closes (no Save-draft/Post button), TikTok leaves
      // /upload, or a "saved to drafts" toast shows.
      var pd = Date.now()+12000, saved=false;
      while(Date.now()<pd){
        if(!/\/upload\b/.test(location.pathname)){ saved=true; break; }
        if(!document.querySelector('button[data-e2e="save_draft_button"]') &&
           !document.querySelector('button[data-e2e="post_video_button"]')){ saved=true; break; }
        var toast = Array.prototype.slice.call(document.querySelectorAll('*')).some(function(e){
          return e.children.length<3 && /saved to drafts|draft saved|บันทึก.*ร่าง.*สำเร็จ|บันทึกฉบับร่างแล้ว/i.test(e.textContent||'');
        });
        if(toast){ saved=true; break; }
        await sleep(500);
      }
      return {ok:true, drafted:saved, confirmed:confirmed};
    }catch(e){ return {ok:false, error:String((e&&e.message)||e)}; }
  })();
})()
"""


# Async IIFE that applies the "Setting TikTok" disclosure toggles on the open upload:
# the AI-generated content label and/or "Disclose post content" (+ Your brand / Branded
# content). Selectors are LIVE-VERIFIED against TikTok Studio (2026-06): expand the
# "Show more" advanced section, then flip the switches by their stable data-e2e
# containers (``aigc_container`` / ``disclose_content_container``); Your brand / Branded
# content are checkboxes that only render after Disclose is on. Resolves
# ``{ai, disclose, yourBrand, brandedContent, error?}`` (true/false/null) — never throws
# (a selector drift is a non-fatal skip). Evaluated with awaitPromise=true.
_DISCLOSURE_JS = r"""
(function(){
  var FLAGS = __FLAGS__;
  var sleep = function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
  var isVisible = function(el){
    if(!el) return false;
    var r = el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
  };
  var click = function(el){
    el.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
  };
  // Prefer the VISIBLE match: TikTok keeps stale copies of the options form in the DOM,
  // and a plain querySelector can return a hidden one whose toggle does nothing.
  var pickVisible = function(sel){
    var els = document.querySelectorAll(sel);
    for(var i=0;i<els.length;i++){ if(isVisible(els[i])) return els[i]; }
    return els[0] || null;
  };
  var isOn = function(el){
    if(!el) return false;
    var a = el.getAttribute && el.getAttribute('aria-checked');
    if(a!=null) return a==='true';
    var ds = el.getAttribute && el.getAttribute('data-state');
    if(ds!=null) return ds==='checked';
    if(el.type==='checkbox') return !!el.checked;
    return /--checked-true|is-checked|is-active/i.test(el.className||'');
  };
  var leafWith = function(re){
    var all = document.querySelectorAll('span,label,p,div');
    for(var i=0;i<all.length;i++){
      var el = all[i];
      if(el.children.length===0 && el.textContent && re.test(el.textContent) && isVisible(el))
        return el;
    }
    return null;
  };
  // The clickable part of a TUX switch is the .Switch__content div (it carries
  // aria-checked); the role="switch" input is aria-hidden.
  var switchIn = function(container){
    return container ? container.querySelector('.Switch__content,[role="switch"]') : null;
  };
  // Turn a switch ON and RE-VERIFY (re-query its container so a React re-render isn't
  // read stale). ``container`` lets us re-find the switch after the click. Returns the
  // VERIFIED on-state, so ai_ok / disclose_ok are honest (not optimistic).
  var enableSwitch = async function(container){
    var sw = switchIn(container);
    if(!sw) return false;
    if(isOn(sw)) return true;
    click(sw);
    await sleep(500);
    // Some builds gate the AI-label behind a "Turn on" confirm modal (none on current
    // TikTok Studio — the live diagnostic showed confirmModal=false — but harmless).
    var modal = pickVisible('[class*="TUXModal"],[class*="tux-modal"],[role="dialog"]');
    if(modal && isVisible(modal)){
      var btns = modal.querySelectorAll('button,[role="button"]');
      for(var i=0;i<btns.length;i++){
        var txt = (btns[i].innerText||btns[i].textContent||'').trim();
        if(/turn on|confirm|^ok$|got it|เปิด|ตกลง|ยืนยัน/i.test(txt) && !/cancel|ยกเลิก/i.test(txt)){
          click(btns[i]); await sleep(300); break;
        }
      }
    }
    return isOn(switchIn(container));  // re-query + verify it actually flipped on
  };
  // Your brand / Branded content are Checkbox__root checkboxes inside a .title-line row
  // (the label text is a sibling span). Anchor the text so "Branded content" doesn't
  // match the "Branded Content Policy" disclaimer below it.
  var tickBox = async function(re){
    var lbl = leafWith(re);
    if(!lbl) return false;
    var row = lbl.closest('.title-line') || lbl.parentElement || lbl;
    var box = row.querySelector('input[type="checkbox"]') || row.querySelector('label.Checkbox__root');
    if(!box) return false;
    if(!isOn(box)){ click(box); await sleep(300); }
    // re-query the row's box (React may swap the node) and VERIFY it's actually checked now
    box = row.querySelector('input[type="checkbox"]') || row.querySelector('label.Checkbox__root') || box;
    return isOn(box);
  };
  var aigcVisible = function(){
    var a = document.querySelector('div[data-e2e="aigc_container"]');
    return !!(a && isVisible(a));
  };
  var expandMore = async function(){
    // Skip ONLY if the AI-generated container is actually VISIBLE (already expanded).
    // pickVisible() falls back to a hidden node, so the old `if(pickVisible(...))` wrongly
    // skipped when the section was collapsed (toggles present but display:none).
    if(aigcVisible()) return true;
    var adv = document.querySelector('div[data-e2e="advanced_settings_container"]');
    var btn = adv ? adv.querySelector('.more-btn') : null;
    if(!btn){
      var lbl = leafWith(/show more|more options|แสดงเพิ่มเติม|ตัวเลือกเพิ่มเติม/i);
      btn = lbl ? (lbl.closest('.more-btn') || lbl.closest('button,[role="button"],div,span') || lbl) : null;
    }
    if(!btn) return aigcVisible();
    // Click "Show more" and WAIT for the advanced section to actually render the
    // AI-generated container. One click + fixed sleep raced the section's expand
    // animation, so the AI switch was never found and the post went out un-labelled.
    for(var i=0;i<6 && !aigcVisible();i++){ click(btn); await sleep(500); }
    return aigcVisible();
  };
  return (async function(){
    var out = {ai:null, disclose:null, yourBrand:null, brandedContent:null};
    try{
      if(FLAGS.aiLabel || FLAGS.disclose) await expandMore();
      if(FLAGS.disclose){
        var dc = pickVisible('div[data-e2e="disclose_content_container"]');
        if(!dc){
          var dl = leafWith(/disclose (?:post )?content|เผยแพร่เนื้อหาโพสต์|เปิดเผยเนื้อหา/i);
          dc = dl ? (dl.closest('div[class*="container"]') || dl.parentElement) : null;
        }
        out.disclose = await enableSwitch(dc);
        await sleep(400);  // Your brand / Branded content render after Disclose turns on
        // TikTok REQUIRES at least one of Your brand / Branded content once "Disclose post
        // content" is ON — otherwise a red "You need to indicate if you are representing
        // yourself…" error BLOCKS the Post button (LIVE-VERIFIED 2026-06-18). So when neither
        // was requested, default to "Your brand" (representing yourself) to keep Post enabled.
        var wantYourBrand = FLAGS.yourBrand || !FLAGS.brandedContent;
        if(wantYourBrand) out.yourBrand = await tickBox(/^\s*your brand\s*$|^\s*แบรนด์ของคุณ\s*$/i);
        if(FLAGS.brandedContent) out.brandedContent = await tickBox(/^\s*branded content\s*$|เนื้อหาที่กล่าวถึงแบรนด์|ได้รับการสนับสนุน/i);
      }
      if(FLAGS.aiLabel){
        var ac = pickVisible('div[data-e2e="aigc_container"]');
        if(!ac){
          var al = leafWith(/^\s*ai-generated content\s*$|สร้าง.{0,6}ai/i);
          ac = al ? (al.closest('div[class*="container"]') || al.parentElement) : null;
        }
        out.ai = await enableSwitch(ac);
      }
    }catch(e){ out.error = String((e&&e.message)||e); }
    return out;
  })();
})()
"""


# Re-resolve the product search box MODAL-SCOPED and re-stamp the data-tb-search marker,
# returning its fresh centre. Run right BEFORE typing: TikTok REMOUNTS the search <input> as
# the product list first loads, so the marker stamped in _PRODUCT_OPEN_JS (phase 1) is lost on
# the replaced node by the time _type_search runs — _SEARCH_SEL then matches nothing, focus
# lands nowhere, and the id never types (LIVE-DIAGNOSED: typed='' + unfiltered list). Re-tagging
# the CURRENT live box here makes _focus_search/_search_value target the real element. No clicks
# (modal already open) — purely re-resolve + re-mark. Mirrors _PRODUCT_OPEN_JS's resolver.
_PRODUCT_RETAG_JS = r"""
(function(){
  var isVisible = function(el){
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
  };
  var pickModal = function(){
    var foots = document.querySelectorAll('[class*="modal-footer" i]'), foot = null;
    for (var i=foots.length-1;i>=0;i--){ if (isVisible(foots[i])){ foot = foots[i]; break; } }
    if (foot){
      var p = foot.parentElement, hops = 0;
      while (p && hops < 10){
        if ((p.getAttribute && p.getAttribute('role') === 'dialog')
            || (/dialog|modal/i.test(p.className||'') && !/footer/i.test(p.className||''))) return p;
        p = p.parentElement; hops++;
      }
      return foot.parentElement || foot;
    }
    var ms = document.querySelectorAll('[role="dialog"],[class*="TUXModal" i],[class*="modal" i]');
    for (var j=ms.length-1;j>=0;j--){ if (isVisible(ms[j]) && !/footer|header/i.test(ms[j].className||'')) return ms[j]; }
    return null;
  };
  var modalSearchInput = function(){
    var sc = pickModal(); if (!sc) return null;
    var inps = sc.querySelectorAll('input[class*="TUXTextInputCore-input" i],input[type="search"],input[type="text"]');
    for (var i=0;i<inps.length;i++){ if (isVisible(inps[i])) return inps[i]; }
    return null;
  };
  var PLACEHOLDER = 'input[placeholder*="search product" i], input[placeholder*="product" i],'
    + ' input[placeholder*="ค้นหาสินค้า" i], input[placeholder*="สินค้า" i]';
  var s = modalSearchInput() || document.querySelector(PLACEHOLDER);
  if (!(s && isVisible(s))) return {ok:false};
  try { var prev = document.querySelectorAll('[data-tb-search]');
        for (var k=0;k<prev.length;k++) prev[k].removeAttribute('data-tb-search'); } catch(e){}
  try { s.setAttribute('data-tb-search','1'); } catch(e){}
  s.scrollIntoView({block:'center'});
  var r = s.getBoundingClientRect();
  return {ok:true, x:Math.round(r.left + r.width/2), y:Math.round(r.top + r.height/2)};
})()
"""


# CONTENT-based check that the Add-product modal is showing the SHOWCASE product list — i.e.
# visible product radio rows are present. This is the GROUND TRUTH for "the tab switched", used
# instead of the tab's flaky 'active' class: the account HAS the product we're tagging, so once
# the Showcase tab is active and its list loads, the radio rows appear. (An EMPTY "My shop" tab
# shows none → returns false → Python re-clicks the tab.)
_SHOWCASE_READY_JS = r"""
(function(){
  var isVisible = function(el){
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
  };
  var pickModal = function(){
    var foots = document.querySelectorAll('[class*="modal-footer" i]'), foot = null;
    for (var i=foots.length-1;i>=0;i--){ if (isVisible(foots[i])){ foot = foots[i]; break; } }
    if (foot){
      var p = foot.parentElement, hops = 0;
      while (p && hops < 10){
        if ((p.getAttribute && p.getAttribute('role') === 'dialog')
            || (/dialog|modal/i.test(p.className||'') && !/footer/i.test(p.className||''))) return p;
        p = p.parentElement; hops++;
      }
      return foot.parentElement || foot;
    }
    var ms = document.querySelectorAll('[role="dialog"],[class*="TUXModal" i],[class*="modal" i]');
    for (var j=ms.length-1;j>=0;j--){ if (isVisible(ms[j]) && !/footer|header/i.test(ms[j].className||'')) return ms[j]; }
    return null;
  };
  var sc = pickModal(); if (!sc) return false;
  var rs = sc.querySelectorAll('input[type="radio"]');
  for (var i=0;i<rs.length;i++){ if (isVisible(rs[i])) return true; }
  return false;
})()
"""


# Re-locate the Showcase tab FRESH (re-pick the modal each call) and return its clickable centre,
# so Python's _switch_to_showcase can retry the locate+click BEYOND the single 9s window inside
# _PRODUCT_OPEN_JS (the tab can mount late, or a mid-swap re-render drops the first match — the
# locate miss was the residual cause of "บางครั้งกดติด บางครั้งไม่กด"). Mirrors _PRODUCT_OPEN_JS's
# showcaseBtn + the 2-tab inactive-tab structural fallback. Returns
# {found:bool, hasTabs:bool, x?, y?, active?}.
_SHOWCASE_LOCATE_JS = r"""
(function(){
  var isVisible = function(el){
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
  };
  var pickModal = function(){
    var foots = document.querySelectorAll('[class*="modal-footer" i]'), foot = null;
    for (var i=foots.length-1;i>=0;i--){ if (isVisible(foots[i])){ foot = foots[i]; break; } }
    if (foot){
      var p = foot.parentElement, hops = 0;
      while (p && hops < 10){
        if ((p.getAttribute && p.getAttribute('role') === 'dialog')
            || (/dialog|modal/i.test(p.className||'') && !/footer/i.test(p.className||''))) return p;
        p = p.parentElement; hops++;
      }
      return foot.parentElement || foot;
    }
    var ms = document.querySelectorAll('[role="dialog"],[class*="TUXModal" i],[class*="modal" i]');
    for (var j=ms.length-1;j>=0;j--){ if (isVisible(ms[j]) && !/footer|header/i.test(ms[j].className||'')) return ms[j]; }
    return null;
  };
  var SHOWCASE_RE = /showcase|นำเสนอสินค้า|นำเสนอ/i;
  var tabIsActive = function(el){
    return /--active|is-active|(^|[^-])\bactive\b/i.test(el.className||'')
      || el.getAttribute('aria-selected') === 'true';
  };
  var findTabButtons = function(sc){
    return Array.prototype.slice.call(sc.querySelectorAll(
      '[role="tab"], button[class*="TUXTabBar-item" i], [class*="TabBar-item" i], [class*="TUXTabBar" i]'))
      .filter(function(t){ return isVisible(t); });
  };
  var clickableTab = function(el){
    var p = el, hops = 0;
    while (p && hops < 6){
      var role = p.getAttribute && p.getAttribute('role');
      if (p.tagName === 'BUTTON' || role === 'tab' || role === 'button'
          || /tabbar-item|tab-item|\btab\b/i.test(p.className||'')) return p;
      p = p.parentElement; hops++;
    }
    return el;
  };
  var showcaseBtn = function(sc){
    var bs = findTabButtons(sc).filter(function(t){ return SHOWCASE_RE.test(t.textContent||''); });
    bs.sort(function(a,b){ return (a.textContent||'').length - (b.textContent||'').length; });
    for (var i=0;i<bs.length;i++){ if (bs[i].tagName==='BUTTON') return bs[i]; }
    if (bs.length) return clickableTab(bs[0]);
    var cands = Array.prototype.slice.call(sc.querySelectorAll('button,a,div,span,li'))
      .filter(function(t){ return isVisible(t)
        && SHOWCASE_RE.test(t.textContent||'') && (t.textContent||'').trim().length < 40; });
    cands.sort(function(a,b){ return (a.textContent||'').length - (b.textContent||'').length; });
    return cands.length ? clickableTab(cands[0]) : null;
  };
  var sc = pickModal();
  if (!sc) return {found:false, hasTabs:false};
  var tabs = findTabButtons(sc);
  var btn = showcaseBtn(sc);
  if (!btn && tabs.length === 2){
    var inactive = tabs.filter(function(t){ return !tabIsActive(t); });
    if (inactive.length === 1) btn = clickableTab(inactive[0]);
  }
  if (!btn) return {found:false, hasTabs: tabs.length > 0};
  try { btn.scrollIntoView({block:'center'}); } catch(e){}
  var rc = btn.getBoundingClientRect();
  return {found:true, hasTabs:true, active:tabIsActive(btn),
          x:Math.round(rc.left + rc.width/2), y:Math.round(rc.top + rc.height/2)};
})()
"""


def _with_product_waits(js: str) -> str:
    """Substitute the SLOW-NET wait ceilings (ms) into a product-flow JS blob. Kept in one
    place so "how long do we wait for TikTok" is tunable from the module constants rather than
    scattered as magic numbers across two 300-line JS blobs."""
    return (
        js
        .replace("__ROWWAIT__", str(int(PRODUCT_ROW_WAIT_S * 1000)))
        .replace("__ROWCAP__", str(int(PRODUCT_ROW_HARD_CAP_S * 1000)))
        .replace("__LISTWAIT__", str(int(PRODUCT_LIST_WAIT_S * 1000)))
        .replace("__STEPWAIT__", str(int(PRODUCT_STEP_WAIT_S * 1000)))
    )


def _product_open_js() -> str:
    """JS that opens the Add-product modal + focuses its search box (phase 1; see
    :data:`_PRODUCT_OPEN_JS`)."""
    return _with_product_waits(_PRODUCT_OPEN_JS)


def _product_retag_js() -> str:
    """JS that re-resolves the product search box modal-scoped and re-applies the
    ``data-tb-search`` marker right before typing (see :data:`_PRODUCT_RETAG_JS`)."""
    return _with_product_waits(_PRODUCT_RETAG_JS)


def _product_select_js(product_id: str, cta: str = "") -> str:
    """JS that selects the searched product row, fills the "Product name" (CTA) field,
    and clicks Add (phase 2; see :data:`_PRODUCT_SELECT_JS`). ``cta`` empty → keep
    TikTok's pre-filled product name."""
    return _with_product_waits(
        _PRODUCT_SELECT_JS
        .replace("__PID__", json.dumps(str(product_id)))
        .replace("__CTA__", json.dumps(str(cta)))
    )


def _product_modal_close_js() -> str:
    """JS that closes a half-finished Add-product modal (Cancel / ✕, never Escape) so the
    next product-tag attempt can re-open it clean (see :data:`_PRODUCT_MODAL_CLOSE_JS`)."""
    return _PRODUCT_MODAL_CLOSE_JS


def _product_tagged_js(product_id: str) -> str:
    """JS READ-BACK: is ``product_id`` already attached to the open post? (see
    :data:`_PRODUCT_TAGGED_JS`). Clicks nothing."""
    return _PRODUCT_TAGGED_JS.replace("__PID__", json.dumps(str(product_id)))


def _product_row_ready_js(product_id: str) -> str:
    """JS READ-BACK: has the product list come back with ``product_id``'s row yet, and is it
    still working? (see :data:`_PRODUCT_ROW_READY_JS`). Clicks nothing."""
    return _PRODUCT_ROW_READY_JS.replace("__PID__", json.dumps(str(product_id)))


def _disclosure_js(
    *, ai_label: bool, disclose: bool, your_brand: bool, branded_content: bool
) -> str:
    """JS that applies the disclosure/AI-label toggles (see :data:`_DISCLOSURE_JS`)."""
    flags = json.dumps(
        {
            "aiLabel": ai_label,
            "disclose": disclose,
            "yourBrand": your_brand,
            "brandedContent": branded_content,
        }
    )
    return _DISCLOSURE_JS.replace("__FLAGS__", flags)


def _privacy_js() -> str:
    """JS that sets the post visibility to "Only me" (see :data:`_PRIVACY_JS`)."""
    return _PRIVACY_JS


def _draft_js(wait_ms: int = POST_WAIT_S * 1000) -> str:
    """JS that clicks "Save draft" and verifies the draft saved (see :data:`_DRAFT_JS`)."""
    return _DRAFT_JS.replace("__WAIT__", str(int(wait_ms)))


def _split_schedule_at(value: str) -> tuple[str, str]:
    """Split the SCHEDULE mode's ``publish_at`` ("YYYY-MM-DDTHH:MM") into the
    ("YYYY-MM-DD", "HH:MM") pair the TikTok schedule pickers want. ("", "") when it
    doesn't parse — the caller then leaves the window open to schedule by hand.

    TikTok's time picker only offers minutes in steps of 5 (00,05,…,55), so the minute is
    rounded UP to the next multiple of 5 (ceil keeps it ≥ the requested time → still in the
    future, with the hour/day carried correctly)."""
    dt = parse_schedule_at(value)
    if dt is None:
        return "", ""
    remainder = dt.minute % 5
    if remainder:
        dt = dt + timedelta(minutes=5 - remainder)
    return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M")


def _stage_note(
    *,
    caption_ok: bool,
    product_id: str,
    product_ok: bool,
    product_note: str,
    finalize: str,
    posted: bool,
    drafted: bool = False,
    scheduled: bool = False,
    post_note: str = "",
    post_skipped: bool = False,
    ai_requested: bool = False,
    ai_ok: bool = True,
    disclose_requested: bool = False,
    disclose_ok: bool = True,
    post_confirmed: bool = True,
    verdict_note: str = "",
    warnings: tuple[str, ...] = (),
) -> str:
    """Human-readable summary of what the stage actually accomplished, shown in the UI
    log. Leads with the finalize outcome (post / private / draft / schedule), then flags
    any step the operator must finish by hand (caption / product / disclosure toggles / a
    finalize click that didn't land).

    ``post_confirmed`` False (a Post that landed but the commit read-back couldn't be
    confirmed within the budget) softens the lead line to "ส่งแล้ว · ยังยืนยันไม่ได้" so the
    operator knows to check the window/Posts, instead of a flat "โพสต์สำเร็จ"."""
    # Per-action labels so the lead line matches the chosen delivery method.
    done_msg = {
        FINALIZE_POST: "โพสต์ขึ้น TikTok แล้ว",
        FINALIZE_PRIVATE: "โพสต์ขึ้น TikTok แล้ว (ส่วนตัว — เฉพาะฉัน)",
        FINALIZE_DRAFT: "บันทึกเป็นฉบับร่างใน TikTok แล้ว",
        FINALIZE_SCHEDULE: "ตั้งเวลาโพสต์ใน TikTok แล้ว",
    }
    action_word = {
        FINALIZE_POST: "โพสต์",
        FINALIZE_PRIVATE: "โพสต์ส่วนตัว",
        FINALIZE_DRAFT: "บันทึกฉบับร่าง",
        FINALIZE_SCHEDULE: "ตั้งเวลาโพสต์",
    }.get(finalize, "โพสต์")
    parts: list[str] = []
    if posted and not post_confirmed:
        # TikTok accepted the post, but the clip never showed in the Posts list within the
        # budget — say so honestly and point at the still-open window / Posts page.
        parts.append(
            f"กด{action_word}แล้ว · ⏳ ยังยืนยันไม่ได้ว่าขึ้นจริง — เปิดหน้าต่างไว้ ตรวจในหน้า Posts"
        )
    elif verdict_note and (posted or scheduled):
        # What the Posts row says beats the plain "done": a clip under review is not on the
        # profile yet, and that is what the operator goes to look for.
        parts.append(verdict_note)
    elif posted or drafted or scheduled:
        parts.append(done_msg.get(finalize, "โพสต์ขึ้น TikTok แล้ว"))
    elif post_skipped:
        # Generic lead — the exact unfinished step (product / AI-label / Disclose) is appended below.
        parts.append(f"ยังไม่{action_word} — มีขั้นตอนที่ต้องทำให้สำเร็จก่อน (ทำต่อในหน้าต่างที่เปิดไว้)")
    elif finalize:
        parts.append(f"{action_word}อัตโนมัติไม่สำเร็จ ({post_note})")
    else:
        parts.append("staged in TikTok — review & press Post")
    if not caption_ok:
        parts.append("แคปชั่นอาจต้องแก้เอง")
    if product_id:
        parts.append(product_note if product_ok else f"{product_note} — ปักเองได้ในหน้าต่าง")
    if ai_requested and not ai_ok:
        parts.append("ติ๊ก AI-generated ไม่สำเร็จ — ติ๊กเองในหน้าต่าง")
    if disclose_requested and not disclose_ok:
        parts.append("ตั้ง Disclose post content ไม่สำเร็จ — ตั้งเองในหน้าต่าง")
    parts.extend(warnings)
    return "; ".join(p for p in parts if p)


def _product_fail_note(res: object) -> str:
    """Failure note for product tagging, folding in the select-phase diagnostics so a
    miss is debuggable from the log: ``typed`` (what landed in the search box),
    ``rows`` (how many showed), ``active`` (the focused element)."""
    if not isinstance(res, dict):
        return "ปักตะกร้าไม่สำเร็จ (unknown)"
    err = res.get("error", "unknown")
    bits = [
        f"{k}={res[k]!r}" if k in ("typed", "active") else f"{k}={res[k]}"
        for k in ("typed", "rows", "active")
        if k in res
    ]
    if isinstance(res.get("sample"), list) and res["sample"]:
        bits.append("sample=" + " | ".join(str(s) for s in res["sample"][:8]))
    if bits:
        err = f"{err} [{' '.join(bits)}]"
    return f"ปักตะกร้าไม่สำเร็จ ({err})"


@dataclass(frozen=True)
class _Finalized:
    """How a finalize action ended. ``posted`` / ``scheduled`` / ``drafted``: at most one is True."""

    posted: bool = False
    drafted: bool = False
    scheduled: bool = False
    note: str = ""
    item_id: str = ""
    verdict: PostVerdict = PostVerdict("")
    stalled: bool = False            # the clip never finished uploading: safe to upload again
    refused: bool = False            # TikTok said no: the same clip again will not help
    publish_failed: bool = False     # TikTok took the clip, then failed to publish it
    maybe_committed: bool = False    # may be on TikTok: never upload it again unasked
    keep_window: bool = False        # someone has to act in the window
    warnings: tuple[str, ...] = ()
    evidence: dict = field(default_factory=dict)

    @property
    def confirmed(self) -> bool:
        """False when TikTok took the clip but its row can't vouch for it yet: never seen, or still
        composing, which can still end in "Failed to publish". The window stays open then."""
        return self.verdict.state not in ("sent", "processing") or not (
            self.posted or self.scheduled
        )


def _not_landed(commit: PostCommit) -> _Finalized:
    return _Finalized(
        note=commit.note,
        stalled=commit.stalled,
        refused=commit.refused,
        maybe_committed=commit.unconfirmed,
        keep_window=commit.needs_person,
        warnings=commit.warnings,
        evidence=commit.evidence,
    )


def _not_found(commit: PostCommit, watch: PostWatch) -> _Finalized:
    """The reply was lost and the clip isn't in the Posts list. A list read after the press says it
    isn't there, so a person may post it again; with no list at all nothing is known, so it is held."""
    listed = watch.listed_since(commit.pressed_at)
    note = f"{commit.note} — ไม่พบคลิปในหน้า Posts" if listed else commit.note
    return _Finalized(
        note=note,
        maybe_committed=not listed,
        keep_window=True,
        warnings=commit.warnings,
        evidence=commit.evidence,
    )


def _failed_after_landing(commit: PostCommit, verdict: PostVerdict, item_id: str) -> _Finalized:
    """TikTok holds a row that failed. Uploading again is only automatic on TikTok's own id for this
    clip: a row found by time and caption could be some other clip's."""
    held = not commit.item_id
    return _Finalized(
        note=verdict.note,
        item_id=item_id,
        verdict=verdict,
        refused=verdict.refused,
        publish_failed=not verdict.refused and not held,
        maybe_committed=held and not verdict.refused,
        warnings=commit.warnings,
        evidence=commit.evidence,
    )


def _schedule_epoch(schedule_at: str) -> int:
    """``schedule_at`` as epoch seconds, on TikTok's 5-minute grid. 0 when there is none."""
    date_str, time_str = _split_schedule_at(schedule_at) if schedule_at else ("", "")
    if not date_str or not time_str:
        return 0
    return int(time.mktime(time.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")))


def _verdict_step(verdict: PostVerdict) -> str:
    """The closing line of the play-by-play. Says what the Posts row said, nothing kinder."""
    if verdict.state == "scheduled":
        return "✅ ตั้งเวลาโพสต์เรียบร้อยแล้ว" + (f" — {verdict.note}" if verdict.note else "")
    if not verdict.note:
        return "✅ ยืนยันโพสต์ขึ้น TikTok แล้ว"
    return verdict.note if verdict.note.startswith("⚠") else f"⏳ {verdict.note}"


class _Conn:
    """A connected CDP websocket with auto-incrementing command ids.

    Command replies are matched by ``id``. CDP *events* (frames with a ``method`` and no
    ``id`` — e.g. ``Network.responseReceived``) carry no id, so while waiting for a reply we
    STASH them in :attr:`_events` (bounded) instead of discarding them. That lets a caller
    that turned a domain on (e.g. ``Network.enable``) read back what happened — used by the
    Post-create capture to bind the just-posted clip's real video id. Events are only drained
    while some ``cmd`` is actively receiving, which is fine here: the post-confirm poll issues
    commands continuously through the window we care about."""

    # Keep only the most recent events so an enabled Network domain can't grow the buffer
    # without bound while the staged window sits open.
    _MAX_EVENTS = 800

    def __init__(self, ws) -> None:
        self._ws = ws
        self._id = 0
        self._events: list[dict] = []
        self._watchers: list[Callable[[dict], None]] = []

    def clear_events(self) -> None:
        """Drop all buffered events — called right before Post so the only /video/<id> seen
        afterwards is THIS post's."""
        self._events.clear()

    def watch_events(self, fn: Callable[[dict], None]) -> None:
        """Have ``fn`` see EVERY event as it is drained — before the bounded buffer can trim it.

        ✅ MEASURED 2026-10-17: a Facebook page post navigates to the home feed the moment Post is
        clicked, and that load drains as hundreds of Network events in a single read. The create
        request at its head was trimmed out of the 800-event buffer before the reader's next scan
        ever saw it. A caller waiting for one specific request watches instead of scanning."""
        self._watchers.append(fn)

    def _stash_event(self, data: dict) -> None:
        for fn in tuple(self._watchers):
            try:
                fn(data)
            except Exception:  # noqa: BLE001 — a watcher must never break the command loop
                log.debug("cdp event watcher failed", exc_info=True)
        self._events.append(data)
        if len(self._events) > self._MAX_EVENTS:
            # trim oldest in one slice (cheap, infrequent)
            del self._events[: len(self._events) - self._MAX_EVENTS]

    async def cmd(self, method: str, params: dict | None = None, *, session_id=None) -> dict:
        self._id += 1
        msg_id = self._id
        msg: dict = {"id": msg_id, "method": method}
        if params:
            msg["params"] = params
        if session_id:
            msg["sessionId"] = session_id
        await self._ws.send(json.dumps(msg))
        while True:  # ids are unique across the connection, so match on id alone
            data = json.loads(await self._ws.recv())
            if data.get("id") != msg_id:
                # A CDP event (no matching id) — stash it (bounded) rather than discard, so an
                # enabled domain's traffic is readable by the caller.
                if data.get("method") and "id" not in data:
                    self._stash_event(data)
                continue
            if "error" in data:
                raise CdpPublishError(f"CDP {method}: {data['error']}")
            return data.get("result", {})


_LIVE_STREAMER_DASH = "https://shop.tiktok.com/streamer/live/product/dashboard"

# The MAIN-world glue injected (after hook/studio/driver-core) for the multi-channel LIVE cast.
# It bridges the studio's window.postMessage channel to this process (which polls state() and does
# the 127.0.0.1 /offer fetch itself — no page CORS / Private-Network-Access limits) and runs the
# shared go-live driver (window.__TBLiveDriver, from tb-live-driver-core.js). The eval+poll shape
# mirrors how _FEED_ACTIVITY_JS is driven over CDP. Transport only — selectors live in driver-core.
_LIVE_CAST_SHIM_JS = r"""
(function () {
  "use strict";
  if (window.__tbcast) return;
  var st = { studioStage: "", pendingSignal: null, golive: null };
  window.addEventListener("message", function (ev) {
    if (ev.source !== window) return;
    var m = ev.data;
    if (!m || m.__tblive !== true || m.channel !== "iso") return;
    if (m.type === "studio-status") { st.studioStage = (m.payload && m.payload.stage) || ""; }
    else if (m.type === "signal") {
      var p = m.payload || {};
      st.pendingSignal = { id: p.id, sdp: p.sdp, type: p.type, liveOrigin: p.liveOrigin };
    }
  });
  function toStudio(type, payload) {
    window.postMessage({ __tblive: true, channel: "main", type: type, payload: payload }, "*");
  }
  window.__tbcast = {
    ready: true,
    start: function (opts) {
      st.studioStage = "connecting"; st.pendingSignal = null; st.golive = null;
      toStudio("start", opts);
    },
    answer: function (id, sdp, sessionid) {
      st.pendingSignal = null;
      toStudio("signal-answer", { id: id, sdp: sdp, type: "answer", sessionid: sessionid });
    },
    signalError: function (id, error) {
      st.pendingSignal = null;
      toStudio("signal-error", { id: id, error: error });
    },
    stop: function () { toStudio("stop", {}); st.studioStage = "stopped"; },
    goLive: function (opts) {
      st.golive = { done: false, result: null };
      var p = window.__TBLiveDriver
        ? window.__TBLiveDriver.goLive(opts)
        : Promise.resolve({ ok: false, error: "driver_core_not_loaded" });
      Promise.resolve(p)
        .then(function (r) { st.golive = { done: true, result: r }; })
        .catch(function (e) { st.golive = { done: true, result: { ok: false, error: String(e) } }; });
    },
    state: function () { return st; }
  };
})();
"""


# A LIVE Manager evaluate (evaluate_in_live_manager): how long a freshly opened Chrome may take to
# show the page, how long the page may take to be ready (``ready``), and each ready poll's own limit.
LIVE_TAB_WAIT_S = 30.0
LIVE_READY_WAIT_S = 45.0
LIVE_READY_POLL_S = 5.0
LIVE_DETACH_TIMEOUT_S = 2.0


def _kill_launched(launch: asyncio.Future) -> None:
    """A launch future's Chrome, killed once it exists (in_own_live_manager cancelled mid-launch)."""
    if launch.cancelled() or launch.exception() is not None:
        return
    try:
        _kill_tree(launch.result())
    except Exception:  # noqa: BLE001 — best-effort, at shutdown
        log.warning("could not kill a LIVE Manager Chrome launched as its add was cancelled",
                    exc_info=True)


async def evaluate_in_live_manager(
    ws_url: str,
    expression: str,
    *,
    timeout_s: float,
    tab_wait_s: float = 0.0,
    ready: str | None = None,
    connect: Callable[..., Any] | None = None,
) -> Any:
    """Evaluate ``expression`` — a promise, awaited, its value returned — in the MAIN world of the
    LIVE Manager tab of the Chrome at ``ws_url`` (the LIVE console when there is one, else any LIVE
    Manager page). Main world because LIVE Manager's API is SIGNED by TikTok's own SDK, which
    patches the page's XMLHttpRequest (live_manager_products, tiktok_showcase_add).

    ``tab_wait_s``: a Chrome just launched is given this long for the page to appear. ``ready``: a
    JS expression polled once a second (up to ``LIVE_READY_WAIT_S``) until it is ``true`` before
    ``expression`` runs — a tab is listed under its URL while its document is still blank, and a
    redirect mid-load destroys the context an evaluate runs in; not ready in time, ``expression``
    runs anyway and says what it finds. Raises :class:`NoLiveManagerTab` when no page appears,
    :class:`CdpPublishError` when the page throws, and ``asyncio.TimeoutError`` past ``timeout_s``
    of the page's own work."""
    async with (connect or websockets.connect)(
        ws_url, max_size=4 * 1024 * 1024, open_timeout=10, proxy=None
    ) as ws:
        conn = _Conn(ws)
        deadline = time.monotonic() + max(0.0, tab_wait_s)
        while True:
            infos = (await conn.cmd("Target.getTargets")).get("targetInfos") or []
            pages = [
                t for t in infos
                if t.get("type") == "page" and str(t.get("url") or "").startswith(LIVE_MANAGER_URL)
            ]
            if pages or time.monotonic() >= deadline:
                break
            await asyncio.sleep(1.0)
        if not pages:
            raise NoLiveManagerTab("no LIVE Manager page")
        page = next(
            (t for t in pages if t["url"][len(LIVE_MANAGER_URL):].startswith("/live/")), pages[0]
        )
        attached = await conn.cmd(
            "Target.attachToTarget", {"targetId": page["targetId"], "flatten": True}
        )
        session = attached.get("sessionId")
        if not session:
            raise NoLiveManagerTab("could not attach to the LIVE Manager page")
        try:
            if ready:
                await _wait_page_ready(conn, session, ready)
            res = await asyncio.wait_for(
                conn.cmd(
                    "Runtime.evaluate",
                    {"expression": expression, "awaitPromise": True, "returnByValue": True},
                    session_id=session,
                ),
                timeout_s,
            )
        finally:
            try:
                await asyncio.wait_for(
                    conn.cmd("Target.detachFromTarget", {"sessionId": session}),
                    LIVE_DETACH_TIMEOUT_S,
                )
            except (CdpPublishError, asyncio.TimeoutError, OSError, websockets.WebSocketException):
                pass  # the tab went with it
    if res.get("exceptionDetails"):
        detail = (res["exceptionDetails"].get("exception") or {}).get("description") or ""
        raise CdpPublishError(f"the LIVE Manager page threw: {detail[:200]}")
    return (res.get("result") or {}).get("value")


async def _wait_page_ready(conn: _Conn, session: str, ready: str) -> bool:
    """Poll ``ready`` in the attached page until it is ``true`` (see evaluate_in_live_manager).
    A poll that throws or hangs — the page navigating under it — is just not ready yet."""
    deadline = time.monotonic() + LIVE_READY_WAIT_S
    while True:
        try:
            res = await asyncio.wait_for(
                conn.cmd("Runtime.evaluate", {"expression": ready, "returnByValue": True},
                         session_id=session),
                LIVE_READY_POLL_S,
            )
            if (res.get("result") or {}).get("value") is True:
                return True
        except (CdpPublishError, asyncio.TimeoutError):
            pass
        if time.monotonic() >= deadline:
            log.info("LIVE Manager page not ready in %.0f s — running anyway", LIVE_READY_WAIT_S)
            return False
        await asyncio.sleep(1.0)


class CdpPublish(PostFlow):
    """Drives a Chrome (left open) via CDP to stage a TikTok upload as a saved account."""

    def __init__(self, chrome_path: str, profiles_root: Path) -> None:
        self._chrome = chrome_path
        self._profiles_root = Path(profiles_root)
        # The single still-open staged session (proc, profile) — left open for the
        # operator to review & Post, then reclaimed when the NEXT job stages. None
        # until the first publish.
        self._open: tuple[subprocess.Popen, Path, str] | None = None
        # A monotonic id for the currently-open window so a caller can later close
        # *that specific* window and never one staged after it (0 = nothing open).
        self._open_token = 0
        self._token_seq = 0
        # Told each time the app presses "Post now" for a person in a window it left to them (the
        # hub logs it). Nothing watches those windows until it is set. [[tiktok_continue_watch]]
        self.on_continue_pressed: Press | None = None
        self._continue_watch: asyncio.Task | None = None
        # One product-image scrape at a time — they share a single PERSISTENT profile
        # (warms up so TikTok challenges it far less), and Chrome locks a user-data-dir.
        self._scrape_lock = asyncio.Lock()
        # One "ไถฟีด + สุ่มกดหัวใจ" feed-warm session at a time — it opens a Chrome on an
        # account's warm profile, and Chrome locks a user-data-dir, so two concurrent modes'
        # delays must not launch on the same profile at once. See :meth:`warm_feed`.
        self._warm_lock = asyncio.Lock()
        # The account's LIVE Manager window (proc, profile, port): Chrome on the account's warm
        # profile — nothing driven, nothing injected into the page; its DevTools port is only READ
        # through (live_comment_reader) — left to the operator for as long as they are live. Never
        # reclaimed: a publish on that profile WAITS for it to close (operator's choice), a
        # "ดูบัญชีของฉัน" is refused, a feed-warm skips. See open_live_manager.
        self._live: _LiveWindow | None = None
        # Multi-channel LIVE cast: channel_key -> (proc, profile) of a Chrome left broadcasting a
        # Triple Live avatar into that account's TikTok LIVE. Torn down by cast_stop. See cast_channel.
        self._casts: dict[str, tuple[subprocess.Popen, Path]] = {}
        _sweep_stale(self._profiles_root)  # reclaim publish-*/login-* profiles left behind

    async def stage(
        self,
        cookie_blob: str,
        media_path: Path,
        caption: str = "",
        *,
        product_id: str = "",
        product_title: str = "",
        product_cta: str = "",
        finalize: str = FINALIZE_NONE,
        schedule_at: str = "",
        ai_label: bool = False,
        disclose: bool = False,
        your_brand: bool = False,
        branded_content: bool = False,
        persist_profile: Path | None = None,
        on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> dict:
        """Open Chrome as the saved account, attach ``media_path``, type ``caption``.

        ``schedule_at`` ("YYYY-MM-DDTHH:MM", naive local) drives TikTok Studio's OWN "Schedule"
        UI instead of posting now — so TikTok publishes at that time with the app closed; ``posted``
        in the result then means "scheduled". Mutually exclusive with auto_post posting now.

        When ``product_id`` is given, the TikTok Shop product is pinned to the post
        (the verified Add-product flow). ``finalize`` chooses what to do once the clip is
        staged — these actually publish/save, so the manual showcase ① อัปคลิป step leaves
        it at ``FINALIZE_NONE`` (stage only, review-only):

        - ``FINALIZE_NONE``     — stage only; the operator reviews and finishes by hand.
        - ``FINALIZE_POST``     — click Post (public).
        - ``FINALIZE_PRIVATE``  — set visibility "Only me", then Post.
        - ``FINALIZE_DRAFT``    — click "Save draft" (no post).
        - ``FINALIZE_SCHEDULE`` — set date+time (from ``schedule_at``, "YYYY-MM-DDTHH:MM"),
                                  then click Schedule.

        Leaves the window OPEN (review the result, or finish a step that didn't
        complete), but FIRST closes the previously-staged window so they can't pile up
        (the operator reviews one upload at a time, and the hub's publish lock
        serialises us). Returns ``{ok, posted, drafted?, scheduled?, note, stalled?}`` —
        ``posted``/``drafted``/``scheduled`` is True only when that finalize action was
        verified. Raises :class:`CdpPublishError` on a catastrophic failure (no usable
        cookies, no Chrome, upload page never loaded); on any failure OR cancel the
        just-launched Chrome is killed (the warm profile dir is kept).

        ``on_step`` (optional) is an async callback invoked with a short Thai message
        before each sub-step (upload → caption → product → disclosure → finalize), so the
        caller can narrate live progress in its log. Best-effort: a raising/slow
        callback never disturbs the stage.
        """
        cookies = cookie_blob_to_cdp(cookie_blob)
        # Prefer the per-account PERSISTENT session saved at login (the FULL session — device
        # tokens etc., not just cookies), so the post runs as the EXACT account the operator
        # signed into (one Chrome for login AND post → fixes the 403 a cookie-only session
        # hits). Fall back to the shared warm publish profile + cookie injection for legacy
        # accounts that have no persisted session. [[multi-profile]]
        using_warm = persist_profile is not None and persist_profile.exists()
        # The saved cookie blob is the auth source ONLY on the cookie-only fallback. A warm
        # persist profile is ALREADY signed in with TikTok's LIVE rotated session — re-injecting
        # the login-day SNAPSHOT over it overwrites the fresh session/CSRF cookies with stale
        # values, which is what got accounts logged out at the post step. So inject (and require)
        # the blob ONLY when there's no warm session to ride; on the warm path we instead harvest
        # the rotated cookies back to keep the saved snapshot fresh.
        # [[tiktok-post-step-logout-cookie-overwrite]]
        if not cookies and not using_warm:
            raise CdpPublishError("the saved TikTok account has no usable cookies")
        media_path = Path(media_path)
        if not media_path.is_file():
            raise CdpPublishError(f"media file not found: {media_path}")
        profile = persist_profile if using_warm else self._profiles_root / PUBLISH_PROFILE_NAME
        # The account is live from its LIVE Manager window on this very profile: wait for the
        # operator to close it rather than close the live under them (their choice). Waits for as
        # long as the live lasts; a Stop cancels the job and this wait with it.
        await self._wait_live_closed(profile, on_step)
        # Keep at most ONE staged window open: reclaim the previous before opening next.
        await self._reclaim_open_clean()
        # Also close any ORPHAN Chrome still locking the chosen profile that we didn't track
        # (e.g. left by a crash/restart) — Chrome locks the user-data-dir, so a stray one
        # would block the launch below.
        await asyncio.to_thread(self._kill_stray_chrome_on_profile, profile)
        last_err: Exception | None = None
        for _ in range(LAUNCH_ATTEMPTS):
            port = _free_port()
            proc = await asyncio.to_thread(self._launch, profile, port)
            try:
                ws_url = await self._browser_ws(port)
            except CdpPublishError as e:
                last_err = e
                await asyncio.to_thread(_kill_tree, proc)  # kill proc, KEEP the warm profile
                continue
            try:
                await self._resume_session(ws_url, profile)
                res = await self._stage(
                    ws_url,
                    cookies,
                    media_path,
                    caption,
                    product_id,
                    finalize,
                    schedule_at=schedule_at,
                    product_title=product_title,
                    product_cta=product_cta,
                    ai_label=ai_label,
                    disclose=disclose,
                    your_brand=your_brand,
                    branded_content=branded_content,
                    on_step=on_step,
                    # warm profile already signed in → don't clobber its live session with the
                    # stale blob; harvest the rotated cookies back instead. Fallback path injects.
                    inject_cookies=not using_warm,
                    harvest_cookies=using_warm,
                )
            except BaseException:  # failure OR cancel: kill the Chrome (keep profile warm)
                try:
                    # A code typed before the failure still counts for the next try.
                    await self._keep_session(ws_url, profile)
                finally:
                    await asyncio.to_thread(_kill_tree, proc)
                raise
            # A finalize ATTEMPT (post/schedule/draft — including the in-window 3× Post retry in
            # _finalize) normally CLOSES the window: if it landed, the job's done; if it STILL
            # didn't post after the retries it's a failure — close it rather than pile up STAGED
            # windows waiting on a manual click (the operator's call). TWO paths stay OPEN: the
            # REVIEW-ONLY showcase ① อัปคลิป path (FINALIZE_NONE), and a post whose outcome nobody can
            # state (landed unconfirmed, or may have landed) — left up so the operator can verify it
            # in the live window, and so a too-fast close never aborts an in-flight commit. The
            # next stage() reclaims it, so at most one lingers. The profile dir is kept warm either
            # way. [[multi-profile]] [[post-confirmation-is-dom-signal-not-verified-live]]
            landed = bool(res.get("posted") or res.get("scheduled"))
            unknown = res.get("post_maybe_committed") or (
                landed and res.get("post_confirmed") is False
            )
            if finalize != FINALIZE_NONE and not unknown and not res.get("keep_window"):
                try:
                    await self._keep_session(ws_url, profile)  # a code typed here counts next row
                    await self._graceful_close(ws_url, proc)  # flush cookies before the kill
                finally:
                    await asyncio.to_thread(_kill_tree, proc)  # close — done or failed-after-retries
                    self._open = None
                    self._open_token = 0
            else:
                self._token_seq += 1
                self._open = (proc, profile, ws_url)  # review/unconfirmed → leave open; reclaimed next
                self._open_token = self._token_seq
                # The review window is the person's to post from, so their "Continue to post?" is
                # answered. A window whose post the app pressed itself is not: pressing again there
                # could post the clip twice.
                if finalize == FINALIZE_NONE:
                    self._watch_left_window(ws_url)
            return res
        raise last_err or CdpPublishError("could not start a debug browser")

    async def _reclaim_open_clean(self) -> None:
        """Reclaim the previously-staged window, closing Chrome CLEANLY first so it flushes its
        cookies to disk before the kill. A device-trust cookie the operator just earned by passing
        "Verify it's really you" then survives into the next row's Chrome, instead of being dropped
        by the force-kill (MEASURED 2026-11-05) and leaving the next row challenged again.
        [[tiktok-post-step-logout-cookie-overwrite]]"""
        self._stop_continue_watch()
        snapshot = self._open
        if snapshot is not None:
            _proc, _profile, ws_url = snapshot
            if ws_url:
                await self._keep_session(ws_url, _profile)
                await self._graceful_close(ws_url, _proc)
        await asyncio.to_thread(self._reclaim_open)  # kill fallback + lock-release pause

    async def _keep_session(self, ws_url: str, profile: Path | None) -> None:
        """Keep the profile's TikTok session cookies before its Chrome closes, for
        :meth:`_resume_session` to put back at the next launch: TikTok's verify fingerprint lives in
        one, so a code a person typed counts for the next post too. Best-effort.
        [[tiktok-verify-every-post-session-cookies]]"""
        if not ws_url or not _carries_session(profile):
            return
        try:
            async with websockets.connect(
                ws_url, max_size=None, open_timeout=BROWSER_CLOSE_TIMEOUT_S, proxy=None
            ) as ws:
                res = await asyncio.wait_for(
                    _Conn(ws).cmd("Storage.getCookies"), timeout=BROWSER_CLOSE_TIMEOUT_S
                )
        except _SESSION_IO_ERRORS:
            return
        await asyncio.to_thread(keep_tiktok_session, profile, (res or {}).get("cookies") or [])

    async def _resume_session(self, ws_url: str, profile: Path) -> None:
        """Put the profile's kept TikTok session cookies back into a Chrome just launched on it,
        before any page loads. Chrome dropped them when it started; a browser that stayed open would
        still have them. Best-effort. [[tiktok-verify-every-post-session-cookies]]"""
        if not _carries_session(profile):
            return
        cookies = await asyncio.to_thread(kept_tiktok_session, profile)
        if not cookies:
            return
        try:
            async with websockets.connect(
                ws_url, max_size=None, open_timeout=BROWSER_CLOSE_TIMEOUT_S, proxy=None
            ) as ws:
                await asyncio.wait_for(
                    _Conn(ws).cmd("Storage.setCookies", {"cookies": cookies}),
                    timeout=BROWSER_CLOSE_TIMEOUT_S,
                )
        except _SESSION_IO_ERRORS:
            log.warning("could not put back the TikTok session of %s", Path(profile).name)

    async def _graceful_close(self, ws_url: str, proc: subprocess.Popen) -> None:
        """Ask Chrome to close CLEANLY (CDP ``Browser.close``) so it FLUSHES its in-memory cookie
        store to the profile dir before teardown. Best-effort: any failure falls through to the
        ``_kill_tree`` fallback, and a clean exit makes that kill a no-op. The twin of
        ``CdpLogin._graceful_close``. [[tiktok-post-step-logout-cookie-overwrite]]"""
        try:
            async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
                # Chrome may close before acking, so don't wait on the reply for ever.
                await asyncio.wait_for(
                    _Conn(ws).cmd("Browser.close"), timeout=BROWSER_CLOSE_TIMEOUT_S
                )
        except (OSError, websockets.WebSocketException, CdpPublishError, asyncio.TimeoutError):
            return  # couldn't connect / no ack — the kill fallback handles it
        for _ in range(GRACEFUL_CLOSE_STEPS):  # let Chrome unwind + commit before the kill
            if proc.poll() is not None:
                return
            await asyncio.sleep(GRACEFUL_CLOSE_POLL_S)

    def _reclaim_open(self) -> None:
        """Close the previously-staged window (kill the Chrome) but KEEP its profile dir so the
        TikTok session stays warm for the next job. The kill FALLBACK behind
        :meth:`_reclaim_open_clean` — callers prefer the clean close so cookies flush first.
        Best-effort."""
        if self._open is None:
            return
        proc, _profile, _ws = self._open
        self._open = None
        self._open_token = 0
        _kill_tree(proc)
        time.sleep(0.4)  # let Windows release the user-data-dir lock before the next launch

    def _kill_stray_chrome_on_profile(self, profile: Path | None = None) -> None:
        """Close any Chrome still locking the chosen publish/persist profile that this app
        didn't launch (an orphan left by a crash/restart) — Chrome locks a user-data-dir,
        so a stray one blocks the next launch. Matches chrome.exe by OUR FULL --user-data-dir
        PATH in its command line: the path is UNIQUE per profile, so a sibling profile's
        publish Chrome (which can share the dir NAME — e.g. the fallback "tiktok-publish-
        profile" — but lives under profiles/<id>/) is NEVER killed. This is what stopped two
        profiles from "fighting over the browser" at post time. Best-effort. [[multi-profile]]"""
        target = str(profile or (self._profiles_root / PUBLISH_PROFILE_NAME))
        if os.name != "nt":
            # POSIX (macOS/Linux): pkill any Chrome whose argv carries our FULL profile path.
            _posix_reap_by_token(target)
            time.sleep(0.3)
            return
        safe = target.replace("'", "''")  # single-quote for the PowerShell string literal
        ps = (
            "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
            "Where-Object { $_.CommandLine -and $_.CommandLine.Contains('" + safe + "') } | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
        )
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, **_no_window(),
            )
            time.sleep(0.5)  # let Windows release the user-data-dir lock before relaunch
        except Exception:
            log.warning("stray publish-Chrome cleanup failed")

    def open_token(self) -> int:
        """Identity of the currently-open staged window (0 if none). A caller records
        this right after staging so it can later close exactly that window — see
        :meth:`close_open`."""
        return self._open_token

    async def close_open(self, token: int | None = None) -> bool:
        """Close the currently-open staged window and reclaim its profile.

        When ``token`` is given, close ONLY if it still matches the open window — so a
        window staged later (e.g. by the publish pipeline, which reclaims-then-reopens)
        is never closed by mistake. Returns True iff a window was actually closed.
        """
        if self._open is None:
            return False
        if token is not None and token != self._open_token:
            return False
        await self._reclaim_open_clean()
        return True

    # ---- "Continue to post?" in a window left to a person ------------------------------------
    def _watch_left_window(self, ws_url: str) -> None:
        """Answer "Continue to post?" with Post now in the window just left open, for as long as
        it stays the open window (operator 2026-12-08). See :mod:`.tiktok_continue_watch`."""
        self._stop_continue_watch()
        if self.on_continue_pressed is None or not ws_url:
            return
        self._continue_watch = asyncio.create_task(
            self._answer_continue_to_post(ws_url, self._open_token, self.on_continue_pressed)
        )

    def _stop_continue_watch(self) -> None:
        task, self._continue_watch = self._continue_watch, None
        if task is not None and not task.done():
            task.cancel()

    async def _answer_continue_to_post(self, ws_url: str, token: int, on_press: Press) -> None:
        """The watch on one window: ends when the window closes or is no longer the open one."""
        try:
            async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
                await watch_continue_to_post(
                    _Conn(ws),
                    on_press=on_press,
                    keep_going=lambda: self._open_token == token,
                )
        except _SESSION_IO_ERRORS:
            return  # the window closed (or its Chrome went): nothing left to answer
        except Exception:  # noqa: BLE001 — a watch must never take the app down with it
            log.exception("continue-to-post watch crashed")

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
            # The publish window opens UNFOCUSED (the app fires it after generation while the
            # operator is elsewhere) → Chrome would throttle it as a background/occluded
            # window: it pauses requestAnimationFrame and de-prioritises timers/network. TikTok
            # Studio's uploader drives its ingest on those, so a throttled window left the clip
            # SPINNING forever ("ค้างที่การอัปโหลด") — while the user-attended (foreground)
            # showcase ① อัปคลิป upload never stalled. These three flags keep the renderer
            # running at full speed regardless of focus/occlusion (the Puppeteer defaults; they
            # do NOT trip the "unsupported flag" infobar). [[tiktok-publish-upload-stall]]
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            # NOTE: deliberately NOT passing --disable-blink-features=AutomationControlled.
            # It triggers Chrome's "unsupported command-line flag ... Stability and security
            # will suffer" infobar; the navigator.webdriver tell TikTok keys off is hidden
            # purely via _STEALTH_JS (Page.addScriptToEvaluateOnNewDocument in _stage), which
            # is enough on its own — and avoids the noisy banner.
            # The publish profile is reused and torn down with an unclean force-kill (never
            # Browser.close), so it reopens "crashed" — without these Chrome restores the prior
            # session's tab(s) on top of the command-line about:blank, so a stray blank tab piles
            # up one-per-post. Suppress the restore/crash bubble so each launch starts clean (the
            # _attach_page sibling-target reap is the belt to this suspenders).
            # [[tiktok-publish-blank-tab-accumulation]]
            "--hide-crash-restore-bubble",
            "--disable-session-crashed-bubble",
            "--window-size=1280,900",
            "about:blank",  # set cookies BEFORE navigating to the (authed) upload page
        ]
        log.info("launching publish Chrome on port %d: %s", port, profile.name)
        # Clear the inherited PyInstaller _MEIPASS DLL dir for the spawn so this Chrome can't
        # fail with SxS [WinError 14001] (see launcher.spawn_clean_dll_dir); LaunchServices on macOS.
        proc = popen_chrome(
            args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **_spawn_kwargs()
        )
        # Brand the visible publish window with the Triple Bot taskbar/title-bar icon (the
        # operator reviews & clicks Post here, so it must read as ours). Best-effort/Windows.
        _brand_chrome_window(proc.pid)
        return proc

    # ---- "ไถฟีด + สุ่มกดหัวใจ" feed-warm (runs DURING the inter-row delay) -------
    async def warm_feed(
        self,
        cookie_blob: str,
        *,
        persist_profile: Path | None,
        duration_s: int,
        like_prob: float,
        on_step: Callable[[str], Awaitable[None]] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> dict:
        """Browse the account's TikTok For-You feed like a human for up to ``duration_s``
        seconds — scroll to the next video every few seconds and, with probability
        ``like_prob`` (0..1), like the current one. Meant to run while the inter-row delay
        counts down so a posting account also shows normal viewing/engagement between uploads.

        Rides the SAME warm per-account profile the publish uses (already signed in) so the
        views/likes come from the real account; falls back to the shared publish profile +
        injected cookies for a legacy cookie-only account. Serialised by ``_warm_lock``
        (Chrome locks a user-data-dir) and bounded by ``duration_s`` / ``should_stop`` so it
        never outlives the delay or a Stop/Skip. Best-effort: any failure (or no usable
        session) returns ``{"watched": n, "liked": n}`` without raising, and always kills its
        own Chrome (keeping the profile warm). [[inter-row-delay]]
        """
        stop = should_stop or (lambda: False)
        deadline = time.monotonic() + max(0, int(duration_s))
        result = {"watched": 0, "liked": 0}
        cookies = cookie_blob_to_cdp(cookie_blob)
        using_warm = persist_profile is not None and Path(persist_profile).exists()
        if not cookies and not using_warm:
            return result  # nothing to authenticate with — skip silently
        profile = (
            Path(persist_profile) if using_warm else self._profiles_root / PUBLISH_PROFILE_NAME
        )
        async with self._warm_lock:
            # A queued warm (another mode held the lock for its whole delay) may already be out
            # of time — bail before spending a Chrome launch on a window we'd close at once.
            if stop() or time.monotonic() >= deadline:
                return result
            # The account is live from this profile: browsing would have to close its window.
            if self.live_open(profile):
                return result
            # Don't stomp a staged REVIEW window left open for THIS same account (a post that
            # couldn't be confirmed) — that's the operator's to inspect; browse only when the
            # profile is otherwise idle. The next publish reclaims that window regardless.
            if self._open is not None and Path(self._open[1]) == profile:
                return result
            await asyncio.to_thread(self._kill_stray_chrome_on_profile, profile)
            last: Exception | None = None
            for _ in range(LAUNCH_ATTEMPTS):
                port = _free_port()
                proc = await asyncio.to_thread(self._launch, profile, port)
                try:
                    ws_url = await self._browser_ws(port)
                except CdpPublishError as e:
                    last = e
                    await asyncio.to_thread(_kill_tree, proc)  # keep the warm profile dir
                    continue
                try:
                    await self._resume_session(ws_url, profile)
                    await self._browse_feed(
                        ws_url, cookies, deadline, like_prob, on_step, stop, result,
                        inject_cookies=not using_warm,
                    )
                except Exception as e:  # browsing is cosmetic — never propagate
                    log.warning("feed warm browse error: %s", e)
                finally:
                    # The publish profile's next Chrome is the next row: close this one the way the
                    # publish does (session kept, cookies flushed), not with a bare kill — and kill
                    # it whatever happens on the way. [[tiktok-verify-every-post-session-cookies]]
                    try:
                        await self._keep_session(ws_url, profile)
                        await self._graceful_close(ws_url, proc)
                    except Exception:  # browsing is cosmetic — its close never raises either
                        log.warning("feed warm clean close failed", exc_info=True)
                    finally:
                        await asyncio.to_thread(_kill_tree, proc)
                return result
            if last:
                log.warning("feed warm could not start a browser: %s", last)
        return result

    async def _browse_feed(
        self, ws_url: str, cookies: list[dict], deadline: float, like_prob: float,
        on_step: Callable[[str], Awaitable[None]] | None,
        stop: Callable[[], bool], result: dict, *, inject_cookies: bool,
    ) -> None:
        """Open the For-You feed and run the shared Feed-Activity engine (`_FEED_ACTIVITY_JS`) —
        the SAME human-like watch → random-like → next-video loop as the extension, so a like
        registers via TikTok's own React handler (humanClick, not a bare trusted click). Injects
        the engine, starts it (self-bounded to the remaining delay), then polls its ``state()``
        into ``result`` until it's done, ``stop()``, or ``deadline``. Raises only on a dropped
        DevTools socket (caught by the caller). [[sora-suite-tiktok-feed-activity-reference]]"""
        async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
            conn = _Conn(ws)
            if inject_cookies and cookies:
                await conn.cmd("Storage.setCookies", {"cookies": cookies})
            session = await self._attach_page(conn)
            # Focus emulation is REQUIRED: an unfocused / off-screen / backgrounded tab makes
            # TikTok skip mounting the action rail (♥) and stall the feed. Force focus+visible.
            for method, params in (
                ("Page.enable", {}),
                ("Page.addScriptToEvaluateOnNewDocument", {"source": _STEALTH_JS}),
                ("Emulation.setFocusEmulationEnabled", {"enabled": True}),
            ):
                try:
                    await conn.cmd(method, params, session_id=session)
                except CdpPublishError:
                    pass
            await self._step(on_step, "🌐 เปิดฟีด For You…")
            await conn.cmd("Page.navigate", {"url": TIKTOK_FEED_URL}, session_id=session)
            try:
                await conn.cmd("Page.bringToFront", session_id=session)
                await conn.cmd("Page.setWebLifecycleState", {"state": "active"}, session_id=session)
            except CdpPublishError:
                pass
            await self._await_feed_ready(conn, session, deadline, stop)  # feed hydration is slow
            secs = max(1, int(deadline - time.monotonic()))
            try:
                await self._eval(conn, session, _FEED_ACTIVITY_JS)  # define window.__tbFeed
                await self._eval(
                    conn, session,
                    f"window.__tbFeed && window.__tbFeed.start("
                    f"{{likeProb:{float(like_prob)}, maxSeconds:{secs}}})",
                )
            except CdpPublishError:
                return  # page gone before we could start — best-effort
            # The engine runs async in the page; poll its tally until it finishes or we must stop.
            saw_state = False
            while not stop() and time.monotonic() < deadline:
                await self._sleep_until(deadline, 1.5, stop)
                try:
                    st = await self._eval(
                        conn, session, "window.__tbFeed ? window.__tbFeed.state() : null"
                    )
                except CdpPublishError:
                    break
                if isinstance(st, dict):
                    saw_state = True
                    result["watched"] = st.get("watched", result["watched"])
                    result["liked"] = st.get("liked", result["liked"])
                    if st.get("done"):
                        break
                elif saw_state:
                    break  # engine vanished (e.g. a /live navigation wiped window.__tbFeed) — stop
            try:  # stop the loop + read the final tally
                await self._eval(conn, session, "window.__tbFeed && window.__tbFeed.stop()")
                st = await self._eval(
                    conn, session, "window.__tbFeed ? window.__tbFeed.state() : null"
                )
                if isinstance(st, dict):
                    result["watched"] = st.get("watched", result["watched"])
                    result["liked"] = st.get("liked", result["liked"])
            except CdpPublishError:
                pass

    async def _await_feed_ready(
        self, conn: _Conn, session: str, deadline: float, stop: Callable[[], bool]
    ) -> None:
        """Poll (up to FEED_HYDRATE_MAX_S, bounded by ``deadline``/``stop``) until the feed has a
        <video> or a preview card — the web feed takes ~15-20s to hydrate, so a fixed wait would
        fire the first like/scroll against a blank page."""
        cap = min(time.monotonic() + FEED_HYDRATE_MAX_S, deadline)
        while not stop() and time.monotonic() < cap:
            try:
                if await self._eval(conn, session, _FEED_READY_JS):
                    return
            except CdpPublishError:
                return
            await self._sleep_until(cap, 2.0, stop)

    @staticmethod
    async def _sleep_until(deadline: float, secs: float, stop: Callable[[], bool]) -> None:
        """Sleep ``secs`` seconds but wake early the moment ``stop()`` trips or ``deadline``
        passes — checked each ~1s so a Stop/Skip during the inter-row delay ends the feed-warm
        poll promptly instead of after a full interval."""
        end = min(time.monotonic() + max(0.0, secs), deadline)
        while not stop():
            now = time.monotonic()
            if now >= end:
                return
            await asyncio.sleep(min(1.0, end - now))

    # ---- "ดูบัญชีของฉัน" — open the operator's own TikTok pages ----------------
    async def open_page(
        self,
        cookie_blob: str,
        page: str,
        *,
        persist_profile: Path | None,
        handle: str = "",
        on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> dict:
        """Open one of the operator's OWN TikTok pages — โปรไฟล์ / Posts / Drafts — and LEAVE
        THE WINDOW OPEN for them to browse. Returns ``{"url": …, "handle": …}``.

        Rides the SAME warm per-account profile the publish uses, so what they see is the
        account the app actually posts as — its clips, its drafts — not whatever happens to be
        logged into their everyday browser. Falls back to the shared publish profile + injected
        cookies for a legacy cookie-only account, exactly like :meth:`stage`.

        The window is tracked as THE open window (``_open``), which buys two things: the next
        publish reclaims it instead of leaving Chromes piling up on the profile, and a cosmetic
        feed-warm skips this profile while the operator is looking at it. The converse is also
        true and is the caller's to say out loud: a publish that starts later WILL close this
        window (``stage`` reclaims + sweeps the profile before it launches).

        Raises :class:`CdpPublishError` when the page is unknown, the account has nothing to
        authenticate with, or no debug browser could be started.
        """
        if page not in TIKTOK_PAGES:
            raise CdpPublishError(f"unknown TikTok page: {page!r}")
        cookies = cookie_blob_to_cdp(cookie_blob)
        using_warm = persist_profile is not None and Path(persist_profile).exists()
        # Same rule as stage(): the saved blob is the auth source ONLY when there is no warm
        # signed-in session to ride. A warm profile is never re-injected — that stale snapshot
        # is what logged accounts out. [[tiktok-post-step-logout-cookie-overwrite]]
        if not cookies and not using_warm:
            raise CdpPublishError("the saved TikTok account has no usable cookies")
        profile = (
            Path(persist_profile) if using_warm else self._profiles_root / PUBLISH_PROFILE_NAME
        )
        # The account's LIVE Manager window holds this profile: opening here would close the live.
        if self.live_open(profile):
            raise LiveWindowOpen("the account's LIVE Manager window is open on this profile")
        # One window per profile (Chrome locks a user-data-dir): reclaim the previously-opened
        # one, then reap any orphan a crash left locking this profile.
        await self._reclaim_open_clean()
        await asyncio.to_thread(self._kill_stray_chrome_on_profile, profile)
        last_err: Exception | None = None
        for _ in range(LAUNCH_ATTEMPTS):
            port = _free_port()
            proc = await asyncio.to_thread(self._launch, profile, port)
            try:
                ws_url = await self._browser_ws(port)
            except CdpPublishError as e:
                last_err = e
                await asyncio.to_thread(_kill_tree, proc)  # kill proc, KEEP the warm profile
                continue
            try:
                await self._resume_session(ws_url, profile)
                res = await self._open_page(
                    ws_url, cookies, page, handle, on_step, inject_cookies=not using_warm
                )
            except BaseException:  # failure OR cancel: never leave an undriven window behind
                await asyncio.to_thread(_kill_tree, proc)
                raise
            self._token_seq += 1
            self._open = (proc, profile, ws_url)  # left open on purpose; reclaimed by next stage()
            self._open_token = self._token_seq
            # A draft opened here and posted by hand meets "Continue to post?" too.
            self._watch_left_window(ws_url)
            return res
        raise last_err or CdpPublishError("could not start a debug browser")

    # ---- TikTok LIVE Manager on the account's own signed-in Chrome --------------------------
    def live_open(self, profile: Path | None = None) -> bool:
        """Whether the LIVE Manager window is still up — on ``profile`` when one is given.

        Up means its Chrome is still running AND (on Windows) shows a browser window — or was
        launched under ``LIVE_FIRST_WINDOW_S`` ago and has not shown its first one yet. A Chrome
        that lingers in the background after its last window closed is not a live. A window found
        gone is forgotten here, so a later look costs nothing."""
        live = self._live
        if live is None:
            return False
        if live.proc.poll() is not None:
            self._live = None
            return False
        if os.name == "nt":
            from .chrome_window_icon import _find_windows_for_pid

            if _find_windows_for_pid(live.proc.pid):
                live.seen = True
            elif live.seen or time.monotonic() - live.started > LIVE_FIRST_WINDOW_S:
                self._live = None
                return False
        return profile is None or Path(profile) == live.profile

    async def _wait_live_closed(
        self, profile: Path, on_step: Callable[[str], Awaitable[None]] | None
    ) -> None:
        """Hold a publish until the LIVE Manager window on ``profile`` is closed — saying so in
        the job's log at once, and again every ``LIVE_WAIT_REMIND_S`` while it lasts."""
        said = None
        while self.live_open(profile):
            now = time.monotonic()
            if said is None or now - said >= LIVE_WAIT_REMIND_S:
                said = now
                if on_step is not None:
                    try:
                        await on_step(
                            "บัญชีนี้เปิด LIVE Manager อยู่ — รอปิดหน้าต่าง LIVE Manager ก่อน แล้วจะโพสต์ต่อเอง"
                        )
                    except Exception:  # narration is best-effort, the wait is not
                        log.debug("live-wait step callback failed", exc_info=True)
            await asyncio.sleep(LIVE_WAIT_POLL_S)

    async def open_live_manager(
        self, *, persist_profile: Path | None, devtools: bool = False
    ) -> dict:
        """Open TikTok LIVE Manager in the account's OWN signed-in Chrome — the warm per-account
        profile the publish rides — and leave it to the operator. Returns ``{"url", "reused"}``.

        Nothing is driven and no script goes into the page — the operator picks the camera and
        presses Go LIVE themselves. With ``devtools`` (ตอบคอมเมนต์อัตโนมัติ or ใส่สินค้าเข้า LIVE
        Manager อัตโนมัติ is on) it also gets a DevTools port on 127.0.0.1, through which the chat is
        READ (live_comment_reader: an isolated world, nothing clicked) and เตรียมไลฟ์'s products go
        into its Product list (live_manager_products: the page's own signed API, in its main world).
        No ``--remote-allow-origins``, so no web page can use the
        port — but any program on this computer could, on the signed-in seller session, for as
        long as the window lives: so without ``devtools`` there is none. Only a warm profile will
        do: the saved cookie snapshot is never injected for this (that is what logged accounts
        out). Already open on this profile: brought to the front, never a second one — as it was
        opened. Opening it closes this class's other window (``_open``, a "ดูบัญชีของฉัน" or a
        left-open review) — one Chrome per profile.

        Raises :class:`CdpPublishError` when the account has no warm profile or Chrome would not
        start.
        """
        if persist_profile is None or not Path(persist_profile).exists():
            raise CdpPublishError("the account has no saved signed-in session on this computer")
        profile = Path(persist_profile)
        if self.live_open(profile):
            await asyncio.to_thread(_bring_to_front, self._live.proc.pid)
            return {"url": LIVE_MANAGER_URL, "reused": True}
        # Up on ANOTHER profile (another account) is left alone; only one is tracked — this one.
        await self._reclaim_open_clean()
        await asyncio.to_thread(self._kill_stray_chrome_on_profile, profile)
        port = _free_port() if devtools else 0
        proc = await asyncio.to_thread(self._launch_live, profile, port)
        if proc.poll() is not None:
            raise CdpPublishError("Chrome closed as soon as it started")
        self._live = _LiveWindow(proc, profile, port)
        return {"url": LIVE_MANAGER_URL, "reused": False}

    def live_window(self) -> tuple[int, int] | None:
        """The open LIVE Manager window's identity — (its Chrome's pid, its DevTools port) — or
        None when none is up (:meth:`live_open`). A window closed and opened again is another."""
        if not self.live_open():
            return None
        return (self._live.pid, self._live.port)

    async def live_devtools(self, window: tuple[int, int]) -> str | None:
        """The browser DevTools websocket of the LIVE Manager window ``window`` names — None when
        that window is no longer the open one, has no port, or the address it gives is not its own
        port on 127.0.0.1 (another program squatting the port is not read from). Raises
        :class:`CdpPublishError` when its Chrome never answers on the port — a visible window may
        take LAUNCH_TIMEOUT_VISIBLE_S to (cdp_login)."""
        port = window[1]
        if self.live_window() != window or not port:
            return None
        url = await self._browser_ws(port, timeout_s=LAUNCH_TIMEOUT_VISIBLE_S)
        parsed = urlparse(url)
        if parsed.scheme != "ws" or parsed.hostname != "127.0.0.1" or parsed.port != port:
            log.warning("LIVE Manager's DevTools gave an address not its own — not read from")
            return None
        return url

    async def in_own_live_manager(
        self, *, persist_profile: Path | None, expression: str, timeout_s: float,
        ready: str | None = None,
    ) -> Any:
        """Evaluate ``expression`` (see :func:`evaluate_in_live_manager`) in LIVE Manager on the
        account's own warm profile, in a Chrome of our own: OFF-SCREEN, with a DevTools port on
        127.0.0.1 only while it works, closed the moment the value is back — session kept and
        cookies flushed first, the way :meth:`warm_feed` closes (a kept session left stale would be
        put back over fresher cookies by the next post). For the showcase add (tiktok_showcase_add).

        The CALLER holds the hub's publish lock, so no post starts on the profile meanwhile.
        Raises :class:`LiveWindowOpen` while the account's LIVE Manager window is up (its own
        window is then the way in — :meth:`live_window`), :class:`ProfileBusy` while a feed-warm
        runs or a window of ours holds the profile, and :class:`CdpPublishError` when there is no
        warm profile, Chrome would not start or no LIVE Manager page came up."""
        if persist_profile is None or not Path(persist_profile).exists():
            raise CdpPublishError("the account has no saved signed-in session on this computer")
        profile = Path(persist_profile)
        if self.live_open(profile):
            raise LiveWindowOpen("the account's LIVE Manager window is open")
        if self._warm_lock.locked() or (
            self._open is not None and Path(self._open[1]) == profile
        ):
            raise ProfileBusy("another window of this account is open")
        async with self._warm_lock:  # a feed-warm launching now would reap this Chrome
            port = _free_port()
            launch = asyncio.ensure_future(
                asyncio.to_thread(self._launch_live, profile, port, offscreen=True)
            )
            try:
                proc = await asyncio.shield(launch)
            except asyncio.CancelledError:
                # Cancelled mid-launch (the app closing): the thread still starts this Chrome, and
                # an off-screen one left running would hold the profile with nothing to close.
                launch.add_done_callback(_kill_launched)
                raise
            ws_url = ""
            try:
                if proc.poll() is not None:
                    raise CdpPublishError("Chrome closed as soon as it started")
                ws_url = await self._browser_ws(port)
                await self._resume_session(ws_url, profile)
                return await evaluate_in_live_manager(
                    ws_url, expression, timeout_s=timeout_s, tab_wait_s=LIVE_TAB_WAIT_S,
                    ready=ready,
                )
            finally:
                try:
                    if ws_url:
                        await self._keep_session(ws_url, profile)
                        await self._graceful_close(ws_url, proc)
                finally:
                    await asyncio.to_thread(_kill_tree, proc)

    def _launch_live(self, profile: Path, port: int, *, offscreen: bool = False) -> subprocess.Popen:
        mark_exited_cleanly(profile)  # its last Chrome was killed (chrome_clean_exit)
        args = [
            self._chrome,
            f"--user-data-dir={profile}",
            # The comment reader's way in when ตอบคอมเมนต์อัตโนมัติ is on (see open_live_manager):
            # bound to 127.0.0.1, and without --remote-allow-origins no page in any browser may
            # open it.
            *([f"--remote-debugging-port={port}"] if port else []),
            "--no-first-run",
            "--no-default-browser-check",
            # A live streams from this window while the operator works elsewhere: an occluded or
            # background window must not be throttled (the same three flags the publish uses).
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            # The profile's last Chrome was force-killed (the publish path): no restore bubble, no
            # restored tabs on top of LIVE Manager. [[tiktok-publish-blank-tab-accumulation]]
            "--hide-crash-restore-bubble",
            "--disable-session-crashed-bubble",
            "--window-size=1280,900",
            # in_own_live_manager's short Chrome: nothing in it for the operator to see or press.
            *(["--window-position=-32000,-32000"] if offscreen else []),
            LIVE_MANAGER_URL,
        ]
        log.info(
            "launching LIVE Manager Chrome%s: %s", " (off-screen)" if offscreen else "", profile.name
        )
        proc = popen_chrome(
            args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **_spawn_kwargs()
        )
        _brand_chrome_window(proc.pid)
        return proc

    async def _open_page(
        self,
        ws_url: str,
        cookies: list[dict],
        page: str,
        handle: str,
        on_step: Callable[[str], Awaitable[None]] | None,
        *,
        inject_cookies: bool,
    ) -> dict:
        """Drive the just-launched Chrome to the requested page and hand the window over."""
        async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
            conn = _Conn(ws)
            if inject_cookies and cookies:
                await conn.cmd("Storage.setCookies", {"cookies": cookies})
            # _attach_page also reaps the sibling tabs Chrome restores after the publish path's
            # unclean kill, so the operator gets ONE tab, not a pile of blanks.
            # [[tiktok-publish-blank-tab-accumulation]]
            session = await self._attach_page(conn)
            infos = (await conn.cmd("Target.getTargets")).get("targetInfos", [])
            target_id = next((t.get("targetId") for t in infos if t.get("type") == "page"), "")
            # The same navigator.webdriver hiding the publish uses — this is the account's real
            # session, so it must not look automated just because the app opened the tab.
            try:
                await conn.cmd("Page.enable", session_id=session)
                await conn.cmd(
                    "Page.addScriptToEvaluateOnNewDocument",
                    {"source": _STEALTH_JS},
                    session_id=session,
                )
            except CdpPublishError:
                pass
            # On screen and in front FIRST: this window IS the point of the click, and the
            # profile path below can spend a few seconds reading the @handle.
            if target_id:
                await self._reveal_window(conn, session, target_id)
            if page == "profile":
                # The row's label IS the @handle captured at login in the normal case — take it
                # and go straight there (one navigation, no wait). But it is editable by hand, so
                # a label that ISN'T a handle ("บัญชีหลัก", or the generic fallback the capture
                # falls back to) means we must ASK the live page rather than guess a /@… that
                # would 404 at the operator. [[tiktok-account-shows-generic-label]]
                handle = tiktok_handle(handle) or await self._live_handle(conn, session, on_step)
            url = tiktok_page_url(page, handle)
            await self._step(on_step, f"🌐 เปิด {url}")
            await conn.cmd("Page.navigate", {"url": url}, session_id=session)
            try:
                await conn.cmd("Page.bringToFront", session_id=session)
            except CdpPublishError:
                pass
            return {"url": url, "handle": handle}

    async def _live_handle(
        self,
        conn: _Conn,
        session: str,
        on_step: Callable[[str], Awaitable[None]] | None,
    ) -> str:
        """Read the signed-in account's @handle off the LIVE page. ``""`` when it can't be told.

        The fallback for an account row whose label is no longer a handle. Loads tiktok.com and
        reads the handle out of TikTok's own SSR app-context with the SAME probe the login
        capture uses — structural, not DOM-text, so it works whatever language the account's UI
        is in. Best-effort and bounded by HANDLE_READ_TIMEOUT_S: a miss just means the caller
        lands on tiktok.com signed in instead of on the profile.
        [[tiktok-account-shows-generic-label]]
        """
        await self._step(on_step, "🔎 อ่านชื่อบัญชี (@handle) จากหน้า TikTok…")
        try:
            await conn.cmd("Page.navigate", {"url": f"{TIKTOK_ORIGIN}/"}, session_id=session)
        except CdpPublishError:
            return ""
        deadline = time.monotonic() + HANDLE_READ_TIMEOUT_S
        while time.monotonic() < deadline:
            await asyncio.sleep(POLL_S)
            try:
                live = tiktok_handle(str(await self._eval(conn, session, _TIKTOK_ACCOUNT_JS) or ""))
            except CdpPublishError:
                live = ""  # page still navigating — keep polling until the deadline
            if live:
                return live
        return ""

    # ---- product-image scrape (off-screen headed render of the PDP) -----------
    async def product_images(
        self,
        cookie_blob: str,
        product_id: str,
        extract: Callable[[str], list[str]],
        notify=None,
    ) -> list[str]:
        """Render a product's PDP in a HEADED Chrome moved off-screen (saved-account
        cookies injected so it loads as a logged-in user) and return the gallery image
        URLs that ``extract(rendered_html)`` finds. Uses a PERSISTENT profile that warms
        up across calls so TikTok rarely challenges it; if a captcha does appear the
        window is brought on-screen for the operator to solve (``notify`` is awaited
        once when that happens). Best-effort: returns ``[]`` on any failure / unsolved
        captcha. The one thing it raises is :class:`PdpRefusedError`, when TikTok refuses the
        page itself. Serialised by ``_scrape_lock`` (shared profile)."""
        pid = str(product_id or "").strip()
        if not pid:
            return []
        cookies = cookie_blob_to_cdp(cookie_blob)
        async with self._scrape_lock:
            profile = self._profiles_root / "scrape-profile"  # persistent → warms up
            last_err: Exception | None = None
            for _ in range(LAUNCH_ATTEMPTS):
                port = _free_port()
                proc = await asyncio.to_thread(self._launch_scrape, profile, port)
                try:
                    ws_url = await self._browser_ws(port)
                    return await self._scrape_pdp(ws_url, cookies, pid, extract, notify)
                except CdpPublishError as e:
                    last_err = e
                    continue
                finally:
                    # kill the process but KEEP the profile dir (its warmth = fewer captchas)
                    await asyncio.to_thread(_kill_tree, proc)
            if last_err:
                log.warning("PDP scrape could not start a browser: %s", last_err)
        return []

    def _launch_scrape(self, profile: Path, port: int) -> subprocess.Popen:
        # HEADED (not --headless: TikTok strips headless to a 2-image preview) but moved
        # far off-screen so the operator never sees it. A real viewport still lets the
        # gallery's lazy images load.
        profile.mkdir(parents=True, exist_ok=True)
        # Killed after every scrape, and brought on-screen when TikTok asks for a captcha.
        mark_exited_cleanly(profile)
        args = [
            self._chrome,
            f"--user-data-dir={profile}",
            f"--remote-debugging-port={port}",
            "--remote-allow-origins=*",
            "--no-first-run",
            "--no-default-browser-check",
            HIDE_CRASH_RESTORE_BUBBLE,
            "--window-position=-32000,-32000",  # off-screen — invisible to the operator
            "--window-size=1280,1400",
            "about:blank",  # set cookies BEFORE navigating to the product page
        ]
        log.info("launching off-screen scrape Chrome on port %d: %s", port, profile.name)
        # Clear the inherited PyInstaller _MEIPASS DLL dir for the spawn so this Chrome can't
        # fail with SxS [WinError 14001] (see launcher.spawn_clean_dll_dir); LaunchServices on macOS.
        return popen_chrome(
            args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **_spawn_kwargs()
        )

    async def _scrape_pdp(
        self,
        ws_url: str,
        cookies: list[dict],
        pid: str,
        extract: Callable[[str], list[str]],
        notify=None,
    ) -> list[str]:
        try:
            async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
                conn = _Conn(ws)
                if cookies:
                    await conn.cmd("Storage.setCookies", {"cookies": cookies})
                session, target_id = await self._attach_page_target(conn)
                revealed = False  # has the window been brought on-screen for a captcha?
                for tmpl in PDP_SCRAPE_URLS:
                    await conn.cmd(
                        "Page.navigate", {"url": tmpl.format(pid=pid)}, session_id=session
                    )
                    deadline = time.monotonic() + PDP_RENDER_TIMEOUT_S
                    reveal_at = time.monotonic() + PDP_CAPTCHA_REVEAL_S
                    best: list[str] = []
                    stable = 0  # consecutive polls where the gallery count held steady
                    hydrated_ever = False  # did the FULL PDP ever load (vs. a captcha/preview)?
                    while time.monotonic() < deadline:
                        await asyncio.sleep(PDP_POLL_S)
                        try:
                            # scroll (nudges lazy images) + read the live DOM in one call
                            ev = await conn.cmd(
                                "Runtime.evaluate",
                                {
                                    "expression": (
                                        "window.scrollBy(0,900);"
                                        "document.contentType+'\\n'+"
                                        "document.documentElement.outerHTML"
                                    ),
                                    "returnByValue": True,
                                },
                                session_id=session,
                            )
                        except CdpPublishError:
                            break  # mid-navigation / page gone — move to the next URL
                        read = (ev.get("result", {}) or {}).get("value") or ""
                        content_type, _, html = read.partition("\n")
                        if "json" in content_type:
                            said = _PDP_JSON_MESSAGE_RE.search(html)
                            raise PdpRefusedError(said.group(1) if said else PDP_NO_REASON)
                        hydrated = len(html) >= PDP_HYDRATED_LEN
                        hydrated_ever = hydrated_ever or hydrated
                        images = extract(html)
                        # `best` only grows (a redirect briefly empties the DOM — don't
                        # lose the max). Return early ONLY once the page is fully hydrated
                        # AND the count has settled, so the 2-image preview never wins
                        # over the full gallery that loads after the redirect.
                        if len(images) > len(best):
                            best, stable = images, 0
                        elif hydrated and best:
                            stable += 1
                            if stable >= 2:
                                return best
                        # Still on the preview past the reveal delay → almost certainly a
                        # captcha. Bring the window on-screen so the operator can solve the
                        # slider, tell them via `notify`, and extend the wait for them.
                        if not hydrated and not revealed and time.monotonic() >= reveal_at:
                            revealed = True
                            await self._reveal_window(conn, session, target_id)
                            if notify:
                                await notify()
                            deadline = time.monotonic() + PDP_SOLVE_TIMEOUT_S
                    # Only trust the result if the FULL page hydrated. A captcha / anti-bot
                    # wall leaves the DOM at the ~11KB preview, whose handful of preloaded
                    # images are often banners/scenery — returning those would show wrong
                    # photos, so treat a non-hydrated page as "no gallery" (caller falls
                    # back to the known cover).
                    if hydrated_ever and best:
                        return best
                    if revealed:
                        break  # one captcha per scrape — don't pop a second URL's challenge
                return []
        except (OSError, websockets.WebSocketException) as e:
            raise CdpPublishError(f"DevTools connection failed: {e}") from e

    async def _attach_page_target(self, conn: _Conn) -> tuple[str, str]:
        """Attach to the page target — returns (sessionId, targetId). The targetId lets
        us find the OS window so a captcha can be brought on-screen."""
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
                    return sid, page["targetId"]
            await asyncio.sleep(0.3)
        raise CdpPublishError("no page target to drive")

    async def _reveal_window(self, conn: _Conn, session: str, target_id: str) -> None:
        """Bring the off-screen scrape window on-screen + to the front so the operator
        can solve a captcha. Best-effort — a failure leaves it hidden but doesn't break
        the scrape."""
        try:
            win = await conn.cmd("Browser.getWindowForTarget", {"targetId": target_id})
            wid = win.get("windowId")
            if wid:
                await conn.cmd(
                    "Browser.setWindowBounds",
                    {
                        "windowId": wid,
                        "bounds": {
                            "left": 140, "top": 90, "width": 1180, "height": 940,
                            "windowState": "normal",
                        },
                    },
                )
            await conn.cmd("Page.bringToFront", session_id=session)
        except CdpPublishError:
            pass

    async def _browser_ws(self, port: int, *, timeout_s: float = LAUNCH_TIMEOUT_S) -> str:
        url = f"http://127.0.0.1:{port}/json/version"
        deadline = time.monotonic() + timeout_s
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
        raise CdpPublishError("Chrome did not expose a debugging endpoint")

    async def _harvest_tiktok_cookies(self, conn: _Conn) -> str:
        """Read the CURRENT tiktok.com cookies from the live (warm) profile and return them as
        a saved-blob JSON string, so the caller can refresh the account's stored cookie. This
        keeps the saved snapshot in sync with TikTok's rotated session — the next publish then
        rides a fresh session instead of over-writing it with a stale blob.
        [[tiktok-post-step-logout-cookie-overwrite]]

        Returns "" (no-op) when no signed-in tiktok.com session is present, so a logged-out jar
        never clobbers a usable saved cookie. Best-effort: any failure returns "" and never
        disturbs the publish."""
        try:
            res = await conn.cmd("Storage.getCookies")
            raw = (res or {}).get("cookies", []) or []
            wanted = [c for c in raw if cookie_wanted(c, ("tiktok.com",))]
            # Mirror cdp_login's signed-in gate: only persist when a real sessionid is present.
            signed_in = any(
                "sessionid" in (c.get("name") or "") and c.get("value") for c in wanted
            )
            if not signed_in:
                return ""
            return json.dumps([cdp_cookie_to_blob(c) for c in wanted])
        except (CdpPublishError, OSError, websockets.WebSocketException, ValueError, TypeError):
            return ""

    async def _stage(
        self,
        ws_url: str,
        cookies: list[dict],
        media_path: Path,
        caption: str,
        product_id: str = "",
        finalize: str = FINALIZE_NONE,
        *,
        schedule_at: str = "",
        product_title: str = "",
        product_cta: str = "",
        ai_label: bool = False,
        disclose: bool = False,
        your_brand: bool = False,
        branded_content: bool = False,
        on_step: Callable[[str], Awaitable[None]] | None = None,
        inject_cookies: bool = True,
        harvest_cookies: bool = False,
    ) -> dict:
        # Flips True the instant TikTok INGESTS the clip (the post editor renders). Past
        # that point the clip IS on TikTok, so a later connection drop must degrade to
        # STAGED — never a propagated failure (see the connection-error handler below).
        upload_accepted = False
        # The fresh tiktok.com cookies harvested off a warm profile (when harvest_cookies),
        # returned to the caller so it can refresh the saved snapshot. Captured the moment the
        # upload is accepted (session proven authenticated), so it survives a later socket drop.
        refreshed_cookie = ""
        try:
            async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
                conn = _Conn(ws)
                # Inject the saved cookies ONLY on the cookie-only fallback. On a warm persist
                # profile the live signed-in session is the source of truth — overwriting it with
                # the stale snapshot is what logged accounts out. [[tiktok-post-step-logout-cookie-overwrite]]
                if inject_cookies and cookies:
                    await conn.cmd("Storage.setCookies", {"cookies": cookies})
                session = await self._attach_page(conn)
                # TikTok's own traffic is what decides a post, so listen from the very first load
                # (the account's handle comes from a call the upload page makes as it opens).
                watch = PostWatch()
                conn.watch_events(watch.on_event)
                await self._listen_to_network(conn, session)
                # Hide navigator.webdriver BEFORE the page loads (TikTok stalls uploads
                # of sessions it flags as automated). Best-effort — Page domain may be
                # unavailable in odd states, so never let it abort the stage.
                try:
                    await conn.cmd("Page.enable", session_id=session)
                    # Stealth + the GROUND-TRUTH network probe (_NET_PROBE_JS) go in together, in
                    # the pre-load slot, so the probe wraps XHR/fetch before TikTok can capture
                    # references to the originals. The probe is what lets the waits below ask the
                    # browser "are you still fetching?" instead of guessing from spinner markup.
                    await conn.cmd(
                        "Page.addScriptToEvaluateOnNewDocument",
                        {"source": _STEALTH_JS + "\n" + _NET_PROBE_JS},
                        session_id=session,
                    )
                except CdpPublishError:
                    pass
                # Pin the Studio UI to English (default) BEFORE the first load so the post editor,
                # product panel, and privacy/schedule steps render in a stable language. [[tiktok-thai-ui-selectors]]
                await self._force_ui_language(conn, session)
                await self._step(on_step, "🌐 เปิดหน้าอัปโหลด TikTok Studio…")
                await conn.cmd("Page.navigate", {"url": TIKTOK_UPLOAD_URL}, session_id=session)
                # Activate the tab so its renderer runs as foreground — together with the
                # no-throttle launch flags this stops TikTok's uploader from stalling when the
                # publish window opens behind the app window. Best-effort.
                try:
                    await conn.cmd("Page.bringToFront", session_id=session)
                except CdpPublishError:
                    pass
                # Wipe any leftover client-side "unsaved draft" (IndexedDB on the upload
                # origin), then reload, so TikTok's "A video you were editing wasn't saved —
                # Continue editing? / Discard this post?" recovery never mounts to block the
                # dropzone. We clear the draft store DIRECTLY instead of clicking the Discard
                # button (which TikTok kept re-popping a confirm modal for). Login cookies +
                # localStorage are preserved.
                await self._clear_draft_storage(conn, session)
                # RECOVERY: a warm persist profile whose TikTok session is dead bounces the
                # upload page to /login (the "เพิ่ง add บัญชี แล้วโพสต์ให้ login ใหม่" case — the
                # add harvested a VALID cookie blob but Chrome was killed before it flushed the
                # sessionid to disk, so the warm profile opens logged-out; it also covers a
                # naturally-expired warm session). Inject the saved blob and reload — see
                # _recover_session_if_logged_out. [[tiktok-post-step-logout-cookie-overwrite]]
                if await self._recover_session_if_logged_out(
                    conn, session, cookies, inject_cookies=inject_cookies
                ):
                    # (The cookies are re-harvested post-upload below — when harvest_cookies is on
                    # and the session is proven live — so no extra harvest is needed here.)
                    await self._step(
                        on_step, "🔑 เซสชันโปรไฟล์หมดอายุ — กู้ด้วยคุกกี้บัญชีที่บันทึกไว้แล้ว"
                    )
                node = await self._wait_file_input(conn, session, on_step)
                if not node:
                    # Distinguish a dead session (stuck on /login) from the "Something went wrong"
                    # uploader screen from a generic miss, so the operator gets an actionable
                    # message instead of a vague one.
                    if await self._is_on_login_page(conn, session):
                        raise CdpPublishError(
                            "บัญชี TikTok นี้หลุดล็อกอิน (ขึ้นหน้า login) — กด Refresh ที่บัญชี "
                            "หรือลบแล้วเพิ่มบัญชีใหม่ แล้วลองโพสต์อีกครั้ง"
                        )
                    if (await self._upload_error(conn, session)).get("error"):
                        raise CdpPublishError(
                            "TikTok ขึ้น ‘Something went wrong’ ที่หน้าอัปโหลด — กด Retry/รีโหลดหลายครั้งแล้ว"
                            "ยังไม่หาย มักเป็นการจำกัดชั่วคราว/เซิร์ฟเวอร์ TikTok มีปัญหา: พักสักครู่แล้วลองใหม่ "
                            "(ถ้าโพสต์ถี่ ให้ลดจำนวนพร้อมกันลง) หรือโพสต์เองในหน้าต่างที่เปิดค้างไว้"
                        )
                    raise CdpPublishError("TikTok upload page / file input not found")
                # Attach the clip and wait for TikTok to INGEST it (the post editor renders).
                # If TikTok throws its generic "Something went wrong / Retry" boundary AFTER the
                # clip is attached — a transient client/server blip that the older code never
                # inspected here, so it just polled the caption selector for the full timeout and
                # reported a bare stall — _stage_ingest recovers it in place (Retry, then reload)
                # and RE-ATTACHES the clip (a bare reload drops the selected file), bounded.
                # [[tiktok-something-went-wrong-upload-retry]]
                if not await self._stage_ingest(conn, session, node, media_path, on_step):
                    # If TikTok is showing its rate-limit toast, the ingest didn't stall on its
                    # own — it was THROTTLED. Raise so the hub STOPS (a throttle re-uploaded on
                    # the generic-stall path just extends the block).
                    await self._check_throttled(conn, session)
                    # …and an edge block looks identical to a stall from in here.
                    await self._check_edge_blocked(conn, session)
                    await self._step(on_step, "⚠️ TikTok ค้างที่การอัปโหลด (ยังไม่ขึ้นหน้าโพสต์)")
                    # `stalled` flags a GENUINE upload failure (the editor never rendered →
                    # the clip was never ingested). The caller maps it to publish FAILED, not
                    # STAGED — a stalled upload is not "uploaded, just press Post".
                    return {
                        "ok": True,
                        "posted": False,
                        "stalled": True,
                        "note": "TikTok ค้างที่การอัปโหลดคลิป (ยังไม่ขึ้นหน้าโพสต์) — เช็คเน็ต/บัญชี แล้วลองใหม่",
                    }
                # The clip is now INGESTED (the post editor rendered): the upload itself
                # SUCCEEDED. Everything below (caption / product / Post) is best-effort.
                upload_accepted = True
                # Session is proven authenticated now → grab TikTok's rotated cookies so the
                # caller can refresh the saved snapshot (keeps the next publish from over-writing
                # a fresh session with a stale blob). Done here, before the best-effort steps, so
                # a later socket drop still returns the fresh cookie. Best-effort; never fatal.
                if harvest_cookies:
                    refreshed_cookie = await self._harvest_tiktok_cookies(conn)
                await self._step(on_step, "✅ ขึ้นหน้าโพสต์แล้ว — ใส่รายละเอียดระหว่างคลิปอัปโหลด")
                # EVERY pre-Post step below is now RETRIED until it verifies (see
                # PRODUCT_TAG_ATTEMPTS / DISCLOSURE_ATTEMPTS / CAPTION_ATTEMPTS). They're gates:
                # a single flaky pass on any of them skips Post and lands the row STAGED/✕, and
                # nothing is published yet, so a retry is free and can't double-post.
                caption_ok = True
                if caption:
                    await self._step(on_step, "📝 กำลังใส่แคปชั่น…")
                    await self._step_delay()
                    # Body → one bulk insert; trailing hashtags → typed incrementally so they
                    # post as CLICKABLE links (a bulk insert leaves them plain, non-clickable
                    # text). [[tiktok-hashtags-not-clickable-bulk-insert-no-draftjs-entity]]
                    caption_ok = await self._insert_caption_verified(
                        conn, session, caption, on_step
                    )
                # Pin the Shop product (retried; a final failure is a non-fatal skip so a real
                # selector drift never costs the prepared upload).
                product_ok, product_note = True, ""
                if product_id:
                    await self._step(on_step, "🛒 กำลังค้นหา & ปักสินค้า…")
                    await self._step_delay()
                    product_ok, product_note = await self._tag_product_verified(
                        conn, session, product_id, product_title, product_cta, on_step
                    )
                    await self._step(
                        on_step,
                        "✅ ปักสินค้าแล้ว" if product_ok else "⚠️ ปักสินค้าไม่สำเร็จ — ข้ามไปก่อน",
                    )
                # "Setting TikTok" toggles: AI-generated label + content disclosure. Must
                # run BEFORE Post. Retried; a final miss is flagged in the note and blocks Post.
                ai_ok, disclose_ok = True, True
                if ai_label or disclose:
                    await self._step(on_step, "⚙️ กำลังตั้งค่า AI-generated / disclosure…")
                    await self._step_delay()
                    ai_ok, disclose_ok = await self._set_disclosure_verified(
                        conn,
                        session,
                        ai_label=ai_label,
                        disclose=disclose,
                        your_brand=your_brand,
                        branded_content=branded_content,
                        on_step=on_step,
                    )
                # FINALIZE (opt-in): post / post-private / Save draft / Schedule once the
                # clip is ready. Best-effort — a miss leaves the window open to finish by
                # hand. SEQUENCING RULE: a requested product that DIDN'T tag blocks any
                # action that PUBLISHES (post/private/schedule) — publishing without it
                # skips a step the operator wanted and leaves the product panel mid-flow.
                # A DRAFT is exempt: it's reviewable before it ever posts, so save it anyway.
                outcome = _Finalized()
                post_skipped = False
                # A requested-but-unverified disclosure / AI-label must ALSO block publishing (like a
                # failed product tag): auto-posting a PUBLIC Shop clip without the AI-generated label
                # or content disclosure the operator toggled is a compliance miss, not a "best-effort
                # skip". ai_ok / disclose_ok are the read-back of the switch state (False = requested
                # but didn't verify ON). Draft stays exempt — it's reviewable before it ever posts.
                disclosure_failed = (ai_label and not ai_ok) or (disclose and not disclose_ok)
                if finalize in _FINALIZE_PUBLISHES and product_id and not product_ok:
                    post_skipped = True
                    await self._step(on_step, "⏭️ ข้ามการโพสต์ — ปักสินค้าไม่สำเร็จ (ทำเองในหน้าต่าง)")
                elif finalize in _FINALIZE_PUBLISHES and disclosure_failed:
                    post_skipped = True
                    await self._step(
                        on_step,
                        "⏭️ ข้ามการโพสต์ — ตั้ง AI-generated / Disclose ไม่สำเร็จ (ตั้งเองในหน้าต่าง)",
                    )
                elif finalize:
                    outcome = await self._finalize(
                        conn,
                        session,
                        finalize,
                        schedule_at,
                        on_step,
                        watch,
                        caption=caption,
                        upload=self._upload_ref(media_path),
                    )
                clip_url = await self._clip_url(conn, session, watch, outcome.item_id)
                note = _stage_note(
                    caption_ok=caption_ok,
                    product_id=product_id,
                    product_ok=product_ok,
                    product_note=product_note,
                    finalize=finalize,
                    posted=outcome.posted,
                    drafted=outcome.drafted,
                    scheduled=outcome.scheduled,
                    post_note=outcome.note,
                    post_skipped=post_skipped,
                    ai_requested=ai_label,
                    ai_ok=ai_ok,
                    disclose_requested=disclose,
                    disclose_ok=disclose_ok,
                    post_confirmed=outcome.confirmed,
                    verdict_note=outcome.verdict.note,
                    warnings=outcome.warnings,
                )
                return {
                    "ok": True,
                    "posted": outcome.posted,
                    "drafted": outcome.drafted,
                    "scheduled": outcome.scheduled,
                    "post_confirmed": outcome.confirmed,
                    "post_url": clip_url if outcome.posted else "",
                    "post_url_source": "network" if outcome.posted and clip_url else "none",
                    "schedule_url": clip_url if outcome.scheduled else "",
                    "post_public": finalize != FINALIZE_PRIVATE,
                    "post_item_id": outcome.item_id,
                    "post_state": outcome.verdict.state,
                    "stalled": outcome.stalled,
                    "refused": outcome.refused,
                    "publish_failed": outcome.publish_failed,
                    "post_maybe_committed": outcome.maybe_committed,
                    "keep_window": outcome.keep_window,
                    "evidence": outcome.evidence,
                    "note": note,
                    "cookie": refreshed_cookie,
                }
        except (OSError, websockets.WebSocketException) as e:
            if upload_accepted:
                # The clip was ALREADY ingested by TikTok before the socket dropped — the
                # upload SUCCEEDED. A post-upload best-effort step (caption / product / the
                # Post click + its confirmation poll) hit the drop. Reporting the upload as
                # FAILED would be wrong AND — because Post may have already fired server-side
                # — would let an auto re-upload double-post. Degrade to STAGED instead: the
                # clip is up, the window stays open for the operator to verify & Post.
                return {
                    "ok": True,
                    "posted": False,
                    # Post MAY already have committed server-side before the drop → flag it so the hub
                    # HOLDS the auto "โพสต์ใหม่" re-upload (double-post guard) instead of treating this
                    # like an ordinary STAGED that's freely re-postable.
                    "post_maybe_committed": True,
                    "note": (
                        f"อัปโหลดคลิปสำเร็จแล้ว แต่ขั้นตอนหลังอัปโหลดสะดุด ({e}) — อาจโพสต์ไปแล้ว "
                        "เปิดหน้าต่างค้างไว้ ตรวจในหน้า Posts ก่อนโพสต์ซ้ำ (กันโพสต์ซ้ำ)"
                    ),
                    "cookie": refreshed_cookie,
                }
            raise CdpPublishError(f"DevTools connection failed: {e}") from e

    @staticmethod
    async def _step(cb: Callable[[str], Awaitable[None]] | None, message: str) -> None:
        """Fire a progress message to the optional ``on_step`` callback. Best-effort:
        a missing callback is a no-op, and a raising/slow one is swallowed so live
        narration can never disturb the actual staging."""
        if cb is None:
            return
        try:
            await cb(message)
        except Exception:  # narration must never break the publish flow
            pass

    @staticmethod
    async def _step_delay() -> None:
        """Pause a random 4–7.5s before a TikTok post-flow step so the automation paces
        like a human (TikTok throttles back-to-back actions). Bounded by
        POST_STEP_DELAY_MIN_S / POST_STEP_DELAY_MAX_S."""
        await asyncio.sleep(random.uniform(POST_STEP_DELAY_MIN_S, POST_STEP_DELAY_MAX_S))

    async def _eval(self, conn: _Conn, session: str, expression: str, *, await_promise: bool = False):
        """Run ``expression`` and return its JS value (returnByValue). ``await_promise``
        resolves an async IIFE's promise before returning. None on a missing value."""
        ev = await conn.cmd(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": await_promise},
            session_id=session,
        )
        return (ev.get("result", {}) or {}).get("value")

    # The Add-product modal's search box, addressed by the UNIQUE marker that
    # _PRODUCT_OPEN_JS stamps on the structurally-resolved box. A marker (NOT a placeholder
    # selector) is required: the Thai placeholder 'ค้นหาสินค้า' makes a broad 'ค้นหา'(search)
    # selector also match stray PAGE search inputs, and document.querySelector returns the
    # FIRST DOM match — which wasn't the modal box. Used ALONE (never OR'd with the broad
    # selector: querySelector('marker, placeholder') still returns first-in-DOM, so a stray
    # input ahead of the modal box would win again). The marker exists by the time these
    # helpers run — _product_open_js sets it before _type_search is called.
    _SEARCH_SEL = 'input[data-tb-search="1"]'

    async def _tag_product(
        self, conn: _Conn, session: str, product_id: str, product_title: str = "",
        product_cta: str = "", on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> tuple[bool, str]:
        """Pin ``product_id`` to the open upload, reliably: open the Add-product modal,
        type the id into the search box (VERIFYING it actually landed — TikTok's React
        search dropped every synthetic value-set), then select the row whose id matches.
        If the id-search surfaces no row and a ``product_title`` is known, retry the
        search by NAME (still selecting STRICTLY by id, never the wrong product). The
        "Product name" step is filled with ``product_cta`` (the AI call-to-action), or
        the product title when there's no CTA (mirrors the reference's ``cta || name``).
        Returns (ok, note); never raises."""
        pid = str(product_id)
        # AI CTA wins; product name is the fallback. Strip emoji / special chars from BOTH
        # (operator rule) so the "Product name" typed on the video is clean regardless of what
        # the AI wrote or what the vendor titled the product. [[tiktok-no-emoji-special-chars]]
        # Strip EACH candidate BEFORE the `or` (not strip(cta or title)): an all-emoji CTA is
        # truthy, so the old form selected it, stripped it to '', and LOST the title fallback →
        # ชื่อสินค้า left blank. Stripping first lets an emoji-only CTA fall through to the title.
        cta = strip_special_chars(product_cta) or strip_special_chars(product_title)
        # Search ONLY by the product ID (a number — language-independent), row chosen strictly
        # by id. Dropped the title fallback: a 200-char product NAME was junk as a query and
        # only ever overwrote the box with the wrong text (the operator caught this).
        queries = [pid] if pid else []
        try:
            r1 = await self._eval(conn, session, _product_open_js(), await_promise=True)
            # A modal over the editor (LIVE 2026-07-30: "Discard this post?") makes every later
            # lookup resolve against THAT dialog. Clear it with its SAFE option — never Discard,
            # the clip is already uploaded — and open again, once.
            if isinstance(r1, dict) and r1.get("blocked"):
                await self._step(on_step, f"⚠️ มีหน้าต่างบังอยู่ ({r1.get('error')}) — กำลังปิดแบบไม่ทิ้งคลิป…")
                d = await self._dismiss_blocking_dialog(conn, session)
                log.info("tiktok product modal: blocker dismissed=%s", d)
                r1 = await self._eval(conn, session, _product_open_js(), await_promise=True)
            if not (isinstance(r1, dict) and r1.get("ok")):
                err = r1.get("error") if isinstance(r1, dict) else "unknown"
                return False, f"ปักตะกร้าไม่สำเร็จ ({err})"
            log.info(
                "tiktok product modal: showcase tab=%s needTabClick=%s active=%s",
                r1.get("tab"), r1.get("needTabClick"), r1.get("tabActive"),
            )
            if r1.get("needTabClick"):
                # DETERMINISTIC switch (fixes the flaky "บางครั้งกดติด บางครั้งไม่กด"): the modal HAS a
                # source-tab strip, so ALWAYS switch to Showcase HERE with a TRUSTED CDP click and
                # confirm by CONTENT (product rows appear), retrying. tabX/tabY are an OPTIONAL hint
                # — when the in-page locate missed this run they're None and _switch_to_showcase
                # RE-LOCATES the tab itself, so the click is no longer gated on that one 9s locate.
                # We never trust an in-page synthetic click nor the 'active' class (both flicker).
                # A trusted click on an already-active tab is a harmless no-op.
                tx, ty = r1.get("tabX"), r1.get("tabY")
                log.info("tiktok product modal: trusted-clicking showcase tab @(%s,%s)", tx, ty)
                switched = await self._switch_to_showcase(conn, session, tx, ty)
                log.info("tiktok product modal: showcase content ready=%s", switched)
                # Re-resolve the search box on the now-active showcase panel (the list loads
                # async → retry the re-resolve as it mounts). SLOW-NET: budgeted off
                # PRODUCT_LIST_WAIT_S rather than a flat 4s — the showcase list is a network
                # fetch, so on a slow line the box mounts well after the old window.
                x = y = None
                for _ in range(max(1, int(PRODUCT_LIST_WAIT_S / 0.4))):
                    x, y = await self._retag_search(conn, session)
                    if x is not None and y is not None:
                        break
                    await asyncio.sleep(0.4)
                if x is None or y is None:
                    return False, "ปักตะกร้าไม่สำเร็จ (search box not found after showcase tab)"
            else:
                x, y = r1.get("x"), r1.get("y")
            r2: object = None
            for i, q in enumerate(queries):
                # Snapshot the list BEFORE typing. This is what makes "the search came back"
                # decidable without reading any spinner: while the list still equals this
                # baseline, the filter has not applied yet, so we keep waiting no matter how
                # slow the connection is. See _await_product_row.
                base = await self._product_row_state(conn, session, pid)
                baseline = (
                    (int(base.get("rows") or 0), str(base.get("sig") or "")) if base else None
                )
                await self._type_search(conn, session, q, x=x, y=y, clear=(i > 0))
                # SLOW-NET: the id is in the box — now WAIT for TikTok's product list to come
                # back with the row before trying to tick it. Extends itself while the search is
                # still working and narrates the wait; a False here is non-fatal (the select JS
                # re-checks with its own findRow). [[tiktok-slow-net-wait-while-progressing]]
                await self._await_product_row(conn, session, pid, on_step, baseline)
                r2 = await self._eval(conn, session, _product_select_js(pid, cta), await_promise=True)
                if isinstance(r2, dict) and r2.get("ok"):
                    break
        except CdpPublishError as e:
            return False, f"product tag error ({e})"
        if isinstance(r2, dict) and r2.get("ok"):
            return True, "ปักตะกร้าสินค้าแล้ว"
        return False, _product_fail_note(r2)

    async def _tag_product_verified(
        self, conn: _Conn, session: str, product_id: str, product_title: str = "",
        product_cta: str = "", on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> tuple[bool, str]:
        """:meth:`_tag_product`, retried up to :data:`PRODUCT_TAG_ATTEMPTS` times.

        Product tagging is a GATE: a miss SKIPS the Post click, so the whole row lands
        STAGED/✕ even though nothing was published and a retry is free. The single-attempt
        version turned any one flaky frame (a late-mounting modal, a React re-render that ate
        a synthetic click, the showcase list not filtering in time) into a failed job.

        Each retry re-opens the modal FROM SCRATCH, so a half-finished modal is closed first
        (:meth:`_close_product_modal`) — ``_PRODUCT_OPEN_JS`` clicks the page's "+ Add" button,
        which a still-open modal covers.

        DOUBLE-TAG GUARD: the one failure that may mean "it actually worked" is
        ``product modal still open after Add`` (the Add click landed, the modal just lingered).
        Blindly retrying that would pin the product twice, so we READ BACK whether the id is
        already attached (:meth:`_product_already_tagged`) and stop if it is. Every other
        failure mode provably attached nothing, so it retries unconditionally.

        Returns (ok, note) exactly like :meth:`_tag_product`; never raises."""
        note = ""
        for attempt in range(1, PRODUCT_TAG_ATTEMPTS + 1):
            ok, note = await self._tag_product(
                conn, session, product_id, product_title, product_cta, on_step
            )
            if ok:
                return True, note
            if attempt >= PRODUCT_TAG_ATTEMPTS:
                break
            # Ambiguous miss → ask the page before re-adding (see the docstring's guard).
            if "still open after Add" in note and await self._product_already_tagged(
                conn, session, product_id
            ):
                return True, "ปักตะกร้าสินค้าแล้ว (ยืนยันย้อนหลัง — โมดัลค้างแต่ปักติดแล้ว)"
            await self._step(
                on_step,
                f"🔁 ปักสินค้ายังไม่สำเร็จ ({note}) — ลองใหม่ ({attempt + 1}/{PRODUCT_TAG_ATTEMPTS})…",
            )
            closed = await self._close_product_modal(conn, session)
            if not closed:
                # A stuck modal covers the "+ Add" button, so a further attempt can only
                # report 'Add-link button not found'. Stop with the REAL reason instead.
                return False, f"{note} — ปิดหน้าต่างเลือกสินค้าไม่ได้ จึงลองใหม่ไม่ได้"
            await self._step_delay()
        return False, note

    async def _dismiss_blocking_dialog(self, conn: _Conn, session: str) -> bool:
        """Clear a modal sitting over the upload editor using its SAFE option (see
        :data:`_DISMISS_BLOCKING_DIALOG_JS`). NEVER clicks Discard/Delete — the clip is already
        uploaded by this point, so throwing it away would be far worse than a skipped product
        tag. Returns whether the blocker is gone; never raises."""
        try:
            res = await self._eval(conn, session, _DISMISS_BLOCKING_DIALOG_JS, await_promise=True)
        except CdpPublishError:
            return False
        return bool(isinstance(res, dict) and res.get("ok"))

    async def _close_product_modal(self, conn: _Conn, session: str) -> bool:
        """Close a half-finished Add-product modal so a retry can re-open it from scratch.
        True when no product modal is up afterwards (including "there wasn't one"); never
        raises — a CDP error reads as "couldn't close"."""
        try:
            res = await self._eval(
                conn, session, _product_modal_close_js(), await_promise=True
            )
        except CdpPublishError:
            return False
        return bool(isinstance(res, dict) and res.get("closed"))

    async def _product_row_state(self, conn: _Conn, session: str, product_id: str) -> dict:
        """READ-BACK of the product list's state for ``product_id`` (see
        :data:`_PRODUCT_ROW_READY_JS`). Returns ``{}`` when unreadable — the caller treats that as
        "can't tell" and stops waiting rather than blocking on a blob it doesn't understand."""
        try:
            res = await self._eval(conn, session, _product_row_ready_js(product_id))
        except CdpPublishError:
            return {}
        # Require the shape, not just a dict: an unexpected/legacy payload must degrade to the
        # in-JS findRow rather than silently looping for the whole hard cap.
        if isinstance(res, dict) and "rows" in res:
            return res
        return {}

    async def _net_state(self, conn: _Conn, session: str) -> dict:
        """The GROUND-TRUTH network probe's counters (see :data:`_NET_PROBE_JS`), or ``{}`` when
        the probe isn't installed. ``{}`` must be read as "no ground truth available" — NOT as
        "idle" — so callers fall back to their DOM signals rather than concluding the page is
        done.

        Pure read-back, and it NEVER raises — not even on a transport error. This is diagnostic
        only (it tunes how long we wait and what percentage we print), so it must not be able to
        change control flow: a genuine socket drop has to surface from the REAL CDP call that
        follows, at the point the caller's error handling expects it. Letting a drop escape from
        here instead moved the failure earlier than the upload-accepted flag, which would have
        turned an "uploaded, connection dropped after" into a propagated failure — and a
        propagated failure is what lets an auto re-upload double-post."""
        try:
            res = await self._eval(conn, session, _NET_STATE_JS)
        except Exception:  # noqa: BLE001 — diagnostic probe, must never alter control flow
            return {}
        if isinstance(res, dict) and res.get("probe"):
            return res
        return {}

    async def _await_product_row(
        self,
        conn: _Conn,
        session: str,
        product_id: str,
        on_step: Callable[[str], Awaitable[None]] | None = None,
        baseline: tuple[int, str] | None = None,
    ) -> bool:
        """After the id is typed, WAIT for TikTok's product list to come back with that row so it
        can be ticked. This is the exact step the operator called out: "ใส่ product id ไป แล้วกำลัง
        รอสินค้าขึ้น เพื่อติ๊กปัก — บางคนเน็ตช้า แล้วโหลดนาน."

        Base budget :data:`PRODUCT_ROW_WAIT_S`, extended while the search is still working, capped
        at :data:`PRODUCT_ROW_HARD_CAP_S`.

        **The decision rests on ground truth and quiescence, never on appearance.** The earlier
        version asked "is a spinner showing?" and "does the page say 'no products found'?" — both
        are guesses at markup and wording that silently read false when TikTok renames a class.
        Instead we keep waiting until the search has demonstrably ANSWERED, which needs all of:

        1. **The filter actually applied** — the list state differs from ``baseline``, the
           (rows, sig) captured BEFORE the id was typed. While the list is still showing the
           pre-typing contents, the search plainly hasn't come back, however long that takes.
           This is the signal that carries a slow connection, and it reads pure DOM content.
        2. **The list stopped changing** — unchanged for :data:`PRODUCT_ROW_SETTLE_S`
           (:data:`PRODUCT_ROW_EMPTY_SETTLE_S` when it shows 0 rows, since "cleared, still
           fetching" and "came back empty" are indistinguishable in the DOM). Quiescence, not
           appearance.
        3. **The browser reports nothing in flight** — ``_NET_PROBE_JS``'s ``inflight``/``done``
           counters, taken from wrapped ``XMLHttpRequest``/``fetch``. This is the browser's own
           account of whether a request is outstanding, so it cannot be invalidated by a CSS
           rename. When the probe isn't installed the check is simply skipped (1 + 2 still hold).

        The two former guesses are demoted to roles where being wrong is harmless: a visible
        spinner only *blocks* an answered verdict (more patience), and TikTok's "no products
        found" wording only *shortens* the 0-row settle to the normal one (an accelerator). If
        both go unrecognised, this still terminates — just later.

        Returns whether the row showed up. False is NOT fatal: the caller runs the select JS
        anyway, whose own ``findRow`` re-checks — so this loop only ever ADDS patience, and an
        unreadable read-back degrades to exactly the previous behaviour.

        Narrates every :data:`PRODUCT_ROW_SAY_EVERY_S` so a long wait reads as "still waiting",
        not as a hang. Pure read-back — clicks nothing; never raises."""
        started = time.monotonic()
        deadline = started + PRODUCT_ROW_WAIT_S
        hard_cap = started + max(PRODUCT_ROW_WAIT_S, PRODUCT_ROW_HARD_CAP_S)
        last_state: tuple[int, str] | None = None
        changed_at = started
        last_done: object = object()  # sentinel — first reading always counts as activity
        said = started
        while time.monotonic() < deadline:
            st = await self._product_row_state(conn, session, product_id)
            if not st:
                return False  # unreadable → let the select JS's own findRow handle it
            if st.get("ready"):
                return True
            now = time.monotonic()
            cur = (int(st.get("rows") or 0), str(st.get("sig") or ""))
            if cur != last_state:
                last_state = cur
                changed_at = now
            # (3) ground truth: a request outstanding, or one that completed since the last poll,
            # both mean the page is actively working. No probe ⇒ no opinion (never "idle").
            net = await self._net_state(conn, session)
            if net:
                busy = int(net.get("inflight") or 0) > 0 or net.get("done") != last_done
                last_done = net.get("done")
            else:
                busy = False
            # (2) how long stillness must last before it counts as an answer. 0 rows is the
            # ambiguous case → the longer stretch, unless TikTok's own empty wording is there.
            settle = PRODUCT_ROW_SETTLE_S
            if cur[0] == 0 and not st.get("empty"):
                settle = PRODUCT_ROW_EMPTY_SETTLE_S
            # (1) the filter must have applied at all before stillness can mean anything.
            filter_applied = baseline is None or cur != baseline
            answered = (
                filter_applied
                and not busy
                and not st.get("loading")
                and (now - changed_at) >= settle
            )
            if answered:
                await self._step(
                    on_step,
                    "⚠️ ลิสต์สินค้าโหลดเสร็จแล้วแต่ไม่มีสินค้านี้ — ไม่รอต่อ",
                )
                return False
            if deadline < hard_cap:
                # Still working → EXTEND only, never shrink.
                deadline = min(hard_cap, max(deadline, now + PRODUCT_ROW_WAIT_S))
            if now - said >= PRODUCT_ROW_SAY_EVERY_S:
                said = now
                await self._step(
                    on_step,
                    f"⏳ กำลังรอสินค้าขึ้นในลิสต์ ({int(now - started)} วิ) — เน็ตช้ารอได้…",
                )
            await asyncio.sleep(PRODUCT_ROW_POLL_S)
        return False

    async def _product_already_tagged(
        self, conn: _Conn, session: str, product_id: str
    ) -> bool:
        """READ-BACK: is ``product_id`` already attached to the open post? Clicks nothing, so
        it can't disturb the flow. Only consulted for the ambiguous 'modal still open after
        Add' miss; False on any error (→ the retry runs, which is the safe direction)."""
        try:
            res = await self._eval(conn, session, _product_tagged_js(product_id))
        except CdpPublishError:
            return False
        return bool(isinstance(res, dict) and res.get("tagged"))

    async def _showcase_panel_ready(self, conn: _Conn, session: str) -> bool:
        """True when the Add-product modal is showing the SHOWCASE product list (visible radio
        rows). Content is the ground truth for "the tab switched" — the tab's 'active' class
        flickers during React re-render and is unreliable. See :data:`_SHOWCASE_READY_JS`."""
        try:
            return bool(await self._eval(conn, session, _SHOWCASE_READY_JS))
        except CdpPublishError:
            return False

    async def _locate_showcase_tab(self, conn: _Conn, session: str) -> tuple[object, object]:
        """Re-locate the Showcase tab FRESH and return its clickable centre (x, y), or
        (None, None). Lets :meth:`_switch_to_showcase` retry the locate beyond the single 9s
        window in ``_PRODUCT_OPEN_JS`` (the tab can mount late / a re-render drops the first
        match — the locate miss was the residual "บางครั้งไม่กด" cause). See
        :data:`_SHOWCASE_LOCATE_JS`."""
        try:
            r = await self._eval(conn, session, _SHOWCASE_LOCATE_JS)
        except CdpPublishError:
            return None, None
        if isinstance(r, dict) and r.get("found"):
            return r.get("x"), r.get("y")
        return None, None

    async def _switch_to_showcase(self, conn: _Conn, session: str, x=None, y=None) -> bool:
        """Deterministically switch the Add-product modal to the Showcase tab: TRUSTED CDP click
        the tab, then VERIFY by CONTENT (product rows appear), retrying the click a few times.
        This replaces the old synthetic-click-then-check-'active'-class dance, whose two signals
        were both nondeterministic run-to-run (= the flaky "sometimes switches, sometimes not"
        bug). Best-effort: returns whether the showcase content became visible; never raises.
        A trusted click on an already-active tab is a harmless no-op, so showcase-only accounts
        pass straight through once their list is up.

        ``x``/``y`` are an OPTIONAL hint from ``_PRODUCT_OPEN_JS``; this method RE-LOCATES the tab
        fresh each retry (``_SHOWCASE_LOCATE_JS``) so the click no longer depends on that one
        in-page locate having succeeded — when the open-JS missed the tab it hands up null coords
        and we still find+click it here, which is what makes the Showcase click unconditional for
        every multi-tab modal (operator: "กดไปที่ Showcase products ก่อนทุกครั้ง")."""
        last_x, last_y = x, y
        for _ in range(_SHOWCASE_CLICK_TRIES):
            # Re-locate fresh each iteration: the modal can still be mounting/re-rendering, and a
            # stale centre from a prior frame may now miss. Fall back to the last-known centre.
            lx, ly = await self._locate_showcase_tab(conn, session)
            if lx is not None and ly is not None:
                last_x, last_y = lx, ly
            # ALWAYS click when we have a target — don't skip on a rows-present pre-check, because
            # a multi-tab account whose My-shop tab ALSO has products would show rows while still
            # on the wrong tab. A trusted click on an already-active Showcase tab is a harmless no-op.
            if last_x is not None and last_y is not None:
                await self._trusted_click(conn, session, last_x, last_y)
            # SLOW-NET: poll for the showcase list to mount after the click, budgeted off
            # PRODUCT_LIST_WAIT_S spread over the click retries (was a flat ~2.4s per click,
            # which on a slow line expired before TikTok's product fetch returned → "0 rows").
            for _ in range(max(1, int(PRODUCT_LIST_WAIT_S / 0.4 / _SHOWCASE_CLICK_TRIES))):
                await asyncio.sleep(0.4)
                if await self._showcase_panel_ready(conn, session):
                    return True
        return await self._showcase_panel_ready(conn, session)

    async def _trusted_click(self, conn: _Conn, session: str, x, y) -> None:
        """A real (TRUSTED) CDP mouse click at ``(x, y)``. TikTok's React ignores synthetic JS
        clicks on some controls (e.g. switching the product-modal tab); a DevTools
        ``Input.dispatchMouseEvent`` is trusted and actually triggers the handler. No-op if
        coords are missing; never raises."""
        if x is None or y is None:
            return
        try:
            await conn.cmd(
                "Input.dispatchMouseEvent",
                {"type": "mouseMoved", "x": x, "y": y},
                session_id=session,
            )
            for kind in ("mousePressed", "mouseReleased"):
                await conn.cmd(
                    "Input.dispatchMouseEvent",
                    {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1},
                    session_id=session,
                )
                await asyncio.sleep(0.05)
        except CdpPublishError:
            pass

    async def _is_search_focused(self, conn: _Conn, session: str) -> bool:
        sel = json.dumps(self._SEARCH_SEL)
        v = await self._eval(
            conn, session,
            "(function(){var b=document.querySelector(" + sel + ");"
            "return !!(b&&document.activeElement===b);})()",
        )
        return bool(v)

    async def _focus_search(self, conn: _Conn, session: str, x=None, y=None) -> bool:
        """Make the search box the active input. ``DOM.focus`` (DevTools-level) is the
        most reliable way — far better than a JS ``.focus()`` or a synthetic click; a
        real CDP mouse click at ``(x, y)`` is the fallback. Returns whether it focused."""
        try:
            doc = await conn.cmd("DOM.getDocument", {"depth": 0}, session_id=session)
            root = doc.get("root", {}).get("nodeId")
            if root:
                qs = await conn.cmd(
                    "DOM.querySelector",
                    {"nodeId": root, "selector": self._SEARCH_SEL},
                    session_id=session,
                )
                node = qs.get("nodeId")
                if node:
                    await conn.cmd("DOM.focus", {"nodeId": node}, session_id=session)
                    await asyncio.sleep(0.1)
        except CdpPublishError:
            pass
        if await self._is_search_focused(conn, session):
            return True
        if x is not None and y is not None:
            try:
                for kind in ("mousePressed", "mouseReleased"):
                    await conn.cmd(
                        "Input.dispatchMouseEvent",
                        {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1},
                        session_id=session,
                    )
                await asyncio.sleep(0.15)
            except CdpPublishError:
                pass
        return await self._is_search_focused(conn, session)

    async def _select_all_search(self, conn: _Conn, session: str) -> None:
        sel = json.dumps(self._SEARCH_SEL)
        await self._eval(
            conn, session,
            "(function(){var b=document.querySelector(" + sel + ");"
            "if(b){b.focus();try{b.select();}catch(e){}}})()",
        )

    async def _search_value(self, conn: _Conn, session: str) -> str:
        sel = json.dumps(self._SEARCH_SEL)
        v = await self._eval(
            conn, session,
            "(function(){var b=document.querySelector(" + sel + ");return b?(b.value||''):'';})()",
        )
        return v if isinstance(v, str) else ""

    async def _press_enter(self, conn: _Conn, session: str) -> None:
        for kind in ("keyDown", "keyUp"):
            await conn.cmd(
                "Input.dispatchKeyEvent",
                {"type": kind, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13},
                session_id=session,
            )

    async def _retag_search(self, conn: _Conn, session: str) -> tuple[object, object]:
        """Re-resolve the search box modal-scoped and re-stamp ``data-tb-search`` on the
        CURRENT live node, returning its fresh centre (or (None, None)). TikTok remounts the
        input as the list loads, dropping the phase-1 marker — re-tagging here is what makes
        the subsequent focus/type/read target the real element. See :data:`_PRODUCT_RETAG_JS`."""
        try:
            r = await self._eval(conn, session, _product_retag_js())
        except CdpPublishError:
            return None, None
        if isinstance(r, dict) and r.get("ok"):
            return r.get("x"), r.get("y")
        return None, None

    async def _type_search(
        self, conn: _Conn, session: str, text: str, *, x=None, y=None, clear: bool = False
    ) -> bool:
        """Type ``text`` into the search box and VERIFY it landed — escalate through CDP
        insertText → physical per-char key events → a JS value-set until the box actually
        holds the text, then press Enter. Returns True iff the box contains ``text``."""
        text = str(text)
        # Re-tag the box FIRST: the marker from _PRODUCT_OPEN_JS is stale by now (TikTok
        # remounted the input as the list loaded), so without this the focus/read selectors
        # match nothing and the id never lands (LIVE-DIAGNOSED: typed=''). Use the fresh
        # centre for the focus click; keep the phase-1 coords if the re-tag couldn't run.
        rx, ry = await self._retag_search(conn, session)
        if rx is not None and ry is not None:
            x, y = rx, ry
        await self._focus_search(conn, session, x, y)
        await self._select_all_search(conn, session)  # clear any prior value first
        # 1) PRIMARY: physical per-char keystrokes with FULL key codes (windowsVirtualKeyCode +
        # code + text). These are TRUSTED, character-producing keystrokes — the ONLY kind
        # TikTok's React search accepts. (LIVE-PROVEN: every synthetic path — value-set,
        # _valueTracker, insertText — lands the value but React blanks the box and never
        # filters; the search only reacts to real keys.)
        for ch in text:
            vk = ord(ch) if len(ch) == 1 else 0
            code = ""
            if ch.isdigit():
                code = "Digit" + ch
            elif ch.isalpha():
                code = "Key" + ch.upper()
            down: dict = {"type": "keyDown", "text": ch, "key": ch}
            up: dict = {"type": "keyUp", "key": ch}
            if vk:
                down["windowsVirtualKeyCode"] = up["windowsVirtualKeyCode"] = vk
            if code:
                down["code"] = up["code"] = code
            await conn.cmd("Input.dispatchKeyEvent", down, session_id=session)
            await conn.cmd("Input.dispatchKeyEvent", up, session_id=session)
            await asyncio.sleep(0.03)  # let React's onChange/debounce process each keystroke
        await asyncio.sleep(0.3)
        if text in await self._search_value(conn, session):
            await self._press_enter(conn, session)
            return True
        # 2) IME-style insert (fallback — sets the value if the keystrokes didn't land it).
        await self._focus_search(conn, session, x, y)
        await self._select_all_search(conn, session)
        await conn.cmd("Input.insertText", {"text": text}, session_id=session)
        if text in await self._search_value(conn, session):
            await self._press_enter(conn, session)
            return True
        return False

    async def _type_key(self, conn: _Conn, session: str, ch: str) -> None:
        """Dispatch ONE trusted character keystroke (keyDown+keyUp) into whatever is focused.
        The ``text`` field is what actually produces the char (so Thai / punctuation type too).

        A virtual-key code + ``code`` is stamped ONLY where it is genuinely correct: for ASCII
        letters VK == ord(UPPER) and for digits VK == ord(digit), but for punctuation like '#'
        the ASCII code does NOT map to its VK (ord('#') == 35 == VK_END) — stamping that wrong
        control-key VK makes Chrome treat the keystroke as End and DROP the character (LIVE-
        DIAGNOSED: every '#' vanished, so hashtags posted as plain un-tagged words). So '#',
        Thai and any non-alphanumeric type via ``text``/``key`` alone.
        [[tiktok-hashtags-not-clickable-bulk-insert-no-draftjs-entity]]"""
        down: dict = {"type": "keyDown", "text": ch, "key": ch}
        up: dict = {"type": "keyUp", "key": ch}
        if len(ch) == 1 and ch.isascii() and ch.isalpha():
            down["windowsVirtualKeyCode"] = up["windowsVirtualKeyCode"] = ord(ch.upper())
            down["code"] = up["code"] = "Key" + ch.upper()
        elif len(ch) == 1 and ch.isdigit():
            down["windowsVirtualKeyCode"] = up["windowsVirtualKeyCode"] = ord(ch)
            down["code"] = up["code"] = "Digit" + ch
        elif ch == " ":
            down["windowsVirtualKeyCode"] = up["windowsVirtualKeyCode"] = 32
            down["code"] = up["code"] = "Space"
        await conn.cmd("Input.dispatchKeyEvent", down, session_id=session)
        await conn.cmd("Input.dispatchKeyEvent", up, session_id=session)
        await asyncio.sleep(0.03)  # let Draft.js's onChange process each keystroke

    async def _commit_hashtag(self, conn: _Conn, session: str, token: str) -> bool:
        """Commit the just-typed '#tag' into a REAL clickable hashtag by selecting TikTok's
        autocomplete match: press Enter while the ``.mention-list-popover`` shows ``token`` as its
        TOP item. Returns True iff committed. Enter fires ONLY on an exact (case-insensitive) top
        match, so it can never insert a NEWLINE (no popover) or commit a WRONG near-match tag.
        [[tiktok-hashtags-not-clickable-bulk-insert-no-draftjs-entity]]"""
        for _ in range(8):  # ~1.4s for the popover to filter to the typed tag
            await asyncio.sleep(0.18)
            first = await self._eval(conn, session, _MENTION_FIRST_JS)
            if isinstance(first, str) and first and first.lower() == token.lower():
                await self._press_enter(conn, session)  # select → span.mention (committed)
                await asyncio.sleep(0.3)
                return True
        return False

    async def _type_hashtags(
        self, conn: _Conn, session: str, tags: list[str], *, lead_space: bool
    ) -> None:
        """Type each '#tag' with TRUSTED per-char key events, then COMMIT it via the autocomplete
        (Enter on the exact match) so it posts as a CLICKABLE hashtag entity. A trailing space only
        DECORATES the token (posts as plain, non-clickable text — LIVE-DIAGNOSED), so it's used only
        as the fallback when no exact popover match appears (a brand-new tag), which at least keeps
        the tag spelled right. Enter already emits a trailing space after the committed mention.
        [[tiktok-hashtags-not-clickable-bulk-insert-no-draftjs-entity]]"""
        if not tags:
            return
        await self._eval(conn, session, _CAPTION_FOCUS_END_JS)
        first = True
        for tag in tags:
            token = tag if tag.startswith("#") else "#" + tag
            if first and lead_space:
                await self._type_key(conn, session, " ")  # separate the first tag from the body
            for ch in token:
                await self._type_key(conn, session, ch)
            # Commit via the dropdown (Enter). Fall back to a space only if no exact match shows,
            # so the run still has tag/word boundaries even for an unknown tag.
            if not await self._commit_hashtag(conn, session, token):
                await self._type_key(conn, session, " ")
            first = False

    async def _insert_caption(self, conn: _Conn, session: str, caption: str) -> bool:
        """Insert the caption so trailing '#hashtags' post as CLICKABLE links. The body is one
        fast bulk insert (needs no entity); the trailing '#a #b #c' run is TYPED incrementally
        (each tag closed by a space) so TikTok's Draft.js plugin commits each as an entity — a
        bulk insert of the whole caption leaves every tag as plain, non-clickable text. Returns
        whether the caption (body + at least one tag) landed.
        [[tiktok-hashtags-not-clickable-bulk-insert-no-draftjs-entity]]"""
        run = _caption_hashtag_run(caption)
        if not run:
            return bool(await self._eval(conn, session, _caption_js(caption), await_promise=True))
        body = caption[: caption.rfind(run)].rstrip()
        tags = run.split()
        body_ok = True
        if body:
            body_ok = bool(await self._eval(conn, session, _caption_js(body), await_promise=True))
        # else: this is a fresh upload, so the caption box is already empty — type the tags in.
        await self._type_hashtags(conn, session, tags, lead_space=bool(body))
        got = await self._eval(conn, session, _CAPTION_TEXT_JS)
        got = got if isinstance(got, str) else ""
        # EVERY tag must have landed (all, not any) and match WITH its '#', so a plain word in the
        # body (e.g. "sale") can't stand in for a "#sale" tag. The old `any(t.lstrip('#') in got)`
        # reported the whole run as landed when a body word matched OR only one of several tags stuck.
        tags_ok = bool(tags) and all(t in got for t in tags)
        return bool(body_ok and tags_ok)

    async def _insert_caption_verified(
        self, conn: _Conn, session: str, caption: str,
        on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> bool:
        """:meth:`_insert_caption`, retried up to :data:`CAPTION_ATTEMPTS` times.

        Safe to repeat: the body insert is ``selectAll`` + ``insertText``, i.e. it REPLACES the
        editor contents (it never appends), and the hashtag typing re-runs on the freshly
        replaced text — so a retry can't leave a doubled caption. A partial first pass (body in,
        one tag dropped by TikTok's autocomplete) is exactly the case worth re-running."""
        for attempt in range(1, CAPTION_ATTEMPTS + 1):
            if await self._insert_caption(conn, session, caption):
                return True
            if attempt >= CAPTION_ATTEMPTS:
                break
            await self._step(
                on_step, f"🔁 แคปชั่นยังไม่ครบ — พิมพ์ใหม่ ({attempt + 1}/{CAPTION_ATTEMPTS})…"
            )
            await self._step_delay()
        return False

    async def _set_disclosure(
        self,
        conn: _Conn,
        session: str,
        *,
        ai_label: bool,
        disclose: bool,
        your_brand: bool,
        branded_content: bool,
    ) -> dict:
        """Apply the AI-generated label / content-disclosure toggles. Returns the JS
        result dict (``{ai, disclose, ...}``); never raises (best-effort)."""
        try:
            res = await self._eval(
                conn,
                session,
                _disclosure_js(
                    ai_label=ai_label,
                    disclose=disclose,
                    your_brand=your_brand,
                    branded_content=branded_content,
                ),
                await_promise=True,
            )
        except CdpPublishError as e:
            return {"error": str(e)}
        return res if isinstance(res, dict) else {}

    async def _set_disclosure_verified(
        self,
        conn: _Conn,
        session: str,
        *,
        ai_label: bool,
        disclose: bool,
        your_brand: bool,
        branded_content: bool,
        on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> tuple[bool, bool]:
        """Apply the AI-generated label / content-disclosure toggles, retried up to
        :data:`DISCLOSURE_ATTEMPTS` times, and return the VERIFIED ``(ai_ok, disclose_ok)``.

        These are GATES — a requested-but-unverified switch blocks the Post click, so a single
        flaky pass cost the whole row. Re-running is a verified no-op when the switch is already
        on: ``_DISCLOSURE_JS``'s ``enableSwitch`` returns early on ``isOn(sw)`` and ``tickBox``
        only clicks ``if(!isOn(box))``, so a retry can never toggle a satisfied switch back OFF.
        The realistic miss it fixes is "Show more" not having finished expanding the advanced
        section, which leaves the AI switch un-findable for that one pass.

        A flag that wasn't requested reads back True (nothing to verify), matching the
        single-shot call site it replaces."""
        ai_ok, disclose_ok = not ai_label, not disclose
        for attempt in range(1, DISCLOSURE_ATTEMPTS + 1):
            d = await self._set_disclosure(
                conn,
                session,
                ai_label=ai_label,
                disclose=disclose,
                your_brand=your_brand,
                branded_content=branded_content,
            )
            if ai_label:
                ai_ok = bool(d.get("ai"))
            if disclose:
                disclose_ok = bool(d.get("disclose"))
            if ai_ok and disclose_ok:
                return True, True
            if attempt >= DISCLOSURE_ATTEMPTS:
                break
            missing = ", ".join(
                m for m in ("AI-generated" if not ai_ok else "", "Disclose" if not disclose_ok else "")
                if m
            )
            await self._step(
                on_step,
                f"🔁 ยังตั้ง {missing} ไม่ได้ — ลองใหม่ ({attempt + 1}/{DISCLOSURE_ATTEMPTS})…",
            )
            await self._step_delay()
        return ai_ok, disclose_ok

    async def _finalize(
        self,
        conn: _Conn,
        session: str,
        finalize: str,
        schedule_at: str,
        on_step: Callable[[str], Awaitable[None]] | None,
        watch: PostWatch,
        *,
        caption: str = "",
        upload: UploadRef = UploadRef(),
    ) -> _Finalized:
        """Run the chosen finalize action on the staged clip. Best-effort: a selector drift ends as
        a note on the row, not as a crash. Only a dead socket gets past, to _stage's handler."""
        if finalize == FINALIZE_DRAFT:
            await self._step(on_step, "💾 กำลังบันทึกฉบับร่าง…")
            await self._step_delay()
            drafted, note = await self._save_draft(conn, session)
            if drafted:
                # Settle + narrate so a draft reports completion as fully as a public post —
                # not "cut off too fast" the instant Save-draft fires (operator's request).
                await self._settle_finalized(
                    on_step, "⏳ กำลังยืนยันการบันทึกฉบับร่าง…", "✅ บันทึกฉบับร่างเรียบร้อยแล้ว"
                )
            return _Finalized(drafted=drafted, note=note)
        if finalize == FINALIZE_SCHEDULE:
            await self._step(on_step, "🕒 กำลังตั้งเวลาโพสต์…")
            await self._step_delay()
            await self._step(on_step, "📅 กำลังเลือกวันและเวลาในปฏิทิน TikTok…")
            ready, note = await self._set_schedule(conn, session, schedule_at)
            if not ready:
                return _Finalized(note=note, keep_window=True)
            await self._step(on_step, "📤 กำลังกดตั้งเวลา…")
            return await self._post_and_verify(
                conn, session, on_step, watch, caption, upload, schedule_at=schedule_at
            )
        if finalize == FINALIZE_PRIVATE:
            # Set "Only you" BEFORE clicking Post. FAIL-SAFE: the default visibility is
            # "Everyone", so if Only-you can't be set we must NOT post — a public post is a
            # far worse outcome than no post (operator caught this). Abort and leave the
            # window open to set it + post by hand.
            await self._step(on_step, "🔒 กำลังตั้งค่าเป็นส่วนตัว (เฉพาะฉัน)…")
            await self._step_delay()
            if not await self._set_privacy_only_me_verified(conn, session, on_step):
                await self._step(on_step, "⛔ ตั้งส่วนตัวไม่สำเร็จ — ไม่กดโพสต์ (กันโพสต์เป็นสาธารณะ)")
                return _Finalized(
                    keep_window=True,
                    note=(
                        "ตั้งความเป็นส่วนตัว (Only you) ไม่สำเร็จ — ไม่โพสต์เพื่อกันโพสต์เป็นสาธารณะ "
                        "(ตั้งเป็นส่วนตัวแล้วกดโพสต์เองในหน้าต่างที่เปิดไว้)"
                    ),
                )
            await self._step(on_step, "✅ ตั้งเป็นส่วนตัวแล้ว")
            await self._step(on_step, "📤 กำลังกดโพสต์…")
            await self._step_delay()
            return await self._post_and_verify(
                conn, session, on_step, watch, caption, upload, private=True
            )
        # FINALIZE_POST (default): public post.
        await self._step(on_step, "📤 กำลังกดโพสต์…")
        await self._step_delay()
        return await self._post_and_verify(conn, session, on_step, watch, caption, upload)

    async def _post_and_verify(
        self,
        conn: _Conn,
        session: str,
        on_step: Callable[[str], Awaitable[None]] | None,
        watch: PostWatch,
        caption: str,
        upload: UploadRef,
        *,
        private: bool = False,
        schedule_at: str = "",
    ) -> _Finalized:
        """Press the finalize button, then look the clip up in the Posts list. ``posted`` /
        ``scheduled`` mean TikTok holds a clip it has not failed, and the verdict says how it
        stands, so a clip still under TikTok's review is never reported as being on the profile.

        A bug past the press must not read as a failed post: the leg would be uploaded again. So
        anything unexpected ends as "may be posted"; a dropped socket keeps its own handler."""
        try:
            commit = await self._commit_post(conn, session, on_step, watch, upload)
            # Reading the Posts list leaves the editor, which a person may still need.
            if commit.needs_person or not (commit.landed or commit.unconfirmed):
                return _not_landed(commit)
            report = await self._read_back(
                conn,
                session,
                on_step,
                watch,
                item_id=commit.item_id,
                caption=caption,
                pressed_at=commit.pressed_at,
            )
        except (OSError, websockets.WebSocketException):
            raise
        except Exception as e:  # noqa: BLE001 — see the docstring
            log.exception("tiktok post flow crashed")
            return _Finalized(
                note=f"ระบบโพสต์สะดุด ({e}) — อาจโพสต์ไปแล้ว ตรวจในหน้า Posts",
                maybe_committed=True,
                keep_window=True,
            )
        if commit.unconfirmed and report is None:
            return _not_found(commit, watch)
        verdict = judge_item(
            report, want_private=private, want_schedule=_schedule_epoch(schedule_at)
        )
        item_id = commit.item_id or (report.item_id if report else "")
        log.info(
            "tiktok post %s: stage=%s state=%s status=%s visibility=%s",
            item_id,
            report.stage.value if report else "unseen",
            verdict.state,
            report.status if report else "-",
            report.visibility if report else "-",
        )
        if verdict.failed:
            return _failed_after_landing(commit, verdict, item_id)
        await self._step(on_step, _verdict_step(verdict))
        scheduled = bool(schedule_at) and verdict.state != "posted_now"
        return _Finalized(
            posted=not scheduled,
            scheduled=scheduled,
            item_id=item_id,
            verdict=verdict,
            warnings=commit.warnings,
        )

    async def _settle_finalized(
        self, on_step: Callable[[str], Awaitable[None]] | None, confirming: str, done: str
    ) -> None:
        """After a draft LANDED (navigated off /upload) keep the renderer alive a short SETTLE so any
        trailing commit request finishes BEFORE stage() closes the window, and narrate it, instead of
        the window being 'cut off too fast' the instant the action fires (operator's request).
        Clicks nothing; never raises."""
        await self._step(on_step, confirming)
        await asyncio.sleep(POST_SETTLE_S)
        await self._step(on_step, done)

    async def _set_privacy_only_me(self, conn: _Conn, session: str) -> bool:
        """Set the post visibility to "Only me" (the PRIVATE mode). Returns True only when
        the Only-me value is verified selected; never raises."""
        try:
            res = await self._eval(conn, session, _privacy_js(), await_promise=True)
        except CdpPublishError:
            return False
        return bool(isinstance(res, dict) and res.get("ok") and res.get("set"))

    async def _set_privacy_only_me_verified(
        self, conn: _Conn, session: str,
        on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> bool:
        """:meth:`_set_privacy_only_me`, retried up to :data:`PRIVACY_ATTEMPTS` times.

        The hardest gate to lose: an unset "Only you" ABORTS the post outright (the fail-safe —
        a public post is worse than no post), so one flaky pass meant a dead row. Re-running is
        safe because ``_PRIVACY_JS`` re-selects the SAME option and re-reads the combobox value,
        so a satisfied setting stays satisfied; the miss it fixes is the dropdown not having
        mounted its options yet on the first open."""
        for attempt in range(1, PRIVACY_ATTEMPTS + 1):
            if await self._set_privacy_only_me(conn, session):
                return True
            if attempt >= PRIVACY_ATTEMPTS:
                break
            await self._step(
                on_step,
                f"🔁 ตั้งเป็นส่วนตัวยังไม่ได้ — ลองใหม่ ({attempt + 1}/{PRIVACY_ATTEMPTS})…",
            )
            await self._step_delay()
        return False

    async def _left_upload(self, conn: _Conn, session: str) -> bool:
        """True once the page has navigated away from the /upload editor — the signal that a
        post / draft / schedule was finalized (TikTok moves to the drafts/content page).

        A finalize that navigates can interrupt the in-page verification poll with
        "Inspected target navigated or closed"; this re-reads ``location.pathname`` (tolerating
        the transient mid-navigation execution-context swap) so that case is still recognised
        as success rather than a false miss. LIVE-OBSERVED 2026-06-18 on a product-tagged
        Save-draft (the save navigated away faster than the in-page poll could return)."""
        for _ in range(6):
            try:
                path = await self._eval(conn, session, "location.pathname", await_promise=False)
                if _is_posted_path(path):
                    return True
            except CdpPublishError:
                pass  # mid-navigation context swap — retry
            await asyncio.sleep(0.5)
        return False

    async def _page_handle(self, conn: _Conn, session: str) -> str:
        """The logged-in account's @handle (no '@'), for building a canonical URL from a bare id.
        '' when unreadable. Best-effort; never raises."""
        try:
            h = await self._eval(conn, session, _HANDLE_JS, await_promise=False)
        except CdpPublishError:
            return ""
        return h.strip() if isinstance(h, str) else ""

    async def _clip_url(
        self, conn: _Conn, session: str, watch: PostWatch, item_id: str
    ) -> str:
        """The clip's link, built from the id TikTok gave it. '' without an id or a handle."""
        if not item_id:
            return ""
        handle = watch.handle or await self._page_handle(conn, session)
        return f"https://www.tiktok.com/@{handle}/video/{item_id}" if handle else ""

    async def _listen_to_network(self, conn: _Conn, session: str) -> None:
        """Turn the Network domain on with room to keep the replies PostWatch reads. Best-effort:
        with it off no post call is ever seen, and the flow reports that instead of guessing."""
        try:
            await conn.cmd(
                "Network.enable",
                {
                    "maxTotalBufferSize": _NET_BUFFER_TOTAL,
                    "maxResourceBufferSize": _NET_BUFFER_RESOURCE,
                },
                session_id=session,
            )
        except CdpPublishError:
            log.warning("tiktok post: could not listen to the network")

    @staticmethod
    def _upload_ref(media_path: Path) -> UploadRef:
        try:
            return UploadRef(total_bytes=media_path.stat().st_size)
        except OSError:
            return UploadRef()

    async def _try_eval(
        self, conn: _Conn, session: str, expression: str, *, await_promise: bool = False
    ) -> object:
        """:meth:`_eval` for a reading: None when the page can't answer (mid-navigation)."""
        try:
            return await self._eval(conn, session, expression, await_promise=await_promise)
        except CdpPublishError:
            return None

    async def _try_cmd(self, conn: _Conn, method: str, params: dict, session: str) -> dict:
        try:
            return await conn.cmd(method, params, session_id=session)
        except CdpPublishError:
            return {}

    async def _navigate(self, conn: _Conn, session: str, url: str) -> None:
        """Page.navigate that the editor cannot hold hostage. A leave-page prompt holds the command,
        and every read after it, until someone answers (MEASURED on Facebook's composer). So the page
        is released first, and a prompt that was raised anyway is accepted; a navigation that is
        merely slow has nothing to answer and finishes on its own."""
        await self._try_eval(conn, session, release_unload_js())
        try:
            await asyncio.wait_for(
                conn.cmd("Page.navigate", {"url": url}, session_id=session), _LEAVE_TIMEOUT_S
            )
            return
        except CdpPublishError:
            return
        except asyncio.TimeoutError:
            pass
        if not any(e.get("method") == "Page.javascriptDialogOpening" for e in conn._events):
            return
        log.info("tiktok: navigation held by a leave-page prompt — answering it")
        try:
            await asyncio.wait_for(
                self._try_cmd(conn, "Page.handleJavaScriptDialog", {"accept": True}, session),
                _LEAVE_TIMEOUT_S,
            )
        except asyncio.TimeoutError:
            log.warning("tiktok: the leave-page prompt did not take the answer")

    async def _response_body(self, conn: _Conn, session: str, request_id: str) -> str | None:
        """A finished reply's text. None when Chrome no longer holds it."""
        res = await self._try_cmd(conn, "Network.getResponseBody", {"requestId": request_id}, session)
        if "body" not in res:
            return None
        body = res.get("body") or ""
        if res.get("base64Encoded"):
            try:
                return base64.b64decode(body).decode("utf-8", "replace")
            except ValueError:
                return None
        return body

    async def _save_draft(self, conn: _Conn, session: str) -> tuple[bool, str]:
        """Click "Save draft" and VERIFY it saved. Returns (drafted, note) — drafted True
        only when the save is confirmed; never raises."""
        try:
            res = await self._eval(conn, session, _draft_js(), await_promise=True)
        except CdpPublishError as e:
            # Saving a draft navigates off /upload, which can interrupt the in-page poll —
            # confirm via the URL before reporting a miss.
            if await self._left_upload(conn, session):
                return True, ""
            return False, f"save-draft error ({e})"
        if isinstance(res, dict) and res.get("ok"):
            if res.get("drafted") or await self._left_upload(conn, session):
                return True, ""
            return False, "กดบันทึกฉบับร่างแล้วแต่ยืนยันไม่ได้ — เช็คในหน้า Drafts"
        if await self._left_upload(conn, session):
            return True, ""
        err = res.get("error") if isinstance(res, dict) else "unknown"
        return False, str(err)

    async def _set_schedule(
        self, conn: _Conn, session: str, schedule_at: str
    ) -> tuple[bool, str]:
        """Switch to Schedule and fill date+time from ``schedule_at`` ("YYYY-MM-DDTHH:MM"). Returns
        (ready, note): ready means both read back as asked, so the finalize button may be pressed.
        A miss presses nothing, so nothing is scheduled at a wrong time; never raises."""
        date_str, time_str = _split_schedule_at(schedule_at)
        if not date_str or not time_str:
            return False, "เวลาที่ตั้งไม่ถูกต้อง — ตั้งเวลาเองในหน้าต่าง"
        try:
            res = await self._eval(conn, session, schedule_js(date_str, time_str), await_promise=True)
        except CdpPublishError as e:
            return False, f"schedule error ({e})"
        if isinstance(res, dict):
            # Log the calendar's own arithmetic on EVERY run, not just failures. `cands` is the
            # number of grid cells carrying the target day-number, and it is the only place the
            # LIVE TikTok DOM ever tells us whether the neighbour-month twin exists — the cell that
            # made scheduling the 26th-31st fail while every other day worked.
            # [[tiktok-schedule-adjacent-month-day-twin]]
            log.info(
                "tiktok schedule %s %s: cands=%s clicks=%s tiktokDefaultDate=%s dateRead=%s "
                "dateVerified=%s headerReached=%s timeVerified=%s fmt=%s",
                date_str,
                time_str,
                res.get("dayCandidates"),
                res.get("dayClicks"),
                res.get("dateDefault"),
                res.get("dateRead"),
                res.get("dateVerified"),
                res.get("headerReached"),
                res.get("timeVerified"),
                res.get("format"),
            )
        if isinstance(res, dict) and res.get("ok"):
            return True, ""
        err = res.get("error") if isinstance(res, dict) else "unknown"
        # The time picker didn't actually take (read-back ≠ requested) → we deliberately did
        # NOT finalize, so nothing was scheduled at the wrong time. Tell the operator to set it
        # by hand, keeping the raw diagnostic for debugging.
        if isinstance(res, dict) and res.get("timeInputFound") and not res.get("timeVerified"):
            return False, f"เลือกเวลาในปฏิทิน TikTok ไม่ติด — ตั้งเวลาเองในหน้าต่าง [{err}]"
        # The calendar DAY silently missed (read-back ≠ requested) → we deliberately did NOT
        # finalize, so nothing was scheduled on the wrong (default/today) date. Ask the operator to
        # set the day by hand. [[tiktok-schedule-date-not-verified-lands-today]]
        if isinstance(res, dict) and res.get("scheduledSet") and res.get("dateVerified") is False:
            return False, f"เลือกวันที่ในปฏิทิน TikTok ไม่ติด — ตั้งวันเองในหน้าต่าง [{err}]"
        return False, str(err)

    async def _force_ui_language(self, conn: _Conn, session: str) -> None:
        """Pin the TikTok Studio UI language for this session BEFORE the first navigation, so the
        upload/post editor renders in the configured locale (English by default) — keeping the
        structural, EN-first selectors and step labels stable across accounts.

        Three layers, strongest first:
        1. TikTok's own language COOKIES (``i18next`` / ``tiktok_webapp_lang``) — CONFIRMED live as
           the persistent lever; setting them here OVERWRITES a stale non-English pair carried in a
           warm profile (an account added while the UI was Thai keeps a ``tiktok_webapp_lang=th-*``
           cookie), winning deterministically from ANY account language. Written via
           ``Network.setCookie`` (one call per cookie), NOT ``Storage.setCookies`` — that channel is
           reserved for the auth blob and must never re-fire on a warm session (the logout cause,
           [[tiktok-post-step-logout-cookie-overwrite]]). We only ever set the two language cookies,
           never a session cookie, so the live login is untouched.
        2. The ``Accept-Language`` request header (server-rendered locale on the first load).
        3. The JS locale override (``navigator.language`` / ``Intl``, which the time picker keys
           off). It persists for the target's lifetime, so a later reload/recovery navigate keeps it.

        Best-effort: a locale tweak must NEVER abort a publish, so every CDP error is swallowed.
        Disabled entirely when ``TIKTOK_UI_LOCALE`` is empty. [[tiktok-thai-ui-selectors]]"""
        if not TIKTOK_UI_LOCALE:
            return
        try:
            # Network.enable is required before setCookie / setExtraHTTPHeaders.
            await conn.cmd("Network.enable", session_id=session)
            if TIKTOK_UI_ACCEPT_LANGUAGE:
                await conn.cmd(
                    "Network.setExtraHTTPHeaders",
                    {"headers": {"Accept-Language": TIKTOK_UI_ACCEPT_LANGUAGE}},
                    session_id=session,
                )
            # 1) Persist via TikTok's own language cookies (never a session cookie).
            for name, value in TIKTOK_LANG_COOKIES.items():
                if value:
                    await conn.cmd(
                        "Network.setCookie",
                        {"name": name, "value": value, "domain": ".tiktok.com", "path": "/"},
                        session_id=session,
                    )
            # 3) JS locale override (Intl / time picker).
            await conn.cmd(
                "Emulation.setLocaleOverride", {"locale": TIKTOK_UI_LOCALE}, session_id=session
            )
        except CdpPublishError:
            pass

    # ---- Multi-channel Triple Live cast (in-page fake webcam, one TikTok account per channel) ----
    async def cast_channel(
        self,
        *,
        persist_profile: Path,
        live_origin: str,
        channel_key: str,
        hook_js: str,
        studio_js: str,
        driver_js: str,
        avatar: str = "",
        camera_label: str = "Live Camera",
        mic_label: str = "Live Microphone",
        badge_text: str = "",
        products: list | None = None,
        auto_go_live: bool = True,
        on_step: Callable[[str], Awaitable[None]] | None = None,
        timeout_s: float = 90.0,
    ) -> dict:
        """Cast ONE Triple Live channel into one TikTok account's Chrome via CDP: launch a
        debuggable Chrome on the account's warm persist profile, inject the live engine (hook +
        studio + shared driver + shim) into the MAIN world BEFORE TikTok's own scripts, pull the
        avatar over WHEP (signaling relayed through THIS process, so no page CORS / Private-Network
        -Access block), feed it as the fake camera, and auto-click เริ่ม LIVE with a per-channel
        avatar. On success the Chrome is LEFT OPEN (broadcasting) and tracked in
        ``self._casts[channel_key]``; on failure it is torn down. Mirrors warm_feed's launch flow.
        Still needs a TikTok account with LIVE-selling permission to actually broadcast."""
        profile = Path(persist_profile)
        await asyncio.to_thread(self._kill_stray_chrome_on_profile, profile)
        await self.cast_stop(channel_key)  # reclaim any previous cast on this channel
        scripts = [_STEALTH_JS, hook_js, studio_js, driver_js, _LIVE_CAST_SHIM_JS]
        last_err: Exception | None = None
        for _ in range(LAUNCH_ATTEMPTS):
            port = _free_port()
            proc = await asyncio.to_thread(self._launch, profile, port)
            try:
                ws_url = await self._browser_ws(port)
            except CdpPublishError as e:
                last_err = e
                await asyncio.to_thread(_kill_tree, proc)
                continue
            try:
                result = await self._cast_run(
                    ws_url, scripts, live_origin, avatar, camera_label, mic_label,
                    badge_text, products or [], auto_go_live, timeout_s, on_step,
                )
            except (OSError, websockets.WebSocketException, CdpPublishError) as e:
                last_err = e
                await asyncio.to_thread(_kill_tree, proc)
                continue
            if result.get("ok"):
                self._casts[channel_key] = (proc, profile)  # leave it broadcasting
            else:
                await asyncio.to_thread(_kill_tree, proc)
            return result
        return {"ok": False, "error": f"launch_failed: {last_err}"}

    async def _cast_run(
        self, ws_url: str, scripts: list[str], live_origin: str, avatar: str,
        camera_label: str, mic_label: str, badge_text: str, products: list,
        auto_go_live: bool, timeout_s: float,
        on_step: Callable[[str], Awaitable[None]] | None,
    ) -> dict:
        import httpx  # local: only the cast path needs an HTTP client in this module

        async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
            conn = _Conn(ws)
            session = await self._attach_page(conn)
            steps: list[tuple[str, dict]] = [
                ("Page.enable", {}),
                ("Emulation.setFocusEmulationEnabled", {"enabled": True}),
            ]
            for src in scripts:
                steps.append(("Page.addScriptToEvaluateOnNewDocument", {"source": src}))
            for method, params in steps:
                try:
                    await conn.cmd(method, params, session_id=session)
                except CdpPublishError:
                    pass
            await self._step(on_step, "🌐 เปิดหน้า TikTok LIVE Manager…")
            await conn.cmd("Page.navigate", {"url": _LIVE_STREAMER_DASH}, session_id=session)
            try:
                await conn.cmd("Page.bringToFront", session_id=session)
                await conn.cmd("Page.setWebLifecycleState", {"state": "active"}, session_id=session)
            except CdpPublishError:
                pass
            if not await self._cast_wait(
                conn, session, "window.__tbcast && window.__tbcast.ready === true", 30
            ):
                return {"ok": False, "error": "shim_not_ready (logged in to TikTok LIVE Manager?)"}
            opts = {
                "liveOrigin": live_origin, "avatar": avatar, "cameraLabel": camera_label,
                "micLabel": mic_label, "badgeText": badge_text, "products": products,
            }
            await self._eval(conn, session, f"window.__tbcast.start({json.dumps(opts)})")
            deadline = time.monotonic() + timeout_s
            sessionid: str | None = None
            went_live = False
            async with httpx.AsyncClient(timeout=15) as http:
                while time.monotonic() < deadline:
                    st = await self._eval(conn, session, "window.__tbcast.state()") or {}
                    sig = st.get("pendingSignal")
                    if sig and sig.get("sdp"):
                        body = {"sdp": sig["sdp"], "type": sig.get("type") or "offer"}
                        if avatar:
                            body["avatar"] = avatar
                        try:
                            resp = await http.post(live_origin.rstrip("/") + "/offer", json=body)
                            ans = resp.json()
                            sessionid = ans.get("sessionid") or ans.get("sessionId")
                            await self._eval(
                                conn, session,
                                f"window.__tbcast.answer({json.dumps(sig['id'])},"
                                f"{json.dumps(ans.get('sdp', ''))},{json.dumps(sessionid or '')})",
                            )
                        except Exception as e:  # noqa: BLE001 — surface the signaling failure
                            await self._eval(
                                conn, session,
                                f"window.__tbcast.signalError({json.dumps(sig['id'])},{json.dumps(str(e))})",
                            )
                            return {"ok": False, "error": f"offer_failed: {e}"}
                    gl = st.get("golive")
                    if gl and gl.get("done"):
                        res = gl.get("result") or {}
                        res.setdefault("sessionid", sessionid)
                        return res
                    stage = st.get("studioStage") or ""
                    if not went_live and stage in ("streaming", "ready"):
                        if not auto_go_live:
                            return {"ok": True, "started": False, "sessionid": sessionid,
                                    "note": "studio_only"}
                        went_live = True
                        await self._step(on_step, "🔴 กำลังกดเริ่มไลฟ์…")
                        drv = {"cameraLabel": camera_label, "micLabel": mic_label}
                        await self._eval(conn, session, f"window.__tbcast.goLive({json.dumps(drv)})")
                    await asyncio.sleep(0.6)
            return {"ok": False, "error": "timeout", "sessionid": sessionid}

    async def _cast_wait(self, conn: _Conn, session: str, expression: str, timeout_s: float) -> bool:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            try:
                if await self._eval(conn, session, expression):
                    return True
            except CdpPublishError:
                pass
            await asyncio.sleep(0.5)
        return False

    async def cast_stop(self, channel_key: str) -> bool:
        """Tear down a channel's broadcasting Chrome (ends that TikTok live). True if one was open."""
        entry = self._casts.pop(channel_key, None)
        if not entry:
            return False
        proc, _profile = entry
        await asyncio.to_thread(_kill_tree, proc)
        return True

    def cast_active(self) -> list[str]:
        """channel_keys currently broadcasting (a tracked Chrome is open)."""
        return [k for k, (proc, _p) in self._casts.items() if proc.poll() is None]

    async def _attach_page(self, conn: _Conn) -> str:
        deadline = time.monotonic() + ATTACH_TIMEOUT_S
        while time.monotonic() < deadline:
            infos = (await conn.cmd("Target.getTargets")).get("targetInfos", [])
            pages = [t for t in infos if t.get("type") == "page"]
            page = pages[0] if pages else None
            if page:
                # Reap any EXTRA page targets before driving the first one. The publish profile
                # is REUSED per post and torn down with an unclean force-kill (never
                # Browser.close), so a relaunch reopens it "crashed" and Chrome restores the
                # prior session's tab(s) ALONGSIDE the fresh command-line about:blank — leaving a
                # stray blank beside the upload tab that then re-saves into the profile and piles
                # up one-per-post. Closing the siblings here guarantees exactly ONE driven tab and
                # breaks that accumulation ratchet. [[tiktok-publish-blank-tab-accumulation]]
                for extra in pages[1:]:
                    try:
                        await conn.cmd("Target.closeTarget", {"targetId": extra["targetId"]})
                    except CdpPublishError:
                        pass
                attached = await conn.cmd(
                    "Target.attachToTarget", {"targetId": page["targetId"], "flatten": True}
                )
                sid = attached.get("sessionId")
                if sid:
                    return sid
            await asyncio.sleep(0.3)
        raise CdpPublishError("no page target to drive")

    async def _is_on_login_page(self, conn: _Conn, session: str) -> bool:
        """True when TikTok bounced the upload page to its /login screen — i.e. the session
        driving this profile is dead. A logged-out attempt at /tiktokstudio/upload redirects to
        ``tiktok.com/login?redirect_url=...tiktokstudio%2Fupload``, so the live document URL
        carries ``/login``. A benign DOM/eval miss reports "not logged out" (we then fall through
        to the normal file-input wait); a dropped DevTools socket is left to propagate to the
        caller's connection handler. [[tiktok-post-step-logout-cookie-overwrite]]"""
        try:
            url = await self._eval(conn, session, "location.href")
        except CdpPublishError:
            return False
        return isinstance(url, str) and "/login" in url

    async def _recover_session_if_logged_out(
        self, conn: _Conn, session: str, cookies: list[dict], *, inject_cookies: bool
    ) -> bool:
        """If a warm profile bounced the upload page to /login, inject the saved cookie blob and
        reload — recovering a freshly-added account whose sessionid never flushed to the profile's
        disk, or an expired warm session. Returns True iff a recovery injection happened (the
        caller then re-harvests the now-live cookies).

        Scope is deliberately the WARM path only (``inject_cookies`` False, i.e. the blob hasn't
        been tried this attempt): a cookie-only account already injected its blob at the start, so
        a /login there means the blob ITSELF is dead and re-injecting is pointless. Keeps the L1
        guarantee intact — the blob is only ever applied AFTER we can see the live session is gone,
        so it never clobbers a healthy session. [[tiktok-post-step-logout-cookie-overwrite]]"""
        if not cookies or inject_cookies:
            return False
        if not await self._is_on_login_page(conn, session):
            return False
        try:
            await conn.cmd("Storage.setCookies", {"cookies": cookies})
        except CdpPublishError:
            return False
        # Re-navigate to the upload page now that the session cookies are live.
        await self._clear_draft_storage(conn, session)
        return True

    async def _check_throttled(self, conn: _Conn, session: str) -> None:
        """Raise :class:`CdpThrottleError` iff TikTok is showing its "Too many uploading
        attempts. Try again later." rate-limit toast. A best-effort probe: an unreadable page
        is treated as "not throttled" (never raises anything but the throttle). Callers put this
        at the points where a throttle would otherwise be mistaken for a stall / generic miss
        and (harmfully) auto-retried. [[tiktok-too-many-uploading-attempts-rate-limit]]"""
        try:
            hit = await self._eval(conn, session, _THROTTLE_JS)
        except CdpPublishError:
            return
        if hit:
            raise CdpThrottleError(THROTTLE_MESSAGE)

    async def _check_edge_blocked(self, conn: _Conn, session: str) -> None:
        """Raise :class:`CdpEdgeBlockError` iff Akamai served its "Access Denied" page instead of
        TikTok. Paired with :meth:`_check_throttled` at the same call sites because it fails the
        same way — silently, and looking exactly like a slow page — but needs the opposite advice
        (wait for the edge to cool off, not for an upload quota). Best-effort: an unreadable page
        is treated as not blocked."""
        try:
            hit = await self._eval(conn, session, _EDGE_BLOCK_JS)
        except CdpPublishError:
            return
        if isinstance(hit, dict) and hit.get("blocked"):
            # the Reference id is the only thing a TikTok/Akamai support ticket can act on
            log.warning("Akamai edge block at %s (%s)", hit.get("url"), hit.get("ref") or "no ref")
            raise CdpEdgeBlockError(EDGE_BLOCK_MESSAGE)

    async def _upload_error(self, conn: _Conn, session: str) -> dict:
        """Read TikTok Studio's "Something went wrong / Retry" uploader-failure state.
        Returns the JS payload ``{error, hasRetry?, x?, y?}`` — ``{"error": False}`` when the
        page is fine or unreadable. Never raises."""
        try:
            res = await self._eval(conn, session, _UPLOAD_ERROR_JS)
        except CdpPublishError:
            return {"error": False}
        return res if isinstance(res, dict) else {"error": False}

    async def _recover_upload_error(
        self,
        conn: _Conn,
        session: str,
        on_step: Callable[[str], Awaitable[None]] | None,
        attempt: int,
    ) -> tuple[bool, bool]:
        """ONE recovery pass on the "Something went wrong" uploader screen. Returns
        ``(acted, ok)``: ``acted`` False when no error screen is up (nothing to do); when it IS
        up, click TikTok's own Retry on the first pass (a TRUSTED CDP mouse click) else reload the
        upload page, then report whether the screen cleared. A reload only ever re-requests the
        SAME empty uploader (nothing is uploaded at this stage), so it can't double-post.
        Best-effort; never raises. [[tiktok-something-went-wrong-upload-retry]]"""
        err = await self._upload_error(conn, session)
        if not err.get("error"):
            return False, True
        if attempt == 1:
            await self._step(on_step, "⚠️ TikTok ขึ้น ‘Something went wrong’ ที่หน้าอัปโหลด — กำลังลองแก้ให้…")
        clicked = False
        # Prefer TikTok's own Retry (first pass) — a trusted click at its centre.
        if attempt == 1 and err.get("hasRetry") and err.get("x") is not None:
            await self._step(on_step, "↻ กด Retry…")
            try:
                for kind in ("mousePressed", "mouseReleased"):
                    await conn.cmd(
                        "Input.dispatchMouseEvent",
                        {"type": kind, "x": err["x"], "y": err["y"],
                         "button": "left", "clickCount": 1},
                        session_id=session,
                    )
                clicked = True
            except CdpPublishError:
                pass
        if not clicked:  # no Retry located, or Retry already didn't fix it → full reload
            await self._step(on_step, "🔄 รีโหลดหน้าอัปโหลด TikTok…")
            try:
                await conn.cmd("Page.navigate", {"url": TIKTOK_UPLOAD_URL}, session_id=session)
            except CdpPublishError:
                pass
        # Back off (jittered) so we don't hammer a throttling server, then re-check.
        await asyncio.sleep(UPLOAD_ERROR_BACKOFF_S + random.uniform(0.0, 1.5))
        ok = not (await self._upload_error(conn, session)).get("error")
        if ok:
            await self._step(on_step, "✅ หน้าอัปโหลดกลับมาปกติแล้ว")
        return True, ok

    async def _wait_file_input(
        self,
        conn: _Conn,
        session: str,
        on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> int | None:
        """Wait for the upload dropzone's file input to mount. If TikTok's "Something went wrong"
        screen shows instead, recover it in place (Retry/reload, bounded by
        :data:`UPLOAD_ERROR_RETRIES`) and keep waiting — a freshly-recovered page is granted
        :data:`UPLOAD_ERROR_REMOUNT_S` more to render. Returns the input's nodeId, or ``None`` on
        timeout / a persistent error screen (the caller distinguishes the two for its message).
        Raises :class:`CdpThrottleError` immediately if TikTok's "Too many uploading attempts"
        rate-limit toast is showing — that must ABORT (not retry). Probed every poll (even when
        the input IS present) since the throttle toast can co-exist with the uploader."""
        deadline = time.monotonic() + STAGE_TIMEOUT_S
        recoveries = 0
        last_error_check = 0.0
        while time.monotonic() < deadline:
            # Rate-limit toast → abort now (retrying only extends the block). Checked BEFORE the
            # input lookup so a throttle that co-exists with a present dropzone still aborts.
            await self._check_throttled(conn, session)
            try:
                doc = await conn.cmd("DOM.getDocument", {"depth": 0}, session_id=session)
                root = doc.get("root", {}).get("nodeId")
                if root:
                    qs = await conn.cmd(
                        "DOM.querySelector",
                        {"nodeId": root, "selector": FILE_INPUT_SEL},
                        session_id=session,
                    )
                    node = qs.get("nodeId")
                    if node:
                        return node
            except CdpPublishError:
                pass  # DOM not ready / mid-navigation — keep polling
            # No input yet — if the uploader is showing "Something went wrong", recover it.
            now = time.monotonic()
            if recoveries < UPLOAD_ERROR_RETRIES and now - last_error_check >= UPLOAD_ERROR_CHECK_EVERY_S:
                last_error_check = now
                acted, ok = await self._recover_upload_error(conn, session, on_step, recoveries + 1)
                if acted:
                    recoveries += 1
                    if not ok and recoveries >= UPLOAD_ERROR_RETRIES:
                        return None  # persistent error after every retry — stop early
                    # Give the recovered/reloading page time to mount the input.
                    deadline = max(deadline, time.monotonic() + UPLOAD_ERROR_REMOUNT_S)
            await asyncio.sleep(POLL_S)
        # Timed out. Before reporting the generic "upload page never loaded", ask WHY: an Akamai
        # edge block serves a bare "Access Denied" instead of TikTok, so the dropzone could never
        # have mounted and the operator needs "wait for the edge to cool off", not "try again".
        # Checked HERE and not in the poll: the block is decided at navigation and does not
        # change while we wait, so one probe on the failure path is enough — and the loop stays
        # a pure DOM poll. [[tiktok-studio-ui-language-is-account-bound]]
        await self._check_edge_blocked(conn, session)
        return None

    async def _clear_draft_storage(self, conn: _Conn, session: str) -> None:
        """Remove TikTok's client-side autosaved draft so its "A video you were editing
        wasn't saved — Continue editing? / Discard this post?" recovery never mounts to
        block the dropzone. The draft (video + metadata) lives in the upload origin's
        IndexedDB, so we WIPE that store directly via CDP instead of clicking the Discard
        button (which TikTok re-pops a confirm modal for and which kept re-appearing).
        ``Storage.clearDataForOrigin`` is browser-level (no session, like ``setCookies``)
        and we list only ``indexeddb`` + caches — NEVER ``cookies``/``local_storage`` — so
        the injected login session survives. Then reload the upload page so it mounts
        against the now-empty store. Best-effort; never raises.

        MEASURED 2026-11-11 (Chrome 157, Chromium 148): sent like this, on the BROWSER target,
        Chrome refuses it ("Internal error") and clears NOTHING — the reload is all that runs. Do
        not "fix" it by sending it on the page session: there it works, and wipes EVERY database
        of the origin, among them ``secure-store`` (TikTok's security-sdk request-signing key,
        ``security-sdk/s_sdk_sign_data_key/tt_fetch``, made at sign-in), ``idv-sdk`` and
        ``localforage`` (``fbv_check_result``) — a signed-in session that loses its key looks
        like stolen cookies. The draft is the ``web_creation_draft`` database alone.
        [[tiktok-verify-every-post-session-cookies]]"""
        try:
            await conn.cmd(
                "Storage.clearDataForOrigin",
                {
                    "origin": TIKTOK_ORIGIN,
                    "storageTypes": "indexeddb,cache_storage,service_workers",
                },
            )
        except CdpPublishError:
            pass
        try:
            await conn.cmd("Page.navigate", {"url": TIKTOK_UPLOAD_URL}, session_id=session)
            await asyncio.sleep(1.0)
        except CdpPublishError:
            pass

    async def _dismiss_draft(self, conn: _Conn, session: str) -> bool:
        """Discard TikTok's leftover draft so it doesn't conflict with the fresh upload
        (which leaves the dropzone spinning). Three escalating tactics, because a synthetic
        click was LIVE-VERIFIED to leave the 'Discard this post?' confirm OPEN (and on a
        wedged React page even a REAL mouse click does nothing):
        1. `_DISMISS_DRAFT_JS` — synthetic clicks every visible Discard (fast common case).
        2. If that reports stuck (1), a TRUSTED CDP mouse click at the button's center.
        3. If STILL stuck, RELOAD the upload page (the page is wedged — only a fresh load
           revives it) and retry once.
        Best-effort; never raises; returns True iff fully discarded (False = no draft, or
        couldn't clear — the later upload wait surfaces a real conflict)."""
        for attempt in range(2):
            try:
                code = await self._eval(conn, session, _DISMISS_DRAFT_JS, await_promise=True)
            except CdpPublishError:
                return False
            if code == 2:
                return True          # synthetic clicks cleared it
            if code == 0:
                return False         # no leftover draft (clean page)
            # code == 1: a Discard is up but synthetic clicks won't clear it.
            try:
                if await self._click_discard_trusted(conn, session):
                    return True
            except CdpPublishError:
                pass
            if attempt == 0:         # wedged — reload to a clean upload and try once more
                try:
                    await conn.cmd(
                        "Page.navigate", {"url": TIKTOK_UPLOAD_URL}, session_id=session
                    )
                    await asyncio.sleep(1.5)
                except CdpPublishError:
                    return False
        return False

    async def _click_discard_trusted(self, conn: _Conn, session: str) -> bool:
        """Click the leftover-draft Discard via a TRUSTED CDP mouse click at the button's
        center — real ``isTrusted`` events the confirm modal can't ignore. Loops to cover
        the banner -> confirm-modal two-step. Returns whether the Discard is gone after."""
        for _ in range(4):
            coords = await self._eval(conn, session, _DISCARD_COORDS_JS)
            if not (isinstance(coords, dict) and coords.get("found")):
                return True          # no Discard visible = cleared
            x, y = coords.get("x"), coords.get("y")
            for kind in ("mousePressed", "mouseReleased"):
                await conn.cmd(
                    "Input.dispatchMouseEvent",
                    {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1},
                    session_id=session,
                )
            await asyncio.sleep(0.5)
        coords = await self._eval(conn, session, _DISCARD_COORDS_JS)
        return not (isinstance(coords, dict) and coords.get("found"))

    async def _editor_ready(self, conn: _Conn, session: str) -> bool:
        """Whether TikTok's post editor form (the caption Draft.js box) is rendered and
        visible — the signal that the clip was INGESTED. Best-effort: a mid-navigation /
        unreadable page counts as not-ready (swallows :class:`CdpPublishError`, but lets a
        socket drop propagate so the caller's STAGED-vs-FAILED logic still applies)."""
        try:
            return bool(await self._eval(conn, session, _EDITOR_READY_JS))
        except CdpPublishError:
            return False

    async def _upload_progress(
        self, conn: _Conn, session: str, total_bytes: int = 0, base_bytes: float = 0.0
    ) -> tuple[float, float]:
        """``(measure, percent)`` for the clip upload. ``measure`` is a monotonically-rising
        number whose UNIT is irrelevant — the caller only compares successive readings to answer
        "did it advance?". ``percent`` is 0-100 for display, or ``-1`` when unknown. Both are
        ``-1`` when nothing at all is readable.

        GROUND TRUTH FIRST: :data:`_NET_PROBE_JS` wraps ``XMLHttpRequest`` and records
        ``xhr.upload``'s own progress events, so ``upBytes`` is the count of bytes the BROWSER
        says it has sent. That cannot be invalidated by a markup change, unlike scraping "37%"
        off the page. A request merely being in flight also counts as advancing — a request
        outstanding IS progress, by definition.

        The percentage is ``(upBytes - base_bytes)`` ÷ ``total_bytes`` — the clip's size on disk,
        which the caller knows — NOT the probe's per-request loaded/total. LIVE-VERIFIED
        2026-07-30: TikTok chunks the upload at ~1 MiB per XHR, so a single request's ratio is a
        chunk's ratio and reads ~100% throughout. ``base_bytes`` is the cumulative count taken
        just BEFORE the clip was attached, because the page has already uploaded megabytes of
        telemetry by then (LIVE: ~3 MB before our clip started) — without subtracting it the
        ratio is nonsense. Anything that still lands outside 0-100 is reported as unknown rather
        than shown, and without ``total_bytes`` no percentage is claimed at all.

        Falls back to the DOM percentage (:data:`_UPLOAD_PROGRESS_JS`) only when the probe isn't
        installed — LIVE-VERIFIED that TikTok Studio renders no "NN%" at all, so that fallback is
        expected to find nothing; it exists only so an older/instrumentation-blocked page behaves
        as it used to. Pure read-back; never raises."""
        net = await self._net_state(conn, session)
        if net:
            sent = float(net.get("upBytes") or 0)
            if sent > 0:
                pct = -1.0
                if total_bytes > 0:
                    ratio = (sent - base_bytes) / total_bytes * 100.0
                    # Concurrent telemetry still inflates this a little, so only a plausible
                    # reading is shown; an implausible one is reported as unknown, never faked.
                    if 0.0 <= ratio <= 100.0:
                        pct = ratio
                return sent, pct
            # Nothing uploaded yet, but an outstanding / just-completed request is real activity.
            if int(net.get("inflight") or 0) > 0:
                return float(net.get("done") or 0) + 0.5, -1.0
        try:
            res = await self._eval(conn, session, _UPLOAD_PROGRESS_JS)
        except CdpPublishError:
            return -1.0, -1.0
        if isinstance(res, dict) and res.get("has"):
            try:
                pct = float(res.get("pct", -1))
            except (TypeError, ValueError):
                return -1.0, -1.0
            return pct, pct
        return -1.0, -1.0

    async def _wait_upload_accepted(
        self,
        conn: _Conn,
        session: str,
        timeout: float = UPLOAD_ACCEPT_TIMEOUT_S,
        on_step: Callable[[str], Awaitable[None]] | None = None,
        total_bytes: int = 0,
        base_bytes: float = 0.0,
    ) -> str:
        """Wait for TikTok to INGEST the attached clip. Returns one of:

        - ``"accepted"`` — the post editor form rendered (the caption Draft.js box is a
          stronger gate than the Post button alone, which appears in a skeleton first), so
          step 2+ (caption / product / toggles) don't fire into a half-rendered page;
        - ``"error"`` — TikTok threw its generic "Something went wrong / Retry" boundary AFTER
          the clip was attached (a transient blip). Returned FAST — the moment it's detected —
          so the caller can Retry/reload + RE-ATTACH instead of polling a caption selector that
          will never appear until the timeout. [[tiktok-something-went-wrong-upload-retry]]
        - ``"stalled"`` — neither appeared, and the upload stopped making progress.

        SLOW-NET: the deadline is PROGRESS-AWARE. Every time TikTok's uploader percentage
        ADVANCES, the deadline is pushed to ``now + UPLOAD_PROGRESS_GRACE_S`` (bounded by
        ``UPLOAD_ACCEPT_HARD_CAP_S``), so a large clip on a slow line is waited out instead of
        being called a stall (operator: "ถ้าเน็ตช้า ก็อยากให้รอไปเลย"). Progress that STOPS
        advancing gets no further extension, so a frozen upload still ends at the ordinary
        deadline rather than idling to the cap — and a page with no readable percentage behaves
        exactly as before."""
        started = time.monotonic()
        deadline = started + timeout
        hard_cap = started + max(timeout, UPLOAD_ACCEPT_HARD_CAP_S)
        best_measure = -1.0
        narrated = -1.0
        while time.monotonic() < deadline:
            if await self._editor_ready(conn, session):
                return "accepted"
            # Editor not up yet — bail FAST if the uploader threw "Something went wrong", so we
            # don't burn the whole window staring at a frozen error screen.
            if (await self._upload_error(conn, session)).get("error"):
                return "error"
            measure, pct = await self._upload_progress(
                conn, session, total_bytes, base_bytes
            )
            if measure > best_measure:
                best_measure = measure
                # EXTEND only — never shrink. `max(deadline, …)` matters because the grace window
                # is shorter than the base timeout, so a naive assignment would have made an
                # upload that froze one second in time out SOONER than it used to.
                deadline = min(hard_cap, max(deadline, time.monotonic() + UPLOAD_PROGRESS_GRACE_S))
                # Narrate in coarse steps so a slow upload visibly LOOKS alive in the log instead
                # of sitting silent until it either lands or is declared stalled. Only a real
                # percentage is shown; when only the raw advance measure is known, say so plainly
                # rather than printing a byte count as if it were a percent.
                if pct >= 0 and (pct - narrated >= 10 or narrated < 0):
                    narrated = pct
                    await self._step(on_step, f"📎 กำลังอัปโหลดคลิป… {int(pct)}% (เน็ตช้ารอได้)")
                elif pct < 0 and narrated < 0:
                    narrated = 0.0
                    await self._step(on_step, "📎 กำลังอัปโหลดคลิป… (เน็ตช้ารอได้)")
            await asyncio.sleep(POLL_S)
        return "stalled"

    async def _await_ingest_ready(
        self, conn: _Conn, session: str
    ) -> tuple[str, int | None]:
        """After clearing a post-attach "Something went wrong" boundary, wait (bounded by
        :data:`UPLOAD_ERROR_REMOUNT_S`) for the page to settle into one of:

        - ``("accepted", None)`` — the editor came back (a Retry click preserved the attached
          clip, so nothing needs re-uploading);
        - ``("reattach", nodeId)`` — a fresh EMPTY dropzone is back (the recovery reset the
          uploader), so the caller must RE-SELECT the file into ``nodeId``;
        - ``("stalled", None)`` — neither appeared in time.

        Best-effort; never raises :class:`CdpPublishError`."""
        deadline = time.monotonic() + UPLOAD_ERROR_REMOUNT_S
        while time.monotonic() < deadline:
            if await self._editor_ready(conn, session):
                return "accepted", None
            try:
                doc = await conn.cmd("DOM.getDocument", {"depth": 0}, session_id=session)
                root = doc.get("root", {}).get("nodeId")
                if root:
                    qs = await conn.cmd(
                        "DOM.querySelector",
                        {"nodeId": root, "selector": FILE_INPUT_SEL},
                        session_id=session,
                    )
                    if qs.get("nodeId"):
                        return "reattach", qs.get("nodeId")
            except CdpPublishError:
                pass  # DOM not ready / mid-navigation — keep polling
            await asyncio.sleep(POLL_S)
        return "stalled", None

    async def _stage_ingest(
        self,
        conn: _Conn,
        session: str,
        node: int,
        media_path: Path,
        on_step: Callable[[str], Awaitable[None]] | None = None,
    ) -> bool:
        """Attach the clip and wait for TikTok to ingest it, recovering the "Something went
        wrong" boundary that can replace the uploader AFTER the attach. On that boundary,
        click TikTok's own Retry (then reload) and RE-ATTACH the clip — a bare reload drops
        the selected file, so a plain retry would stall forever — bounded by
        :data:`UPLOAD_ERROR_RETRIES`. Returns ``True`` once the editor renders, ``False`` on a
        genuine stall (the caller maps that to a FAILED / re-stageable leg). Raises
        :class:`CdpThrottleError` if TikTok's rate-limit toast shows (must ABORT, never retry).
        [[tiktok-something-went-wrong-upload-retry]]"""
        for ingest_try in range(UPLOAD_ERROR_RETRIES + 1):
            await self._step(on_step, "📎 กำลังอัปโหลดคลิป…")
            # Snapshot the page's cumulative upload counter BEFORE attaching: TikTok Studio
            # has already sent megabytes of telemetry by now (LIVE-MEASURED ~3 MB), so only
            # the DELTA from here is our clip. [[tiktok-slow-net-wait-while-progressing]]
            base_net = await self._net_state(conn, session)
            base_bytes = float(base_net.get("upBytes") or 0) if base_net else 0.0
            await conn.cmd(
                "DOM.setFileInputFiles",
                {"files": [str(media_path)], "nodeId": node},
                session_id=session,
            )
            # The clip's size on disk is what makes an honest percentage possible — the
            # browser reports bytes sent, and TikTok chunks the upload, so no per-request
            # ratio can stand in for it.
            try:
                clip_bytes = media_path.stat().st_size
            except OSError:
                clip_bytes = 0
            status = await self._wait_upload_accepted(
                conn, session, on_step=on_step, total_bytes=clip_bytes, base_bytes=base_bytes
            )
            if status == "accepted":
                return True
            # A rate-limit toast → ABORT now (retrying only extends the block).
            await self._check_throttled(conn, session)
            if status != "error" or ingest_try >= UPLOAD_ERROR_RETRIES:
                return False
            # "Something went wrong" AFTER the clip attached — clear it, then re-attach.
            await self._step(
                on_step, "⚠️ TikTok ขึ้น ‘Something went wrong’ หลังแนบคลิป — กำลังลองแก้ให้…"
            )
            await self._recover_upload_error(conn, session, on_step, ingest_try + 1)
            settle, new_node = await self._await_ingest_ready(conn, session)
            if settle == "accepted":
                return True  # Retry kept the file — the editor is back, no re-upload needed
            if settle != "reattach" or new_node is None:
                return False
            node = new_node  # fresh dropzone → loop re-selects the file
        return False
