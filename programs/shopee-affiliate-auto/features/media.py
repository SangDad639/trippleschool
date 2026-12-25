"""Phase 5: MP4 upload (streamed, checked) and playback with HTTP Range, by server-issued id.

``POST /api/upload`` takes the raw file as the body. start.py has already checked the Host, the
X-App-Token and the sign-in. The body is read in pieces into ``tasks/<id>/upload.part``, never into
memory or JSON, then kept only when it is a real MP4 (an ``ftyp`` box first) with a readable length
(``moov/mvhd``, parsed here without ffmpeg). It is saved as ``tasks/<id>/clip.mp4`` beside
``clip.json``; the id is chosen by the server and no path from the screen is ever opened.
``GET /api/clip?id=<id>`` plays it back, with HTTP Range so a video element can seek.

A clip made by the render step is kept the same way through ``adopt(root, task_id, file)``.
See features/__init__.py for the contract.
"""
import json
import os
from pathlib import Path
import re
import shutil
import struct
import threading
import time
from urllib.parse import unquote
import uuid

MAX_BYTES = 300 * 1024 * 1024
MIN_SECONDS, MAX_SECONDS = 1, 180          # Shorts take up to 3 minutes; each step checks its own limit
FREE_MARGIN = 200 * 1024 * 1024            # never fill the disk to the last byte
CHUNK = 256 * 1024
NAME_MAX = 120
CLIP, INFO = "clip.mp4", "clip.json"
_ID = re.compile(r"[a-f0-9]{32}")
_RANGE = re.compile(r"bytes=(\d*)-(\d*)")
_uploading = threading.Semaphore(2)


class NotMp4(ValueError):
    pass


# ----- MP4 boxes ----------------------------------------------------------------------------------

def _boxes(handle, start, end):
    """(type, body start, body end) of each box between ``start`` and ``end``."""
    at = start
    while at + 8 <= end:
        handle.seek(at)
        size, kind = struct.unpack(">I4s", handle.read(8))
        head = 8
        if size == 1:
            raw = handle.read(8)
            if len(raw) < 8:
                raise NotMp4("ไฟล์ MP4 ไม่สมบูรณ์")
            size, head = struct.unpack(">Q", raw)[0], 16
        elif size == 0:
            size = end - at
        if size < head or at + size > end:
            raise NotMp4("ไฟล์ MP4 ไม่สมบูรณ์")
        yield kind, at + head, at + size
        at += size


def _mvhd_seconds(handle, start, end):
    handle.seek(start)
    raw = handle.read(min(end - start, 32))
    if not raw:
        raise NotMp4("อ่านความยาวคลิปไม่ได้")
    if raw[0] == 1:
        if len(raw) < 32:
            raise NotMp4("อ่านความยาวคลิปไม่ได้")
        scale, length = struct.unpack(">IQ", raw[20:32])
    else:
        if len(raw) < 20:
            raise NotMp4("อ่านความยาวคลิปไม่ได้")
        scale, length = struct.unpack(">II", raw[12:20])
    if not scale:
        raise NotMp4("อ่านความยาวคลิปไม่ได้")
    return length / scale


def probe(path):
    """{"seconds", "brand"} of a real MP4, else NotMp4 saying why (in Thai)."""
    path = Path(path)
    end = path.stat().st_size
    with path.open("rb") as handle:
        boxes = _boxes(handle, 0, end)
        try:
            kind, body, stop = next(boxes)
        except (StopIteration, struct.error):
            raise NotMp4("ไฟล์นี้ไม่ใช่ MP4") from None
        if kind != b"ftyp" or stop - body < 4:
            raise NotMp4("ไฟล์นี้ไม่ใช่ MP4")
        handle.seek(body)
        brand = handle.read(4).decode("latin-1")
        try:
            for kind, body, stop in boxes:
                if kind == b"moov":
                    for inner, ibody, istop in _boxes(handle, body, stop):
                        if inner == b"mvhd":
                            return dict(seconds=round(_mvhd_seconds(handle, ibody, istop), 2), brand=brand)
        except struct.error:
            raise NotMp4("ไฟล์ MP4 ไม่สมบูรณ์") from None
    raise NotMp4("ไม่พบข้อมูลความยาวคลิปในไฟล์ MP4")


def _check_length(seconds):
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise NotMp4(f"คลิปยาว {seconds:.0f} วินาที ใช้ได้ {MIN_SECONDS}–{MAX_SECONDS} วินาที")


# ----- stored clips -------------------------------------------------------------------------------

def folder(root, clip_id):
    if not isinstance(clip_id, str) or not _ID.fullmatch(clip_id):
        raise ValueError("รหัสคลิปไม่ถูกต้อง")
    return Path(root) / "tasks" / clip_id


def info(root, clip_id):
    """What is saved about a stored clip, or None."""
    try:
        base = folder(root, clip_id)
        data = json.loads((base / INFO).read_text(encoding="utf8"))
    except (ValueError, OSError):
        return None
    return data if (base / CLIP).is_file() else None


