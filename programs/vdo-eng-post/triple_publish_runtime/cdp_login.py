"""Capture a provider sign-in from a fresh, separate Chrome profile via CDP.

This is how a *normal* (non-incognito) browser window can hand us a brand-new
account — the way the desktop reference tools do it:

  launch Chrome with its OWN throwaway ``--user-data-dir`` and a
  ``--remote-debugging-port`` → the user signs in → read the cookies in plaintext
  over the Chrome DevTools Protocol (CDP).

CDP works on a custom profile even on Chrome 137+ (which removed
``--load-extension``) and with app-bound cookie encryption — Chrome itself serves
the cookies over the protocol, so there is nothing to decrypt and no extension to
side-load. Each capture uses a throwaway profile, so it always starts logged-out.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

import httpx
import websockets

from .chrome_clean_exit import HIDE_CRASH_RESTORE_BUBBLE, mark_exited_cleanly
from .chrome_window_icon import apply_async as _brand_chrome_window
from .launcher import popen_chrome
from .mac_chrome import MacChrome

log = logging.getLogger("triple_bot.cdp")

LAUNCH_TIMEOUT_S = 15  # Chrome to bring up its debug server (per attempt; off-screen path)
# A VISIBLE login waits MUCH longer for the debug endpoint. On AV-heavy / managed machines
# Chrome cold-starts behind an on-launch antivirus scan and can take far longer than 15s to
# expose DevTools; the old 15s ceiling treated those machines as broken, force-killed the
# window mid-login and relaunched (the "เด้งปิดแล้วเปิดใหม่" bug). A generous timeout costs
# nothing on a healthy machine (the endpoint answers in <1s there). The off-screen silent
# reconnect keeps the short ceiling — it must fail fast and fall back, no user is watching.
LAUNCH_TIMEOUT_VISIBLE_S = 40
LAUNCH_ATTEMPTS = 3  # retry with a fresh port if the debug server doesn't come up
LOGIN_TIMEOUT_S = 5 * 60  # the user to finish signing in
POLL_S = 2
# The profile nav (which carries the account @handle) renders a beat AFTER the
# session cookie appears, so the cosmetic name scrape retries briefly before
# giving up and falling back to a generic label. 8 attempts gives a provider that
# navigates first (account_nav, e.g. YouTube) time to load its page + app-config.
ACCOUNT_NAME_ATTEMPTS = 8
ACCOUNT_NAME_POLL_S = 1.0


def _default_accept_language(locale: str) -> str:
    """Derive an ``Accept-Language`` header value from a BCP-47 locale, so the header and the
    JS locale override never disagree. ``"en-US"`` → ``"en-US,en;q=0.9"``; ``""`` → ``""``."""
    locale = locale.strip()
    if not locale:
        return ""
    base = locale.split("-", 1)[0]
    return f"{locale};q=0.9" if base == locale else f"{locale},{base};q=0.9"


# Force TikTok's UI into ONE language (English by default) across BOTH the sign-in / add-account
# window (this module's `_drive`) and the server-side publish path (`cdp_publish` imports these).
# Keeps the structural, EN-first selectors and step labels stable no matter what locale the
# account defaults to. Set ``TRIPLE_TIKTOK_LOCALE=""`` to disable (keep the account's own
# default); a hard app-language saved on the account can still win (best-effort).
# Defined HERE (not in cdp_publish) because cdp_publish imports cdp_login, not vice-versa.
# [[tiktok-thai-ui-selectors]]
TIKTOK_UI_LOCALE = os.environ.get("TRIPLE_TIKTOK_LOCALE", "en-US").strip()
TIKTOK_UI_ACCEPT_LANGUAGE = (
    os.environ.get("TRIPLE_TIKTOK_ACCEPT_LANGUAGE", "").strip()
    or _default_accept_language(TIKTOK_UI_LOCALE)
)
# TikTok persists the chosen UI language in TWO cookies — CONFIRMED live on a signed-in account:
#   i18next=en             — the i18next/Starling translation library's active language (drives
#                            the actual UI strings)
#   tiktok_webapp_lang=en-GB — the web app's UI locale (echoed into ?lang= context fetches and the
#                            /en, /en-GB URL path)
# Setting these BEFORE the first load forces English DETERMINISTICALLY from ANY current account
# language, with no UI clicking and no flash — it's the exact lever TikTok's own
# "Settings > Language" toggle writes. The values are the proven-English pair; override per
# language via env (both en-GB and en render English — Studio labels are identical). An empty
# value skips that one cookie; the whole set is gated on TIKTOK_UI_LOCALE. [[tiktok-thai-ui-selectors]]
TIKTOK_LANG_COOKIES: dict[str, str] = {
    "i18next": os.environ.get("TRIPLE_TIKTOK_I18NEXT", "en").strip(),
    "tiktok_webapp_lang": os.environ.get("TRIPLE_TIKTOK_WEBAPP_LANG", "en-GB").strip(),
}
# TikTok mints the session over XHR WITHOUT a full page reload, so the page's initial SSR state
# (__UNIVERSAL_DATA_FOR_REHYDRATION__) and SIGI_STATE still describe the logged-OUT render — the
# @handle read finds no uniqueId and the row falls to the generic label. Forcing ONE reload AFTER
# the session cookie appears re-fetches SSR WITH the cookie, embedding the logged-in user's
# uniqueId; this settle lets the reloaded document parse before the read loop (which still retries
# ACCOUNT_NAME_ATTEMPTS× for slow loads). [[tiktok-account-shows-generic-label]]
ACCOUNT_NAME_RELOAD_SETTLE_S = 2.0
ACCOUNT_NAME_NAV_SETTLE_S = 1.5  # let an account_nav page begin loading before the first read
# After forcing a labs session re-mint (remint_session), let NextAuth rotate the
# session-token cookie to disk before we re-read it. [[flow-refresh-false-expired-401-probe]]
REMINT_SETTLE_S = 1.5
# The persisted session-token is on disk from the FIRST poll, so the signed-in check fires
# before labs.google's page context is ready. The re-mint loop (_remint_labs_session) polls
# the session once per REMINT_RETRY_S: drive home → read the stale token → press "Sign in with
# Google" → wait for Google's OAuth hop to land a DIFFERENT token. That hop is a full redirect
# chain (form POST → accounts.google.com → callback → landing), a few seconds on a warm SSO, so
# the budget covers it with room: 12 × 1.5 s = 18 s, still well under
# SILENT_RECONNECT_TIMEOUT_S. Polls spent parked on Google's sign-in form in a VISIBLE window
# do not count — a human is typing there. [[flow-refresh-cannot-escape-a-stale-session-token]]
REMINT_ATTEMPTS = 12
REMINT_RETRY_S = 1.5
# How often _await_login may drive the tab back to the provider origin once the identity
# provider's SSO cookie is live but ours still isn't (ProviderLogin.sso_domain). NOT every poll:
# a navigation fired in the middle of the OAuth redirect chain would cancel the very hop that is
# about to set our cookie, and we would bounce forever.
SSO_HOME_NAV_EVERY_S = 4.0
# Cookie names that mean a real Google ACCOUNT session is live in this browser profile (as
# opposed to a per-product cookie). Shared by the on-disk probe and the live CDP read so the two
# can't drift apart.
_GOOGLE_SSO_NAMES = frozenset({"SID", "HSID", "SSID", "__Secure-1PSID", "__Secure-3PSID"})
# In-page READ of labs.google's NextAuth session: ``{host, token}`` where ``token`` is the
# access token the session currently wraps ("" for no session, null when the read could not
# run). The caller compares two reads to PROVE a re-mint happened.
#
# This used to return ``r.ok`` and the caller took a 2xx as "re-minted". Measured on the
# operator's own jar 2026-09-17 and again 2026-09-21: /fx/api/auth/session answers 200 and
# rotates the session-token COOKIE on every read, but hands back the SAME access_token every
# time — it REPORTS the session, it never mints one. So "the fetch landed" proved nothing, and
# every Refresh since 09-17 harvested a rotated cookie around the same dead token (aisandbox
# 401 on all 122 probes after the last 200). The only thing that mints is the OAuth round-trip
# behind the "Sign in with Google" button on /fx/api/auth/signin, which the caller now presses.
# [[flow-refresh-cannot-escape-a-stale-session-token]]
_REMINT_JS = (
    "(async()=>{var h=location.hostname;try{"
    # The fetch is SAME-ORIGIN by design (credentials ride along), so it only means anything on
    # labs.google. Since the 2026-09-05 move the tab can be sitting on flow.google.com, where
    # this path is the SPA's catch-all: it answers 200 with HTML. Refuse off-origin so the caller
    # keeps waiting for (or driving) the labs tab. [[flow-ui-moved-to-flow-google-com-mint-has-no-page]]
    "if(h.indexOf('labs.google')<0)return {host:h,token:null};"
    "const r=await fetch('/fx/api/auth/session',{credentials:'include',cache:'no-store'});"
    "if(!r.ok)return {host:h,token:null,status:r.status};"
    "const j=await r.json();"
    "return {host:h,token:(j&&j.access_token)||''};"
    "}catch(e){return {host:h,token:null,err:String(e)};}})()"
)
# Hosts where Google itself asks the human for credentials. While the tab sits here the re-mint
# loop must neither navigate (that cancels the sign-in the human is typing into) nor spend its
# budget (a visible window waits for the human until the sign-in deadline instead).
_GOOGLE_SIGNIN_HOSTS: tuple[str, ...] = ("accounts.google.com",)


def is_google_signin_host(host: str) -> bool:
    """True when ``host`` is one of Google's own sign-in hosts (see _GOOGLE_SIGNIN_HOSTS)."""
    h = (host or "").lower()
    return any(h == g or h.endswith("." + g) for g in _GOOGLE_SIGNIN_HOSTS)


def remint_probe(value) -> tuple[str, str | None]:
    """Normalise a ``_REMINT_JS`` result into ``(host, token)``. Anything that is not the
    object the script returns (an eval that could not attach → None) reads as an unknown host
    with no token, so the loop treats it like an off-origin poll."""
    if not isinstance(value, dict):
        return "", None
    host = str(value.get("host") or "")
    token = value.get("token")
    return host, (str(token) if isinstance(token, str) else None)
# Silent reconnect uses a PERSISTENT profile that's already signed into the Google
# account, so re-establishing the labs session is just an automatic OAuth redirect —
# it returns the session cookie within seconds. A short ceiling keeps a dead-Google-
# session case (which would sit on an interactive sign-in we can't drive) from hanging:
# we time out and the caller falls back to a visible login.
SILENT_RECONNECT_TIMEOUT_S = 45
# ...and a tab that settles on Google's sign-in form says so sooner: an off-screen window there
# has no human to type into it. Launched at ServiceLogin, a live session leaves that host for
# flow.google.com in about a second (measured 2026-11-02), so this is generous for slow machines.
OFFSCREEN_SIGNIN_GIVEUP_S = 15
# Is the tab a SIGNED-IN flow.google.com page? The marker LabsClient reads off the same document,
# checked on Flow's own host: Google's sign-in page carries an SNlM0e too (see flow_rpc).
_FLOW_SIGNED_IN_JS = (
    "(function(){if(location.hostname!=='flow.google.com'||document.readyState!=='complete')"
    "return false;var d=document.documentElement;"
    "return !!d&&d.innerHTML.indexOf('\"SNlM0e\":\"')>=0;})()"
)
# Is the tab SIGNED IN to Shopee's affiliate site? Shopee's own answer, not the cookie: a persistent
# profile keeps SPC_ST after Shopee has dropped the session (MEASURED 2026-12-05: the profile API
# said code 30002 "cookie incorrect" to a jar holding SPC_ST), and the connect window "succeeded" on
# that dead cookie in a second, before the affiliate page had bounced to the login screen. The same
# request shopee_auth.fetch_account_profile makes, from the page, with a cap on a hung reply.
_SHOPEE_SIGNED_IN_JS = (
    "(async function(){if(location.hostname!=='affiliate.shopee.co.th')return false;"
    "var c=new AbortController();var t=setTimeout(function(){c.abort();},6000);"
    "try{var r=await fetch('/api/v3/user/profile',{credentials:'include',signal:c.signal,"
    "headers:{'Accept':'application/json'}});if(!r.ok)return false;var j=await r.json();"
    "return !!j&&j.code===0&&!!j.data&&typeof j.data==='object';}"
    "catch(e){return false;}finally{clearTimeout(t);}})()"
)
# Per-account persistent profile dir prefix (kept across runs, unlike login-* which
# _sweep_stale reclaims). Holds the signed-in Google session so reconnects need no login.
PERSIST_PREFIX = "persist-"


def persist_profile_dir(profiles_root: Path, provider: str, profile_key: str) -> Path:
    """The persistent profile dir :class:`CdpLogin` keeps for ``provider`` + ``profile_key``
    under a login-profiles root. Module level so a caller can find one under ANOTHER app
    profile's root (Shopee's login moving to the profile that holds it) by the very same name."""
    safe = re.sub(r"[^A-Za-z0-9_-]", "", str(profile_key or ""))[:40] or "default"
    return Path(profiles_root) / f"{PERSIST_PREFIX}{provider}-{safe}"


def _query_cookie_store(user_data_dir: Path, sql: str, params: tuple = ()) -> list[tuple] | None:
    """Rows of ``sql`` against a Chrome user-data-dir's on-disk cookie store, with no Chrome
    started: [] when it has no store, None when the store is there but could not be read.

    Reads a COPY: Chrome may hold a write lock on the live store. The copy briefly holds the
    profile's real (encrypted) cookie values, so it is an OS-unique, user-scoped mkstemp path,
    removed straight after. [[flow-refresh-pops-login-profile-id-desync]]"""
    db = Path(user_data_dir) / "Default" / "Network" / "Cookies"
    if not db.exists():
        return []
    fd, tmp_path = tempfile.mkstemp(suffix=".sqlite", prefix="tb-ckprobe-")
    os.close(fd)
    tmp = Path(tmp_path)
    try:
        shutil.copy2(db, tmp)
        con = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
        try:
            return con.execute(sql, params).fetchall()
        finally:
            con.close()
    except Exception:
        return None
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def _chrome_now_us() -> int:
    """Now as Chrome's ``expires_utc``: microseconds since 1601-01-01."""
    return int((time.time() + 11644473600) * 1_000_000)


def profile_has_live_cookie(user_data_dir: Path, host: str, name: str) -> bool | None:
    """Whether a Chrome user-data-dir's cookie store holds a date-valid, non-empty cookie
    ``name`` for ``host`` or a subdomain of it. False without a store; None when it cannot be
    read (cannot tell). For a session that is a login only once signed in — Shopee's SPC_ST —
    this is what tells a profile that logged in from one that merely opened the login window
    (``capture_persistent`` keeps the profile either way). [[shopee-signed-in-cookie-is-spc-st]]"""
    rows = _query_cookie_store(
        user_data_dir,
        "select host_key, expires_utc, "
        "length(coalesce(value, '')) + length(coalesce(encrypted_value, x'')) "
        "from cookies where name = ?",
        (name,),
    )
    if rows is None:
        return None
    now_us = _chrome_now_us()
    return any(
        ((h or "").lstrip(".") == host or (h or "").endswith("." + host))
        and (e == 0 or e > now_us) and (size or 0) > 0
        for h, e, size in rows
    )

