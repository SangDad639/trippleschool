"""สตูดิโอ "วิดีโอ 10 วิ": คำสั่งจากหน้าจอ สถานะงาน และไฟล์ของงาน (ไม่โพสต์ ไม่ลงโฆษณา)

สัญญากับโปรแกรม: dispatch(op, payload) -> dict (ข้อผิดพลาดของผู้ใช้เป็น ClipError ซึ่งเป็น ValueError)
และ file(query) -> (path, mime, ชื่อดาวน์โหลด | None) หรือ None
"""
from __future__ import annotations

import base64
import binascii
import logging
import threading
import time
import uuid

from . import media, overlay, prompts, rules
from .pipeline import NeedsConfirm, Pipeline, clip_key, clip_prompt_for, final_key, graphics_key, image_suffix, open_request
from .store import ClipError, Store, digest

log = logging.getLogger("meta_clip10")

RUNNING = ("writing", "imaging", "clip", "overlay", "check")
IMAGE_MAX = 12 * 1024 * 1024
UPLOAD_BODY_MAX = 17 * 1024 * 1024          # base64 ของภาพ 12 MB
PRODUCT_LIMITS = {"name": 200, "brand": 80, "category": 80, "facts": 1500, "labelText": 600, "verifiedBadge": 12}
GRAPHIC_KEYS = ("headline", "subline", "ribbon", "cta", "size")
PORTRAIT_MIN = 1.2          # สูง/กว้าง ต่ำกว่านี้ (จัตุรัส/แนวนอน) ไม่ให้สร้าง
IMAGE_MIME = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}


