"""Edits of a timeline as pure functions: each takes the timeline (a dict) and returns a new one. No files here.

Units are whole frames (FPS). A shot shows song frames [start, end) and takes its picture from a take (one video
file): `in` counts frames from the song position the take was made for (`take["start"]`), so a singing shot is in
sync exactly when shot["start"] == take["start"] + shot["in"].
"""
import hashlib

import reviews

FPS = 24
SPARE_S = 0.15        # the assembler may hold the last picture this long; more is "short"
SEEK_MARGIN_S = 1e-4  # lands on the wanted frame despite decimal rounding


def new_id(*parts):
    return "s" + hashlib.sha1(":".join(map(str, parts)).encode()).hexdigest()[:10]


def length(shot):
    return shot["end"] - shot["start"]


def rate_of(shot):
    return shot.get("dress", {}).get("rate", 1)


def used(shot, frames=None):
    """Recorded frames that pass while the shot shows this many frames (default: all of it)."""
    n = length(shot) if frames is None else frames
    return n if rate_of(shot) == 1 else round(n * rate_of(shot))


def index_of(tl, sid):
    for i, s in enumerate(tl["shots"]):
        if s["id"] == sid:
            return i
    raise reviews.Blocked("ไม่พบช็อตนี้แล้ว กรุณาโหลดลำดับภาพล่าสุด")


def _free(*shots):
    if any(s["locked"] for s in shots):
        raise reviews.Blocked("ช็อตนี้หรือช็อตติดกันล็อกอยู่ ปลดล็อกก่อนแก้")


def _with(tl, shots):
    return {**tl, "shots": shots}


# ---------- edits ----------

def move(tl, sid, to_index, keep="lengths"):
    """keep="lengths": every shot keeps its length, the ones in between shift. keep="cuts": the cuts stay where they
    are on the song and the pictures change places around locked shots."""
    shots, i = tl["shots"], index_of(tl, sid)
    if type(to_index) is not int or not 0 <= to_index < len(shots):
        raise reviews.Blocked("ตำแหน่งใหม่อยู่นอกเพลง")
    _free(shots[i])
    if to_index == i:
        return tl
    return _with(tl, _move_pictures(shots, i, to_index) if keep == "cuts" else _move_lengths(shots, i, to_index))


def _move_lengths(shots, i, to_index):
    low, high = min(i, to_index), max(i, to_index)
    if any(s["locked"] for s in shots[low:high + 1]):
        raise reviews.Blocked("มีช็อตที่ล็อกอยู่ระหว่างทาง ปลดล็อกก่อน หรือเลือกย้ายแบบคงจุดตัดเดิม")
    order = shots[:i] + shots[i + 1:]
    order = order[:to_index] + [shots[i]] + order[to_index:]
    at, out = shots[low]["start"], []
    for k, s in enumerate(order):
        if low <= k <= high:
            s = {**s, "start": at, "end": at + length(s)}
            at = s["end"]
        out.append(s)
    return out


def _move_pictures(shots, i, to_index):
    if shots[to_index]["locked"]:
        raise reviews.Blocked("ตำแหน่งปลายทางล็อกอยู่ ปลดล็อกก่อน")
    slots = [k for k, s in enumerate(shots) if not s["locked"]]
    pictures = [shots[k] for k in slots if k != i]
    pictures.insert(slots.index(to_index), shots[i])
    placed = dict(zip(slots, pictures))
    return [{**placed.get(k, s), "start": s["start"], "end": s["end"]} for k, s in enumerate(shots)]


def lock(tl, ids, locked=True):
    for sid in ids:
        index_of(tl, sid)
    return _with(tl, [{**s, "locked": bool(locked)} if s["id"] in ids else s for s in tl["shots"]])


def roll(tl, sid, frame):
    """Move the cut at the start of this shot. The pictures of both shots stay on their song time."""
    shots, i = tl["shots"], index_of(tl, sid)
    if i == 0:
        raise reviews.Blocked("ช็อตแรกเริ่มที่ต้นเพลงเสมอ")
    before, after = shots[i - 1], shots[i]
    _free(before, after)
    if type(frame) is not int or not before["start"] < frame < after["end"]:
        raise reviews.Blocked("จุดตัดต้องอยู่ระหว่างสองช็อตนี้")
    before = {**before, "end": frame}
    after = {**after, "in": after["in"] + used(after, frame - after["start"]), "start": frame}
    for s in (before, after):
        if s["take"] and not covers(tl["takes"].get(s["take"]), s):
            raise reviews.Blocked("ภาพที่สร้างไว้ยาวไม่ถึงจุดตัดนี้")
    return _with(tl, shots[:i - 1] + [before, after] + shots[i + 1:])


