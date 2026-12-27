"""Make the clip with the account's own Meta AI, one turn at a time, never asking twice blindly.

Ported from Triple-Bot cdp_meta_ai.py (the page selectors, the turn order and the waits) and
meta_run_on.py (10 s parts asked in the same chat). Triple-Bot's backend socket client
(meta_ai_backend.py, meta_ai_api.py, meta_ai_wire.py) is not ported: driving the signed-in page in
the account's own Chrome profile needs no token handling and reads the chat as the person sees it.

Every request is written to the ledger before it is sent (render_plan.record_intent). When the
program was closed before the answer was read, the old chat is opened and looked at first: our
message never arrived (send again), the clip is there (take it), Meta is still working (look later),
or it cannot be told (a person decides). A part is only asked for once the one before it is saved.

The page layer is any object with ``open(chat) look() send(text, files) chat() wait(kind, before,
timeout) download(src)`` (``ChromeMetaPage`` below; the tests use a fake one).
"""
from contextlib import contextmanager
import base64
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

import media_tools
import render_plan as plan_mod
import video_artifact

META_URL = "https://www.meta.ai/"
WAIT_IMAGE = 240
WAIT_VIDEO = 600
LOOK_AGAIN = 60          # a quick look at an old request after a restart
CHECK_LATER = 120        # seconds before the queue looks at a request still being made
_CHAT = re.compile(r"https://(?:www\.)?meta\.ai/prompt/[A-Za-z0-9_-]+")
_MEDIA_HOSTS = (".fbcdn.net", ".cdninstagram.com", "meta.ai")
_REF_HOSTS = (".susercontent.com", ".shopee.co.th")
_QUOTA = re.compile(r"limit|quota|ขีดจำกัด|ครบจำนวน|ลองใหม่(?:อีกครั้ง)?ภายหลัง|try again later", re.I)


class MetaNotSent(Exception):
    """Certain: the message never left the page."""


class MetaSignedOut(Exception):
    """meta.ai shows a sign-in page. Nothing was sent."""


class MetaRefused(Exception):
    """Meta answered the turn without a picture or clip."""


class MetaQuota(MetaRefused):
    """Meta answered that this account's quota is used up."""


class MetaPending(Exception):
    """No answer yet, or none that can be read. The request may still produce a clip."""


def _result(task, folder, receipt, note):
    tid = task["id"]
    video = video_artifact.build(tid, Path(folder) / plan_mod.CLIP, source="meta", info=receipt["probe"],
                                 url=f"/api/clip-file?task={tid}&kind=clip", parts=receipt["parts"],
                                 creativeHash=receipt["creativeHash"])
    video["seconds"] = receipt["seconds"]       # what the script asked for; the file runs a moment longer
    return dict(video=video, image=f"/api/clip-file?task={tid}&kind=image", note=note)


def _undone(ledger, plan):
    """The next turn still to be made, in order: the picture, then part 1, 2, 3."""
    for turn in plan["turns"]:
        if turn["kind"] == "image" and not ledger.get("image"):
            return turn
        if turn["kind"] == "video" and str(turn["index"]) not in ledger["parts"]:
            return turn
    return None


def _turn_of(plan, request):
    return next(t for t in plan["turns"] if t["kind"] == request["kind"] and t.get("index", 0) == request["index"])


def _label(turn):
    return "ภาพต้นแบบ" if turn["kind"] == "image" else f"คลิปช่วงที่ {turn['index']}"


