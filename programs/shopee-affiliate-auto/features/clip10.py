"""วิดีโอ 10 วิ (Meta AI พูดไทย) ของชุดใน Flow — ดูตัวอย่างและดาวน์โหลด MP4 เท่านั้น

งานเหล่านี้อยู่ใน <data>/clip10 ไม่เข้าคิวโพสต์ ตัวสตูดิโออยู่ใน meta_clip10/ (ต้นฉบับ programs/shared)
ส่ง Meta ด้วยหน้าเดียวกับคลิปของโปรแกรม (meta_render.ChromeMetaPage) ในโปรไฟล์ของบัญชี Meta ของชุดนั้น
"""
from contextlib import contextmanager
import json
import os
import threading

import account_checks
import capabilities
from errors import ServiceError
import media_tools
import meta_render
from meta_clip10 import UPLOAD_BODY_MAX, CenterHost, ClipError, ClipStudio, web
from steps import creative as creative_step
from steps import render as render_step

_MADE = threading.Lock()
NEEDS_WORKERS = {"write", "makeImage", "start"}
UPLOADS = {"image", "photo"}


class ShopeeHost(CenterHost):
    program = "shopee-affiliate-auto"
    errors = meta_render
    bundled_ffmpeg = media_tools.BUNDLED
    chrome = os.environ.get("STUDIO_CHROME")

    def __init__(self, engine):
        super().__init__(engine.root / "clip10")
        self.engine = engine

    def center(self):
        return self.engine.provider.center

    def _row(self, row_id):
        row = next((r for r in self.engine.snapshot()["rows"] if r["id"] == row_id), None)
        if not row:
            raise ClipError("ไม่พบชุดนี้ใน Flow")
        return row

    def selected_ids(self, row_id):
        return set(self._row(row_id).get("designs") or [])

    def row_info(self, row_id):
        row = self._row(row_id)
        dest = row.get("dest") or {}
        used = [(dest.get(key) or {}).get("link") or "comment" for key in ("fb", "yt") if (dest.get(key) or {}).get("on")]
        if (dest.get("ph") or {}).get("on"):
            used.append("basket")
        channels = list(dict.fromkeys(used))
        note = "ชุดนี้โพสต์หลายช่องทาง เลือกช่องทางของคลิปนี้" if len(channels) > 1 else \
            "" if channels else "ชุดนี้ยังไม่เปิดปลายทาง คลิปจะไม่ขึ้นแถบชวน"
        return {"name": row.get("name") or "ชุดใน Flow", "channels": channels, "note": note,
                "products": self._products(row_id)}

    def _products(self, row_id, most=5):
        """สินค้าจากงานล่าสุดของชุดนี้ (ชื่อจริงจาก Shopee) รูปคือรูปอ้างอิงที่งานนั้นโหลดไว้แล้ว"""
        found = {}
        for task in reversed(self.engine.snapshot()["tasks"]):
            product = task.get("product") or {}
            name = str(product.get("name") or "").strip()
            if task.get("row") != row_id or not name or name in found:
                continue
            photo = self.engine.root / "tasks" / task["id"] / "reference.jpg"
            found[name] = {"name": name, "brand": "", "category": "", "facts": "",
                           "photoFile": photo if photo.is_file() else None}
            if len(found) >= most:
                break
        return list(found.values())

    def _no_stand_in(self, *names) -> bool:
        """โหมดทดลอง (simulate.py) สัญญาว่าไม่ใช้เครือข่ายและเบราว์เซอร์ บริการที่ไม่มีตัวจำลองจึงห้ามเรียกของจริง"""
        provider = self.engine.provider
        return getattr(provider, "MODE", "") == "simulation" and not any(getattr(provider, n, None) for n in names)

    def ask_ai(self, request, folder):
        if self._no_stand_in("creative_ai", "cli_json"):
            raise ClipError("โหมดทดลองไม่เรียก AI จริง พิมพ์บทเองได้")
        try:
            return creative_step.ai_for(self.engine.provider)(request, folder)
        except ServiceError as exc:
            raise ClipError(str(exc)) from exc

    @contextmanager
    def meta_page(self, row_id):
        provider = self.engine.provider
        accounts = [a for a in self.engine.snapshot()["accounts"] if a["service"] == "ai"]
        chosen = self._row(row_id).get("ai")
        account = next((a for a in accounts if a["id"] == chosen), None) or \
            next((a for a in accounts if a.get("connected")), None)
        if not account:
            raise ClipError("ยังไม่ได้เชื่อมบัญชี Meta AI เชื่อมที่หน้าเชื่อมต่อบัญชีก่อน")
        if self._no_stand_in("meta_pages"):
            raise ClipError("โหมดทดลองไม่เปิด Meta AI จริง")
        try:
            pages = render_step.pages_for(provider)
            # ถือโปรไฟล์ของบัญชีไว้คนเดียว คิวโพสต์กับหน้านี้จึงไม่ขับ Chrome เดียวกันพร้อมกัน
            with account_checks.ready_profile(provider, account["id"], "make") as (_account, profile):
                with pages(profile)() as page:
                    yield page
        except ServiceError as exc:
            raise ClipError(str(exc)) from exc


def studio(server) -> ClipStudio:
    with _MADE:
        if getattr(server, "clip10", None) is None:
            server.clip10 = ClipStudio(ShopeeHost(server.engine))
        return server.clip10


def _run(server, payload):
    op = payload.get("op")
    if server.ui_only and op in NEEDS_WORKERS:
        raise ValueError("ขณะนี้เปิดเฉพาะหน้าตั้งค่า คิวงานยังไม่เริ่มทำงาน")
    return studio(server).dispatch(op, payload)


def refusal(caps, payload, state):
    """รุ่นที่ยังไม่เปิดเขียนบท/สร้างคลิป (capabilities.py) ก็ต้องไม่เปิดผ่านหน้าวิดีโอ 10 วิ"""
    key = {"write": "creative", "makeImage": "render", "start": "render"}.get(payload.get("op"))
    return capabilities.reason(caps, key) if key else ""


def action(server, payload):
    if payload.get("op") in UPLOADS:
        raise ValueError("ส่งไฟล์ภาพทาง /api/clip10/upload")
    return _run(server, payload)


def upload(handler):
    """POST /api/clip10/upload — ภาพตั้งต้นหรือรูปสินค้า (ใหญ่กว่าคำสั่งทั่วไป)"""
    size = int(handler.headers.get("Content-Length", "0"))
    if not 0 < size <= UPLOAD_BODY_MAX:
        handler.skip_body()
        raise ValueError("ไฟล์ภาพใหญ่เกิน 12 MB")
    payload = json.loads(handler.rfile.read(size))
    if not isinstance(payload, dict) or payload.get("op") not in UPLOADS:
        raise ValueError("คำสั่งไม่ถูกต้อง")
    handler.reply(_run(handler.server, payload))


def file_get(handler, query):
    found = studio(handler.server).file({key: values[0] for key, values in query.items()})
    if not found:
        return handler.reply({"error": "Not found"}, 404)
    web.send_file(handler, *found)


def _static(name):
    def get(handler, _query):
        web.send_bytes(handler, *web.static(name))
    return get


ACTIONS = {"clip10": action}
REFUSALS = {"clip10": refusal}
STREAMS = {"/api/clip10/upload": upload}
GETS = {"/api/clip10/file": file_get, "/meta_clip10/ui.js": _static("ui.js"), "/meta_clip10/ui.css": _static("ui.css")}
