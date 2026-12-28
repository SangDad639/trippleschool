"""What the lyric, export, promotion, check and new-song tabs of the storyboard page ask for (see editor_api.py).

Everything here is made on this computer or written down for the AI to do; nothing in this file sends work to KIE.
"""
import base64
from functools import lru_cache
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import quote

import cinematic_plan
import local_jobs
import lyric_edit
import lyric_files
import outputs
import processutil as subprocess
import promo
import quality
import release_pack
import reviews
import statusio
import storyboard
import teaser
import timeline_file
import wave_peaks

SHOWN = {".mp4", ".jpg", ".zip", ".txt", ".srt", ".lrc", ".ass", ".xml", ".edl", ".csv", ".ics"}
FOLDERS = ("final/exports", "final/release", "final/lyrics", "final/timeline", "final/teasers")


def _bad():
    return reviews.Blocked("คำสั่งไม่ถูกต้อง กรุณาโหลดหน้าใหม่")


def _entry(d, path):
    rel = path.relative_to(Path(d)).as_posix()
    st = path.stat()
    return {"name": path.name, "folder": rel.rsplit("/", 1)[0], "url": f"/projects/{quote(Path(d).name)}/{quote(rel)}?v={int(st.st_mtime)}", "size": st.st_size, "at": int(st.st_mtime)}


def _seconds(d):
    import clips
    song = Path(d) / "song/song.mp3"
    return clips.duration(song) if song.exists() else 0


def wave(d, query):
    return {"per": wave_peaks.PER_SECOND, "peaks": wave_peaks.of(Path(d) / "song/song.mp3")}


def teaser_info(d, query):
    film = teaser.source(d)
    total = outputs._probe(film)[2]
    total_frames, frames = teaser.timing(total)
    shortest, longest = teaser.duration_limits(total_frames)
    original = teaser.version(film)
    doc = release_pack.load(d)
    titles = teaser.title_defaults(d, doc)
    when = f"ปล่อย {release_pack.thai_date(doc['date'])}" if doc["date"] else ""
    return {"source": original, "film": _entry(d, film), "total": total,
            "totalFrames": total_frames, "frames": frames, "duration": frames / teaser.FPS,
            "minFrames": shortest, "maxFrames": longest,
            "start": teaser.suggest_start(d, total), "draft": teaser.load_draft(d, original, total, titles),
            **{key: titles[key] for key in ("title", "thaiTitle", "englishTitle")},
            "closing": doc["closing"] or when, "files": teaser_files(d)}


def teaser_plan(d, query):
    version = query.get("source", [None])[0]
    film = teaser.checked_source(d, version)
    total = outputs._probe(film)[2]
    total_frames, frames = teaser.timing(total)
    asked = query.get("startFrame", [None])[0]
    length = query.get("frames", [None])[0]
    try:
        if length is not None:
            frames = teaser.duration_frames(int(length), total_frames)
        start = int(asked) if asked is not None else min(
            total_frames - frames, round(teaser.suggest_start(d, total, frames / teaser.FPS) * teaser.FPS))
    except (ValueError, TypeError):
        raise _bad() from None
    teaser.integer(start, 0, total_frames - frames)
    built = cinematic_plan.build(d, film, total, start, version, frames)
    teaser.checked_source(d, version)
    return {"plan": teaser.validate(built, total), "candidates": built["candidates"], "warning": built["warning"]}


def teaser_save(d, body):
    teaser.save_draft(d, body)
    return {"ok": True}


THUMBS = BoundedSemaphore(3)


@lru_cache(maxsize=256)
def _thumbnail(film, version, frame):
    with THUMBS:
        try:
            result = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{frame / teaser.FPS:.6f}",
                                     "-threads", "1", "-i", str(film), "-an", "-filter_threads", "1",
                                     "-vf", "scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2",
                                     "-frames:v", "1", "-c:v", "mjpeg", "-f", "image2pipe", "-"],
                                    capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise reviews.Blocked("สร้างภาพตัวอย่างช็อตไม่ได้") from exc
    if result.returncode or not result.stdout:
        raise reviews.Blocked("สร้างภาพตัวอย่างช็อตไม่ได้")
    return "data:image/jpeg;base64," + base64.b64encode(result.stdout).decode("ascii")


