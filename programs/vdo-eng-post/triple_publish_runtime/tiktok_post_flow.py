"""Pressing Post on TikTok Studio and finding out what really happened.

:class:`PostFlow` is mixed into ``CdpPublish``. Its one rule: **the page never decides.** A click is
followed until TikTok's own API answers (:class:`~.tiktok_post_truth.PostWatch`); the page is read
only to learn what is in the way, and nothing in it is pressed unless the shared finder says it is
a "post it" button. Once a post call has left the browser nothing is clicked again unless TikTok
itself refused that call, so no reading of the page can cause a double post. Then the clip is looked
up in the Posts list, because TikTok can still fail or hold a post it accepted.
[[tiktok-post-truth-project-post-v1]]
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace

from .tiktok_confirm import DialogKind, classify_dialog, with_confirm_helper
from .tiktok_post_truth import (
    PROJECT_FAILED,
    VISIBILITY_PUBLIC,
    ItemReport,
    ItemStage,
    PostAnswer,
    PostWatch,
    read_item,
    refusal_reason,
)

log = logging.getLogger("triple_bot.cdp_publish")

Step = Callable[[str], Awaitable[None]] | None

# Post button (verified in content/tiktok.js).
POST_BUTTON_SEL = 'button[data-testid="post_video_button"], button[data-e2e="post_video_button"]'
TIKTOK_POSTS_URL = "https://www.tiktok.com/tiktokstudio/content"
# How many presses a post gets. Post is only pressed again when no call is waiting to be judged, and
# a call is judged only by a real refusal from TikTok: see _commit_post.
POST_RETRIES = 3
POST_RETRY_PAUSE_S = 5.0
# How many calls one press may draw (TikTok's client can send a post again by itself) before the
# outcome is left to the Posts list.
POST_SETTLE_ROUNDS = 5
# The Post button enables once the clip has finished uploading. While the upload advances the wait
# keeps extending, up to the cap; a clip that stops moving is given up on after POST_WAIT_S. MEASURED
# 2026-11-05: at 250 kbps a 5 MB clip held Post disabled for 3.5 minutes, and a larger clip outlasted
# the old flat 3 x 90 s, which closed the window on an upload still going.
POST_WAIT_S = 90
POST_ENABLE_HARD_CAP_S = 1800
POST_ENABLE_SAY_EVERY_S = 15.0
# After a click, how long nothing at all may happen before the click is called dead.
POST_CLICK_WAIT_S = 14.0
# Once the call has left the browser the only thing to do is wait for TikTok: never click.
POST_ANSWER_WAIT_S = 120.0
POST_POLL_S = 0.4
READ_SLICE_S = 0.06
# Chrome delivers Network events and script results on separate paths, so a reading of the page
# can run ahead of the events about the very call that changed it. A post that seems to have gone
# gets this long for its call to show up before anything is concluded from the page alone.
CALL_SIGHTING_GRACE_S = 3.0
# TikTok's own check of who is posting (a puzzle, or "Verify it's really you" with a code sent by
# email) is for a person: how long the app waits, in place. Long enough to open a mailbox.
CAPTCHA_WAIT_S = 300.0
# Reading the clip back. The async flow lands on the Posts page by itself within a second or two.
READBACK_FIRST_LOAD_S = 4.0
READBACK_RELOAD_S = 10.0
READBACK_TIMEOUT_S = 60.0
# The time asked for is already on TikTok's 5-minute grid, so a row that differs is a different time.
SCHEDULE_TOLERANCE_S = 60

# The page as a person would see it, read in one go. Pure READ-BACK: it presses nothing.
_POST_PAGE_JS = r"""
(function(){
  var SEL = __SEL__;
__CONFIRM_HELPER__
  var vis = function(el){
    if(!el) return false;
    var r = el.getBoundingClientRect();
    return r.width>0 && r.height>0 && getComputedStyle(el).visibility!=='hidden';
  };
  var text = function(el){ return ((el.innerText||el.textContent||'')).replace(/\s+/g,' ').trim(); };
  var at = function(el){ var r=el.getBoundingClientRect(); return {x:r.left+r.width/2, y:r.top+r.height/2}; };
  var out = {path:location.pathname, post:null, dialogs:[], toasts:[], errors:[], captcha:false,
             confirm:null, percent:-1, uploaded:false};
  var b = document.querySelector(SEL);
  if (b && vis(b)){
    var off = b.disabled || b.getAttribute('aria-disabled')==='true' || b.getAttribute('data-disabled')==='true';
    var load = b.getAttribute('data-loading')==='true' || /loading-true/i.test(b.className||'');
    out.post = {ready: !off && !load, loading: !!load};
  }
  var ds = [].slice.call(document.querySelectorAll('[role="dialog"],[class*="TUXModal" i]')).filter(vis);
  ds = ds.filter(function(d){ return !ds.some(function(o){ return o!==d && o.contains(d); }); });
  ds.forEach(function(d){
    var btns = [].slice.call(d.querySelectorAll('button,[role="button"]')).filter(vis);
    var seen = {text:text(d).slice(0,600), buttons:btns.map(text).filter(Boolean).slice(0,6), allow:null, noSound:null};
    btns.forEach(function(x){
      if(!seen.allow && /^(allow|อนุญาต)$/i.test(text(x))) seen.allow = at(x);
      if(!seen.noSound && /^(no, i don.t|ไม่ได้รับอนุญาต)$/i.test(text(x))) seen.noSound = at(x);
    });
    out.dialogs.push(seen);
  });
  var inDialog = function(el){ return !!(el.closest && el.closest('[role="dialog"],[class*="TUXModal" i]')); };
  var firsts = function(sel, limit){
    var seen = [];
    [].slice.call(document.querySelectorAll(sel)).forEach(function(el){
      if(seen.length>=limit || !vis(el) || inDialog(el)) return;
      var t = text(el);
      if(t && t.length<=200 && seen.indexOf(t)===-1) seen.push(t);
    });
    return seen;
  };
  out.toasts = firsts('[class*="toast" i],[role="alert"],[role="status"],[class*="snackbar" i]', 3);
  out.errors = firsts('[class*="error" i]', 3);
  // TikTok's verify centre, in this page: the slider, or its second step ("Verify it's really you"),
  // whose two shells are #account-container-mask (closes by display:none) and #vc-second-valid-container.
  var caps = document.querySelectorAll('#captcha-verify-container,#captcha_container,.captcha-verify-container,.captcha_verify_container,[id*="captcha" i],[class*="captcha" i],#tiktok-verify-ele,#account-container-mask,[id*="second-valid" i],[class*="second-valid" i]');
  out.captcha = [].some.call(caps, vis);
  var pn = findConfirmPrimary(SEL);
  if(pn){ var q=at(pn); out.confirm={label:text(pn).slice(0,40), x:q.x, y:q.y}; }
  var leafs = document.querySelectorAll('span,div,p,b,strong,h1,h2,h3');
  for (var i=0;i<leafs.length;i++){
    var el = leafs[i];
    if(el.children.length!==0 || !vis(el)) continue;
    var t = (el.textContent||'').trim();
    if(/^verify it.s really you|^ยืนยันว่าเป็นคุณ/i.test(t)) out.captcha=true;
    if(t.length>12) { if(/^uploaded\b|^อัปโหลดแล้ว/i.test(t)) out.uploaded=true; continue; }
    var m = t.match(/^(\d{1,3}(?:\.\d+)?)\s*%$/);
    if(m){ var n=parseFloat(m[1]); if(n>=0 && n<=100 && n>out.percent) out.percent=n; }
    if(/^uploaded\b|^อัปโหลดแล้ว/i.test(t)) out.uploaded=true;
  }
  return out;
})()
"""

# Press Post. Scrolled into view first so a real click has somewhere to land. With something on top
# of the button a real click would press that instead, so ``covered`` takes the synthetic click,
# which can only ever reach the button.
_POST_CLICK_JS = r"""
(function(){
  var b = document.querySelector(__SEL__);
  if(!b) return {ok:false};
  b.scrollIntoView({block:'center'});
  var r = b.getBoundingClientRect(), x = r.left+r.width/2, y = r.top+r.height/2;
  var hit = document.elementFromPoint(x, y);
  var covered = !!hit && hit!==b && !b.contains(hit);
  if(__SYNTHETIC__ || covered) b.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
  return {ok:true, x:x, y:y, covered:covered};
})()
"""

# Press the finder's button. Re-found here so a stale reading can never press something else.
_CONFIRM_CLICK_JS = r"""
(function(){
  var SEL = __SEL__;
__CONFIRM_HELPER__
  var pn = findConfirmPrimary(SEL);
  if(!pn) return {ok:false};
  pn.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
  return {ok:true, label:((pn.innerText||pn.textContent||'')).trim().slice(0,40)};
})()
"""

# Where the ✕ of "Content may be restricted" is. Its only labelled button is Replace video, which
# throws the uploaded clip away, so the ✕ is the one way out. MEASURED 2026-11-05: the ✕ is a bare
# div.common-modal-close that ignores a synthetic click, hence coordinates for a real one.
_RESTRICTED_CLOSE_JS = r"""
(function(){
  var vis = function(el){ if(!el) return false; var r=el.getBoundingClientRect(); return r.width>0&&r.height>0&&getComputedStyle(el).visibility!=='hidden'; };
  var RE = /content may be restricted|เนื้อหาอาจถูกจำกัด/i;
  var ds = [].slice.call(document.querySelectorAll('[role="dialog"],[class*="TUXModal" i]')).filter(vis);
  for (var i=ds.length-1;i>=0;i--){
    if(!RE.test(ds[i].innerText||ds[i].textContent||'')) continue;
    var xs = [].slice.call(ds[i].querySelectorAll('[class*="modal-close" i],[class*="close" i],[aria-label]')).filter(vis);
    for (var j=0;j<xs.length;j++){
      var cls = String(xs[j].className&&xs[j].className.baseVal!==undefined?xs[j].className.baseVal:xs[j].className);
      var name = cls+' '+(xs[j].getAttribute('aria-label')||'');
      if(!/close|ปิด/i.test(name) || /replace|เปลี่ยน/i.test(name)) continue;
      var r = xs[j].getBoundingClientRect();
      return {x:r.left+r.width/2, y:r.top+r.height/2};
    }
  }
  return null;
})()
"""


def post_page_js() -> str:
    return with_confirm_helper(_POST_PAGE_JS.replace("__SEL__", json.dumps(POST_BUTTON_SEL)))


def post_click_js(*, synthetic: bool) -> str:
    return _POST_CLICK_JS.replace("__SEL__", json.dumps(POST_BUTTON_SEL)).replace(
        "__SYNTHETIC__", "true" if synthetic else "false"
    )


def confirm_click_js() -> str:
    return with_confirm_helper(_CONFIRM_CLICK_JS.replace("__SEL__", json.dumps(POST_BUTTON_SEL)))


@dataclass(frozen=True)
class DialogView:
    text: str
    buttons: tuple[str, ...]
    kind: DialogKind
    allow_at: tuple[float, float] | None = None
    no_sound_at: tuple[float, float] | None = None


@dataclass(frozen=True)
class PostPage:
    """One reading of the upload page. ``readable`` False = mid-navigation, nothing to go on."""

    readable: bool = False
    path: str = ""
    post_found: bool = False
    post_ready: bool = False
    post_loading: bool = False
    dialogs: tuple[DialogView, ...] = ()
    toasts: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    captcha: bool = False
    confirm_label: str = ""
    confirm_at: tuple[float, float] | None = None
    percent: float = -1.0
    uploaded: bool = False

    def first(self, *kinds: DialogKind) -> DialogView | None:
        return next((d for d in self.dialogs if d.kind in kinds), None)

    @property
    def allow_at(self) -> tuple[float, float] | None:
        """Where Allow is, in the one dialog it may be pressed in: TikTok's ask to keep the video for
        a scheduled post. Anywhere else an Allow is a question this app has never read."""
        consent = self.first(DialogKind.CONSENT)
        return consent.allow_at if consent else None

    @property
    def blocker(self) -> DialogView | None:
        """A dialog this app has never met that wants an answer. A plain dropdown has no labelled
        buttons, so the Who-can-watch list left open by the privacy step is not one."""
        return next((d for d in self.dialogs if d.kind is DialogKind.OTHER and d.buttons), None)

    @property
    def on_login(self) -> bool:
        return "/login" in self.path

    @property
    def left_editor(self) -> bool:
        return self.readable and "/upload" not in self.path and not self.on_login

    def says(self) -> str:
        """What a person looking at the window would read, for the operator's log."""
        for dialog in self.dialogs:
            if dialog.buttons or dialog.kind is not DialogKind.OTHER:
                return dialog.text[:200]
        return " / ".join((*self.toasts, *self.errors))[:200]


