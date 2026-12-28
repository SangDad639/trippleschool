"""Editing the board before the pictures exist.

While a clip has not been sent to KIE, its shots are still a plan: moving, cutting or rewriting them rewrites
clips/clips.json and clips/<id>.txt too. settle() works out those files; timeline.py saves them together with the
timeline in one step that a crash cannot tear apart. Clips that were filmed (or are being made) are never rewritten.
"""
import re
from pathlib import Path

import reviews
import shot_text
from timeline_ops import FPS, index_of, split

HANDLE_S = 0.3
MIN_CLIP_S, MAX_CLIP_S = 1.0, 44.4
MAX_TEXT, MAX_REFS = 4000, 10
FOLDERS = {"chars": "cast", "location": "locations", "props": "props"}
PICTURES = {".jpg", ".jpeg", ".png", ".webp"}
WORDS = ("line", "section", "kind")  # these belong to the time in the song, not to the picture


# ---------- edits ----------

def _shot_free(tl, sid):
    shot = tl["shots"][index_of(tl, sid)]
    if shot["locked"]:
        raise reviews.Blocked("ช็อตนี้ล็อกอยู่ ปลดล็อกก่อนแก้")
    return shot


def describe(tl, sid, text):
    """New words for one shot. For a filmed shot they are used when it is made again."""
    _shot_free(tl, sid)
    text = text.strip() if isinstance(text, str) else ""
    if not text or len(text) > MAX_TEXT:
        raise reviews.Blocked(f"คำอธิบายช็อตต้องมี 1–{MAX_TEXT:,} ตัวอักษร")
    if any(shot_text.SHOT_LINE.match(line) for line in text.splitlines()):
        raise reviews.Blocked("เขียนเฉพาะช็อตนี้ ไม่ต้องใส่คำว่า Shot และเลขช็อต")
    return {**tl, "shots": [{**s, "text": text} if s["id"] == sid else s for s in tl["shots"]]}


def known(d):
    """Names that have a reference picture: {"chars": [...], "location": [...], "props": [...]}."""
    return {key: sorted({p.stem for p in (Path(d) / "design" / folder).glob("*") if p.suffix.lower() in PICTURES})
            for key, folder in FOLDERS.items()}


def cast(tl, sid, *, chars=None, location=None, props=None, known):
    """Who is in this clip and where. Reference pictures belong to the whole clip, not to one shot."""
    clip = _shot_free(tl, sid)["clip"]
    if any(s["locked"] for s in tl["shots"] if s["clip"] == clip):
        raise reviews.Blocked("คลิปนี้มีช็อตที่ล็อกอยู่ ปลดล็อกก่อนเปลี่ยนนักแสดงหรือฉาก")
    now = tl["cast"].get(clip) or {"chars": [], "location": "", "props": []}
    want = {"chars": now["chars"] if chars is None else list(chars), "props": now["props"] if props is None else list(props),
            "location": now["location"] if location is None else location}
    for key in FOLDERS:
        names = [want[key]] if key == "location" else want[key]
        unknown = [str(n) for n in names if n and n not in known[key]]
        if unknown:
            raise reviews.Blocked("ยังไม่มีภาพอ้างอิงของ " + ", ".join(unknown))
    if len(want["chars"]) + len(want["props"]) + bool(want["location"]) > MAX_REFS:
        raise reviews.Blocked(f"ใช้ภาพอ้างอิงได้ไม่เกิน {MAX_REFS} ภาพต่อคลิป")
    return {**tl, "cast": {**tl["cast"], clip: want}}


def cut_clip(tl, frame):
    """The clip that runs through this frame becomes two clips; every shot keeps its place."""
    inside = next((s for s in tl["shots"] if s["start"] < frame < s["end"]), None)
    if inside:
        tl = split(tl, inside["id"], frame)
    i = next((k for k, s in enumerate(tl["shots"]) if s["start"] == frame), 0)
    if not i or tl["shots"][i - 1]["clip"] != tl["shots"][i]["clip"]:
        return tl
    old = tl["shots"][i]["clip"]
    new = _next_id(tl)
    shots = [{**s, "clip": new} if k >= i and s["clip"] == old else s for k, s in enumerate(tl["shots"])]
    return {**tl, "shots": shots, "cast": {**tl["cast"], new: tl["cast"].get(old) or {"chars": [], "location": "", "props": []}}}


