"""Replace Music Master: the same MV on a new version of its song.

compare() finds which stretch of the old song every stretch of the new one is. replace() makes a NEW project where the
recorded clips sit on their music again; the old project is only read. Stretches that were not in the old song have no
picture yet, and stretches that sound different (another vocal take) are marked for a person to check.

Songs are compared by what is heard in 24 pictures a second, so every answer is exact to one frame of the film.
"""
import datetime
import re
import shutil
import uuid
from pathlib import Path
from urllib.parse import unquote

import entitlement
import paths
import processutil as subprocess
import reviews
import shot_text
import spend
import statusio
import timeline
from timeline_ops import FPS, covers, length, rate_of, seek_of, used

SOUNDS = (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac")
RATE, WINDOW, BANDS = 12000, 1024, 48
BLOCK, STEP = 96, 24          # frames compared at a time, frames between two comparisons
JUMP, NOTHING = 1.6, .34      # price of going to another place of the old song; what "not in the old song" scores
SURE = .80                    # one second that sounds at least this alike is the same recording
UNSURE_S, LEAST_S = 1.5, 1.0  # shorter doubts are noise; shorter parts join their neighbour
DRIFTS = 4                    # this many small slips in one direction: the tempo changed
MOST_CLIP, NEW_CLIP = 45 * FPS, 5 * FPS


# ---------- listening ----------

def _heard(path):
    """One row of loudness per band for every film frame: its colour and rhythm, without overall volume or tone."""
    try:
        import numpy as np
    except ImportError as e:
        raise reviews.Blocked("เครื่องนี้ยังไม่มีชุดวิเคราะห์เพลง ติดตั้งชุดเครื่องมือก่อน") from e
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], capture_output=True).stdout
    sound = np.frombuffer(raw, np.float32)
    hop = RATE // FPS
    n = len(sound) // hop
    if n < 5 * FPS:
        raise reviews.Blocked("ไฟล์เพลงอ่านไม่ได้หรือสั้นเกินไป")
    padded = np.concatenate([np.zeros(WINDOW // 2, np.float32), sound, np.zeros(WINDOW, np.float32)])
    edges = np.geomspace(90, RATE / 2 - 100, BANDS + 1) * WINDOW / RATE
    out, shape = np.empty((n, BANDS), np.float32), np.hanning(WINDOW).astype(np.float32)
    for a in range(0, n, 2000):
        at = np.arange(a, min(n, a + 2000))[:, None] * hop + np.arange(WINDOW)[None]
        power = np.abs(np.fft.rfft(padded[at] * shape, axis=1)) ** 2
        for b in range(BANDS):
            lo = int(edges[b])
            out[a:a + len(at), b] = power[:, lo:max(lo + 1, int(edges[b + 1]))].mean(axis=1)
    out = np.log(out + 1e-5)
    kernel = np.ones(FPS * 4 + 1) / (FPS * 4 + 1)     # another master changes the tone slowly: compare with the seconds around
    smooth = lambda x: np.convolve(np.pad(x, FPS * 2, mode="edge"), kernel, mode="valid")  # noqa: E731
    out -= np.stack([smooth(out[:, b]) for b in range(BANDS)], axis=1)
    size = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.maximum(size, 1.0)


def _path_through(old, new):
    """For every second of the new song its place in the old one: [offset in frames or None]"""
    import numpy as np
    n, m = len(old), len(new)
    states = n + m + 1                      # offset = new frame - old frame, from -n to m; the last state is "nowhere"
    best, back, blocks = np.zeros(states, np.float32), [], range(0, max(1, m - STEP + 1), STEP)
    for a in blocks:
        part = new[a:a + BLOCK]
        alike = part @ old.T                # rows: frames of the block, columns: frames of the old song
        score, count = np.zeros(n, np.float32), len(part)
        for k in range(count):              # along the diagonals: the block laid on the old song at every place
            score[:n - k] += alike[k, k:]
        now = np.full(states, -1.0, np.float32)
        now[a - np.arange(n) + n] = score / count
        now[-1] = NOTHING
        jump = int(best.argmax())
        stay = best >= best[jump] - JUMP
        back.append(np.where(stay, np.arange(states), jump))
        best = np.where(stay, best, best[jump] - JUMP) + now
    at, out = int(best.argmax()), []
    for row in reversed(back):
        out.append(None if at == states - 1 else at - n)
        at = int(row[at])
    return out[::-1]


def _alike(old, new, offset, a, b):
    """How alike every new frame a..b is with its place in the old song."""
    import numpy as np
    if offset is None:
        return np.full(b - a, NOTHING, np.float32)
    at = np.arange(a, b)
    inside = (at - offset >= 0) & (at - offset < len(old))
    out = np.full(b - a, -.5, np.float32)
    out[inside] = (new[at[inside]] * old[at[inside] - offset]).sum(axis=1)
    return out


def _edges(old, new, offsets):
    """[(start, end, offset)] with every change placed on the exact frame."""
    import numpy as np
    runs = []
    for i, o in enumerate(offsets):
        if runs and runs[-1][1] == o:
            continue
        runs.append((i * STEP, o))
    out, start = [], 0
    for (_, before), (at, after) in zip(runs, runs[1:]):
        a, b = max(start + 1, at - BLOCK), min(len(new) - 1, at + BLOCK)
        gain = np.cumsum(_alike(old, new, before, a, b) - _alike(old, new, after, a, b))
        cut = a + int(gain.argmax()) + 1 if gain.max() > 0 else a
        out.append((start, cut, before))
        start = cut
    return [*out, (start, len(new), runs[-1][1])]


def _joined(parts):
    """Slips of one frame are rounding, and a very short part is a mistake: both join the part before."""
    out = []
    for a, b, o in parts:
        last = out[-1] if out else None
        if last and (last[2] == o or (None not in (o, last[2]) and abs(o - last[2]) <= 1) or b - a < LEAST_S * FPS):
            out[-1] = (last[0], b, last[2])
        else:
            out.append((a, b, o))
    if len(out) > 1 and out[0][1] - out[0][0] < LEAST_S * FPS:
        out[1:2], out = [(out[0][0], out[1][1], out[1][2])], out
        out = out[1:]
    return out


def _doubts(alike):
    """[(from, to, sure)] of one part: seconds that do not sound like the same recording are apart."""
    import numpy as np
    n = len(alike)
    level = np.convolve(np.pad(alike, FPS, mode="edge"), np.ones(2 * FPS + 1) / (2 * FPS + 1), mode="valid")
    out = []
    for i, good in enumerate(level >= SURE):
        if out and out[-1][2] == bool(good):
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1, bool(good)])
    merged = []
    for a, b, good in out:
        if merged and (merged[-1][2] == good or b - a < UNSURE_S * FPS):
            merged[-1][1] = b
        else:
            merged.append([a, b, good])
    if len(merged) > 1 and merged[0][1] < UNSURE_S * FPS:
        merged[1][0] = 0
        merged = merged[1:]
    return [tuple(x) for x in merged] or [(0, n, False)]


def compare(old_song, new_song):
    """{"frames", "old", "parts": [{start, end, from, alike, sure}], "lost": [{start, end}]} in film frames.
    `from` = where this part begins in the old song, None when it was not there."""
    old, new = _heard(old_song), _heard(new_song)
    pieces = _joined(_edges(old, new, _path_through(old, new)))
    placed = [o for _, _, o in pieces if o is not None]
    slips = [b - a for a, b in zip(placed, placed[1:]) if 1 <= abs(b - a) <= FPS // 2]
    if len(slips) >= DRIFTS and abs(sum(slips)) >= .8 * sum(map(abs, slips)):
        raise reviews.Blocked("เพลงใหม่ความเร็วไม่เท่าเดิม ภาพเดิมจะเลื่อนจากเพลงไปเรื่อย ๆ ใช้มาสเตอร์ที่ความเร็วเท่าเดิม")
    parts = []
    for a, b, o in pieces:
        if o is None:
            parts.append({"start": a, "end": b, "from": None, "alike": 0, "sure": False})
            continue
        alike = _alike(old, new, o, a, b)
        parts += [{"start": a + x, "end": a + y, "from": a + x - o, "alike": round(float(alike[x:y].mean()), 2), "sure": sure} for x, y, sure in _doubts(alike)]
    if sum(p["end"] - p["start"] for p in parts if p["from"] is not None) < .3 * len(new):
        raise reviews.Blocked("เพลงนี้ไม่ตรงกับเพลงเดิมของงาน เลือกไฟล์ให้ถูกเพลง")
    parts = [q for p in parts for q in _inside(p, len(old))]
    return {"frames": len(new), "old": len(old), "parts": parts, "lost": _lost(parts, len(old))}


def _inside(p, total):
    """This part, and beside it what plays before the old song began or after it ended. What fits stays on its music."""
    if p["from"] is None:
        return [p]
    before, after = max(0, -p["from"]), max(0, p["from"] + p["end"] - p["start"] - total)
    before, after = (n if n > LEAST_S * FPS else 0 for n in (before, after))  # less is no part of its own: see _pieces
    new = {"from": None, "alike": 0, "sure": False}
    return [*([{**p, **new, "end": p["start"] + before}] if before else []),
            {**p, "start": p["start"] + before, "end": p["end"] - after, "from": p["from"] + before},
            *([{**p, **new, "start": p["end"] - after}] if after else [])]


def _lost(parts, total):
    kept, out, at = sorted((p["from"], p["from"] + p["end"] - p["start"]) for p in parts if p["from"] is not None), [], 0
    for a, b in [*kept, (total, total)]:
        if a - at > LEAST_S * FPS:
            out.append({"start": at, "end": a})
        at = max(at, b)
    return out


# ---------- the new project ----------

def _pieces(tl, part):
    """The shots of the old cut inside this part, on their new time."""
    move, first, last = part["start"] - part["from"], part["from"], part["from"] + part["end"] - part["start"]
    out = []
    for s in tl["shots"]:
        a, b = max(first, s["start"]), min(last, s["end"])
        if a < b:
            out.append({**s, "start": a + move, "end": b + move, "in": s["in"] + used(s, a - s["start"]), "sure": part["sure"], "whole": a == s["start"]})
    if not out:
        return _open_shots(part["start"], part["end"])
    # the new song may begin a little earlier or play on a little longer than the old film
    before, shots, after = _longer(tl, _open_shot(part["start"], out[0]["start"]), out, _open_shot(out[-1]["end"], part["end"]))
    return [*_open_shots(before["start"], before["end"]), *shots, *_open_shots(after["start"], after["end"])]


def _longer(tl, before, shots, after):
    """Short gaps at both ends: the shot beside each one gets longer when its file goes on, else the gap stays open."""
    first, gap = shots[0], length(before)
    grown = {**first, "start": first["start"] - gap, "in": first["in"] - gap}
    if gap and rate_of(first) == 1 and covers(tl["takes"].get(first["take"]), grown):
        shots, before = [grown, *shots[1:]], _open_shot(before["start"], before["start"])
    last = shots[-1]
    grown = {**last, "end": after["end"]}
    if length(after) and covers(tl["takes"].get(last["take"]), grown):
        shots, after = [*shots[:-1], grown], _open_shot(after["end"], after["end"])
    return before, shots, after


def _open_shot(start, end):
    return {"start": start, "end": end, "take": None, "sure": False}


def _open_shots(start, end):
    """A stretch without pictures as clips of a length that can be made."""
    if start == end:
        return []
    count = max(1, round((end - start) / NEW_CLIP))
    marks = [start + round((end - start) * k / count) for k in range(count + 1)]
    return [_open_shot(a, b) for a, b in zip(marks, marks[1:])]


def _cut(tl, found, leave):
    out = []
    for n, part in enumerate(found["parts"]):
        out += _pieces(tl, part) if part["from"] is not None and n not in leave else _open_shots(part["start"], part["end"])
    return out


def _groups(cut):
    """Neighbours that go on in the same file become one clip of the new project."""
    out = []
    for s in cut:
        last = out[-1][-1] if out else None
        if (last and s["take"] and s["take"] == last["take"] and rate_of(s) == rate_of(last) == 1 and last["in"] + length(last) == s["in"]
                and s["end"] - out[-1][0]["start"] <= MOST_CLIP):
            out[-1].append(s)
        else:
            out.append([s])
    return out


def _row(cid, group, tl, rows):
    """(plan row, text file, recorded file) of one clip of the new project."""
    first, start, end = group[0], group[0]["start"], group[-1]["end"]
    base = {"id": cid, "start": round(start / FPS, 3), "end": round(end / FPS, 3), "dur": round((end - start) / FPS, 3)}
    if not first["take"]:
        return ({**base, "section": "", "kind": "broll", "line": "", "chars": [], "location": "", "props": [], "state": "todo", "version": 0},
                "Shot 1: ช่วงใหม่ของเพลง ยังไม่มีภาพ\n", None)
    take, old = tl["takes"][first["take"]], rows[first["clip"]]
    cast = tl["cast"].get(first["clip"]) or {}
    head = seek_of(take, first)
    text = "\n".join(shot_text.line_of(n, s["text"], (head + (s["start"] - start) / FPS, head + (s["end"] - start) / FPS) if len(group) > 1 else None)
                     for n, s in enumerate(group, 1))
    row = {**base, "section": old.get("section") or "", "kind": "part" if len(group) > 1 else "vocal" if first["sung"] else "broll", "line": old.get("line") or "",
           "chars": cast.get("chars") or [], "location": cast.get("location") or "", "props": cast.get("props") or [], "state": "done", "version": 1,
           "head": head, "secs": take["secs"], "credits": 0, "task": "", "error": "", "runPid": 0}
    return row, text + "\n", take


def _time(found, seconds):
    """A moment of the old song on the new one, None when it is gone."""
    at = seconds * FPS
    for p in found["parts"]:
        if p["from"] is not None and p["from"] <= at < p["from"] + p["end"] - p["start"]:
            return round((at - p["from"] + p["start"]) / FPS, 3)
    return None


def _span(found, item):
    """{start, end} moved together: the end stays inside the part where the line begins."""
    a = _time(found, item["start"])
    return None if a is None else {**item, "start": a, "end": round(a + item["end"] - item["start"], 3)}


def _moved_words(line, found):
    line = _span(found, line)
    if line and line.get("words"):
        words = [w for w in (_span(found, w) for w in line["words"]) if w]
        line = {**line, "words": words if len(words) == len(line["words"]) else []}
    return line


def _copy_words(d, new, found):
    import lyric_edit
    try:
        doc = lyric_edit.load(d)
    except reviews.Blocked:
        return
    # words are moved from the old song by where each one is heard
    lines = []
    for before in doc["lines"]:
        after = _span(found, before)
        if after:
            words = [_span(found, w) for w in before.get("words") or []]
            lines.append({**after, "words": words if all(words) else []})
    if doc["lines"]:
        statusio.write(lyric_edit.file_of(new), {**doc, "rev": 1, "lines": lines, "back": []})
        statusio.write(new / "song/lines.json", [{k: x[k] for k in ("start", "end", "text")} for x in lines])


def _copy_marks(d, new, found):
    path = d / "work" / "beatmap.json"
    if not path.exists():
        return
    beats = statusio.read(path)
    move = lambda times: [t for t in (_time(found, x) for x in times or []) if t is not None]  # noqa: E731
    sections = [[t, *s[1:]] for s in beats.get("sections") or [] if (t := _time(found, float(s[0]))) is not None]
    statusio.write(new / "work" / "beatmap.json", {**{k: v for k, v in beats.items() if k in ("tempo", "bpm")}, "beats": sorted(move(beats.get("beats"))),
                                                   "downbeats": sorted(move(beats.get("downbeats"))), "sections": sorted(sections, key=lambda s: s[0])})


def _job(d, new, song):
    path = d / "job.json"
    job = statusio.read(path) if path.exists() else {}
    title = f"{job.get('title') or 'MV'} · มาสเตอร์ใหม่"
    return {**job, "id": new.name, "title": title, "created": datetime.datetime.now().isoformat(timespec="seconds"),
            "song": {"mode": "have", "language": (job.get("song") or {}).get("language", ""), "link": "", "file": None}, "master": {"from": d.name, "file": Path(song).name}}


def _status(new, job, open_shots, unsure):
    todo = [f"ช่วงใหม่ {open_shots} ช็อตยังไม่มีภาพ"] if open_shots else []
    todo += [f"{unsure} ช็อตเสียงร้องไม่เหมือนเดิม ต้องดูปากอีกครั้ง"] if unsure else []
    return {"id": new.name, "title": job["title"], "state": "running", "progress": 80, "gate": None, "outputs": [], "creditsUsed": 0,
            "message": "วางภาพเดิมบนเพลงใหม่แล้ว · " + (" · ".join(todo) or "ดูให้ครบแล้วกดประกอบ MV") + " · เปิดหน้าสตอรีบอร์ดเพื่อตรวจ",
            "tasks": [{"key": "master", "label": "วางภาพเดิมบนเพลงใหม่", "state": "done", "detail": "", "credits": 0},
                      {"key": "video", "label": "ภาพช่วงใหม่", "state": "todo" if open_shots else "done", "detail": "", "credits": 0},
                      {"key": "finish", "label": "ประกอบ MV", "state": "todo", "detail": "", "credits": 0}],
            "updated": job["created"], "reviewSteps": [*(["video"] if open_shots else []), "assemble"], "approvals": {}}  # song to scenes were confirmed before


def _refuse_unfinished(d, cj):
    if spend.held_everywhere(d) or any(c.get("state") in ("running", "queued", "sent") for c in cj["clips"]):
        raise reviews.Blocked("งานนี้ยังมีวิดีโอที่กำลังสร้างอยู่ รอให้เสร็จก่อน")


def look(d, song):
    """Compare the song of this project with a new file."""
    d = Path(d)
    if not (d / "song/song.mp3").exists():
        raise reviews.Blocked("งานนี้ยังไม่มีไฟล์เพลง")
    return compare(d / "song/song.mp3", song)


def _name(d):
    base = f"{datetime.datetime.now():%Y%m%d-%H%M%S}-master"
    return next(p for n in range(100) if not (p := d.parent / (f"{base}-{n}" if n else base)).exists())


def replace(d, song, found, leave=(), report=lambda share: None):
    """Make the new project and return its folder. `leave` = numbers of parts whose old pictures are not wanted."""
    d = Path(d).resolve()
    entitlement.require("assemble")
    cj, tl = statusio.read(d / "clips/clips.json"), timeline.view(d)
    _refuse_unfinished(d, cj)
    if timeline.problems(d, tl):
        raise reviews.Blocked("งานเดิมยังมีช็อตที่ไม่มีภาพ ทำให้ครบก่อนเปลี่ยนเพลง")
    from clips import duration
    if any(type(n) is not int or not 0 <= n < len(found["parts"]) for n in leave):
        raise reviews.Blocked("ช่วงที่เลือกไม่ถูกต้อง เทียบเพลงใหม่อีกครั้ง")
    groups = _groups(_cut(tl, found, set(leave)))
    size = sum(timeline.take_file(d, tl["takes"][g[0]["take"]]).stat().st_size for g in groups if g[0]["take"])
    if shutil.disk_usage(d).free < size * 1.2 + 200e6:
        raise reviews.Blocked("พื้นที่ในเครื่องไม่พอสำหรับสำเนางานนี้")
    new = _name(d)
    (new / "clips").mkdir(parents=True)
    try:
        _fill(d, new, song, found, groups, tl, cj, report, duration)
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)  # our own unfinished copy
        raise
    return new


def _fill(d, new, song, found, groups, tl, cj, report, duration):
    for sub in ("song", "work", "edit"):
        (new / sub).mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(song), "-map", "0:a:0", *(["-c", "copy"] if Path(song).suffix.lower() == ".mp3" else ["-b:a", "320k"]),
                    str(new / "song/song.mp3")], check=True, capture_output=True)
    for folder in ("design", "story"):
        if (d / folder).is_dir():
            shutil.copytree(d / folder, new / folder)
    rows, old_rows = [], {c["id"]: c for c in cj["clips"]}
    for n, group in enumerate(groups, 1):
        row, text, take = _row(f"c{n:02d}", group, tl, old_rows)
        if take:
            shutil.copy2(timeline.take_file(d, take), new / "clips" / f"{row['id']}.mp4")
        (new / "clips" / f"{row['id']}.txt").write_text(text, encoding="utf-8")
        rows.append(row)
        report(n / len(groups))
    total = max(rows[-1]["end"], round(duration(new / "song/song.mp3"), 3))
    rows[-1] = {**rows[-1], "end": total, "dur": round(total - rows[-1]["start"], 3)} if total - rows[-1]["end"] < .1 else rows[-1]
    statusio.write(new / "clips/clips.json", {**{k: v for k, v in cj.items() if k not in ("clips", "total")}, "song": "song/song.mp3", "total": rows[-1]["end"], "clips": rows})
    _copy_words(d, new, found)
    _copy_marks(d, new, found)
    if (d / "edit/release.json").exists():
        shutil.copy2(d / "edit/release.json", new / "edit/release.json")
    job = _job(d, new, song)
    statusio.write(new / "job.json", job)
    unsure = _dress(new, groups)
    open_shots = sum(not g[0]["take"] for g in groups)
    (new / ".cmd_cursor").write_text("0")
    statusio.write(new / "status.json", _status(new, job, open_shots, unsure))
    import clips
    clips.mirror(new, statusio.read(new / "clips/clips.json"))


