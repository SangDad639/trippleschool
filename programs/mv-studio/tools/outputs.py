"""Finished files made on this computer from what is already there. No KIE credits, the originals are only read.

  sub         the MV with the words of the Lyric Studio
  clip        a part of the MV in any shape (9:16, 1:1, 4:5, 16:9), with or without words, title and end card
  canvas      a silent 3-8 s loop (9:16)
  lyric       Lyric Video: the words on one picture or on the film
  visualizer  the song as moving bars on one picture
  review      a smaller copy for the customer: the number and the time of every shot on it, no prices

  py outputs.py <kind> . [key=value ...]     e.g.  outputs.py clip . shape=9:16 start=42 end=57 lyrics=true
"""
import json
import math
import re
import sys
import tempfile
from pathlib import Path

import entitlement
import framing
import lyric_edit
import lyric_files
import modes
import paths
import processutil as subprocess
import reviews
import statusio
import timeline
from timeline_ops import FPS

SHAPES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350)}
KINDS = ("sub", "clip", "canvas", "lyric", "visualizer", "review", "hook_shape", "teaser")
REVIEW_PX, REVIEW_CRF = 1280, "27"  # long side and quality of the copy for the customer: small enough to send in a chat
PICTURES = (".jpg", ".jpeg", ".png", ".webp")
CANVAS_S = (3, 8)
FADE_S = 0.4
ENCODE = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS), "-movflags", "+faststart"]
SOUND = ["-c:a", "aac", "-b:a", "256k"]


# ---------- what it is made from ----------

def _pictures_only(d):
    path = Path(d) / "job.json"
    return modes.of(statusio.read(path) if path.exists() else {})["kind"] == "pictures"


def film_of(d):
    """The finished MV without burned-in words, or Blocked with what to do. For a Lyric Video or Visualizer job: that video."""
    d = Path(d)
    if _pictures_only(d):
        ready = [p for p in (*(d / "final").glob("*.mp4"), *(d / "final/exports").glob("*.mp4")) if p.stem.partition("-")[0] in ("lyric", "visualizer")]
        if ready:
            return max(ready, key=lambda p: p.stat().st_mtime)
        raise reviews.Blocked("ยังไม่ได้ทำวิดีโอของงานนี้ กดทำ Lyric Video หรือ Visualizer ก่อน")
    ready = [p for p in (d / "final").glob("*.mp4") if p.is_file() and ("nosub" in p.stem.lower() or p.stem == "mv_raw")]
    if not ready:
        raise reviews.Blocked("ยังไม่มี MV ที่ประกอบแล้ว ประกอบ MV ก่อน แล้วค่อยทำไฟล์นี้")
    newest = max(ready, key=lambda p: (p.stat().st_mtime, "graded" in p.stem))
    if why := timeline.delivery_problem(d, newest):
        raise reviews.Blocked(why)
    return newest


def _probe(path):
    import clips
    try:
        streams = clips.media_streams(path)
    except (ValueError, OSError) as e:
        raise reviews.Blocked(f"เปิดไฟล์ {Path(path).name} ไม่ได้") from e
    video = streams.get("video") or {}
    if not video.get("width"):
        raise reviews.Blocked(f"เปิดไฟล์ {Path(path).name} ไม่ได้")
    return video["width"], video["height"], clips.track_seconds(video)


def _picture(d, rel):
    """A picture of this project named by the page."""
    path = paths.inside(d, rel)
    if not path or path.suffix.lower() not in PICTURES or not path.is_file():
        raise reviews.Blocked("เลือกภาพพื้นหลังจากงานนี้")
    return path


def _seconds(value, name="เวลา"):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise reviews.Blocked(f"{name}ไม่ถูกต้อง")
    return float(value)


def _window(args, total, minimum=1):
    start = _seconds(args.get("start", 0))
    end = _seconds(args.get("end", total) if args.get("end") is not None else total)
    if end > total + .1 or min(end, total) - start < minimum:
        if minimum < 1:
            raise reviews.Blocked("ไฟล์ MV สั้นเกินกว่าจะตัดทีเซอร์")
        raise reviews.Blocked("เลือกช่วงอย่างน้อย 1 วินาที และไม่เกินความยาวเพลง")
    return start, min(end, total)


def _choice(args, key, allowed, default):
    value = args.get(key, default)
    if value not in allowed:
        raise reviews.Blocked("ตัวเลือกไม่ถูกต้อง กรุณาโหลดหน้าใหม่")
    return value


