"""What TikTok itself said about a post: read from its own API traffic, never from the page's looks.

Everything this app used to believe after clicking Post was a guess at the page: "the URL left
/upload", "the Post button is gone", "some element contains the word published". Each guess failed
for real. A refused post stayed on /upload and read as "not landed yet", so the row retried it; an
account on TikTok's other post flow (A/B ``async_post`` = 0) never leaves /upload at all; a public
clip that left /upload was still held by moderation, so it read as posted while the profile showed
nothing.

MEASURED 2026-11-05 on the real Studio, and read in TikTok's own bundle (Form / ContentPage):

* ``POST /tiktok/web/project/post/v1/`` is the post. Its reply carries ``status_code`` and, per
  clip, ``single_post_resp_list[].item_id`` + ``status_code``. A clip with status 0 and an item id
  exists on TikTok; anything else does not, whatever the page shows.
* ``POST /tiktok/creator/manage/item_list/v1/`` is what the Posts page reads. Studio derives a row's
  label from the same fields read here, in the order :func:`read_item` uses.
* ``GET /tiktok/web/project/status/v1/`` is polled on the ``async_post`` = 0 flow while "Posting..."
  is up: ``project_status`` 1 posting, 4 editing, 2 success, 3 failed.

This module is pure: :class:`PostWatch` is fed CDP events and body text, and never calls CDP.
[[tiktok-post-truth-project-post-v1]]
"""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

_POST_CALL_RE = re.compile(r"/tiktok/web/project/post/v\d+/?(\?|$)")
_ITEM_LIST_RE = re.compile(r"/tiktok/creator/manage/item_list/v\d+/?(\?|$)")
_PROJECT_STATUS_RE = re.compile(r"/tiktok/web/project/status/v\d+/?(\?|$)")
_PROFILE_RE = re.compile(r"/api/v1/user/profile/upload/?(\?|$)")

# The header TikTok's own client reads to open its slider puzzle.
CAPTCHA_HEADER = "bdturing-verify"

# Item `status` values read in ContentPage + measured on real posts.
STATUS_PUBLIC_LIVE = 102
STATUS_HELD = 140      # finished, not public: Only-you, or a schedule waiting for its time
STATUS_MODERATION = 141  # TikTok's checks are running; the clip is not public yet
VISIBILITY_PUBLIC = 1
VISIBILITY_ONLY_YOU = 2
ASYNC_POST_RUNNING = 1
ASYNC_POST_FAILED = 2
PROJECT_FAILED = 3
# A lost reply is looked for among clips created after the press. TikTok stamps a clip in whole
# seconds and the list's clock is read a moment after it was stamped, so allow this much.
PRESS_SLACK_S = 5

# What TikTok's error codes mean, from its own client (Form: the post catch; 9602: the code enum).
# These never heal by clicking again, so a retry would only add to the account's record.
_HARD_REFUSALS = {
    3013046: "TikTok บล็อกโพสต์นี้ เพราะตรวจพบกิจกรรมที่น่าสงสัย (Post not created)",
    3013045: "บัญชีนี้ถูก TikTok จำกัดการโพสต์อยู่",
    3013021: "ตั้งเวลาไว้เต็มแล้ว TikTok ให้ตั้งเวลาได้สูงสุด 30 โพสต์",
    3013009: "โพสต์ถี่เกินไป TikTok ให้พักก่อนแล้วค่อยลองใหม่",
    2158: "โพสต์ถี่เกินไป TikTok ให้พักก่อนแล้วค่อยลองใหม่",
}


@dataclass(frozen=True)
class PostAnswer:
    """TikTok's reply to one post call."""

    item_id: str = ""
    project_id: str = ""
    code: int = 0
    message: str = ""
    captcha: bool = False
    http_status: int = 200

    @property
    def ok(self) -> bool:
        return self.code == 0 and bool(self.item_id) and not self.captcha

    @property
    def hard_refusal(self) -> bool:
        return abs(self.code) in _HARD_REFUSALS

    @property
    def proves_nothing(self) -> bool:
        """A reply that cannot say the post did NOT happen: unreadable, a gateway error, or one that
        names a clip while saying no. Only a real refusal code is worth pressing Post again for."""
        return not self.ok and (self.code == -1 or self.http_status >= 500 or bool(self.item_id))