def _dress(new, groups):
    """Looks, speeds and locks of the old cut; what surely matches counts as checked. Returns how many need a look."""
    flat = [s for g in groups for s in g]

    def fn(tl):
        if len(tl["shots"]) != len(flat):
            raise reviews.Blocked("วางภาพบนเพลงใหม่ไม่สำเร็จ")
        shots = []
        for s, old in zip(tl["shots"], flat):
            worn = {k: v for k, v in old.get("dress", {}).items() if k != "into" or old["whole"]}
            shots.append({**s, "locked": bool(old.get("locked")) and old["sure"], **({"dress": worn} if worn else {})})
        return {**tl, "shots": shots}
    tl = timeline.change(new, fn, rev=0, request="new-master")
    sure = [s["id"] for s, old in zip(tl["shots"], flat) if old["sure"]]
    timeline.approve(new, only=sure)
    return sum(bool(s["take"]) and not s["sure"] for s in flat)


# ---------- from the page ----------

def _song_file(d, url):
    """The uploaded song behind a library address."""
    library = Path(d).resolve().parent.parent / "library" / "uploads"
    path = paths.inside(library, unquote(str(url).partition("?")[0]).removeprefix("/library/uploads/"))
    if not path or path.suffix.lower() not in SOUNDS or not path.is_file():
        raise reviews.Blocked("เลือกไฟล์เพลงใหม่อีกครั้ง")
    return path


