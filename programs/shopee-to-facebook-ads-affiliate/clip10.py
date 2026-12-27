"""วิดีโอ 10 วิ (Meta AI พูดไทย) ของโปรเจกต์ใน Ads — ดูตัวอย่างและดาวน์โหลด MP4 เท่านั้น

งานเหล่านี้อยู่ใน <data>/clip10 ไม่เข้าคิวสร้างโพสต์หรือยิงแอด (ไม่เพิ่ม "video" ใน formats ของงาน)
ตัวสตูดิโออยู่ใน meta_clip10/ (ต้นฉบับ programs/shared)
"""
from contextlib import contextmanager
from pathlib import Path
import tempfile
import threading
from urllib.parse import parse_qs, urlsplit
import uuid

import browser
import core
import media
import studio as ads
import template_center
from meta_clip10 import CenterHost, ClipError, ClipStudio, meta_page, web

STATIC = {"/meta_clip10/ui.js": "ui.js", "/meta_clip10/ui.css": "ui.css"}
FILE_ROUTE = "/clip10/file"
ROOT = core.ROOT / "clip10"
PRODUCT_LIMIT = 30
_MADE = threading.Lock()
_STUDIO = None


class ShopeePhoto:
    """รูปสินค้าจาก Shopee โหลดเมื่อผู้ใช้เลือกสินค้านั้น (กติกาเดียวกับภาพอ้างอิงของงานโฆษณา)"""

    def __init__(self, product):
        self.product = product

    def read_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            media.reference(self.product, Path(temp))
            return (Path(temp) / "reference.jpg").read_bytes()


_BLANK = ("about:blank", "chrome://newtab/", "chrome://new-tab-page/")


def _close_if_unused(context):
    """ปิด Chrome ที่เราเปิด เฉพาะเมื่อไม่มีหน้าอื่นค้าง — งานโฆษณาอาจใช้โปรไฟล์เดียวกันอยู่"""
    try:
        if any(page.url not in _BLANK for other in context.browser.contexts for page in other.pages):
            return
        context.browser.new_browser_cdp_session().send("Browser.close")
    except browser.PlaywrightError:
        pass        # หน้าต่างถูกปิดไปแล้ว


@contextmanager
def meta_tab():
    """แท็บใหม่ใน Chrome โปรไฟล์ Meta AI ของโปรแกรม ปิดเมื่อใช้เสร็จ (USER_PREFERENCES)
    เก็บไว้เมื่อผู้ใช้ต้องดูต่อ: ล็อกอินหลุด หรือ Meta ยังทำอยู่"""
    started = browser.remote("meta") is None
    endpoint = browser.managed("meta")
    with browser.sync_playwright() as pw:
        context = pw.chromium.connect_over_cdp(endpoint).contexts[0]
        page = context.new_page()
        keep = False
        try:
            yield page
        except (meta_page.MetaSignedOut, meta_page.MetaPending):
            keep = True
            raise
        finally:
            if not keep:
                page.close()
                if started:
                    _close_if_unused(context)


class AdsHost(CenterHost):
    program = template_center.PROGRAM
    chrome = browser.CHROME

    def __init__(self, root):
        super().__init__(root)
        self.preferred = {}     # project id -> สินค้าและเทมเพลตที่หน้าจอเลือกอยู่ (ยังไม่บันทึกลงงาน)

    def center(self):
        return template_center.center()

    def prefer(self, row_id, keys, designs):
        self.preferred[row_id] = {"keys": [str(k) for k in keys or []][:PRODUCT_LIMIT],
                                  "designs": [str(d) for d in designs or []][:20]}

    def selected_ids(self, row_id):
        return {d.removeprefix("hub_") for d in self.preferred.get(row_id, {}).get("designs", [])}

    def row_info(self, row_id):
        folder = core.project(row_id)
        try:
            job = core.read(folder / "job.json")
        except (OSError, ValueError):
            raise ClipError("ไม่พบโปรเจกต์นี้") from None
        pool = core.read(folder / "candidates.json") if (folder / "candidates.json").exists() else []
        wanted = self.preferred.get(row_id, {}).get("keys") or job.get("keys") or []
        by_key = {p.get("key"): p for p in pool}
        chosen = [by_key[k] for k in wanted if k in by_key] or pool
        return {"name": str(job.get("keyword") or "โปรเจกต์"), "channels": ["ads"], "note": "",
                "products": [{"name": p["name"], "brand": "", "category": "", "facts": "",
                              "photoFile": ShopeePhoto(p) if p.get("image") else None}
                             for p in chosen[:PRODUCT_LIMIT] if p.get("name")]}

    def ask_ai(self, request, folder):
        try:    # ชื่อคำขอไม่ซ้ำ: ads.agent คืนคำตอบเดิมถ้าชื่อเดิมมี reply อยู่แล้ว
            return ads.agent(folder, {"mode": "codex"}, "clip10-" + uuid.uuid4().hex[:8], request)
        except Exception as exc:
            raise ClipError(f"{exc} · พิมพ์บทเองได้") from exc

    @contextmanager
    def meta_page(self, row_id):
        if not (browser.PROFILES / "persist-meta_ai-studio" / "Default").exists():
            raise ClipError("เข้าสู่ระบบ Meta AI ในเมนูเชื่อมบัญชีก่อน")
        # ตัวสร้างภาพของงานโฆษณาใช้โปรไฟล์เดียวกันและปิด Chrome ที่ค้างอยู่ จึงต้องถือกุญแจเดียวกัน
        if not ads.RENDER.acquire(timeout=5):
            raise ClipError("Meta AI กำลังสร้างภาพให้งานโฆษณาอยู่ รอให้จบแล้วกดสร้างอีกครั้ง")
        try:
            with meta_tab() as tab:
                yield meta_page.ChromeMetaPage(tab)
        finally:
            ads.RENDER.release()


def studio() -> ClipStudio:
    global _STUDIO
    with _MADE:
        if _STUDIO is None:
            _STUDIO = ClipStudio(AdsHost(ROOT))
        return _STUDIO


def dispatch(payload):
    """POST /action {"op": "clip10", "clip": <คำสั่ง>, ...} — start.py ตรวจ Host/Origin แล้ว"""
    worker = studio()
    row_id = payload.get("rowId")
    if isinstance(row_id, str):
        worker.host.prefer(row_id, payload.get("keys"), payload.get("designs"))
    body = {k: v for k, v in payload.items() if k not in ("op", "clip", "keys", "designs")}
    return worker.dispatch(payload.get("clip"), body)


def summary():
    """สำหรับหน้าเลือกรูปแบบ: มีเทมเพลตรองรับกี่รายการ และโปรเจกต์ใดมีคลิปอยู่แล้ว"""
    try:
        templates = len(studio().host.templates(""))
    except Exception:       # คลังกลางมีปัญหาต้องไม่ทำให้หน้าหลักพัง
        templates = 0
    jobs = set()
    for path in ROOT.glob("*/job.json"):
        try:
            jobs.add(core.read(path).get("rowId"))
        except (OSError, ValueError):
            continue
    return {"templates": templates, "jobs": sorted(j for j in jobs if isinstance(j, str))}


def get(handler, path):
    """GET ของหน้าจอและไฟล์งาน"""
    if path in STATIC:
        return web.send_bytes(handler, *web.static(STATIC[path]))
    query = parse_qs(urlsplit(handler.path).query)
    found = studio().file({key: values[0] for key, values in query.items()})
    if not found:
        return handler.send({}, code=404)
    return web.send_file(handler, *found)
