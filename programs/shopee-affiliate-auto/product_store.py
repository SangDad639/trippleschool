"""Small saved files the product pages and the queue's searches share. One lock per file, whoever opens it."""
from pathlib import Path
import threading

from errors import ServiceError
from storage import read

_GUARD = threading.Lock()
_LOCKS = {}


def file_lock(path):
    """One lock per file for every object that opens it, so two threads never write it at once."""
    with _GUARD:
        return _LOCKS.setdefault(str(Path(path).resolve()).lower(), threading.RLock())


class Saved:
    """A file that may be lost without harm: unreadable is the same as empty."""

    def __init__(self, path):
        self.path, self.lock = Path(path), file_lock(path)

    def load(self):
        with self.lock:
            try:
                data = read(self.path)
            except (OSError, ValueError):
                return {}
            return data if isinstance(data, dict) else {}


class Kept(Saved):
    """What a person entered. Missing is empty, but unreadable is an error: it is never used or saved over as empty."""
    WHAT = "ข้อมูลที่บันทึกไว้"

    def load(self):
        with self.lock:
            if not self.path.exists():
                return {}
            try:
                data = read(self.path)
            except (OSError, ValueError):
                data = None
            if not isinstance(data, dict):
                raise ServiceError("technical", f"อ่าน{self.WHAT}ไม่ได้ ({self.path.name}) ปิดแล้วเปิดโปรแกรมใหม่ "
                                                "ถ้ายังไม่หายให้แจ้งทีมงาน")
            return data