class Run:
    """One render step: resolve what an earlier run left open, then ask for what is still missing."""

    def __init__(self, task, folder, page, plan, ledger, *, account=None):
        self.task, self.folder, self.page, self.plan, self.ledger = task, Path(folder), page, plan, ledger
        self.account = account
        self.sent = 0

    # -- looking at a request whose answer is unknown ----------------------------------------------
    def resolve(self):
        for request in plan_mod.open_requests(self.ledger):
            chat = request.get("chat") or self.ledger.get("chat")
            if not chat:
                plan_mod.mark(self.folder, self.ledger, request, looks=plan_mod.MAX_LOOKS,
                              note="โปรแกรมปิดระหว่างส่งคำขอแรก จึงไม่รู้ว่า Meta AI ได้รับหรือยัง")
                return self.stop("ไม่รู้ผลคำขอแรกที่ส่ง Meta AI ตรวจในแชท Meta AI ของบัญชีนี้ "
                                 "แล้วกดยืนยันที่หน้าทดลองสร้างคลิปก่อนสร้างใหม่")
            self._open(chat)
            look = self.page.look()
            if look["mine"] <= request["mineBefore"]:
                plan_mod.mark(self.folder, self.ledger, request, state="unsent",
                              note="ตรวจแล้ว ข้อความไม่ถึง Meta AI")
                continue
            plan_mod.mark(self.folder, self.ledger, request, state="sent")
            outcome = self.collect(request, _turn_of(self.plan, request), LOOK_AGAIN)
            if outcome:
                return outcome
        return None

    # -- asking ------------------------------------------------------------------------------------
    def ask(self, turn):
        if plan_mod.tries(self.ledger, turn["kind"], turn.get("index", 0)) >= plan_mod.MAX_TRIES:
            return self.stop(f"Meta AI ทำ{_label(turn)}ไม่ผ่าน {plan_mod.MAX_TRIES} ครั้ง "
                             "ดูเหตุผลที่หน้าทดลองสร้างคลิป แล้วแก้บทหรือลองใหม่")
        self._open(self.ledger.get("chat"))
        look = self.page.look()
        media = look["images" if turn["kind"] == "image" else "videos"]
        files = self._files(turn)
        request = plan_mod.record_intent(self.folder, self.ledger, turn, look["mine"], len(media))
        try:
            self.page.send(turn["text"], files)
        except MetaNotSent as exc:
            plan_mod.mark(self.folder, self.ledger, request, state="unsent", note=str(exc)[:200])
            raise
        except MetaSignedOut:
            plan_mod.mark(self.folder, self.ledger, request, state="unsent", note="Meta AI หลุดจากระบบ")
            raise
        self.sent += 1
        chat = self.page.chat()
        if chat and not self.ledger.get("chat"):
            self.ledger["chat"] = chat
        plan_mod.mark(self.folder, self.ledger, request, state="sent", chat=chat or self.ledger.get("chat"))
        return self.collect(request, turn, WAIT_IMAGE if turn["kind"] == "image" else WAIT_VIDEO)

    def collect(self, request, turn, timeout):
        """Read the answer of a sent request. None when it was saved (or refused) and the run may go on."""
        try:
            src = self.page.wait(turn["kind"], request["mediaBefore"], timeout)
            data = self.page.download(src)
        except MetaQuota as exc:
            plan_mod.mark(self.folder, self.ledger, request, state="quota", note=str(exc)[:200])
            raise
        except MetaRefused as exc:
            plan_mod.mark(self.folder, self.ledger, request, state="refused", note=str(exc)[:200] or "Meta AI ไม่ทำให้")
            return None
        except MetaPending:
            return self.later(request, turn)
        if turn["kind"] == "image":
            self._keep_image(request, data)
        else:       # a part that fails its checks is kept as evidence and asked again, up to MAX_TRIES
            plan_mod.accept_part(self.folder, self.ledger, request, data, turn["index"])
        return None

    def later(self, request, turn):
        looks = request.get("looks", 0) + 1
        plan_mod.mark(self.folder, self.ledger, request, looks=looks)
        if looks >= plan_mod.MAX_LOOKS:
            return self.stop(f"ยังอ่านผล{_label(turn)}ของคำขอเดิมไม่ได้ {looks} ครั้ง ตรวจในแชท Meta AI "
                             "แล้วกดยืนยันที่หน้าทดลองสร้างคลิปก่อนสร้างใหม่")
        return dict(wait=CHECK_LATER, note=f"Meta AI ยังทำ{_label(turn)}อยู่ จะตรวจคำขอเดิมอีกครั้ง ไม่ส่งคำขอใหม่")

    def _keep_image(self, request, data):
        kind = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "webp" if data[8:12] == b"WEBP" else "jpg"
        name = "start." + kind
        (self.folder / name).write_bytes(data)
        self.ledger["image"] = dict(file=name, hash=plan_mod.digest(data), request=request["id"])
        plan_mod.mark(self.folder, self.ledger, request, state="done", file=name, hash=plan_mod.digest(data))

    def _files(self, turn):
        if turn["kind"] == "image":
            return [str(self.folder / "reference.jpg")]
        if turn["index"] > 1:
            frame = last_frame(self.folder / self.ledger["parts"][str(turn["index"] - 1)]["file"],
                               self.folder / f"frame-{turn['index'] - 1}.jpg")
            return [str(frame)] if frame else []
        return []

    def _open(self, chat):
        if self.page.chat() != chat or chat is None and not getattr(self.page, "fresh", False):
            self.page.open(chat)

    def stop(self, note):
        return dict(stop=True, note=note)

    def go(self):
        outcome = self.resolve()
        if outcome:
            return outcome
        while True:
            turn = _undone(self.ledger, self.plan)
            if not turn:
                return None
            outcome = self.ask(turn)
            if outcome:
                return outcome


