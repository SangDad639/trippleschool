"""Draft a 24 fps montage from the finished video without changing the audio."""

import math
import re
from pathlib import Path
from statistics import median

import processutil as subprocess
import statusio
from timeline_ops import FPS

FRAMES = 20 * FPS
TITLE_FRAMES = 92
CACHE_VERSION = 1
SCENE_THRESHOLD = .15
MIN_SCENE = 10
MAX_CANDIDATES = 120
PACE = (0, 28, 63, 97, 132, 159, 226, 251, 268, 285, 319, 354, 388)
SOURCE_POSITIONS = (.51, .09, .22, .37, .72, .52, .43, .64, .74, .91, .80, .67)
FRAME_LOG = re.compile(r"\bpts:\s*(\d+).*?mean:\[(\d+).*?stdev:\[([\d.]+)")
SCENE_LOG = re.compile(r"lavfi\.scene_score=([\d.]+)")
BLACK_LOG = re.compile(r"black_start:([\d.]+)\s+black_end:([\d.]+)")


def source_frame_count(seconds):
    """Only whole frames that fit in the source clock, allowing probe rounding."""
    return max(0, math.floor(seconds * FPS + .0001))


def picture_end(frames):
    """The first frame of the end title, with space for footage in short titles."""
    return frames - min(TITLE_FRAMES, max(1, frames // 3)) if frames else 0


def _read(path, default):
    try:
        return statusio.read(path, default)
    except (OSError, ValueError):
        return default


def _separate(start, end, spans):
    """Intervals left after removing black video or vocal phrases."""
    cursor = start
    for a, b in spans:
        if b <= cursor:
            continue
        if a >= end:
            break
        if a > cursor:
            yield cursor, a
        cursor = max(cursor, b)
    if cursor < end:
        yield cursor, end


def _scan_log(log, frames):
    score = 0.0
    samples, edges, black = [], [(0, 1.0)], []
    for line in log.splitlines():
        if found := SCENE_LOG.search(line):
            score = float(found[1])
        if found := BLACK_LOG.search(line):
            black.append((round(float(found[1]) * FPS), round(float(found[2]) * FPS)))
        if found := FRAME_LOG.search(line):
            frame, brightness, contrast = int(found[1]), int(found[2]), float(found[3])
            if not 0 <= frame < frames:
                continue
            samples.append((frame, brightness, contrast))
            if score > SCENE_THRESHOLD:
                if frame - edges[-1][0] >= MIN_SCENE:
                    edges.append((frame, score))
                elif score > edges[-1][1]:
                    edges[-1] = frame, score
            score = 0.0
    edges.append((frames, 1.0))
    black.sort()

    candidates = []
    for (a, _), (b, _) in zip(edges, edges[1:]):
        for start, end in _separate(a, b, black):
            levels = [(mean, dev) for frame, mean, dev in samples if start <= frame < end]
            if end - start < MIN_SCENE or not levels:
                continue
            mean, contrast = (median(values) for values in zip(*levels))
            if (mean < 26 and contrast < 13) or (mean > 236 and contrast < 12):
                continue
            # Contrast is a small preference. Darkly lit scenes can still have readable detail.
            candidates.append([start, end, min(1.0, contrast / 50)])
    if len(candidates) > MAX_CANDIDATES:
        return [candidates[i * len(candidates) // MAX_CANDIDATES] for i in range(MAX_CANDIDATES)]
    return candidates


def _scan(film, frames):
    # Compare consecutive frames at reduced size and record sparse quality samples in the same pass.
    graph = ("fps=fps=24:start_time=0,scale=160:-2,format=yuv420p,"
             "blackdetect=d=0.1:pix_th=0.1:pic_th=0.98,"
             "select='gt(scene,0.15)+not(mod(n,12))',metadata=print:key=lavfi.scene_score,showinfo")
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "info", "-i", str(film),
         "-map", "0:v:0", "-an", "-sn", "-dn", "-vf", graph, "-fps_mode", "passthrough", "-f", "null", "-"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, encoding="utf-8", errors="replace", timeout=90,
    )
    if result.returncode:
        return None
    return _scan_log(result.stderr, frames)


def _analysis(d, film, frames, version):
    path = d / "edit" / "cinematic-scenes.json"
    key = [CACHE_VERSION, version, frames]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with statusio.lock(path):
            saved = _read(path, {})
            if isinstance(saved, dict) and saved.get("key") == key:
                entries = saved.get("shots")
                if isinstance(entries, list) and all(
                    isinstance(entry, list) and len(entry) == 3 and type(entry[0]) is int and type(entry[1]) is int
                    and 0 <= entry[0] < entry[1] <= frames and type(entry[2]) in (int, float)
                    and 0 <= entry[2] <= 1 for entry in entries
                ):
                    return entries
            shots = _scan(film, frames)
            if shots is not None:
                try:
                    statusio.write(path, {"key": key, "shots": shots})
                except OSError:
                    pass
            return shots
    except (OSError, subprocess.TimeoutExpired):
        return None


def _beats(d, audio_frame, end):
    data = _read(d / "work" / "beatmap.json", {})
    if not isinstance(data, dict):
        return []
    times = data.get("beats")
    if not isinstance(times, list):
        return []
    positions = (round(t * FPS) - audio_frame for t in times if type(t) in (int, float) and math.isfinite(t))
    return sorted({frame for frame in positions if 0 < frame < end})


def _vocals(d, frames):
    data = _read(d / "song" / "lines.json", [])
    spans = []
    for line in data if isinstance(data, list) else []:
        if not isinstance(line, dict):
            continue
        start, end = line.get("start"), line.get("end")
        if not all(type(t) in (int, float) and math.isfinite(t) for t in (start, end)):
            continue
        start = max(0, round(start * FPS) - 2)
        end = min(frames, round(end * FPS) + 2)
        if end > start:
            spans.append((start, end))
    return sorted(spans)


def _cut_points(end, count, beats):
    if count == 1:
        return [0, end]
    slots = [0]
    gap = max(1, min(10, end // count))
    for i in range(1, count):
        position = i * (len(PACE) - 1) / count
        lo = math.floor(position)
        weight = position - lo
        target = round(end * (PACE[lo] * (1 - weight) + PACE[lo + 1] * weight) / PACE[-1])
        minimum, maximum = slots[-1] + gap, end - gap * (count - i)
        target = max(minimum, min(maximum, target))
        nearby = [beat for beat in beats if minimum <= beat <= maximum and abs(beat - target) <= 5]
        slots.append(min(nearby, key=lambda beat: abs(beat - target), default=target))
    return slots + [end]


def _choose(candidates, start, end, index, count, aligned, frames, vocals, previous, used):
    duration = end - start
    if index == count - 2 and any(a <= aligned and aligned + duration <= b for a, b, _ in candidates):
        return (aligned, True, False)

    role = round(index * (len(SOURCE_POSITIONS) - 1) / max(1, count - 1))
    target = SOURCE_POSITIONS[role] * frames
    offers = []
    for a, b, quality in candidates:
        if b - a < duration or a in used:
            continue
        source = (a + b - duration) // 2
        pauses = [(left, right) for left, right in _separate(a, b, vocals) if right - left >= duration]
        if pauses:
            left, right = min(pauses, key=lambda span: abs(sum(span) / 2 - source))
            source = max(left, min(right - duration, source))
        may_show_vocals = bool(vocals and not pauses and source != aligned)
        score = quality * .25 - abs(source - target) / frames
        if may_show_vocals:
            score -= .8
        if previous is not None and abs(source - previous) < FPS * 3:
            score -= .45
        if source > .95 * frames:
            score -= .6
        offers.append((score, source, a, may_show_vocals))
    if not offers:
        return (aligned, True, False)
    _, source, scene, may_show_vocals = max(offers)
    used.add(scene)
    return (source, source == aligned, may_show_vocals)


def build(d, film, total, audio_frame, version, duration=None):
    """Return the suggested visual cuts and source options on the same 24 fps clock."""
    d = Path(d)
    frames = source_frame_count(total)
    duration = min(frames, FRAMES if duration is None else duration)
    title = picture_end(duration)
    start = max(0, min(audio_frame, frames - duration))
    plan = {"startFrame": start, "frames": duration, "titleFrame": title,
            "shots": [], "candidates": [], "warning": ""}
    if not title:
        return plan

    analysis = _analysis(d, film, frames, version)
    candidates = analysis or []
    plan["candidates"] = [{"source": a, "end": b} for a, b, _ in candidates]
    planned = max(2, round(12 * title / PACE[-1]))
    count = min(len(candidates), planned, max(1, title // 12))
    if count < 2:
        plan["shots"] = [{"frame": 0, "end": title, "source": start, "locked": True}]
        if analysis is None:
            plan["warning"] = "ตรวจรอยตัดของ MV ไม่สำเร็จ ร่างนี้ใช้ภาพต่อเนื่องจากช่วงเสียงเดิม"
        else:
            plan["warning"] = "พบช็อตที่ใช้ตัดสลับไม่พอ ร่างนี้ใช้ภาพต่อเนื่องจากช่วงเสียงเดิม"
        return plan

    points = _cut_points(title, count, _beats(d, start, title))
    vocals = _vocals(d, frames)
    previous, used, moved, review_lips = None, set(), 0, not vocals
    for index, (a, b) in enumerate(zip(points, points[1:])):
        source, locked, may_show_vocals = _choose(candidates, a, b, index, count, start + a, frames, vocals, previous, used)
        previous = source
        moved += not locked
        review_lips = review_lips or may_show_vocals
        row = {"frame": a, "end": b, "source": source, "locked": locked}
        # Adjacent ranges that continue at their original time are one visual section.
        if plan["shots"] and locked and plan["shots"][-1]["locked"]:
            plan["shots"][-1]["end"] = b
        else:
            plan["shots"].append(row)
    if moved < min(2, planned - 1) or len(plan["shots"]) < min(8, planned):
        plan["warning"] = "ช็อตที่ใช้ตัดสลับได้มีจำกัด ลองเปลี่ยนภาพจากรายการช็อต"
    if review_lips and moved:
        if plan["warning"]:
            plan["warning"] += " "
        plan["warning"] += "ตรวจปากร้องในช็อตที่ย้ายเวลาก่อนส่งออก"
    return plan