# Graceful-shutdown budget for a PERSISTENT profile before we force-kill. Chrome batches cookie
# writes in memory and only commits them to the on-disk store on a timer or a CLEAN shutdown; a
# force-kill (_kill_tree) right after a fresh login can drop the just-minted sessionid (TikTok
# mints it over XHR, seconds before we kill), leaving the persistent profile logged-OUT — the
# publish step then opens it and TikTok bounces to /login. So we ask Chrome to close cleanly
# (CDP Browser.close, which flushes cookies) and wait briefly for it to exit before the kill
# fallback. [[tiktok-post-step-logout-cookie-overwrite]]
BROWSER_CLOSE_TIMEOUT_S = 4.0   # wait for the Browser.close command itself to ack
GRACEFUL_CLOSE_STEPS = 15       # poll the process this many times after Browser.close
GRACEFUL_CLOSE_POLL_S = 0.2     # delay between exit polls (→ up to ~3s for a clean flush)
# Facebook OAuth Connect: after a fresh sign-in Facebook can bounce the tab to the home feed
# (checkpoint / remember-password) instead of back to the consent dialog. We re-open the dialog
# up to this many times (gated on a logged-in c_user cookie), settling briefly after each so the
# consent UI renders before the next poll. [[multi-platform-publish]]
_OAUTH_MAX_RENAVS = 3
OAUTH_RENAV_SETTLE_S = 2.5


class CdpLoginError(Exception):
    """A sign-in could not be captured (no Chrome, timeout, or protocol error)."""


class CdpLaunchError(CdpLoginError):
    """Chrome never exposed its DevTools endpoint (debug-port / profile-lock contention).
    Distinct from a sign-in timeout: this means we could not even ATTEMPT the capture, so a
    silent reconnect should RETRY later rather than conclude the session is dead."""


class CdpDebugPortBlockedError(CdpLoginError):
    """Chrome launched and STAYED ALIVE, but never exposed its DevTools debug endpoint — the
    environment is blocking the loopback remote-debugging port. The two real-world causes on
    managed Windows are the Chrome Enterprise policy ``RemoteDebuggingAllowed=0`` (which makes
    Chrome launch normally but SILENTLY ignore ``--remote-debugging-port``) and AV/EDR/firewall
    software blocking the port. Distinct from :class:`CdpLaunchError` (Chrome failed to START /
    port contention, which a relaunch can fix): NO relaunch helps here, and retrying would just
    ``taskkill`` the visible window the user is mid-login on. The caller must fall back to
    capturing the login from the user's REAL browser via the extension instead.
    [[flow-add-account-debug-port-blocked]]"""


@dataclass(frozen=True)
class ProviderLogin:
    url: str
    cookie_domains: tuple[str, ...]  # which cookies to harvest
    signed_in: str  # cookie-name fragment that means "signed in"
    # Host the signed-in cookie must be set FOR ("" = any harvested domain). Google sets OSID
    # per service host, so a bare name match fired on myaccount.google.com's OSID (the
    # "protect your account" stop after sign-in) before flow.google.com had one.
    signed_in_host: str = ""
    # JS that must return true on the tab, once it is on ``signed_in_host``, before the signed-in
    # cookie is trusted ("" = the cookie alone is enough). A PERSISTENT profile keeps the cookie
    # its last session set, so without this the first poll of every reconnect harvests that one —
    # see CdpLogin._signed_in_page.
    signed_in_js: str = ""
    # Host the TAB must be on before ``signed_in_js`` runs ("" = ``signed_in_host``). Separate for a
    # provider whose signed-in cookie is set for a parent domain (Shopee: SPC_ST on .shopee.co.th)
    # while the page that can tell is a subdomain (affiliate.shopee.co.th).
    signed_in_page_host: str = ""
    cta_js: str = ""  # JS that clicks the landing-page "sign in / create" button
    cta_repeat: bool = False  # re-run cta_js every poll (vs. latch after one click)
    account_js: str = ""  # JS that reads the signed-in display name/handle (best-effort)
    # Seconds to let the landing page settle BEFORE clicking the sign-in CTA. TikTok mints
    # its per-device trust cookies (ttwid / msToken / device_id) on the first page view; a
    # brand-new throwaway profile starts with NONE of them, which TikTok's anti-abuse engine
    # treats as a maximally-suspicious zero-history device and frequently rate-limits at the
    # QR/login step ("account-api error [7] Maximum number of attempts reached"). Idling a few
    # seconds on the feed first lets those cookies accrue so the login session looks warmer —
    # cheap mitigation that keeps the exact open-a-profile-and-sign-in flow. Default 0 (no
    # delay) for providers that don't need it. [[tiktok-add-account-qr-scan-no-login]]
    cta_delay_s: float = 0.0
    # Reload the page ONCE after the session cookie appears, before reading account_js. TikTok
    # signs in via XHR without a navigation, leaving the SSR/SIGI snapshot on the logged-OUT
    # render so the @handle isn't present yet; a reload re-fetches SSR with the session cookie.
    # Only providers whose account_js reads post-login SSR need it. [[tiktok-account-shows-generic-label]]
    reload_for_name: bool = False
    # Force a NextAuth session re-mint right after the signed-in cookie appears, BEFORE
    # harvesting. labs.google's ~1h access_token is re-minted (and the session-token cookie
    # rotated) when /fx/api/auth/session is hit; the page's own call may not have refreshed a
    # stale token yet, so harvesting the cookie cold returns a DEAD token → a verify 401 → the
    # false "expired" reconnect loop. An explicit fetch re-mints, then we re-read so the
    # harvested cookie carries the FRESH token (the G-Labs technique).
    # [[flow-refresh-false-expired-401-probe]]
    remint_session: bool = False
    # Navigate the tab to ``url`` BEFORE running account_js. The post-login redirect can
    # leave the tab on a Google page that has no provider app-config (e.g. youtube.com's
    # ``ytcfg`` with the InnerTube key/context the name read needs), so account_js returns
    # "" and the row falls back to a generic label. Forcing the provider origin first loads
    # that config. Only YouTube needs it (TikTok reads on the page it already lands on).
    account_nav: bool = False
    # Pin the sign-in / add-account window to a single UI language (English via TIKTOK_UI_LOCALE):
    # passes Chrome a ``--lang`` flag so the FIRST, command-line-loaded page renders in that
    # language (there's no CDP attach yet to override it). The URL stays TikTok's own: a customer's
    # Chrome was refused "HTTP ERROR 403" on ``www.tiktok.com/?lang=en`` and loaded the plain
    # ``www.tiktok.com/`` (operator 2026-12-04), so never add a ``?lang=`` hint back.
    # Only TikTok opts in. [[tiktok-thai-ui-selectors]]
    force_ui_locale: bool = False
    # "The identity provider signs in on a DIFFERENT host than the one whose cookie we harvest."
    # When set, a live SSO cookie on THIS domain means the human finished signing in — but our
    # own cookie may still be missing because the post-login redirect never visited our origin.
    # _await_login then drives the tab back to ``url`` so the provider mints its own session.
    #
    # google_labs needs it since 2026-09-05: the sign-in page carries
    # ``continue=https://flow.google.com/``, so a finished login lands on flow.google.com and
    # labs.google's NextAuth is never asked for a session-token. The poll found no labs cookie,
    # never returned, and the window stayed open with nothing saved ("ล็อกอินแล้ว browser ไม่ปิด
    # แล้วก็ไม่ขึ้นในระบบ"). Empty = the old behaviour (harvest host == sign-in host).
    # [[flow-ui-moved-to-flow-google-com-mint-has-no-page]]
    sso_domain: str = ""
    # WHERE to drive the tab for that (defaults to ``url``). It must be a page that actually
    # MINTS the session, which after 2026-09-05 is no longer the app's landing page: measured
    # live, ``labs.google/fx/tools/flow`` now 302s straight back to flow.google.com and sets no
    # cookie at all, so driving there is a no-op loop. NextAuth's own session endpoint is the
    # thing that issues and rotates the token — it is what ``labs.SESSION_URL`` and ``_REMINT_JS``
    # already talk to — so we land on that instead and let it set the cookie.
    # [[flow-ui-moved-to-flow-google-com-mint-has-no-page]]
    sso_home_url: str = ""
    # Capture the password the operator types in the sign-in window, so the CDP driver can later
    # get past Facebook's "Continue as <name>" login wall on its own. Read from the visible
    # password field during the sign-in wait and returned alongside the cookies; stored on the
    # account like the cookie (local-only, redacted). Only Facebook opts in.
    # [[facebook-continue-chooser-breaks-scan-and-login]]
    capture_password: bool = False


# JS that clicks the labs.google landing-page call-to-action ("Create with Google
# Flow" / "Sign in") so the user lands straight on the Google sign-in page. Returns
# true once it clicked something. We attach a CDP session only briefly to run this,
# then DETACH immediately — so no inspector session lingers during the actual sign-in
# (which is what Google would flag). The real automation tell (navigator.webdriver) is
# already off because we use a fixed debug port, not port 0.
#
# The CTA is rendered as a Google `jsaction` element (NOT a plain <a>/<button>), so the
# scan MUST include [jsaction]/[role=link] and look at the aria-label too — the earlier
# `a,button,[role=button]`-only scan silently missed it and left the user parked on the
# logged-out marketing page (never advancing to sign-in). A length guard skips big
# containers that merely *contain* the phrase, and the hostname self-gate makes the
# click a harmless no-op once we've navigated off to accounts.google.com — so the caller
# can re-run it every poll (cta_repeat) until the click actually takes.
#
# THE GATE IS AN ALLOWLIST OF BOTH FLOW HOSTS. Google moved the Flow web app to
# flow.google.com on 2026-09-05, and a LOGGED-OUT profile opening labs.google/fx/tools/flow
# is redirected to flow.google.com/about — which is where the "Create with Google Flow"
# button now lives. A gate that only knew labs.google returned false on every poll there, so
# the button was never clicked and the add-account window sat on the marketing page forever
# ("กดเพิ่มบัญชี แล้วไม่มาหน้าล็อกอิน"). accounts.google.com is still excluded, which is the
# no-op the repeat relies on. [[flow-ui-moved-to-flow-google-com-mint-has-no-page]]
_LABS_CTA_JS = (
    "(function(){"
    "var h=location.hostname;"
    "if(h.indexOf('labs.google')<0&&h.indexOf('flow.google.com')<0)return false;"
    "var e=document.querySelectorAll('a,button,[role=button],[role=link],[jsaction]');"
    "for(var i=0;i<e.length;i++){var el=e[i];"
    "var t=(((el.getAttribute&&el.getAttribute('aria-label'))||'')+' '+(el.textContent||''))"
    ".trim().toLowerCase();"
    "if(t.length>60)continue;"
    "if(t.indexOf('create with google flow')>=0||t.indexOf('sign in with google')>=0"
    "||t.indexOf('sign in')>=0){el.click();return true;}}"
    "return false;})()"
)

# Clicks TikTok's "Log in" button so the sign-in modal opens straight away — the
# user then picks their own method (QR / phone / Google / LINE / …). Same brief
# attach-click-detach trick as labs, so no inspector lingers during sign-in.
# TikTok renders its header login control as a bare <div data-e2e="top-login-button">
# (NO role=button, like its other data-e2e controls — see content/tiktok.js), so we
# target the known data-e2e/id hooks first, then fall back to a widened substring
# text-scan (with a length guard so we never click a big container).
_TIKTOK_CTA_JS = (
    "(function(){"
    "var hit=document.querySelector('[data-e2e=\"top-login-button\"]')"
    "||document.querySelector('#header-login-button')"
    "||document.querySelector('[data-e2e*=\"login\" i]');"
    "if(hit){hit.click();return true;}"
    "var e=document.querySelectorAll('a,button,[role=button],div,span');"
    "for(var i=0;i<e.length;i++){var el=e[i];"
    "var t=(el.textContent||'').trim().toLowerCase();"
    "if(t&&t.length<=12&&(t.indexOf('log in')>=0||t==='login')){el.click();return true;}}"
    "return false;})()"
)

# Best-effort: read the signed-in TikTok @handle off the page so the account row shows the
# real account instead of a placeholder. STRATEGY (most robust first):
#   1. TikTok's embedded SSR state — the `__UNIVERSAL_DATA_FOR_REHYDRATION__` <script> JSON
#      carries the LOGGED-IN user's uniqueId under __DEFAULT_SCOPE__['webapp.app-context'].user.
#      Language-independent and structural (no DOM-text guessing), so it works regardless of the
#      account's UI language — the old DOM-text scrape only matched English "profile" and missed
#      Thai "โปรไฟล์", leaving those accounts on the generic label. [[tiktok-account-shows-generic-label]]
#   2. Legacy global SIGI_STATE.AppContext.user (older TikTok web builds).
#   3. DOM fallback: a profile-nav /@handle link, or a "Profile"/"โปรไฟล์"-labelled /@handle link.
# Returns '' if it can't tell (the caller falls back to a generic label — a miss is harmless,
# and the operator can rename the row by hand).
_TIKTOK_ACCOUNT_JS = (
    "(function(){"
    "function pick(u){var id=u&&(u.uniqueId||u.unique_id);return id?('@'+id):'';}"
    "try{var el0=document.getElementById('__UNIVERSAL_DATA_FOR_REHYDRATION__');"
    "if(el0&&el0.textContent){var d=JSON.parse(el0.textContent);"
    "var sc=d&&d['__DEFAULT_SCOPE__'];var cx=sc&&sc['webapp.app-context'];"
    "var r0=pick(cx&&cx.user);if(r0)return r0;}}catch(e){}"
    "try{if(window.SIGI_STATE&&SIGI_STATE.AppContext&&SIGI_STATE.AppContext.user){"
    "var r1=pick(SIGI_STATE.AppContext.user);if(r1)return r1;}}catch(e){}"
    "function h(u){var m=u&&u.match(/^\\/@([\\w.\\-]+)/);return m?'@'+m[1]:'';}"
    "var el=document.querySelector('a[data-e2e=\"nav-profile\"],[data-e2e=\"nav-profile\"] a,"
    "a[data-e2e*=\"profile\" i][href^=\"/@\"]');"
    "if(el){var r=h(el.getAttribute('href'));if(r)return r;}"
    "var ls=document.querySelectorAll('a[href^=\"/@\"]');"
    "for(var i=0;i<ls.length;i++){var t=(ls[i].textContent||'').trim().toLowerCase();"
    "if(t==='profile'||t==='โปรไฟล์'){var r2=h(ls[i].getAttribute('href'));if(r2)return r2;}}"
    "return '';})()"
)

# Best-effort: read the signed-in Meta AI username from the account control at the bottom of
# the sidebar. Verified live 2026-10-14: the stable hook is ``data-testid=user-menu-button``;
# its visible text is the account username (for example ``iam.ploy17``). Avoid scraping the
# whole page because chat titles and prompt history can contain arbitrary names. The caller
# retries while the sidebar hydrates and falls back to the generic label if Meta changes the
# hook. [[meta-ai-account-name]]
_META_AI_ACCOUNT_JS = (
    "(function(){"
    "var el=document.querySelector('[data-testid=\"user-menu-button\"]');"
    "if(!el)return '';"
    "var spans=el.querySelectorAll('span');"
    "for(var i=0;i<spans.length;i++){"
    "var s=(spans[i].innerText||spans[i].textContent||'').replace(/\\s+/g,' ').trim();"
    "if(s&&s.length<=80)return s;}"
    "var t=(el.innerText||el.textContent||'').replace(/\\s+/g,' ').trim();"
    "return t&&t.length<=80?t:'';})()"
)

# Reads the signed-in FACEBOOK profile name. Facebook's rendered DOM is the worst possible
# thing to key off (every class is a per-build hash and there are almost no ids), so the DOM is
# the LAST resort here. The primary source is the page's own bootstrap JSON: every logged-in
# facebook.com response embeds a ``CurrentUserInitialData`` blob carrying ``NAME`` /
# ``SHORT_NAME`` / ``USER_ID``. That structure is internal but has been stable for years and
# survives redesigns that break selectors overnight, which is exactly the property we need.
# Falls back to the profile shortcut's aria-label, then to "". [[facebook-cdp-page-vs-personal-profile]]
_FACEBOOK_ACCOUNT_JS = (
    "(function(){"
    "function clean(s){return String(s||'').replace(/\\s+/g,' ').trim();}"
    # 1) bootstrap JSON — scan script bodies for the CurrentUserInitialData blob.
    "try{var ss=document.querySelectorAll('script');"
    "for(var i=0;i<ss.length;i++){var t=ss[i].textContent||'';"
    "if(t.indexOf('CurrentUserInitialData')<0)continue;"
    "var m=t.match(/\"NAME\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"/);"
    "if(m&&m[1]){var n=clean(JSON.parse('\"'+m[1]+'\"'));if(n)return n;}"
    "var m2=t.match(/\"SHORT_NAME\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"/);"
    "if(m2&&m2[1]){var n2=clean(JSON.parse('\"'+m2[1]+'\"'));if(n2)return n2;}"
    "}}catch(e){}"
    # 2) the left-rail profile shortcut — its aria-label is the account's own name.
    "try{var a=document.querySelector('a[href*=\"/me/\"],a[href*=\"profile.php\"]');"
    "if(a){var lab=clean(a.getAttribute('aria-label')||a.textContent);"
    "if(lab&&lab.length<=80)return lab;}}catch(e){}"
    "return '';})()"
)