def _spot(raw: object) -> tuple[float, float] | None:
    return (raw["x"], raw["y"]) if isinstance(raw, dict) else None


def _beside_the_point(dialog: DialogView) -> bool:
    """On screen, but asking nothing of a post. TikTok's tour of its editor stays up until someone
    presses Got it, and a schedule picker's popup is a role=dialog of number cells. Both were up on a
    customer's screen behind "Continue to post?" (2026-11-05). Taken for questions, they would stop
    a post that nothing is holding, and be read out as TikTok's reason for a refusal."""
    if dialog.kind is DialogKind.GUIDANCE:
        return True
    return bool(dialog.buttons) and all(label.isdigit() for label in dialog.buttons)


def parse_post_page(raw: object) -> PostPage:
    if not isinstance(raw, dict):
        return PostPage()
    post = raw.get("post") if isinstance(raw.get("post"), dict) else None
    confirm = raw.get("confirm") if isinstance(raw.get("confirm"), dict) else None
    dialogs = tuple(
        DialogView(
            str(d.get("text") or ""),
            tuple(str(b) for b in d.get("buttons") or ()),
            classify_dialog(str(d.get("text") or "")),
            _spot(d.get("allow")),
            _spot(d.get("noSound")),
        )
        for d in raw.get("dialogs") or ()
        if isinstance(d, dict)
    )
    dialogs = tuple(d for d in dialogs if not _beside_the_point(d))
    return PostPage(
        readable=True,
        path=str(raw.get("path") or ""),
        post_found=post is not None,
        post_ready=bool(post and post.get("ready")),
        post_loading=bool(post and post.get("loading")),
        dialogs=dialogs,
        toasts=tuple(str(t) for t in raw.get("toasts") or ()),
        errors=tuple(str(t) for t in raw.get("errors") or ()),
        captcha=bool(raw.get("captcha")),
        confirm_label=str(confirm.get("label") or "") if confirm else "",
        confirm_at=_spot(confirm),
        percent=float(raw.get("percent") if raw.get("percent") is not None else -1),
        uploaded=bool(raw.get("uploaded")),
    )