def _next_id(tl):
    numbers = [int(m.group(1)) for c in {*tl["cast"], *(s["clip"] for s in tl["shots"])} if (m := re.fullmatch(r"c(\d+)", c))]
    return f"c{max(numbers, default=0) + 1:02d}"


def _clip_edges(tl):
    """Frames where a clip starts or ends."""
    shots = tl["shots"]
    return [0, *(b["start"] for a, b in zip(shots, shots[1:]) if a["clip"] != b["clip"]), shots[-1]["end"]]


HOOK_S = (15, 30)


def choose_hook(tl, start, end):
    """Cut the plan at both ends of the hook. An end that would leave a tiny clip moves to the cut that is there."""
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= tl["frames"]:
        raise reviews.Blocked("ช่วงฮุกอยู่นอกเพลง")
    edges = _clip_edges(tl)

    def settle_on(frame):
        near = min(edges, key=lambda e: abs(e - frame))
        return near if abs(near - frame) < MIN_CLIP_S * FPS else frame
    start, end = settle_on(start), settle_on(end)
    if not HOOK_S[0] * FPS - FPS <= end - start <= HOOK_S[1] * FPS + FPS:
        raise reviews.Blocked(f"ท่อนฮุกต้องยาว {HOOK_S[0]}–{HOOK_S[1]} วินาที")
    return {**cut_clip(cut_clip(tl, start), end), "hook": [start, end]}


def still(tl, sid, on):
    """Show a still picture with a slow move for this shot instead of a paid video."""
    shot = _shot_free(tl, sid)
    if on and shot_text.SINGS.search(shot["text"]):
        raise reviews.Blocked("ช็อตนี้มีคนร้องต่อหน้ากล้อง ภาพนิ่งขยับปากไม่ได้")
    if on:
        tl = cut_clip(cut_clip(tl, shot["start"]), shot["end"])
    clip = tl["shots"][index_of(tl, sid)]["clip"]
    people = tl["cast"].get(clip) or {"chars": [], "location": "", "props": []}
    return {**tl, "cast": {**tl["cast"], clip: {**{k: v for k, v in people.items() if k != "still"}, **({"still": True} if on else {})}}}


# ---------- following the plan ----------

def is_plan(row):
    """Nothing was sent to KIE for this clip yet."""
    return not (row.get("version") or row.get("task") or row.get("sent") or row.get("state") == "run")


def _look(s):
    return s["start"], s["end"], s["clip"], s["text"]


def _touched(before, after):
    old, new = ({s["id"]: _look(s) for s in tl["shots"]} for tl in (before, after))
    clips = {(new.get(k) or old[k])[2] for k in {**old, **new} if old.get(k) != new.get(k)}
    return clips | {c for c in {**before["cast"], **after["cast"]} if before["cast"].get(c) != after["cast"].get(c)}


def _only_words(before, after):
    """True when no shot changed its time, order or cast: new words for filmed shots are kept in the timeline only."""
    return ([(s["id"], *_look(s)[:3]) for s in before["shots"]] == [(s["id"], *_look(s)[:3]) for s in after["shots"]]
            and before["cast"] == after["cast"])