class ClipStudio:
    def __init__(self, host):
        self.host = host
        self.store = Store(host.root)
        self.meta_lock = threading.Lock()         # บัญชี Meta ทำทีละคำขอ
        self.pipeline = Pipeline(host, self.store, self.meta_lock)
        self.lock = threading.RLock()
        self.busy: dict[str, str] = {}
        self.workers: dict[str, threading.Thread] = {}

    # ------------------------------------------------------------------ คำสั่ง
    def dispatch(self, op: str, payload: dict) -> dict:
        handlers = {"options": self.options, "create": self.create, "job": self.job, "edit": self.edit,
                    "write": self.write, "image": self.set_image, "photo": self.set_photo,
                    "makeImage": self.make_image, "start": self.start, "confirm": self.confirm,
                    "remove": self.remove}
        handler = handlers.get(op) if isinstance(op, str) else None
        if not handler or not isinstance(payload, dict):
            raise ClipError("คำสั่งไม่ถูกต้อง")
        return handler(payload)

    def options(self, payload: dict) -> dict:
        row_id = str(payload.get("rowId") or "")
        row = self.host.row_info(row_id)
        channels = [c for c in row.get("channels") or [] if c in rules.CHANNELS]
        tools = self.host.tools()
        return {
            "row": {"name": row.get("name", ""), "note": row.get("note", ""),
                    "channels": [{"key": c, "name": rules.CHANNEL_NAMES[c]} for c in channels] or
                                [{"key": "none", "name": rules.CHANNEL_NAMES["none"]}],
                    "defaultChannel": channels[0] if len(channels) == 1 else "none"},
            "templates": self.host.templates(row_id),
            "products": [{"index": i, **{k: str(p.get(k) or "") for k in ("name", "brand", "category", "facts")},
                          "hasPhoto": bool(p.get("photoFile"))} for i, p in enumerate(row.get("products") or [])],
            "rules": {"seconds": rules.SECONDS, "finishBy": rules.FINISH_BY, "min": rules.TARGET_MIN,
                      "max": rules.TARGET_MAX, "acceptMin": rules.ACCEPT_MIN, "acceptMax": rules.ACCEPT_MAX},
            "tools": bool(tools.ffmpeg and tools.ffprobe),
            "jobs": [self._brief(j) for j in self.store.jobs(row_id)],
        }

    def create(self, payload: dict) -> dict:
        row_id = str(payload.get("rowId") or "")
        row = self.host.row_info(row_id)
        channels = [c for c in row.get("channels") or [] if c in rules.CHANNELS]
        wanted = payload.get("channel")
        channel = wanted if wanted in channels or wanted == "none" else (channels[0] if len(channels) == 1 else "none")
        template = self.host.pin(str(payload.get("templateId") or ""))     # ตรึง revision ไว้กับงานตั้งแต่ตอนนี้
        product = self._product(payload.get("product"))
        voice = payload.get("voice") if payload.get("voice") in prompts.SPEAKERS else "female"
        subline = " ".join(x for x in (product["brand"], product["category"]) if x)[:rules.LIMITS["subline"]]
        job = {"id": uuid.uuid4().hex, "program": self.host.program, "rowId": row_id, "createdAt": time.time(),
               "state": "draft", "error": None, "errorCode": None,
               "template": {k: template.get(k) for k in ("templateId", "revision", "releaseId", "checksum", "name", "guide")},
               "product": product, "channel": channel, "voice": voice, "script": "",
               "graphics": {"headline": "", "subline": subline, "ribbon": "", "cta": rules.cta_for(channel),
                            "badge": self._badge(product), "size": "normal"},
               "ledger": []}
        self.store.save(job)
        index = payload.get("productIndex")
        products = row.get("products") or []
        if type(index) is int and 0 <= index < len(products) and products[index].get("photoFile"):
            try:
                self._keep_picture(job, "photo", products[index]["photoFile"].read_bytes(), "row")
            except Exception:       # รูปจากแถวเป็นตัวช่วยเท่านั้น (อ่านไฟล์หรือโหลดจากเว็บไม่ได้ = ให้ผู้ใช้อัปโหลดเอง)
                log.warning("clip10: ใช้รูปสินค้าจากแถวไม่ได้", exc_info=True)
        return self.view(self.store.load(job["id"]))

    def job(self, payload: dict) -> dict:
        return self.view(self.store.load(payload.get("jobId")))

    def edit(self, payload: dict) -> dict:
        job = self._idle(payload)
        if "script" in payload:
            job["script"] = rules.clean_line(str(payload["script"]))[:600]
        if payload.get("voice") in prompts.SPEAKERS:
            job["voice"] = payload["voice"]
        if payload.get("channel") in rules.CHANNELS and payload["channel"] != job["channel"]:
            row = self.host.row_info(job["rowId"])
            if payload["channel"] != "none" and payload["channel"] not in (row.get("channels") or []):
                raise ClipError("แถวงานนี้ไม่ได้ใช้ช่องทางนั้น")
            job["channel"] = payload["channel"]
            job["graphics"]["cta"] = rules.cta_for(job["channel"])
        if isinstance(payload.get("product"), dict):
            job["product"] = self._product({**job["product"], **payload["product"]})
            job["graphics"]["badge"] = self._badge(job["product"])
        graphics = payload.get("graphics")
        if isinstance(graphics, dict):
            for key in GRAPHIC_KEYS:
                if key in graphics:
                    job["graphics"][key] = str(graphics[key] or "").strip()[:60]
            if job["graphics"].get("size") != "compact":
                job["graphics"]["size"] = "normal"
        job["error"] = job["errorCode"] = None
        if job["state"] not in ("done", "pending", "confirm"):
            job["state"] = "draft"
        self.store.save(job)
        return self.view(job)

    def set_image(self, payload: dict) -> dict:
        job = self._idle(payload)
        self._keep_picture(job, "image", self._decode(payload.get("data")), "upload")
        return self.view(job)

    def set_photo(self, payload: dict) -> dict:
        job = self._idle(payload)
        self._keep_picture(job, "photo", self._decode(payload.get("data")), "upload")
        return self.view(job)

    def write(self, payload: dict) -> dict:
        job = self._idle(payload)
        self._spawn(job["id"], "writing", self._write)
        return self.job(payload)

    def make_image(self, payload: dict) -> dict:
        job = self.store.load(payload.get("jobId"))
        if open_request(job):
            return self._check(job, payload)
        if not job.get("photo"):
            raise ClipError("อัปโหลดรูปสินค้าจริงก่อน แล้วจึงให้ Meta สร้างภาพตั้งต้น")
        self._spawn(job["id"], "imaging", self.pipeline.start_image)     # กดซ้ำระหว่างทำ = ไม่เกิดคำขอใหม่
        return self.job(payload)

    def start(self, payload: dict) -> dict:
        job = self.store.load(payload.get("jobId"))
        with self.lock:
            if job["id"] in self.busy:           # กดซ้ำ: คืนสถานะงานเดิม
                return self.view(job)
        if open_request(job):
            return self._check(job, payload)
        problems = self.ready_problems(job)
        if problems:
            raise ClipError(problems[0])
        if not self._final_current(job):
            step = "overlay" if self._clip_current(job) else "clip"
            self._spawn(job["id"], step, self.pipeline.clip)
        return self.job(payload)

    def _check(self, job: dict, payload: dict) -> dict:
        """มีคำขอค้าง: ดูผลของคำขอเดิมเท่านั้น ไม่ส่งใหม่ แม้บทหรือภาพจะถูกแก้ไปแล้ว"""
        kind = open_request(job)["kind"]
        self._spawn(job["id"], "imaging" if kind == "image" else "clip", self.pipeline.resume)
        return self.job(payload)

    def confirm(self, payload: dict) -> dict:
        """ผู้ใช้เปิดแชท Meta AI ดูแล้ว ยืนยันว่าให้ทิ้งคำขอที่ไม่รู้ผล (เก็บไว้เป็นหลักฐาน)"""
        job = self._idle(payload)
        for request in job.get("ledger") or []:
            if request["state"] in ("intent", "sent"):
                request["state"] = "abandoned"
        job["state"], job["error"], job["errorCode"] = "draft", None, None
        self.store.save(job)
        return self.view(job)

    def remove(self, payload: dict) -> dict:
        job = self._idle(payload)
        self.store.remove(job["id"])
        return {"ok": True}

    # ------------------------------------------------------------------ งานเบื้องหลัง
    def _spawn(self, job_id: str, step: str, work) -> None:
        with self.lock:
            if job_id in self.busy:
                return
            self.busy[job_id] = step
        try:
            job = self.store.load(job_id)
            job["state"], job["error"], job["errorCode"] = step, None, None
            self.store.save(job)
        except BaseException:           # บันทึกไม่ได้ = งานไม่ได้เริ่ม ห้ามค้างเป็น "กำลังทำ"
            with self.lock:
                self.busy.pop(job_id, None)
            raise

        def run():
            try:
                work(job_id)
            except Exception as exc:     # ทุกความล้มเหลวต้องถูกบันทึกให้ผู้ใช้เห็น
                self._fail(job_id, exc)
            finally:
                with self.lock:
                    self.busy.pop(job_id, None)

        thread = threading.Thread(target=run, daemon=True, name=f"clip10-{job_id[:6]}")
        self.workers[job_id] = thread
        thread.start()

    def wait(self, job_id: str, timeout: float = 120) -> None:
        thread = self.workers.get(job_id)
        if thread:
            thread.join(timeout)

    def _fail(self, job_id: str, exc: Exception) -> None:
        errors = self.host.errors
        said = str(exc)[:300]
        if isinstance(exc, NeedsConfirm):
            state, code, text = "confirm", "unknown", ("ไม่รู้ว่า Meta AI ได้รับคำขอหรือได้ผลแล้วหรือยัง เปิดแชท Meta AI "
                                                      "ของบัญชีนี้ดูก่อน แล้วกดยืนยันถ้าจะให้ส่งใหม่")
        elif isinstance(exc, errors.MetaPending):
            state, code, text = "pending", "pending", "Meta AI ยังทำอยู่ กด “ตรวจผลอีกครั้ง” (ไม่ส่งคำขอใหม่)"
        elif isinstance(exc, errors.MetaSignedOut):
            state, code, text = "failed", "login", "Meta AI ต้องเข้าสู่ระบบอีกครั้ง เชื่อมบัญชีใหม่แล้วกดสร้างอีกครั้ง"
        elif isinstance(exc, errors.MetaQuota):
            state, code, text = "failed", "quota", said or "โควตา Meta AI หมด"
        elif isinstance(exc, errors.MetaRefused):
            state, code, text = "failed", "refused", said or "Meta AI ไม่ทำให้"
        elif isinstance(exc, errors.MetaNotSent):
            state, code, text = "failed", "notsent", said or "ส่งคำขอไป Meta AI ไม่ได้"
        elif isinstance(exc, (ClipError, media.MediaError)):
            state, code, text = "failed", "check", said
        else:
            log.exception("clip10 job %s failed", job_id)
            state, code, text = "failed", "technical", f"ทำไม่สำเร็จ · {type(exc).__name__}: {said}"
        try:
            job = self.store.load(job_id)
        except ClipError:
            return
        job["state"], job["errorCode"], job["error"] = state, code, text
        self.store.save(job)

    def _write(self, job_id: str) -> None:
        job = self.store.load(job_id)
        folder = self.store.folder(job_id)
        guide = job["template"].get("guide") or {}
        problems = None
        for _attempt in range(2):
            request = prompts.writer_request(job["product"], job["channel"], guide, job["voice"], problems)
            draft = self._parse(self.host.ask_ai(request, folder))
            problems = rules.check_script(draft["script"], job["channel"], job["product"], voice=job["voice"])
            graphics = {**job["graphics"], **{k: draft[k] for k in ("headline", "subline", "ribbon") if draft[k]}}
            for key, found in rules.check_graphics(graphics, job["channel"], job["product"]).items():
                problems += [f"{rules.LABELS[key]}: {x}" for x in found]
            if not problems:
                break
        job["script"] = draft["script"]
        job["graphics"] = graphics
        job["state"] = "draft"
        self.store.save(job)

    @staticmethod
    def _parse(answer) -> dict:
        if not isinstance(answer, dict) or not isinstance(answer.get("script"), str) or not answer["script"].strip():
            raise ClipError("AI ตอบไม่ตรงรูปแบบ กดเขียนบทอีกครั้ง หรือพิมพ์บทเอง")
        return {key: rules.clean_line(answer.get(key) if isinstance(answer.get(key), str) else "")[:600]
                for key in ("script", "headline", "subline", "ribbon")}

    # ------------------------------------------------------------------ สถานะ
    def _idle(self, payload: dict) -> dict:
        job = self.store.load(payload.get("jobId"))
        with self.lock:
            if job["id"] in self.busy:
                raise ClipError("งานนี้กำลังทำอยู่ รอให้จบก่อน")
        return job

    def _clip_current(self, job: dict) -> bool:
        clip = job.get("clip")
        return bool(clip and clip["key"] == clip_key(job) and (self.store.folder(job["id"]) / clip["file"]).is_file())

    def _final_current(self, job: dict) -> bool:
        final = job.get("final")
        return bool(final and final["key"] == final_key(job) and (self.store.folder(job["id"]) / final["file"]).is_file())

    def ready_problems(self, job: dict) -> list[str]:
        problems = []
        image = self._image_problem(job)
        if image:
            problems.append(image)
        problems += rules.check_script(job.get("script", ""), job["channel"], job["product"], voice=job["voice"])
        for key, found in rules.check_graphics(job["graphics"], job["channel"], job["product"]).items():
            problems += [f"{rules.LABELS[key]}: {x}" for x in found]
        return problems

    @staticmethod
    def _image_problem(job: dict) -> str | None:
        image = job.get("image")
        if not image:
            return "ยังไม่มีภาพตั้งต้น"
        width, height = image.get("width") or 0, image.get("height") or 0
        if width and height and height / width < PORTRAIT_MIN:
            return (f"ภาพตั้งต้นต้องเป็นแนวตั้ง 9:16 (ภาพนี้ {width}x{height}) เลือกภาพสะอาดแนวตั้ง "
                    "หรือให้ Meta สร้างจากรูปสินค้า")
        return None

    def view(self, job: dict) -> dict:
        folder = self.store.folder(job["id"])
        with self.lock:
            busy = job["id"] in self.busy
        if not busy and job["state"] in RUNNING:
            job = self.store.load(job["id"])      # งานอาจเพิ่งจบหลังอ่านไฟล์ อ่านผลล่าสุดก่อนตัดสิน
        waiting = open_request(job)
        state, error = job["state"], job.get("error")
        if state in RUNNING and not busy:
            if waiting:
                state, error = "pending", "โปรแกรมหยุดระหว่างรอ Meta กด “ตรวจผลอีกครั้ง” (ไม่ส่งคำขอใหม่)"
            else:
                state, error = "failed", "โปรแกรมหยุดระหว่างทำ กดสร้างอีกครั้ง ไฟล์ที่ได้แล้วจะถูกใช้ต่อ"
        warnings = rules.product_warnings(job["product"])
        image = job.get("image")
        if image and image.get("width") and not 1.6 <= image["height"] / image["width"] <= 1.95:
            warnings.append("ภาพตั้งต้นไม่ใช่ 9:16 พอดี ตรวจคลิปที่ได้ว่ากราฟิกไม่บังหน้าหรือฉลาก")
        clip, final = job.get("clip"), job.get("final")
        warnings += (clip or {}).get("warnings") or []
        if final and final.get("covered"):
            warnings.append("กราฟิกบางชิ้นเข้าใกล้กลางภาพ ตรวจหน้าและฉลากในคลิปก่อนใช้")
        graphic_problems = rules.check_graphics(job["graphics"], job["channel"], job["product"])
        clip_current = self._clip_current(job)
        final_current = self._final_current(job)
        raw = job.get("rawFile")
        return {
            "id": job["id"], "rowId": job["rowId"], "state": state, "busy": busy, "error": error,
            "errorCode": job.get("errorCode"), "createdAt": job["createdAt"],
            "step": state if busy and state in RUNNING else None,
            "open": waiting["kind"] if waiting and not busy else None,
            "template": {k: job["template"].get(k) for k in ("templateId", "revision", "releaseId", "name")},
            "product": job["product"], "channel": job["channel"], "channelName": rules.CHANNEL_NAMES[job["channel"]],
            "voice": job["voice"], "script": job["script"], "graphics": job["graphics"],
            "length": rules.length_report(job["script"]),
            "problems": {"script": rules.check_script(job["script"], job["channel"], job["product"],
                                                     voice=job["voice"]) if job["script"] else [],
                         "graphics": graphic_problems, "image": self._image_problem(job)},
            "warnings": list(dict.fromkeys(warnings)),
            "image": {"has": bool(image), "source": (image or {}).get("source"), "version": (image or {}).get("sha", "")[:8]},
            "photo": {"has": bool(job.get("photo")), "version": (job.get("photo") or {}).get("sha", "")[:8]},
            "overlayVersion": graphics_key(job)[:8],
            "clip": {"has": bool(clip), "current": clip_current,
                     "stale": bool(clip) and not clip_current and not final_current},
            "raw": {"has": bool(raw and (folder / raw).is_file())},
            "final": {"has": bool(final and (folder / final["file"]).is_file()), "current": final_current,
                      "version": (final or {}).get("key", "")[:8]},
            "prompt": clip_prompt_for(job) if job["script"] else "",
            "ready": not self.ready_problems(job),
        }

    def _brief(self, job: dict) -> dict:
        view = self.view(job)
        return {"id": view["id"], "createdAt": view["createdAt"], "state": view["state"],
                "name": job["product"]["name"], "template": view["template"]["name"],
                "revision": view["template"]["revision"], "hasFinal": view["final"]["has"]}

    # ------------------------------------------------------------------ ข้อมูลเข้า
    @staticmethod
    def _product(value) -> dict:
        if not isinstance(value, dict):
            raise ClipError("กรอกข้อมูลสินค้าก่อน")
        product = {key: str(value.get(key) or "").strip()[:limit] for key, limit in PRODUCT_LIMITS.items()}
        if not product["name"]:
            raise ClipError("กรอกชื่อสินค้าก่อน")
        return product

    @staticmethod
    def _badge(product: dict) -> str:
        badge = product.get("verifiedBadge", "")
        if badge and rules.quantities(badge) and rules.quantity_conflicts(*rules.product_texts(product)):
            return ""
        return badge

    @staticmethod
    def _decode(data) -> bytes:
        if not isinstance(data, str) or len(data) > UPLOAD_BODY_MAX:
            raise ClipError("ไฟล์ภาพใหญ่เกิน 12 MB")
        try:
            raw = base64.b64decode(data.split(",", 1)[-1], validate=True)
        except (binascii.Error, ValueError):
            raise ClipError("อ่านไฟล์ภาพไม่ได้") from None
        if len(raw) > IMAGE_MAX:
            raise ClipError("ไฟล์ภาพใหญ่เกิน 12 MB")
        return raw

    def _keep_picture(self, job: dict, key: str, raw: bytes, source: str) -> None:
        suffix = image_suffix(raw)
        if not suffix:
            raise ClipError("ใช้ไฟล์ PNG JPG หรือ WEBP")
        name = f"{'start' if key == 'image' else 'photo'}-{digest(raw)[:8]}.{suffix}"
        (self.store.folder(job["id"]) / name).write_bytes(raw)
        job[key] = {"file": name, "sha": digest(raw), "source": source, "at": time.time()}
        if key == "image":
            self.pipeline.fill_image_size(job)
        job["error"] = job["errorCode"] = None
        if job["state"] not in ("done", "pending", "confirm"):
            job["state"] = "draft"
        self.store.save(job)

    # ------------------------------------------------------------------ ไฟล์
    def file(self, query: dict):
        kind = str(query.get("kind") or "")
        if kind == "cover":
            path = self.host.cover(str(query.get("template") or ""))
            return (path, "image/jpeg", None) if path and path.is_file() else None
        try:
            job = self.store.load(query.get("job"))
        except ClipError:
            return None
        folder = self.store.folder(job["id"])
        name, mime = None, "video/mp4"
        if kind in ("image", "photo") and job.get(kind):
            name = job[kind]["file"]
            mime = IMAGE_MIME.get(name.rsplit(".", 1)[-1], "application/octet-stream")
        elif kind == "overlay":
            png, _boxes = self.pipeline.overlay(job)
            return (png, "image/png", None) if png.is_file() else None
        elif kind == "final" and job.get("final"):
            name = job["final"]["file"]
        elif kind == "raw":
            name = job.get("rawFile")
        path = folder / name if name else None
        if not path or not path.is_file():
            return None
        download = None
        if str(query.get("download") or "") == "1":
            download = f"clip10-{'raw-' if kind == 'raw' else ''}{job['id'][:8]}{path.suffix}"
        return path, mime, download
