"""Smart Reshoot: make a few seconds again without touching the rest.

An order is a row in clips/units.json (same fields as clips/clips.json, ids r01, r02 ...) with its own text
clips/r01.txt. The user agrees to the price in the page, the AI rewrites the text to the note, then
`clips.py reshoot . r01` makes it. The result is only offered: the timeline changes when the user takes it
(timeline.patch), and undo or the older take brings the first picture back.
"""
import datetime
import math
import re
import sys
from pathlib import Path

import entitlement
import reviews
import spend
import statusio
import storyboard
import timeline
from timeline_ops import FPS

MIN_RANGE_S = 0.5
MAX_CLIP_S = storyboard.MAX_CLIP_S
MAX_NOTE = 2000
WAITING = ("todo", "error")


def book(d):
    return Path(d) / "clips" / spend.UNITS


def units(d):
    return statusio.read(book(d), {"clips": []})["clips"]


def find(d, uid):
    return next((u for u in units(d) if u["id"] == uid), None)


# ---------- price ----------

def _seconds(tl, frame):
    return tl["seconds"].get(str(frame), round(frame / FPS, 3))


def _offer(key, tl, windows, rate, why=""):
    import clips
    parts = [{"start": a, "end": b, "seconds": clips.call_window({"start": _seconds(tl, a), "end": _seconds(tl, b)})[1]}
             for a, b in windows]
    secs = sum(p["seconds"] for p in parts)
    return {"key": key, "start": windows[0][0], "end": windows[-1][1], "windows": parts, "seconds": secs,
            "credits": secs * rate, "baht": secs * rate * spend.BAHT, "ok": not why, "why": why}


def _range_problem(start, end):
    long = (end - start) / FPS
    if long < MIN_RANGE_S:
        return f"สั้นเกินไป เลือกอย่างน้อย {MIN_RANGE_S:g} วินาที"
    if long > MAX_CLIP_S + 1e-6:
        return f"ยาว {long:.1f} วินาที แต่โมเดลสร้างต่อเนื่องได้ครั้งละไม่เกิน {MAX_CLIP_S:g} วินาที"
    return ""


def _check_range(tl, start, end):
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= tl["frames"]:
        raise reviews.Blocked("ช่วงเวลาอยู่นอกเพลง")


def options(d, start, end):
    """What can be made again for this range, each with its price. Nothing is sent."""
    import clips
    d = Path(d)
    tl, rate = timeline.view(d), clips.RATE[clips.video_resolution(d) or "480P"]
    _check_range(tl, start, end)
    inside = [s for s in tl["shots"] if s["start"] < end and s["end"] > start]
    why = _range_problem(start, end)
    out = [_offer("range", tl, [(start, end)], rate, why)]
    if (end - start) / FPS > MAX_CLIP_S:
        n = math.ceil((end - start) / FPS / MAX_CLIP_S)
        marks = [start + round((end - start) * k / n) for k in range(n + 1)]
        out.append(_offer("pieces", tl, list(zip(marks, marks[1:])), rate))
    whole = (inside[0]["start"], inside[-1]["end"])
    if whole != (start, end):
        out.append(_offer("shots", tl, [whole], rate, _range_problem(*whole)))
    names = {s["clip"] for s in inside}
    rows = [c for c in statusio.read(d / "clips" / "clips.json")["clips"] if c["id"] in names]
    out.append({**_offer("clip", tl, [(round(c["start"] * FPS), round(c["end"] * FPS)) for c in rows], rate),
                "clips": [c["id"] for c in rows]})
    return out


# ---------- ordering ----------

def order(d, start, end, *, note, credits, request, rev):
    """Save the agreed order and tell the AI. The same request twice is one order."""
    d = Path(d)
    if not isinstance(request, str) or not request or not isinstance(note, str) or len(note) > MAX_NOTE:
        raise reviews.Blocked("คำสั่งสร้างใหม่ไม่ครบ กรุณาโหลดหน้าใหม่")
    with statusio.lock(book(d)):
        rows = units(d)
        same = next((u for u in rows if u.get("request") == request), None)
        if same:
            return same
        tl = timeline.view(d)
        if rev != tl["rev"]:
            raise timeline.Stale("ลำดับภาพเปลี่ยนแล้ว โหลดล่าสุดให้แล้ว กรุณาเลือกช่วงอีกครั้ง")
        _check_range(tl, start, end)
        waiting = next((u for u in rows if u["state"] in (*WAITING, "run") and u["start"] * FPS < end - .5 and u["end"] * FPS > start + .5), None)
        if waiting:
            raise reviews.Blocked(f"ช่วงนี้สั่งสร้างใหม่ไว้แล้ว ({waiting['id']}) รอผลก่อน หรือยกเลิกคำสั่งเดิมแล้วสั่งใหม่")
        price = _agreed(d, tl, start, end, credits)
        unit = _unit(d, tl, start, end, len(rows) + 1, note.strip(), price, request)
        timeline.put_file(d / "clips" / f"{unit['id']}.txt", _text(tl, unit, start, end))
        statusio.write(book(d), {"clips": [*rows, unit]})
    reviews.submit(d, {"action": "reshoot", "gate": None, "unit": unit["id"], "note": unit["note"], "at": unit["at"]})
    return unit


