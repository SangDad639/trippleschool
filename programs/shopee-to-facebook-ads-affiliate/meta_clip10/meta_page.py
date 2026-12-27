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
                time.sleep(2)        # แชทเก่าวาดข้อความหลังช่องพิมพ์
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
