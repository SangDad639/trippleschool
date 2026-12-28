"""Save and render a cinematic montage over one continuous section of a finished MV."""
import filecmp
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote

import hook
import cinematic_plan
import modes
import outputs
import reviews
import statusio
import wave_peaks
from timeline_ops import FPS

SECONDS = cinematic_plan.FRAMES / FPS
MIN_FRAMES = 5 * FPS
MAX_FRAMES = 30 * FPS
MAX_SHOTS = 32
NUMBERED = re.compile(r"ทีเซอร์-(\d{2,})\.mp4")
TITLE_STYLES = ("metal", "footage", "none")
TITLE_LANGUAGES = ("auto", "th", "en", "both", "custom")


def source(d):
    job = statusio.read(d / "job.json", {})
    status = statusio.read(d / "status.json", {})
    if status.get("state") != "done" or modes.of(job)["kind"] != "video":
        raise reviews.Blocked("เลือก MV ที่เสร็จแล้วเพื่อทำทีเซอร์")
    return outputs.film_of(d)


def available(d):
    try:
        source(d)
        return True
    except (reviews.Blocked, FileNotFoundError):
        return False


def version(film):
    info = film.stat()
    return f"{film.name}:{info.st_mtime_ns}:{info.st_size}"


def timing(total):
    total_frames = cinematic_plan.source_frame_count(total)
    if total_frames < 1:
        raise reviews.Blocked("อ่านความยาวของ MV ต้นฉบับไม่ได้")
    return total_frames, min(total_frames, cinematic_plan.FRAMES)


def integer(value, first, last):
    if type(value) is not int or not first <= value <= last:
        raise reviews.Blocked("ตำแหน่งเฟรมของทีเซอร์ไม่ถูกต้อง")
    return value


def duration_limits(total_frames):
    return min(total_frames, MIN_FRAMES), min(total_frames, MAX_FRAMES)


def duration_frames(value, total_frames):
    first, last = duration_limits(total_frames)
    if type(value) is not int or not first <= value <= last:
        raise reviews.Blocked("ความยาวทีเซอร์ต้องอยู่ระหว่าง 5–30 วินาที และไม่เกินความยาว MV")
    return value


def validate(plan, total):
    """Check half-open source and destination ranges, preserving only the editing fields."""
    if not isinstance(plan, dict) or not isinstance(plan.get("shots"), list):
        raise reviews.Blocked("แผนทีเซอร์ไม่สมบูรณ์ กรุณาเปิดร่างใหม่")
    total_frames, _ = timing(total)
    frames = duration_frames(plan.get("frames"), total_frames)
    start = integer(plan.get("startFrame"), 0, total_frames - frames)
    title_at = cinematic_plan.picture_end(frames)
    integer(plan.get("titleFrame"), title_at, title_at)
    shots, at = [], 0
    if len(plan["shots"]) > MAX_SHOTS:
        raise reviews.Blocked("จำนวนช็อตในร่างเกินที่รองรับ")
    for shot in plan["shots"]:
        if not isinstance(shot, dict) or type(shot.get("locked")) is not bool:
            raise reviews.Blocked("ข้อมูลช็อตไม่ครบ กรุณาเปิดร่างใหม่")
        integer(shot.get("frame"), at, at)
        end = integer(shot.get("end"), at + 1, title_at)
        source_frame = integer(shot.get("source"), 0, total_frames - (end - at))
        shots.append({"frame": at, "end": end, "source": source_frame, "locked": shot["locked"]})
        at = end
    if at != title_at:
        raise reviews.Blocked("ภาพในร่างไม่ต่อเนื่องจนถึงไตเติล")
    return {"startFrame": start, "frames": frames, "titleFrame": title_at, "shots": shots}


def checked_source(d, expected):
    film = source(d)
    if version(film) != expected:
        raise reviews.Blocked("MV ต้นฉบับเปลี่ยนแล้ว กรุณาเปิดหน้าตัดทีเซอร์ใหม่")
    return film


def draft_file(d):
    return d / "edit/cinematic-teaser.json"


