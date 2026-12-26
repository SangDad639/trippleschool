"""www.facebook.com in the account's own Chrome profile, acting as the chosen Page.

FacebookSite is what ``facebook_publish.publish`` drives: sign_in, use_target, find_post, upload, find_comment,
comment. The composer is in facebook_composer.py, comments in facebook_comments.py, the scripts that read the
page in facebook_dom.py and facebook_reel_dom.py. Reading a post back follows Triple Bot
(``facebook_verify.py``) and Thaimart Affiliate Auto 0.1.5 (``facebook_receipts.py``).

A post is only ours when its own page shows this task's marker and a video, and it belongs to the chosen Page:
it is listed on that Page's Reels tab, or its author link is an address of that Page. The tests run all of this
in a real Chrome against hand-written pages; it has not been run on a live account yet.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import re
import time
from urllib.parse import parse_qs, urlsplit

import facebook_reel_dom as dom
import facebook_switch
from errors import ServiceError
from facebook_account import _RESERVED_ROUTES, vanity_key
from facebook_comments import Comments
from facebook_common import SHORT_LINK, go, save_screen, until
from facebook_composer import Composer, URL as CREATE_URL
from facebook_dom import RELEASE_JS

HOME = "https://www.facebook.com/"
SIGNED_OUT = "Facebook หลุดจากระบบ กดเข้าสู่ระบบที่การ์ดบัญชี"
OTHER_PERSON = "บัญชี Facebook ในโปรไฟล์นี้เปลี่ยนไป กดเข้าสู่ระบบใหม่"
TWO_POSTS = "พบโพสต์ของงานนี้ในเพจมากกว่าหนึ่งโพสต์ เปิดเพจแล้วลบโพสต์ที่เกินออกก่อน ระบบจะไม่โพสต์เพิ่ม"
OTHER_PAGE = "พบคลิปของงานนี้ แต่ยังยืนยันไม่ได้ว่าอยู่ในเพจที่เลือก เปิดโพสต์ตรวจก่อน ระบบจะไม่โพสต์ซ้ำ"
RECENT = 6                  # newest reels on the Page opened when looking for a post
MORE_PRESSES = 6
_LOGIN = re.compile(r"/(?:login|checkpoint|two_step_verification)(?:[/?.]|$)")
_REEL = re.compile(r"/(?:reel|videos)/(?:[^/?#]+/)?(\d{6,})|/watch/?\?(?:.*&)?v=(\d{6,})")


@dataclass(frozen=True)
class Waits:
    """Milliseconds between looks at a page, seconds for a whole step. The tests shorten them."""
    settle: int = 2500          # ms after a page opens
    poll: int = 1000            # ms between two looks at the same page
    again: int = 15000          # ms between two rounds of looking for a new post
    click: int = 10000          # ms for one click
    step: float = 20            # s for a control to show or a screen to change
    looks: int = 10             # fifths of a second for a setting to show that it was taken
    upload: float = 900         # s for Facebook to take the file
    ready: float = 240          # s for the Post button to open
    create: float = 180         # s to stay after Post while it is still being sent
    landed: float = 20          # s for a sent comment to show


def profile_key(url):
    """Whose address this is: the numeric id, or the username the way facebook_account compares it. "" when it
    is not a profile's address."""
    try:
        parts = urlsplit(str(url or ""))
    except ValueError:
        return ""
    host = parts.hostname or ""
    if host != "facebook.com" and not host.endswith(".facebook.com"):
        return ""
    path = [p for p in parts.path.split("/") if p]
    if path[:1] == ["profile.php"]:
        return next(iter(parse_qs(parts.query).get("id", [])), "")
    if path[:1] and path[0] in ("people", "pages", "p") and len(path) > 1:
        return (re.search(r"(\d{6,})$", path[-1]) or [""])[0]
    slug = path[0] if path else ""
    if not slug or slug.lower().endswith(".php") or slug.lower() in _RESERVED_ROUTES:
        return ""
    return slug if slug.isdigit() else vanity_key(slug)


