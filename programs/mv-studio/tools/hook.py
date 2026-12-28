"""Hook First: make 15-30 s of the song before paying for all of it, then complete the song around the same pictures.

suggest() offers up to three windows with prices. choose() cuts the plan at both ends of the window (an ordinary
storyboard edit: undo works), so the hook is made of whole clips. flow.py then asks for the hook's price first and for
the rest later; clips made for the hook are never made again.
"""
import copy
import datetime
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path

import reviews
import spend
import statusio
import storyboard
import timeline
from timeline_ops import FPS

MIN_S, AIM_S, MAX_S = 15.0, 20.0, 30.0
LIMIT = 3
SCORE = {"chorus": 3.0, "hook": 3.0, "drop": 2.8, "finalchorus": 2.4, "dancebreak": 1.5, "prechorus": 1.0, "pre": 1.0}
WHY = {"section": "ท่อนฮุกของเพลง", "repeat": "คำร้องที่ร้องซ้ำ", "words": "ช่วงที่มีคำร้องมากที่สุด", "middle": "ช่วงกลางเพลง"}
CUT_LINE_S = 4.0  # an end that cuts a sung line counts as this much further from the wanted end
SAME = 0.5  # windows that overlap more than this are one suggestion


# ---------- suggesting ----------

def _read(path, default):
    try:
        return statusio.read(path)
    except (FileNotFoundError, ValueError):
        return default


def _bars(beats, total):
    marks = beats.get("downbeats") or (beats.get("beats") or [])[::4] or [i * 2.0 for i in range(int(total / 2) + 1)]
    return [t for t in marks if 0 <= t <= total]


def _anchors(beats, lines, total):
    """[(score, start, preferred end or None, reason)]"""
    out = []
    sections = [(float(s[0]), re.sub(r"[\d_\- ]", "", str(s[1]).lower())) for s in beats.get("sections") or []]
    for i, (start, name) in enumerate(sections):
        if name in SCORE:
            out.append((SCORE[name] - 0.01 * i, start, sections[i + 1][0] if i + 1 < len(sections) else total, "section"))
    words = [re.sub(r"\s+", " ", line["text"]).strip().lower() for line in lines]
    for i, text in enumerate(words):
        if text and words.count(text) > 1 and text not in words[:i]:
            out.append((0.9 - 0.01 * i, lines[i]["start"], None, "repeat"))
    if lines:
        busiest = max(lines, key=lambda a: sum(a["start"] <= b["start"] < a["start"] + AIM_S for b in lines))
        out.append((0.3, busiest["start"], None, "words"))
    return out + [(0.1, total * 0.4, None, "middle")]


def _window(anchor, bars, lines, total, lengths):
    """(start, end) seconds on bar lines, or None. A line being sung is not cut in two when avoidable."""
    least, aim, most = lengths
    def cuts(t):
        return any(line["start"] + 0.1 < t < line["end"] - 0.1 for line in lines)
    _, at, until, _ = anchor
    start = max((t for t in bars if t <= at + 0.1), default=0.0)
    if cuts(start) and not cuts(at):
        start = at
    ends = [t for t in [*bars, total] if least <= t - start <= most]
    if not ends:
        return None
    goal = until if until is not None and least <= until - start <= most else start + aim
    return start, min(ends, key=lambda t: abs(t - goal) + (CUT_LINE_S if cuts(t) else 0))


def _overlaps(a, b):
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0])) > SAME * min(a[1] - a[0], b[1] - b[0])


def windows(d, total, lengths=(MIN_S, AIM_S, MAX_S)):
    """[((start, end) seconds, why)] of the catchiest parts, best first. Needs only the song analysis, not a clip plan."""
    beats, lines = _read(Path(d) / "work/beatmap.json", {}), _read(Path(d) / "song/lines.json", [])
    bars, found = _bars(beats, total), []
    for anchor in sorted(_anchors(beats, lines, total), key=lambda a: -a[0]):
        window = _window(anchor, bars, lines, total, lengths)
        if window and not any(_overlaps(window, w) for w, _ in found):
            found.append((window, anchor[3]))
        if len(found) == LIMIT:
            break
    return found


def suggest(d):
    """Up to three windows, best first: [{start, end (frames), why, words, credits, baht}]. Changes nothing."""
    d = Path(d)
    tl = timeline.view(d)
    lines, found = _read(d / "song/lines.json", []), windows(d, tl["frames"] / FPS)
    return [{**price(d, tl, round(a * FPS), round(b * FPS)), "why": WHY[why],
             "words": " / ".join(line["text"] for line in lines if a - 0.2 <= line["start"] < b)} for (a, b), why in found]


def price(d, tl, start, end):
    """The window as it would really be cut, with the credits its clips cost."""
    import clips
    cut = storyboard.choose_hook(tl, start, end)
    _, plan, _ = storyboard.settle(tl, cut, statusio.read(d / "clips/clips.json"))
    rows = [c for c in (plan or statusio.read(d / "clips/clips.json"))["clips"] if c["id"] in clips_of(cut)]
    credits = sum(clips.cost_of(c, clips.video_resolution(d) or "480P") for c in rows)
    return {"start": cut["hook"][0], "end": cut["hook"][1], "credits": credits, "baht": credits * spend.BAHT}


