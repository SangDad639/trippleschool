"""Facebook Reels on a Page, and the posting rules shared with youtube_publish.py.

Ported from Triple Bot (read only, never imported): ``facebook_publish.py`` (read the post back by id
before calling it posted), ``facebook_verify.py`` (a success toast is not proof: the permalink must
open as the Page's own video), and ``hub.py`` (one leg retried on its own, the post id kept for a
comment-only retry). The marker, intent and comment rules follow
``../affiliate-link-post/facebook_receipts.py`` and its ``providers.Provider.facebook``.

How one destination is posted (``publish``), whatever the service:
  1. Sign-in and the chosen Page/channel are checked before anything is uploaded. A problem holds
     that account only, and nothing was sent.
  2. When an earlier try may have sent (``submitted``, ``checkOnly``, or our own intent file), the
     post is looked for by its marker first. Found: it is used, never posted again.
  3. An intent file is written, atomically and once, right before the step that reaches the
     service. If it exists and the post cannot be found, nothing is sent again until it is found.
  4. The post is read back from the service; only that read is a receipt.
  5. A link comment is a separate step on the kept post id, with its own intent file.

The browser classes at the bottom drive www.facebook.com through this program's own Chrome profile.
Their selectors are not yet checked against a live account ("ยังไม่ได้ทดสอบกับบัญชีจริง"); the
tests drive ``publish`` through a fake site instead.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlsplit

from errors import ServiceError
from storage import read, write

LINK_LEAD = "พิกัดสินค้า "
SHORT_LINK = re.compile(r"https://s\.shopee\.co\.th/[A-Za-z0-9_-]+")
POST_WAIT = 240          # seconds the service may take to show a just-sent post
COMMENT_WAIT = 60
CAPTION_MAX = 2200
NAMES = dict(fb="Facebook", yt="YouTube")


# ----- shared with youtube_publish.py --------------------------------------------------------------

def marker_for(task_id):
    """A short tag in the post text that finds this task's post again, and nothing else."""
    return "#ref" + hashlib.sha256(task_id.encode()).hexdigest()[:8]


def same_link(href, expected):
    """True when ``href`` opens ``expected``, also through Facebook's l.php redirect."""
    if not isinstance(href, str) or not SHORT_LINK.fullmatch(expected or ""):
        return False
    try:
        parsed = urlsplit(href.strip())
        if parsed.hostname in ("l.facebook.com", "lm.facebook.com") and parsed.path == "/l.php":
            targets = parse_qs(parsed.query).get("u", [])
            if len(targets) != 1:
                return False
            parsed = urlsplit(targets[0])
        if parsed.hostname == "www.youtube.com" and parsed.path == "/redirect":
            targets = parse_qs(parsed.query).get("q", [])
            if len(targets) != 1:
                return False
            parsed = urlsplit(targets[0])
    except ValueError:
        return False
    wanted = urlsplit(expected)
    return (parsed.scheme, parsed.hostname, parsed.path.rstrip("/")) == ("https", wanted.hostname, wanted.path)


def clip_path(root, task):
    """The task's own clip. ``task["video"]`` is a name the server chose; it must stay in the task folder."""
    folder = (Path(root) / "tasks" / task["id"]).resolve()
    value = task.get("video")
    if not isinstance(value, str) or not value.strip():
        raise ServiceError("technical", "งานนี้ยังไม่มีคลิป", nothing_sent=True)
    media = f"/media/{task['id']}/"
    value = value[len(media):] if value.startswith(media) else value
    path = Path(value)
    path = (path if path.is_absolute() else folder / path).resolve()
    if folder not in path.parents or path.suffix.lower() != ".mp4":
        raise ServiceError("technical", "ไฟล์คลิปไม่อยู่ในงานนี้ จึงไม่ส่ง", nothing_sent=True)
    if not path.is_file() or not path.stat().st_size:
        raise ServiceError("technical", "ไม่พบไฟล์คลิปของงานนี้", nothing_sent=True)
    return path


