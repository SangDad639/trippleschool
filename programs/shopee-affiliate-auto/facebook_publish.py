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
  6. A try that may only look (``checkOnly``) answers ``absent`` when there is no public post, with
     ``pressed`` when an earlier try got as far as the publish button and nothing was found: it may still show.

An intent is taken back in one case only: the browser layer proves that its click never happened
(facebook_common.NotSent). The queue may then simply send again.

The profile comes from account_checks.ready_profile: this program's own, or the one another program signed
in. facebook_site.py drives www.facebook.com in one tab there and youtube_site.py does YouTube. Both are tried
in a real Chrome against hand-written pages only ("ยังไม่ได้ทดสอบกับบัญชีจริง").
"""
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import time

import account_checks
from errors import ServiceError
from facebook_common import NotSent, SHORT_LINK, hold, same_link
from facebook_composer import NO_AUDIENCE
from facebook_site import FacebookSite, open_site      # noqa: F401 - steps/facebook.py and the tests open it here
from storage import read, write
import video_artifact

LINK_LEAD = "พิกัดสินค้า "
LINK_UNSEEN = "โพสต์ขึ้นแล้ว แต่ยังไม่เห็นลิงก์สินค้าในข้อความของโพสต์ เปิดโพสต์ตรวจอีกครั้ง"
LINK_SKIPPED = "ปลายทางของชุดนี้เปลี่ยนไปแล้ว จึงไม่ได้แปะลิงก์ในโพสต์เดิม"
POST_WAIT = 240          # seconds the service may take to show a just-sent post
COMMENT_WAIT = 60
CAPTION_MAX = 2200
NAMES = dict(fb="Facebook", yt="YouTube")


# ----- shared with youtube_publish.py --------------------------------------------------------------

def marker_for(task_id):
    """A short tag in the post text that finds this task's post again, and nothing else."""
    return "#ref" + hashlib.sha256(task_id.encode()).hexdigest()[:8]


def clip_path(root, task):
    """The task's own clip, checked (video_artifact.py): the same file for every destination."""
    return video_artifact.resolve(root, task)


def caption_of(task, step):
    """The destination's caption from the creative step: a string, or ``{"title", "text"}``."""
    value = ((task.get("creative") or {}).get("captions") or {}).get(step)
    if isinstance(value, dict):
        value = value.get("text") or value.get("description") or ""
    return value.strip() if isinstance(value, str) else ""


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
    where: str = ""                 # said next to the link: where it was put
    notes: list = field(default_factory=list)       # said next to the link
    warnings: list = field(default_factory=list)    # what a person should look at in the post itself
    sent: list = field(default_factory=list)
    earlier: bool = False           # an earlier try recorded that it sent this step
    refuse: object = lambda: ""     # () -> why it must not go out any more (Engine.refuse_send)

    @property
    def marker(self):
        return marker_for(self.task_id)

    def file(self, name):
        return self.folder / f"{self.dest}-{name}.json"

    def warn(self, text):
        """The post went out, but a person should look at this. Kept in its record for later tries."""
        if text not in self.warnings:
            self.warnings.append(text)
            self._add(warnings=self.warnings)

    def know(self, post_id):
        """Keep the id the service gave the moment it is known: a hint for finding the post again."""
        if post_id:
            self._add(hint=post_id)

    def pressing(self):
        """Said right before the publish button by a site whose intent is older than that (YouTube)."""
        self._add(pressed=True)

    def _add(self, **values):
        intent = _intent(self, "post")
        if intent and any(intent.get(key) != value for key, value in values.items()):
            write(self.file("post-intent"), {**intent, **values})


def _intent(job, kind):
    path = job.file(kind + "-intent")
    return read(path) if path.is_file() else None


def _mark_sent(job, kind):
    """Recorded once, atomically, right before the step that reaches the service."""
    def before_send():
        why = "" if job.sent else job.refuse()
        if why:
            raise ServiceError("technical", why, nothing_sent=True, withdrawn=True)
        if not job.sent:
            write(job.file(kind + "-intent"), dict(taskId=job.task_id, dest=job.dest, target=job.target["id"],
                                                   marker=job.marker, placement=job.placement,
                                                   warnings=job.warnings, at=time.time()))
            job.sent.append(kind)
    return before_send


def _take_back(job, kind):
    """The click is proven not to have happened, so the intent no longer stands in the way of a new try."""
    if kind not in job.sent:
        return
    try:
        job.file(kind + "-intent").replace(job.file(kind + "-intent.not-sent"))
    except OSError:             # still there, so it still counts as sent
        return
    job.sent.remove(kind)


