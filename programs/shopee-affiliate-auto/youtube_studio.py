"""YouTube Studio's upload window: what it shows, and one Short taken through it.

Ported from Triple Bot (read only, never imported): ``youtube_wizard.py`` and ``youtube_publish.py``, measured
there on a real channel in November 2026:
  * the steps differ per channel, so Next is pressed while reading the step it is on, never a fixed number of times;
  * "Publish" opens long before the file is up, and leaving then loses the video, so the upload is waited out;
  * "We're still checking your content" is neither a success nor a failure: it is answered with "Publish anyway";
  * the video's address shows in the window a few seconds in. The page's own address never carries it.
Not measured anywhere: the altered-content (AI) answer, the Thai words of the refusals and the phone check.
Nothing here has been run on a live channel by this program yet.
"""
import re
import shutil
import time

from errors import ServiceError
from facebook_common import NotSent, Wire, typed_well, until

NO_AI_ANSWER = "ยังตอบ YouTube ไม่ได้ว่าคลิปนี้ทำด้วย AI เปิด YouTube Studio แล้วเลือกเอง"
CHECKS = "YouTube แจ้งเตือนเรื่องลิขสิทธิ์หรือการตรวจคลิป ดูใน YouTube Studio"
FULL = "YouTube แจ้งว่าอัปโหลดครบจำนวนของวันนี้แล้ว จะลองใหม่ให้เอง"
VERIFY = "YouTube ขอให้ยืนยันตัวตนหรือเบอร์โทรก่อนอัปโหลด เปิด YouTube Studio ของช่องนี้แล้วยืนยัน"
NOT_READY = "ช่อง YouTube นี้ยังอัปโหลดไม่ได้ เปิด YouTube Studio ตรวจสถานะช่องก่อน"
FULL_WAIT = 3600            # the limit is a day long; the task's own time limit decides when to give up
CLICKS = 12                 # Next presses at most, not steps: a lost one costs one
VIDEO_ID = re.compile(r"(?:/shorts/|youtu\.be/|[?&]v=|/video/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])")
_FULL = re.compile(r"upload limit|ขีดจำกัดการอัปโหลด|จำกัดการอัปโหลดรายวัน|โควตาการอัปโหลด", re.I)
_VERIFY = re.compile(r"verify (?:your|it.s|that|you)|phone number|ยืนยันตัวตน|ยืนยันหมายเลข|ยืนยันเบอร์|หมายเลขโทรศัพท์", re.I)
_NOT_READY = re.compile(r"create (?:a |your )?channel|suspended|terminated|don.t have permission|สร้างช่อง|ถูกระงับ|ไม่มีสิทธิ์", re.I)

STATE_JS = r"""() => {
  const vis = e => { if (!e) return false; const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const words = e => e ? (e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim() : '';
  const button = s => { const e = document.querySelector(s); return e ? {text: words(e),
    ready: vis(e) && !e.hasAttribute('hidden') && !e.disabled && e.getAttribute('aria-disabled') !== 'true'} : null; };
  const badges = [...document.querySelectorAll('[id^="step-badge-"]')];
  const progress = document.querySelector('ytcp-video-upload-progress');
  const window_ = document.querySelector('ytcp-uploads-dialog');
  const link = [...document.querySelectorAll('ytcp-uploads-dialog a[href]')].map(a => a.href)
    .find(h => /\/shorts\/|youtu\.be\/|watch\?v=/.test(h)) || '';
  const over = [...document.querySelectorAll('[role=alertdialog],[role=dialog],ytcp-dialog,ytcp-confirmation-dialog')]
    .filter(e => vis(e) && e !== window_ && !(window_ && (window_.contains(e) || e.contains(window_))));
  return {
    steps: badges.map(b => ({title: words(b).slice(0, 80), state: b.getAttribute('state') || ''})),
    step: badges.findIndex(b => b.getAttribute('aria-selected') === 'true'),
    visibility: [...document.querySelectorAll('#privacy-radios *[name]')].some(vis),
    next: button('#next-button'), done: button('#done-button'),
    error: words([...document.querySelectorAll('.error-area')].find(e => words(e))).slice(0, 300),
    over: over.map(words).join(' · ').slice(0, 600), uploading: !!progress && progress.hasAttribute('uploading'),
    progress: words(progress).slice(0, 160), link, picker: !!document.querySelector('input[type=file]'),
    texts: [...document.querySelectorAll('[id="textbox"]')].slice(0, 2).map(e => e.innerText || '')};
}"""
_EMPTY = dict(steps=[], step=-1, visibility=False, next=None, done=None, error="", over="", uploading=False, progress="",
              link="", picker=False, texts=[])

