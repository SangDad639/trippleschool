"""What the storyboard page (ui/editor/) reads and asks for. start.py checks the account and passes requests here.

Reading never writes. Every change names the revision the page was showing and an id for the click, so an old page or
a double click cannot change the cut twice. Nothing in this file sends work to KIE.
"""
import datetime
from pathlib import Path
from urllib.parse import quote

import budget
import dressing
import hook
import local_jobs
import lyric_edit
import modes
import reshoot
import reviews
import shot_text
import spend
import statusio
import stills
import storyboard
import studio_api
import timeline
from timeline_ops import FPS

MAX_IDS = 500


# ---------- reading ----------

def _url(d, rel, stamp=None):
    path = f"/projects/{quote(Path(d).name)}/{quote(rel)}"
    return f"{path}?v={stamp}" if stamp is not None else path


def _optional(path, default):
    try:
        return statusio.read(path)
    except (FileNotFoundError, ValueError):
        return default


def _pictures(d):
    """{"chars": {name: picture url}, "location": ..., "props": ...}"""
    out = {}
    for key, folder in storyboard.FOLDERS.items():
        files = {p.stem: p for p in sorted((Path(d) / "design" / folder).glob("*")) if p.suffix.lower() in storyboard.PICTURES}
        out[key] = {name: _url(d, f"design/{folder}/{p.name}", int(p.stat().st_mtime)) for name, p in files.items()}
    return out


