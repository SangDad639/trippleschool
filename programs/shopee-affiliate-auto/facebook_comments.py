"""The one link comment under a Reel, and the proof that it is there.

Ported from Triple Bot (read only, never imported): ``facebook_cdp.py`` and ``facebook_cdp_dom.py`` (measured
there: the box can be missing until "Comment" is pressed, the "Post comment" button is grey until there is
text, and a comment still being sent is not up yet). Not yet run on a live account by this program.
"""
import facebook_reel_dom as dom
from facebook_common import NotSent, link_in, typed_well, until
from facebook_network import COMMENT, Tap


class Comments:
    def __init__(self, site):
        self.site, self.page, self.waits = site, site.page, site.waits
        self.pressed = False        # "Comment" shows the box; pressed again it could hide it

    def _until(self, seconds, look):
        return until(self.page, seconds, look, self.waits.poll)

    def _ours(self, link):
        """The Page's own comment with this link: "up", "sending" while Facebook has not taken it, or ""."""
        found = [c for c in self.page.evaluate(dom.COMMENTS_JS)
                 if link_in(c["text"], c["links"], link) and self.site.is_owner(c["author"])]
        if any(not c["pending"] for c in found):
            return "up"
        return "sending" if found else ""

    def _open(self, post):
        """The kept post, with its comments shown. Never another reel: the id must still be in the address."""
        for url in (post.get("url") or f"https://www.facebook.com/reel/{post['id']}",
                    f"https://www.facebook.com/watch/?v={post['id']}"):
            self.site.open(url)
            self.pressed = False
            if str(post["id"]) not in self.page.url or not self._until(self.waits.step, self._has_video):
                continue
            if self._until(self.waits.step, self._box) or self.page.evaluate(dom.COMMENTS_JS):
                return True
        return False

    def _has_video(self):
        return self.page.evaluate(dom.REEL_JS)["video"]

    def _box(self):
        """True when the reel's own comment box is marked. A hidden one is shown with its "Comment", once."""
        state = self.page.evaluate(dom.MARK_COMMENT_BOX_JS)
        if state == "none" and not self.pressed and self.page.evaluate(dom.MARK_COMMENT_CONTROL_JS):
            self.pressed = True
            self.page.locator(f"[{dom.COMMENT_OPEN}]").click(timeout=self.waits.click)
        return state == "box"

    def find(self, post, link):
        """One look at the page. Only a comment Facebook has taken counts."""
        return self._open(post) and bool(self._until(self.waits.step / 3, lambda: self._ours(link) == "up"))

    def _type(self, text, link):
        box = self.page.locator(f"[{dom.COMMENT_BOX}]")
        box.fill(text, timeout=self.waits.click)
        self.page.wait_for_timeout(self.waits.poll)
        if not typed_well(box.inner_text(timeout=self.waits.click), text, [link]):
            raise RuntimeError("ใส่ลิงก์ในช่องคอมเมนต์แล้วอ่านกลับไม่ครบ จึงยังไม่ส่ง")
        return box

    def _send_button(self):
        """The enabled "Post comment" button, or None when this page has none and Enter sends."""
        state = self._until(self.waits.step / 3, lambda: (
            (s := self.page.evaluate(dom.MARK_COMMENT_SEND_JS)) != "disabled" and s))
        if not state:
            raise RuntimeError("ปุ่มส่งคอมเมนต์ยังกดไม่ได้")
        if state == "none":
            return None
        button = self.page.locator(f"[{dom.COMMENT_SEND}]")
        button.click(timeout=self.waits.click, trial=True)
        return button

    def send(self, post, text, link, before_send):
        """Send ``text`` once: by the button when there is one, else by Enter, never both."""
        if not self._open(post) or not self._until(self.waits.step, self._box):
            raise RuntimeError("ยังระบุช่องคอมเมนต์ของโพสต์ไม่ได้")
        self.site.require_owner(self.page.evaluate(dom.REEL_JS))
        box = self._type(text, link)
        button = self._send_button()
        self.site.require_target()
        with Tap(self.page, COMMENT, [link]) as tap:
            before_send()
            failed = None
            try:
                if button:
                    button.click(timeout=self.waits.click, no_wait_after=True)
                else:
                    box.press("Enter", timeout=self.waits.click, no_wait_after=True)
            except Exception as exc:        # noqa: BLE001 - judged below by what the page shows
                failed = exc
            if self._until(self.waits.landed, lambda: self._ours(link) == "up"):
                return
            if not tap.seen and self._still_there(text, link):
                raise NotSent("คอมเมนต์ยังไม่ออกจากช่องพิมพ์ จะลองแปะลิงก์ใหม่") from failed

    def _still_there(self, text, link):
        """The whole text is still in the box, so nothing was sent."""
        box = self.page.locator(f"[{dom.COMMENT_BOX}]")
        return box.count() == 1 and typed_well(box.inner_text(timeout=self.waits.click), text, [link])
