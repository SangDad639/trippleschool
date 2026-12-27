"""ส่งไฟล์ของสตูดิโอผ่าน BaseHTTPRequestHandler ของโปรแกรม (ตรวจ Host/สิทธิ์ก่อนเรียกเสมอ)"""
from __future__ import annotations

from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
STATIC = {"ui.js": "text/javascript; charset=utf-8", "ui.css": "text/css; charset=utf-8"}
_RANGE = re.compile(r"bytes=(\d*)-(\d*)$")


def static(name: str) -> tuple[bytes, str] | None:
    mime = STATIC.get(name)
    return ((HERE / name).read_bytes(), mime) if mime else None


def send_bytes(handler, raw: bytes, mime: str, status: int = 200, extra: dict | None = None) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", mime)
    handler.send_header("Content-Length", str(len(raw)))
    handler.send_header("X-Content-Type-Options", "nosniff")
    for key, value in {"Cache-Control": "no-store", **(extra or {})}.items():
        handler.send_header(key, value)
    handler.end_headers()
    try:
        handler.wfile.write(raw)
    except ConnectionError:
        pass        # ตัวเล่นวิดีโอย้ายไปช่วงอื่น หรือปิดหน้าไปแล้ว


def _span(header: str | None, size: int):
    """(start, end) · None = ส่งทั้งไฟล์ · False = ช่วงผิด"""
    found = _RANGE.match(header or "")
    if not found or found[1] == found[2] == "":
        return None
    if found[1] == "":
        start, end = max(0, size - int(found[2])), size - 1
    else:
        start = int(found[1])
        end = min(int(found[2]), size - 1) if found[2] else size - 1
    return (start, end) if 0 <= start <= end < size else False


def send_file(handler, path: Path, mime: str, download: str | None = None) -> None:
    size = path.stat().st_size
    span = _span(handler.headers.get("Range"), size)
    if span is False:
        return send_bytes(handler, b"", mime, 416, {"Content-Range": f"bytes */{size}"})
    extra = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-store"}
    if download:
        extra["Content-Disposition"] = f'attachment; filename="{download}"'
    with open(path, "rb") as file:
        if span:
            start, end = span
            file.seek(start)
            extra["Content-Range"] = f"bytes {start}-{end}/{size}"
            return send_bytes(handler, file.read(end - start + 1), mime, 206, extra)
        return send_bytes(handler, file.read(), mime, 200, extra)