def _takes(d, tl):
    out = {}
    for tid, take in tl["takes"].items():
        file = timeline.take_file(d, take)
        out[tid] = {"clip": take["clip"], "kind": take["kind"], "version": take["version"], "credits": take["credits"],
                    "start": take["start"], "head": take["head"], "secs": take["secs"],
                    "url": _url(d, file.relative_to(d).as_posix(), take["mtime"] // 1_000_000) if file else None}
    return out


def _shots(d, tl, rows, takes):
    review, why = set(timeline.needs_review(d, tl)), {p["id"]: p["why"] for p in timeline.problems(d, tl)}
    edited = timeline.exists(d)
    out = []
    for s in tl["shots"]:
        row, take = rows[s["clip"]], tl["takes"].get(s["take"])
        camera, action = shot_text.label(s["text"])
        cast = tl["cast"].get(s["clip"]) or {"chars": [], "location": "", "props": []}
        out.append({**{k: s[k] for k in ("id", "clip", "n", "start", "end", "in", "take", "locked", "sung", "text")}, **cast,
                    "camera": camera, "action": action, "state": row.get("state"), "error": row.get("error") or "",
                    "plan": storyboard.is_plan(row), "still": bool(row.get("still")), "sync": timeline.in_sync(tl, s), "review": edited and s["id"] in review,
                    "problem": why.get(s["id"], ""), "url": takes[s["take"]]["url"] if take else None,
                    "seek": timeline.seek_of(take, s) if take else 0, "dress": s.get("dress") or {}})
    return out


def _units(d, tl):
    used = {s["take"] for s in tl["shots"]}
    out = []
    for u in reshoot.units(d):
        take = f"{u['id']}v{u['version']}" if u.get("version") else None
        out.append({"id": u["id"], "state": u["state"], "error": u.get("error") or "", "note": u["note"], "credits": u["approved"],
                    "start": round(u["start"] * FPS), "end": round(u["end"] * FPS), "take": take, "used": take in used,
                    "unsure": spend.unsure(u)})
    return out


def _budget(d, cj):
    import clips
    try:
        rate = clips.RATE[clips.video_resolution(d) or "480P"]
    except SystemExit:  # a model this version cannot make: the board still opens
        rate = 0
    todo = [c for c in cj["clips"] if storyboard.is_plan(c)]
    stills = [c for c in todo if c.get("still")]
    each = budget.image_price(_optional(d / "job.json", {}))
    return {"used": spend.used_of(d), "held": spend.held_everywhere(d), "cap": spend.cap_of(d), "reserve": spend.reserve_of(d), "reserveLeft": spend.reserve_left(d),
            "res": clips.video_resolution(d) or "480P" if rate else None, "rate": rate, "baht": spend.BAHT,
            "todo": sum(clips.call_window(c)[1] for c in todo if not c.get("still")) * rate, "todoClips": len(todo),
            "started": len(todo) < len(cj["clips"]), "stills": len(stills), "images": len(stills) * (each or 0), "imagePrice": each}


def _gate(st):
    gate = st.get("gate") or {}
    return {k: gate[k] for k in ("title", "stale", "auto") if k in gate} if gate and not gate.get("answered") else None


def _marks(d):
    beats = _optional(d / "work/beatmap.json", {})
    try:
        lines = lyric_edit.load(d)["lines"]
    except reviews.Blocked:
        lines = []
    return {"beats": beats.get("beats") or [], "downbeats": beats.get("downbeats") or [],
            "sections": [{"start": s[0], "name": str(s[1])} for s in beats.get("sections") or []],
            "lines": [{k: line[k] for k in ("start", "end", "text")} for line in lines], "looks": dressing.PRESETS}


def _mode(d):
    mode = modes.of(_optional(Path(d) / "job.json", {}))
    return {"id": mode["id"], "name": mode["name"], "kind": mode["kind"]}


def _bare(d):
    """A project without clips (Lyric Video, Visualizer, or not planned yet): the song, its words and its pictures."""
    song = d / "song/song.mp3"
    seconds = studio_api._seconds(d)
    if not seconds:
        raise reviews.Blocked("งานนี้ยังไม่มีเพลงที่วิเคราะห์แล้ว")
    st = _optional(d / "status.json", {})
    money = {"used": spend.used_of(d), "held": 0, "cap": spend.cap_of(d), "reserve": 0, "reserveLeft": 0, "res": None, "rate": 0, "baht": spend.BAHT, "todo": 0, "todoClips": 0,
             "started": False, "stills": 0, "images": 0, "imagePrice": None}
    return {"plan": False, "mode": _mode(d), "work": local_jobs.current(d), "rev": 0, "fps": FPS, "frames": round(seconds * FPS), "edited": False,
            "song": {"url": _url(d, "song/song.mp3", int(song.stat().st_mtime))}, "shots": [], "takes": {}, "units": [], "known": _pictures(d), "budget": money, "gate": _gate(st),
            "state": st.get("state"), "hook": None, "hookCredits": 0, "stillsMissing": [], "canUndo": False, "canRedo": False, "needsAssemble": False, "delivery": "", **_marks(d)}


def document(d):
    import clips
    d = Path(d)
    if not (d / "clips/clips.json").exists():
        return _bare(d)
    tl = timeline.view(d)
    cj = statusio.read(d / "clips/clips.json")
    st = _optional(d / "status.json", {})
    takes = _takes(d, tl)
    song = d / "song/song.mp3"
    delivery = _delivery(d, tl)
    return {"plan": True, "mode": _mode(d), "work": local_jobs.current(d), "rev": tl["rev"], "fps": FPS, "frames": tl["frames"], "edited": timeline.exists(d),
            "song": {"url": _url(d, "song/song.mp3", int(song.stat().st_mtime)) if song.exists() else None},
            "shots": _shots(d, tl, {c["id"]: c for c in cj["clips"]}, takes), "takes": takes, "units": _units(d, tl),
            "known": _pictures(d), "budget": _budget(d, cj), "gate": _gate(st), "state": st.get("state"),
            "hook": tl.get("hook"), "hookCredits": _hook_credits(d, tl, cj),
            "hookFile": _url(d, "final/hook.mp4", int((d / "final/hook.mp4").stat().st_mtime)) if (d / "final/hook.mp4").is_file() else None,
            "aspectVariant": bool(_optional(d / "job.json", {}).get("aspectVariant")),
            "hasDecision": bool(st.get("gate")), "aspect": clips.aspect(d),
            "stillsMissing": _stills_missing(d, cj), "canUndo": bool(tl["undo"]), "canRedo": bool(tl["redo"]), "needsAssemble": bool(delivery), "delivery": delivery,
            **_marks(d)}


def _hook_credits(d, tl, cj):
    """What the clips of the chosen hook that are not made yet cost."""
    import clips
    try:
        res = clips.video_resolution(d) or "480P"
    except SystemExit:
        return 0
    return sum(clips.cost_of(c, res) for c in hook.rows(tl, cj)[0] if storyboard.is_plan(c))


def _stills_missing(d, cj):
    return [c["id"] for c in cj["clips"] if c.get("still") and storyboard.is_plan(c) and not stills.picture(d, c["id"])]


def _delivery(d, tl):
    """Why the finished file is out of date, "" when it is not (or when there is none yet)."""
    if not timeline.exists(d):
        return ""
    ready = [p for p in (d / "final").glob("*.mp4") if p.is_file()]
    if ready:
        return timeline.delivery_problem(d, max(ready, key=lambda p: p.stat().st_mtime))
    return "" if timeline.problems(d, tl) else "ยังไม่ได้ประกอบ MV จากลำดับภาพนี้"


# ---------- changing ----------

def _bad():
    return ValueError("คำสั่งแก้ไขไม่ถูกต้อง กรุณาโหลดหน้าใหม่")


def _text(op, key):
    if not isinstance(op.get(key), str):
        raise _bad()
    return op[key]


def _number(op, key):
    if type(op.get(key)) is not int:
        raise _bad()
    return op[key]


def _names(op, key):
    value = op.get(key)
    if value is not None and (not isinstance(value, list) or len(value) > MAX_IDS or not all(isinstance(v, str) for v in value)):
        raise _bad()
    return value


def _move(d, op):
    keep = op.get("keep", "lengths")
    if keep not in ("lengths", "cuts"):
        raise _bad()
    sid, to = _text(op, "id"), _number(op, "to")
    return lambda tl: timeline.move(tl, sid, to, keep=keep)


def _lock(d, op):
    ids = _names(op, "ids")
    if not ids or type(op.get("locked")) is not bool:
        raise _bad()
    return lambda tl: timeline.lock(tl, ids, op["locked"])


def _roll(d, op):
    sid, frame = _text(op, "id"), _number(op, "frame")
    return lambda tl: timeline.roll(tl, sid, frame)


def _split(d, op):
    sid, frame = _text(op, "id"), _number(op, "frame")
    return lambda tl: timeline.split(tl, sid, frame)


def _join(d, op):
    sid = _text(op, "id")
    return lambda tl: timeline.join(tl, sid)


def _use_take(d, op):
    sid, take = _text(op, "id"), _text(op, "take")
    return lambda tl: timeline.use_take(tl, sid, take)


def _describe(d, op):
    sid, text = _text(op, "id"), _text(op, "text")
    return lambda tl: storyboard.describe(tl, sid, text)


def _cast(d, op):
    sid, chars, props = _text(op, "id"), _names(op, "chars"), _names(op, "props")
    location = _text(op, "location") if op.get("location") is not None else None
    known = storyboard.known(d)
    return lambda tl: storyboard.cast(tl, sid, chars=chars, location=location, props=props, known=known)


def _patch(d, op):
    unit = reshoot.find(d, _text(op, "unit"))
    if not unit or unit["state"] != "done" or not unit.get("version"):
        raise reviews.Blocked("ภาพที่สร้างใหม่ยังไม่พร้อม")
    return lambda tl: timeline.patch(tl, f"{unit['id']}v{unit['version']}", round(unit["start"] * FPS), round(unit["end"] * FPS))


def _hook(d, op):
    start, end = _number(op, "start"), _number(op, "end")
    return lambda tl: storyboard.choose_hook(tl, start, end)


def _still(d, op):
    sid, on = _text(op, "id"), op.get("on")
    if type(on) is not bool:
        raise _bad()
    return lambda tl: storyboard.still(tl, sid, on)


def _dress(d, op):
    sid, changes = _text(op, "id"), op.get("set")
    return lambda tl: dressing.dress(tl, sid, changes)


OPS = {"dress": _dress, "dress_all": lambda d, op: lambda tl: dressing.dress_all(tl, op.get("look")), "hook": _hook, "unhook": lambda d, op: hook.drop, "still": _still, "move": _move, "lock": _lock, "roll": _roll, "split": _split, "join": _join, "use_take": _use_take,
       "describe": _describe, "cast": _cast, "patch": _patch}
STEPS = {"undo": timeline.undo, "redo": timeline.redo}


def _click(body):
    """(revision, click id) of a request."""
    request = body.get("request")
    if type(body.get("rev")) is not int or not isinstance(request, str) or not 0 < len(request) <= 80:
        raise _bad()
    return body["rev"], request


def change(d, body):
    rev, request = _click(body)
    op = body.get("op")
    kind = op.get("type") if isinstance(op, dict) else None
    if not isinstance(kind, str) or kind not in {*OPS, *STEPS, "restore"}:
        raise _bad()
    if not (Path(d) / "clips/clips.json").exists():
        raise reviews.Blocked("งานนี้ไม่มีช็อตให้แก้")
    if kind in STEPS:
        STEPS[kind](d, rev=rev, request=request)
    elif kind == "restore":
        timeline.restore(d, op.get("revision"), rev=rev, request=request)
    else:
        timeline.change(d, OPS[kind](d, op), rev=rev, request=request)
    return document(d)


def assemble(d, body):
    """The user watched this cut and wants the film made from it: approve it and tell the AI (assembling is free)."""
    rev, request = _click(body)
    st = _optional(d / "status.json", {})
    if st.get("gate"):
        raise reviews.Blocked(f"ตอบจุดตรวจในหน้างานก่อน · {st['gate'].get('title', '')}")
    tl = timeline.view(d)
    if tl["rev"] != rev:
        raise timeline.Stale("ลำดับภาพเปลี่ยนแล้ว โหลดล่าสุดให้แล้ว กรุณาดูอีกครั้งก่อนประกอบ")
    try:
        timeline.check_ready(d, tl, statusio.read(d / "clips/clips.json"))
    except ValueError as e:
        raise reviews.Blocked(f"ยังประกอบไม่ได้ · {e}") from e
    timeline.approve(d)
    at = datetime.datetime.now().isoformat(timespec="microseconds")
    statusio.update(d / "status.json", lambda s: s.setdefault("approvals", {}).update(assemble={"at": at, "pick": None, "note": ""}))
    _tell_ai(d, "assemble", "", request)
    return document(d)


def reshoot_options(d, query):
    try:
        start, end = (int(query[key][0]) for key in ("start", "end"))
    except (KeyError, IndexError, ValueError) as e:
        raise _bad() from e
    return {"options": reshoot.options(d, start, end)}


def reshoot_order(d, body):
    rev, request = _click(body)
    if type(body.get("credits")) not in (int, float):
        raise _bad()
    reshoot.order(d, _number(body, "start"), _number(body, "end"), note=_text(body, "note"), credits=body["credits"],
                  request=request, rev=rev)
    return document(d)


def reshoot_cancel(d, body):
    reshoot.cancel(d, _text(body, "id"), checked=body.get("checked") is True)
    return document(d)


def hooks(d, query):
    return {"hooks": hook.suggest(d)}


def hook_shape(d, query):
    return hook.shape_plan(d, query.get("shape", [""])[0])


def hook_variant(d, body):
    rev, _ = _click(body)
    return {"id": hook.aspect_variant(d, _text(body, "shape"), _names(body, "clips") or [],
                                      _text(body, "quote"), rev)}


def review_variant(d, body):
    import flow
    if not _optional(d / "job.json", {}).get("aspectVariant"):
        raise _bad()
    rev, _ = _click(body)
    if rev != timeline.view(d)["rev"]:
        raise timeline.Stale("แผนเปลี่ยนแล้ว กรุณาดูอีกครั้งก่อนตรวจราคา")
    try:
        flow.review(d, "ตรวจราคาของงานสัดส่วนใหม่")
    except (flow.StopFlow, SystemExit, ValueError) as error:
        raise reviews.Blocked(str(error)) from error
    return document(d)


def budget_quote(d, query):
    def amount(key):
        return float(query[key][0]) if query.get(key) else None
    try:
        credits, reserve = amount("credits"), amount("reserve")
    except ValueError as e:
        raise _bad() from e
    return budget.quote(d, credits=credits, reserve=reserve)


def budget_apply(d, body):
    rev, request = _click(body)
    budget.apply(d, res=_text(body, "res"), stills=_names(body, "stills") or [], credits=body.get("credits"), reserve=body.get("reserve"),
                 rev=rev, request=request, quote_id=_text(body, "quote"))
    return document(d)


def _tell_ai(d, action, note, request):
    reviews.submit(d, {"action": action, "gate": None, "note": note, "request": request,
                       "at": datetime.datetime.now().isoformat(timespec="microseconds")})


def make_stills(d, body):
    """Ask the AI for the pictures of the still shots. It makes them with the image model of the job, then prices the plan."""
    _, request = _click(body)
    missing = _stills_missing(d, statusio.read(d / "clips/clips.json"))
    if not missing:
        raise reviews.Blocked("ภาพนิ่งมีครบแล้ว")
    _tell_ai(d, "stills", ", ".join(missing), request)
    return document(d)


def reprice(d, body):
    import flow
    flow.reprice(d)
    return document(d)


POSTS = {"timeline": change, "assemble": assemble, "reshoot": reshoot_order, "reshoot/cancel": reshoot_cancel, "reprice": reprice,
         "budget": budget_apply, "stills": make_stills, "hook/variant": hook_variant,
         "hook/review": review_variant, **studio_api.POSTS}
GETS = {"timeline": lambda d, query: document(d), "reshoot": reshoot_options, "hooks": hooks,
        "hook/shape": hook_shape, "budget": budget_quote, "history": lambda d, query: {"history": timeline.history(d)},
        **studio_api.GETS}