def _agreed(d, tl, start, end, credits):
    inside = [s for s in tl["shots"] if s["start"] < end and s["end"] > start]
    if any(s["locked"] for s in inside):
        raise reviews.Blocked("ช่วงนี้มีช็อตที่ล็อกอยู่ ปลดล็อกก่อนสร้างใหม่")
    if any(not s["take"] for s in inside):
        raise reviews.Blocked("ช่วงนี้ยังไม่มีภาพ สร้างคลิปตามแผนก่อน")
    offer = options(d, start, end)[0]
    if not offer["ok"]:
        raise reviews.Blocked(offer["why"])
    if credits != offer["credits"]:
        raise reviews.Blocked(f"ราคาตอนนี้ {offer['credits']:g} เครดิต (~฿{offer['baht']:.0f}) กรุณายืนยันราคาใหม่")
    text, over = spend.over_cap(d, [], offer["credits"])
    if over:
        raise reviews.Blocked(f"เกินเพดานงบของงานนี้ เพิ่มเพดานก่อน · {text.split(' (job')[0]}")
    return offer["credits"]


def _unit(d, tl, start, end, number, note, credits, request):
    inside = [s for s in tl["shots"] if s["start"] < end and s["end"] > start]
    longest = max(inside, key=lambda s: min(s["end"], end) - max(s["start"], start))
    people = [tl["cast"].get(s["clip"]) or {} for s in inside]
    merged = {key: list(dict.fromkeys(n for p in people for n in p.get(key) or [])) for key in ("chars", "props")}
    a, b = _seconds(tl, start), _seconds(tl, end)
    return {"id": f"r{number:02d}", "start": a, "end": b, "dur": round(b - a, 3), "kind": "patch", "section": "", "line": "",
            **merged, "location": (tl["cast"].get(longest["clip"]) or {}).get("location") or "", "state": "todo", "version": 0,
            "note": note, "request": request, "held": credits, "approved": credits,
            "at": datetime.datetime.now().isoformat(timespec="seconds")}


def _text(tl, unit, start, end):
    """The present words of the range, timed for the new take."""
    shots = [{**s, "start": max(s["start"], start), "end": min(s["end"], end), "timed": True}
             for s in tl["shots"] if s["start"] < end and s["end"] > start]
    if len(shots) == 1:
        shots = [{**shots[0], "timed": False}]
    return storyboard.render_text(unit, "", shots)


def cancel(d, uid, checked=False):
    """Withdraw an order that was not sent yet. checked: the user saw that the KIE history has no task for a lost answer."""
    def fn(data):
        unit = next((u for u in data["clips"] if u["id"] == uid), None)
        if not unit or unit["state"] not in WAITING or unit.get("task") or unit.get("sent") and not checked:
            raise reviews.Blocked("ยกเลิกไม่ได้ ช็อตนี้ส่งสร้างไปแล้ว")
        unit.update(state="cancelled", held=0, sent="")
    return statusio.update(book(d), fn)


# ---------- making ----------

def run(a):
    """clips.py reshoot <project> <r01>: make one agreed order. Never pays twice, never more than agreed."""
    import clips
    d = Path(a.project).resolve()
    reviews.check_project(d, "video")
    if not re.fullmatch(r"r\d+", a.id):
        sys.exit("ใส่รหัสช็อตที่สั่งสร้างใหม่ เช่น r01")
    unit = find(d, a.id)
    if not unit or unit["state"] not in WAITING and not clips.stale_run(unit):
        sys.exit(f"{a.id}: " + ("ไม่พบคำสั่งนี้" if not unit else {"done": "สร้างเสร็จแล้ว", "cancelled": "ผู้ใช้ยกเลิกแล้ว"}.get(
            unit["state"], "กำลังสร้างอยู่")))
    if spend.unsure(unit) and not a.resend:
        sys.exit(spend.unsure_text([unit]))
    res = clips.video_resolution(d) or "480P"
    if not clips.resumes(unit, False):
        entitlement.require("create")
        price = clips.cost_of(unit, res)
        if price > unit["approved"]:
            raise reviews.Blocked(f"{a.id}: ราคาใหม่ {price:g} เครดิต สูงกว่าที่ยืนยันไว้ {unit['approved']:g} ให้ผู้ใช้สั่งใหม่ในหน้าลำดับภาพ")
        _check_text(d, unit)
    clips.send(d, clips.claim_clips(d, [unit], False, res=res, may_exceed=False), res)
    done = find(d, a.id)
    if done["state"] != "done":
        sys.exit(f"{a.id}: {done.get('error') or 'ยังไม่เสร็จ'}" + (f"\n{spend.unsure_text([done])}" if spend.unsure(done) else ""))
    print(f"{a.id} done: ให้ผู้ใช้เทียบก่อน/หลังแล้วกดใช้ในหน้าลำดับภาพ")


def _check_text(d, unit):
    import clips
    text = (d / "clips" / f"{unit['id']}.txt").read_text(encoding="utf-8-sig").strip()
    gaps = clips.shot_gaps(text, unit["dur"], False)
    if not text or not any(clips.SHOT.match(line) for line in text.splitlines()):
        gaps.append("write numbered Shot lines")
    try:
        clips.refs_for(d, unit)
    except ValueError as e:
        gaps.append(str(e))
    if gaps:
        sys.exit(f"{unit['id']}: " + "; ".join(gaps))
