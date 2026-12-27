"""The one link comment under a Short on www.youtube.com, and the proof that it is there.

Ported from Triple Bot (read only, never imported): ``youtube_comment_cdp.py``. Its selectors are public ones and
were never confirmed on a live page there either, so every step here says what it did not find.
"""
from errors import ServiceError
from facebook_common import NotSent, Wire, link_in, typed_well, until

SIGNED_OUT = "YouTube หลุดจากระบบ กดเข้าสู่ระบบที่การ์ดบัญชี"
BOX = "ytd-comments ytd-commentbox #contenteditable-root"

# -> 'signin' | 'off' (comments are closed) | 'box' | 'closed' (press to open it) | 'waiting'
OPEN_JS = r"""box => {
  const vis = e => { if (!e) return false; const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const wall = "ytd-masthead #buttons a[href*='ServiceLogin'],ytd-masthead ytd-button-renderer a[href*='accounts.google.com']," +
    "tp-yt-paper-dialog a[href*='ServiceLogin']";
  if (location.host === 'accounts.google.com' || [...document.querySelectorAll(wall)].some(vis)) return 'signin';
  const comments = document.querySelector('ytd-comments');
  if (!comments) { window.scrollBy(0, 700); return 'waiting'; }
  comments.scrollIntoView({block: 'start'});
  if (vis(document.querySelector(box))) return 'box';
  if (/comments are turned off|ปิดความคิดเห็น|ปิดการแสดงความคิดเห็น/i.test(comments.innerText || '')) return 'off';
  const closed = [...comments.querySelectorAll('#placeholder-area,#simplebox-placeholder')].find(vis);
  if (closed) { closed.click(); return 'closed'; }
  window.scrollBy(0, 300);
  return 'waiting';
}"""
LIST_JS = """() => [...document.querySelectorAll('ytd-comment-thread-renderer')].slice(0, 60).map(c => {
  const badge = c.querySelector('ytd-author-comment-badge-renderer,#author-comment-badge');
  const text = c.querySelector('#content-text'), who = c.querySelector('#author-text');
  return {author: who && who.href || '', creator: !!badge && badge.getClientRects().length > 0,
          text: (text && text.innerText || '').slice(0, 1200),
          links: [...c.querySelectorAll('#content-text a[href]')].map(a => a.href).slice(0, 20)};
})"""
# ``arg`` true: press it. The label is not asked for: the button is found inside the comment box itself.
SEND_JS = """press => {
  const s = document.querySelector('ytd-comments ytd-commentbox #submit-button');
  if (!s) return 'missing';
  const b = s.tagName === 'BUTTON' ? s : s.querySelector('button') || s;
  if ([s, b].some(e => e.disabled || e.hasAttribute('disabled') || e.getAttribute('aria-disabled') === 'true')) return 'disabled';
  if (press) b.click();
  return 'ready';
}"""


def _sends(request):
    return request.method == "POST" and "/comment/create_comment" in request.url


class Comments:
    def __init__(self, site):
        self.site, self.page, self.waits = site, site.page, site.waits

    def _until(self, seconds, look):
        return until(self.page, seconds, look, self.waits.poll)

    def _ours(self, link):
        """The channel's own comment with this link: by its creator badge, handle or channel id."""
        return any(link_in(c["text"], c["links"], link) and (c["creator"] or self.site.is_channel(c["author"]))
                   for c in self.page.evaluate(LIST_JS))

    def _box(self):
        state = self.page.evaluate(OPEN_JS, BOX)
        if state == "signin":
            raise ServiceError("login", SIGNED_OUT)
        if state == "off":
            raise RuntimeError("วิดีโอนี้ปิดคอมเมนต์ไว้ เปิดคอมเมนต์ใน YouTube Studio ก่อน")
        return state == "box"

    def find(self, post, link):
        self.site.open_watch(post)

        def look():
            self.page.evaluate(OPEN_JS, BOX)        # scrolls there: YouTube loads comments only when in view
            return self._ours(link)
        return bool(self._until(self.waits.step / 2, look))

    def send(self, post, text, link, before_send):
        """Type, read back, press the button once. Only text still in the box with nothing sent is no comment."""
        self.site.open_watch(post)
        if not self._until(self.waits.step, self._box):
            raise RuntimeError("ไม่พบช่องคอมเมนต์ใต้วิดีโอ YouTube")
        box = self.page.locator(BOX).first
        box.fill(text, timeout=self.waits.click)
        self.page.wait_for_timeout(self.waits.poll)
        if not typed_well(box.inner_text(timeout=self.waits.click), text, [link]):
            raise RuntimeError("ใส่ลิงก์ในช่องคอมเมนต์แล้วอ่านกลับไม่ครบ จึงยังไม่ส่ง")
        if not self._until(self.waits.step, lambda: self.page.evaluate(SEND_JS, False) == "ready"):
            raise RuntimeError("ปุ่มส่งคอมเมนต์ของ YouTube ยังกดไม่ได้")
        self.site.require_channel()
        with Wire(self.page, _sends) as wire:
            before_send()
            self.page.evaluate(SEND_JS, True)
            if self._until(self.waits.landed, lambda: self._ours(link)):
                return
            if not wire.seen and self._still_there(box, text, link):
                raise NotSent("คอมเมนต์ยังไม่ออกจากช่องพิมพ์ จะลองแปะลิงก์ใหม่")

    def _still_there(self, box, text, link):
        return box.count() == 1 and typed_well(box.inner_text(timeout=self.waits.click), text, [link])