def _as_int(value: object) -> int:
    try:
        return int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return 0


def parse_post_answer(body: str, *, http_status: int = 200, captcha: bool = False) -> PostAnswer:
    """Read a post call's reply. Unreadable or empty means "not a success", never a guess at one.

    Mirrors TikTok's own test (``0 === status_code && Boolean(item_id)``, per clip), so a reply whose
    top level says 0 but whose clip says otherwise is a failure here too."""
    try:
        data = json.loads(body or "")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return PostAnswer(code=-1, message="", captcha=captcha, http_status=http_status)
    clips = data.get("single_post_resp_list")
    clip = clips[0] if isinstance(clips, list) and clips and isinstance(clips[0], dict) else {}
    code = _as_int(data.get("status_code")) or _as_int(clip.get("status_code"))
    item_id = str(clip.get("item_id") or "")
    if not code and not item_id:
        code = -1  # TikTok's client shows "Unknown error. Please retry to post." for this shape
    return PostAnswer(
        item_id=item_id,
        project_id=str(data.get("project_id") or ""),
        code=code,
        message=str(data.get("status_msg") or clip.get("status_msg") or ""),
        captcha=captcha,
        http_status=http_status,
    )


def refusal_reason(answer: PostAnswer) -> str:
    """Why TikTok said no, in the operator's language. Says only what the reply actually said."""
    known = _HARD_REFUSALS.get(abs(answer.code))
    if known:
        return known
    if answer.http_status >= 400:
        return f"TikTok ตอบกลับผิดปกติ (HTTP {answer.http_status})"
    detail = f": {answer.message}" if answer.message else ""
    return f"TikTok ไม่รับโพสต์ (รหัส {answer.code}{detail})"


class ItemStage(str, Enum):
    """Where a clip stands on TikTok, by the fields Studio's Posts page labels it from."""

    LIVE = "live"                    # public, on the profile
    ONLY_YOU = "only_you"            # finished, visible to the owner alone
    SCHEDULED = "scheduled"          # waiting for its time
    MODERATION = "moderation"        # TikTok's checks are running; not public yet
    PROCESSING = "processing"        # Studio: "Processing..."
    CONTENT_CHECK = "content_check"  # Studio: "Content check"
    CHECK_FAILED = "check_failed"    # Studio: "Failed content check"
    FAILED = "failed"                # Studio: "Failed to publish"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ItemReport:
    item_id: str
    stage: ItemStage
    status: int = 0
    visibility: int = 0
    schedule_time: int = 0

    @property
    def failed(self) -> bool:
        return self.stage in (ItemStage.FAILED, ItemStage.CHECK_FAILED)

    @property
    def still_working(self) -> bool:
        """TikTok is composing the clip, so the publish can still fail. Worth waiting for."""
        return self.stage is ItemStage.PROCESSING


def read_item(item: dict, *, now: int) -> ItemReport:
    """Classify one ``item_list`` row. The order is Studio's own ``publishStage`` chain.

    ``now`` is epoch seconds, ideally TikTok's own clock (the list reply's ``extra.now``): only a
    time still ahead means "scheduled", because a posted clip carries ``schedule_time`` too."""
    item_id = str(item.get("item_id") or "")
    status = _as_int(item.get("status"))
    visibility = _as_int(item.get("visibility"))
    schedule_time = _as_int(item.get("schedule_time"))
    async_post = item.get("async_post") if isinstance(item.get("async_post"), dict) else {}
    async_status = _as_int(async_post.get("status"))
    check = item.get("content_check")

    def report(stage: ItemStage) -> ItemReport:
        return ItemReport(item_id, stage, status, visibility, schedule_time)

    if check == "in_progress":
        return report(ItemStage.CONTENT_CHECK)
    if check == "rejected":
        return report(ItemStage.CHECK_FAILED)
    if async_status == ASYNC_POST_RUNNING:
        return report(ItemStage.PROCESSING)
    if async_status == ASYNC_POST_FAILED:
        return report(ItemStage.FAILED)
    if schedule_time > now:
        return report(ItemStage.SCHEDULED)
    if status == STATUS_MODERATION or item.get("in_review") is True:
        return report(ItemStage.MODERATION)
    if status == STATUS_PUBLIC_LIVE:
        return report(ItemStage.LIVE)
    if status == STATUS_HELD and visibility == VISIBILITY_ONLY_YOU:
        return report(ItemStage.ONLY_YOU)
    return report(ItemStage.UNKNOWN)