# ---------- choosing ----------

def clips_of(tl):
    """Ids of the clips inside the chosen hook, in song order."""
    if not tl.get("hook"):
        return []
    a, b = tl["hook"]
    return list(dict.fromkeys(s["clip"] for s in tl["shots"] if a <= s["start"] and s["end"] <= b))


def choose(d, start, end, *, rev, request):
    return timeline.change(d, lambda tl: storyboard.choose_hook(tl, start, end), rev=rev, request=request)


def drop(tl):
    return {**tl, "hook": None}


def cancel(d, *, rev, request):
    return timeline.change(d, drop, rev=rev, request=request)


def rows(tl, cj):
    """(clips of the hook, all other clips) of the plan."""
    ids = set(clips_of(tl))
    return [c for c in cj["clips"] if c["id"] in ids], [c for c in cj["clips"] if c["id"] not in ids]


# ---------- another shape ----------

def _shape(path):
    import clips
    video = clips.media_streams(path).get("video", {})
    return video.get("width", 0) / max(1, video.get("height", 0))


def remake_list(d, aspect):
    """The finished clips whose picture does not fit another frame shape, and what making them again costs."""
    import clips
    d = Path(d)
    w, h = (int(n) for n in aspect.split(":"))
    res = clips.video_resolution(d) or "480P"
    wrong = []
    for c in statusio.read(d / "clips/clips.json")["clips"]:
        file = d / "clips" / f"{c['id']}.mp4"
        if c.get("version") and file.exists() and abs(_shape(file) / (w / h) - 1) > 0.05:
            wrong.append(c)
    return {"clips": [c["id"] for c in wrong], "credits": sum(clips.cost_of(c, res) for c in wrong)}


SHAPES = ("16:9", "9:16", "1:1")


def _shape_plan(d, target, tl):
    import clips
    import framing
    if target not in SHAPES or not tl.get("hook"):
        raise reviews.Blocked("เลือกสัดส่วนและสร้างท่อนฮุกให้เสร็จก่อน")
    a, b = tl["hook"]
    shots = [s for s in tl["shots"] if s["start"] < b and s["end"] > a]
    window = {**tl, "shots": shots}
    if timeline.problems(d, window):
        raise reviews.Blocked("ท่อนฮุกยังมีช็อตที่ไม่มีภาพพร้อมใช้")
    cj = statusio.read(d / "clips/clips.json")
    rows = {c["id"]: c for c in cj["clips"]}
    source = clips.aspect(d)
    res = clips.video_resolution(d) or "480P"
    width, height = map(int, target.split(":"))
    frames = {tid: timeline.take_file(d, tl["takes"][tid]) for tid in {s["take"] for s in shots}}
    shapes = {tid: _shape(path) for tid, path in frames.items()}
    faces = framing.of(d, window) if source != target else {}
    seen = []
    for shot in shots:
        tid, cid = shot["take"], shot["clip"]
        same = abs(shapes[tid] / (width / height) - 1) <= .05
        face = faces.get(shot["id"], {})
        kind = "reuse" if same else "crop" if shapes[tid] > width / height and face.get("faces") == 1 else "inspect"
        seen.append({"id": shot["id"], "clip": cid, "start": shot["start"], "end": shot["end"],
                     "kind": kind, "locked": shot["locked"], "take": tid})
    choices = {}
    for cid in dict.fromkeys(s["clip"] for s in seen):
        row = rows[cid]
        children = [s for s in tl["shots"] if s["clip"] == cid or (tl["takes"].get(s["take"]) or {}).get("clip") == cid]
        source_take = tl["latest"].get(cid)
        if row.get("still") or any(s["locked"] or s["take"] != source_take or s["clip"] != cid
                                   or s["in"] != s["start"] - round(row["start"] * FPS) for s in children):
            continue
        if not all(a <= s["start"] < s["end"] <= b for s in children):
            continue
        choices[cid] = clips.cost_of(row, res)
    if (clips.match_reference(d) or spend.held_everywhere(d)
            or any(c["state"] not in ("todo", "done") or (c["state"] == "todo" and c.get("task")) for c in cj["clips"])):
        choices = {}
    remaining = max(0, round(spend.cap_of(d) - spend.used_of(d) - spend.held_everywhere(d), 6))
    reserve = min(remaining, spend.reserve_left(d))
    proof = [tl["rev"], [a, b], target, source, seen, choices, remaining, reserve,
             [[tid, tl["takes"][tid]["size"], tl["takes"][tid]["mtime"]] for tid in sorted(frames)]]
    return {"rev": tl["rev"], "quote": hashlib.sha256(json.dumps(proof, sort_keys=True).encode()).hexdigest(),
            "target": target, "source": source, "start": a, "end": b, "shots": seen,
            "choices": choices if target != source else {}, "remaining": remaining, "reserve": reserve}