def render(task, folder, open_page, *, join=plan_mod.join_parts, fetch=None):
    """The queue's render step for one task. Returns the engine's answer dict."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    reference = folder / "reference.jpg"
    if not reference.is_file():
        (fetch or fetch_reference)((task.get("product") or {}).get("image"), reference)
    plan = plan_mod.compile_plan(task, reference)
    receipt = plan_mod.require_receipt(folder, plan["creativeHash"])
    if receipt and receipt.get("identity") == plan["identity"]:
        return _result(task, folder, receipt, "สร้างคลิปแล้ว")
    try:
        ledger = plan_mod.ledger_for(folder, plan)
    except plan_mod.LookFirst as exc:
        return dict(stop=True, note=str(exc))
    if _undone(ledger, plan) or plan_mod.open_requests(ledger):
        with open_page() as page:
            outcome = Run(task, folder, page, plan, ledger).go()
        if outcome:
            return outcome
    try:
        receipt = plan_mod.finish(folder, ledger, plan, join)
    except RuntimeError as exc:     # no ffmpeg, or it could not join: every part is kept, nothing is asked again
        return dict(stop=True, note=str(exc)[:300])
    return _result(task, folder, receipt, f"สร้างคลิป {receipt['seconds']} วินาทีแล้ว")


def abandon(folder, request_id):
    """A person looked in the Meta AI chat and decided: the unclear request is given up (kept as evidence)
    and the next run may send a new one."""
    ledger = plan_mod.load_ledger(folder)
    request = next((r for r in (ledger or {}).get("requests", []) if r["id"] == request_id), None)
    if not request or request["state"] not in ("intent", "sent"):
        raise ValueError("ไม่พบคำขอที่ยังไม่รู้ผล")
    plan_mod.mark(folder, ledger, request, state="abandoned", note="ผู้ใช้ยืนยันให้สร้างใหม่", abandonedAt=time.time())
    if not any(r["state"] == "done" for r in ledger["requests"]) and not request.get("chat"):
        ledger["chat"] = None
        plan_mod.save_ledger(folder, ledger)


# ----- small helpers ------------------------------------------------------------------------------

def last_frame(video, out):
    """The last frame of a part, attached to the next part so the person and product stay the same.
    None when the computer has no ffmpeg (the part is then asked for from the chat alone)."""
    tool = media_tools.ffmpeg()
    if not tool or not Path(video).is_file():
        return None
    try:
        done = media_tools.run(tool, "-y", "-v", "error", "-sseof", "-0.2", "-i", video, "-frames:v", "1", out, timeout=60)
    except RuntimeError:        # the picture only helps; the part can be asked for without it
        return None
    return Path(out) if not done.returncode and Path(out).is_file() else None


def _host_ok(url, hosts):
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h.lstrip(".") or host.endswith(h) for h in hosts)


def fetch_reference(url, out):
    """The product photo from Shopee's image server, the one the product card showed."""
    import httpx
    if not isinstance(url, str) or not _host_ok(url, _REF_HOSTS):
        raise ValueError("ไม่มีรูปสินค้าจาก Shopee ให้ใช้อ้างอิง")
    reply = httpx.get(url, timeout=30, follow_redirects=False)
    if reply.status_code != 200 or not reply.content or len(reply.content) > 15 * 1024 * 1024:
        raise RuntimeError("ดาวน์โหลดรูปสินค้าไม่สำเร็จ")
    Path(out).write_bytes(reply.content)


