"""Posting one Reel through https://www.facebook.com/reels/create, as the Page already switched to.

The order follows Triple Bot's ``facebook_cdp._compose`` (read only, never imported): attach, wait until
Facebook has the file, caption where the box is, Next, audience, AI label, last button. The proof that a
click never happened follows Thaimart Affiliate Auto 0.1.5. Every step raises before anything is sent;
from ``before_send`` on, only ``NotSent`` says that nothing left. Not yet run on a live account.
"""
import time

import facebook_dom as dom
from facebook_common import NotSent, never_clicked, typed_well, until
from facebook_network import CREATE, Tap

URL = "https://www.facebook.com/reels/create/"
SCREENS = 5                 # a Page has two; more only means the wizard never lets go
READY_LOOKS = 3             # "Next" alone says ready only when "Uploading" stays away this many looks
NO_AI_LABEL = "ติดป้าย AI ให้โพสต์ Facebook ไม่สำเร็จ เปิดโพสต์แล้วติดป้ายเอง"
NO_AUDIENCE = "ยังอ่านไม่ได้ว่าโพสต์ Facebook เป็นสาธารณะ เปิดโพสต์ดูอีกครั้ง"
_LABELS = dict(next=list(dom.NEXT), post=list(dom.POST))
_CLOSED = dict(open=False)