def save_info(base, data):
    temp = base / (INFO + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    os.replace(temp, base / INFO)


def _display_name(raw):
    """The file name the person picked, for showing only; never used as a path."""
    name = re.sub(r"[\x00-\x1f\\/:*?\"<>|]", "", unquote(str(raw or ""))).strip()
    return name[-NAME_MAX:] or "คลิป.mp4"


def adopt(root, task_id, source, source_kind="render"):
    """Keep a clip made by this program under ``tasks/<task_id>/clip.mp4`` with its length checked."""
    base = folder(root, task_id)
    base.mkdir(parents=True, exist_ok=True)
    found = probe(source)
    _check_length(found["seconds"])
    if Path(source).resolve() != (base / CLIP).resolve():
        shutil.copyfile(source, base / CLIP)
    data = dict(id=task_id, name=CLIP, size=(base / CLIP).stat().st_size, seconds=found["seconds"],
                source=source_kind, at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    save_info(base, data)
    return data


def listing(root, limit=60):
    """Stored clips, newest first."""
    tasks = Path(root) / "tasks"
    found = []
    for item in tasks.glob("*/" + INFO) if tasks.is_dir() else []:
        data = info(root, item.parent.name)
        if data and data.get("source") != "queue":
            found.append(data)
    return sorted(found, key=lambda d: d.get("at", ""), reverse=True)[:limit]


# ----- HTTP ---------------------------------------------------------------------------------------

def _body_size(handler):
    try:
        size = int(handler.headers.get("Content-Length", ""))
    except ValueError:
        raise ValueError("ไม่ทราบขนาดไฟล์ กรุณาเลือกไฟล์ใหม่") from None
    if size <= 0:
        raise ValueError("ไฟล์ว่าง")
    if size > MAX_BYTES:
        raise ValueError(f"ไฟล์ใหญ่เกิน {MAX_BYTES // (1024 * 1024)} MB")
    return size


def _receive(handler, part, size):
    left = size
    with part.open("wb") as out:
        while left:
            piece = handler.rfile.read(min(CHUNK, left))
            if not piece:
                raise ValueError("รับไฟล์ไม่ครบ การเชื่อมต่อขาดระหว่างส่ง")
            out.write(piece)
            left -= len(piece)


def _store_upload(handler, root, size):
    clip_id = uuid.uuid4().hex
    base = folder(root, clip_id)
    (Path(root) / "tasks").mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(Path(root) / "tasks").free < size + FREE_MARGIN:
        raise ValueError("พื้นที่ในเครื่องไม่พอสำหรับไฟล์นี้")
    base.mkdir()
    try:
        part = base / "upload.part"
        _receive(handler, part, size)
        found = probe(part)
        _check_length(found["seconds"])
        os.replace(part, base / CLIP)
        data = dict(id=clip_id, name=_display_name(handler.headers.get("X-File-Name")), size=size,
                    seconds=found["seconds"], source="upload", at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        save_info(base, data)
    except BaseException:
        shutil.rmtree(base, ignore_errors=True)     # nothing was kept: no half file stays behind
        raise
    return data


def upload(handler):
    root = handler.server.engine.root
    size = _body_size(handler)
    if not _uploading.acquire(blocking=False):
        raise ValueError("กำลังรับไฟล์อื่นอยู่ กรุณารอสักครู่")
    try:
        data = _store_upload(handler, root, size)
    except OSError:
        raise ValueError("บันทึกไฟล์ไม่ได้ กรุณาลองใหม่") from None
    finally:
        _uploading.release()
    return handler.reply(dict(ok=True, clip=data))


def _ranges(header, total):
    match = _RANGE.fullmatch((header or "").strip())
    if not match or not (match[1] or match[2]):
        return None
    if match[1]:
        first = int(match[1])
        last = min(int(match[2]), total - 1) if match[2] else total - 1
    else:
        first, last = max(0, total - int(match[2])), total - 1
    return (first, last) if first <= last < total else False


def play(handler, query):
    clip_id = (query.get("id") or [""])[0]
    try:
        found = info(handler.server.engine.root, clip_id)
    except ValueError:
        found = None
    if not found:
        return handler.reply({"error": "ไม่พบคลิป"}, 404)
    file = folder(handler.server.engine.root, clip_id) / CLIP
    total = file.stat().st_size
    span = _ranges(handler.headers.get("Range"), total)
    if span is False:
        handler.send_response(416)
        handler.send_header("Content-Range", f"bytes */{total}")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return None
    first, last = span or (0, total - 1)
    handler.send_response(206 if span else 200)
    handler.send_header("Content-Type", "video/mp4")
    handler.send_header("Accept-Ranges", "bytes")
    handler.send_header("Content-Length", str(last - first + 1))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    if span:
        handler.send_header("Content-Range", f"bytes {first}-{last}/{total}")
    handler.end_headers()
    with file.open("rb") as source:
        source.seek(first)
        left = last - first + 1
        while left:
            piece = source.read(min(CHUNK, left))
            if not piece:
                break
            try:
                handler.wfile.write(piece)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                break       # the player moved on to another range
            left -= len(piece)
    return None


ACTIONS = {}
GETS = {"/api/clip": play}
STREAMS = {"/api/upload": upload}
REFUSALS = {}
