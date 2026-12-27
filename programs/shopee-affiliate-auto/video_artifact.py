"""The one shape of a finished clip. Everything that makes a clip builds it; everything that posts resolves it.

``task["video"]`` is::

    {"file": "clip.mp4", "mime": "video/mp4", "seconds", "width", "height", "size", "hash",
     "videoCodec", "audioCodec", "status": "ready", "source": "meta" | "upload" | "queue",
     "jobId": <task id>, "at", "url"}

``file`` is a name inside ``tasks/<jobId>/`` chosen by this program, never a path from outside. A publisher calls
``resolve(root, task)`` right before it sends: the file must be this job's own, still the same size and hash as
when it was checked. Shapes saved by earlier builds (a bare name, ``/media/<id>/clip.mp4``, a Meta AI result
without ``file``) are still read.
"""
from datetime import datetime, timezone
import hashlib
from pathlib import Path

from errors import ServiceError

CLIP = "clip.mp4"
MIME = "video/mp4"
CHUNK = 1024 * 1024
# What Facebook, YouTube and the Shopee gallery on a phone all play. Anything else is converted or refused.
VIDEO_CODECS = {"h264", "hevc", "mpeg4"}
AUDIO_CODECS = {"aac", "mp3", ""}
_FOURCC = {"avc1": "h264", "avc3": "h264", "hvc1": "hevc", "hev1": "hevc", "mp4v": "mpeg4", "av01": "av1",
           "vp09": "vp9", "vp08": "vp8", "mp4a": "aac", ".mp3": "mp3", "Opus": "opus", "ac-3": "ac3"}


def codec_name(fourcc):
    return _FOURCC.get(fourcc, fourcc.strip().lower())


def file_hash(path):
    found = hashlib.sha256()
    with open(path, "rb") as source:
        while piece := source.read(CHUNK):
            found.update(piece)
    return found.hexdigest()


def compatible(info):
    """"" when every destination can play it, else why not. An unknown codec (old data) is not a reason."""
    video, audio = info.get("videoCodec") or "", info.get("audioCodec") or ""
    if video and video not in VIDEO_CODECS:
        return f"คลิปเข้ารหัสแบบ {video} ที่บางช่องทางเปิดไม่ได้"
    if audio not in AUDIO_CODECS:
        return f"เสียงในคลิปเข้ารหัสแบบ {audio} ที่บางช่องทางเปิดไม่ได้"
    return ""


def build(job_id, path, *, source, info=None, url="", **extra):
    """The artifact of a clip that has passed its checks. ``info`` is render_plan.probe()'s answer."""
    import render_plan
    path = Path(path)
    info = info or render_plan.probe(path)
    return dict(extra, file=path.name, mime=MIME, seconds=info.get("duration") or 0, width=info.get("width") or 0,
                height=info.get("height") or 0, size=path.stat().st_size, hash=file_hash(path),
                videoCodec=info.get("videoCodec") or "", audioCodec=info.get("audioCodec") or "", status="ready",
                source=source, jobId=job_id, at=datetime.now(timezone.utc).isoformat(timespec="seconds"), url=url)


def _refuse(text):
    return ServiceError("technical", text, nothing_sent=True)


def name_of(task):
    """The file name inside the job's folder, or "" when the job has no clip yet. Reads every saved shape."""
    value = task.get("video")
    if isinstance(value, dict):
        # Meta AI results saved before 0.3 named no file; they were always the job's own clip.mp4.
        value = value.get("file") or (CLIP if value.get("hash") or value.get("url") else "")
    if not isinstance(value, str) or not value.strip():
        return ""
    media = f"/media/{task['id']}/"
    return value[len(media):] if value.startswith(media) else value


def usable(task):
    """This job has a clip that was not removed to free room."""
    video = task.get("video")
    return bool(video) and not (isinstance(video, dict) and video.get("status") not in (None, "ready"))


def locate(root, task):
    """The job's clip file without reading it. Raises ServiceError (nothing was sent) when there is none."""
    name = name_of(task)
    if not name:
        raise _refuse("งานนี้ยังไม่มีคลิป")
    folder = (Path(root) / "tasks" / task["id"]).resolve()
    path = Path(name)
    path = (path if path.is_absolute() else folder / path).resolve()
    if folder not in path.parents or path.suffix.lower() != ".mp4":
        raise _refuse("ไฟล์คลิปไม่อยู่ในงานนี้ จึงไม่ส่ง")
    if not path.is_file() or not path.stat().st_size:
        raise _refuse("ไม่พบไฟล์คลิปของงานนี้")
    return path


def resolve(root, task):
    """The file to send, proven to be this job's clip and unchanged since it was checked."""
    path, video = locate(root, task), task.get("video")
    if isinstance(video, dict):
        if video.get("jobId") not in (None, "", task["id"]):
            raise _refuse("คลิปนี้เป็นของงานอื่น จึงไม่ส่ง")
        if video.get("status") not in (None, "ready"):
            raise _refuse("คลิปของงานนี้ยังไม่พร้อม")
        changed = video.get("size") and path.stat().st_size != video["size"]
        if changed or (video.get("hash") and file_hash(path) != video["hash"]):
            raise _refuse("ไฟล์คลิปเปลี่ยนไปหลังตรวจแล้ว จึงไม่ส่ง สร้างคลิปใหม่หรือเลือกไฟล์ใหม่")
    return path