@dataclass(frozen=True)
class UploadRef:
    """Enough about the clip to tell an advancing upload from a dead one."""

    total_bytes: int = 0


@dataclass(frozen=True)
class PostCommit:
    """How one finalize click ended."""

    landed: bool = False         # TikTok answered with an item id
    item_id: str = ""
    note: str = ""               # why it did not land, for the operator
    refused: bool = False        # TikTok said no; the same clip again will not help
    stalled: bool = False        # the clip never finished uploading: safe to upload again
    needs_person: bool = False   # someone has to act in the window
    unconfirmed: bool = False    # the call may have gone through: never upload it again unasked
                                 # (with needs_person: the window stays as it is, on the editor)
    pressed_at: float = 0.0      # time.monotonic() of the first press
    warnings: tuple[str, ...] = ()
    evidence: dict = field(default_factory=dict)


@dataclass(frozen=True)
class PostVerdict:
    """A landed post, judged by the row TikTok shows for it."""

    # live | checking | processing | scheduled | posted_now | restricted | sent | failed
    state: str
    note: str = ""
    failed: bool = False
    refused: bool = False        # with failed: TikTok rejected it, the same clip again will not help


# Where a private clip can stand, MEASURED: 141 while TikTok checks it, then 140 for the owner alone.
_PRIVATE_ROWS = (
    ItemStage.ONLY_YOU, ItemStage.MODERATION, ItemStage.CONTENT_CHECK, ItemStage.LIVE,
)