def file_of(d):
    return Path(d) / "edit" / "master.json"


def compare_work(d, args, report):
    song = _song_file(d, args.get("song"))
    report(.05, "กำลังฟังเทียบสองเพลง")
    found = look(d, song)
    tl = timeline.view(d)
    shown = [{**p, "shots": sum(s["start"] < p["from"] + p["end"] - p["start"] and s["end"] > p["from"] for s in tl["shots"]) if p["from"] is not None else 0} for p in found["parts"]]
    file_of(d).parent.mkdir(exist_ok=True)
    result = {**found, "parts": shown, "song": args["song"], "name": re.sub(r"^\d{20}_", "", song.name), "size": song.stat().st_size, "key": uuid.uuid4().hex[:8]}
    statusio.write(file_of(d), result)
    return {"result": result}


def replace_work(d, args, report):
    if not file_of(d).exists() or (found := statusio.read(file_of(d)))["key"] != args.get("key"):
        raise reviews.Blocked("เทียบเพลงใหม่อีกครั้งก่อนวางภาพ")
    song = _song_file(d, found["song"])
    if song.stat().st_size != found["size"]:
        raise reviews.Blocked("ไฟล์เพลงเปลี่ยนไปแล้ว เทียบใหม่อีกครั้ง")
    leave = args.get("leave") or []
    if not isinstance(leave, list):
        raise reviews.Blocked("ช่วงที่เลือกไม่ถูกต้อง เทียบเพลงใหม่อีกครั้ง")
    report(.02, "กำลังวางภาพเดิมบนเพลงใหม่")
    return {"result": {"job": replace(d, song, found, leave, report).name}}