# Reads the signed-in YouTube CHANNEL NAME (+ best-effort subscriber count) right on
# www.youtube.com — NO navigation. The name is NOT in the DOM/ytcfg, so we do an
# authenticated same-origin InnerTube fetch to /youtubei/v1/account/account_menu (the same
# private endpoint yt-dlp / YouTube.js use), reading the ACTIVE (isSelected) accountItem's
# accountName/channelHandle. Subs aren't on the home page, so as a best-effort we then fetch
# the channel's own page (browse by its UC… browseId) and pull the "… subscribers" string.
# ASYNC → relies on Runtime.evaluate awaitPromise (set in _eval_page). Any failure returns
# "" (the caller falls back to a generic "youtube account"). [[multi-platform-publish]]
_YOUTUBE_ACCOUNT_JS = r"""(async () => {
  function txt(o){ if(!o) return ""; if(typeof o==="string") return o; if(o.simpleText) return o.simpleText;
    if(Array.isArray(o.runs)) return o.runs.map(function(r){return (r&&r.text)||"";}).join(""); return ""; }
  function deepFind(root, pred){ var out=null; (function w(n){ if(out||!n||typeof n!=="object") return;
    if(pred(n)){ out=n; return; } for(var k in n){ try{ w(n[k]); }catch(e){} } })(root); return out; }
  function deepStr(root, re){ var out=""; (function w(n){ if(out) return;
    if(typeof n==="string"){ if(re.test(n)) out=n; return; } if(!n||typeof n!=="object") return;
    for(var k in n){ try{ w(n[k]); }catch(e){} } })(root); return out; }
  function getCookie(n){ var ps=document.cookie.split("; ");
    for(var i=0;i<ps.length;i++){ if(ps[i].indexOf(n+"=")===0) return decodeURIComponent(ps[i].slice(n.length+1)); }
    return ""; }
  // YouTube's InnerTube endpoints require an Authorization: SAPISIDHASH header (the web app
  // computes it from the SAPISID cookie + origin); a plain credentials-only fetch is treated
  // as LOGGED-OUT and returns no account. So compute it. [[multi-platform-publish]]
  async function sapisidAuth(origin){
    var sid = getCookie("SAPISID") || getCookie("__Secure-3PAPISID") || getCookie("__Secure-1PAPISID");
    if(!sid) return "";
    var ts = Math.floor(Date.now()/1000);
    var buf = await crypto.subtle.digest("SHA-1", new TextEncoder().encode(ts + " " + sid + " " + origin));
    var hex = Array.prototype.map.call(new Uint8Array(buf), function(b){ return ("0"+b.toString(16)).slice(-2); }).join("");
    return "SAPISIDHASH " + ts + "_" + hex;
  }
  try{
    var origin = "https://www.youtube.com";
    var key = window.ytcfg && ytcfg.get && ytcfg.get("INNERTUBE_API_KEY");
    var ctx = window.ytcfg && ytcfg.get && ytcfg.get("INNERTUBE_CONTEXT");
    if(!key || !ctx) return "";
    var sidx = (window.ytcfg && ytcfg.get && ytcfg.get("SESSION_INDEX")) || 0;
    var auth = await sapisidAuth(origin);
    var hdrs = { "Content-Type":"application/json", "X-Goog-AuthUser": String(sidx), "X-Origin": origin };
    if(auth) hdrs["Authorization"] = auth;
    var qp = "?key=" + encodeURIComponent(key) + "&prettyPrint=false";
    var menu = await fetch("/youtubei/v1/account/account_menu" + qp,
      { method:"POST", credentials:"include", headers:hdrs, body:JSON.stringify({ context: ctx }) });
    if(!menu.ok) return "dbg:menu-http-" + menu.status;
    var data = await menu.json();
    var item = deepFind(data, function(n){ return n.accountName && n.isSelected===true; })
            || deepFind(data, function(n){ return !!n.accountName; });
    if(!item) return "dbg:no-account-item";
    var name = txt(item.accountName) || txt(item.channelHandle);
    if(!name) return "dbg:item-no-name";
    var br = deepFind(item, function(n){ return typeof n.browseId==="string" && n.browseId.indexOf("UC")===0; });
    if(br){ try{
      var ch = await fetch("/youtubei/v1/browse" + qp,
        { method:"POST", credentials:"include", headers:hdrs, body:JSON.stringify({ context: ctx, browseId: br.browseId }) });
      if(ch.ok){ var cd = await ch.json();
        var subs = deepStr(cd, /[0-9][0-9.,]*\s*[KMB]?\s*subscriber/i);
        if(subs) name = name + " · มีผู้ติดตามจำนวน " + subs.replace(/\s*subscribers?/i, "").trim(); }
    }catch(e){} }
    return name;
  }catch(e){ return "dbg:err-" + ((e && e.message) ? String(e.message).slice(0,40) : "x"); }
})()"""

# Clicks YouTube's masthead "Sign in" button so the throwaway profile lands straight
# on the Google sign-in form instead of parking on the logged-out youtube.com home page
# (where the operator would otherwise have to click "Sign in" by hand). Same brief
# attach-click-detach trick as the other CTAs — no inspector lingers during sign-in.
#
# Selector strategy is LOCALE-INDEPENDENT first (the visible label is localised: EN "Sign in",
# TH "ลงชื่อเข้าใช้"/"เข้าสู่ระบบ"), in priority order:
#   1. #sign-in-button renderer id (scoped to the masthead) — click the element itself or its
#      nearest a/button, NOT requiring a descendant <a> (variants ship it as <a>, <button>, or
#      put the id on the anchor directly).
#   2. The Google ServiceLogin/signin href the masthead anchor carries (v3/signin only to
#      future-proof the redirect-target migration).
#   3. Last-resort length-guarded text scan matching EN + BOTH Thai renderings.
# The hostname self-gate makes the click a harmless no-op once we've navigated off to
# accounts.google.com, so the caller can re-run it every poll (cta_repeat) until the masthead
# renders and the click takes. An #avatar-btn guard stops a repeat poll from stray-clicking a
# "sign in"-labelled control on a youtube.com-hosted interstitial during the redirect BACK from
# Google (the gate reopens on those hosts, but a signed-in/returning session shows the avatar).
# Masthead selectors may need re-verification if YouTube's DOM changes. [[multi-platform-publish]]
_YOUTUBE_CTA_JS = (
    "(function(){"
    "if(location.hostname.indexOf('youtube.com')<0)return false;"
    "if(document.querySelector('#avatar-btn'))return false;"
    "var sb=document.querySelector('ytd-masthead #sign-in-button,"
    "#masthead-container #sign-in-button,#sign-in-button');"
    "if(sb){(sb.matches('a,button')?sb:(sb.querySelector('a,button')||sb)).click();return true;}"
    "var hit=document.querySelector('a[href*=\"accounts.google.com/ServiceLogin\"]')"
    "||document.querySelector('a[href*=\"accounts.google.com/signin\"]')"
    "||document.querySelector('a[href*=\"accounts.google.com/v3/signin\"]');"
    "if(hit){hit.click();return true;}"
    "var e=document.querySelectorAll('a,button,[role=button],yt-button-shape,tp-yt-paper-button');"
    "for(var i=0;i<e.length;i++){var el=e[i];"
    "var t=(((el.getAttribute&&el.getAttribute('aria-label'))||'')+' '+(el.textContent||''))"
    ".trim().toLowerCase();"
    "if(t.length>40)continue;"  # tighter than labs' 60 — the masthead labels are short
    "if(t.indexOf('sign in')>=0||t.indexOf('ลงชื่อเข้าใช้')>=0||t.indexOf('เข้าสู่ระบบ')>=0)"
    "{el.click();return true;}}"
    "return false;})()"
)

PROVIDERS: dict[str, ProviderLogin] = {
    "google_labs": ProviderLogin(
        # Google's own sign-in, continuing to flow.google.com. Since 2026-10-22 labs.google's
        # NextAuth is gone (/fx/api/auth/signin: "Authentication endpoint has been deprecated
        # and disabled"; /session: HTTP 410), and with it the session-token this entry used to
        # wait for, the "Sign in with Google" CTA it pressed and the re-mint it drove. Flow
        # authenticates with the google.com SSO jar alone (see flow_auth), so a signed-in jar IS
        # the account — but only once flow.google.com has set its OWN session cookie. SAPISID
        # alone is not enough: harvested the moment Google's sign-in finished, the jar lacked
        # flow.google.com's host-only OSID / __Secure-OSID, and Flow 302'd it back to
        # ServiceLogin?osid=1 (measured on the first build, 2026-10-22). OSID is set only when
        # the sign-in's continue= lands on flow.google.com, so waiting for it waits for that.
        #
        # These are full Google account credentials. They were already stored (in accounts.json
        # under repr=False, and in each persist Chrome profile) since Flow moved to
        # flow.google.com on 2026-09-17; nothing about the exposure changes here.
        # [[labs-flow-trpc-disabled-404-not-our-bug]] [[flow-batchexecute-endpoint-map]]
        url="https://accounts.google.com/ServiceLogin?continue=https%3A%2F%2Fflow.google.com%2F",
        cookie_domains=("google.com",),
        signed_in="OSID",
        # Only flow.google.com's own: Google's post-sign-in stop on myaccount.google.com sets
        # an OSID there first, and harvesting on that one closed the window before Flow ever
        # loaded — every account added that way 302'd (measured 2026-10-23).
        signed_in_host="flow.google.com",
        signed_in_js=_FLOW_SIGNED_IN_JS,
    ),
    "grok": ProviderLogin(
        url="https://grok.com/",
        cookie_domains=("grok.com",),
        signed_in="sso",
    ),
    "meta_ai": ProviderLogin(
        # Signs in through facebook.com / instagram.com (may ask to approve from another
        # device) and lands back on meta.ai. MEASURED 2026-10-12: only `ecto_1_sess` (httpOnly,
        # ~1 year) appears after a real login; `datr` / `rd_challenge` exist logged-out too.
        # docs/meta-ai.md [[meta-ai]]
        url="https://www.meta.ai/",
        cookie_domains=("meta.ai",),
        signed_in="ecto_1_sess",
        account_js=_META_AI_ACCOUNT_JS,
        # The cookie can appear before Meta's client-side sidebar has hydrated. Force the
        # provider origin, then let _read_account_name retry until the user-menu button lands.
        account_nav=True,
    ),
    "shopee": ProviderLogin(
        # The affiliate offer page. Logged out, Shopee bounces it to its own login screen and
        # returns here afterwards — so one URL covers both states.
        url="https://affiliate.shopee.co.th/offer/product_offer",
        cookie_domains=("shopee.co.th",),
        # MEASURED against a live account, not guessed. Before the operator types anything,
        # Shopee has already set SPC_F, SPC_SI, SPC_SEC_SI, SPC_T_ID, SPC_T_IV, SPC_R_T_ID,
        # SPC_R_T_IV, REC_T_ID and csrftoken — any of those as the gate fires ~4s in, and
        # because the harvest is what ends the sign-in, it would close the window while the
        # password is still half-typed. Only SPC_ST (261 chars), SPC_U and SPC_CLIENTID
        # appear after a real login, and no other cookie name contains "SPC_ST" as a
        # substring (select_cookies matches by substring). SPC_EC, the obvious guess, does
        # not exist on Shopee TH at all — as the gate it would never fire.
        # [[shopee-signed-in-cookie-is-spc-st]]
        signed_in="SPC_ST",
        # …and SPC_ST alone is not a sign-in either: the profile keeps it after Shopee has
        # dropped the session. The jar is taken once the affiliate page's own profile request
        # says signed in (code 0) — a dead session bounces the tab to shopee.co.th/buyer/login,
        # where nothing attaches while the operator types.
        signed_in_page_host="affiliate.shopee.co.th",
        signed_in_js=_SHOPEE_SIGNED_IN_JS,
        # Account details are read by the hub from the authenticated profile API.
    ),
    "tiktok": ProviderLogin(
        url="https://www.tiktok.com/",
        cookie_domains=("tiktok.com",),
        # TikTok mints `sessionid` (and `sessionid_ss`) only once signed in; the
        # throwaway profile starts logged-out, so any sessionid is a fresh login.
        signed_in="sessionid",
        cta_js=_TIKTOK_CTA_JS,
        account_js=_TIKTOK_ACCOUNT_JS,
        # Pre-warm the device fingerprint: idle ~5s on the feed so ttwid/msToken/device_id
        # settle before opening the login modal, lowering the odds of TikTok's rate limit.
        cta_delay_s=5.0,
        # The QR/login mints sessionid via XHR with no reload → SSR/SIGI stay logged-out and the
        # @handle read came back empty on some machines; reload once before reading. [[tiktok-account-shows-generic-label]]
        reload_for_name=True,
        # Show the sign-in / add-account UI in English (default). [[tiktok-thai-ui-selectors]]
        force_ui_locale=True,
    ),
    "youtube": ProviderLogin(
        # Sign in via youtube.com (Google account of the channel). studio.youtube.com is a
        # youtube.com subdomain, so the .youtube.com auth cookies (incl. the Google SID /
        # SAPISID that Google mirrors onto this domain) authenticate Studio for publishing.
        url="https://www.youtube.com/",
        cookie_domains=("youtube.com",),
        # LOGIN_INFO is set on .youtube.com only once signed into a channel — a reliable
        # "this is a logged-in YouTube session" signal (the throwaway profile starts out).
        signed_in="LOGIN_INFO",
        # Auto-click the masthead "Sign in" so the window advances straight to the Google
        # sign-in form instead of parking on the logged-out home page. Re-run every poll
        # (the masthead may not be wired on the first click; the JS self-gates to youtube.com
        # so it's a no-op after navigating to accounts.google.com). [[multi-platform-publish]]
        cta_js=_YOUTUBE_CTA_JS,
        cta_repeat=True,
        # Read the real channel name (+ best-effort subs) so the account row isn't a generic
        # "youtube account". [[multi-platform-publish]]
        account_js=_YOUTUBE_ACCOUNT_JS,
        # The Google→YouTube redirect can leave the tab on a Google page with no ytcfg, so
        # force www.youtube.com first (where INNERTUBE_API_KEY/CONTEXT load) before reading —
        # else account_js returns "" and the row shows "youtube account". [[multi-platform-publish]]
        account_nav=True,
    ),
    "facebook": ProviderLogin(
        # Sign in on facebook.com. The harvested `.facebook.com` cookies also authenticate
        # business.facebook.com (a subdomain), so ONE login covers both composer surfaces —
        # the personal Reel composer and Business Suite. [[facebook-cdp-page-vs-personal-profile]]
        url="https://www.facebook.com/",
        cookie_domains=("facebook.com",),
        # `c_user` carries the signed-in user id and is set ONLY once logged in — the same
        # signal the OAuth connect flow already gates on (see _fb_logged_in below), kept
        # identical so both paths agree on "is this session signed in".
        signed_in="c_user",
        # Read the real profile name so the account row isn't a generic "facebook account".
        account_js=_FACEBOOK_ACCOUNT_JS,
        # The post-login redirect can land on a checkpoint/interstitial that carries no
        # bootstrap data, so force www.facebook.com before reading the name (same reason
        # YouTube needs it).
        account_nav=True,
        # Capture the typed password so the CDP driver can pass the "Continue as <name>" login
        # wall itself later. [[facebook-continue-chooser-breaks-scan-and-login]]
        capture_password=True,
    ),
    # NOTE: KIE has no browser-login entry — it's a REST provider authenticated by
    # an API key (Settings ▸ KIE), so there's no cookie session to harvest. Facebook is
    # likewise absent — it's an API publisher (paste a Page token), not a cookie login.
}