def caption_of(task, step):
    """The destination's caption from the creative step: a string, or ``{"title", "text"}``."""
    value = ((task.get("creative") or {}).get("captions") or {}).get(step)
    if isinstance(value, dict):
        value = value.get("text") or value.get("description") or ""
    return value.strip() if isinstance(value, str) else ""


def hold(text):
    """A problem a person must fix on this one account. Nothing was sent."""
    return ServiceError("login", text, nothing_sent=True)


def find_account(state, dest, service):
    account = next((a for a in state["accounts"] if a["id"] == dest.get("account")), None)
    if not account or account["service"] != service:
        raise hold(f"ไม่พบบัญชี {NAMES[service]} ของชุดนี้ เลือกบัญชีใหม่ในชุด")
    if not account.get("connected"):
        raise hold(f"บัญชี {NAMES[service]} ยังไม่ได้เชื่อม กดเข้าสู่ระบบที่การ์ดบัญชี")
    return account


@dataclass
class Job:
    """One destination of one task, and what this try has sent so far."""
    dest: str
    task_id: str
    account: dict
    target: dict                    # the Page or channel: {"id", "name", ...}
    folder: Path
    leg: dict
    placement: str                  # "caption" or "comment"
    link: str
    caption: str
    title: str = ""
    clip: object = None             # () -> Path, so a missing clip only matters when uploading
    notes: list = field(default_factory=list)
    sent: list = field(default_factory=list)
    earlier: bool = False           # an earlier try recorded that it sent this step

    @property
    def marker(self):
        return marker_for(self.task_id)

    def file(self, name):
        return self.folder / f"{self.dest}-{name}.json"


def _intent(job, kind):
    path = job.file(kind + "-intent")
    return read(path) if path.is_file() else None


def _mark_sent(job, kind):
    """Recorded once, atomically, right before the step that reaches the service."""
    def before_send():
        if not job.sent:
            write(job.file(kind + "-intent"), dict(taskId=job.task_id, dest=job.dest, target=job.target["id"],
                                                   marker=job.marker, placement=job.placement, at=time.time()))
            job.sent.append(kind)
    return before_send


def _wrap(job, exc, prefix=""):
    """Any failure as a ServiceError that says honestly whether something may have been sent."""
    kind = getattr(exc, "kind", "technical")
    text = str(exc)[:300] or type(exc).__name__
    return ServiceError(kind, prefix + text, nothing_sent=not (job.sent or job.earlier))


def _record(job, name, **values):
    write(job.file(name), dict(taskId=job.task_id, target=job.target["id"], at=time.time(), **values))


def _answer(job, state, post, link_state):
    result = dict(state=state, receipt=post["id"], url=post.get("url", ""),
                  post=dict(state="done", id=post["id"], url=post.get("url", "")),
                  link=dict(placement=job.placement, state=link_state))
    if job.notes:
        result["note"] = result["link"]["note"] = " · ".join(job.notes)
    _record(job, "link", placement=job.placement, state=link_state, note=result.get("note", ""))
    return result


def publish(site, job):
    """Post one destination through ``site``. Returns the providers.py answer or raises ServiceError."""
    leg = job.leg
    job.earlier = bool(_intent(job, "comment" if leg.get("receipt") else "post"))
    try:
        site.sign_in(job.account)
        site.use_target(job.target)
        if leg.get("receipt"):
            return _link_step(site, job, dict(id=leg["receipt"], url=leg.get("url", "")))
        post = None
        if leg.get("submitted") or leg.get("checkOnly") or job.earlier:
            post = site.find_post(job.target, job.marker, hint=_hint(job), wait=0)
        if leg.get("checkOnly") and (not post or post.get("public") is False):
            return dict(state="absent")
        post = _public(job, post or _send_post(site, job))
        _record(job, "post", id=post["id"], url=post.get("url", ""), marker=job.marker)
    except ServiceError as exc:
        raise _wrap(job, exc) from exc
    except Exception as exc:
        raise _wrap(job, ServiceError("technical", f"{NAMES[job.dest]} · {exc}")) from exc
    if job.placement == "comment":
        # The post is saved first; the link comes on the next try with the post id kept.
        return _answer(job, "comment", post, "pending")
    return _answer(job, "done", post, "inCaption")