# A plain click(): a made-up mouse press before it makes Studio's own buttons ignore it (measured).
CLICK_JS = """selector => { const e = document.querySelector(selector); if (!e) return false; e.click(); return true; }"""
CHOOSE_JS = """selector => {
  const e = document.querySelector(selector);
  const on = () => e.getAttribute('aria-checked') === 'true' || e.hasAttribute('checked') || e.hasAttribute('active');
  if (!e) return false;
  if (!on()) e.click();
  return on();
}"""
# Not measured: the names come from public descriptions of Studio, so the words around the choice are tried too.
AI_ANSWER_JS = r"""() => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const words = e => (e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const all = [...document.querySelectorAll('ytcp-uploads-dialog tp-yt-paper-radio-button, ytcp-uploads-dialog [role=radio]')];
  const about = e => { for (let n = e.parentElement, k = 0; n && k < 6; n = n.parentElement, k++)
    if (/altered|synthetic|ดัดแปลง|สังเคราะห์/.test(words(n))) return true; return false; };
  const yes = all.find(e => e.getAttribute('name') === 'VIDEO_HAS_ALTERED_CONTENT_YES')
    || all.find(e => /^(yes|ใช่)/.test(words(e)) && about(e));
  if (!yes || !vis(yes)) {
    const more = document.querySelector('ytcp-uploads-dialog #toggle-button');
    if (more && vis(more) && !more.dataset.saaPressed) { more.dataset.saaPressed = '1'; more.click(); }
    return false;
  }
  if (yes.getAttribute('aria-checked') !== 'true') yes.click();
  return yes.getAttribute('aria-checked') === 'true';
}"""
# After Publish: says yes to "Publish anyway" / "Got it", never to "Go back". -> true once Studio has taken it.
TAKEN_JS = r"""() => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const YES = ['got it', 'anyway', 'continue', 'confirm', 'เข้าใจแล้ว', 'รับทราบ', 'ตกลง', 'ดำเนินการต่อ', 'เผยแพร่ต่อ'];
  const NO = ['go back', 'back', 'cancel', 'keep', 'ยกเลิก', 'กลับ', 'แก้ไข', 'edit', 'review', 'ตรวจ'];
  const asks = 'ytcp-confirmation-dialog,ytcp-checks-warning-dialog,tp-yt-paper-dialog,ytcp-dialog,[role=alertdialog]';
  for (const d of document.querySelectorAll(asks)) for (const b of d.querySelectorAll('ytcp-button,tp-yt-paper-button')) {
    const said = (b.innerText || b.textContent || '').trim().toLowerCase();
    if (!said || !vis(b) || b.disabled || b.getAttribute('aria-disabled') === 'true' || b.id === 'done-button') continue;
    if (!NO.some(w => said.includes(w)) && YES.some(w => said.includes(w))) { b.click(); return false; }
  }
  if (document.querySelector('ytcp-uploads-still-processing-dialog,ytcp-video-share-dialog,ytcp-uploads-success-dialog,#share-url'))
    return true;
  const done = document.querySelector('#done-button');
  return !done || !vis(done);
}"""