# Read the value of the visible password field during a sign-in (``capture_password`` providers).
# Returns the string the operator has typed so far, or "" — the caller keeps the last non-empty
# value seen, because the field can be cleared the instant the form submits.
_PASSWORD_PEEK_JS = r"""
(function(){
  var best='', bestW=0;
  document.querySelectorAll('input[type="password"]').forEach(function(p){
    var r=p.getBoundingClientRect();
    if(r.width>20 && r.height>10 && (p.value||'').length>0 && r.width>bestW){ best=p.value; bestW=r.width; }
  });
  return best;
})()
"""


def _no_window() -> dict:
    """subprocess kwargs that suppress a flashing console window on Windows."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def _spawn_kwargs() -> dict:
    """Popen kwargs for launching Chrome:

    * Windows → suppress the flashing console window (CREATE_NO_WINDOW).
    * POSIX (macOS/Linux) → ``start_new_session=True`` so Chrome leads its OWN process
      group (pgid == pid). ``terminate()`` alone signals only the top process and leaks
      Chrome's renderer/gpu/utility children, which keep holding the ``--user-data-dir``
      lock; with a dedicated group ``_kill_tree`` can ``killpg`` the whole tree (the
      POSIX analogue of Windows ``taskkill /T``).
    """
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def _posix_reap_by_token(token: str) -> None:
    """Kill any process whose full command line contains ``token`` (best-effort, POSIX).

    The macOS/Linux analogue of the Windows ``Get-CimInstance | Stop-Process`` reapers:
    used to clear a stray Chrome still holding one of OUR unique profile dirs before a
    relaunch. ``token`` is a profile dir name/path we generate (so a normal browser is
    never matched), and ``pkill`` skips its own pid — so this only targets orphans.
    Always called PRE-launch, so it can never kill a browser we just started.
    """
    if not token:
        return
    for sig in ("-TERM", "-KILL"):
        try:
            subprocess.run(
                ["pkill", sig, "-f", token],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8,
            )
        except Exception:
            return
        time.sleep(0.3)


def _free_port() -> int:
    """Grab a free TCP port to hand Chrome — a FIXED, non-zero port. Port 0
    (auto-pick) makes Chrome set navigator.webdriver=true, which Google rejects
    at sign-in; a specific port does not (per MDN's list of webdriver triggers)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


# --- Remote-debugging availability ------------------------------------------
# A VISIBLE login that opened Chrome but never reached the debug endpoint means the loopback
# remote-debugging port is being BLOCKED. Two real-world causes on managed Windows, surfaced
# to the operator (Thai) so a silent infinite-retry becomes one actionable message:
POLICY_BLOCK_MSG = (
    "Chrome ปิด remote debugging ตามนโยบายขององค์กร (RemoteDebuggingAllowed=0) — "
    "เพิ่มบัญชีแบบ CDP อัตโนมัติบนเครื่องนี้ไม่ได้"
)
AV_BLOCK_MSG = (
    "Chrome เปิด remote-debugging port ไม่ได้ "
    "(น่าจะถูกแอนตี้ไวรัส/ไฟร์วอลล์/นโยบายความปลอดภัยบล็อก)"
)


def remote_debugging_policy_disabled() -> bool:
    """True iff Chrome's ``RemoteDebuggingAllowed`` enterprise policy is set to 0 — which makes
    Chrome launch normally but SILENTLY ignore ``--remote-debugging-port`` (no endpoint, no
    error). MDM/GPO hardening baselines set it on managed laptops; it's absent on personal
    machines — the exact "works on some, fails on others" fingerprint of the add-account bug.
    Windows-only; returns False off Windows and on ANY read error, so we never wrongly divert
    a healthy machine away from the (preferred) CDP capture."""
    if os.name != "nt":
        return False
    try:
        import winreg
    except Exception:
        return False
    key = r"SOFTWARE\Policies\Google\Chrome"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, key) as k:
                val, _typ = winreg.QueryValueEx(k, "RemoteDebuggingAllowed")
            if int(val) == 0:
                return True
        except FileNotFoundError:
            continue  # policy key/value not present in this hive
        except (OSError, ValueError, TypeError):
            continue  # unreadable / non-numeric — treat as "not disabled"
    return False


def debug_port_block_reason() -> str:
    """Human (Thai) explanation for an unreachable debug endpoint: the deterministic
    enterprise-policy case if the registry confirms it, else the likely AV/firewall case."""
    return POLICY_BLOCK_MSG if remote_debugging_policy_disabled() else AV_BLOCK_MSG


# The visible login window size, and the centered top-left it should open at.
WINDOW_W, WINDOW_H = 1280, 900


