"""studio.youtube.com and www.youtube.com in the account's own Chrome profile, on the chosen channel.

YouTubeSite is what ``facebook_publish.publish`` drives: sign_in, use_target, find_post, upload, find_comment,
comment. The upload window is in youtube_studio.py, comments in youtube_comments.py.

A Short is only ours when Studio shows this task's marker in it (in the description, or as the name of a draft that
was cut off before its description was typed), and only on the chosen channel: Studio says which channel it has
open, and that channel's own list holds the video. It is posted only when Studio, or the video's own page, says
Public. The tests run this in a real Chrome against hand-written pages; it has not been run on a live channel yet.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import time
from urllib.parse import unquote, urlsplit

from errors import ServiceError
from facebook_common import SHORT_LINK, go, hold, save_screen, until
import youtube_account
from youtube_comments import Comments
from youtube_studio import NOT_READY, Wizard

STUDIO = "https://studio.youtube.com"
WATCH = "https://www.youtube.com/watch?v="
TWO_POSTS = "พบคลิปของงานนี้ในช่องมากกว่าหนึ่งคลิป เปิด YouTube Studio แล้วลบคลิปที่เกินออกก่อน ระบบจะไม่อัปเพิ่ม"
RECENT = 6                  # newest videos of the channel opened when looking for one
_PUBLIC = {"public", "สาธารณะ"}
_NOT_PUBLIC = {"private", "unlisted", "draft", "scheduled", "ส่วนตัว", "ไม่เป็นสาธารณะ", "ไม่แสดง", "ไม่อยู่ในรายการ",
               "ฉบับร่าง", "ร่าง", "กำหนดเวลา", "กำหนดเวลาแล้ว", "ตั้งเวลาแล้ว"}
# Studio says which channel it has open in its page settings (Triple Bot reads the same name from its HTML).
_CHANNEL_JS = r"""() => {
  const known = window.ytcfg && ytcfg.get && ytcfg.get('CHANNEL_ID');
  if (known) return String(known);
  for (const s of document.scripts) {
    const m = (s.textContent || '').match(/"CHANNEL_ID"\s*:\s*"(UC[A-Za-z0-9_-]{20,})"/);
    if (m) return m[1];
  }
  return '';
}"""
_ROWS_JS = r"""() => {
  const rows = new Map();
  for (const a of document.querySelectorAll('a[href]')) {
    const m = a.href.match(/\/video\/([A-Za-z0-9_-]{11})(?:\/|$)|[?&]udvid=([A-Za-z0-9_-]{11})/);
    if (!m) continue;
    const row = a.closest('ytcp-video-row') || a, id = m[1] || m[2];
    if (!rows.has(id)) rows.set(id, (row.innerText || '').slice(0, 400));
  }
  return [...rows].slice(0, 30).map(([id, text]) => ({id, text}));
}"""
_VIDEO_JS = r"""() => ({
  texts: [...document.querySelectorAll('[id="textbox"]')].slice(0, 2).map(e => e.innerText || ''),
  shown: [...document.querySelectorAll('ytcp-video-metadata-visibility,#visibility-text')].map(e => e.innerText || '').join('\n')})"""
# The video's own page says it too: general knowledge about YouTube's page, not measured by either program.
_WATCH_JS = r"""() => {
  const r = window.ytInitialPlayerResponse || {}, v = r.videoDetails || {};
  const m = (r.microformat || {}).playerMicroformatRenderer || {};
  return {id: String(v.videoId || ''), channel: String(v.channelId || ''), private: v.isPrivate, unlisted: m.isUnlisted};
}"""


@dataclass(frozen=True)
class Waits:
    """Milliseconds between looks at a page, seconds for a whole step. The tests shorten them."""
    settle: int = 3000          # ms after a page opens
    poll: int = 1000            # ms between two looks at the same page
    again: int = 15000          # ms between two rounds of looking for a new video
    click: int = 15000          # ms for one click
    step: float = 30            # s for a control to show or a choice to stick
    window: float = 120         # s for the upload window, and for its details after the file
    next: float = 90            # s for Next to open
    stall: float = 300          # s without any progress
    upload: float = 1800        # s for the whole upload
    ready: float = 240          # s for Publish to open
    taken: float = 45           # s for Studio to say it has taken it
    landed: float = 20          # s for a sent comment to show


def shown_public(text):
    """True or False from the words Studio shows for the visibility. None when it shows neither."""
    lines = {line.strip().casefold() for line in str(text or "").splitlines()}
    if lines & _NOT_PUBLIC:
        return False
    return True if lines & _PUBLIC else None


class YouTubeSite:
    def __init__(self, page, waits=Waits()):
        self.page, self.waits = page, waits
        self.account, self.channel, self.folder = {}, {}, None

    # ----- where the browser is, and which channel it is on -----------------------------------------

    def _open(self, url):
        go(self.page, url)
        self.page.wait_for_timeout(self.waits.settle)
        if "accounts.google.com" in self.page.url:
            raise ServiceError("login", "YouTube หลุดจากระบบ กดเข้าสู่ระบบที่การ์ดบัญชี")

    def sign_in(self, account):
        self._open(STUDIO + "/")
        if youtube_account.studio_reason(self.page.url) == youtube_account.NO_CHANNEL:
            raise hold(youtube_account.NO_CHANNEL, "target")
        if "/channel/" not in self.page.url:
            raise ServiceError("login", "YouTube Studio ยังไม่เปิดช่องของบัญชีนี้ กดเข้าสู่ระบบที่การ์ดบัญชี")
        self.account = account

    def use_target(self, channel, folder=None):
        self.channel, self.folder = channel, folder
        self._open(f"{STUDIO}/channel/{channel['id']}")
        if f"/channel/{channel['id']}" not in self.page.url:
            raise hold(self._other_channel(), "target")
        self.require_studio_channel()

    def _other_channel(self):
        return "บัญชีนี้เปิดช่องที่เลือกไม่ได้ สลับเป็นช่องนั้นใน YouTube แล้วกดตรวจบัญชีอีกครั้ง"

    def require_studio_channel(self, sending=False):
        """Studio keeps the address of a channel it refuses to open, so its own channel id is what is read.
        Before something is sent it must really say so; while only looking, silence is no other channel."""
        shown = until(self.page, self.waits.step / 3 if sending else 0, lambda: self.page.evaluate(_CHANNEL_JS),
                      self.waits.poll)
        if shown and shown != self.channel["id"]:
            raise hold(self._other_channel(), "target")
        if sending and not shown:
            raise RuntimeError("ยังยืนยันไม่ได้ว่า YouTube Studio เปิดช่องที่เลือกอยู่ จึงยังไม่ส่ง")

    def require_channel(self):
        """A comment goes out as the channel open on youtube.com, whatever Studio's address says. An account known to
        have one channel may go on when YouTube does not say which one is open, but not when it names another."""
        found = youtube_account.channels_from(self.page.evaluate(youtube_account.CHANNELS_JS) or {})
        opened = next((c["id"] for c in found if c["selected"]), "")
        silent = not opened or len(found) == 1 and not opened.startswith("UC")
        if opened != self.channel["id"] and not (silent and len(self.account.get("channels") or []) < 2):
            raise hold(f"ช่องที่เปิดอยู่ใน YouTube ไม่ใช่ {self.channel.get('name') or self.channel['id']} "
                       "สลับช่องใน YouTube แล้วกดตรวจบัญชีอีกครั้ง", "target")

    def is_channel(self, address):
        """``address`` (the author of a comment) is the chosen channel, by its handle or id."""
        path = unquote(urlsplit(str(address or "")).path).strip("/").casefold()
        handle = str(self.channel.get("handle") or "").casefold()
        return path == f"channel/{self.channel['id']}".casefold() or bool(handle) and path == "@" + handle.lstrip("@")

    # ----- reading a Short back ---------------------------------------------------------------------

    def _listed(self):
        """The newest videos in the chosen channel's own lists: Shorts, and the list a draft may still be in."""
        rows = {}
        for tab in ("short", "upload"):
            self._open(f"{STUDIO}/channel/{self.channel['id']}/videos/{tab}")
            if f"/channel/{self.channel['id']}/" not in self.page.url:
                continue
            self.require_studio_channel()
            for row in (until(self.page, self.waits.step / 6, lambda: self.page.evaluate(_ROWS_JS),
                              self.waits.poll) or [])[:RECENT]:
                rows.setdefault(row["id"], row["text"])
        return rows

    def _video(self, video_id, marker, row=None):
        """None, or the video when it carries this task's marker and is on the chosen channel."""
        self._open(f"{STUDIO}/video/{video_id}/edit")
        shown = until(self.page, self.waits.step / 3, lambda: (
            (v := self.page.evaluate(_VIDEO_JS)) and len(v["texts"]) > 1 and any(v["texts"]) and v), self.waits.poll)
        title, text = shown["texts"] if shown else (row or "", "")
        if marker not in text and marker.lstrip("#") not in title:
            return None
        if row is None and self.page.evaluate(_CHANNEL_JS) != self.channel["id"]:
            return None                             # not in this channel's list, and Studio does not say whose it is
        public = shown_public(shown["shown"]) if shown else shown_public(row)
        if public is None:
            public = self._public_on_its_page(video_id)
        return dict(id=video_id, url=f"https://www.youtube.com/shorts/{video_id}", public=public,
                    links=SHORT_LINK.findall(text))

    def _public_on_its_page(self, video_id):
        self.open_watch(dict(id=video_id))
        seen = self.page.evaluate(_WATCH_JS)
        if seen["id"] != video_id or seen["channel"] != self.channel["id"]:
            return None
        return False if seen["private"] or seen["unlisted"] else True if seen["private"] is False else None

    def _look(self, marker, hint):
        rows = self._listed()
        ids = list(dict.fromkeys(([hint] if hint else []) + list(rows)))
        return [v for i in ids if (v := self._video(i, marker, rows.get(i)))]

    def find_post(self, channel, marker, hint=None, wait=0):
        """The channel's own Short with this marker. While there is time left only a public one is an answer:
        Studio shows a new one as private or a draft for a while."""
        deadline = time.monotonic() + wait
        while True:
            found = self._look(marker, hint)
            public, late = [v for v in found if v["public"]], time.monotonic() >= deadline
            if len(public) > 1:
                self.keep_screen("find", TWO_POSTS, videos=[v["id"] for v in found])
                raise ServiceError("technical", TWO_POSTS)
            if public:
                return public[0]
            if late:
                self.keep_screen("find", "ไม่พบคลิปที่ยืนยันว่าเผยแพร่แล้ว",
                                 videos=[dict(id=v["id"], public=v["public"]) for v in found])
                return next((v for v in found if v["public"] is False), None)
            self.page.wait_for_timeout(self.waits.again)

    # ----- sending ----------------------------------------------------------------------------------

    def keep_screen(self, what, reason, **facts):
        """yt-post-check / yt-find-check / yt-comment-check in the task's folder (facebook_common.save_screen)."""
        save_screen(self.page, self.folder, f"yt-{what}-check", reason, channel=self.channel.get("id", ""), **facts)

    @contextmanager
    def _kept(self, what, **facts):
        try:
            yield
        except Exception as exc:
            if not getattr(exc, "withdrawn", False):
                self.keep_screen(what, exc, **facts)
            raise

    def upload(self, channel, clip, job, before_send):
        with self._kept("post"):
            self._open(f"{STUDIO}/channel/{channel['id']}/videos/upload?d=ud")
            if youtube_account.studio_reason(self.page.url):
                raise hold(NOT_READY, "target")
            return Wizard(self, job).publish(clip, before_send)

    def open_watch(self, post):
        self._open(WATCH + post["id"])

    def find_comment(self, post, link, wait=0):
        deadline = time.monotonic() + wait
        while True:
            if Comments(self).find(post, link):
                return True
            if time.monotonic() >= deadline:
                return False
            self.page.wait_for_timeout(self.waits.again)

    def comment(self, post, text, before_send):
        link = next(iter(SHORT_LINK.findall(text)), "")
        with self._kept("comment", video=post["id"]):
            Comments(self).send(post, text, link, before_send)


@contextmanager
def open_site(profile):
    """One tab in the account's Chrome profile."""
    import chrome_session
    with chrome_session.tab(profile) as page:
        yield YouTubeSite(page)