def _public(job, post):
    """A clip uploaded but left private/draft exists: it is never uploaded again."""
    if post.get("public") is False:
        name = NAMES[job.dest]
        raise ServiceError("technical", f"อัปโหลดคลิปขึ้น {name} ไว้แล้วแต่ยังไม่เผยแพร่ "
                                        f"เปิด {name} Studio แล้วกดเผยแพร่เอง ระบบจะไม่อัปซ้ำ")
    return post


def _hint(job):
    saved = job.file("post")
    return read(saved).get("id") if saved.is_file() else (_intent(job, "post") or {}).get("hint")


def _send_post(site, job):
    if _intent(job, "post"):
        raise ServiceError("technical", f"ส่งโพสต์ {NAMES[job.dest]} ไปแล้ว แต่ยังไม่พบโพสต์ "
                                        "จะตรวจอีกครั้ง ไม่ส่งซ้ำ")
    if not SHORT_LINK.fullmatch(job.link or ""):
        raise ServiceError("technical", "ลิงก์ Affiliate ไม่ถูกต้อง จึงไม่โพสต์", nothing_sent=True)
    if not job.caption:
        raise ServiceError("technical", "ยังไม่มีแคปชันของช่องนี้", nothing_sent=True)
    clip = job.clip()
    answer = site.upload(job.target, clip, job, _mark_sent(job, "post")) or {}
    if not job.sent:                    # a site that skipped the record may still have sent
        _mark_sent(job, "post")()
        raise ServiceError("technical", "ตัวอัปโหลดไม่ได้บันทึกเจตนาก่อนส่ง จะตรวจก่อนส่งใหม่")
    if answer.get("id"):
        write(job.file("post-intent"), {**_intent(job, "post"), "hint": answer["id"]})
    post = site.find_post(job.target, job.marker, hint=answer.get("id"), wait=POST_WAIT)
    if not post:
        raise ServiceError("technical", f"ส่งโพสต์ {NAMES[job.dest]} แล้ว แต่ยังไม่พบโพสต์ "
                                        "จะตรวจอีกครั้ง ไม่ส่งซ้ำ")
    return post


def _link_step(site, job, post):
    """The post is up; only the link comment may remain. The post id is kept, never posted again."""
    prefix = f"โพสต์ {NAMES[job.dest]} ขึ้นแล้ว · แปะลิงก์ในคอมเมนต์ไม่สำเร็จ · "
    if job.placement != "comment":
        return _answer(job, "done", post, "inCaption")
    try:
        if site.find_comment(post, job.link, wait=0):
            return _answer(job, "done", post, "done")
        if _intent(job, "comment"):
            raise ServiceError("technical", "แปะลิงก์ไปแล้ว แต่ยังไม่เห็นคอมเมนต์ จะตรวจอีกครั้ง ไม่แปะซ้ำ")
        if not SHORT_LINK.fullmatch(job.link or ""):
            raise ServiceError("technical", "ลิงก์ Affiliate ไม่ถูกต้อง", nothing_sent=True)
        site.comment(post, LINK_LEAD + job.link, _mark_sent(job, "comment"))
        if not job.sent:
            _mark_sent(job, "comment")()
            raise ServiceError("technical", "ตัวแปะลิงก์ไม่ได้บันทึกเจตนาก่อนส่ง จะตรวจก่อนแปะใหม่")
        if not site.find_comment(post, job.link, wait=COMMENT_WAIT):
            raise ServiceError("technical", "แปะลิงก์แล้ว แต่ยังไม่เห็นคอมเมนต์ จะตรวจอีกครั้ง ไม่แปะซ้ำ")
    except ServiceError as exc:
        _record(job, "link", placement="comment", state="failed", note=str(exc)[:300])
        raise _wrap(job, exc, prefix) from exc
    except Exception as exc:
        _record(job, "link", placement="comment", state="failed", note=str(exc)[:300])
        raise _wrap(job, ServiceError("technical", str(exc)), prefix) from exc
    return _answer(job, "done", post, "done")