# ----- the real page: meta.ai in the account's own Chrome profile -----------------------------------

_COMPOSER = '[data-testid="composer-input"][contenteditable="true"]'
_SEND = '[data-testid="composer-send-button"]'
_MINE = '[aria-label="Your message"],[aria-label="ข้อความของคุณ"]'
_LOOK_JS = r"""(([composer, send, mine]) => {
  const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const images = [...document.querySelectorAll('img')]
    .filter(i => (i.naturalWidth || 0) >= 256 && (i.naturalHeight || 0) >= 256)
    .filter(i => /^gallery\//.test(i.alt || '') || !!i.closest('[aria-label="View media"],[aria-label="ดูสื่อ"]'))
    .filter(i => !/^(Open|เปิด) /.test((i.closest('[aria-label]') || {getAttribute: () => ''}).getAttribute('aria-label') || ''))
    .map(i => i.currentSrc || i.src);
  const videos = [...document.querySelectorAll('video')].filter(v => (v.currentSrc || v.src) && v.duration > 0)
    .map(v => v.currentSrc || v.src);
  const ts = [...document.querySelectorAll('[data-testid="thinking-status"]')];
  const t = ts.length ? ts[ts.length - 1] : null;
  const s = document.querySelector(send);
  const busy = !!(s && /stop/i.test(s.getAttribute('aria-label') || ''))
    || (!!t && !/^(show thinking|แสดงการคิด)/i.test((t.innerText || '').trim()));
  const replies = [...document.querySelectorAll('[data-testid="assistant-message"]')];
  const reply = replies.length ? (replies[replies.length - 1].innerText || '').trim().slice(0, 400) : '';
  const loginish = [...document.querySelectorAll('a,button,[role="button"]')].some(b => vis(b)
    && /^(log in|sign in|continue with (facebook|instagram)|เข้าสู่ระบบ)$/i.test((b.innerText || b.getAttribute('aria-label') || '').trim()));
  return { mine: document.querySelectorAll(mine).length, images, videos, busy, reply,
           composer: vis(document.querySelector(composer)), loginish, host: location.hostname,
           typed: (document.querySelector(composer) || {innerText: ''}).innerText.trim() };
})"""