def judge_item(
    report: ItemReport | None, *, want_private: bool, want_schedule: int = 0
) -> PostVerdict:
    """What the Posts row means for what was asked. Says only what the row shows."""
    if report is None:
        return PostVerdict("sent", "TikTok รับโพสต์แล้ว แต่ยังไม่เห็นคลิปในหน้า Posts")
    if report.stage is ItemStage.FAILED:
        return PostVerdict("failed", "TikTok เผยแพร่คลิปไม่สำเร็จ (Failed to publish)", failed=True)
    if report.stage is ItemStage.CHECK_FAILED:
        return PostVerdict(
            "failed", "คลิปไม่ผ่านการตรวจเนื้อหาของ TikTok", failed=True, refused=True
        )
    if report.stage is ItemStage.PROCESSING:
        return PostVerdict("processing", "TikTok ยังประมวลผลคลิปอยู่ — เช็คในหน้า Posts ภายหลัง")
    if want_schedule:
        return _judge_schedule(report, want_schedule)
    if want_private:
        return _judge_private(report)
    if report.stage is ItemStage.LIVE:
        return PostVerdict("live")
    if report.stage in (ItemStage.MODERATION, ItemStage.CONTENT_CHECK):
        return PostVerdict("checking", "TikTok กำลังตรวจเนื้อหา — คลิปจะขึ้นสาธารณะเมื่อผ่านการตรวจ")
    if report.stage is ItemStage.ONLY_YOU:
        return PostVerdict(
            "restricted", "TikTok ให้คลิปนี้เห็นเฉพาะเจ้าของ ไม่ขึ้นสาธารณะ — ดูเหตุผลในหน้า Posts"
        )
    return PostVerdict("sent", f"สถานะคลิปใน TikTok: {report.status}/{report.visibility}")


def _judge_private(report: ItemReport) -> PostVerdict:
    if report.visibility == VISIBILITY_PUBLIC and report.stage is ItemStage.LIVE:
        return PostVerdict("live", "⚠ คลิปนี้เป็นสาธารณะ ไม่ใช่ส่วนตัว — ตรวจในหน้า Posts")
    if report.stage in _PRIVATE_ROWS:
        return PostVerdict("live")
    return PostVerdict("sent", f"สถานะคลิปใน TikTok: {report.status}/{report.visibility}")


def _judge_schedule(report: ItemReport, want: int) -> PostVerdict:
    """By the row's own time: a content check running on a scheduled clip changes nothing here."""
    if abs(report.schedule_time - want) <= SCHEDULE_TOLERANCE_S:
        return PostVerdict("scheduled")
    if report.stage is ItemStage.SCHEDULED:
        when = time.strftime("%d/%m %H:%M", time.localtime(report.schedule_time))
        return PostVerdict("scheduled", f"⚠ TikTok ตั้งเวลาไว้ {when} ไม่ตรงกับที่สั่ง")
    return PostVerdict("posted_now", "⚠ คลิปขึ้นทันที ไม่ได้ตั้งเวลา — ตรวจในหน้า Posts")