def settle(before, after, cj):
    """(timeline, clip plan or None, {clip id: new text}). Raises Blocked for edits that mix plan and footage."""
    rows = _with_new_clips(before, after, {c["id"]: c for c in cj["clips"]})
    touched = _touched(before, after)
    plans = {c for c in touched if is_plan(rows[c])}
    if not plans:
        if before["cast"] != after["cast"]:
            raise reviews.Blocked("คลิปนี้สร้างแล้ว เปลี่ยนนักแสดงหรือฉากได้ตอนสั่งสร้างใหม่")
        busy = sorted(c for c in touched if not rows[c].get("version"))
        if busy and not _only_words(before, after):
            raise reviews.Blocked(f"{', '.join(busy)} กำลังสร้างอยู่ รอให้เสร็จก่อนแก้")
        return after, None, {}
    if touched - plans:
        raise reviews.Blocked("ช็อตที่ยังไม่มีภาพสลับกับช็อตที่สร้างแล้วไม่ได้ สร้างคลิปที่เหลือให้ครบก่อน")
    shots = _regroup(before["shots"], after["shots"])
    people = {**after["cast"], **_people(before, after, shots)}
    groups = {}
    for s in shots:
        groups.setdefault(s["clip"], []).append(s)
    new_rows = [_row(rows[cid], group, cj, after["seconds"], people.get(cid)) if is_plan(rows[cid]) else rows[cid]
                for cid, group in groups.items()]
    starts = {r["id"]: s[0]["start"] for r, s in zip(new_rows, groups.values())}
    shots = [{**s, "in": s["start"] - starts[s["clip"]]} if is_plan(rows[s["clip"]]) else s for s in shots]
    shots = _numbered(shots, {c for c in groups if is_plan(rows[c])})
    texts = _texts(after["texts"], new_rows, shots, {c for c in groups if is_plan(rows[c])})
    plan = {**cj, "clips": new_rows}
    tl = {**after, "shots": shots, "texts": {**{c: t for c, t in after["texts"].items() if c in groups}, **texts},
          "cast": {c: v for c, v in people.items() if c in groups}}
    return tl, (plan if plan != cj else None), {c: t for c, t in texts.items() if t != before["texts"].get(c)}


UNSENT = {"state": "todo", "error": "", "held": 0, "sent": "", "task": "", "pastTasks": [], "runPid": 0}


def _with_new_clips(before, after, rows):
    """A clip cut out of another one starts as a copy of that one's plan row, without what happened to it."""
    out = dict(rows)
    for s in after["shots"]:
        if s["clip"] not in out:
            source = next(b["clip"] for b in before["shots"] if b["start"] <= s["start"] < b["end"])
            if not is_plan(rows[source]):
                raise reviews.Blocked("คลิปนี้สร้างแล้ว แบ่งเป็นคลิปใหม่ไม่ได้")
            row = rows[source]
            out[s["clip"]] = {**row, **{k: v for k, v in UNSENT.items() if k in row}, "id": s["clip"]}
    return out


def _moved(before, after):
    """The one shot that changed places, or None."""
    a, b = [s["id"] for s in before], [s["id"] for s in after]
    if a == b or sorted(a) != sorted(b):
        return None
    first = next(i for i, (x, y) in enumerate(zip(a, b)) if x != y)
    for sid in (a[first], b[first]):
        if [x for x in a if x != sid] == [x for x in b if x != sid]:
            return sid
    return None


def _regroup(before, after):
    """A shot that landed inside another long part becomes part of it. Clips with a single shot travel whole."""
    sid = _moved(before, after)
    if sid is None:
        return after
    i = next(k for k, s in enumerate(after) if s["id"] == sid)
    own = after[i]["clip"]
    left = after[i - 1]["clip"] if i else None
    right = after[i + 1]["clip"] if i + 1 < len(after) else None
    alone = sum(s["clip"] == own for s in before) == 1
    if left is not None and left == right:
        clip = left
    elif alone or own in (left, right):
        clip = own
    else:
        clip = left if left is not None else right
    return after[:i] + [{**after[i], "clip": clip}] + after[i + 1:]