def run(provider, task, state, step, build, open_site):
    """The queue step: check what is saved, then one browser session under the account's lock."""
    try:
        job = build(provider, task, state, step)
    except (KeyError, TypeError, AttributeError) as exc:     # a task saved without what posting needs
        raise ServiceError("technical", "ข้อมูลงานไม่ครบ จึงไม่โพสต์", nothing_sent=True) from exc
    try:
        profile = provider.profile(job.account["id"])
    except ValueError as exc:
        raise hold(str(exc)) from exc
    with provider.account_lock(job.account["id"]):
        result = None
        try:
            with open_site(profile) as site:
                result = publish(site, job)
        except ServiceError:
            raise
        except Exception as exc:            # Chrome itself, before or after the work
            if result is not None:
                return result
            raise _wrap(job, ServiceError("technical", "เปิด Chrome ไม่สำเร็จ · " + str(exc)[:200])) from exc
        return result


def build_job(provider, task, state, step):
    """Facebook: the Page chosen in the Row must still be one of this account's Pages."""
    dest = task["config"]["dest"][step]
    account = find_account(state, dest, "fb")
    page_id = str(dest.get("page") or "")
    if not page_id:
        raise hold("ยังไม่ได้เลือกเพจ Facebook ของชุดนี้")
    page = next((p for p in account.get("pages") or [] if str(p.get("id")) == page_id), None)
    if not page:
        raise hold("ไม่พบเพจที่เลือกในบัญชีนี้ กดตรวจบัญชีเพื่อโหลดเพจใหม่ หรือเลือกเพจใหม่ในชุด")
    caption, marker = caption_of(task, step), marker_for(task["id"])
    placement, link = dest.get("link", "comment"), task.get("affiliate") or ""
    text = caption + (f"\n\n{LINK_LEAD}{link}" if placement == "caption" else "") + "\n\n" + marker
    if len(text) > CAPTION_MAX:
        raise ServiceError("technical", "แคปชัน Facebook ยาวเกินไป", nothing_sent=True)
    return Job(dest=step, task_id=task["id"], account=account, target=dict(page), placement=placement,
               folder=provider.engine.root / "tasks" / task["id"], leg=task["legs"][step], link=link,
               caption=caption and text, clip=lambda: clip_path(provider.engine.root, task))


# ----- www.facebook.com through this program's Chrome profile (not yet run on a live account) ------

_LOGIN = re.compile(r"/(?:login|checkpoint|two_step_verification)(?:[/?.]|$)")
_MISSING = re.compile(r"This content isn't available|เนื้อหานี้ไม่พร้อมใช้งาน", re.I)
_REEL = re.compile(r"/reel/(\d{6,})")
RECENT = 6                  # newest reels on the Page opened when looking for a post
_LINKS_JS = "() => [...document.querySelectorAll('a[href]')].map(a => a.href)"
_COMMENT_LINKS_JS = """() => [...document.querySelectorAll('[role="article"] a[href]')]
  .filter(a => a.closest('[role="article"]') && a.getClientRects().length).map(a => a.href)"""


