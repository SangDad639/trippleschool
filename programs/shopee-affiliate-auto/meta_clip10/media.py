"""FFmpeg: ตรวจคลิปดิบ วางกราฟิกตลอดคลิป และส่งออก MP4 1080x1920 ยาว 10.0 วินาที

ไม่ยืดภาพ: ขยายแบบรักษาสัดส่วนแล้วตัดขอบ (รับเฉพาะคลิปที่เกือบเป็น 9:16 อยู่แล้ว)
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import NamedTuple

SECONDS = 10
FPS = 30
WIDTH, HEIGHT = 1080, 1920
ASPECT_SLACK = 0.03
RAW_SHORTEST, RAW_LONGEST = 9.0, 11.5
SILENT_DB = -60.0       # เบากว่านี้ทั้งคลิป = ไม่มีเสียงพูด
TAIL_DB = -35.0         # ดังกว่านี้ = ยังมีเสียงพูด/เสียงดังอยู่ในช่วงนั้น
FINAL_SLACK = 1 / FPS + 0.04
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MISSING = "ไม่พบ FFmpeg/FFprobe ติดตั้ง FFmpeg หรือเปิดโปรแกรมรุ่นที่มี FFmpeg มาด้วย"
_VOLUME = re.compile(r"mean_volume:\s*(-?[\d.]+|-inf) dB")


class MediaError(RuntimeError):
    pass


class Tools(NamedTuple):
    ffmpeg: str | None
    ffprobe: str | None


def find_tools(bundled: Path | None = None) -> Tools:
    """สำเนาของโปรแกรมก่อน (bin/ffmpeg) แล้วจึง PATH"""
    def one(name: str) -> str | None:
        own = bundled / f"{name}.exe" if bundled else None
        return str(own) if own and own.is_file() else shutil.which(name)
    return Tools(one("ffmpeg"), one("ffprobe"))


def _run(tool: str | None, args: list, timeout: int = 300) -> subprocess.CompletedProcess:
    if not tool:
        raise MediaError(MISSING)
    try:
        return subprocess.run([tool, *map(str, args)], capture_output=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise MediaError(f"FFmpeg ทำงานเกิน {timeout} วินาที จึงหยุด") from None
    except OSError as exc:
        raise MediaError(f"เปิด FFmpeg ไม่ได้ · {exc}") from exc


def probe(tools: Tools, path: Path) -> dict:
    done = _run(tools.ffprobe, ["-v", "error", "-print_format", "json", "-show_streams", "-show_format", path], 60)
    if done.returncode:
        raise MediaError("อ่านไฟล์สื่อไม่ได้ ไฟล์อาจเสีย")
    try:
        data = json.loads(done.stdout.decode("utf-8", "replace") or "{}")
    except ValueError:
        raise MediaError("อ่านข้อมูลไฟล์สื่อไม่ได้") from None
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    def number(value) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    width, height = (int(video.get("width") or 0), int(video.get("height") or 0)) if video else (0, 0)
    for side in (video or {}).get("side_data_list") or []:
        if abs(int(number(side.get("rotation")))) % 180 == 90:
            width, height = height, width
    total = number((data.get("format") or {}).get("duration"))
    return {"width": width, "height": height, "duration": total, "video": video is not None,
            "audio": audio is not None, "videoDuration": number((video or {}).get("duration")) or total,
            "audioDuration": number((audio or {}).get("duration")) or (total if audio else 0.0)}


def mean_volume(tools: Tools, path: Path, start: float = 0.0, length: float | None = None) -> float:
    args = ["-hide_banner", "-nostats", "-ss", f"{start:.3f}"]
    if length:
        args += ["-t", f"{length:.3f}"]
    args += ["-i", path, "-vn", "-af", "volumedetect", "-f", "null", "-"]
    done = _run(tools.ffmpeg, args, 120)
    if done.returncode:
        raise MediaError("วัดเสียงในคลิปไม่สำเร็จ")
    found = _VOLUME.search(done.stderr.decode("utf-8", "replace"))
    if not found or found[1] == "-inf":
        return -120.0
    return float(found[1])


def raw_review(tools: Tools, raw: Path) -> tuple[dict, list[str], list[str]]:
    """(ข้อมูลไฟล์, เหตุผลที่ใช้ไม่ได้, คำเตือนให้คนฟังตรวจ) ของคลิปดิบจาก Meta"""
    info = probe(tools, raw)
    problems, warnings = [], []
    if not info["video"] or not info["width"]:
        return info, ["ไฟล์จาก Meta ไม่มีภาพวิดีโอ"], warnings
    wanted = WIDTH / HEIGHT
    if abs(info["width"] / info["height"] - wanted) > wanted * ASPECT_SLACK:
        problems.append(f"คลิปที่ได้ไม่ใช่แนวตั้ง 9:16 ({info['width']}x{info['height']}) ไม่ยืดภาพให้")
    if not info["audio"]:
        problems.append("คลิปไม่มีเสียงพูด")
    elif mean_volume(tools, raw) < SILENT_DB:
        problems.append("คลิปเงียบทั้งคลิป ไม่มีเสียงพูด")
    if not RAW_SHORTEST <= info["duration"] <= RAW_LONGEST:
        problems.append(f"คลิปยาว {info['duration']:.1f} วินาที ต้องอยู่ราว 10 วินาที")
    if not problems:
        over = info["duration"] - SECONDS
        if over > 1 / FPS and mean_volume(tools, raw, SECONDS, over) > TAIL_DB:
            problems.append("คลิปดิบยังมีเสียงเกินวินาทีที่ 10 ถ้าตัดจะพูดไม่จบ")
        if mean_volume(tools, raw, 9.3, 0.7) > TAIL_DB:
            warnings.append("ท้ายคลิปยังมีเสียง ฟังตรวจว่าพูดจบครบประโยคและไม่มีเสียงหัวเราะ")
    return info, problems, warnings


def compose(tools: Tools, raw: Path, overlay: Path, out: Path) -> None:
    """วาง overlay (PNG โปร่งใส) ทุกเฟรมบนคลิปดิบ ส่งออก 10.0 วินาทีพอดี คลิปดิบไม่ถูกแก้"""
    graph = (
        f"[0:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={WIDTH}:{HEIGHT},setsar=1,fps={FPS},tpad=stop_mode=clone:stop_duration=2[base];"
        f"[1:v]scale={WIDTH}:{HEIGHT},format=rgba[over];"
        "[base][over]overlay=0:0:format=auto,format=yuv420p[v];"
        "[0:a]aresample=44100,apad[a]"
    )
    part = out.with_name(out.stem + ".part.mp4")
    common = ["-y", "-v", "error", "-i", raw, "-i", overlay, "-filter_complex", graph, "-map", "[v]",
              "-map", "[a]", "-t", SECONDS, "-frames:v", SECONDS * FPS, "-ac", 2, "-c:a", "aac", "-b:a", "128k",
              "-map_metadata", "-1", "-movflags", "+faststart"]
    said = ""
    try:
        for encoder in (["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"], ["-c:v", "h264_mf", "-b:v", "8M"]):
            done = _run(tools.ffmpeg, [*common, *encoder, part], 600)
            if not done.returncode and part.is_file() and part.stat().st_size:
                os.replace(part, out)
                return
            said = done.stderr.decode("utf-8", "replace")[-300:]
        raise MediaError("วางข้อความลงคลิปไม่สำเร็จ · " + said.strip())
    finally:
        part.unlink(missing_ok=True)


def final_problems(info: dict) -> list[str]:
    problems = []
    if not info["video"] or (info["width"], info["height"]) != (WIDTH, HEIGHT):
        problems.append("ไฟล์ผลลัพธ์ไม่ใช่ 1080x1920")
    if not info["audio"]:
        problems.append("ไฟล์ผลลัพธ์ไม่มีเสียง")
    if abs(info["videoDuration"] - SECONDS) > FINAL_SLACK or abs(info["duration"] - SECONDS) > FINAL_SLACK + 0.03:
        problems.append(f"ไฟล์ผลลัพธ์ยาว {info['duration']:.2f} วินาที ไม่ใช่ 10 วินาที")
    return problems
