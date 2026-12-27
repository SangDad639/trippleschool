"""งานคลิปหนึ่งงาน = โฟลเดอร์ <data>/clip10/<jobId>/ มี job.json และไฟล์สื่อของงานนั้นเท่านั้น"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import threading
import time
import uuid

JOB_ID = re.compile(r"[a-f0-9]{32}")


class ClipError(ValueError):
    """ข้อความภาษาไทยที่แสดงให้ผู้ใช้ได้"""


def digest(*parts) -> str:
    h = hashlib.sha256()
    for part in parts:
        h.update(part if isinstance(part, bytes) else str(part).encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.lock = threading.RLock()

    def folder(self, job_id: str) -> Path:
        if not isinstance(job_id, str) or not JOB_ID.fullmatch(job_id):
            raise ClipError("ไม่พบงานคลิปนี้")
        return self.root / job_id

    def load(self, job_id: str) -> dict:
        path = self.folder(job_id) / "job.json"
        with self.lock:
            if not path.is_file():
                raise ClipError("ไม่พบงานคลิปนี้")
            return json.loads(path.read_text(encoding="utf-8"))

    def save(self, job: dict) -> None:
        folder = self.folder(job["id"])
        with self.lock:
            folder.mkdir(parents=True, exist_ok=True)
            job["updatedAt"] = time.time()
            temp = folder / f"job.{uuid.uuid4().hex}.tmp"
            temp.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
            try:
                for attempt in range(5):
                    try:
                        os.replace(temp, folder / "job.json")
                        break
                    except PermissionError:     # Windows: มีคนกำลังอ่านไฟล์อยู่
                        if attempt == 4:
                            raise
                        time.sleep(0.03 * (attempt + 1))
            finally:
                temp.unlink(missing_ok=True)

    def jobs(self, row_id: str | None = None, limit: int = 20) -> list[dict]:
        if not self.root.is_dir():
            return []
        found = []
        for folder in self.root.iterdir():
            if not JOB_ID.fullmatch(folder.name):
                continue
            try:
                job = self.load(folder.name)
            except (ClipError, OSError, ValueError):
                continue
            if row_id is None or job.get("rowId") == row_id:
                found.append(job)
        return sorted(found, key=lambda j: j.get("createdAt", 0), reverse=True)[:limit]

    def remove(self, job_id: str) -> None:
        folder = self.folder(job_id)
        with self.lock:
            if folder.is_dir():
                shutil.rmtree(folder)