def teaser_thumb(d, query):
    version = query.get("source", [None])[0]
    film = teaser.checked_source(d, version)
    total_frames, _ = teaser.timing(outputs._probe(film)[2])
    try:
        frame = int(query.get("frame", [""])[0])
    except (ValueError, TypeError):
        raise _bad() from None
    return {"url": _thumbnail(film, version, teaser.integer(frame, 0, total_frames - 1))}


def teaser_files(d):
    return [_entry(d, p) for p in teaser.files(d)]


def teaser_wave(d, query):
    film = teaser.checked_source(d, query.get("source", [None])[0])
    peaks = wave_peaks.of(film)
    step = max(1, (len(peaks) + 499) // 500)
    try:
        data = statusio.read(d / "work/beatmap.json", {})
    except (OSError, ValueError):
        data = {}
    beats = data.get("beats") if isinstance(data, dict) else None
    beats = beats if isinstance(beats, list) else []
    return {"peaks": [max(peaks[i:i + step]) for i in range(0, len(peaks), step)],
            "beatFrames": [round(t * teaser.FPS) for t in beats if type(t) in (int, float) and 0 <= t < 86400]}


# ---------- words ----------

def _shown(d, doc):
    total = _seconds(d)
    return {"rev": doc["rev"], "lines": doc["lines"], "style": doc["style"], "names": doc["names"], "canUndo": bool(doc["back"]), "total": total,
            "presets": [{"id": k, "name": p["name"]} for k, p in lyric_files.PRESETS.items()], "checks": lyric_edit.check(doc["lines"], total or 1e9, doc["names"])}


def lyrics(d, query):
    return _shown(d, lyric_edit.load(d))


def _rev(body):
    if type(body.get("rev")) is not int:
        raise _bad()
    return body["rev"]


def lyrics_save(d, body):
    return _shown(d, lyric_edit.save(d, rev=_rev(body), lines=body.get("lines"), style=body.get("style"), names=body.get("names")))


def lyrics_undo(d, body):
    return _shown(d, lyric_edit.undo(d, rev=_rev(body)))


def lyrics_original(d, body):
    """The owner's own text laid on the times that were heard. Not saved: the page shows it first."""
    text = body.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 20000:
        raise reviews.Blocked("วางเนื้อเพลงต้นฉบับก่อน")
    return lyric_edit.use_original(lyric_edit.load(d)["lines"], text)


def lyrics_look(d, body):
    """A real picture of the letters at one moment."""
    at = body.get("at")
    if type(at) not in (int, float) or not 0 <= at <= 36000:
        raise _bad()
    image = lyric_files.look(d, lyric_edit._style(body.get("style")), at, vertical=body.get("vertical") is True)
    return {"image": "data:image/jpeg;base64," + base64.b64encode(image).decode()}


def lyrics_export(d, body):
    return {"files": [_entry(d, p) for p in lyric_files.export(d).values()]}


# ---------- finished files ----------

def _files(d):
    found = [p for folder in FOLDERS for p in (Path(d) / folder).glob("*") if p.is_file() and p.suffix in SHOWN and not p.name.startswith(".")]
    found += [p for p in (Path(d) / "final/mv_sub.mp4", Path(d) / "final/hook.mp4") if p.exists()]
    return [_entry(d, p) for p in sorted(found, key=lambda p: -p.stat().st_mtime)]


def _pictures(d):
    return [{"path": p.relative_to(d).as_posix(), **_entry(d, p)} for folder in ("locations", "cast") for p in sorted((Path(d) / "design" / folder).glob("*"))
            if p.suffix.lower() in storyboard.PICTURES]


def _film(d):
    """Why nothing can be made from the film yet, "" when it is ready."""
    import outputs
    try:
        outputs.film_of(d)
        return ""
    except reviews.Blocked as e:
        return str(e)


def _aspect(d):
    path = Path(d) / "job.json"
    return ((statusio.read(path) if path.exists() else {}).get("style") or {}).get("aspect") or "16:9"


def release(d, query):
    """`best` = the catchiest 15 and 30 seconds, to start a clip from."""
    total = _seconds(d)
    return {**release_pack.load(d), **release_pack.offer(d), "aspect": _aspect(d), "work": local_jobs.current(d), "files": _files(d), "film": _film(d), "pictures": _pictures(Path(d)), "total": total,
            "best": [release_pack._window(d, n, total) for n in (15, 30)] if total else []}


def release_save(d, body):
    release_pack.save(d, rev=_rev(body), changes=body.get("changes"))
    return release(d, {})


def _click(body):
    request = body.get("request")
    if not isinstance(request, str) or not 0 < len(request) <= 80:
        raise _bad()
    return request


def release_extra(d, body):
    """A new picture by the AI for the price that was shown."""
    import editor_api
    offered = {e["id"]: e for e in release_pack.offer(d)["extras"]}.get(body.get("id"))
    if not offered or body.get("credits") != offered["credits"]:
        raise reviews.Blocked("ราคาเปลี่ยนแล้ว กรุณาดูราคาใหม่ก่อนสั่ง")
    price = "คิดราคาตามโมเดลภาพของงาน บอกราคาก่อนทำ" if offered["credits"] is None else f"ไม่เกิน {offered['credits']} เครดิต"
    editor_api._tell_ai(d, "cover_ai", f"{offered['name']} · {price}", _click(body))
    return {"ok": True}


def release_texts(d, body):
    import editor_api
    editor_api._tell_ai(d, "captions", "", _click(body))
    return {"ok": True}


def work(d, query):
    return {"work": local_jobs.current(d)}


def work_start(d, body):
    return {"work": local_jobs.start(d, body.get("kind"), body.get("args"))}


def timeline_export(d, body):
    made = timeline_file.write(d)
    return {"files": [_entry(d, p) for p in made["files"]], "notes": made["notes"]}


# ---------- promotion, checks, another master ----------

def calendar(d, query):
    return promo.calendar(d)


def calendar_export(d, body):
    return {"files": [_entry(d, p) for p in promo.export(d).values()]}


def checks(d, query):
    return {**quality.report(d), "work": local_jobs.current(d)}


def checks_ignore(d, body):
    quality.ignore(d, body.get("id"), body.get("on"))
    return checks(d, {})


def checks_look(d, body):
    """Ask the AI to look at the pictures. It writes down what it sees and makes nothing new."""
    import editor_api
    if quality.report(d)["at"] is None:
        raise reviews.Blocked("กดตรวจในเครื่องก่อน แล้วค่อยให้ AI ดูภาพ")
    editor_api._tell_ai(d, "inspect", "ดูภาพแล้วจดสิ่งที่เห็น ไม่สร้างอะไรใหม่", _click(body))
    return {"ok": True}


def master(d, query):
    import new_master
    path = new_master.file_of(d)
    return {"found": statusio.read(path) if path.exists() else None, "work": local_jobs.current(d)}


GETS = {"wave": wave, "lyrics": lyrics, "release": release, "work": work, "promo": calendar, "quality": checks, "master": master,
        "teaser": teaser_info, "teaser/plan": teaser_plan, "teaser/wave": teaser_wave, "teaser/thumb": teaser_thumb}
POSTS = {"lyrics": lyrics_save, "lyrics/undo": lyrics_undo, "lyrics/original": lyrics_original, "lyrics/look": lyrics_look, "lyrics/export": lyrics_export,
         "release": release_save, "release/extra": release_extra, "release/texts": release_texts, "work": work_start, "timeline/export": timeline_export,
         "promo/export": calendar_export, "quality/ignore": checks_ignore, "quality/look": checks_look, "teaser/draft": teaser_save}