def _wrap(job, exc, prefix=""):
    """Any failure as a ServiceError that says honestly whether something may have been sent."""
    kind = getattr(exc, "kind", "technical")
    text = str(exc)[:300] or type(exc).__name__
    nothing_sent = not (job.sent or job.earlier)
    return ServiceError(kind, prefix + text, nothing_sent=nothing_sent, account=getattr(exc, "account", None),
                        wait=getattr(exc, "wait", None),     # another program has the profile: not a failed try
                        offline=getattr(exc, "offline", False),
                        withdrawn=nothing_sent and getattr(exc, "withdrawn", False))


def _record(job, name, **values):
    write(job.file(name), dict(taskId=job.task_id, target=job.target["id"], at=time.time(), **values))


def _answer(job, state, post, link_state):
    result = dict(state=state, receipt=post["id"], url=post.get("url", ""),
                  post=dict(state="done", id=post["id"], url=post.get("url", "")),
                  link=dict(placement=job.placement, state=link_state))
    said = [LINK_SKIPPED] if link_state == "skipped" else [
        LINK_UNSEEN if link_state == "unconfirmed" else job.where, *job.notes]
    about_link = [n for n in said if n]
    if about_link:
        result["link"]["note"] = " · ".join(about_link)
    if job.warnings:
        result["warnings"] = list(job.warnings)
    if job.warnings or about_link:
        result["note"] = " · ".join(job.warnings + about_link)
    _record(job, "link", placement=job.placement, state=link_state, note=result["link"].get("note", ""))
    return result


def _caption_link(job, post):
    """The caption was typed with the link and read back there. What the post itself shows decides: a site that
    looked and did not see it leaves the link unconfirmed."""
    links = post.get("links")
    return "inCaption" if links is None or any(same_link(h, job.link) for h in links) else "unconfirmed"


def _sent_before(job):
    return bool(_intent(job, "comment" if job.leg.get("receipt") else "post"))


def _pressed(job):
    """An earlier try got as far as the publish button, so the post may still turn up. Facebook's intent is written
    right before that button. YouTube's is written before the file is handed over: there the button is noted in it."""
    intent = _intent(job, "post") or {}
    return bool(intent.get("pressed") or intent and job.dest == "fb")


def _recall(job):
    """What an earlier try found out about this post, so that a try that only looks still says it."""
    saved = job.file("post")
    known = (read(saved) if saved.is_file() else _intent(job, "post")) or {}
    job.warnings.extend(w for w in known.get("warnings") or [] if w not in job.warnings)


def publish(site, job):
    """Post one destination through ``site``. Returns the providers.py answer or raises ServiceError."""
    leg = job.leg
    job.earlier = _sent_before(job)
    _recall(job)
    try:
        site.sign_in(job.account)
        site.use_target(job.target, job.folder)
        if leg.get("receipt"):
            return _link_step(site, job, dict(id=leg["receipt"], url=leg.get("url", "")))
        post = None
        if leg.get("submitted") or leg.get("checkOnly") or job.earlier:
            post = site.find_post(job.target, job.marker, hint=_hint(job), wait=0)
        if leg.get("checkOnly") and (not post or post.get("public") is False):
            # Not public now. After the publish button it may still become so: YouTube shows a new Short as private first.
            return dict(state="absent", **(dict(pressed=True) if _pressed(job) else {}))
        post = _public(job, post or _send_post(site, job))
        _record(job, "post", id=post["id"], url=post.get("url", ""), marker=job.marker, warnings=job.warnings)
    except ServiceError as exc:
        raise _wrap(job, exc) from exc
    except Exception as exc:
        raise _wrap(job, ServiceError("technical", f"{NAMES[job.dest]} · {exc}")) from exc
    if job.placement == "comment":
        # The post is saved first; the link comes on the next try with the post id kept.
        return _answer(job, "comment", post, "pending")
    return _answer(job, "done", post, _caption_link(job, post))


_PRIVATE = dict(fb="โพสต์ขึ้น Facebook แล้ว แต่ยังไม่เป็นสาธารณะ เปิดโพสต์แล้วเปลี่ยนเป็นสาธารณะเอง ระบบจะไม่โพสต์ซ้ำ",
                yt="อัปโหลดคลิปขึ้น YouTube ไว้แล้วแต่ยังไม่เผยแพร่ เปิด YouTube Studio แล้วกดเผยแพร่เอง ระบบจะไม่อัปซ้ำ")


