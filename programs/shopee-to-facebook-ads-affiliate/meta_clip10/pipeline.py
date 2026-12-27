"""ขั้นงานยาว: ถาม Meta (ไม่ส่งซ้ำแบบไม่รู้ผล) → ตรวจคลิปดิบ → วางกราฟิก → ตรวจ MP4

ทุกคำขอถูกจดใน job["ledger"] ก่อนส่ง ระหว่างที่ยังมีคำขอค้าง โปรแกรมทำได้แค่เปิดแชทเดิมดูผล (ไม่ส่งข้อความ)
จะส่งใหม่ได้ต่อเมื่อคนยืนยันทิ้งคำขอนั้นแล้ว · คลิปดิบที่ได้แล้วถูกเก็บไว้ การแก้เฉพาะกราฟิกไม่เรียก Meta อีก
"""
from __future__ import annotations

import json
import threading
import time
import uuid

from . import media, overlay, prompts
from .store import ClipError, digest

WAIT_IMAGE, WAIT_VIDEO, LOOK_AGAIN = 240, 600, 60
MAX_LOOKS = 3
MAX_REVIEWS = 2          # เปิดคลิปดิบตรวจไม่ได้ครบจำนวนนี้ = ถือว่าไฟล์เสีย


class NeedsConfirm(Exception):
    pass


def clip_prompt_for(job: dict) -> str:
    return prompts.clip_prompt(job.get("script", ""), job.get("voice"), job["template"].get("guide") or {})


def clip_key(job: dict) -> str:
    return digest((job.get("image") or {}).get("sha", ""), clip_prompt_for(job))


def graphics_key(job: dict) -> str:
    g = job.get("graphics") or {}
    return digest(*(f"{k}={g.get(k, '')}" for k in ("headline", "subline", "ribbon", "badge", "cta", "size")))


def final_key(job: dict) -> str:
    return digest(clip_key(job), graphics_key(job))


def open_request(job: dict) -> dict | None:
    return next((r for r in reversed(job.get("ledger") or []) if r["state"] in ("intent", "sent")), None)