class PostFlow:
    """Mixed into ``CdpPublish``, which supplies ``_try_eval``, ``_response_body``, ``_navigate``,
    ``_step``, ``_step_delay``, ``_trusted_click``, ``_upload_progress`` and ``_upload_error``."""

    async def _post_page(self, conn, session: str) -> PostPage:
        return parse_post_page(await self._try_eval(conn, session, post_page_js()))

    async def _read_bodies(self, conn, session: str, watch: PostWatch) -> None:
        for request_id in watch.bodies_to_read():
            watch.feed_body(request_id, await self._response_body(conn, session, request_id))

    async def _keep_reading(self, conn, session: str, watch: PostWatch, seconds: float) -> None:
        """Wait, draining events all the while. The reply has to be read the moment it lands: once
        the page moves on, Chrome no longer holds it (MEASURED). A sleep would drain nothing."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            await self._try_eval(conn, session, "1")
            await self._read_bodies(conn, session, watch)
            await asyncio.sleep(READ_SLICE_S)

    async def _evidence(self, conn, session: str, page: PostPage, watch: PostWatch) -> dict:
        """What was on screen when a post did not go through, for the row's log folder. A customer's
        window closes with the run, so this is all anyone gets to look at."""
        shot = await self._try_cmd(
            conn, "Page.captureScreenshot", {"format": "jpeg", "quality": 60}, session
        )
        data = shot.get("data") if isinstance(shot, dict) else ""
        answer = watch.last_answer()
        return {
            "screenshot": base64.b64decode(data) if data else b"",
            "page": {
                "path": page.path,
                "postFound": page.post_found,
                "postReady": page.post_ready,
                "dialogs": [
                    {"kind": d.kind.value, "text": d.text, "buttons": list(d.buttons)}
                    for d in page.dialogs
                ],
                "toasts": list(page.toasts),
                "errors": list(page.errors),
                "captcha": page.captcha,
            },
            "postCall": {
                "sent": watch.sent() or answer is not None,
                "code": answer.code if answer else None,
                "message": answer.message if answer else "",
                "itemId": answer.item_id if answer else "",
                "lost": watch.lost(),
            },
        }

    async def _commit_post(
        self, conn, session: str, on_step: Step, watch: PostWatch, upload: UploadRef
    ) -> PostCommit:
        """Press Post (or Schedule: it is the same button) and follow it to TikTok's answer.

        Post is pressed again only while no call is waiting to be judged. A press given up on can
        still go out late (a cover upload, a puzzle, a slow line), so a call that shows up at any
        point is this post: it is followed, and pressing over it would be a second post."""
        not_ready = await self._await_post_ready(conn, session, on_step, upload, watch)
        if not_ready is not None:
            return await self._finished(conn, session, not_ready, watch, [], 0.0)
        pressed_at = time.monotonic()
        warnings: list[str] = []
        note = ""
        for attempt in range(1, POST_RETRIES + 1):
            if attempt > 1:
                not_ready = await self._await_post_ready(conn, session, on_step, upload, watch)
                if not_ready is not None:
                    # Post pressed earlier, and now the button is gone or stuck: that may be the
                    # post going through. Nothing here can tell, so the Posts list decides.
                    stuck = PostCommit(note=note or not_ready.note, unconfirmed=True)
                    return await self._finished(conn, session, stuck, watch, warnings, pressed_at)
            if not watch.sent():
                # The first press is the synthetic click that has always worked. A press that sent
                # nothing is repeated as a real mouse click, in case TikTok stops honouring them.
                if attempt > 1:
                    await self._step(
                        on_step, f"🔁 โพสต์ยังไม่ขึ้น — ลองกดโพสต์อีกครั้ง ({attempt}/{POST_RETRIES})…"
                    )
                await self._press_post(conn, session, trusted=attempt > 1)
            done, why = await self._settle_press(conn, session, on_step, watch, warnings)
            if done is not None:
                return await self._finished(conn, session, done, watch, warnings, pressed_at)
            note = why or note
        page = await self._post_page(conn, session)
        spent = PostCommit(
            note=note or _dead_click_note(page.says()), needs_person=page.blocker is not None
        )
        return await self._finished(conn, session, spent, watch, warnings, pressed_at)

    async def _settle_press(
        self, conn, session: str, on_step: Step, watch: PostWatch, warnings: list[str]
    ) -> tuple[PostCommit | None, str]:
        """Follow a press until nothing from it is left to judge. A press that drew nothing can
        still go out late, and TikTok's client sends a post again by itself once its puzzle is
        solved, so each ending gets a pause for whatever is on its way. ``(None, why)`` promises no
        call was waiting at the end of it, which is what makes another press, or giving up, safe."""
        note = ""
        for _ in range(POST_SETTLE_ROUNDS):
            done, why = await self._follow_click(conn, session, on_step, watch, warnings)
            note = why or note
            if done is not None:
                return done, ""
            await self._keep_reading(conn, session, watch, POST_RETRY_PAUSE_S)
            if not watch.sent():
                return None, note
        return PostCommit(unconfirmed=True, note=note or "TikTok ส่งโพสต์ซ้ำเองหลายรอบ — อาจโพสต์ไปแล้ว"), ""

    async def _finished(
        self,
        conn,
        session: str,
        commit: PostCommit,
        watch: PostWatch,
        warnings: list[str],
        pressed_at: float,
    ) -> PostCommit:
        evidence: dict = {}
        if not commit.landed:
            page = await self._post_page(conn, session)
            evidence = await self._evidence(conn, session, page, watch)
        # The one way out. A call nobody has judged by now, however it got here, is this post.
        unconfirmed = commit.unconfirmed or (not commit.landed and watch.sent())
        return replace(
            commit,
            unconfirmed=unconfirmed,
            pressed_at=pressed_at,
            warnings=tuple(warnings),
            evidence=evidence,
        )

    async def _press_post(self, conn, session: str, *, trusted: bool) -> None:
        res = await self._try_eval(conn, session, post_click_js(synthetic=not trusted))
        if trusted and isinstance(res, dict) and res.get("ok") and not res.get("covered"):
            await self._trusted_click(conn, session, res.get("x"), res.get("y"))

    async def _await_post_ready(
        self, conn, session: str, on_step: Step, upload: UploadRef, watch: PostWatch
    ) -> PostCommit | None:
        """Wait for the Post button to enable, i.e. for the clip to finish uploading. None = go on
        (ready, or a post call has turned up, which the caller follows instead of pressing).

        While the upload advances the deadline moves, so a slow line is waited out; a clip that
        stops moving ends here as a stall, which is safe to upload again."""
        started = time.monotonic()
        deadline = started + POST_WAIT_S
        hard_cap = started + max(POST_WAIT_S, POST_ENABLE_HARD_CAP_S)
        best = -1.0
        said_at = 0.0
        waited = False
        page = PostPage()
        while time.monotonic() < deadline:
            page = await self._post_page(conn, session)
            if watch.sent():
                return None
            if page.post_ready:
                if waited:
                    await self._step(on_step, "✅ อัปโหลดคลิปเสร็จแล้ว")
                return None
            if page.on_login:
                return PostCommit(note="บัญชีหลุดล็อกอินระหว่างโพสต์ — กด Refresh ที่บัญชีแล้วลองใหม่")
            if page.readable and not page.post_found and page.left_editor:
                return PostCommit(note="หน้าโพสต์หายไปก่อนกดโพสต์", stalled=True)
            if (await self._upload_error(conn, session)).get("error"):
                return PostCommit(
                    note="TikTok ขึ้น ‘Something went wrong’ ระหว่างอัปโหลดคลิป", stalled=True
                )
            measure, shown = await self._upload_measure(conn, session, page, upload)
            if measure > best:
                best = measure
                deadline = min(hard_cap, max(deadline, time.monotonic() + POST_WAIT_S))
            now = time.monotonic()
            if now - said_at >= POST_ENABLE_SAY_EVERY_S:
                said_at = now
                waited = True
                tail = f"{shown:.0f}% " if shown >= 0 else ""
                await self._step(
                    on_step, f"⏳ รอคลิปอัปโหลดให้เสร็จก่อนกดโพสต์… {tail}(เน็ตช้ารอได้)"
                )
            await asyncio.sleep(POST_POLL_S * 2)
        shown_text = page.says()
        why = f"ปุ่มโพสต์ไม่พร้อมภายในเวลาที่รอ{f' — TikTok แจ้ง: {shown_text}' if shown_text else ''}"
        # A page that says "uploaded" means the clip is up and Post is held by something else,
        # which uploading it again would not fix.
        return PostCommit(note=why, stalled=not page.uploaded)

    async def _upload_measure(
        self, conn, session: str, page: PostPage, upload: UploadRef
    ) -> tuple[float, float]:
        """``(measure, percent)`` of the upload. TikTok's own figure first: the byte counter also
        rises with telemetry, which would keep a dead upload "advancing" up to the cap. Nothing
        moves once the page says uploaded, so that reads as no progress at all."""
        if page.percent >= 0:
            return page.percent, page.percent
        if page.uploaded:
            return -1.0, -1.0
        return await self._upload_progress(conn, session, upload.total_bytes, 0.0)

    async def _follow_click(
        self, conn, session: str, on_step: Step, watch: PostWatch, warnings: list[str]
    ) -> tuple[PostCommit | None, str]:
        """Follow a press to its end. ``(commit, "")`` = settled; ``(None, why)`` = TikTok took
        nothing from it. The caller still looks for a late call before it presses again."""
        started = time.monotonic()
        deadline = started + POST_CLICK_WAIT_S
        confirmed = False
        allowed = False
        unknown = ""
        gone_at = 0.0
        while True:
            page = await self._post_page(conn, session)
            await self._read_bodies(conn, session, watch)
            answer = watch.answer()
            if answer is not None:
                return await self._on_answer(conn, session, on_step, watch, answer)
            if watch.lost():
                return (
                    PostCommit(
                        unconfirmed=True,
                        note=f"ไม่เห็นคำตอบจาก TikTok ({watch.lost()}) — อาจโพสต์ไปแล้ว",
                    ),
                    "",
                )
            now = time.monotonic()
            if watch.in_flight():
                if now >= watch.sent_at() + POST_ANSWER_WAIT_S:
                    return (
                        PostCommit(unconfirmed=True, note="ส่งโพสต์แล้วแต่ TikTok ไม่ตอบ — อาจโพสต์ไปแล้ว"),
                        "",
                    )
                await self._keep_reading(conn, session, watch, POST_POLL_S)
                continue
            # No call seen, yet the page shows the post on its way: its events may be lagging, or
            # the endpoint may have moved. Either way never press again; the Posts list decides.
            if _looks_sent(page):
                gone_at = gone_at or now
                if now - gone_at >= CALL_SIGHTING_GRACE_S:
                    return (
                        PostCommit(unconfirmed=True, note="กดโพสต์แล้วแต่ไม่เห็นคำตอบจาก TikTok"),
                        "",
                    )
                await self._keep_reading(conn, session, watch, POST_POLL_S)
                continue
            gone_at = 0.0
            settled = await self._read_page(conn, session, on_step, watch, page, warnings)
            if settled is not None:
                return settled
            if page.confirm_label and not confirmed:
                # Once, and only once: a pressed "Post now" lingers on screen for a moment
                # (MEASURED 2026-11-03), and reading it as unanswered could send the post twice.
                await self._try_eval(conn, session, confirm_click_js())
                await self._step(on_step, f"✅ ยืนยันกล่อง TikTok: {page.confirm_label}")
                confirmed = True
                deadline = max(deadline, time.monotonic() + POST_CLICK_WAIT_S)
            elif page.allow_at and not allowed:
                await self._trusted_click(conn, session, *page.allow_at)
                allowed = True
                deadline = max(deadline, time.monotonic() + POST_CLICK_WAIT_S)
            elif page.post_loading:
                # TikTok is working on it (cover upload, checks) though nothing has left yet.
                deadline = max(deadline, min(now + POST_CLICK_WAIT_S, started + POST_ANSWER_WAIT_S))
            if page.blocker is not None and not page.confirm_label:
                unknown = page.blocker.text
            if time.monotonic() >= deadline:
                return _gave_up(page, confirmed=confirmed, unknown=unknown)
            await self._keep_reading(conn, session, watch, POST_POLL_S)

    async def _read_page(
        self,
        conn,
        session: str,
        on_step: Step,
        watch: PostWatch,
        page: PostPage,
        warnings: list[str],
    ) -> tuple[PostCommit | None, str] | None:
        """What the page settles while the post call has not been seen. None = nothing yet."""
        if page.on_login:
            return PostCommit(note="บัญชีหลุดล็อกอินระหว่างโพสต์ — กด Refresh ที่บัญชีแล้วลองใหม่"), ""
        if page.captcha:
            if await self._await_person(conn, session, on_step, watch):
                return None, ""
            return PostCommit(needs_person=True, note=_CAPTCHA_NOTE), ""
        violation = page.first(DialogKind.VIOLATION)
        if violation is not None:
            return PostCommit(refused=True, note=f"TikTok ไม่รับโพสต์: {violation.text[:200]}"), ""
        restricted = page.first(DialogKind.RESTRICTED)
        if restricted is not None:
            return await self._past_restricted(conn, session, on_step, restricted, warnings)
        sound = page.first(DialogKind.SOUND)
        if sound is not None:
            return await self._answer_sound(conn, session, on_step, sound, warnings)
        failed = page.first(DialogKind.FAILED)
        if failed is not None:
            return None, f"TikTok แจ้ง: {failed.text[:160]}"
        return None

    async def _past_restricted(
        self, conn, session: str, on_step: Step, dialog: DialogView, warnings: list[str]
    ) -> tuple[PostCommit | None, str]:
        """TikTok's check flagged the clip. Its first Post click only opens this popup, and its own
        words are "You can still post", so the app closes it and posts, and says so in the row."""
        reason = _restricted_reason(dialog.text)
        await self._step(on_step, f"⚠️ TikTok เตือนว่าเนื้อหาอาจถูกจำกัดการมองเห็น ({reason})")
        warnings.append(f"TikTok เตือนว่าเนื้อหาอาจถูกจำกัดการมองเห็น ({reason})")
        spot = await self._try_eval(conn, session, _RESTRICTED_CLOSE_JS)
        if isinstance(spot, dict):
            await self._trusted_click(conn, session, spot.get("x"), spot.get("y"))
        if await self._dialog_gone(conn, session, DialogKind.RESTRICTED):
            return None, ""
        return (
            PostCommit(needs_person=True, note=f"ปิดกล่องเตือนของ TikTok ไม่ได้: {dialog.text[:160]}"),
            "",
        )

    async def _answer_sound(
        self, conn, session: str, on_step: Step, dialog: DialogView, warnings: list[str]
    ) -> tuple[PostCommit | None, str]:
        """A clip over a minute, on an account with the music exemption: TikTok asks about the sound
        and stops, so Post has to be pressed again (read in its Form bundle). "No" claims nothing on
        the owner's behalf, and is the button the old finder pressed, being TikTok's primary one."""
        if dialog.no_sound_at is None:
            return PostCommit(needs_person=True, note=f"TikTok ถาม: {dialog.text[:160]}"), ""
        await self._step(on_step, "🎵 TikTok ถามสิทธิ์เพลงในคลิป — ตอบว่าไม่ได้รับอนุญาต แล้วโพสต์ต่อ")
        warnings.append("TikTok อาจตรวจเสียงในคลิปนี้ (ตอบคำถามสิทธิ์เพลงว่าไม่ได้รับอนุญาต)")
        await self._trusted_click(conn, session, *dialog.no_sound_at)
        if await self._dialog_gone(conn, session, DialogKind.SOUND):
            return None, ""
        return PostCommit(needs_person=True, note=f"ตอบกล่องของ TikTok ไม่ได้: {dialog.text[:160]}"), ""

    async def _dialog_gone(self, conn, session: str, kind: DialogKind) -> bool:
        for _ in range(8):
            await asyncio.sleep(POST_POLL_S)
            if (await self._post_page(conn, session)).first(kind) is None:
                return True
        return False

    async def _on_answer(
        self, conn, session: str, on_step: Step, watch: PostWatch, answer: PostAnswer
    ) -> tuple[PostCommit | None, str]:
        if answer.ok:
            return PostCommit(landed=True, item_id=answer.item_id), ""
        if answer.captcha and not answer.item_id:
            watch.settle()
            if await self._await_person(conn, session, on_step, watch):
                return None, ""
            return PostCommit(needs_person=True, note=_CAPTCHA_NOTE), ""
        reason = refusal_reason(answer)
        if answer.proves_nothing:
            return (
                PostCommit(
                    unconfirmed=True, item_id=answer.item_id, note=f"{reason} — อาจโพสต์ไปแล้ว"
                ),
                "",
            )
        watch.settle()
        page = await self._refusal_page(conn, session)
        shown = page.says()
        note = f"{reason} — TikTok แจ้ง: {shown}" if shown else reason
        # A code nobody has listed yet can still come with TikTok's "Post not created", and pressing
        # again over that only adds to the account's record.
        if answer.hard_refusal or page.first(DialogKind.VIOLATION) is not None:
            return PostCommit(refused=True, note=note), ""
        return None, note

    async def _refusal_page(self, conn, session: str) -> PostPage:
        """The page once TikTok has said its piece. Its modal mounts a moment after the reply, and a
        toast can get there first, so only a dialog ends the look; the last words seen are kept."""
        said = PostPage()
        for _ in range(8):
            await asyncio.sleep(POST_POLL_S)
            page = await self._post_page(conn, session)
            if page.says():
                said = page
            if page.dialogs:
                break
        return said

    async def _await_person(
        self, conn, session: str, on_step: Step, watch: PostWatch
    ) -> bool:
        """TikTok wants to know who is posting: a slider, or "Verify it's really you" with a code by
        email. Either is for a person, so bring the window up, press nothing in it, and wait. True
        once it is gone, or once a call has left by itself. TikTok's post form hands the check no
        callback (read in its bundle), so normally nothing follows and Post has to be pressed
        again; the caller still gets a look at the network first.
        [[tiktok-slider-captcha-no-autosolve-human-in-loop]]"""
        await self._step(on_step, _VERIFY_STEP)
        await self._try_cmd(conn, "Page.bringToFront", {}, session)
        deadline = time.monotonic() + CAPTCHA_WAIT_S
        # The puzzle mounts a moment after the reply: don't read "not there yet" as "solved".
        seen = False
        while time.monotonic() < deadline:
            page = await self._post_page(conn, session)
            if watch.sent():
                return True
            if page.captcha:
                seen = True
            elif seen and page.readable:
                await self._keep_reading(conn, session, watch, CALL_SIGHTING_GRACE_S)
                return True
            await self._keep_reading(conn, session, watch, 1.0)
        return False

    async def _read_back(
        self,
        conn,
        session: str,
        on_step: Step,
        watch: PostWatch,
        *,
        item_id: str = "",
        caption: str = "",
        pressed_at: float = 0.0,
    ) -> ItemReport | None:
        """Find the clip in TikTok's Posts list. Stops at the first row that is not still composing;
        a post TikTok is moderating counts, because only time can settle that, and the hub keeps
        watching a public clip in the background. None = it never showed up."""
        await self._step(on_step, "⏳ กำลังเช็คในหน้า Posts ของ TikTok ว่าคลิปขึ้นจริง…")
        started = time.monotonic()
        deadline = started + READBACK_TIMEOUT_S
        next_load = started + READBACK_FIRST_LOAD_S
        report: ItemReport | None = None
        while time.monotonic() < deadline:
            await self._try_eval(conn, session, "1")  # drains the event stream
            await self._read_bodies(conn, session, watch)
            item = watch.item(item_id) if item_id else watch.newest_after(pressed_at, caption)
            if item is not None:
                report = read_item(item, now=watch.server_now() or int(time.time()))
                if not report.still_working:
                    return report
            if watch.project_status == PROJECT_FAILED and item_id:
                return ItemReport(item_id, ItemStage.FAILED)
            if time.monotonic() >= next_load:
                await self._navigate(conn, session, TIKTOK_POSTS_URL)
                next_load = time.monotonic() + READBACK_RELOAD_S
            await asyncio.sleep(0.5)
        return report


def _gave_up(page: PostPage, *, confirmed: bool, unknown: str) -> tuple[PostCommit | None, str]:
    """A press ran out of time with no call seen. Only a press that clearly went nowhere may be
    repeated: a busy button or a pressed "Post now" can still turn into a post."""
    if page.confirm_label:
        note = f"กด ‘{page.confirm_label}’ แล้ว TikTok ไม่ตอบ — ตรวจในหน้าต่างที่เปิดไว้"
        return PostCommit(needs_person=True, unconfirmed=True, note=note), ""
    if confirmed or page.post_loading:
        return PostCommit(unconfirmed=True, note="กดโพสต์แล้วแต่ไม่เห็นคำตอบจาก TikTok"), ""
    if unknown:
        note = f"TikTok ขึ้นกล่องข้อความที่ระบบไม่รู้จัก: {unknown[:200]}"
        return PostCommit(needs_person=True, note=note), ""
    return None, _dead_click_note(page.says())


def _looks_sent(page: PostPage) -> bool:
    """The page has moved on from the editor as if the post went out."""
    if page.left_editor or page.first(DialogKind.PROGRESS, DialogKind.SUCCESS) is not None:
        return True
    return page.readable and not page.post_found and "/upload" in page.path


_VERIFY_STEP = (
    "🔐 TikTok ให้ยืนยันตัวตนก่อนโพสต์ — ทำตามในหน้าต่าง TikTok ที่เปิดอยู่ "
    "(เลื่อนภาพ หรือกรอกรหัสจากอีเมล) แล้วระบบจะกดโพสต์ต่อเอง"
)
_CAPTCHA_NOTE = "TikTok ให้ยืนยันตัวตน แต่ยังไม่มีใครทำ — ทำตามในหน้าต่างที่เปิดไว้ แล้วกดโพสต์เอง"


def _dead_click_note(shown: str) -> str:
    if shown:
        return f"กดโพสต์แล้ว TikTok ยังไม่รับ — หน้าเว็บแจ้ง: {shown}"
    return "กดโพสต์แล้ว TikTok ไม่มีการตอบรับ (ไม่มีคำขอโพสต์ส่งออกไป)"


def _restricted_reason(text: str) -> str:
    """The reason line of "Content may be restricted", without the boilerplate around it."""
    head = text.split("Violation reason", 1)[-1] if "Violation reason" in text else text
    return head.strip()[:80] or "ไม่ระบุเหตุผล"
