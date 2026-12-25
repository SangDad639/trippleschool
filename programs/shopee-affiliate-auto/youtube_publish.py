"""YouTube Shorts on the chosen channel. The posting rules are the shared ones in facebook_publish.py.

Ported from Triple Bot (read only, never imported): ``youtube_publish.py`` (Studio upload dialog:
the file input, the two ``#textbox`` fields, not-for-kids, Next until Visibility, Public, Done; the
video id from the dialog's link; a "published" dialog is not proof until the video reads back as
public) and ``youtube_comment.py`` (a link comment is looked for on the kept video id before one is
written). Links in a Short's description and comments cannot be tapped by viewers; every answer says
so, next to where the link was put.

The browser class drives studio.youtube.com through this program's own Chrome profile. Its selectors
come from Triple Bot and are not yet checked here on a live channel ("ยังไม่ได้ทดสอบกับบัญชีจริง").
"""
from contextlib import contextmanager
import re
import time

import facebook_publish as flow
from errors import ServiceError

TITLE_MAX = 100
DESCRIPTION_MAX = 5000
SHORTS_NOTE = "ลิงก์ใน YouTube Shorts กดไม่ได้ ทั้งในคำอธิบายและคอมเมนต์ ผู้ชมต้องคัดลอกไปเปิดเอง"
WHERE = dict(caption="ลิงก์อยู่ในคำอธิบาย", comment="ลิงก์อยู่ในคอมเมนต์แรก")


def _clean(text, limit):
    """Studio refuses angle brackets in a title or description."""
    return re.sub(r"[<>]", "", text or "").strip()[:limit]


def title_of(task, caption):
    value = ((task.get("creative") or {}).get("captions") or {}).get("yt")
    title = value.get("title") if isinstance(value, dict) else ""
    first_line = caption.splitlines()[0] if caption else ""
    return _clean(title or first_line, TITLE_MAX)


def pick_channel(account, dest):
    """The channel saved on the Row, or the account's only channel. Anything else waits for a person."""
    channels = account.get("channels") or []
    if not channels:
        raise flow.hold("ยังไม่รู้ช่อง YouTube ของบัญชีนี้ กดตรวจบัญชีเพื่อโหลดช่อง")
    wanted = str(dest.get("channel") or "")
    if not wanted and len(channels) > 1:
        raise flow.hold("บัญชีนี้มีหลายช่อง เลือกช่อง YouTube ในชุดก่อน")
    wanted = wanted or str(channels[0].get("id"))
    channel = next((c for c in channels if str(c.get("id")) == wanted), None)
    if not channel:
        raise flow.hold("ไม่พบช่องที่เลือกในบัญชีนี้ กดตรวจบัญชีเพื่อโหลดช่องใหม่ หรือเลือกช่องใหม่ในชุด")
    return dict(channel)


def build_job(provider, task, state, step):
    dest = task["config"]["dest"][step]
    account = flow.find_account(state, dest, "yt")
    channel = pick_channel(account, dest)
    caption, marker = flow.caption_of(task, step), flow.marker_for(task["id"])
    placement, link = dest.get("link", "comment"), task.get("affiliate") or ""
    tail = (f"\n\n{flow.LINK_LEAD}{link}" if placement == "caption" else "") + "\n\n" + marker
    if caption and len(_clean(caption, DESCRIPTION_MAX)) + len(tail) > DESCRIPTION_MAX:
        raise ServiceError("technical", "คำอธิบาย YouTube ยาวเกินไป", nothing_sent=True)
    return flow.Job(dest=step, task_id=task["id"], account=account, target=channel, placement=placement,
                    folder=provider.engine.root / "tasks" / task["id"], leg=task["legs"][step], link=link,
                    caption=caption and _clean(caption, DESCRIPTION_MAX) + tail, title=title_of(task, caption),
                    clip=lambda: flow.clip_path(provider.engine.root, task),
                    notes=[WHERE.get(placement, ""), SHORTS_NOTE])


# ----- studio.youtube.com through this program's Chrome profile (not yet run on a live channel) ----

STUDIO = "https://studio.youtube.com"
RECENT = 6
_VIDEO = re.compile(r"/video/([A-Za-z0-9_-]{11})/")
_SHARE = re.compile(r"(?:youtu\.be/|/shorts/|[?&]v=)([A-Za-z0-9_-]{11})")
_PUBLIC = re.compile(r"^\s*(Public|สาธารณะ)\s*$", re.I)
_LINKS_JS = "() => [...document.querySelectorAll('a[href]')].map(a => a.href)"
_DIALOG_LINKS_JS = "() => [...document.querySelectorAll('ytcp-uploads-dialog a[href]')].map(a => a.href)"
_COMMENTS_JS = """() => [...document.querySelectorAll('ytd-comment-thread-renderer')].map(c => ({
  author: (c.querySelector('#author-text') || {}).href || '',
  text: ((c.querySelector('#content-text') || {}).innerText || ''),
  links: [...c.querySelectorAll('#content-text a[href]')].map(a => a.href)}))"""