# ---------- filters ----------

def _sum(terms):
    """One ffmpeg expression that adds them all, nested in pairs: ffmpeg refuses about a hundred in a row."""
    if len(terms) < 2:
        return "".join(terms) or "0"
    half = len(terms) // 2
    return f"({_sum(terms[:half])}+{_sum(terms[half:])})"


def _crop(d, film, size, frame, start, end, progress, offset=0):
    """Crop to the wanted shape around the people of every shot."""
    (w, h), (fw, fh) = size, frame
    if w * fh <= h * fw:  # the film is not wider than the target: cut above and below
        ch = round(w * fh / fw / 2) * 2
        return f"crop={w}:{ch}:0:(ih-{ch})/2,scale={fw}:{fh}"
    cw = round(h * fw / fh / 2) * 2
    first, last = round(start * FPS) + offset, round(end * FPS) + offset
    try:
        places = framing.track(d, timeline.view(d), first, last, progress)
    except reviews.Blocked:  # a film without a clip plan
        places = [(0, last - first + 1, framing.middle_of(film, start, end))]
    left = lambda x: max(0, min(w - cw, round(x * w - cw / 2)))  # noqa: E731
    middle = left(.5)
    moves = _sum([f"{left(x) - middle}*between(n,{a},{b - 1})" for a, b, x in places if left(x) != middle])
    return f"crop={cw}:{h}:'{middle}+{moves}':0,scale={fw}:{fh}"


def _fit(d, film, size, frame, fit, start, end, progress, offset=0):
    (w, h), (fw, fh) = size, frame
    if abs(w / h - fw / fh) < .01:
        return f"scale={fw}:{fh}"
    if fit == "crop":
        return _crop(d, film, size, frame, start, end, progress, offset)
    return (f"split[wide][back];[back]scale={fw}:{fh}:force_original_aspect_ratio=increase,crop={fw}:{fh},gblur=sigma=28,eq=brightness=-0.12[soft];"
            f"[wide]scale={fw}:{fh}:force_original_aspect_ratio=decrease[clear];[soft][clear]overlay=(W-w)/2:(H-h)/2")


def _ends(secs, on):
    return f",fade=t=in:d={FADE_S},fade=t=out:st={max(0, secs - FADE_S):.3f}:d={FADE_S}" if on else ""


def _sound_ends(secs, on):
    return ["-af", f"afade=t=in:d=0.15,afade=t=out:st={max(0, secs - 1):.3f}:d=1"] if on else []


def _notes(args, secs):
    """Title at the start and one line at the end of a promotional clip."""
    title, closing = (str(args.get(k) or "").strip()[:80] for k in ("title", "closing"))
    return [*([(0.2, min(secs, 3.0), title, 1.25, "top")] if title else []),
            *([(max(0, secs - 3.0), secs, closing, 1.1, "middle")] if closing else [])]


# ---------- the kinds: each returns (inputs, filter graph, output options, seconds) ----------

def _from_film(d, args, tmp, progress, frame=None, minimum=1):
    film = film_of(d)
    w, h, total = _probe(film)
    start, end = _window(args, total, minimum)
    frame = frame or SHAPES[_choice(args, "shape", SHAPES, "9:16")]
    fit = _choice(args, "fit", ("crop", "blur"), "crop")
    secs, ends = end - start, bool(args.get("fades"))
    graph = "[0:v]" + _fit(d, film, (w, h), frame, fit, start, end, progress)
    notes, words = _notes(args, secs), args.get("lyrics") and not _pictures_only(d)  # a Lyric Video already shows them
    if words or notes:
        doc = lyric_edit.load(d)
        shown = doc if words else {**doc, "lines": []}
        graph += "," + lyric_files.put(tmp, lyric_files.ass_text(shown, frame, args.get("style") or doc["style"], start=start, end=end, notes=notes))
    return (["-ss", f"{start:.3f}", "-t", f"{secs:.3f}", "-i", str(film)], graph + _ends(secs, ends) + ",setsar=1[v]",
            ["-map", "0:a?", *_sound_ends(secs, ends), *SOUND], secs)


def _sub(d, args, tmp, progress):
    if not lyric_edit.load(d)["lines"]:
        raise reviews.Blocked("ยังไม่มีเนื้อเพลง เปิดแท็บเนื้อร้องก่อน")
    w, h, _ = _probe(film_of(d))
    return _from_film(d, {**args, "lyrics": True, "start": 0, "end": None}, tmp, progress, frame=(w, h))


