"""สิ่งที่แต่ละโปรแกรมต้องให้สตูดิโอคลิป (สืบทอด Host แล้ว override)"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from . import media, meta_page, overlay
from .store import ClipError


class Host:
    program = ""
    errors = meta_page          # โมดูลที่มี MetaNotSent/MetaSignedOut/MetaRefused/MetaQuota/MetaPending
    chrome: str | None = None
    bundled_ffmpeg: Path | None = None

    def __init__(self, root: Path):
        self.root = Path(root)

    # ---- เทมเพลตกลาง ---------------------------------------------------------------------------
    def templates(self, row_id: str) -> list[dict]:
        """เฉพาะเทมเพลตจาก Template Center ที่รองรับวิดีโอ 10 วิ:
        {id, name, revision, category, preview: bool, selected: bool (แถวนี้เลือกไว้)}"""
        raise NotImplementedError

    def pin(self, template_id: str) -> dict:
        """{templateId, revision, releaseId, checksum, name, previewFile, guide: {image, motion, script, hook}}"""
        raise NotImplementedError

    def cover(self, template_id: str) -> Path | None:
        return None

    # ---- แถวงาน --------------------------------------------------------------------------------
    def row_info(self, row_id: str) -> dict:
        """{name, channels: [..], note, products: [{name, brand, category, facts, photoFile}]}"""
        raise NotImplementedError

    # ---- บริการ ---------------------------------------------------------------------------------
    def ask_ai(self, request: dict, folder: Path) -> dict:
        raise ClipError("โปรแกรมนี้ยังไม่ได้ต่อ AI เขียนบท พิมพ์บทเองได้")

    @contextmanager
    def meta_page(self, row_id: str):
        raise ClipError("ยังไม่ได้เชื่อมบัญชี Meta AI")
        yield   # pragma: no cover

    @contextmanager
    def render_page(self):
        with overlay.headless_page(self.chrome) as page:
            yield page

    def tools(self) -> media.Tools:
        return media.find_tools(self.bundled_ffmpeg)