def load_draft(d, original, total, defaults):
    try:
        saved = statusio.read(draft_file(d), {})
        if saved.get("source") == original:
            return {"plan": validate(saved.get("plan"), total),
                    **title_settings(saved, timing(total)[0], defaults, migrate=True)}
    except (TypeError, AttributeError, ValueError, reviews.Blocked):
        pass
    return None


def save_draft(d, args):
    film = checked_source(d, args.get("source"))
    total = outputs._probe(film)[2]
    path = draft_file(d)
    snapshot = {"source": args["source"], "plan": validate(args.get("plan"), total),
                **title_settings(args, timing(total)[0])}
    path.parent.mkdir(parents=True, exist_ok=True)
    with statusio.lock(path):
        checked_source(d, args["source"])
        statusio.write(path, snapshot)
    return snapshot


def suggest_start(d, total, seconds=SECONDS):
    """Prefer a complete vocal phrase inside the first hook, with room for the audio tail."""
    if total <= seconds:
        return 0
    windows = hook.windows(d, total)
    anchor, reason = windows[0] if windows else ((total * .4, total), "middle")
    start = min(anchor[0], total - seconds)
    lines = hook._read(d / "song/lines.json", [])
    if not lines or reason == "middle":
        return round(start, 3)
    candidates = []
    for i, line in enumerate(lines):
        onset = line["start"]
        if not start - 1 <= onset <= min(start + 12, total - seconds + .1):
            continue
        previous = lines[i - 1]["end"] if i else 0
        at = max(0, onset - min(.16, max(0, onset - previous) / 2))
        at = min(at, total - seconds)
        end = at + seconds
        # A short overlap with the next line can disappear under the final fade.
        cut = any(row["start"] < end - .7 and row["end"] > end - .08 for row in lines)
        candidates.append((cut, abs(at - start), at))
    return round(min(candidates)[2] if candidates else start, 3)


def audible(film, start, end):
    peaks = wave_peaks.of(film)
    rate = wave_peaks.PER_SECOND
    return any(peaks[int(start * rate):round(end * rate)])


def folder(d):
    return d / "final/teasers"


def files(d):
    return sorted((p for p in folder(d).glob("*.mp4") if p.is_file() and NUMBERED.fullmatch(p.name)),
                  key=lambda p: int(NUMBERED.fullmatch(p.name)[1]), reverse=True)


def text(value):
    if not isinstance(value, str) or len(value) > 80 or "\r" in value or "\n" in value:
        raise reviews.Blocked("ข้อความทีเซอร์ต้องอยู่ในบรรทัดเดียวและไม่เกิน 80 ตัวอักษร")
    return value.strip()


def _name(value):
    return " ".join(value.split())[:80] if isinstance(value, str) else ""


def _script(name):
    if re.search(r"[\u0e00-\u0e7f]", name):
        return "th"
    if re.search(r"[a-zA-Z]", name) and all(ord(char) < 0x250 or not char.isalpha() for char in name):
        return "en"
    return ""


def title_defaults(d, doc):
    job = statusio.read(d / "job.json", {})
    status = statusio.read(d / "status.json", {})
    song, track_title = job.get("song") or {}, ""
    try:
        meta = statusio.read(d / "song/suno.json", {})
        tracks = [item for run in meta.get("runs", []) for item in run.get("tracks", [])]
        tracks.extend(meta.get("tracks", []))
        picked = (status.get("song") or {}).get("url")
        filename = Path(unquote(picked.split("?", 1)[0])).name if isinstance(picked, str) else ""
        entries = [item for item in tracks if isinstance(item, dict)]
        known = {_name(item.get("title")) for item in entries
                 if not filename or filename == "song.mp3" or item.get("file") == filename}
        known.discard("")
        if len(known) > 1 and (d / "song/song.mp3").is_file():
            chosen = d / "song/song.mp3"
            candidates = {item["file"]: _name(item.get("title")) for item in entries
                          if isinstance(item.get("file"), str) and re.fullmatch(r"song_\d+\.mp3", item["file"])}
            known = {name for file, name in candidates.items() if name and (chosen.parent / file).is_file()
                     and filecmp.cmp(chosen, chosen.parent / file, shallow=False)}
        if len(known) == 1:
            track_title = known.pop()
    except (AttributeError, TypeError, ValueError, OSError):
        pass
    name = next(filter(None, map(_name, (song.get("title"), track_title, doc["title"]))), "")
    return {"title": name, "projectTitle": _name(job.get("title") or status.get("title")),
            "thaiTitle": name if _script(name) == "th" else "",
            "englishTitle": name if _script(name) == "en" else ""}