class ChromeMetaPage:
    """meta.ai driven like a person would, in a background tab of the account's own Chrome."""

    def __init__(self, tab):
        self.tab = tab
        self.fresh = False

    def _look(self):
        return self.tab.evaluate(_LOOK_JS, [_COMPOSER, _SEND, _MINE])

    def open(self, chat=None):
        self.tab.goto(chat if chat and _CHAT.fullmatch(chat) else META_URL, wait_until="domcontentloaded",
                      timeout=60000)
        self.fresh = not chat
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            state = self._look()
            if state["host"].endswith(("facebook.com", "instagram.com")):
                raise MetaSignedOut("Meta AI ต้องเข้าสู่ระบบอีกครั้ง")
            if state["composer"]:
                time.sleep(2)        # an old chat draws its messages after the composer
                return
            time.sleep(1)
        if self._look()["loginish"]:
            raise MetaSignedOut("Meta AI ต้องเข้าสู่ระบบอีกครั้ง")
        raise MetaNotSent("เปิดหน้า Meta AI ไม่สำเร็จ")

    def chat(self):
        url = self.tab.url.split("?")[0]
        return url if _CHAT.fullmatch(url) else None

    def look(self):
        state = self._look()
        return dict(mine=state["mine"], images=state["images"], videos=state["videos"], busy=state["busy"])

    def send(self, text, files=()):
        if files:
            box = self.tab.locator('input[type="file"]').first
            if not box.count():
                raise MetaNotSent("ไม่พบช่องแนบรูปใน Meta AI")
            box.set_input_files([str(f) for f in files])
            time.sleep(3 + len(files))
        composer = self.tab.locator(_COMPOSER).first
        composer.click()
        self.tab.keyboard.insert_text(text)
        time.sleep(.5)
        if not self._look()["typed"]:
            raise MetaNotSent("พิมพ์ข้อความลง Meta AI ไม่สำเร็จ")
        button = self.tab.locator(_SEND).first
        if button.count() and button.is_enabled():
            button.click()
        else:
            self.tab.keyboard.press("Enter")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            time.sleep(.5)
            if not self._look()["typed"] and (self.chat() or not self.fresh):
                self.fresh = False
                return
        if self._look()["typed"]:
            raise MetaNotSent("Meta AI ไม่รับข้อความ (ข้อความยังค้างในช่องพิมพ์)")
        self.fresh = False

    def wait(self, kind, before, timeout):
        start, last, stable = time.monotonic(), None, 0
        key = "images" if kind == "image" else "videos"
        while time.monotonic() - start < timeout:
            time.sleep(3)
            state = self._look()
            fresh = state[key][before:]
            if fresh:
                stable = stable + 1 if fresh[0] == last else 0
                last = fresh[0]
                if stable >= 2 and not state["busy"]:
                    return last
                continue
            quiet = time.monotonic() - start > 45 and not state["busy"]
            if quiet and state["reply"] and _QUOTA.search(state["reply"]):
                raise MetaQuota("Meta AI แจ้งว่าใช้ครบโควตาแล้ว · " + state["reply"][:150])
            if quiet and time.monotonic() - start > 135:
                raise MetaRefused("Meta AI ตอบโดยไม่ทำ" + ("ภาพ" if kind == "image" else "คลิป")
                                  + (" · " + state["reply"][:150] if state["reply"] else ""))
        raise MetaPending("ยังไม่ได้ผลจาก Meta AI")

    def download(self, src):
        if _host_ok(src, _MEDIA_HOSTS):
            import httpx
            reply = httpx.get(src, timeout=180, follow_redirects=True)
            if reply.status_code == 200 and reply.content:
                return reply.content
        out = self.tab.evaluate("""async src => { const r = await fetch(src, {credentials: 'include'});
          if (!r.ok) return null; const b = await r.blob();
          return await new Promise(res => { const f = new FileReader(); f.onload = () => res(f.result); f.readAsDataURL(b); }); }""",
                                src)
        if not out or "," not in out:
            raise MetaPending("ดาวน์โหลดผลจาก Meta AI ไม่สำเร็จ จะลองใหม่โดยไม่ส่งคำขอใหม่")
        return base64.b64decode(out.split(",", 1)[1])


def chrome_pages(profile):
    """``open_page`` for render(): one tab in the account's Chrome profile, also when another program has
    that profile open (chrome_session.py)."""
    @contextmanager
    def open_page():
        import chrome_session
        with chrome_session.tab(profile) as tab:
            yield ChromeMetaPage(tab)
    return open_page


def describe(folder):
    """A small JSON-safe view of the evidence for the clip page."""
    info = plan_mod.summary(folder)
    return json.loads(json.dumps(info, ensure_ascii=False, default=str))