def shape_plan(d, target):
    return _shape_plan(Path(d), target, timeline.view(d))


def _variant_files(d, folder, tl, chosen):
    import paths
    for name in ("song", "design", "story"):
        if (d / name).is_dir():
            shutil.copytree(d / name, folder / name)
    (folder / "clips").mkdir()
    (folder / "work").mkdir()
    (folder / "edit").mkdir()
    for name in ("work/beatmap.json", "edit/lyrics.json", "edit/release.json"):
        if (d / name).is_file():
            shutil.copy2(d / name, folder / name)
    for path in (d / "clips").glob("*.txt"):
        shutil.copy2(path, folder / "clips" / path.name)
    for path in (d / "clips").glob("*_still.*"):
        shutil.copy2(path, folder / "clips" / path.name)

    cj = statusio.read(d / "clips/clips.json")
    kept_takes = {tid: t for tid, t in tl["takes"].items() if t["clip"] not in chosen}
    for take in kept_takes.values():
        if source := timeline.take_file(d, take):
            path = paths.inside(folder, take["file"])
            if not path:
                raise reviews.Blocked("ตำแหน่งไฟล์คลิปไม่ถูกต้อง")
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, path)
    fields = ("task", "pastTasks", "sent", "held", "runPid", "error", "credits")
    rows = []
    for row in cj["clips"]:
        fresh = {k: v for k, v in row.items() if k not in fields}
        if row["id"] in chosen:
            fresh = {k: v for k, v in fresh.items() if k not in ("head", "secs")}
            fresh.update(state="todo", version=0)
        rows.append(fresh)
    statusio.write(folder / "clips/clips.json", {**cj, "clips": rows})
    units = statusio.read(d / "clips/units.json", {"clips": []})
    retained = [{k: v for k, v in row.items() if k not in fields} for row in units["clips"] if row.get("version")]
    if retained:
        statusio.write(folder / "clips/units.json", {**units, "clips": retained})

    cut = {**tl, "rev": 0, "undo": [], "redo": [], "done": {}, "approved": {}, "takes": kept_takes,
           "latest": {cid: tid for cid, tid in tl["latest"].items() if tid in kept_takes},
           "shots": [{**s, "take": None} if s["clip"] in chosen else s for s in tl["shots"]]}
    cut.pop("budgetSettings", None)
    timeline._save(folder, cut)
    return rows


def aspect_variant(d, target, selected, quote_id, rev):
    """Create a separately budgeted draft. The usual approval flow handles every paid request."""
    from clips import mirror
    from new_master import _status
    d = Path(d).resolve()
    with timeline._locked(d):
        tl = timeline.view(d)
        plan = _shape_plan(d, target, tl)
        if rev != plan["rev"] or quote_id != plan["quote"]:
            raise timeline.Stale("ท่อนฮุกหรือราคาเปลี่ยนแล้ว ดูค่าใช้จ่ายอีกครั้ง")
        choices = plan["choices"]
        chosen = set(selected)
        if not chosen or not chosen <= choices.keys():
            raise reviews.Blocked("เลือกคลิปที่สร้างใหม่ได้จากรายการ")
        if sum(choices[cid] for cid in chosen) > plan["remaining"] - plan["reserve"]:
            raise reviews.Blocked("งบที่เหลือหลังกันเงินสำรองไม่พอสำหรับคลิปที่เลือก")
        key = hashlib.sha256((d.name + quote_id + ",".join(sorted(chosen))).encode()).hexdigest()[:16]
        name = f"aspect-{key}"
        dest = d.parent / name
        if (dest / "status.json").is_file():
            return name
        with tempfile.TemporaryDirectory(prefix=".aspect-", dir=d.parent) as temp:
            folder = Path(temp) / name
            folder.mkdir()
            rows = _variant_files(d, folder, tl, chosen)
            job = copy.deepcopy(statusio.read(d / "job.json"))
            job.update(id=name, title=f"{job.get('title') or 'MV'} · {target}",
                       created=datetime.datetime.now().isoformat(timespec="seconds"))
            job.setdefault("style", {})["aspect"] = target
            job["budget"] = {"capCredits": plan["remaining"], "reserveCredits": plan["reserve"],
                             "estimate": sum(choices[cid] for cid in chosen)}
            job["aspectVariant"] = {"from": d.name, "remake": sorted(chosen)}
            statusio.write(folder / "job.json", job)
            state = _status(folder, job, len(chosen), 0)
            state["message"] = "แผนสัดส่วนใหม่พร้อมตรวจราคา · ยังไม่ได้ส่งสร้าง"
            state["tasks"] = [task for task in state["tasks"] if task["key"] != "master"]
            statusio.write(folder / "status.json", state)
            (folder / ".cmd_cursor").write_text("0")
            mirror(folder, {"clips": rows})
            folder.rename(dest)
        return name