def _centered_left_top(width: int = WINDOW_W, height: int = WINDOW_H) -> tuple[int, int]:
    """(left, top) so a width×height window lands CENTERED on the primary monitor. Falls
    back to a safe on-screen offset if the screen size can't be read (non-Windows/headless)."""
    try:
        if sys.platform == "win32":
            import ctypes

            user32 = ctypes.windll.user32
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass
            sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
            if sw > 0 and sh > 0:
                return max(40, (sw - width) // 2), max(40, (sh - height) // 2)
    except Exception:
        pass
    return 140, 90  # definitely on-screen on any normal monitor


def _centered_position(width: int = WINDOW_W, height: int = WINDOW_H) -> str:
    """``--window-position`` value (``"x,y"``) that centers the window. NOTE: this flag is
    only a first hint — Chrome RESTORES a profile's saved window bounds over it, so a profile
    previously driven off-screen (silent reconnect parks it at -32000,-32000) ignores the
    flag and reopens off every monitor. :meth:`CdpLogin._bring_window_on_screen` corrects
    that authoritatively over CDP after launch."""
    x, y = _centered_left_top(width, height)
    return f"{x},{y}"


def cookie_wanted(cookie: dict, domains: tuple[str, ...]) -> bool:
    dom = (cookie.get("domain") or "").lstrip(".")
    return any(dom == d or dom.endswith("." + d) for d in domains)


# TikTok's verify centre (goofy captcha.js, READ 2026-11-11) checks a person under a fingerprint it
# keeps in the SESSION cookie ``s_v_web_id`` ("verify_<time>_<random>"): it reads the cookie, makes a
# new one only when there is none, and sends it with every step of a check, the emailed code
# included. Chrome drops session cookies when it starts (MEASURED on Chrome 157: Browser.close and a
# relaunch keep a persistent cookie and lose a session one), and every login window and every post of
# ours is a new launch. So the code a customer typed was spent on a fingerprint the next post never
# sends, and TikTok asked for a code on every post (customer, 2026-11-11). A person's own browser stays
# open, or continues where it left off, and keeps them. These carry the profile's TikTok
# browser-identity session cookies from one launch of it to the next: kept before the clean close, put
# back before the first page. Only these two, by name: the verify fingerprint and the security SDK's
# id for the browser session. Neither signs anyone in (login tokens are persistent cookies Chrome keeps
# itself), and the file is plain JSON. [[tiktok-verify-every-post-session-cookies]]
TIKTOK_SESSION_FILE = "tb-tiktok-session-cookies.json"
TIKTOK_SESSION_DOMAINS = ("tiktok.com",)
TIKTOK_SESSION_NAMES = frozenset({"s_v_web_id", "x-web-secsdk-uid"})
_HOST_RE = re.compile(r"^[a-z0-9.-]+$")
_SAME_SITE = ("Strict", "Lax", "None")


def _session_cookie_param(cookie: object) -> dict | None:
    """The ``Storage.setCookies`` param that puts one of :data:`TIKTOK_SESSION_NAMES` back as it
    was (a host-only cookie by ``url``, a domain one by ``domain``), or None for anything else."""
    if not isinstance(cookie, dict):
        return None
    name, value = cookie.get("name"), cookie.get("value")
    try:  # a malformed url ("https://[x") raises; a bad file must never stop a post
        domain = cookie.get("domain") or urlparse(str(cookie.get("url") or "")).hostname or ""
    except ValueError:
        return None
    path = cookie.get("path") if isinstance(cookie.get("path"), str) else "/"
    if not (isinstance(name, str) and name and isinstance(value, str) and isinstance(domain, str)):
        return None
    if name not in TIKTOK_SESSION_NAMES or not path.startswith("/"):
        return None
    host = domain.lstrip(".").lower()
    if not _HOST_RE.match(host) or not cookie_wanted({"domain": host}, TIKTOK_SESSION_DOMAINS):
        return None
    param: dict = {
        "name": name,
        "value": value,
        "path": path,
        "secure": bool(cookie.get("secure")),
        "httpOnly": bool(cookie.get("httpOnly")),
    }
    if domain.startswith("."):
        param["domain"] = "." + host
    else:
        param["url"] = f"https://{host}{path}"
    if cookie.get("sameSite") in _SAME_SITE:
        param["sameSite"] = cookie["sameSite"]
    return param


def keep_tiktok_session(profile: Path, cookies: list) -> bool:
    """Write the TikTok SESSION cookies among ``cookies`` (a ``Storage.getCookies`` answer) into
    ``profile``, for :func:`kept_tiktok_session` to put back at its next launch. A launch that never
    reached TikTok has none, and leaves the last ones in place. Best-effort; True when written."""
    keep = [
        p
        for c in cookies or []
        if isinstance(c, dict) and c.get("session")
        for p in [_session_cookie_param(c)]
        if p is not None
    ]
    if not keep:
        return False
    target = Path(profile) / TIKTOK_SESSION_FILE
    part = target.with_name(target.name + ".part")
    try:
        part.write_text(json.dumps(keep), encoding="utf-8")
        os.replace(part, target)
    except OSError:
        log.debug("could not keep the TikTok session cookies of %s", profile, exc_info=True)
        return False
    return True


def kept_tiktok_session(profile: Path) -> list[dict]:
    """The session cookies :func:`keep_tiktok_session` kept for ``profile``, as ``Storage.setCookies``
    params — each one re-checked, the file being read back from disk. [] when there are none."""
    try:
        raw = json.loads((Path(profile) / TIKTOK_SESSION_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    return [p for c in raw for p in [_session_cookie_param(c)] if p is not None]


def cdp_cookie_to_blob(cookie: dict) -> dict:
    """Map a CDP cookie to the 'Cookie Exporter' shape the app's parser reads."""
    exp = cookie.get("expires")  # CDP: epoch seconds, or -1 for a session cookie
    return {
        "name": cookie.get("name"),
        "value": cookie.get("value"),
        "domain": cookie.get("domain"),
        "path": cookie.get("path"),
        "secure": bool(cookie.get("secure", False)),
        "httpOnly": bool(cookie.get("httpOnly", False)),
        "expirationDate": exp if isinstance(exp, (int, float)) and exp > 0 else None,
    }


def has_live_google_sso(cookies: list[dict], domain: str) -> bool:
    """True when the browser already holds a date-valid Google SSO cookie for ``domain`` — i.e.
    the human FINISHED signing in, even though the provider cookie we harvest isn't set yet.

    ``cookies`` are CDP ``Storage.getCookies`` rows, whose ``expires`` is epoch SECONDS with
    ``-1`` for a session cookie — NOT the microseconds-since-1601 that the on-disk sqlite store
    uses in :meth:`CdpLogin.profile_has_google_session`. Same names, different clock; keep both."""
    now = time.time()
    for c in cookies:
        dom = (c.get("domain") or "").lstrip(".")
        if not (dom == domain or dom.endswith("." + domain)):
            continue
        if (c.get("name") or "") not in _GOOGLE_SSO_NAMES or not c.get("value"):
            continue
        exp = c.get("expires")
        if exp is None or exp == -1 or exp > now:
            return True
    return False


def nav_home_js(
    url: str, own_host: str, block_hosts: tuple[str, ...] = _GOOGLE_SIGNIN_HOSTS
) -> str:
    """JS that sends the tab to ``url`` unless it is already on ``own_host`` OR on one of
    ``block_hosts`` (Google's own sign-in pages by default).

    Two self-gates, both read the LIVE hostname inside this same eval so a stale cookie probe
    can never fire the nav:
    * already home (``own_host``) → do nothing, or we'd interrupt the provider's own OAuth
      round-trip, the thing we navigated there to let finish.
    * on a sign-in host (``block_hosts``) → do nothing, or we'd yank the tab off the page the
      human is typing their password into. A dead-but-unexpired google.com SSO jar makes
      :func:`has_live_google_sso` read "already signed in" from the first poll, so without this
      guard the visible re-login drove ``location.replace`` onto accounts.google.com every few
      seconds and the operator could never finish signing in.
      [[visible-relogin-bounces-off-google-password-page]]
    ``location.replace`` keeps the marketing page out of history."""
    return (
        "(function(){var h=location.hostname;"
        f"if(h.indexOf({json.dumps(own_host)})>=0)return false;"
        f"var b={json.dumps(list(block_hosts))};"
        "for(var i=0;i<b.length;i++){if(h===b[i]||h.endsWith('.'+b[i]))return false;}"
        f"location.replace({json.dumps(url)});return true;}})()"
    )


def select_cookies(
    cookies: list[dict], cfg: ProviderLogin, reject: frozenset[str] = frozenset()
) -> list[dict] | None:
    """Return the harvested cookie blobs once a signed-in session is present.

    ``reject`` holds signed-in cookie VALUES already known dead: a persistent profile keeps a
    revoked session's cookie on disk, so without this a re-login window would "capture" that dead
    cookie the instant it opened, before the operator could sign in. Only a value not in it
    counts as signed in. [[tiktok-showcase-pull-zero-when-logged-out]]"""
    wanted = [c for c in cookies if cookie_wanted(c, cfg.cookie_domains)]
    signed_in = any(
        cfg.signed_in in (c.get("name") or "")
        and c.get("value")
        and c.get("value") not in reject
        and (not cfg.signed_in_host or (c.get("domain") or "").lstrip(".") == cfg.signed_in_host)
        for c in wanted
    )
    return [cdp_cookie_to_blob(c) for c in wanted] if signed_in else None


class CdpLogin:
    """Drives a throwaway Chrome via CDP to capture a provider login."""

    def __init__(self, chrome_path: str, profiles_root: Path) -> None:
        self._chrome = chrome_path
        self._profiles_root = Path(profiles_root)
        _sweep_stale(self._profiles_root)  # reclaim throwaway profiles a prior run leaked
        # Reap any OFF-SCREEN reconnect Chrome a prior crash left wedged on a persist-*
        # profile. We KEEP the profile dirs (they hold the saved Google session the silent
        # reconnect depends on) but kill the invisible orphan process so it stops holding
        # the user-data-dir lock and RAM. _sweep_stale deliberately skips persist-*.
        _reap_persist_orphans(self._profiles_root)

    def _cfg(self, provider: str) -> ProviderLogin:
        cfg = PROVIDERS.get(provider)
        if not cfg:
            raise CdpLoginError(f"no login config for {provider}")
        return cfg

    def _persist_dir(self, provider: str, profile_key: str) -> Path:
        """Stable per-account profile dir. A persistent profile keeps the provider — and
        the underlying Google account — session on disk, so a later reconnect can be
        silent (no manual sign-in). Keyed by account id so each account stays isolated
        (one Google account per profile → no account-chooser to click during reconnect)."""
        return persist_profile_dir(self._profiles_root, provider, profile_key)

    def persist_profile(self, provider: str, profile_key: str) -> Path:
        """Public: the per-account persistent profile dir. The TikTok publish step opens this
        SAVED, already-signed-in session (the same one the operator logged into) instead of a
        cookie-injected throwaway, so post = the exact login account. [[multi-profile]]"""
        return self._persist_dir(provider, profile_key)

    async def capture(self, provider: str) -> dict:
        """Open Chrome, wait for sign-in, and return ``{"cookie": <json blob>,
        "name": <display name/handle or "">}``. Uses a THROWAWAY profile (always starts
        logged-out, deleted after), so nothing is persisted. The name is best-effort
        (only some providers can read it) so callers must tolerate an empty string."""
        cfg = self._cfg(provider)
        profile = self._profiles_root / f"login-{uuid4().hex[:8]}"
        cookies, name, password = await self._drive(
            cfg, profile, off_screen=False, timeout_s=LOGIN_TIMEOUT_S, keep_profile=False
        )
        return {"cookie": json.dumps(cookies), "name": name, "password": password}

    async def capture_oauth(
        self,
        dialog_url: str,
        success_marker: str,
        *,
        timeout_s: float = LOGIN_TIMEOUT_S,
        profile_key: str | None = None,
        reset_profile: bool = False,
    ) -> dict:
        """Open an OAuth consent dialog and wait until the browser redirects to
        ``success_marker`` (a substring of the backend callback URL) — meaning the user
        granted access and the backend captured the auth ``code``.

        By default this uses a throwaway Chrome profile. ``profile_key`` switches to a
        persistent Facebook OAuth profile so a later "choose/add page" can reuse the same
        Facebook login instead of asking the user to sign in again. ``reset_profile`` clears
        that saved profile first for the explicit "login new Facebook" action.

        Used by the Facebook one-click Connect: the app secret + token exchange live on the
        backend (``docs/facebook-connect-and-review.md``), so here we ONLY detect that the
        redirect reached it — no cookies/tokens are read in the browser. Raises
        :class:`CdpLoginError` on user-cancel (an ``error`` param on the callback) or timeout,
        and :class:`CdpLaunchError` if Chrome never exposed its debug port. [[multi-platform-publish]]
        """
        keep_profile = bool(profile_key)
        profile = (
            self._persist_dir("facebook", profile_key)
            if keep_profile
            else self._profiles_root / f"login-{uuid4().hex[:8]}"
        )
        if reset_profile and keep_profile:
            await asyncio.to_thread(self.remove_profile, "facebook", profile_key)
        return await self._drive_oauth(profile, dialog_url, success_marker, timeout_s, keep_profile)

    async def capture_persistent(
        self, provider: str, profile_key: str, *, reject: frozenset[str] = frozenset()
    ) -> dict:
        """A VISIBLE sign-in that SAVES the session in a per-account persistent profile,
        so subsequent reconnects (:meth:`capture_silent`) need no manual login. Same long
        sign-in timeout as :meth:`capture`. Used for the explicit per-row Refresh fallback
        when a token is genuinely dead — the operator signs in once and is then warm.
        ``reject``: signed-in cookie values known dead, which must not end the wait
        (see :func:`select_cookies`)."""
        cfg = self._cfg(provider)
        profile = self._persist_dir(provider, profile_key)
        with signing_in(profile):  # from the reap on: Gemini's page waits instead of reaping this window
            # Chrome locks a user-data-dir; reap any stray on a worker thread (blocking
            # PowerShell) so the async caller's event loop never freezes.
            await asyncio.to_thread(self._kill_stray_chrome_on_profile, profile)
            cookies, name, password = await self._drive(
                cfg, profile, off_screen=False, timeout_s=LOGIN_TIMEOUT_S, keep_profile=True,
                reject=reject,
            )
        return {"cookie": json.dumps(cookies), "name": name, "password": password}

    async def capture_silent(self, provider: str, profile_key: str) -> dict | None:
        """Reconnect with NO operator interaction: reuse the per-account persistent profile
        in an OFF-SCREEN window on a short timeout. Three-way result the caller relies on:

        * ``{"cookie": <blob>, ...}`` (non-empty) — the session re-established itself (the
          saved Google account session is still alive).
        * ``{"cookie": "", ...}`` — a real attempt RAN but no session came back (no profile
          seeded yet, or the Google session is dead too) → the caller flags for manual login.
        * ``None`` — could not even LAUNCH Chrome (debug-port / profile-lock contention) → a
          TRANSIENT condition; the caller should retry later, NOT flag.

        Never raises — callers fall back to a visible login."""
        cfg = self._cfg(provider)
        profile = self._persist_dir(provider, profile_key)
        if not profile.exists():
            return {"cookie": "", "name": ""}  # never seeded → genuine "needs manual login"
        # the app's own reconnect on opening closed Gemini's page mid-ask here (real run 2026-11-26): from the reap on,
        # that page waits for this one instead of reaping it in turn
        with signing_in(profile):
            # Reap any stray Chrome on a worker thread (blocking PowerShell) — NEVER inline, or
            # a background silent reconnect would freeze the hub's event loop (WS / heartbeat).
            await asyncio.to_thread(self._kill_stray_chrome_on_profile, profile)
            try:
                # Silent reconnect runs OFF-SCREEN with no human typing, so no password is captured
                # (ignored); the stored one from the interactive login is what the driver reuses.
                cookies, name, _password = await self._drive(
                    cfg, profile, off_screen=True,
                    timeout_s=SILENT_RECONNECT_TIMEOUT_S, keep_profile=True,
                )
            except CdpLaunchError:
                return None  # couldn't launch Chrome (lock/port contention) → transient, retry
            except CdpLoginError:
                return {"cookie": "", "name": ""}  # launched but no session in time → needs login
        return {"cookie": json.dumps(cookies), "name": name}

    def profile_in_use(self, provider: str, profile_key: str) -> bool:
        """True while some Chrome holds this account's persistent profile — a publish, LIVE
        Manager, a "ดูบัญชีของฉัน" window the operator is browsing. Launching on it would REAP
        that window (every persistent launch kills the profile's stray Chrome first), so a
        background job must wait instead. Cheap and non-blocking: no process scan."""
        try:
            return chrome_holds_profile(self._persist_dir(provider, profile_key))
        except OSError:
            return False

    def has_persistent_profile(self, provider: str, profile_key: str) -> bool:
        """True when this account already has a seeded persistent profile on disk — i.e. a
        prior visible login saved the Google session, so a SILENT (no-window) reconnect is
        possible. The hub uses this to decide whether a proactive on-Refresh re-auth can run
        with no operator login, or whether it must wait for a one-time visible sign-in."""
        try:
            return self._persist_dir(provider, profile_key).exists()
        except OSError:
            return False

    async def inject_cookies(self, provider: str, profile_key: str, cookie_blob: str) -> bool:
        """Seed a persistent profile from a raw 'Cookie Exporter' blob with NO visible login.

        The no-UI analogue of :meth:`capture_persistent`: launch the per-account persist
        profile OFF-SCREEN at ``about:blank`` and write the cookies at the BROWSER level
        (``Storage.setCookies``), keeping the profile. Chrome persists them to the profile's
        cookie store, so a later :meth:`capture_silent` finds a live session and reconnects
        with no window. This is how a cookie-paste / extension-harvested account becomes
        silently-reconnectable (the competitor's ``CookieProfileWorker`` trick).

        Returns ``True`` iff at least one cookie was set. Best-effort: never raises (any
        failure just leaves the account on the existing dead-token → visible-login path)."""
        # Local import: cdp_publish imports THIS module, so a module-level import would be a
        # circular import. cookie_blob_to_cdp is a pure helper, safe to import lazily.
        from .cdp_publish import cookie_blob_to_cdp

        try:
            cookies = cookie_blob_to_cdp(cookie_blob)
            if not cookies:
                return False  # nothing usable in the blob → don't launch Chrome
            profile = self._persist_dir(provider, profile_key)
            profile.mkdir(parents=True, exist_ok=True)
            with signing_in(profile):  # from the reap on: Gemini's page waits instead of reaping this window
                # Reap any stray Chrome locking the dir on a worker thread (blocking PowerShell)
                # so the caller's event loop never freezes.
                await asyncio.to_thread(self._kill_stray_chrome_on_profile, profile)
                last_err: Exception | None = None
                for _ in range(LAUNCH_ATTEMPTS):
                    port = _free_port()
                    try:
                        proc = await asyncio.to_thread(
                            self._launch, "about:blank", profile, port, True
                        )
                    except OSError as e:
                        last_err = e  # spawn failed (e.g. SxS) — retry on a fresh port
                        continue
                    try:
                        ws_url = await self._browser_ws(port, LAUNCH_TIMEOUT_S)
                    except CdpLoginError as e:
                        last_err = e
                        await asyncio.to_thread(self._teardown, proc, profile, True)
                        continue
                    try:
                        async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
                            self._id = 0
                            await self._cmd(ws, "Storage.setCookies", {"cookies": cookies})
                        return True
                    except (OSError, websockets.WebSocketException, CdpLoginError) as e:
                        last_err = e
                    finally:
                        await asyncio.to_thread(self._teardown, proc, profile, True)
            log.warning("inject_cookies could not seed %s (%s)", profile.name, last_err)
            return False
        except Exception:  # a best-effort seed must never crash the caller
            log.exception("inject_cookies crashed for %s-%s", provider, profile_key)
            return False

    def remove_profile(self, provider: str, profile_key: str) -> None:
        """Delete a per-account persistent profile (its account was removed). Best-effort."""
        profile = self._persist_dir(provider, profile_key)
        self._kill_stray_chrome_on_profile(profile)
        _rmtree_retry(profile)

    def list_persistent_profiles(self, provider: str) -> list[str]:
        """Profile keys (account ids) of every persistent profile on disk for ``provider``,
        NEWEST first. Lets the hub find a SIBLING profile that still holds a live Google
        session when an account's OWN profile was stranded by a delete+re-add — that mints a
        fresh random id, so the new profile dir is empty while the real saved session lives on
        under the old id. Best-effort: any scan error → []. [[flow-refresh-pops-login-profile-id-desync]]"""
        prefix = f"{PERSIST_PREFIX}{provider}-"
        found: list[tuple[float, str]] = []
        try:
            for d in self._profiles_root.glob(f"{prefix}*"):
                if not d.is_dir():
                    continue
                try:
                    mtime = d.stat().st_mtime
                except OSError:
                    mtime = 0.0
                found.append((mtime, d.name[len(prefix):]))
        except OSError:
            return []
        found.sort(reverse=True)
        return [key for _mtime, key in found]

    def profile_has_google_session(self, provider: str, profile_key: str) -> bool:
        """True iff this persistent profile's on-disk cookie store still holds a date-valid
        ``.google.com`` SSO cookie — i.e. it could silently re-establish the Flow session. A cheap, no-Chrome pre-filter so the hub
        only launches an off-screen reconnect against a profile that actually carries a live
        login. Best-effort: any read error → False. [[flow-refresh-pops-login-profile-id-desync]]"""
        rows = _query_cookie_store(
            self._persist_dir(provider, profile_key),
            "select host_key, name, expires_utc from cookies",
        )
        if not rows:
            return False  # no store, or one that could not be read
        # Chrome ``expires_utc`` = microseconds since 1601-01-01; 0 = a session cookie (no expiry).
        now_us = _chrome_now_us()
        sso_names = _GOOGLE_SSO_NAMES  # shared with has_live_google_sso so the two can't drift

        def _live(host_sub: str, name_pred) -> bool:
            return any(
                host_sub in (h or "") and name_pred(n or "") and (e == 0 or e > now_us)
                for h, n, e in rows
            )

        # The SSO jar alone since 2026-10-22: labs.google's NextAuth (the session-token this
        # also required) is gone, and Flow authenticates with the Google jar itself (flow_auth).
        return _live("google.com", lambda n: n in sso_names)

    def adopt_persistent_profile(self, provider: str, src_key: str, dst_key: str) -> bool:
        """Reclaim an ORPHAN persistent profile: move ``src``'s saved Google session under
        ``dst``'s id so the dst account's OWN future silent reconnects work directly (no
        re-scan). Heals a delete+re-add that stranded the real session under the old id.

        Best-effort: kills stray Chrome on both dirs, removes the (empty) dst, then renames
        src → dst; returns False (leaving both dirs intact) on any failure — the caller has
        already adopted the cookie, so a failed move only costs a re-scan next cycle.
        [[flow-refresh-pops-login-profile-id-desync]]"""
        if not src_key or src_key == dst_key:
            return False
        src = self._persist_dir(provider, src_key)
        dst = self._persist_dir(provider, dst_key)
        if not src.exists():
            return False
        try:
            with signing_in(dst):  # the account's own profile, where Gemini's page runs: not opened over mid-move
                self._kill_stray_chrome_on_profile(src)
                self._kill_stray_chrome_on_profile(dst)
                if dst.exists():
                    _rmtree_retry(dst)
                if dst.exists():
                    return False  # couldn't clear the (locked) dst → don't risk a half-done move
                if not src.exists():
                    return False  # src vanished during the clear → nothing to move (re-scan next cycle)
                os.replace(src, dst)
                return True
        except OSError:
            log.warning("could not adopt profile %s → %s", src.name, dst.name)
            return False

    async def _drive(
        self, cfg: ProviderLogin, profile: Path, *,
        off_screen: bool, timeout_s: float, keep_profile: bool,
        reject: frozenset[str] = frozenset(),
    ) -> tuple[list[dict], str, str]:
        """Launch Chrome on a fresh debug port, wait for the sign-in cookie, and return
        ``(cookie_blobs, account_name, typed_password)`` (password only for ``capture_password``
        providers, else ""). Launch (with a fixed port) can fail to expose
        DevTools if the port got taken — retry with a fresh port before giving up; the
        sign-in wait only runs once we have a working debug connection. ``keep_profile``
        leaves the user-data-dir in place (persistent) instead of deleting it (throwaway).

        Retry policy differs by visibility, deliberately:
        * OFF-SCREEN (silent reconnect): the window is invisible, so relaunching on a failed
          debug connect is free and clears transient port/lock contention — keep the loop.
        * VISIBLE (interactive sign-in): if Chrome is ALIVE but never exposed DevTools, the
          debug port is being BLOCKED (RemoteDebuggingAllowed=0 / AV / firewall). Relaunching
          there would ``taskkill`` the window the user is typing credentials into and reopen a
          fresh one — the "เด้งปิดแล้วเปิดใหม่ ล็อกอินไม่ได้" bug. So we DON'T loop on a live
          window: we stop and raise :class:`CdpDebugPortBlockedError` so the caller can fall
          back to the extension capture. We only relaunch a VISIBLE attempt when Chrome
          actually DIED on launch (nothing on screen to lose)."""
        launch_timeout = LAUNCH_TIMEOUT_S if off_screen else LAUNCH_TIMEOUT_VISIBLE_S
        last_err: Exception | None = None
        for _ in range(LAUNCH_ATTEMPTS):
            port = _free_port()
            # Force the sign-in window's UI language (English by default) for providers that opt
            # in (TikTok): a browser --lang flag on the initial load, gated on TIKTOK_UI_LOCALE so
            # TRIPLE_TIKTOK_LOCALE="" disables it. No ?lang= on the URL (see force_ui_locale).
            # [[tiktok-thai-ui-selectors]]
            ui_lang = TIKTOK_UI_LOCALE if (cfg.force_ui_locale and TIKTOK_UI_LOCALE) else ""
            try:
                proc = await asyncio.to_thread(
                    self._launch, cfg.url, profile, port, off_screen, ui_lang
                )
            except OSError as e:
                # The Chrome spawn ITSELF failed before we ever connected — e.g. SxS
                # [WinError 14001] on a frozen build, or chrome.exe vanished mid-add. Treat it
                # as a launch failure (CdpLaunchError, raised from last_err after the loop) so
                # the caller falls back to the extension capture instead of dead-ending on the
                # hub's generic ``except Exception``. Retry in case it's transient.
                last_err = e
                log.warning("Chrome spawn failed on attempt: %s", e)
                continue
            try:
                ws_url = await self._browser_ws(port, launch_timeout)
            except CdpLoginError as e:
                last_err = e
                # Check liveness BEFORE teardown kills it: alive-but-unreachable ⇒ port blocked.
                chrome_alive = proc.poll() is None
                await asyncio.to_thread(self._teardown, proc, profile, keep_profile)
                if not off_screen and chrome_alive:
                    # The user's login window is up but the debug port never answered — an
                    # environment block (policy / AV / firewall) that no relaunch can fix.
                    # Stop instead of killing+reopening the window the user is signing into.
                    raise CdpDebugPortBlockedError(debug_port_block_reason()) from e
                continue
            try:
                result = await self._await_login(
                    ws_url, cfg, timeout_s, on_screen=not off_screen,
                    **({"reject": reject} if reject else {}),
                )
            finally:
                # A PERSISTENT profile must flush its cookies to disk before the kill, or a fresh
                # login's sessionid is lost and the next launch (the publish step) opens it
                # logged-OUT. Close Chrome cleanly first; _teardown's _kill_tree is the fallback.
                # Throwaway profiles are deleted anyway, so skip the dance. [[tiktok-post-step-logout-cookie-overwrite]]
                if keep_profile and proc.poll() is None:
                    # A check passed at sign-in counts for the first post too. Only a window a
                    # person used: an off-screen renewal would swap a checked fingerprint for a
                    # fresh one. [[tiktok-verify-every-post-session-cookies]]
                    if not off_screen and any(
                        cookie_wanted({"domain": d}, TIKTOK_SESSION_DOMAINS)
                        for d in cfg.cookie_domains
                    ):
                        await self._keep_session(ws_url, profile)
                    await self._graceful_close(ws_url, proc)
                await asyncio.to_thread(self._teardown, proc, profile, keep_profile)
            return result
        # Every attempt failed to bring up a debug browser — a launch/contention failure
        # (CdpLaunchError), distinct from a sign-in timeout (which propagates from
        # _await_login above as a plain CdpLoginError). Lets capture_silent treat
        # "couldn't launch" as retry-later, not "session dead".
        raise CdpLaunchError(str(last_err) if last_err else "could not start a debug browser")

    async def _keep_session(self, ws_url: str, profile: Path) -> None:
        """Keep the TikTok session cookies of the Chrome about to close (see
        :data:`TIKTOK_SESSION_FILE`). Best-effort: a miss only means the next launch starts a new
        browser session, as every launch did before."""
        try:
            async with websockets.connect(
                ws_url, max_size=None, open_timeout=BROWSER_CLOSE_TIMEOUT_S, proxy=None
            ) as ws:
                self._id = 0
                res = await asyncio.wait_for(
                    self._cmd(ws, "Storage.getCookies"), timeout=BROWSER_CLOSE_TIMEOUT_S
                )
        except (
            OSError, websockets.WebSocketException, CdpLoginError, asyncio.TimeoutError, ValueError
        ):
            return
        await asyncio.to_thread(keep_tiktok_session, profile, (res or {}).get("cookies") or [])

    async def _graceful_close(self, ws_url: str, proc: subprocess.Popen) -> None:
        """Ask Chrome to close CLEANLY (CDP ``Browser.close``) so it FLUSHES its in-memory
        cookies to the profile's on-disk store before teardown force-kills it. Without this, a
        ``_kill_tree`` right after a fresh TikTok login drops the just-minted ``sessionid`` (set
        over XHR, not yet committed to the Cookies DB), leaving the PERSISTENT profile logged-OUT
        — the publish step opens it and TikTok bounces to /login (the "เพิ่ง add แล้วโพสต์ให้
        login ใหม่" bug). Best-effort: any failure just falls through to the kill, and a clean
        exit makes that kill a no-op. [[tiktok-post-step-logout-cookie-overwrite]]"""
        try:
            async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
                self._id = 0
                # Chrome may close before acking, so don't wait forever for the reply.
                await asyncio.wait_for(
                    self._cmd(ws, "Browser.close"), timeout=BROWSER_CLOSE_TIMEOUT_S
                )
        except (OSError, websockets.WebSocketException, CdpLoginError, asyncio.TimeoutError):
            return  # couldn't connect / no ack — the kill fallback in _teardown handles it
        # Let Chrome unwind and commit the cookie store on its own before the kill fallback.
        for _ in range(GRACEFUL_CLOSE_STEPS):
            if proc.poll() is not None:
                return
            await asyncio.sleep(GRACEFUL_CLOSE_POLL_S)

    @staticmethod
    def _teardown(proc: subprocess.Popen, profile: Path, keep_profile: bool) -> None:
        """Kill the Chrome tree. Throwaway profiles are deleted; persistent ones are kept
        (we only pause to let Windows release the user-data-dir lock for the next launch).

        For persistent profiles, prefer :meth:`_graceful_close` BEFORE this so Chrome flushes
        its cookies — ``_kill_tree`` here is the fallback when the clean close didn't take."""
        _kill_tree(proc)
        if keep_profile:
            time.sleep(0.4)
        else:
            _rmtree_retry(profile)

    def _kill_stray_chrome_on_profile(self, profile: Path) -> None:
        """Instance shim for :func:`kill_stray_chrome_on_profile` (kept so existing callers and
        their tests keep working)."""
        kill_stray_chrome_on_profile(profile)

    def _launch(
        self, url: str, profile: Path, port: int, off_screen: bool = False, ui_lang: str = ""
    ) -> subprocess.Popen:
        profile.mkdir(parents=True, exist_ok=True)
        # The last Chrome on a persistent profile was killed, not closed: without this the
        # window opens with "Restore pages? Chrome didn't shut down correctly" (chrome_clean_exit).
        mark_exited_cleanly(profile)
        args = [
            self._chrome,
            f"--user-data-dir={profile}",
            # A FIXED non-zero port — NOT 0. Port 0 makes Chrome set
            # navigator.webdriver=true, which Google rejects at sign-in
            # ("this browser or app may not be secure"); a specific port does not.
            f"--remote-debugging-port={port}",
            "--remote-allow-origins=*",  # allow our CDP WebSocket connection
            "--no-first-run",
            "--no-default-browser-check",
            HIDE_CRASH_RESTORE_BUBBLE,
            f"--window-size={WINDOW_W},{WINDOW_H}",
        ]
        if ui_lang:
            # Force Chrome's UI locale (and the Accept-Language it derives) so the FIRST,
            # command-line-loaded page renders in this language — the sign-in page loads before we
            # can attach CDP, so this browser-level flag is the only lever for it. Scoped to
            # providers that opt in via force_ui_locale (TikTok). [[tiktok-thai-ui-selectors]]
            args.append(f"--lang={ui_lang}")
        if off_screen:
            # Silent reconnect: keep the window invisible (far off every monitor) and stop
            # Chrome throttling it as an unfocused/occluded background tab, so the OAuth
            # redirect that re-mints the session still runs at full speed (the same flags
            # the off-screen publish path uses). [[tiktok-publish-upload-stall]]
            args += [
                "--window-position=-32000,-32000",
                "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding",
            ]
        else:
            # VISIBLE login: force a centered, on-screen position. Without this, a profile
            # previously driven off-screen (silent reconnect) makes Chrome restore the login
            # window at -32000,-32000 — invisible, "ไปซ่อนอยู่ไหนก็ไม่รู้". This pins it
            # centered so it always "เด้งกลางจอ".
            args.append(f"--window-position={_centered_position()}")
        args.append(url)
        log.info(
            "launching login Chrome on port %d: %s%s",
            port, profile.name, " (off-screen)" if off_screen else "",
        )
        # Clear the inherited PyInstaller _MEIPASS DLL dir for the spawn so this Chrome can't
        # fail with SxS [WinError 14001] (see launcher.spawn_clean_dll_dir); on macOS start it
        # through LaunchServices (launcher.popen_chrome).
        proc = popen_chrome(
            args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **_spawn_kwargs()
        )
        if not off_screen:
            # Brand the VISIBLE sign-in window with the Triple Bot taskbar/title-bar icon so
            # it reads as ours, not a stray Chrome. Best-effort, non-blocking, Windows-only;
            # skipped for the off-screen silent-reconnect window (nothing to see).
            _brand_chrome_window(proc.pid)
        return proc

    async def _browser_ws(self, port: int, timeout_s: float = LAUNCH_TIMEOUT_S) -> str:
        """Discover the browser DevTools WebSocket URL via the HTTP /json endpoint.
        Chrome only writes the DevToolsActivePort *file* for port 0, so with a fixed
        port we ask /json/version directly (we already know the port). On timeout, log the
        LAST failure cause — connection-refused (policy/AV/firewall block) vs slow start vs a
        non-Chrome 200 (port hijacked) — so a field log can tell a blocked machine apart from a
        merely slow one."""
        url = f"http://127.0.0.1:{port}/json/version"
        deadline = time.monotonic() + timeout_s
        last_err = "no response"
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            while time.monotonic() < deadline:
                try:
                    resp = await client.get(url)
                    if resp.status_code == 200:
                        ws = resp.json().get("webSocketDebuggerUrl")
                        if ws:
                            return ws
                        last_err = "HTTP 200 without webSocketDebuggerUrl (port taken by another app?)"
                    else:
                        last_err = f"HTTP {resp.status_code}"
                except (httpx.HTTPError, ValueError) as e:
                    last_err = f"{type(e).__name__}: {e}"  # debug server not up yet / refused
                await asyncio.sleep(0.3)
        log.warning(
            "Chrome debug endpoint on port %d never came up within %.0fs: %s",
            port, timeout_s, last_err,
        )
        raise CdpLoginError(f"Chrome did not expose a debugging endpoint ({last_err})")

    async def _await_login(
        self, ws_url: str, cfg: ProviderLogin, timeout_s: float = LOGIN_TIMEOUT_S,
        on_screen: bool = False, reject: frozenset[str] = frozenset(),
    ) -> tuple[list[dict], str, str]:
        deadline = time.monotonic() + timeout_s
        self._id = 0
        # Last non-empty password seen in the sign-in form (capture_password providers only).
        # Kept across polls because the field is cleared the instant the form submits, so the
        # value must be grabbed WHILE the human is still on the login page. [[facebook-continue-chooser-breaks-scan-and-login]]
        typed_password = ""
        try:
            async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
                # A VISIBLE login must land where the user can see it. The --window-position
                # flag is ignored once a profile has saved bounds (a prior off-screen silent
                # reconnect parks Chrome at -32000,-32000 and Chrome remembers it), so command
                # the window onto the primary monitor over CDP — authoritative, unlike the flag.
                if on_screen:
                    await self._bring_window_on_screen(ws)
                clicked = False
                parked_at: float | None = None  # when the tab settled on Google's sign-in form
                sso_nav_at = 0.0  # earliest monotonic time we may drive the tab home (sso_domain)
                # Hold off the sign-in CTA until the landing page has had cta_delay_s to set
                # its per-device trust cookies (TikTok pre-warm — see ProviderLogin.cta_delay_s).
                cta_ready_at = time.monotonic() + cfg.cta_delay_s
                while time.monotonic() < deadline:
                    # Auto-advance the landing page to the provider's sign-in
                    # (best-effort). For labs we re-run every poll (cta_repeat): a
                    # single synthetic click can land before the CTA is wired or fail
                    # to navigate, leaving the user stuck on the marketing page; the JS
                    # self-gates to the landing host so repeating it is a safe no-op
                    # once sign-in is up. TikTok keeps the click-once behaviour (its
                    # header login button vanishes after the modal opens).
                    if (
                        cfg.cta_js
                        and (cfg.cta_repeat or not clicked)
                        and time.monotonic() >= cta_ready_at
                    ):
                        clicked = bool(await self._eval_page(ws, cfg.cta_js))
                    # Grab the password the operator is typing BEFORE the signed-in cookie
                    # appears (the field is wiped on submit). Best-effort; never blocks sign-in.
                    if cfg.capture_password:
                        with contextlib.suppress(Exception):
                            seen = await self._eval_page(ws, _PASSWORD_PEEK_JS)
                            if isinstance(seen, str) and seen:
                                typed_password = seen
                    # Read cookies at the BROWSER level (never leaves a page session open).
                    cookies = (await self._cmd(ws, "Storage.getCookies")).get("cookies", [])
                    blobs = select_cookies(cookies, cfg, reject)
                    if cfg.signed_in_js:
                        blobs, parked_at = await self._signed_in_page(
                            ws, cfg, blobs, on_screen=on_screen, parked_at=parked_at
                        )
                    if blobs:
                        # Signed in. For labs, FORCE a fresh re-mint before harvesting: the
                        # session-token cookie present right now may wrap a stale ~1h access
                        # token (the page hasn't refreshed it), and harvesting it cold yields a
                        # DEAD token → a verify 401 → the false "expired" loop. An explicit
                        # /fx/api/auth/session fetch re-mints + rotates the cookie; re-read so we
                        # return the FRESH one. Best-effort: a re-mint hiccup keeps the original
                        # blobs (no worse than before). [[flow-refresh-false-expired-401-probe]]
                        if cfg.remint_session:
                            blobs = await self._remint_labs_session(
                                ws, cfg, blobs, deadline=deadline, on_screen=on_screen
                            )
                        # Best-effort read of the account name (e.g. the TikTok @handle) —
                        # cosmetic, NEVER lets a scrape hiccup throw away cookies. The helper
                        # handles reload_for_name (TikTok) and account_nav (YouTube) internally.
                        name = await self._read_account_name(ws, cfg)
                        return blobs, name, typed_password
                    # OUR cookie isn't there — but for a provider that signs in on someone
                    # else's host (sso_domain), a live SSO cookie means the human is ALREADY
                    # done and simply landed somewhere that never asks us for a session. Waiting
                    # longer cannot help; drive the tab home so the provider mints its own
                    # cookie, then let the next poll harvest it.
                    # [[flow-ui-moved-to-flow-google-com-mint-has-no-page]]
                    if (
                        cfg.sso_domain
                        and cfg.cookie_domains
                        and time.monotonic() >= sso_nav_at
                        and has_live_google_sso(cookies, cfg.sso_domain)
                    ):
                        navigated = await self._eval_page(
                            ws, nav_home_js(cfg.sso_home_url or cfg.url, cfg.cookie_domains[0])
                        )
                        # Throttle only a nav that ACTUALLY fired. While the tab sits on a
                        # sign-in host the JS self-gates to a no-op (returns false); stamping
                        # then would push the timer for nothing and delay the real drive-home
                        # the moment the human lands back on flow.google.com.
                        if navigated:
                            sso_nav_at = time.monotonic() + SSO_HOME_NAV_EVERY_S
                    await asyncio.sleep(POLL_S)
        except (OSError, websockets.WebSocketException) as e:
            raise CdpLoginError(f"DevTools connection failed: {e}") from e
        raise CdpLoginError("sign-in not detected (timed out)")

    async def _signed_in_page(
        self, ws, cfg: ProviderLogin, blobs: list[dict] | None, *,
        on_screen: bool, parked_at: float | None,
    ) -> tuple[list[dict] | None, float | None]:
        """Trust ``cfg``'s signed-in cookie only once the TAB is signed in. Returns the jar to
        harvest (None = keep polling) and when the tab parked on Google's sign-in form.

        THE COOKIE ON DISK IS NOT A SIGN-IN, again: a persistent profile keeps flow.google.com's
        OSID from its last session, so the first poll of every reconnect found it before Google had
        looked at the session, and harvested THAT jar. Measured on the operator's profile
        2026-11-02: the first poll (0.4 s) read OSID and __Secure-1PSIDTS as of 10-18, a jar
        flow.google.com calls signed out; 2 s later the tab was on flow.google.com signed in,
        Google had rotated OSID, both PSIDTS and SIDCC, and that jar read ULTRA x20 with 18,183
        credits. So every app start and every Refresh "reconnected" a live session as expired.
        The jar is now taken when the tab is on ``signed_in_host`` and ``signed_in_js`` holds,
        and read again at that moment.

        The page is found from the target list first, so nothing attaches to Google's sign-in
        form while a human types a password into it. Off-screen nobody can: a tab that stays
        there for OFFSCREEN_SIGNIN_GIVEUP_S means the session is really gone, and the caller gets
        that answer instead of waiting out the whole silent timeout."""
        hosts = await self._page_hosts(ws)
        page_host = cfg.signed_in_page_host or cfg.signed_in_host
        if blobs and page_host in hosts and await self._eval_page(
            ws, cfg.signed_in_js, await_promise=True
        ):
            cookies = (await self._cmd(ws, "Storage.getCookies")).get("cookies", [])
            return select_cookies(cookies, cfg), None
        if on_screen or not hosts or not all(is_google_signin_host(h) for h in hosts):
            return None, None
        now = time.monotonic()
        if parked_at is None:
            return None, now
        if now - parked_at >= OFFSCREEN_SIGNIN_GIVEUP_S:
            raise CdpLoginError("Google asks to sign in again — the saved session is gone")
        return None, parked_at

    async def _page_hosts(self, ws) -> list[str]:
        """Hosts of the web pages open in this Chrome, read off the target list (no attach)."""
        infos = (await self._cmd(ws, "Target.getTargets")).get("targetInfos", [])
        return [
            (urlparse(str(t.get("url"))).hostname or "").lower()
            for t in infos
            if t.get("type") == "page" and str(t.get("url") or "").startswith("http")
        ]

    async def _remint_labs_session(
        self, ws, cfg: ProviderLogin, blobs: list[dict], *, deadline: float, on_screen: bool
    ) -> list[dict]:
        """A labs cookie is already on disk — make Google mint a NEW session before harvesting.

        THE COOKIE ON DISK IS NOT A SIGN-IN. A seeded persistent profile keeps its labs
        session-token for weeks, while the Google access token that cookie wraps dies within a
        day. So this branch is entered on the FIRST poll of every reconnect, and whatever it
        harvests is what the hub verifies. Three things were measured on the operator's own
        profile (2026-09-21, [[flow-refresh-cannot-escape-a-stale-session-token]]):

        * Chrome launched at cfg.url lands on flow.google.com (labs.google 308s there), so the
          tab has to be DRIVEN to labs.google before any same-origin read can run.
        * ``sso_home_url`` (/fx/api/auth/signin) is NextAuth's sign-in PAGE — a form with a
          "Sign in with Google" button — not an auto-redirect. Nothing mints until that button is
          pressed. The old loop drove the tab there, read /session on that very page (200,
          ``r.ok``), declared victory and harvested the same dead token; 7 silent reconnects and
          every Refresh from 09-17 to 09-20 ended that way.
        * /fx/api/auth/session rotates the session-token cookie on every read but returns the
          SAME access_token, so neither "the fetch landed" nor "the cookie changed" proves a
          mint. Only a DIFFERENT access token does — that is the acceptance test here.

        So: drive home, read the token the stale session reports (baseline), press the provider
        button (cfg.cta_js, which self-gates to our hosts), and keep reading until the token
        differs. Navigation and the button are both throttled by SSO_HOME_NAV_EVERY_S — a nav or
        a click fired mid-OAuth cancels the hop that is about to set our cookie — and NEITHER
        fires while the tab is on Google's own sign-in host: that is where a human types, and a
        VISIBLE window waits for them there until the sign-in deadline instead of spending the
        re-mint budget (an off-screen one cannot be signed into, so it gives up on budget and
        lets the hub's verify flag the row for a manual login). If the token never changes in
        REMINT_ATTEMPTS polls the cookie is harvested as-is: the hub's verify is the arbiter, and
        a proactive re-mint of a still-live token legitimately comes back unchanged."""
        can_nav = bool(cfg.sso_home_url and cfg.cookie_domains)
        home_js = nav_home_js(cfg.sso_home_url, cfg.cookie_domains[0]) if can_nav else ""
        own_host = cfg.cookie_domains[0] if cfg.cookie_domains else ""
        # Both throttles start OPEN: the first off-host probe drives home at once, the first
        # stale read presses the button at once. No blind pre-loop navigation — the outer poll's
        # CTA may already have sent the tab to Google's sign-in host, and a nav there cancels it.
        remint_nav_at = 0.0  # earliest we may drive the tab home
        cta_at = 0.0  # earliest we may press the provider's sign-in button
        baseline: str | None = None  # the access token the STALE session reports
        minted = False
        host = ""
        attempts_left = REMINT_ATTEMPTS
        while True:
            host, token = remint_probe(
                await self._eval_page(ws, _REMINT_JS, await_promise=True)
            )
            if token is not None:
                if baseline is None:
                    baseline = token
                elif token and token != baseline:
                    minted = True
                    break
            now = time.monotonic()
            if is_google_signin_host(host) and on_screen:
                # A human is signing in. Never navigate away, never count it as a failed
                # attempt; the callback will land on our host by itself when they finish.
                if now >= deadline:
                    raise CdpLoginError("sign-in not detected (timed out)")
            else:
                attempts_left -= 1
                if attempts_left <= 0:
                    break
                if own_host and own_host in host:
                    # Home, and the session read as stale → press "Sign in with Google" so
                    # NextAuth runs the OAuth round-trip that actually issues a new token.
                    if baseline is not None and cfg.cta_js and now >= cta_at:
                        cta_at = now + SSO_HOME_NAV_EVERY_S
                        await self._eval_page(ws, cfg.cta_js)
                elif can_nav and not is_google_signin_host(host) and now >= remint_nav_at:
                    # Off our host and NOT on Google's sign-in page (flow.google.com, a blank
                    # tab, the post-callback landing) → drive home again, throttled.
                    remint_nav_at = now + SSO_HOME_NAV_EVERY_S
                    await self._eval_page(ws, home_js)
            await asyncio.sleep(REMINT_RETRY_S)
        if not minted:
            # Say WHERE we ended up — "the tab never got home", "Google never issued a new
            # token" and "a human never signed in" are different bugs with the same symptom,
            # and this log line is the only thing that tells them apart.
            if baseline is None:
                log.warning(
                    "labs re-mint never landed (tab stuck on %s) — harvesting the cookie "
                    "as-is; its token may be stale", host or "?",
                )
            else:
                log.warning(
                    "labs re-mint did not yield a new access token (tab at %s) — harvesting "
                    "the cookie as-is; the hub's verify decides", host or "?",
                )
        await asyncio.sleep(REMINT_SETTLE_S)
        cookies = (await self._cmd(ws, "Storage.getCookies")).get("cookies", [])
        return select_cookies(cookies, cfg) or blobs

    async def _read_account_name(self, ws, cfg: ProviderLogin) -> str:
        """Best-effort read of the signed-in account name (e.g. a TikTok @handle) right after
        the session cookie appears. Purely cosmetic — NEVER raises, so a scrape hiccup can't
        throw away the captured cookies (the caller falls back to a generic label).

        For providers flagged ``reload_for_name`` (TikTok), force ONE reload first: the login
        mints the session over XHR without a navigation, so the page's SSR state
        (``__UNIVERSAL_DATA_FOR_REHYDRATION__``) and ``SIGI_STATE`` still describe the
        logged-OUT initial render and the @handle isn't embedded yet. Reloading re-fetches SSR
        WITH the new session cookie, so the logged-in user's uniqueId is present. For providers
        flagged ``account_nav`` (YouTube), force a navigation to ``cfg.url`` first instead: the
        post-login redirect can leave the tab on a Google page with no provider app-config
        (youtube.com's ``ytcfg``), so account_js returns "" until the provider origin loads. The
        read still retries ``ACCOUNT_NAME_ATTEMPTS`` times for slow loads.
        [[tiktok-account-shows-generic-label]] [[multi-platform-publish]]"""
        if not cfg.account_js:
            return ""
        if cfg.reload_for_name:
            try:
                # reload() returns synchronously (undefined); the page then navigates and the
                # next _eval_page re-attaches to the same (reloaded) tab to read fresh SSR.
                await self._eval_page(ws, "location.reload()")
            except Exception:  # best-effort — the read loop below still tries the live page
                pass
            await asyncio.sleep(ACCOUNT_NAME_RELOAD_SETTLE_S)
        if cfg.account_nav:
            # Cookies are already captured, so navigating is safe. Force the provider origin
            # (e.g. youtube.com) so its app-config (ytcfg) loads before the name read.
            try:
                await self._navigate(ws, cfg.url)
            except Exception:  # best-effort — the read loop below still tries the live page
                pass
            await asyncio.sleep(ACCOUNT_NAME_NAV_SETTLE_S)
        name = ""
        for _ in range(ACCOUNT_NAME_ATTEMPTS):
            try:
                # account_js may be async (YouTube's account_menu fetch) — await the Promise.
                val = await self._eval_page(ws, cfg.account_js, await_promise=True)
            except Exception:  # cosmetic only — keep the login
                val = ""
            if isinstance(val, str) and val:
                name = val  # remember it (real name OR a "dbg:" reason)
                # A "dbg:<reason>" return means a DETERMINISTIC read failure (the caller logs it
                # + drops it); only a real name stops the retry early. An empty "" = transient
                # (page/ytcfg not ready) → keep polling. [[multi-platform-publish]]
                if not val.startswith("dbg:"):
                    log.info("resolved signed-in account name for %s", cfg.url)
                    return val
            await asyncio.sleep(ACCOUNT_NAME_POLL_S)
        if not name:
            log.info("account name read empty for %s — using generic label", cfg.url)
        return name

    async def _bring_window_on_screen(self, ws) -> None:
        """Move the login window onto the primary monitor via CDP so the user always sees it
        centered — overriding any off-screen bounds Chrome restored from the profile. Two
        steps (state→bounds) because a window restored maximized/minimized rejects left/top
        in the same call. Retries briefly (the page target renders a beat after connect) and
        is best-effort: a failure just leaves the --window-position hint."""
        left, top = _centered_left_top()
        for _ in range(4):
            try:
                infos = (await self._cmd(ws, "Target.getTargets")).get("targetInfos", [])
                page = next((t for t in infos if t.get("type") == "page"), None)
                if not page:
                    await asyncio.sleep(0.4)
                    continue
                win = await self._cmd(
                    ws, "Browser.getWindowForTarget", {"targetId": page["targetId"]}
                )
                window_id = win.get("windowId")
                if window_id is None:
                    return
                # Normalize first (maximized/minimized can't take left/top), then place.
                await self._cmd(
                    ws, "Browser.setWindowBounds",
                    {"windowId": window_id, "bounds": {"windowState": "normal"}},
                )
                await self._cmd(
                    ws, "Browser.setWindowBounds",
                    {"windowId": window_id, "bounds": {
                        "left": left, "top": top, "width": WINDOW_W, "height": WINDOW_H,
                    }},
                )
                log.info("login window repositioned on-screen at %d,%d", left, top)
                return
            except CdpLoginError:
                return  # CDP rejected the command — leave the flag's position, don't loop
        log.info("could not find a page target to reposition the login window")

    async def _drive_oauth(
        self,
        profile: Path,
        dialog_url: str,
        success_marker: str,
        timeout_s: float,
        keep_profile: bool = False,
    ) -> dict:
        """Launch Chrome at an OAuth dialog and wait for the redirect to ``success_marker``.
        Mirrors :meth:`_drive`'s launch-retry (a fixed debug port can be taken → retry on a
        fresh port) but waits on a URL redirect instead of a sign-in cookie. Persistent
        OAuth profiles are kept; throwaway profiles are deleted. [[multi-platform-publish]]"""
        # A PERSISTENT OAuth profile (persist-facebook-connect) can still be locked by a Chrome
        # from an earlier connect the user closed or cancelled. Chrome does not fail loudly on a
        # locked user-data-dir — it hands off to the running instance and exits, so our debug
        # port dies under us and the whole flow ends in "no close frame received or sent". Every
        # sibling launch path already reaps first (see capture_persistent); this one didn't, and
        # that asymmetry IS the bug. Threaded: the reaper shells out to PowerShell, and blocking
        # the loop here would stall the extension keepalive.
        # [[facebook-cdp-page-vs-personal-profile]]
        if keep_profile:
            await asyncio.to_thread(kill_stray_chrome_on_profile, profile)
        last_err: Exception | None = None
        for _ in range(LAUNCH_ATTEMPTS):
            port = _free_port()
            proc = await asyncio.to_thread(self._launch, dialog_url, profile, port, False)
            try:
                ws_url = await self._browser_ws(port)
            except CdpLoginError as e:
                last_err = e
                await asyncio.to_thread(self._teardown, proc, profile, keep_profile)
                continue
            try:
                return await self._await_oauth_redirect(ws_url, dialog_url, success_marker, timeout_s)
            except CdpLoginError as e:
                # The browser went away mid-flow (closed window, crash, hand-off to a stray we
                # failed to reap). Retry on a fresh port + a fresh reap rather than failing the
                # whole connect on one dropped socket — but only for a CONNECTION failure; a
                # user-cancel or a genuine timeout must surface immediately, not loop.
                if "DevTools connection failed" not in str(e):
                    raise
                last_err = e
                if keep_profile:
                    await asyncio.to_thread(kill_stray_chrome_on_profile, profile)
                continue
            finally:
                await asyncio.to_thread(self._teardown, proc, profile, keep_profile)
        raise CdpLaunchError(str(last_err) if last_err else "could not start a debug browser")

    async def _await_oauth_redirect(
        self, ws_url: str, dialog_url: str, success_marker: str, timeout_s: float
    ) -> dict:
        """Poll the active tab's ``location.href`` until it reaches ``success_marker`` (the
        backend callback). Two wrinkles this handles:

        * an ``error`` param ON the callback = the user cancelled/denied;
        * a post-login BOUNCE — when the throwaway profile starts logged-out, Facebook runs a
          fresh sign-in (often with a checkpoint / "remember password" interstitial) and drops
          the tab on the HOME FEED (e.g. ``facebook.com/?checkpoint_src=any``) instead of
          returning to the consent dialog. We detect "logged in (``c_user`` cookie) but NOT on
          the dialog" and re-open ``dialog_url`` so consent shows. The ``c_user`` gate means we
          never re-navigate while the user is still typing their password. [[multi-platform-publish]]
        """
        deadline = time.monotonic() + timeout_s
        self._id = 0
        marker = success_marker.lower()
        renavs = 0
        profile: dict = {}
        try:
            async with websockets.connect(ws_url, max_size=None, proxy=None) as ws:
                while time.monotonic() < deadline:
                    url = await self._eval_page(ws, "location.href")
                    if isinstance(url, str) and url:
                        low = url.lower()
                        if marker in low:
                            # Reached the backend callback. FB appends ?error=access_denied&
                            # error_reason=user_denied here when the user cancels/denies.
                            if "error" in low:
                                raise CdpLoginError("ผู้ใช้ยกเลิก/ปฏิเสธสิทธิ์ Facebook")
                            return profile  # consent granted; backend has the code
                        if "facebook.com" in low and (
                            "/dialog/oauth" in low or "/privacy/consent" in low
                        ):
                            found = await self._facebook_oauth_profile(ws)
                            if found.get("name"):
                                profile = {**profile, **found}
                        # Logged in but bounced off the dialog (home feed / checkpoint landing)
                        # → re-open the consent dialog. Skip while ON the dialog/consent page so
                        # we don't interrupt the user reading it. Capped to avoid a re-nav loop.
                        if (
                            renavs < _OAUTH_MAX_RENAVS
                            and "facebook.com" in low
                            and "/dialog/oauth" not in low
                            and "/privacy/consent" not in low
                            and await self._fb_logged_in(ws)
                        ):
                            renavs += 1
                            await self._navigate(ws, dialog_url)
                            await asyncio.sleep(OAUTH_RENAV_SETTLE_S)
                    await asyncio.sleep(POLL_S)
        except (OSError, websockets.WebSocketException) as e:
            raise CdpLoginError(f"DevTools connection failed: {e}") from e
        raise CdpLoginError("เชื่อมต่อ Facebook ไม่สำเร็จ (หมดเวลา)")

    async def _facebook_oauth_profile(self, ws) -> dict:
        """Best-effort scrape of the signed-in Facebook user shown on the OAuth dialog.

        This is a fallback for older backends that return Pages but omit ``/me`` metadata.
        It reads only display text/image already visible in the consent window plus the
        ``c_user`` id for a sharper Graph profile picture; no tokens are returned.
        [[multi-platform-publish]]
        """
        js = r"""
(() => {
  const clean = (s) => String(s || "").replace(/\s+/g, " ").trim();
  const valid = (s) => {
    s = clean(s);
    if (!s || s.length > 80) return "";
    if (/^(facebook|meta|home|edit settings|learn more|not now|reconnect|continue)$/i.test(s)) return "";
    if (/^(reconnect|continue|log in|not )\b/i.test(s)) return "";
    return s;
  };
  const text = clean(document.body && document.body.innerText);
  const title = clean(document.title);
  const patterns = [
    /\bReconnect\s+(.+?)\s+to\s+/i,
    /\bContinue\s+as\s+(.+?)(?:\s+to\s+|\s*$)/i,
    /\bLog\s+in\s+as\s+(.+?)(?:\s+to\s+|\s*$)/i,
    /\bNot\s+(.+?)\?\s+Log\s+in\s+to\s+another\s+account/i,
  ];
  let name = "";
  for (const source of [text, title]) {
    for (const re of patterns) {
      const m = source.match(re);
      if (m && valid(m[1])) { name = valid(m[1]); break; }
    }
    if (name) break;
  }

  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return r.width >= 16 && r.height >= 16 && cs.visibility !== "hidden" && cs.display !== "none";
  };
  const urls = [];
  const addUrl = (src, alt, w, h) => {
    src = clean(src);
    if (!src || /^data:/i.test(src)) return;
    urls.push({ src, alt: clean(alt), w: Number(w) || 0, h: Number(h) || 0 });
  };
  const addSrcset = (srcset, alt) => {
    for (const part of String(srcset || "").split(",")) {
      const bits = clean(part).split(/\s+/);
      if (!bits[0]) continue;
      const size = bits[1] || "";
      let w = 0, h = 0, density = 1;
      if (/^\d+w$/i.test(size)) w = parseInt(size, 10);
      if (/^[\d.]+x$/i.test(size)) density = parseFloat(size) || 1;
      addUrl(bits[0], alt, w || Math.round(96 * density), h || Math.round(96 * density));
    }
  };
  for (const img of Array.from(document.images || [])) {
    if (!visible(img)) continue;
    const src = img.currentSrc || img.src || "";
    addUrl(src, img.alt, img.naturalWidth || img.width || 0, img.naturalHeight || img.height || 0);
    addSrcset(img.srcset, img.alt);
  }
  for (const el of Array.from(document.querySelectorAll("*"))) {
    if (!visible(el)) continue;
    const bg = getComputedStyle(el).backgroundImage || "";
    const m = bg.match(/url\(["']?(.+?)["']?\)/);
    if (m && m[1]) addUrl(m[1], el.getAttribute("aria-label") || el.textContent, 0, 0);
  }
  const score = (u) => {
    let s = 0;
    const low = (u.src || "").toLowerCase();
    if (name && u.alt && u.alt.toLowerCase().includes(name.toLowerCase())) s += 100;
    if (/scontent|fbcdn|profile|picture/.test(low)) s += 20;
    if (/static|rsrc|emoji|sprite|logo|facebook|meta/.test(low)) s -= 60;
    if (u.w >= 24 && u.h >= 24 && u.w <= 400 && u.h <= 400) s += 8;
    return s;
  };
  urls.sort((a, b) => score(b) - score(a));
  const pictureUrl = urls.length && score(urls[0]) > 0 ? urls[0].src : "";
  return { name, pictureUrl };
})()
"""
        try:
            found = await self._eval_page(ws, js)
        except Exception:
            return {}
        if not isinstance(found, dict):
            return {}
        name = str(found.get("name") or "").strip()
        pic = str(found.get("pictureUrl") or "").strip()
        user_id = ""
        try:
            cookies = (await self._cmd(ws, "Storage.getCookies")).get("cookies", [])
            for c in cookies:
                if (
                    c.get("name") == "c_user"
                    and c.get("value")
                    and "facebook.com" in (c.get("domain") or "")
                ):
                    user_id = str(c.get("value") or "").strip()
                    break
        except CdpLoginError:
            user_id = ""
        return {"id": user_id, "name": name, "pictureUrl": pic} if name else {}

    async def _fb_logged_in(self, ws) -> bool:
        """True when a logged-in Facebook session exists (the ``c_user`` cookie carries the
        signed-in user id). Used to gate the OAuth re-navigation so we only re-open the consent
        dialog AFTER the user has actually signed in. [[multi-platform-publish]]"""
        try:
            cookies = (await self._cmd(ws, "Storage.getCookies")).get("cookies", [])
        except CdpLoginError:
            return False
        return any(
            (c.get("name") == "c_user")
            and c.get("value")
            and "facebook.com" in (c.get("domain") or "")
            for c in cookies
        )

    async def _navigate(self, ws, url: str) -> None:
        """Best-effort: navigate the active page tab to ``url``. Used right before the
        account-name read so it lands on a page that actually carries the provider's
        app-config (e.g. youtube.com's ``ytcfg``) when the post-login redirect left the
        tab elsewhere. Cookies are already harvested, so navigating is safe; never raises."""
        infos = (await self._cmd(ws, "Target.getTargets")).get("targetInfos", [])
        page = next((t for t in infos if t.get("type") == "page"), None)
        if not page:
            return
        attached = await self._cmd(
            ws, "Target.attachToTarget", {"targetId": page["targetId"], "flatten": True}
        )
        session = attached.get("sessionId")
        if not session:
            return
        try:
            await self._cmd(ws, "Page.navigate", {"url": url}, session_id=session)
        except CdpLoginError:
            pass
        finally:
            try:
                await self._cmd(ws, "Target.detachFromTarget", {"sessionId": session})
            except CdpLoginError:
                pass

    async def _eval_page(self, ws, expr: str, await_promise: bool = False):
        """Attach to the page only long enough to eval ``expr``, then detach — so no
        inspector session lingers while the user actually signs in. Returns the JS
        return value (returnByValue), or None on any failure. Used both to click the
        landing CTA and to read the signed-in account name. ``await_promise`` resolves an
        async expression (e.g. a ``fetch``) before returning, so the value — not a pending
        Promise — comes back."""
        infos = (await self._cmd(ws, "Target.getTargets")).get("targetInfos", [])
        # THE WEB PAGE, not whatever page-typed target Chrome happens to list first. Chrome's own
        # WebUI bubbles are ``type: "page"`` too, and on a fresh profile the post-sign-in
        # "Make Chrome your own" intercept (chrome://signin-dice-web-intercept.top-chrome) is
        # listed BEFORE the real tab. Measured live on the operator's failing add-account window:
        # targets were [0] that chrome:// bubble, [1] https://flow.google.com/ — so every CTA
        # click and every drive-home evaluated against the bubble, where a web navigation is
        # simply refused, and the window sat there until the 5-minute timeout. Falling back to
        # the old "first page" keeps behaviour identical when no http target exists yet.
        # [[flow-ui-moved-to-flow-google-com-mint-has-no-page]]
        pages = [t for t in infos if t.get("type") == "page"]
        page = next(
            (t for t in pages if str(t.get("url") or "").startswith("http")),
            pages[0] if pages else None,
        )
        if not page:
            return None
        attached = await self._cmd(
            ws, "Target.attachToTarget", {"targetId": page["targetId"], "flatten": True}
        )
        session = attached.get("sessionId")
        if not session:
            return None
        try:
            ev = await self._cmd(
                ws,
                "Runtime.evaluate",
                # awaitPromise lets an ASYNC expression (e.g. YouTube's account_menu fetch, or
                # the labs re-mint) resolve to its value instead of returning a Promise handle;
                # harmless for the sync CTA clickers (a non-Promise returns immediately). timeout
                # caps a hung fetch so a scrape never stalls the capture loop. [[multi-platform-publish]]
                {"expression": expr, "returnByValue": True, "awaitPromise": await_promise, "timeout": 8000},
                session_id=session,
            )
            return ev.get("result", {}).get("value")
        except CdpLoginError:
            return None
        finally:
            try:
                await self._cmd(ws, "Target.detachFromTarget", {"sessionId": session})
            except CdpLoginError:
                pass

    async def _cmd(self, ws, method: str, params: dict | None = None, session_id=None) -> dict:
        """Send one CDP command and return its result, skipping interleaved events."""
        self._id += 1
        msg_id = self._id
        msg: dict = {"id": msg_id, "method": method}
        if params:
            msg["params"] = params
        if session_id:
            msg["sessionId"] = session_id
        await ws.send(json.dumps(msg))
        while True:  # ids are unique across the connection, so match on id alone
            data = json.loads(await ws.recv())
            if data.get("id") != msg_id:
                continue
            if "error" in data:
                raise CdpLoginError(f"CDP {method}: {data['error']}")
            return data.get("result", {})


def _kill_tree(proc: subprocess.Popen) -> None:
    """Kill Chrome AND its child processes — terminate() alone leaves children
    holding file locks on the profile dir (so a later rmtree / relaunch fails)."""
    if isinstance(proc, MacChrome):
        # A Chrome macOS started through LaunchServices (launcher.popen_chrome → mac_chrome): not
        # our child and not a process group we lead, so the killpg below would miss it. It knows
        # its own pid and profile.
        proc.kill_tree()
        return
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                **_no_window(),
            )
        except Exception:
            pass
    else:
        # POSIX: the child was launched with start_new_session=True, so its process-group
        # id equals its pid. Signal the WHOLE group so Chrome's renderer/gpu/utility helpers
        # (which hold the user-data-dir lock) die too — the analogue of taskkill /T. SIGTERM
        # first for a clean exit, then SIGKILL anything that lingers.
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _rmtree_retry(profile: Path, attempts: int = 5) -> None:
    """Delete the profile, retrying briefly while Chrome releases file handles."""
    for _ in range(attempts):
        try:
            shutil.rmtree(profile)
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.4)  # let lingering child handles release (runs in a thread)
    shutil.rmtree(profile, ignore_errors=True)
    if profile.exists():
        log.warning("could not fully remove login profile %s", profile.name)


def chrome_holds_profile(profile: Path) -> bool:
    """True while a running Chrome owns ``profile`` (a user-data-dir).

    Windows Chrome keeps ``<user-data-dir>/lockfile`` open EXCLUSIVELY while it runs — the same
    rule webview2_runtime.user_data_folder_in_use reads — so: missing = free, refused = held, opens
    = a leftover nobody holds. POSIX Chrome leaves a ``SingletonLock`` symlink instead. Anything
    unexpected reads as free: this guard may skip a background job, never block a launch."""
    if os.name != "nt":
        return os.path.lexists(Path(profile) / "SingletonLock")
    try:
        fd = os.open(Path(profile) / "lockfile", os.O_RDONLY)
    except FileNotFoundError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    os.close(fd)
    return False


# Persistent profiles a sign-in of this process is working on right now, from its reap of a stray Chrome to its own
# Chrome's teardown (count per profile). Gemini's web page runs on the same Flow profile (gemini_argon_web) and waits on
# this, not only on the lockfile: between kill_stray_chrome_on_profile and the sign-in Chrome's start the lockfile reads
# free, and a Gemini Chrome opened then would kill the sign-in in turn (review of 2026-11-26).
_SIGNING_IN: dict[str, int] = {}


def _signing_key(profile: Path | str) -> str:
    return os.path.normcase(os.path.abspath(str(profile)))


@contextlib.contextmanager
def signing_in(profile: Path | str):
    """Mark ``profile`` as in a sign-in's hands for the ``with`` block."""
    key = _signing_key(profile)
    _SIGNING_IN[key] = _SIGNING_IN.get(key, 0) + 1
    try:
        yield
    finally:
        left = _SIGNING_IN.get(key, 1) - 1
        if left > 0:
            _SIGNING_IN[key] = left
        else:
            _SIGNING_IN.pop(key, None)


def signing_in_on(profile: Path | str) -> bool:
    """True while a sign-in of this process works on ``profile`` (:func:`signing_in`)."""
    return _signing_key(profile) in _SIGNING_IN


def kill_stray_chrome_on_profile(profile: Path) -> None:
    """Close any Chrome still locking ``profile`` that this app didn't launch (an orphan left by
    a crash, a cancel, or a window the user closed without Chrome fully exiting).

    Chrome LOCKS a user-data-dir. Launching a second Chrome on a locked dir does not fail loudly:
    the new process hands its command line to the existing one and exits immediately, so our
    freshly-allocated debug port either never opens or dies moments later — surfacing as the
    thoroughly unhelpful ``DevTools connection failed: no close frame received or sent``. Every
    launch onto a persistent profile must call this first.

    Matches chrome.exe by our unique profile dir NAME in its command line, with an ordinal
    ``.Contains()`` (never PowerShell ``-like``, whose ``[ ] * ?`` are wildcards), so a normal
    browser is never touched. BLOCKING (spawns PowerShell) — call it on a worker thread, or the
    caller's event loop freezes and the extension ping lapses. Best-effort throughout."""
    name = profile.name
    if os.name != "nt":
        # POSIX (macOS/Linux): pkill any Chrome whose argv carries our unique profile dir name.
        # macOS Chrome also locks the dir, so a crash-left orphan blocks the next launch too.
        _posix_reap_by_token(name)
        time.sleep(0.3)
        return
    safe = name.replace("'", "''")  # single-quote for the PowerShell string literal
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
        "Where-Object { $_.CommandLine -and $_.CommandLine.Contains('" + safe + "') } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, **_no_window(),
        )
        time.sleep(0.5)  # let Windows release the user-data-dir lock before relaunch
    except Exception:
        log.warning("stray Chrome cleanup failed for %s", name)