def _teaser(d, args, tmp, progress):
    film = film_of(d)
    w, h, total = _probe(film)
    start, end = _window(args, total, minimum=1 / FPS)
    seconds = end - start
    frame = SHAPES["16:9"]
    graph = "[0:v]" + _fit(d, film, (w, h), frame, "blur", start, end, progress)
    title = str(args.get("title") or "").strip()
    closing = str(args.get("closing") or "").strip()
    tail = min(3, seconds * .35)
    if closing:
        # Leave a moving silhouette behind the final title, then fade the whole frame.
        graph += f",drawbox=color=black@0.62:t=fill:enable='gte(t,{seconds - tail:.3f})'"
    if title or closing:
        graph += "," + lyric_files.put(tmp, _teaser_titles(title, closing, seconds, tail, frame))
    fade = min(.42, seconds / 5)
    graph += f",fade=out:st={seconds - fade:.3f}:d={fade:.3f},setsar=1[v]"
    fade_in, fade_out = min(.08, seconds / 5), min(1.1, seconds / 4)
    sound = f"afade=in:d={fade_in:.3f},afade=out:st={seconds - fade_out:.3f}:d={fade_out:.3f}:curve=qua"
    return (["-ss", f"{start:.3f}", "-t", f"{seconds:.3f}", "-i", str(film)], graph,
            ["-map", "0:a:0", "-af", sound, *SOUND], seconds)