class Composer:
    def __init__(self, site, job):
        self.site, self.page, self.waits, self.job = site, site.page, site.waits, job
        self.declined = ""

    def post(self, clip, before_send):
        """-> {"id": hint} or {}. The post itself is proven later, by opening it."""
        self._attach(clip)
        self._wait_uploaded()
        self._walk_to_the_end()
        self._settings()
        return self._send(before_send)

    def screen(self):
        """What the composer shows; closed when the page is on its way somewhere else."""
        from playwright.sync_api import Error as PlaywrightError
        try:
            return self.page.evaluate(dom.SCREEN_JS, _LABELS)
        except PlaywrightError:
            return _CLOSED

    def _until(self, seconds, look):
        return until(self.page, seconds, look, self.waits.poll)

    # ----- the file -------------------------------------------------------------------------------

    def _attach(self, clip):
        started, state = time.monotonic(), ""

        def look():
            nonlocal state
            press = time.monotonic() - started > self.waits.step / 3
            state = self.page.evaluate(dom.MARK_INPUT_JS, press)
            return state == "ready"
        if not self._until(self.waits.step, look):
            raise RuntimeError("หน้าสร้าง Reel ไม่เปิด" if state == "no-composer" else "ไม่พบช่องใส่คลิปในหน้าสร้าง Reel")
        self.page.locator(f"[{dom.INPUT}]").set_input_files(str(clip))

    def _wait_uploaded(self):
        """Until Facebook says it has the file. "Replace video" says so; "Next" alone is only believed after
        "Uploading" has stayed away for a while, because it is drawn from the start."""
        quiet = 0

        def look():
            nonlocal quiet
            screen = self.screen()
            if screen.get("refused"):
                raise RuntimeError(f"Facebook ไม่รับคลิปนี้ · {screen['refused']}")
            if screen.get("uploading") or not screen["open"]:
                quiet = 0
                return False
            quiet = quiet + 1 if screen["next"] or screen["post"] else 0
            return screen["replaced"] or quiet >= READY_LOOKS
        if not self._until(self.waits.upload, look):
            raise RuntimeError("Facebook รับคลิปไม่เสร็จในเวลาที่รอ ตรวจอินเทอร์เน็ตแล้วลองใหม่")

    # ----- caption and settings -------------------------------------------------------------------

    def _walk_to_the_end(self):
        """The caption goes in on the screen that has its box: a Page's first one, or a later one."""
        typed = False
        for _ in range(SCREENS):
            screen = self._until(self.waits.step, self._drawn)
            if not screen:
                raise RuntimeError("หน้าสร้าง Reel ไม่มีปุ่มถัดไปหรือปุ่มโพสต์")
            if screen["box"] and not typed:
                self._type_caption()
                typed = True
            if screen["post"] or screen["postOff"]:
                break
            self._next(screen)
        else:
            raise RuntimeError("ไปไม่ถึงหน้าสุดท้ายของการสร้าง Reel")
        if not typed:
            raise RuntimeError("ไม่พบช่องใส่แคปชัน จึงยังไม่โพสต์")

    def _drawn(self):
        screen = self.screen()
        return screen if screen["open"] and (screen["next"] or screen["post"] or screen["postOff"]) else None

    def _next(self, before):
        self._decline()
        self.page.evaluate(dom.MARK_BUTTON_JS, dict(labels=list(dom.NEXT), last=True))
        self.page.locator(f"[{dom.PRESS}]").click(timeout=self.waits.click)
        if not self._until(self.waits.step, lambda: self.screen().get("text") != before["text"]):
            raise RuntimeError("กดถัดไปแล้ว แต่หน้าสร้าง Reel ไม่เปลี่ยน")

    def _type_caption(self):
        """Typed, then read back: a post without its marker could never be found again."""
        once = [self.job.marker] + ([self.job.link] if self.job.placement == "caption" else [])
        for _ in range(2):
            if not self.page.evaluate(dom.MARK_BOX_JS):
                break
            box = self.page.locator(f"[{dom.BOX}]")
            box.fill(self.job.caption, timeout=self.waits.click)
            self.page.wait_for_timeout(self.waits.poll)
            if typed_well(self.screen().get("caption") or "", self.job.caption, once):
                return
        raise RuntimeError("ใส่แคปชันแล้วอ่านกลับไม่ครบ จึงยังไม่โพสต์")

    def _settings(self):
        """Public must hold. The AI label is asked for too; when it will not go on, the post says so."""
        looks = dict(tries=self.waits.looks * 2, looks=self.waits.looks)
        audience = self.page.evaluate(dom.AUDIENCE_JS, looks)
        if not audience["ok"] and audience["seen"]:
            raise RuntimeError("ตั้ง Reel เป็นสาธารณะไม่ได้ จึงยังไม่โพสต์")
        if not audience["ok"]:
            self.job.warn(NO_AUDIENCE)
        label = self._until(self.waits.step / 3, lambda: (      # pressed again it would go off: only waited for
            (answer := self.page.evaluate(dom.AI_LABEL_JS, looks)).get("reason") != "no-switch" and answer))
        if not label or not label["ok"]:
            self.job.warn(NO_AI_LABEL)

    # ----- the last button ------------------------------------------------------------------------

    def _decline(self):
        from playwright.sync_api import Error as PlaywrightError
        try:
            self.declined = self.page.evaluate(dom.DECLINE_JS) or self.declined
        except PlaywrightError:             # the page is changing: nothing to answer on it
            pass

    def _last_button(self):
        """The one enabled Post button, pressed for practice first (nothing happens): it can really be hit."""
        def look():
            self._decline()
            found = self.page.evaluate(dom.MARK_BUTTON_JS, dict(labels=list(dom.POST), last=False))
            return found if found["marked"] or found["all"] > 1 else None
        found = self._until(self.waits.ready, look)
        if not found:
            raise RuntimeError("ปุ่มโพสต์ Reel ยังกดไม่ได้")
        if not found["marked"]:
            raise RuntimeError("พบปุ่มโพสต์ Reel มากกว่าหนึ่งปุ่ม จึงยังไม่โพสต์")
        button = self.page.locator(f"[{dom.PRESS}]")
        button.click(timeout=self.waits.click, trial=True)
        return button

    def _send(self, before_send):
        button = self._last_button()
        before = self.screen()
        self.site.require_target()
        with Tap(self.page, CREATE, [self.job.marker.lstrip("#")]) as tap:
            before_send()
            try:
                button.click(timeout=self.waits.click, no_wait_after=True)
            except Exception as exc:        # noqa: BLE001 - sent unless it is proven not to be
                if never_clicked(exc) and self._untouched(before, tap):
                    raise NotSent("ปุ่มโพสต์ถูกบังไว้ ยังไม่ได้ส่งโพสต์ จะลองใหม่") from exc
            self._stay(tap)
        return dict(id=tap.hint) if tap.hint else {}

    def _untouched(self, before, tap):
        """The same composer with the same text and its Post button, and nothing sent from the page."""
        self.page.wait_for_timeout(self.waits.poll)
        now = self.screen()
        same = all(now.get(key) == before.get(key) for key in ("open", "text", "caption", "post"))
        return bool(before["open"] and same and not tap.seen)

    def _stay(self, tap):
        """Leaving too early cuts the post off: stay until Facebook has answered or closed the composer, and
        nothing is on its way any more. A sales pop-up can hold the post back until it is answered."""
        closed = 0

        def look():
            nonlocal closed
            self._decline()
            closed = closed + 1 if not self.screen()["open"] else 0
            return (tap.hint or closed >= READY_LOOKS) and not tap.busy
        if not self._until(self.waits.create, look):
            self.site.keep_screen("post", "Facebook ยังไม่ตอบหลังกดโพสต์", tap)