class Pipeline:
    def __init__(self, host, store, meta_lock):
        self.host, self.store, self.meta_lock = host, store, meta_lock
        self.render_lock = threading.Lock()      # ภาพกราฟิกไฟล์เดียวกันถูกวาดได้ทีละคน

    def _set(self, job: dict, state: str) -> None:
        job["state"] = state
        self.store.save(job)

    # -- หนึ่งคำขอกับ Meta AI --------------------------------------------------------------------
    def meta_turn(self, job: dict, kind: str, key: str, prompt: str, files: list) -> tuple[bytes, dict]:
        """ส่งคำขอใหม่หนึ่งครั้ง — ใช้ได้เมื่อไม่มีคำขอค้างเท่านั้น"""
        errors = self.host.errors
        if open_request(job):
            raise NeedsConfirm()
        ledger = job.setdefault("ledger", [])
        with self.meta_lock, self.host.meta_page(job.get("rowId", "")) as page:
            page.open(None)
            look = page.look()
            request = {"id": uuid.uuid4().hex[:12], "kind": kind, "key": key, "state": "intent", "chat": None,
                       "mineBefore": look["mine"], "mediaBefore": len(look[kind + "s"]), "at": time.time(), "looks": 0}
            history = getattr(page, "history_chats", None)
            if history:
                request["beforeChats"] = history()
            ledger.append(request)
            self.store.save(job)                     # จดก่อนส่งเสมอ
            try:
                page.send(prompt, files)
            except (errors.MetaNotSent, errors.MetaSignedOut):
                request["state"] = "unsent"
                self.store.save(job)
                raise
            except Exception:
                request["chat"] = page.chat()        # อาจส่งไปแล้ว: รอบหน้าต้องเปิดดูก่อน
                self.store.save(job)
                raise
            request["state"], request["chat"] = "sent", page.chat()
            self.store.save(job)
            wait = WAIT_IMAGE if kind == "image" else WAIT_VIDEO
            return self._collect(job, request, page, wait), request

    def check_turn(self, job: dict, request: dict, prompt: str | None = None) -> bytes:
        """ดูผลของคำขอที่ค้างในแชทเดิมโดยไม่ส่งซ้ำ"""
        if not request.get("chat") and not prompt:
            raise NeedsConfirm("ยังยืนยันแชทของคำขอ Meta AI เดิมไม่ได้")
        with self.meta_lock, self.host.meta_page(job.get("rowId", "")) as page:
            if request.get("chat"):
                page.open(request["chat"])
            else:
                recover = getattr(page, "recover_chat", None)
                if not recover or not prompt:
                    raise NeedsConfirm("ยังยืนยันแชทของคำขอ Meta AI เดิมไม่ได้")
                page.open(None)
                chat = recover(prompt, request.get("beforeChats", ()))
                if not chat:
                    checked = getattr(page, "recovery_candidates", None)
                    if type(checked) is int:
                        request["historyChecked"] = checked
                        self.store.save(job)
                    raise NeedsConfirm("ยังยืนยันแชทของคำขอ Meta AI เดิมไม่ได้")
                request["chat"] = chat
            if page.look()["mine"] <= request["mineBefore"]:
                raise NeedsConfirm("แชท Meta AI ยังไม่แสดงคำขอเดิม")
            request["state"] = "sent"
            self.store.save(job)
            return self._collect(job, request, page, LOOK_AGAIN)

    def resume(self, job_id: str) -> None:
        job = self.store.load(job_id)
        request = open_request(job)
        if not request:
            return
        self._set(job, "imaging" if request["kind"] == "image" else "clip")
        data = self.check_turn(job, request)
        if request["kind"] == "image":
            self._keep_image(job, request, data)
            return
        self._keep_raw(job, request, data)
        self._review(job, request)
        wanted = clip_key(job) if job.get("image") else None
        if request["key"] != wanted:                 # บทหรือภาพถูกแก้ระหว่างรอ
            earlier = wanted and self._saved_clip(job, wanted)
            if not earlier:
                self._set(job, "draft")              # เก็บคลิปที่ได้ไว้ ให้คนเลือกเอง
                return
            self._review(job, earlier)               # บทปัจจุบันมีคลิปอยู่แล้ว กลับมาใช้อันนั้น
        self.compose(job)

    def _collect(self, job: dict, request: dict, page, timeout: int) -> bytes:
        errors = self.host.errors
        try:
            return page.download(page.wait(request["kind"], request["mediaBefore"], timeout))
        except errors.MetaQuota as exc:
            request["state"], request["note"] = "quota", str(exc)[:200]
            self.store.save(job)
            raise
        except errors.MetaRefused as exc:
            request["state"], request["note"] = "refused", str(exc)[:200]
            self.store.save(job)
            raise
        except errors.MetaPending:
            request["looks"] = request.get("looks", 0) + 1
            self.store.save(job)
            if request["looks"] >= MAX_LOOKS or not (request.get("chat") or page.chat()):
                raise NeedsConfirm("ยังยืนยันผลจากคำขอ Meta AI เดิมไม่ได้") from None
            raise
        finally:
            if not request.get("chat") and (chat := page.chat()):
                request["chat"] = chat
                self.store.save(job)

    # -- ภาพตั้งต้นจาก Meta ------------------------------------------------------------------------
    def start_image(self, job_id: str) -> None:
        job = self.store.load(job_id)
        folder = self.store.folder(job_id)
        photo = job.get("photo")
        if not photo or not (folder / photo["file"]).is_file():
            raise ClipError("ต้องมีรูปสินค้าจริงก่อนให้ Meta สร้างภาพตั้งต้น")
        self._set(job, "imaging")
        prompt = prompts.image_prompt(job["product"], job.get("voice"), job["template"].get("guide") or {})
        key = digest(photo["sha"], prompt)
        data, request = self.meta_turn(job, "image", key, prompt, [folder / photo["file"]])
        self._keep_image(job, request, data)

    def _keep_image(self, job: dict, request: dict, data: bytes) -> None:
        suffix = image_suffix(data)
        if not suffix:
            request["state"] = "refused"
            self.store.save(job)
            raise ClipError("ไฟล์ที่ได้จาก Meta AI ไม่ใช่รูปภาพ")
        name = f"start-{digest(data)[:8]}.{suffix}"
        (self.store.folder(job["id"]) / name).write_bytes(data)
        request["state"], request["file"] = "done", name
        mine = job.get("image") or {}
        if not (mine.get("source") == "upload" and mine.get("at", 0) > request["at"]):    # ภาพที่คนอัปโหลดทีหลังชนะ
            job["image"] = {"file": name, "sha": digest(data), "source": "meta", "at": time.time()}
            self.fill_image_size(job)
        self._set(job, "draft")

    def fill_image_size(self, job: dict) -> None:
        try:
            info = media.probe(self.host.tools(), self.store.folder(job["id"]) / job["image"]["file"])
            job["image"]["width"], job["image"]["height"] = info["width"], info["height"]
        except media.MediaError:
            job["image"]["width"] = job["image"]["height"] = 0

    # -- คลิป -----------------------------------------------------------------------------------
    def clip(self, job_id: str) -> None:
        job = self.store.load(job_id)
        folder = self.store.folder(job_id)
        tools = self.host.tools()
        if not tools.ffmpeg or not tools.ffprobe:
            raise ClipError(media.MISSING)
        key = clip_key(job)
        clip = job.get("clip")
        if not clip or clip["key"] != key or not (folder / clip["file"]).is_file():
            self._set(job, "clip")
            request = self._saved_clip(job, key)     # เคยได้ไฟล์ของบทและภาพนี้แล้ว: ใช้ไฟล์เดิม
            if not request:
                image = folder / job["image"]["file"]
                data, request = self.meta_turn(job, "video", key, clip_prompt_for(job), [image])
                self._keep_raw(job, request, data)
            self._review(job, request)
        self.compose(job)

    def _saved_clip(self, job: dict, key: str) -> dict | None:
        """คลิปที่จ่ายไปแล้วและยังใช้ได้ (ตรวจผ่าน หรือยังตรวจไม่จบ)"""
        folder = self.store.folder(job["id"])
        return next((r for r in reversed(job.get("ledger") or [])
                     if r["kind"] == "video" and r["key"] == key and r["state"] == "done" and r.get("verdict") in (None, "ok")
                     and r.get("file") and (folder / r["file"]).is_file()), None)

    def _keep_raw(self, job: dict, request: dict, data: bytes) -> None:
        raw = self.store.folder(job["id"]) / f"raw-{request['key'][:8]}-{request['id']}.mp4"
        temp = raw.with_suffix(".tmp")
        temp.write_bytes(data)
        temp.replace(raw)
        request["state"], request["file"] = "done", raw.name
        job["rawFile"] = raw.name                    # เก็บไว้แม้ตรวจไม่ผ่าน
        self.store.save(job)

    def _review(self, job: dict, request: dict) -> None:
        raw = self.store.folder(job["id"]) / request["file"]
        try:
            info, problems, warnings = media.raw_review(self.host.tools(), raw)
        except media.MediaError as exc:
            request["reviews"] = request.get("reviews", 0) + 1
            if request["reviews"] >= MAX_REVIEWS:
                request["verdict"] = "unreadable"
            self.store.save(job)
            again = "" if request.get("verdict") else " (กดสร้างอีกครั้งเพื่อตรวจไฟล์เดิม ไม่ส่งคำขอใหม่)"
            raise ClipError(f"ตรวจคลิปที่ได้ไม่สำเร็จ · {exc}{again}") from None
        if problems:
            request["verdict"] = "rejected"
            self.store.save(job)
            raise ClipError(" · ".join(problems) + " (เก็บคลิปดิบไว้ให้ตรวจ กดสร้างอีกครั้งเพื่อทำคลิปใหม่)")
        request["verdict"] = "ok"
        job["clip"] = {"file": raw.name, "key": request["key"], "probe": info, "warnings": warnings, "at": time.time()}
        self.store.save(job)

    def compose(self, job: dict) -> None:
        """วางกราฟิกบนคลิปดิบเดิม ไม่เรียก Meta"""
        folder = self.store.folder(job["id"])
        tools = self.host.tools()
        key = final_key(job)
        self._set(job, "overlay")
        png, boxes = self.overlay(job)
        out = folder / f"final-{key[:8]}.mp4"
        media.compose(tools, folder / job["clip"]["file"], png, out)
        self._set(job, "check")
        info = media.probe(tools, out)
        problems = media.final_problems(info)
        if problems:
            out.unlink(missing_ok=True)
            raise ClipError(" · ".join(problems))
        hidden = overlay.covered(boxes)
        job["final"] = {"file": out.name, "key": key, "clipKey": job["clip"]["key"], "probe": info, "at": time.time(),
                        "covered": hidden}
        self._set(job, "done")

    def overlay(self, job: dict):
        """PNG ของกราฟิกชุดนี้ (สร้างครั้งเดียว) กับตำแหน่งของแต่ละชิ้น — ไม่เขียน job.json"""
        folder = self.store.folder(job["id"])
        png = folder / f"overlay-{graphics_key(job)[:8]}.png"
        sidecar = png.with_suffix(".json")
        with self.render_lock:
            if png.is_file() and sidecar.is_file():
                return png, json.loads(sidecar.read_text(encoding="utf-8"))
            with self.host.render_page() as page:
                boxes = overlay.render(page, job.get("graphics") or {}, png)
            sidecar.write_text(json.dumps(boxes), encoding="utf-8")
            return png, boxes


def image_suffix(data: bytes) -> str | None:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None