def refusal(state):
    """What Studio refuses the upload for, as an error of the right kind; None when it does not."""
    said = f"{state['error']} · {state['over']}"
    if _FULL.search(said):
        return NotSent(FULL, wait=FULL_WAIT)
    if _VERIFY.search(said):
        return NotSent(VERIFY, kind="captcha")
    if _NOT_READY.search(said):
        return NotSent(NOT_READY, kind="target")
    return None


def _uploads(request):
    return request.method == "POST" and "upload" in request.url


class Wizard:
    """One Short through the upload window. The intent is written before the file is handed over, because
    YouTube keeps a draft from then on."""

    def __init__(self, site, job):
        self.site, self.page, self.waits, self.job = site, site.page, site.waits, job
        self.video_id = ""

    def publish(self, clip, before_send):
        if not self.job.title:
            raise RuntimeError("ยังไม่มีชื่อคลิป YouTube")
        self._wait_for_window()
        named = self._named(clip)
        try:
            self._hand_over(named, before_send)
            self._details()
            self._walk_to_visibility()
            if not self._until(self.waits.step, lambda: self.page.evaluate(CHOOSE_JS, '#privacy-radios *[name="PUBLIC"]')):
                raise RuntimeError("เลือกสาธารณะใน YouTube ไม่ติด จึงยังไม่เผยแพร่")
            self._wait_uploaded()
        finally:
            if named != clip:
                self._drop(named)
        self._press_publish()
        return dict(id=self.video_id) if self.video_id else {}

    def _until(self, seconds, look):
        return until(self.page, seconds, look, self.waits.poll)

    def state(self):
        from playwright.sync_api import Error as PlaywrightError
        try:
            state = self.page.evaluate(STATE_JS)
        except PlaywrightError:             # read while the page was being drawn: it says nothing
            return dict(_EMPTY)
        found = VIDEO_ID.search(state["link"])
        if found and found[1] != self.video_id:
            self.video_id = found[1]
            self.job.know(self.video_id)
        return state

    def _check(self, state, handed=True):
        """Raise what Studio says is wrong. Once it has given the clip an address, a copy is kept there: with the
        details already open that address may still be on its way, so it is waited for first. Then only the daily
        limit still proves that nothing was kept; anything else leaves the intent, and the clip is looked for."""
        problem = refusal(state)
        opened = handed and state["texts"]
        if problem and opened:
            self._until(self.waits.step, lambda: self.state() and self.video_id)
        if problem and not (handed and self.video_id):
            raise ServiceError(problem.kind, str(problem)) if opened and not problem.wait else problem
        if state["error"]:
            raise RuntimeError(f"YouTube แจ้งว่า {state['error']}")
        return state

    # ----- the file -------------------------------------------------------------------------------

    def _wait_for_window(self):
        if not self._until(self.waits.window, lambda: self._check(self.state(), handed=False)["picker"]):
            raise RuntimeError("หน้าต่างอัปโหลดของ YouTube Studio ไม่เปิด")

    def _named(self, clip):
        """The clip under this task's own name: Studio calls a draft after its file, so one that was cut off
        before its description was typed can still be found again (youtube_site.find_post)."""
        named = self.job.folder / (self.job.marker.lstrip("#") + clip.suffix)
        named.unlink(missing_ok=True)
        try:
            named.hardlink_to(clip)
        except OSError:
            shutil.copyfile(clip, named)
        return named

    @staticmethod
    def _drop(named):
        try:
            named.unlink(missing_ok=True)
        except OSError:             # Chrome still reads it; the next try replaces it
            pass

    def _hand_over(self, clip, before_send):
        self.site.require_studio_channel(sending=True)
        with Wire(self.page, _uploads) as wire:
            before_send()
            try:
                self.page.locator("input[type=file]").first.set_input_files(str(clip))
            except Exception as exc:
                if not wire.seen and self._picker_only():
                    raise NotSent("ส่งไฟล์ให้ YouTube Studio ไม่ได้ จะลองใหม่") from exc
                raise
            if not self._until(self.waits.window, lambda: len(self._check(self.state())["texts"]) > 1):
                raise RuntimeError("YouTube Studio ไม่เปิดหน้ารายละเอียดคลิป")

    def _picker_only(self):
        state = self.state()
        return state["picker"] and not state["texts"] and not state["link"]

    # ----- the steps ------------------------------------------------------------------------------

    def _details(self):
        self._type(0, self.job.title, [])
        links = [self.job.link] if self.job.placement == "caption" else []
        self._type(1, self.job.caption, [self.job.marker] + links)
        if not self._until(self.waits.step, lambda: self.page.evaluate(
                CHOOSE_JS, "tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']")):
            raise RuntimeError("ตอบ YouTube ว่าไม่ได้ทำเพื่อเด็กไม่ติด จึงยังไม่เผยแพร่")
        if not self._until(self.waits.step / 2, lambda: self.page.evaluate(AI_ANSWER_JS)):
            self.job.warn(NO_AI_ANSWER)

    def _type(self, index, text, parts):
        """Typed, then read back: a Short without its marker could never be found again."""
        box = self.page.locator('[id="textbox"]').nth(index)
        for _ in range(2):
            box.click(timeout=self.waits.click)
            self.page.keyboard.press("Control+A")
            self.page.keyboard.insert_text(text)
            self.page.wait_for_timeout(self.waits.poll)
            shown = (self.state()["texts"] + ["", ""])[index]
            if typed_well(shown, text, parts):
                return
        raise RuntimeError("ใส่ชื่อหรือคำอธิบายใน YouTube แล้วอ่านกลับไม่ครบ จึงยังไม่เผยแพร่")

    def _walk_to_visibility(self):
        for _ in range(CLICKS):
            state = self._check(self.state())
            if state["visibility"]:
                if any(s["state"] == "error" for s in state["steps"]):
                    self.job.warn(CHECKS)           # Studio lets it through and says so itself; not our verdict
                return
            if not self._until(self.waits.next, lambda: (self._check(self.state())["next"] or {}).get("ready")):
                break
            self.page.evaluate(CLICK_JS, "#next-button")
            self._until(self.waits.step, lambda: self._moved(state["step"]))
        state = self._check(self.state())
        at = state["steps"][state["step"]]["title"] if 0 <= state["step"] < len(state["steps"]) else ""
        raise RuntimeError("ไปไม่ถึงขั้นเลือกสาธารณะใน YouTube" + (f" ค้างที่ {at}" if at else ""))

    def _moved(self, was):
        state = self._check(self.state())
        return state["step"] != was or state["visibility"]

    def _wait_uploaded(self):
        """A slow line is not a failure: it is waited for as long as the progress moves."""
        started = moved = time.monotonic()
        last = None
        while True:
            state, now = self._check(self.state()), time.monotonic()
            if not state["uploading"]:
                return
            if state["progress"] != last:
                last, moved = state["progress"], now
            if now - moved > self.waits.stall or now - started > self.waits.upload:
                raise RuntimeError("อัปโหลดขึ้น YouTube ค้างอยู่ ตรวจอินเทอร์เน็ตแล้วลองใหม่")
            self.page.wait_for_timeout(self.waits.poll)

    def _press_publish(self):
        if not self._until(self.waits.ready, lambda: (self._check(self.state())["done"] or {}).get("ready")):
            raise RuntimeError("ปุ่มเผยแพร่ของ YouTube ยังกดไม่ได้")
        self._until(self.waits.step / 2, lambda: self.state() and self.video_id)
        self.site.require_studio_channel(sending=True)
        why = self.job.refuse()
        if why:                 # minutes passed while uploading: it stays a draft in Studio, never public
            raise ServiceError("technical", why + " · คลิปค้างเป็นฉบับร่างใน YouTube Studio ลบเองได้")
        self.job.pressing()
        self.page.evaluate(CLICK_JS, "#done-button")
        if not self._until(self.waits.taken, lambda: self.page.evaluate(TAKEN_JS)):
            self.site.keep_screen("post", "YouTube ยังไม่ยืนยันหลังกดเผยแพร่", video=self.video_id)
