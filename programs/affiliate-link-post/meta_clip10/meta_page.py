"""หน้า meta.ai ในโปรไฟล์ Chrome ของบัญชี — ย้ายจาก programs/shopee-affiliate-auto/meta_render.py

Shopee Affiliate Auto ใช้คลาสของตัวเอง (meta_render.ChromeMetaPage) ส่วน Thaimart และ Ads ใช้ไฟล์นี้
ทั้งสองแบบมีสัญญาเดียวกัน: open(chat) chat() look() send(text, files) wait(kind, before, timeout)
download(src) และโยน MetaNotSent / MetaSignedOut / MetaRefused / MetaQuota / MetaPending
"""
from __future__ import annotations

import base64
import re
import time
import urllib.request
from urllib.parse import urlsplit

META_URL = "https://www.meta.ai/"
_CHAT = re.compile(r"https://(?:www\.)?meta\.ai/prompt/[A-Za-z0-9_-]+")
_MEDIA_HOSTS = (".fbcdn.net", ".cdninstagram.com", "meta.ai")
_QUOTA = re.compile(r"limit|quota|ขีดจำกัด|ครบจำนวน|ลองใหม่(?:อีกครั้ง)?ภายหลัง|try again later", re.I)
MAX_MEDIA = 200 * 1024 * 1024


class MetaNotSent(Exception):
    """แน่ใจว่าข้อความไม่ได้ออกจากหน้าเว็บ"""


class MetaSignedOut(Exception):
    """meta.ai ขึ้นหน้าเข้าสู่ระบบ ยังไม่ได้ส่งอะไร"""


class MetaRefused(Exception):
    """Meta ตอบโดยไม่มีภาพหรือคลิป"""


class MetaQuota(MetaRefused):
    """โควตาของบัญชีหมด"""


class MetaPending(Exception):
    """ยังไม่มีคำตอบ หรือยังอ่านไม่ได้ — คำขอเดิมอาจยังได้ผล"""