def _teaser_titles(title, closing, seconds, tail, frame):
    w, h = frame
    style = (f"Style: Title,{lyric_files.FONT},100,&H00F3F8FF,&H00F3F8FF,&H70101010,&H90000000,"
             "0,0,0,0,100,100,0,0,1,1,2,5,0,0,0,1")
    script = lyric_files.HEAD.format(w=w, h=h, styles=style)

    def line(text, start, stop, x, y, size, colour, align):
        text, size = lyric_files.fitted(text, .84 * w, size)
        widest = max(lyric_files.width(part, size) for part in text.splitlines())
        size *= min(1, .84 * w / max(1, widest))
        fade = min(340, round((stop - start) * 250))
        tags = (rf"{{\an{align}\pos({x},{y})\fs{size * lyric_files.LINE:.1f}"
                rf"\1c{lyric_files._colour(colour)}&\fad({fade},{fade})}}")
        return (f"Dialogue: 0,{lyric_files._ass_time(start)},{lyric_files._ass_time(stop)},Title,,0,0,0,,"
                f"{tags}{lyric_files._safe(text)}\n")

    if title:
        script += line(title, min(.2, seconds * .05), min(3, seconds - tail), w // 2, 78, 74, "FFF5E2", 8)
    if closing:
        if title:
            script += line(title, seconds - tail, seconds, w // 2, 536, 107, "FFF5E2", 2)
        script += line(closing, seconds - tail * .85, seconds, w // 2, 593 if title else 540,
                       60 if title else 88, "FFD697", 8 if title else 5)
    return script


def _canvas(d, args, tmp, progress):
    film = film_of(d)
    w, h, total = _probe(film)
    if args.get("start") is None:
        start, secs = _calm(d, total)
    else:
        start = _seconds(args["start"])
        secs = min(CANVAS_S[1] / 2, total - start)
    if secs < CANVAS_S[0] / 2:
        raise reviews.Blocked("ช่วงนี้สั้นเกินไปสำหรับลูป เลือกจุดเริ่มใหม่")
    frame = SHAPES["9:16"]
    graph = ("[0:v]" + _fit(d, film, (w, h), frame, _choice(args, "fit", ("crop", "blur"), "crop"), start, start + secs, progress)
             + ",setsar=1,split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1:a=0[v]")  # there and back: no jump at the loop
    return ["-ss", f"{start:.3f}", "-t", f"{secs:.3f}", "-i", str(film)], graph, ["-an"], secs * 2


def _calm(d, total):
    """(start, seconds) of the longest shot nobody sings in."""
    try:
        shots = timeline.view(d)["shots"]
    except reviews.Blocked:
        return min(total / 3, max(0, total - 4)), min(4.0, total)
    best = max(shots, key=lambda s: (not s["sung"], s["end"] - s["start"]))
    return best["start"] / FPS, min(CANVAS_S[1] / 2, (best["end"] - best["start"]) / FPS)


def _song(d):
    import clips
    song = Path(d) / "song" / "song.mp3"
    if not song.exists():
        raise reviews.Blocked("งานนี้ยังไม่มีไฟล์เพลง")
    return song, clips.duration(song)


def _backdrop(frame, secs, dim):
    """A still picture that slowly comes closer."""
    w, h = frame
    n = max(2, round(secs * FPS))
    return (f"scale={w * 1.3:.0f}:{h * 1.3:.0f}:force_original_aspect_ratio=increase,crop={w * 1.3:.0f}:{h * 1.3:.0f},"
            f"zoompan=z='1+0.12*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={w}x{h}:fps={FPS},eq=brightness={-dim}")


def _lyric(d, args, tmp, progress):
    doc = lyric_edit.load(d)
    if not doc["lines"]:
        raise reviews.Blocked("ยังไม่มีเนื้อเพลง เปิดแท็บเนื้อร้องก่อน")
    frame, style = SHAPES[_choice(args, "shape", SHAPES, "16:9")], args.get("style") or (doc["style"] if doc["rev"] or _pictures_only(d) else {**doc["style"], "preset": "big"})
    song, total = _song(d)
    if args.get("picture"):
        source, back = ["-i", str(_picture(d, args["picture"]))], "[0:v]" + _backdrop(frame, total, .16)
    else:
        film = film_of(d)
        w, h, _ = _probe(film)
        source, back = ["-i", str(film)], "[0:v]" + _fit(d, film, (w, h), frame, "crop", 0, total, progress) + ",gblur=sigma=6,eq=brightness=-0.18"
    words = lyric_files.put(tmp, lyric_files.ass_text(doc, frame, style, end=total))
    return [*source, "-i", str(song)], f"{back},{words},setsar=1[v]", ["-map", "1:a", *SOUND, "-t", f"{total:.3f}"], total


def _visualizer(d, args, tmp, progress):
    frame = w, h = SHAPES[_choice(args, "shape", SHAPES, "16:9")]
    song, total = _song(d)
    doc = lyric_edit.load(d)
    colour = lyric_files._look(doc["style"])["accent"]
    bars = f"[1:a]showfreqs=s={w // 8 * 2}x{h // 5}:mode=bar:ascale=sqrt:fscale=log:win_size=2048:colors=0x{colour},format=rgba,colorkey=black:0.1:0.2,scale={w}:{h // 5}:flags=neighbor[bars]"
    graph = f"{bars};[0:v]{_backdrop(frame, total, .06)}[back];[back][bars]overlay=0:H-h-{h // 14}"
    notes = [(0.3, total, str(args.get("title") or "").strip()[:80], 1.2, "top")] if args.get("title") else []
    if args.get("lyrics") or notes:
        graph += "," + lyric_files.put(tmp, lyric_files.ass_text(doc if args.get("lyrics") else {**doc, "lines": []}, frame,
                                                                 {**doc["style"], "place": "middle"}, end=total, notes=notes))
    return ["-i", str(_picture(d, args.get("picture") or "")), "-i", str(song)], graph + ",setsar=1[v]", ["-map", "1:a", *SOUND, "-t", f"{total:.3f}"], total


def clock(seconds):
    return f"{int(seconds // 60)}:{int(seconds % 60):02d}"


def _review(d, args, tmp, progress):
    film = film_of(d)
    w, h, total = _probe(film)
    share = min(1, REVIEW_PX / max(w, h))
    frame = tuple(round(n * share / 2) * 2 for n in (w, h))
    shots = timeline.view(d)["shots"]
    notes = [(s["start"] / FPS, s["end"] / FPS, f"ช็อต {n} · {clock(s['start'] / FPS)}–{clock(s['end'] / FPS)}", .7, "top") for n, s in enumerate(shots, 1)]
    doc = lyric_edit.load(d)
    words = lyric_files.put(tmp, lyric_files.ass_text({**doc, "lines": []}, frame, doc["style"], end=total, notes=notes))
    return ["-i", str(film)], f"[0:v]scale={frame[0]}:{frame[1]},{words},setsar=1[v]", ["-map", "0:a?", *SOUND, "-map_metadata", "-1"], total


def _hook_shape(d, args, tmp, progress):
    from types import SimpleNamespace
    import clips
    import hook

    shape = _choice(args, "shape", hook.SHAPES, "9:16")
    plan = hook.shape_plan(d, shape)
    if args.get("quote") != plan["quote"]:
        raise reviews.Blocked("ท่อนฮุกเปลี่ยนแล้ว กรุณาดูแผนสัดส่วนใหม่")
    film = tmp / "source.mp4"
    try:
        clips.assemble(SimpleNamespace(project=d, out=str(film), hook=True), hook_preview=True)
    except SystemExit as exc:
        raise reviews.Blocked(str(exc)) from exc
    w, h, seconds = _probe(film)
    fit = _choice(args, "fit", ("crop", "blur"), "blur")
    graph = "[0:v]" + _fit(d, film, (w, h), SHAPES[shape], fit, 0, seconds, progress, plan["start"])
    return ["-i", str(film)], f"{graph},setsar=1[v]", ["-map", "0:a:0", "-c:a", "copy"], seconds


MAKE = {"sub": _sub, "clip": _from_film, "canvas": _canvas, "lyric": _lyric, "visualizer": _visualizer,
        "review": _review, "hook_shape": _hook_shape, "teaser": _teaser}


def _name(kind, args):
    if kind == "sub":
        return "mv_sub.mp4"
    if kind == "review":
        return "exports/review.mp4"
    shape = _choice(args, "shape", SHAPES, "9:16" if kind in ("clip", "canvas") else "16:9").replace(":", "x")
    if kind == "hook_shape":
        fit = _choice(args, "fit", ("blur", "crop"), "blur")
        return f"exports/hook-{shape}-{fit}.mp4"
    if kind != "clip":
        return f"exports/{kind}-{shape}.mp4"
    start, end = (_seconds(args.get(k) or 0) for k in ("start", "end"))
    return f"exports/{re.sub(r'[^a-z0-9-]', '', str(args.get('name') or 'clip'))}-{shape}-{start:g}-{end:g}.mp4"


# ---------- running ----------

def _ffmpeg(command, folder, seconds, progress):
    """Run ffmpeg and report how far it is."""
    log = Path(folder) / "ffmpeg.log"
    with log.open("w+b") as errors:
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostats", "-progress", "pipe:1", "-y", *command], cwd=folder,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors)
        for line in p.stdout:
            if m := re.match(rb"out_time_us=(\d+)", line):
                progress(min(1.0, int(m.group(1)) / 1e6 / max(.1, seconds)))
        p.stdout.close()
        if p.wait():
            errors.seek(0)
            detail = errors.read().decode("utf-8", "replace").strip().splitlines()[-1:]
            raise reviews.Blocked(f"สร้างไฟล์ไม่สำเร็จ {' '.join(detail)[:200]}")


def make(d, kind, args, progress=lambda share: None, out=None):
    """Make one file and return its path. An older file with this name is replaced only when the new one is ready."""
    d = Path(d).resolve()
    if kind not in KINDS or not isinstance(args, dict):
        raise reviews.Blocked("ไม่รู้จักประเภทไฟล์นี้")
    entitlement.require("assemble")
    out = Path(out) if out else d / "final" / _name(kind, args)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        inputs, graph, options, seconds = MAKE[kind](d, args, Path(folder), lambda share: progress(share * .2))
        fresh = Path(folder) / "out.mp4"
        _ffmpeg([*inputs, "-filter_complex", graph, "-map", "[v]", *options, *ENCODE, *(["-crf", REVIEW_CRF] if kind == "review" else []), str(fresh)], folder, seconds, lambda share: progress(.2 + share * .8))
        got = _probe(fresh)[2]
        if abs(got - seconds) > .3:
            raise reviews.Blocked(f"ไฟล์ที่ได้ยาว {got:.1f} วินาที แต่ควรยาว {seconds:.1f} วินาที")
        if kind == "hook_shape":
            import hook
            if hook.shape_plan(d, args.get("shape", "9:16"))["quote"] != args.get("quote"):
                raise reviews.Blocked("ท่อนฮุกเปลี่ยนระหว่างจัดเฟรม กรุณาดูแผนสัดส่วนล่าสุด")
        fresh.replace(out)
    progress(1.0)
    return out


def _value(text):
    try:
        return json.loads(text)
    except ValueError:
        return text


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in KINDS:
        sys.exit(__doc__)
    try:
        print(make(sys.argv[2], sys.argv[1], {k: _value(v) for k, v in (x.split("=", 1) for x in sys.argv[3:])}))
    except reviews.Blocked as e:
        sys.exit(entitlement.cli_text(e))
    except entitlement.Denied as e:
        sys.exit(entitlement.cli_text(e))