_DONE_READY_MS = 240000


class YouTubeSite:
    def __init__(self, page):
        self.page = page

    def _open(self, url):
        self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
        self.page.wait_for_timeout(3000)
        if "accounts.google.com" in self.page.url:
            raise ServiceError("login", "YouTube หลุดจากระบบ กดเข้าสู่ระบบที่การ์ดบัญชี")

    def sign_in(self, account):
        self._open(STUDIO + "/")
        if "/channel/" not in self.page.url:
            raise ServiceError("login", "YouTube Studio ยังไม่เปิดช่องของบัญชีนี้ กดเข้าสู่ระบบที่การ์ดบัญชี")

    def use_target(self, channel):
        self._open(f"{STUDIO}/channel/{channel['id']}")
        if f"/channel/{channel['id']}" not in self.page.url:
            raise flow.hold("บัญชีนี้เปิดช่องที่เลือกไม่ได้ ตรวจสิทธิ์ของช่อง แล้วกดตรวจบัญชีอีกครั้ง")

    def _video(self, video_id, marker):
        """None, or the video when its description carries this task's marker."""
        self._open(f"{STUDIO}/video/{video_id}/edit")
        boxes = self.page.locator('[id="textbox"]')
        if boxes.count() < 2 or marker not in boxes.nth(1).inner_text(timeout=10000):
            return None
        shown = self.page.locator("ytcp-video-metadata-visibility, #visibility-text").first
        public = bool(shown.count()) and bool(_PUBLIC.match(shown.inner_text(timeout=5000)))
        return dict(id=video_id, url=f"https://www.youtube.com/shorts/{video_id}", public=public)

    def find_post(self, channel, marker, hint=None, wait=0):
        deadline = time.monotonic() + wait
        while True:
            self._open(f"{STUDIO}/channel/{channel['id']}/videos/short")
            found = [m[1] for href in self.page.evaluate(_LINKS_JS) if (m := _VIDEO.search(href))]
            for video_id in list(dict.fromkeys(([hint] if hint else []) + found))[:RECENT + 1]:
                video = self._video(video_id, marker)
                if video and (video["public"] or time.monotonic() >= deadline):
                    return video
            if time.monotonic() >= deadline:
                return None
            self.page.wait_for_timeout(15000)

    def _type(self, box, text):
        box.click()
        self.page.keyboard.press("Control+A")
        self.page.keyboard.insert_text(text)

    def upload(self, channel, clip, job, before_send):
        self._open(f"{STUDIO}/channel/{channel['id']}/videos/upload?d=ud")
        picker = self.page.locator("input[type=file]").first
        picker.wait_for(state="attached", timeout=120000)
        before_send()                       # YouTube holds the file from here on, even as a draft
        picker.set_input_files(str(clip))
        boxes = self.page.locator('[id="textbox"]')
        boxes.nth(1).wait_for(timeout=60000)
        if job.title:
            self._type(boxes.nth(0), job.title)
        self._type(boxes.nth(1), job.caption)
        self.page.locator("tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']").click()
        for _ in range(4):
            if self.page.locator('#privacy-radios *[name="PUBLIC"]').count():
                break
            self.page.locator("#next-button").click()
            self.page.wait_for_timeout(1500)
        self.page.locator('#privacy-radios *[name="PUBLIC"]').click()
        video_id = next((m[1] for href in self.page.evaluate(_DIALOG_LINKS_JS) if (m := _SHARE.search(href))), "")
        self.page.wait_for_selector("#done-button:not([aria-disabled='true'])", timeout=_DONE_READY_MS)
        self.page.locator("#done-button").click()
        self.page.wait_for_timeout(5000)
        return dict(id=video_id) if video_id else {}

    def _comments(self, post):
        self._open(f"https://www.youtube.com/watch?v={post['id']}")
        self.page.mouse.wheel(0, 1200)
        self.page.wait_for_timeout(3000)

    def find_comment(self, post, link, wait=0):
        deadline = time.monotonic() + wait
        while True:
            self._comments(post)
            for item in self.page.evaluate(_COMMENTS_JS):
                if link in item["text"] or any(flow.same_link(href, link) for href in item["links"]):
                    return True
            if time.monotonic() >= deadline:
                return False
            self.page.wait_for_timeout(10000)

    def comment(self, post, text, before_send):
        self._comments(post)
        self.page.locator("#simplebox-placeholder").first.click()
        box = self.page.locator("#contenteditable-root").first
        box.wait_for(timeout=15000)
        box.fill(text)
        before_send()
        self.page.locator("#submit-button").first.click()
        self.page.wait_for_timeout(4000)


@contextmanager
def open_site(profile):
    """One background tab in the account's own Chrome profile."""
    import shopee_chrome
    with shopee_chrome.background_tab(profile) as page:
        yield YouTubeSite(page)