def _public(job, post):
    """A clip uploaded but left private/draft exists: it is never uploaded again."""
    if post.get("public") is False:
        raise ServiceError("technical", _PRIVATE[job.dest])
    if post.get("public") and NO_AUDIENCE in job.warnings:
        job.warnings.remove(NO_AUDIENCE)            # the post itself has answered it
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
    try:
        answer = site.upload(job.target, clip, job, _mark_sent(job, "post")) or {}
    except NotSent:
        _take_back(job, "post")
        raise
    if not job.sent:                    # a site that skipped the record may still have sent
        _mark_sent(job, "post")()
        raise ServiceError("technical", "ตัวอัปโหลดไม่ได้บันทึกเจตนาก่อนส่ง จะตรวจก่อนส่งใหม่")
    job.know(answer.get("id"))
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
        if job.leg.get("checkOnly"):        # the Row moved to another Page: look here, never send here
            return _answer(job, "done", post, "skipped")
        if not SHORT_LINK.fullmatch(job.link or ""):
            raise ServiceError("technical", "ลิงก์ Affiliate ไม่ถูกต้อง", nothing_sent=True)
        site.comment(post, LINK_LEAD + job.link, _mark_sent(job, "comment"))
        if not job.sent:
            _mark_sent(job, "comment")()
            raise ServiceError("technical", "ตัวแปะลิงก์ไม่ได้บันทึกเจตนาก่อนส่ง จะตรวจก่อนแปะใหม่")
        if not site.find_comment(post, job.link, wait=COMMENT_WAIT):
            raise ServiceError("technical", "แปะลิงก์แล้ว แต่ยังไม่เห็นคอมเมนต์ จะตรวจอีกครั้ง ไม่แปะซ้ำ")
    except ServiceError as exc:
        if isinstance(exc, NotSent):
            _take_back(job, "comment")
        _record(job, "link", placement="comment", state="failed", note=str(exc)[:300])
        raise _wrap(job, exc, prefix) from exc
    except Exception as exc:
        _record(job, "link", placement="comment", state="failed", note=str(exc)[:300])
        raise _wrap(job, ServiceError("technical", str(exc)), prefix) from exc
    return _answer(job, "done", post, "done")


def run(provider, task, state, step, build, open_site):
    """The queue step: check what is saved, then one browser session in the account's profile, held for this
    step alone and checked again first when the last check is old (account_checks.ready_profile)."""
    try:
        job = build(provider, task, state, step)
        job.refuse = lambda: provider.engine.refuse_send(task, step)
        reserved = account_checks.queue_keys(task, state, step)
        job.earlier = _sent_before(job)
    except (KeyError, TypeError, AttributeError) as exc:     # a task saved without what posting needs
        raise ServiceError("technical", "ข้อมูลงานไม่ครบ จึงไม่โพสต์", nothing_sent=True) from exc
    result = None
    try:
        with account_checks.ready_profile(provider, job.account["id"], "post", job.target["id"],
                                          reserved=reserved) as (account, profile):
            job.account = account
            with open_site(profile) as site:
                result = publish(site, job)
    except ServiceError as exc:
        raise _wrap(job, exc) from exc
    except Exception as exc:                # Chrome itself, before or after the work
        if result is None:
            raise _wrap(job, ServiceError("technical", "เปิด Chrome ไม่สำเร็จ · " + str(exc)[:200])) from exc
    return result


def build_job(provider, task, state, step):
    """Facebook: the Page chosen in the Row must still be one of this account's Pages."""
    dest = task["config"]["dest"][step]
    account = find_account(state, dest, "fb")
    page_id = str(dest.get("page") or "")
    if not page_id:
        raise hold("ยังไม่ได้เลือกเพจ Facebook ของชุดนี้", "target")
    page = next((p for p in account.get("pages") or [] if str(p.get("id")) == page_id), None)
    if not page:
        raise hold("ไม่พบเพจที่เลือกในบัญชีนี้ กดตรวจบัญชีเพื่อโหลดเพจใหม่ หรือเลือกเพจใหม่ในชุด", "target")
    caption, marker = caption_of(task, step), marker_for(task["id"])
    placement, link = dest.get("link", "comment"), task.get("affiliate") or ""
    text = caption + (f"\n\n{LINK_LEAD}{link}" if placement == "caption" else "") + "\n\n" + marker
    if len(text) > CAPTION_MAX:
        raise ServiceError("technical", "แคปชัน Facebook ยาวเกินไป", nothing_sent=True)
    return Job(dest=step, task_id=task["id"], account=account, target=dict(page), placement=placement,
               folder=provider.engine.root / "tasks" / task["id"], leg=task["legs"][step], link=link,
               caption=caption and text, clip=lambda: clip_path(provider.engine.root, task))