class FacebookSite:
    def __init__(self, page, waits=Waits()):
        self.page, self.waits = page, waits
        self.account, self.owner, self.target, self.folder = {}, "", {}, None
        self.addresses = set()          # every address known to be the chosen Page (profile_key)

    # ----- where the browser is, and who it acts as -------------------------------------------------

    def open(self, url):
        from playwright.sync_api import Error as PlaywrightError
        try:
            self.page.evaluate(RELEASE_JS)          # a composer with a clip in it would not let go
        except PlaywrightError:
            pass
        go(self.page, url)
        self.page.wait_for_timeout(self.waits.settle)
        self._guard()

    def _guard(self, page=None):
        if "/checkpoint" in self.page.url:
            raise ServiceError("captcha", "Facebook ขอให้ยืนยันตัวตน เปิดบัญชีแล้วยืนยันก่อน")
        if _LOGIN.search(self.page.url) or self.page.locator('input[type="password"]:visible').count():
            raise ServiceError("login", SIGNED_OUT)

    def _cookie(self, name):
        return next((c["value"] for c in self.page.context.cookies([HOME]) if c["name"] == name), "")

    def sign_in(self, account):
        self.open(HOME)
        owner = self._cookie("c_user")
        if not owner:
            raise ServiceError("login", SIGNED_OUT)
        if account.get("owner") and str(account["owner"]) != owner:
            raise ServiceError("login", OTHER_PERSON)
        self.account, self.owner = account, owner

    def _is_target(self):
        """Facebook keeps the person in ``c_user`` and the Page being acted as in ``i_user``."""
        if self._cookie("c_user") != self.owner:
            raise ServiceError("login", OTHER_PERSON)
        return self._cookie("i_user") == self.target["id"]

    def require_target(self):
        """Asked again right before sending: another program may have switched a shared profile meanwhile."""
        if not self._is_target():
            raise RuntimeError("ยังยืนยันตัวตนเป็นเพจที่เลือกไม่ได้ จึงยังไม่ส่ง")

    def use_target(self, page, folder=None):
        self.target, self.folder, url = page, folder, HOME + "profile.php?id=" + page["id"]
        self.addresses = {page["id"]}
        self.open(url)
        if self._is_target():
            return
        try:
            facebook_switch.switch_page(self.page, self.account.get("pages") or [page], page["id"],
                                        self._is_target, self._guard)
            self.open(url)          # the account menu may have landed on Home
            self.require_target()
        except Exception as exc:
            facebook_switch.save_diagnostic(self.page, folder, page["id"], self._cookie("i_user"), exc)
            if isinstance(exc, ServiceError):
                raise
            raise ServiceError("technical", f"สลับเป็นเพจ {page.get('name') or page['id']} ไม่สำเร็จ · "
                                            + str(exc)[:200], nothing_sent=True) from exc

    def is_owner(self, author):
        """``author`` ({"href", "name"} of a comment or post) is the chosen Page: by its address, or by its
        name when the address says nothing."""
        key = profile_key((author or {}).get("href"))
        if key and (key in self.addresses or key.isdigit()):
            return key in self.addresses
        name, wanted = (author or {}).get("name") or "", self.target.get("name") or ""
        return bool(wanted) and name.casefold() == wanted.casefold()

    def _author_is_target(self, facts):
        """Whether the reel's first profile link is an address of the chosen Page. None when it has none.
        By address only: two Pages may share a name."""
        key = next((k for o in facts["owners"] if (k := profile_key(o["href"]))), "")
        return key in self.addresses if key else None

    def require_owner(self, facts):
        if facts["missing"] or not facts["video"]:
            raise RuntimeError("เปิดโพสต์เดิมบน Facebook ไม่ได้")
        first = next((o for o in facts["owners"] if profile_key(o["href"])), None)
        if first and not self.is_owner(first):
            raise RuntimeError("โพสต์ที่เปิดไม่ใช่ของเพจที่เลือก จึงยังไม่แปะลิงก์")

    # ----- reading a post back ----------------------------------------------------------------------

    def _listed(self):
        """The newest reels on the Page's own Reels tab, and one more address of that Page."""
        self.open(f"{HOME}profile.php?id={self.target['id']}&sk=reels_tab")
        tab = {}

        def look():
            tab.update(self.page.evaluate(dom.TAB_JS))
            return tab["ids"] or tab["missing"]
        until(self.page, self.waits.step / 3, look, self.waits.poll)
        keys = {k for url in tab["addresses"] if (k := profile_key(url))}
        names = {k for k in keys if not k.isdigit()}
        if tab["missing"] or not keys or keys - names - {self.target["id"]} or len(names) > 1:
            return []                               # Facebook showed something else: nothing here proves an owner
        self.addresses |= names
        return tab["ids"]

    def _read(self, url):
        """One reel's page, with its whole caption."""
        self.open(url)
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        facts = {}

        def look():
            facts.update(self.page.evaluate(dom.REEL_JS))
            return facts["missing"] or facts["video"] and facts["text"]
        until(self.page, self.waits.step / 2, look, self.waits.poll)
        for _ in range(MORE_PRESSES):               # "See more": the marker stands at the very end
            if not self.page.evaluate(dom.MARK_MORE_JS):
                break
            try:
                self.page.locator(f"[{dom.MORE}]").click(timeout=self.waits.click)
            except PlaywrightTimeout:
                break
            self.page.wait_for_timeout(min(self.waits.poll, 500))
        facts = self.page.evaluate(dom.REEL_JS)
        match = _REEL.search(self.page.url)
        return dict(facts, id=match and (match[1] or match[2]) or "")

    def _look(self, marker, hint):
        """Open the hint and the Page's newest reels. -> the posts that are ours, and what was seen."""
        listed = self._listed()
        tries = [(i, f"{HOME}reel/{i}") for i in listed[:RECENT]]
        if hint and hint not in listed:             # a story id opens without /reel/, an id saved earlier with it
            tries = [(hint, HOME + hint), (hint, f"{HOME}reel/{hint}")] + tries
        found, scan = {}, []
        for wanted, url in tries:
            facts = self._read(url)
            reel_id = facts["id"] or (wanted if wanted in listed else "")
            match = bool(reel_id and not facts["missing"] and facts["video"] and marker in facts["text"])
            owned = reel_id in listed or bool(self._author_is_target(facts))
            scan.append(dict(asked=wanted, id=reel_id, missing=bool(facts["missing"]), video=facts["video"],
                             marker=match, owned=owned, audience=facts["audience"]))
            if match and owned:
                found[reel_id] = facts
        return found, scan

    def find_post(self, page, marker, hint=None, wait=0):
        """The Page's own public Reel with this marker, or None. Two of them are never chosen between."""
        deadline = time.monotonic() + wait
        while True:
            found, scan = self._look(marker, str(hint or ""))
            if len(found) > 1:
                self.keep_screen("find", TWO_POSTS, scan=scan)
                raise ServiceError("technical", TWO_POSTS)
            for reel_id, facts in found.items():
                links = facts["links"] + SHORT_LINK.findall(facts["text"])
                public = {"public": True, "private": False}.get(facts["audience"])
                return dict(id=reel_id, url=f"{HOME}reel/{reel_id}", links=links, public=public)
            if time.monotonic() >= deadline:
                self.keep_screen("find", "ไม่พบโพสต์ที่ยืนยันได้", scan=scan)
                if any(item["marker"] for item in scan):
                    raise ServiceError("technical", OTHER_PAGE)
                return None
            self.page.wait_for_timeout(self.waits.again)

    # ----- sending ----------------------------------------------------------------------------------

    def keep_screen(self, what, reason, tap=None, **facts):
        """fb-post-check / fb-find-check / fb-comment-check in the task's folder (facebook_common.save_screen)."""
        if tap:
            facts.update(requests=len(tap.seen), answers=tap.answers[:10], hint=tap.hint)
        try:
            facts["acting"] = self._cookie("i_user")
        except Exception:           # noqa: BLE001 - Chrome is gone: the real reason must still come out
            pass
        save_screen(self.page, self.folder, f"fb-{what}-check", reason, wanted=self.target.get("id", ""), **facts)

    @contextmanager
    def _kept(self, what):
        """A failure leaves a picture of the screen, unless it was stopped on purpose."""
        try:
            yield
        except Exception as exc:
            if not getattr(exc, "withdrawn", False):
                self.keep_screen(what, exc)
            raise

    def upload(self, page, clip, job, before_send):
        with self._kept("post"):
            self.open(CREATE_URL)
            self.require_target()
            return Composer(self, job).post(clip, before_send)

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
        with self._kept("comment"):
            Comments(self).send(post, text, link, before_send)


@contextmanager
def open_site(profile):
    """One tab in the account's Chrome profile."""
    import chrome_session
    with chrome_session.tab(profile) as page:
        yield FacebookSite(page)