def title_settings(args, total_frames, defaults=None, *, migrate=False):
    style = args.get("titleStyle", "metal")
    language = args.get("titleLanguage", "auto")
    if style not in TITLE_STYLES or language not in TITLE_LANGUAGES:
        raise reviews.Blocked("รูปแบบหรือภาษาของไตเติลไม่ถูกต้อง")
    name = text(args.get("title", ""))
    closing = text(args.get("closing", ""))
    defaults = defaults or {}
    if migrate and "titleStyle" not in args and name and name == defaults.get("projectTitle"):
        name = defaults["title"] or name
    thai = text(args.get("thaiTitle", defaults.get("thaiTitle", "")))
    english = text(args.get("englishTitle", defaults.get("englishTitle", "")))
    custom = text(args.get("customTitle", name))
    plate = args.get("titleSourceFrame")
    if plate is not None:
        integer(plate, 0, total_frames - 1)
    return {"title": name, "closing": closing, "titleStyle": style, "titleLanguage": language,
            "thaiTitle": thai, "englishTitle": english, "customTitle": custom, "titleSourceFrame": plate}


def display_titles(settings):
    language = settings["titleLanguage"]
    if language == "both":
        return settings["englishTitle"], settings["thaiTitle"]
    field = {"auto": "title", "en": "englishTitle", "th": "thaiTitle", "custom": "customTitle"}[language]
    return settings[field], ""


def work(d, args, report, *, preview=False):
    import cinematic_render
    original = args.get("source")
    film = checked_source(d, original)
    total = outputs._probe(film)[2]
    plan = validate(args.get("plan"), total)
    start = plan["startFrame"] / FPS
    if not audible(film, start, start + plan["frames"] / FPS):
        raise reviews.Blocked("ช่วงนี้ไม่มีเสียงเพลง ลองเลื่อนช่วงตัดหรือเลือก MV ที่มีเสียง")
    settings = title_settings(args, timing(total)[0])
    title, secondary = display_titles(settings)
    if settings["titleStyle"] != "none" and settings["titleLanguage"] != "auto":
        if not title or (settings["titleLanguage"] == "both" and not secondary):
            raise reviews.Blocked("กรอกชื่อเพลงให้ครบตามภาษาที่เลือก")
    target_dir = d / "edit" if preview else folder(d)
    target_dir.mkdir(parents=True, exist_ok=True)
    report(0, "กำลังเตรียมตัวอย่าง" if preview else "กำลังส่งออกทีเซอร์")
    with statusio.lock(target_dir / "teaser"), tempfile.TemporaryDirectory(prefix="_", dir=target_dir) as temp:
        made = Path(temp) / "teaser.mp4"
        cinematic_render.render(film, plan, title, settings["closing"], made, report,
                                style=settings["titleStyle"], secondary=secondary,
                                plate=settings["titleSourceFrame"], source_frames=timing(total)[0])
        if version(source(d)) != original:
            raise reviews.Blocked("MV ต้นฉบับเปลี่ยนระหว่างตัด กรุณาเปิดหน้าตัดทีเซอร์ใหม่")
        existing = files(d) if not preview else []
        number = int(NUMBERED.fullmatch(existing[0].name)[1]) + 1 if existing else 1
        target = target_dir / ("teaser-preview.mp4" if preview else f"ทีเซอร์-{number:02d}.mp4")
        made.replace(target)
    return {"files": [target]}


def preview(d, args, report):
    return work(d, args, report, preview=True)