class FacebookSite:
    def __init__(self, page):
        self.page = page

    def _open(self, url):
        self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
        self.page.wait_for_timeout(2500)
        if "/checkpoint" in self.page.url:
            raise ServiceError("captcha", "Facebook ขอให้ยืนยันตัวตน เปิดบัญชีแล้วยืนยันก่อน")
        if _LOGIN.search(self.page.url) or self.page.locator('input[type="password"]:visible').count():
            raise ServiceError("login", "Facebook หลุดจากระบบ กดเข้าสู่ระบบที่การ์ดบัญชี")

    def _cookie(self, name):
        return next((c["value"] for c in self.page.context.cookies(["https://www.facebook.com/"])
                     if c["name"] == name), "")

    def sign_in(self, account):
        self._open("https://www.facebook.com/")
        owner = self._cookie("c_user")
        if not owner:
            raise ServiceError("login", "Facebook หลุดจากระบบ กดเข้าสู่ระบบที่การ์ดบัญชี")
        if account.get("owner") and str(account["owner"]) != owner:
            raise ServiceError("login", "บัญชี Facebook ในโปรไฟล์นี้เปลี่ยนไป กดเข้าสู่ระบบใหม่")

    def use_target(self, page):
        self._open("https://www.facebook.com/profile.php?id=" + page["id"])
        if self._cookie("i_user") != page["id"]:
            switch = self.page.get_by_role("button", name=re.compile("Switch Now|Switch|สลับเลย|สลับตอนนี้", re.I))
            if switch.count():
                switch.first.click()
                self.page.wait_for_timeout(3000)
        if self._cookie("i_user") != page["id"]:
            raise hold("บัญชีนี้สลับเป็นเพจที่เลือกไม่ได้ ตรวจสิทธิ์ผู้ดูแลเพจ แล้วกดตรวจบัญชีอีกครั้ง")

    def _reel_has(self, reel_id, marker):
        self._open(f"https://www.facebook.com/reel/{reel_id}")
        body = self.page.locator("body").inner_text(timeout=10000)
        return (not _MISSING.search(body) and marker in body and self.page.locator("video").count() > 0)

    def find_post(self, page, marker, hint=None, wait=0):
        deadline = time.monotonic() + wait
        while True:
            self._open(f"https://www.facebook.com/profile.php?id={page['id']}&sk=reels_tab")
            found = [m[1] for href in self.page.evaluate(_LINKS_JS) if (m := _REEL.search(href))]
            ids = list(dict.fromkeys(([hint] if hint else []) + found))[:RECENT + 1]
            for reel_id in ids:
                if self._reel_has(reel_id, marker):
                    return dict(id=reel_id, url=f"https://www.facebook.com/reel/{reel_id}")
            if time.monotonic() >= deadline:
                return None
            self.page.wait_for_timeout(15000)

    def upload(self, page, clip, job, before_send):
        self._open("https://www.facebook.com/reels/create/")
        self.page.locator('input[type="file"]').first.set_input_files(str(clip))
        self.page.wait_for_timeout(5000)
        box = self.page.get_by_role("textbox", name=re.compile("Describe your reel|อธิบายรีล|คำอธิบาย", re.I))
        for _ in range(3):
            if box.count():
                break
            self.page.get_by_role("button", name=re.compile("^(Next|ถัดไป)$", re.I)).last.click()
            self.page.wait_for_timeout(2500)
        box.first.fill(job.caption)
        share = self.page.get_by_role("button", name=re.compile("^(Publish|Share|เผยแพร่|แชร์)$", re.I))
        if share.count() != 1:
            raise RuntimeError("ไม่พบปุ่มเผยแพร่ Reel ที่แน่นอน")
        before_send()
        share.first.click()
        self.page.wait_for_timeout(8000)
        return {}

    def find_comment(self, post, link, wait=0):
        deadline = time.monotonic() + wait
        while True:
            self._open(post.get("url") or f"https://www.facebook.com/reel/{post['id']}")
            if any(same_link(href, link) for href in self.page.evaluate(_COMMENT_LINKS_JS)):
                return True
            if time.monotonic() >= deadline:
                return False
            self.page.wait_for_timeout(10000)

    def comment(self, post, text, before_send):
        self._open(post.get("url") or f"https://www.facebook.com/reel/{post['id']}")
        boxes = self.page.get_by_role("textbox", name=re.compile(
            "Write a comment|Comment as|เขียนความคิดเห็น|แสดงความคิดเห็น", re.I))
        if boxes.count() != 1:
            raise RuntimeError("ยังระบุช่องคอมเมนต์ของโพสต์ไม่ได้")
        boxes.first.fill(text)
        before_send()
        boxes.first.press("Enter")
        self.page.wait_for_timeout(4000)


@contextmanager
def open_site(profile):
    """One background tab in the account's own Chrome profile."""
    import shopee_chrome
    with shopee_chrome.background_tab(profile) as page:
        yield FacebookSite(page)