_COMPOSER = '[data-testid="composer-input"][contenteditable="true"]'
_SEND = '[data-testid="composer-send-button"]'
_MINE = '[aria-label="Your message"],[aria-label="ข้อความของคุณ"]'
_REPLY = '[data-testid="assistant-message"],[aria-label="Meta AI response"],[aria-label="คำตอบของ Meta AI"]'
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
  const busy = !!(s && /stop|หยุด/i.test(s.getAttribute('aria-label') || ''))
    || (!!t && !/^(show thinking|แสดงการคิด)/i.test((t.innerText || '').trim()));
  const replies = [...document.querySelectorAll('[data-testid="assistant-message"],[aria-label="Meta AI response"],[aria-label="คำตอบของ Meta AI"]')];
  const reply = replies.length ? (replies[replies.length - 1].innerText || '').trim().slice(0, 400) : '';
  const loginish = [...document.querySelectorAll('a,button,[role="button"]')].some(b => vis(b)
    && /^(log in|sign in|continue with (facebook|instagram)|เข้าสู่ระบบ)$/i.test((b.innerText || b.getAttribute('aria-label') || '').trim()));
  return { mine: document.querySelectorAll(mine).length, images, videos, busy, reply,
           composer: vis(document.querySelector(composer)), loginish, host: location.hostname,
           typed: (document.querySelector(composer) || {innerText: ''}).innerText.trim() };
})"""


def media_host_ok(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h.lstrip(".") or (h.startswith(".") and host.endswith(h))
                                           or host.endswith("." + h.lstrip(".")) for h in _MEDIA_HOSTS)


class ChromeMetaPage:
    """ใช้ meta.ai เหมือนคนใช้ ในแท็บของโปรไฟล์ Chrome ของบัญชีนั้น"""

    def __init__(self, tab):
        self.tab = tab
        self.fresh = False
        self.sent_prompt = ""
        self.sent_history = []

    @staticmethod
    def _read_after_navigation(operation):
        from playwright.sync_api import Error as BrowserError

        # React can replace the document after DOMContentLoaded or just after Send.
        # Retrying a read is safe. A click or keystroke must never use this helper.
        for attempt in range(4):
            try:
                return operation()
            except BrowserError as exc:
                navigation = ("Execution context was destroyed" in str(exc)
                              or "Cannot find context with specified id" in str(exc))
                if not navigation or attempt == 3:
                    raise
                time.sleep(0.25 * (attempt + 1))

    def _look(self):
        return self._read_after_navigation(lambda: self.tab.evaluate(_LOOK_JS, [_COMPOSER, _SEND, _MINE]))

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
                time.sleep(2)        # แชทเก่าวาดข้อความหลังช่องพิมพ์
                return
            time.sleep(1)
        if self._look()["loginish"]:
            raise MetaSignedOut("Meta AI ต้องเข้าสู่ระบบอีกครั้ง")
        raise MetaNotSent("เปิดหน้า Meta AI ไม่สำเร็จ")

    def chat(self):
        url = self.tab.url.split("?")[0]
        return url if _CHAT.fullmatch(url) else None

    def history_chats(self):
        links = self.tab.locator('a[href]')
        hrefs = self._read_after_navigation(lambda: links.evaluate_all("(nodes) => nodes.map(link => link.href)"))
        return list(dict.fromkeys(url.split("?", 1)[0] for url in hrefs
                                  if _CHAT.fullmatch(url.split("?", 1)[0])))[:20]

    def _matching_prompt(self, prompt):
        message = self.tab.locator(_MINE).last
        if not message.count():
            return False
        expand = message.get_by_role("button", name=re.compile(r"^(Expand message|ขยายข้อความ)$", re.I))
        if expand.count() and expand.is_visible():
            expand.click(timeout=3000)
        return message.evaluate(r"""(message, prompt) => {
          // Chrome can expose the spoken line as a separate block with its quote marks removed.
          const normalize = text => (text || '').normalize('NFKC').replace(/[\s\u200b-\u200d\u2060\ufeff«»]/gu, '');
          const expected = normalize(prompt);
          return [message, ...message.querySelectorAll('div,p,[dir=auto]')]
            .some(node => normalize(node.innerText) === expected);
        }""", prompt, timeout=3000)

    def recover_chat(self, prompt, before=()):
        """Find the exact sent text in recent Meta chats. Reading history never sends a new turn."""
        if self.chat() and self._matching_prompt(prompt):
            return self.chat()
        from playwright.sync_api import Error as BrowserError
        original = self.chat()
        matches = []
        candidates = [url for url in self.history_chats() if url != original and url not in before][:6]
        self.recovery_candidates = len(candidates)
        for url in candidates:
            try:
                self.tab.goto(url, wait_until="domcontentloaded", timeout=12_000)
                self.tab.locator(_MINE).last.wait_for(timeout=3500)
                if self.chat() == url and self._matching_prompt(prompt):
                    matches.append(url)
            except BrowserError:
                # A loading/error page cannot establish that this is the submitted turn.
                continue
            if len(matches) > 1:
                break
        if candidates:
            self.open(matches[0] if len(matches) == 1 else original)
        return matches[0] if len(matches) == 1 and self.chat() == matches[0] else None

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
        self.sent_prompt = text
        self.sent_history = self.history_chats() if self.fresh else []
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
            raise MetaPending("ยังยืนยันไม่ได้ว่า Meta AI รับข้อความแล้ว")
        self.fresh = False

    def wait(self, kind, before, timeout):
        start, last, stable = time.monotonic(), None, 0
        checked_history = set()
        opened_video = False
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
            elapsed = time.monotonic() - start
            if kind == "video" and not opened_video and self.chat():
                result = self.tab.locator(_REPLY).last.get_by_role(
                    "button", name=re.compile(r"^(View video|ดูวิดีโอ|ดูคลิป)$", re.I)).last
                if result.count() and result.is_visible():
                    from playwright.sync_api import Error as BrowserError
                    try:
                        result.click(timeout=3000)
                        opened_video = True
                        continue
                    except BrowserError:
                        pass  # The player may still be mounting; keep checking rather than resubmit.
            if elapsed > 12 and self.sent_prompt and not self.chat():
                new_chats = set(self.history_chats()) - set(self.sent_history)
                if new_chats - checked_history:
                    checked_history.update(new_chats)
                    try:
                        if self.recover_chat(self.sent_prompt, self.sent_history):
                            # The next poll reads the original conversation, not the composer home.
                            continue
                    except MetaNotSent as exc:
                        raise MetaPending("ยังเปิดแชทเดิมของ Meta AI ไม่สำเร็จ") from exc
            quiet = elapsed > 45 and not state["busy"] and bool(self.chat())
            if quiet and state["reply"] and _QUOTA.search(state["reply"]):
                raise MetaQuota("Meta AI แจ้งว่าใช้ครบโควตาแล้ว · " + state["reply"][:150])
            if quiet and elapsed > 135 and state["reply"]:
                raise MetaRefused("Meta AI ตอบโดยไม่ทำ" + ("ภาพ" if kind == "image" else "คลิป")
                                  + " · " + state["reply"][:150])
        raise MetaPending("ยังไม่ได้ผลจาก Meta AI")

    def download(self, src):
        if media_host_ok(src):
            try:
                with urllib.request.urlopen(src, timeout=180) as reply:
                    data = reply.read(MAX_MEDIA)
                if data:
                    return data
            except OSError:
                pass        # ลิงก์ที่ต้องใช้คุกกี้: อ่านผ่านหน้าเว็บแทน
        out = self.tab.evaluate("""async src => { const r = await fetch(src, {credentials: 'include'});
          if (!r.ok) return null; const b = await r.blob();
          return await new Promise(res => { const f = new FileReader(); f.onload = () => res(f.result); f.readAsDataURL(b); }); }""",
                                src)
        if not out or "," not in out:
            raise MetaPending("ดาวน์โหลดผลจาก Meta AI ไม่สำเร็จ จะลองใหม่โดยไม่ส่งคำขอใหม่")
        return base64.b64decode(out.split(",", 1)[1])