def split(tl, sid, frame):
    shots, i = tl["shots"], index_of(tl, sid)
    shot = shots[i]
    _free(shot)
    if type(frame) is not int or not shot["start"] < frame < shot["end"]:
        raise reviews.Blocked("เลือกจุดแบ่งภายในช็อต")
    taken, k = {s["id"] for s in shots}, 0
    while (fresh := new_id(sid, frame, tl["rev"], k)) in taken:
        k += 1
    second = {**shot, "id": fresh, "start": frame, "in": shot["in"] + used(shot, frame - shot["start"])}
    if "into" in second.get("dress", {}):  # the way in belongs to the first half
        second = {**second, "dress": {k: v for k, v in second["dress"].items() if k != "into"}}
    return _with(tl, shots[:i] + [{**shot, "end": frame}, second] + shots[i + 1:])


def join(tl, sid):
    """Join with the shot before it: only when both show one uninterrupted picture."""
    shots, i = tl["shots"], index_of(tl, sid)
    if i == 0:
        raise reviews.Blocked("ช็อตแรกไม่มีช็อตก่อนหน้าให้รวม")
    before, after = shots[i - 1], shots[i]
    _free(before, after)
    if not continuous(before, after):
        raise reviews.Blocked("รวมได้เฉพาะช็อตที่เป็นภาพต่อเนื่องจากไฟล์เดียวกัน")
    words = before["text"] if after["text"] in before["text"] else f"{before['text']}\n{after['text']}".strip()
    joined = {**before, "end": after["end"], "sung": before["sung"] or after["sung"], "text": words}
    return _with(tl, shots[:i - 1] + [joined] + shots[i + 1:])


def use_take(tl, sid, take_id):
    """Show another recorded take. The picture keeps its place in the song."""
    i = index_of(tl, sid)
    shot, take = tl["shots"][i], tl["takes"].get(take_id)
    _free(shot)
    if not take or (take["clip"] != shot["clip"] and take["kind"] != "patch"):
        raise reviews.Blocked("ไม่พบเวอร์ชันนี้ของช็อต")
    old = tl["takes"].get(shot["take"]) or take
    changed = {**shot, "take": take_id, "in": old["start"] + shot["in"] - take["start"]}
    if not covers(take, changed):
        raise reviews.Blocked("เวอร์ชันนี้มีภาพไม่พอสำหรับช็อต")
    return _with(tl, tl["shots"][:i] + [changed] + tl["shots"][i + 1:])


def patch(tl, take_id, start, end):
    """Show a reshoot between two frames. Shots that reach outside the range are cut there and keep their picture."""
    take = tl["takes"].get(take_id)
    if not take:
        raise reviews.Blocked("ไม่พบภาพที่สร้างใหม่")
    for frame in (start, end):
        inside = next((s for s in tl["shots"] if s["start"] < frame < s["end"]), None)
        if inside:
            tl = split(tl, inside["id"], frame)

    def replace(shot):
        if shot["end"] <= start or shot["start"] >= end:
            return shot
        _free(shot)
        new = {**shot, "take": take_id, "in": shot["start"] - take["start"]}
        if rate_of(shot) != 1:  # the new picture was made for this place in the song
            new["dress"] = {k: v for k, v in shot["dress"].items() if k != "rate"}
        if not covers(take, new):
            raise reviews.Blocked("ภาพที่สร้างใหม่ไม่ครอบคลุมช่วงนี้แล้ว")
        return new
    return _with(tl, [replace(s) for s in tl["shots"]])


# ---------- reading ----------

def _worn(shot, but=()):
    return {k: v for k, v in shot.get("dress", {}).items() if k not in but}


def continuous(a, b):
    """b goes on where a stops: same file, same look, no transition between them."""
    return (a["clip"] == b["clip"] and a["take"] == b["take"] and a["in"] + used(a) == b["in"]
            and _worn(a, ("into", "focus")) == _worn(b, ("focus",)))


def covers(take, shot):
    """The recorded file has a picture for every frame of the shot (spare handles count)."""
    if not take:
        return False
    first = take["head"] * FPS + shot["in"]
    return first >= -1e-6 and first + used(shot) <= (take["secs"] + SPARE_S) * FPS


def in_sync(tl, shot):
    take = tl["takes"].get(shot["take"])
    return not take or (shot["start"] == take["start"] + shot["in"] and rate_of(shot) == 1)


def seek_of(take, shot):
    return round(take["head"] + shot["in"] / FPS - (SEEK_MARGIN_S if shot["in"] else 0), 4)


def runs(tl):
    """Neighbouring shots that continue the same file, as (first shot, frames)."""
    out = []
    for s in tl["shots"]:
        if out and continuous(out[-1][-1], s):
            out[-1].append(s)
        else:
            out.append([s])
    return [(group[0], sum(length(s) for s in group)) for group in out]


def fingerprint(tl, shot):
    take = tl["takes"].get(shot["take"]) or {}
    worn = _worn(shot, ("focus",))  # added only when there is something: approvals of plain cuts stay valid
    return [shot["start"], shot["end"], shot["in"], shot["take"], take.get("size"), take.get("mtime"), *([worn] if worn else [])]


def fingerprints(tl):
    return {s["id"]: fingerprint(tl, s) for s in tl["shots"]}