def _people(before, after, shots):
    """The people and props a moved shot names come along to its new clip."""
    out = {}
    was = {s["id"]: s["clip"] for s in before["shots"]}
    for s in shots:
        source = before["cast"].get(was.get(s["id"]))
        if not source or was[s["id"]] == s["clip"]:
            continue
        target = out.get(s["clip"]) or after["cast"].get(s["clip"]) or {"chars": [], "location": "", "props": []}
        named = {key: [n for n in source[key] if n not in target[key]
                       and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", s["text"], re.I)] for key in ("chars", "props")}
        out[s["clip"]] = {**target, **{key: [*target[key], *named[key]] for key in named}}
    return out


def _row(row, group, cj, seconds, people):
    """The plan row of an unfilmed clip after its shots changed."""
    at = lambda frame: seconds.get(str(frame), round(frame / FPS, 3))  # noqa: E731
    start, end = at(group[0]["start"]), at(group[-1]["end"])
    if not MIN_CLIP_S <= end - start <= MAX_CLIP_S + 1e-6:
        raise reviews.Blocked(f"{row['id']} จะยาว {end - start:.1f} วินาที แต่สร้างได้ครั้งละ {MIN_CLIP_S:g}–{MAX_CLIP_S:g} วินาที")
    sung = max(cj["clips"], key=lambda c: min(c["end"], end) - max(c["start"], start))
    changed = (start, end) != (row["start"], row["end"])
    return {**{k: v for k, v in row.items() if k != "still"}, **({k: sung[k] for k in WORDS if k in sung} if changed else {}), "start": start, "end": end,
            "dur": round(end - start, 3), **(people or {})}


def _numbered(shots, plans):
    count, out = {}, []
    for s in shots:
        count[s["clip"]] = count.get(s["clip"], 0) + 1
        out.append({**s, "n": count[s["clip"]]} if s["clip"] in plans else s)
    return out


def _texts(texts, rows, shots, plans):
    """The files of the unfilmed clips. One that already says the same is kept word for word."""
    out = {}
    for row in rows:
        if row["id"] not in plans:
            continue
        mine = [s for s in shots if s["clip"] == row["id"]]
        old = texts.get(row["id"], "")
        head = head_of(row)
        same = [(s["start"], s["end"], s["text"]) for s in shots_of(row, old, head)] == [(s["start"], s["end"], s["text"]) for s in mine]
        out[row["id"]] = old if same else render_text(row, old, mine)
    return out


def head_of(row):
    """Seconds of spare handle before the clip."""
    return row["start"] - max(0.0, row["start"] - HANDLE_S)


def render_text(row, old, mine):
    """The text file for these shots; the lines about the whole clip are kept from the old file."""
    head = head_of(row)
    before, _ = shot_text.parse(old, lambda at, last: True)
    if len(mine) == 1 and not mine[0]["timed"]:
        return "\n".join([*before, shot_text.line_of(1, mine[0]["text"])]) + "\n"
    first = mine[0]["start"]
    cuts = [0.0] + [round(head + (s["start"] - first) / FPS, 3) for s in mine[1:]] + [round(head + row["end"] - row["start"], 3)]
    lines = [shot_text.line_of(n, s["text"], (cuts[n - 1], cuts[n])) for n, s in enumerate(mine, 1)]
    return "\n".join([*before, *lines]) + "\n"


def shots_of(clip, text, head):
    """One shot per timed `Shot N` line of a clip, or one shot for the whole clip (without ids)."""
    a, b = round(clip["start"] * FPS), round(clip["end"] * FPS)
    frame = lambda at: round((clip["start"] - head + at) * FPS)  # noqa: E731
    _, blocks = shot_text.parse(text, lambda at, last: max(a, frame(last or 0)) < frame(at) < b)
    blocks = blocks or [{"at": None, "n": 1, "text": ""}]
    starts = [a] + [frame(block["at"]) for block in blocks[1:]] + [b]
    whole = len(blocks) == 1
    return [{"clip": clip["id"], "n": block["n"], "start": starts[i], "end": starts[i + 1], "in": starts[i] - a, "take": None,
             "locked": False, "timed": block["at"] is not None, "text": block["text"],
             "sung": bool(shot_text.SINGS.search(block["text"])) or (whole and clip.get("kind") == "vocal")}
            for i, block in enumerate(blocks)]