@dataclass
class _PostCall:
    request_id: str
    sent_at: float
    body: str = ""
    http_status: int = 0
    captcha: bool = False
    finished: bool = False
    failed: str = ""
    read: bool = False


class PostWatch:
    """Follows the post call, the Posts list and the account's handle through a CDP event stream.

    The app's click loop asks this, not the page, whether anything happened. It records; the caller
    fetches bodies (:meth:`bodies_to_read` → :meth:`feed_body`), so this stays free of CDP and of the
    module that owns its error types. Fed through ``_Conn.watch_events`` because the buffered
    ``_events`` list is trimmed during a navigation burst, which is exactly when the reply lands."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._calls: list[_PostCall] = []
        self._by_request: dict[str, str] = {}   # requestId -> kind ("post"/"list"/...)
        self._finished: dict[str, str] = {}     # requestId -> kind, finished but unread
        self._items: dict[str, dict] = {}
        self._settled = 0                       # calls up to here have been judged
        self._server_now = 0
        self._list_read_at = 0.0
        self._handle = ""
        self._project_status = 0

    # ---- events ---------------------------------------------------------------------------
    def on_event(self, event: dict) -> None:
        method = event.get("method")
        params = event.get("params") or {}
        if method == "Network.requestWillBeSent":
            self._on_request(params)
        elif method == "Network.responseReceived":
            self._on_response(params)
        elif method == "Network.loadingFinished":
            self._on_finished(params)
        elif method == "Network.loadingFailed":
            self._on_failed(params)

    def _on_request(self, params: dict) -> None:
        request = params.get("request") or {}
        url = str(request.get("url") or "")
        request_id = str(params.get("requestId") or "")
        kind = _kind_of(url)
        if not kind or not request_id:
            return
        self._by_request[request_id] = kind
        if kind == "post" and request.get("method") == "POST":
            self._calls.append(_PostCall(request_id, self._clock()))

    def _call(self, request_id: str) -> _PostCall | None:
        return next((c for c in self._calls if c.request_id == request_id), None)

    def _on_response(self, params: dict) -> None:
        call = self._call(str(params.get("requestId") or ""))
        if call is None:
            return
        response = params.get("response") or {}
        call.http_status = _as_int(response.get("status"))
        headers = response.get("headers") or {}
        call.captcha = any(str(k).lower() == CAPTCHA_HEADER for k in headers)

    def _on_finished(self, params: dict) -> None:
        request_id = str(params.get("requestId") or "")
        kind = self._by_request.get(request_id)
        if not kind:
            return
        self._finished[request_id] = kind
        call = self._call(request_id)
        if call is not None:
            call.finished = True

    def _on_failed(self, params: dict) -> None:
        call = self._call(str(params.get("requestId") or ""))
        if call is not None:
            call.failed = str(params.get("errorText") or "failed")

    # ---- bodies ---------------------------------------------------------------------------
    def bodies_to_read(self) -> list[str]:
        """Request ids whose reply is complete and not read yet."""
        return list(self._finished)

    def feed_body(self, request_id: str, body: str | None) -> None:
        """Hand over a reply's text. ``None`` = it could not be read; never asked for again."""
        kind = self._finished.pop(request_id, "")
        if kind == "post":
            call = self._call(request_id)
            if call is not None:
                call.body = body or ""
                call.read = True
                # Gone from Chrome's buffer is not a refusal: the post may well have landed.
                call.failed = "" if body is not None else "reply could not be read"
            return
        if body is None:
            return
        try:
            data = json.loads(body)
        except ValueError:
            return
        if not isinstance(data, dict):
            return
        if kind == "list":
            self._on_list(data)
        elif kind == "status":
            self._project_status = _as_int(data.get("project_status"))
        elif kind == "profile":
            user = data.get("user") if isinstance(data.get("user"), dict) else {}
            self._handle = str(user.get("unique_id") or "") or self._handle

    def _on_list(self, data: dict) -> None:
        extra = data.get("extra") if isinstance(data.get("extra"), dict) else {}
        self._server_now = _as_int(extra.get("now")) // 1000 or self._server_now
        self._list_read_at = self._clock()
        for item in data.get("item_list") or []:
            if isinstance(item, dict) and item.get("item_id"):
                self._items[str(item["item_id"])] = item

    # ---- answers --------------------------------------------------------------------------
    # Everything below speaks about the newest call not yet judged. A call stays unjudged however
    # long ago its press was given up on: one that left late is still this post.
    def settle(self) -> None:
        """The newest call was read and refused: it no longer speaks for the post. Any call after
        this moment is a new one. Take it the moment the answer is read, not after waiting on it."""
        self._settled = len(self._calls)

    def sent(self) -> bool:
        return len(self._calls) > self._settled

    def sent_at(self) -> float:
        return self._calls[-1].sent_at if self.sent() else 0.0

    def in_flight(self) -> bool:
        """The post call left the browser and its reply is not read yet."""
        if not self.sent():
            return False
        call = self._calls[-1]
        return not call.failed and not call.read

    def lost(self) -> str:
        """The call died in the network, so nobody can say whether TikTok took it."""
        return self._calls[-1].failed if self.sent() else ""

    def answer(self) -> PostAnswer | None:
        if not self.sent():
            return None
        call = self._calls[-1]
        if not call.read or call.failed:
            return None
        return parse_post_answer(call.body, http_status=call.http_status, captcha=call.captcha)

    def last_answer(self) -> PostAnswer | None:
        """The newest reply, judged or not. For the evidence file; never for a decision."""
        for call in reversed(self._calls):
            if call.read and not call.failed:
                return parse_post_answer(
                    call.body, http_status=call.http_status, captcha=call.captcha
                )
        return None

    @property
    def handle(self) -> str:
        return self._handle

    @property
    def project_status(self) -> int:
        return self._project_status

    def server_now(self) -> int:
        """TikTok's clock in epoch seconds, as of the last list. 0 before any list was read."""
        return self._server_now

    def item(self, item_id: str) -> dict | None:
        return self._items.get(str(item_id))

    def listed_since(self, moment: float) -> bool:
        """A Posts list has been read after ``moment`` (this object's clock)."""
        return self._list_read_at > moment

    def newest_after(self, pressed_at: float, caption: str = "") -> dict | None:
        """The newest listed clip created after the press whose caption fits, or None.

        Only for a reply that was lost: there is no item id to look for. "After the press" is the
        whole safeguard: the same caption comes back on a retry of the same row and on every clip of
        a product, so the clip before this one must not pass for it. It is judged on TikTok's own
        clock, carried back from the last list by how long ago the press was, because a PC's clock
        can be off (this machine's ran 55 s fast, MEASURED). A caption has to fit where one exists."""
        if not self._server_now or not self._list_read_at:
            return None
        since = self._server_now - int(self._list_read_at - pressed_at) - PRESS_SLACK_S
        want = _caption_key(caption)
        best: dict | None = None
        for item in self._items.values():
            if _as_int(item.get("create_time")) < since:
                continue
            if want and not _caption_key(str(item.get("desc") or "")).startswith(want):
                continue
            if best is None or _as_int(item.get("create_time")) > _as_int(best.get("create_time")):
                best = item
        return best


def _caption_key(text: str) -> str:
    """The first words of a caption, spacing ignored. TikTok rewrites a caption's tail (hashtags
    become entities, trailing spaces go), so only its head can be compared."""
    return re.sub(r"\s+", "", text or "")[:24]


def _kind_of(url: str) -> str:
    if _POST_CALL_RE.search(url):
        return "post"
    if _ITEM_LIST_RE.search(url):
        return "list"
    if _PROJECT_STATUS_RE.search(url):
        return "status"
    if _PROFILE_RE.search(url):
        return "profile"
    return ""