def _sweep_stale(profiles_root: Path) -> None:
    """Best-effort removal of login-*/publish-* throwaway profiles a prior crash or
    cancel left behind (login capture and server-side publish share this sweep).
    Deliberately does NOT touch persist-* (those hold the saved Google sessions)."""
    try:
        for pattern in ("login-*", "publish-*"):
            for d in profiles_root.glob(pattern):
                shutil.rmtree(d, ignore_errors=True)
    except OSError:
        pass


def _reap_persist_orphans(profiles_root: Path) -> None:
    """Kill any chrome.exe a prior crash left running against one of our persist-* profile
    dirs (an OFF-SCREEN silent-reconnect window the operator can't see or close), WITHOUT
    deleting the dirs — the saved Google session inside must survive. Best-effort.
    Scoped to ``profiles_root`` so an unrelated Chrome is never matched."""
    if os.name != "nt":
        # POSIX: kill any Chrome whose argv carries our persist- profiles path. Matches the
        # absolute `--user-data-dir=…/persist-` token so only OUR off-screen reconnect
        # orphans are reaped, never a normal browser.
        _posix_reap_by_token(str(profiles_root / PERSIST_PREFIX))
        return
    # The token is a real filesystem path (includes the Windows user folder), so it can
    # contain chars PowerShell would mis-handle: use ordinal .Contains() (NOT -like, whose
    # [ ] * ? are wildcards) and double any single quote so the '...' literal can't break.
    token = str(profiles_root / PERSIST_PREFIX).replace("'", "''")
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
        "Where-Object { $_.CommandLine -and $_.CommandLine.Contains('--user-data-dir=') "
        "-and $_.CommandLine.Contains('" + token + "') } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, **_no_window(),
        )
    except Exception:
        log.warning("persist-Chrome orphan reap failed")
