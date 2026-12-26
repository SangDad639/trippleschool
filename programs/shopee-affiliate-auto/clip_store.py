"""How much room finished clips take, and which of them may go.

Thirty clips a day fill a small disk within weeks, so making a clip asks for room first, and old clips can be
removed: by hand on the video library page, or by themselves after the number of days chosen in the settings
(``keepClips``, 0 = never, the default). Only files are removed. The job, its captions, links and proof of every
post stay, and a clip some destination still needs is never touched.
"""
from datetime import datetime, timedelta
from pathlib import Path
import re
import shutil

from errors import ServiceError

GB = 1024 ** 3
STOP_BELOW = 1 * GB             # no new clip is started: Windows itself needs room to work
WARN_BELOW = 5 * GB
WAIT = 900
KEEP_CHOICES = (0, 7, 14, 30, 60, 90)
DELETED = "deleted"
# Work a person or the queue may still come back to keeps its clip.
_FINISHED = {"done", "missed", "cancelled"}
_ID = re.compile(r"[a-f0-9]{32}")
_CLIP_FILES = ("*.mp4", "*.part")


def free_bytes(root):
    return shutil.disk_usage(root).free


def require_room(root):
    """Nothing is asked of any AI while the disk is nearly full: the clip could not be saved."""
    free = free_bytes(root)
    if free < STOP_BELOW:
        raise ServiceError("technical", f"พื้นที่ในเครื่องเหลือ {free / GB:.1f} GB ไม่พอสร้างคลิป "
                                        "ลบคลิปเก่าที่หน้าคลังวิดีโอ แล้วงานจะทำต่อเอง", nothing_sent=True, wait=WAIT)


def folder_of(root, task_id):
    if not _ID.fullmatch(str(task_id or "")):
        raise ValueError("ไม่พบคลิปนี้")
    return Path(root) / "tasks" / task_id


def clip_files(folder):
    return [f for pattern in _CLIP_FILES for f in Path(folder).glob(pattern) if f.is_file()]


def why_kept(task):
    """"" when the clip of this job may be removed, else the reason in Thai."""
    if task.get("running") or any(leg.get("running") for leg in (task.get("legs") or {}).values()):
        return "กำลังใช้คลิปนี้อยู่"
    if task["stage"] not in _FINISHED:
        return "งานของคลิปนี้ยังไม่จบ"
    return ""


def remove_files(folder):
    """Bytes freed. A file still open in a player stays for the next time."""
    freed = 0
    for file in clip_files(folder):
        size = file.stat().st_size
        try:
            file.unlink()
        except OSError:
            continue
        freed += size
    return freed


def mark_removed(task, now):
    if isinstance(task.get("video"), dict):
        task["video"] = {**task["video"], "status": DELETED, "removedAt": now.isoformat()}


def sweep(root, state, now, days):
    """Remove the clips of work that ended more than ``days`` ago. True when the state changed."""
    if days not in KEEP_CHOICES or not days:
        return False
    changed = False
    for task in state["tasks"]:
        video = task.get("video")
        if not isinstance(video, dict) or video.get("status") == DELETED or why_kept(task):
            continue
        if now - datetime.fromisoformat(task["at"]) < timedelta(days=days):
            continue
        folder = folder_of(root, task["id"])
        remove_files(folder)
        if not clip_files(folder):
            mark_removed(task, now)
            changed = True
    return changed
