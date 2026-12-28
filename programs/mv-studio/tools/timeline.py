"""The editable cut of a project: edit/timeline.json, kept apart from the production files it is built from.

Projects of every 1.x version open without conversion: until the first edit the timeline is built from
clips/clips.json + clips/<id>.txt each time and nothing is written. Editing writes only inside edit/ (and reopens the
"check before assembling" approval in status.json when the approved cut changed).

  edit/timeline.json     {format, rev, fps, frames, base, shots, takes, latest, undo, redo, done, approved}
  edit/history/*.json    one snapshot per revision: undo, redo and recovery of a damaged file

`base` identifies the clip plan. When the project is planned again the timeline starts over and the old one is kept
as edit/timeline.replaced-*.json. New takes from clips.py are picked up by every shot that showed the newest take;
locked shots and shots set to an older take stay as they are.
"""
import contextlib
import datetime
import hashlib
import json
import math
import re
import shutil
import threading
from pathlib import Path

import dressing
import reviews
import statusio
import spend
import storyboard
from shot_text import TIMED_SHOT  # noqa: F401
from timeline_ops import (FPS, continuous, covers, fingerprints, in_sync, join, lock, move, new_id, patch, rate_of,  # noqa: F401
                          roll, runs, seek_of, split, use_take, used)

FORMAT = 1
HANDLE_S = 0.3
CALL_LIMITS_S = (2, 45)
UNDO_LIMIT = 100
DONE_LIMIT = 200
SPARE_SNAPSHOTS = 5
SHAPE = {"rev": int, "frames": int, "base": str, "shots": list, "takes": dict, "latest": dict, "undo": list,
         "redo": list, "done": dict, "approved": dict, "texts": dict, "cast": dict, "seconds": dict, "origin": str}


class Stale(reviews.Blocked):
    """The page was looking at an older revision."""


class Damaged(ValueError):
    pass


# ---------- files ----------

def file_of(d):
    return Path(d) / "edit" / "timeline.json"


def _history(d):
    return Path(d) / "edit" / "history"


def _snapshot(d, base, rev):
    return _history(d) / f"{base[:10]}-{rev:06d}.json"


def _read(path):
    """The saved timeline, None when there is none. Damaged when it cannot be used."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (ValueError, UnicodeDecodeError) as e:
        raise Damaged(str(e)) from e
    if not isinstance(data, dict) or type(data.get("format")) is not int:
        raise Damaged("format")
    if data["format"] > FORMAT:
        raise reviews.Blocked("ไฟล์ลำดับภาพนี้สร้างจาก MV Studio รุ่นใหม่กว่า อัปเดตโปรแกรมก่อนเปิดแก้")
    if any(type(data.get(key)) is not kind for key, kind in SHAPE.items()) or not data["shots"]:
        raise Damaged("shape")
    return data


def _recover(d, base):
    """Newest usable snapshot of this clip plan."""
    for path in sorted(_history(d).glob(f"{base[:10]}-*.json"), reverse=True):
        try:
            found = _read(path)
        except Damaged:
            continue
        if found and found["base"] == base:
            return found
    return None


def _plan(d):
    try:
        cj = statusio.read(Path(d) / "clips" / "clips.json")
    except FileNotFoundError as e:
        raise reviews.Blocked("งานนี้ยังไม่มีแผนคลิป") from e
    if not cj.get("clips"):
        raise reviews.Blocked("งานนี้ยังไม่มีแผนคลิป")
    return cj


def _base(cj):
    key = [[c["id"], c["start"], c["end"], c.get("kind")] for c in cj["clips"]]
    return hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()


# ---------- takes ----------

def _signature(path):
    try:
        st = path.stat()
    except OSError:
        return {"size": 0, "mtime": 0}
    return {"size": st.st_size, "mtime": st.st_mtime_ns}


def _head(clip):
    head = clip.get("head")
    return head if head is not None else round(clip["start"] - max(0.0, clip["start"] - HANDLE_S), 3)


def _old_files(d, cid):
    """{version: newest archived file}. Version 0 is footage of an earlier plan, never of this one."""
    out = {}
    pattern = re.compile(re.escape(cid) + r"_v(\d+)(?:_.*)?\.mp4")
    for path in (Path(d) / "clips" / "old").glob(f"{cid}_v*.mp4"):
        m = pattern.fullmatch(path.name)
        n = int(m.group(1)) if m else 0
        if n and (n not in out or path.stat().st_mtime_ns > out[n].stat().st_mtime_ns):
            out[n] = path
    return out


def _clip_takes(d, clip):
    """Every recorded version of one clip: {take id: take}."""
    version = clip.get("version") or 0
    if not version:
        return {}
    head = _head(clip)
    made = clip["end"] + HANDLE_S - (clip["start"] - head)
    common = {"clip": clip["id"], "start": round(clip["start"] * FPS), "head": head, "kind": "clip",
              "secs": clip.get("secs") or min(CALL_LIMITS_S[1], max(CALL_LIMITS_S[0], math.ceil(made - 1e-6)))}
    files = {n: p for n, p in _old_files(d, clip["id"]).items() if n < version}
    files[version] = Path(d) / "clips" / f"{clip['id']}.mp4"
    return {f"{clip['id']}v{n}": {**common, "version": n, "file": path.relative_to(d).as_posix(), **_signature(path),
                                  "credits": clip.get("credits") if n == version else None}
            for n, path in sorted(files.items())}


def take_file(d, take):
    """The file of a take, or None when it is gone. A take is recognised by size and time wherever it was moved."""
    d = Path(d)
    path = d / take["file"]
    candidates = [path, *(d / "clips" / "old").glob(f"{take['clip']}_v{take['version']}*.mp4")]
    want = {"size": take["size"], "mtime": take["mtime"]}
    return next((p for p in candidates if want["size"] and _signature(p) == want), None)


# ---------- open ----------

def _text_of(d, cid):
    path = Path(d) / "clips" / f"{cid}.txt"
    return path.read_text(encoding="utf-8-sig", errors="replace") if path.exists() else ""


def _cast_of(clip):
    return {"chars": list(clip.get("chars") or []), "location": clip.get("location") or "", "props": list(clip.get("props") or []),
            **({"still": True} if clip.get("still") else {})}


def _build(d, cj):
    texts = {clip["id"]: _text_of(d, clip["id"]) for clip in cj["clips"]}
    shots = []
    for clip in cj["clips"]:
        shots += [{"id": new_id(clip["id"], s["n"]), **s} for s in storyboard.shots_of(clip, texts[clip["id"]], _head(clip))]
    at = 0
    for s in shots:
        if s["start"] != at or s["end"] <= s["start"]:
            raise reviews.Blocked("เวลาในแผนคลิปไม่ต่อเนื่อง ตรวจแผนคลิปก่อน")
        at = s["end"]
    return {"format": FORMAT, "rev": 0, "fps": FPS, "frames": at, "base": _base(cj), "origin": _base(cj), "shots": shots, "takes": {},
            "latest": {}, "undo": [], "redo": [], "done": {}, "approved": {}, "texts": texts,
            "cast": {clip["id"]: _cast_of(clip) for clip in cj["clips"]},
            "seconds": {str(round(t * FPS)): t for clip in cj["clips"] for t in (clip["start"], clip["end"])}}


def _sync(d, tl, cj):
    """Pick up what clips.py and the AI wrote since the last save. Changes nothing on disk."""
    return _follow_takes(d, _retext(d, tl, cj), cj)


def _follow_takes(d, tl, cj):
    fresh, latest = {}, {}
    for clip in cj["clips"]:
        takes = _clip_takes(d, clip)
        fresh.update(takes)
        if takes:
            latest[clip["id"]] = f"{clip['id']}v{clip['version']}"
    for unit in statusio.read(Path(d) / "clips" / spend.UNITS, {"clips": []})["clips"]:  # reshoots: offered, not followed
        fresh.update({k: {**t, "kind": "patch", "end": round(unit["end"] * FPS)} for k, t in _clip_takes(d, unit).items()})
    takes = {**tl["takes"], **{k: t for k, t in fresh.items() if t["size"] or k not in tl["takes"]}}

    def follow(shot):
        newest = latest.get(shot["clip"])
        if newest and not (shot["locked"] and shot["take"]) and shot["take"] in (None, tl["latest"].get(shot["clip"])):
            return {**shot, "take": newest}
        return shot
    return {**tl, "takes": takes, "latest": latest, "shots": [follow(s) for s in tl["shots"]]}


def _retext(d, tl, cj):
    """The AI rewrote clips/<id>.txt or its cast: follow it, unless those shots were rearranged since."""
    texts = {clip["id"]: _text_of(d, clip["id"]) for clip in cj["clips"]}
    shots = tl["shots"]
    for clip in cj["clips"]:
        cid = clip["id"]
        if texts[cid] == tl["texts"].get(cid):
            continue
        first, mine = round(clip["start"] * FPS), [s for s in shots if s["clip"] == cid]
        if not mine or mine[0]["start"] != first or mine[-1]["end"] != round(clip["end"] * FPS) or any(
                s["in"] != s["start"] - first for s in mine):
            continue
        fresh = storyboard.shots_of(clip, texts[cid], _head(clip))
        taken = {s["id"] for s in shots}
        kept = [mine[i] if i < len(mine) else {"id": _unused(cid, i, taken), "take": mine[-1]["take"], "locked": False}
                for i in range(len(fresh))]
        fresh = [{**s, "id": k["id"], "take": k["take"], "locked": k["locked"], **({"dress": k["dress"]} if "dress" in k else {})}
                 for s, k in zip(fresh, kept)]
        at = shots.index(mine[0])
        shots = [*shots[:at], *fresh, *shots[at + len(mine):]]
    return {**tl, "shots": shots, "texts": texts, "cast": {clip["id"]: _cast_of(clip) for clip in cj["clips"]}}


def _unused(cid, n, taken):
    k = 0
    while (sid := new_id(cid, "extra", n, k)) in taken:
        k += 1
    return sid


def _open(d):
    """(timeline, cause): cause is "" for a saved file, else "new", "damaged" or "replaced"."""
    _finish_pending(d)
    cj = _plan(d)
    base = _base(cj)
    try:
        saved, cause = _read(file_of(d)), ""
    except Damaged:
        saved, cause = _recover(d, base), "damaged"
    if saved is None:
        return _sync(d, _build(d, cj), cj), cause or "new"
    if saved["base"] != base:
        return _sync(d, _build(d, cj), cj), "replaced"
    return _sync(d, saved, cj), cause


def view(d):
    return _open(Path(d))[0]


def recover(d):
    """Finish a plan change that was interrupted halfway."""
    _finish_pending(Path(d))


def exists(d):
    return file_of(d).exists()


# ---------- change ----------

_owner = threading.local()  # the lock is not re-entrant: remember that this thread already has it


@contextlib.contextmanager
def _locked(d):
    """Timeline and clip plan together: clips.py must not start a clip while its plan is being rewritten."""
    if getattr(_owner, "held", False):
        yield
        return
    (Path(d) / "edit").mkdir(exist_ok=True)
    with statusio.lock(file_of(d)), statusio.lock(Path(d) / "clips" / "clips.json"):
        _owner.held = True
        try:
            yield
        finally:
            _owner.held = False


def _pending(d):
    return Path(d) / "edit" / "pending.json"


def _finish_pending(d):
    """A plan change is several files: they are listed in edit/pending.json first, so a crash is finished here."""
    if not _pending(d).exists():
        return
    with _locked(d):
        if _pending(d).exists():
            pending = statusio.read(_pending(d))
            for name, content in pending["files"].items():
                put_file(Path(d) / name, content)
            if "budget" in pending:
                _write_budget(d, pending["budget"])
                price_is_old(d)
            _pending(d).unlink(missing_ok=True)


def put_file(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(content, str):
        return statusio.write(path, content)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def _keep_original(d, origin):
    """Once per plan: a copy of the files as the AI wrote them."""
    folder = Path(d) / "edit" / f"plan-{origin[:10]}"
    if folder.exists():
        return
    folder.mkdir(parents=True)
    for path in [*(Path(d) / "clips").glob("*.txt"), Path(d) / "clips" / "clips.json"]:
        shutil.copy2(path, folder / path.name)


def _set_aside(d, cause):
    """Keep a file that is about to be replaced by something not derived from it."""
    path, stamp = file_of(d), f"{datetime.datetime.now():%Y%m%d-%H%M%S-%f}"
    if cause in ("damaged", "replaced") and path.exists():
        path.rename(path.with_name(f"timeline.{'broken' if cause == 'damaged' else 'replaced'}-{stamp}.json"))
    if cause == "replaced" and _history(d).exists():  # its revision numbers start again
        _history(d).rename(_history(d).with_name(f"history.replaced-{stamp}"))


def budget_settings(d):
    job = statusio.read(Path(d) / "job.json", {})
    return {"res": (job.get("models") or {}).get("videoRes"),
            "limits": {k: v for k, v in (job.get("budget") or {}).items() if k in ("capCredits", "reserveCredits")}}


def _write_budget(d, settings):
    def update(job):
        models, limits = job.setdefault("models", {}), job.setdefault("budget", {})
        if settings["res"] is None:
            models.pop("videoRes", None)
        else:
            models["videoRes"] = settings["res"]
        for key in ("capCredits", "reserveCredits"):
            limits.pop(key, None)
        limits.update(settings["limits"])
    statusio.update(Path(d) / "job.json", update)


def _save(d, tl, plan=None, texts=None, budget_changed=False):
    _history(d).mkdir(parents=True, exist_ok=True)
    if plan or texts or budget_changed:
        name = lambda path: path.relative_to(d).as_posix()  # noqa: E731
        files = {**{f"clips/{cid}.txt": text for cid, text in (texts or {}).items()}, **({"clips/clips.json": plan} if plan else {}),
                 name(_snapshot(d, tl["base"], tl["rev"])): tl, name(file_of(d)): tl}
        statusio.write(_pending(d), {"files": files, **({"budget": tl["budgetSettings"]} if budget_changed else {})})
        _finish_pending(d)
    else:
        statusio.write(_snapshot(d, tl["base"], tl["rev"]), tl)
        statusio.write(file_of(d), tl)
    keep = {*tl["undo"], *tl["redo"], *range(tl["rev"] - SPARE_SNAPSHOTS, tl["rev"] + 1)}
    for path in _history(d).glob("*.json"):
        if int(path.stem.rsplit("-", 1)[1]) not in keep:
            path.unlink(missing_ok=True)


def _was_approved(d):
    path = Path(d) / "status.json"
    st = statusio.read(path) if path.exists() else {}
    return st.get("state") == "done" or "assemble" in (st.get("approvals") or {})


def _begin(d, tl, cause):
    """Before the first save: remember the starting point, so undo can return to it and only edits need a review."""
    if cause in ("new", "replaced"):
        tl = {**tl, "approved": fingerprints(tl) if _was_approved(d) else {}}
    _set_aside(d, cause)
    if cause:
        _save(d, tl)
    return tl


def _commit(d, before, after, request, undo, redo):
    """(saved timeline, did the clip plan change)"""
    after, plan, texts = storyboard.settle(before, after, _plan(d))
    if plan or texts:
        _keep_original(d, before["origin"])
    rev = before["rev"] + 1
    done = dict([*before["done"].items(), (request, rev)][-DONE_LIMIT:])
    tl = {**after, "rev": rev, "undo": undo[-UNDO_LIMIT:], "redo": redo, "done": done,
          "base": _base(plan) if plan else before["base"], "approved": before["approved"]}
    _save(d, tl, plan, texts, tl["budgetSettings"] != before["budgetSettings"])
    return tl, bool(plan or texts)


def _refuse_if_matched(d):
    import clips
    if clips.match_reference(Path(d)):
        raise reviews.Blocked("งานนี้ตัดตามวิดีโอต้นฉบับทุกช็อต แก้แผนก่อนสร้างในหน้านี้ไม่ได้ บอก AI ให้แก้แทน หรือแก้หลังสร้างวิดีโอเสร็จ")


def _edit(d, rev, request, make):
    """Locked read-modify-write. make(timeline) -> (timeline, undo, redo)."""
    d = Path(d)
    if not isinstance(request, str) or not request:
        raise reviews.Blocked("คำสั่งแก้ไขไม่ครบ กรุณาโหลดหน้าใหม่")
    with _locked(d):
        before, cause = _open(d)
        if request in before["done"]:  # the same click sent twice
            return before
        if rev != before["rev"]:
            raise Stale("ลำดับภาพถูกแก้จากอีกหน้าต่าง โหลดล่าสุดให้แล้ว กรุณาลองอีกครั้ง")
        before = {**before, "budgetSettings": budget_settings(d)}
        after, undo, redo = make(before)
        if any(storyboard.settle(before, after, _plan(d))[1:]):  # refuse before anything is written
            _refuse_if_matched(d)
        before = _begin(d, before, cause)
        _save_budget_baseline(d, before)
        tl, replanned = _commit(d, before, after, request, undo, redo)
    if replanned:
        price_is_old(d)
    _reopen_check(d, tl)
    return tl


def change(d, fn, *, rev, request):
    """Apply fn(timeline) -> timeline once. `rev` is the revision the user saw, `request` identifies the click."""
    return _edit(d, rev, request, lambda tl: (fn(tl), [*tl["undo"], tl["rev"]], []))


def _load_rev(d, rev):
    """A revision of this timeline. The plan (and so the file's first part) may have changed since."""
    for path in _history(d).glob(f"*-{rev:06d}.json"):
        with contextlib.suppress(Damaged):
            return _read(path)
    raise reviews.Blocked("ไม่พบประวัติของขั้นนี้แล้ว")


def _save_budget_baseline(d, tl):
    path = _snapshot(d, tl["base"], tl["rev"])
    snapshot = _read(path)
    if snapshot is not None and snapshot.get("budgetSettings") != tl["budgetSettings"]:
        statusio.write(path, {**snapshot, "budgetSettings": tl["budgetSettings"]})


def _restore(d, tl, rev):
    """Take back what this step changed. Words, cast and takes that others added since stay."""
    old, last = _load_rev(d, rev), _load_rev(d, tl["rev"])

    def back(key, a, b, now):
        return a if key not in now or a != b.get(key) else now[key]
    words = [{s["id"]: s["text"] for s in t["shots"]} for t in (last, tl)]
    shots = [{**s, "text": back(s["id"], s["text"], *words)} for s in old["shots"]]
    plan = _plan(d)
    restored = {**tl, "shots": shots, "hook": old.get("hook"), "latest": old["latest"], "takes": {**old["takes"], **tl["takes"]},
                "texts": {**tl["texts"], **{c: back(c, t, last["texts"], tl["texts"]) for c, t in old["texts"].items()}},
                "cast": {**tl["cast"], **{c: back(c, v, last["cast"], tl["cast"]) for c, v in old["cast"].items()}}}
    settings = old.get("budgetSettings", tl["budgetSettings"])
    if settings["res"] != tl["budgetSettings"]["res"] and any(not storyboard.is_plan(c) for c in plan["clips"]):
        raise reviews.Blocked("มีคลิปที่สร้างแล้วหรือกำลังสร้าง จึงย้อนความละเอียดของงานนี้ไม่ได้")
    return _still_in_sync(old, _follow_takes(d, {**restored, "budgetSettings": settings}, plan))


def _still_in_sync(old, tl):
    """A shot that was only planned at that step and is filmed now: its clip was made for the later cut."""
    planned = {s["id"] for s in old["shots"] if not s["take"]}
    if any(s["id"] in planned and s["take"] and not in_sync(tl, s) for s in tl["shots"]):
        raise reviews.Blocked("สร้างวิดีโอหลังจากขั้นนี้แล้ว ย้อนกลับไปจะไม่ตรงเพลง ให้เลื่อนจุดตัดเองแทน")
    return tl


def undo(d, *, rev, request):
    def make(tl):
        if not tl["undo"]:
            raise reviews.Blocked("ไม่มีขั้นให้ย้อนกลับแล้ว")
        return _restore(d, tl, tl["undo"][-1]), tl["undo"][:-1], [*tl["redo"], tl["rev"]]
    return _edit(d, rev, request, make)


def redo(d, *, rev, request):
    def make(tl):
        if not tl["redo"]:
            raise reviews.Blocked("ไม่มีขั้นให้ทำซ้ำแล้ว")
        return _restore(d, tl, tl["redo"][-1]), [*tl["undo"], tl["rev"]], tl["redo"][:-1]
    return _edit(d, rev, request, make)


def history(d):
    tl = view(d)
    rows = []
    for rev in [tl["rev"], *reversed(tl["undo"]), *reversed(tl["redo"])]:
        saved = _load_rev(d, rev) if rev != tl["rev"] else {**tl, "budgetSettings": budget_settings(d)}
        rows.append({"rev": rev, "budget": saved.get("budgetSettings"), "hook": saved.get("hook")})
    return rows


def restore(d, target, *, rev, request):
    def make(tl):
        if type(target) is not int or target not in (*tl["undo"], *tl["redo"]):
            raise reviews.Blocked("เลือกเวอร์ชันจากประวัติล่าสุด")
        return _restore(d, tl, target), [*tl["undo"], tl["rev"]], []
    return _edit(d, rev, request, make)


# ---------- review ----------

def needs_review(d, tl=None):
    """Ids of the shots that differ from the cut the user last approved."""
    tl = tl or view(d)
    now = fingerprints(tl)
    return [s["id"] for s in tl["shots"] if tl["approved"].get(s["id"]) != now[s["id"]]]


def approve(d, only=None):
    """The user checked the clips: this exact cut (or only these shots of it) is the approved one."""
    d = Path(d)
    with _locked(d):
        tl, cause = _open(d)
        tl = {**_begin(d, tl, cause), "approved": {k: v for k, v in fingerprints(tl).items() if only is None or k in only}}
        _save(d, tl)
    return tl


def price_is_old(d):
    """A confirmed or waiting price belongs to the old plan."""
    path = Path(d) / "status.json"
    if not path.exists():
        return

    def fn(st):
        reviews.invalidate(st, "video")
        gate = st.get("gate") or {}
        if gate and reviews.stage(gate) == "video" and not gate.get("answered"):
            gate["stale"] = True
    statusio.update(path, fn)
    import clips
    clips.mirror(Path(d), _plan(d))


def _reopen_check(d, tl):
    path = Path(d) / "status.json"
    if not path.exists() or not needs_review(d, tl) or "assemble" not in (statusio.read(path).get("approvals") or {}):
        return
    statusio.update(path, lambda st: reviews.invalidate(st, "assemble"))


# ---------- output ----------

def segments(d, tl):
    """Pieces to cut from files, in order: [{name, file, seek, frames, rate, look, into, under}]. Uninterrupted
    neighbours are one piece. `under` = the picture of the shot before that a dissolve fades away."""
    out = []
    for shot, frames in runs(tl):
        take, worn = tl["takes"][shot["take"]], shot.get("dress", {})
        piece = {"name": shot["take"], "file": take_file(d, take), "seek": seek_of(take, shot), "frames": frames,
                 "rate": rate_of(shot), "look": worn.get("look"), "into": worn.get("into"), "under": None}
        if (piece["into"] or {}).get("type") == "dissolve":
            i = tl["shots"].index(shot)
            n = min(piece["into"]["frames"], frames, dressing.spare_after(tl, i))
            before = tl["shots"][i - 1] if i else None
            piece["into"] = {**piece["into"], "frames": n} if n >= 2 else None
            if n >= 2:
                old = tl["takes"][before["take"]]
                tail = {**before, "in": before["in"] + used(before)}
                piece["under"] = {"file": take_file(d, old), "seek": seek_of(old, tail), "rate": rate_of(before),
                                  "look": before.get("dress", {}).get("look")}
        out.append(piece)
    return out


def problems(d, tl):
    """[{id, why}] for every shot that cannot be assembled: no_take, missing (file gone) or short."""
    out, files = [], {}
    for s in tl["shots"]:
        take = tl["takes"].get(s["take"])
        if take and s["take"] not in files:
            files[s["take"]] = take_file(d, take)
        why = "no_take" if not take else "missing" if not files[s["take"]] else "" if covers(take, s) else "short"
        if why:
            out.append({"id": s["id"], "why": why})
    return out


WHY = {"no_take": "ยังไม่มีภาพ", "missing": "ไฟล์ภาพหาย", "short": "ภาพสั้นกว่าช่วงเพลง"}


def check_ready(d, tl, cj):
    """Raise ValueError (Thai) unless every shot has its pictures and nothing it shows is still being made."""
    bad = problems(d, tl)
    if bad:
        place = {s["id"]: s for s in tl["shots"]}
        raise ValueError(", ".join(f"ช็อตที่วินาที {place[p['id']]['start'] / FPS:.1f} ({place[p['id']]['clip']}) {WHY[p['why']]}"
                                   for p in bad[:5]))
    unfinished = {c["id"] for c in cj["clips"] if c.get("state") != "done"}
    waiting = sorted({s["clip"] for s in tl["shots"] if s["clip"] in unfinished and s["take"] == tl["latest"].get(s["clip"])})
    if waiting:
        raise ValueError(f"{', '.join(waiting)}: คลิปยังไม่เสร็จ")


def locked_clips(d):
    """Clips whose every shot is locked: making them again would only waste credits."""
    if not exists(d):
        return set()
    shots = view(d)["shots"]
    return {s["clip"] for s in shots} - {s["clip"] for s in shots if not s["locked"]}


def refuse_new_plan(d):
    if exists(d) and any(s["locked"] for s in view(d)["shots"]):
        raise reviews.Blocked("มีช็อตที่ล็อกไว้ ปลดล็อกในหน้าลำดับภาพก่อนวางแผนคลิปใหม่")


def _cut_digest(tl):
    """What the assembled file looks like: splitting or locking a shot does not change it."""
    pictures = [[s["take"], s["in"], frames, *([w] if (w := {k: v for k, v in s.get("dress", {}).items() if k != "focus"}) else [])]
                for s, frames in runs(tl)]
    return hashlib.sha256(json.dumps(pictures).encode()).hexdigest()


def mark_rendered(d, tl, out):
    statusio.write(file_of(d).with_name("rendered.json"),
                   {"digest": _cut_digest(tl), "rev": tl["rev"], "mtime": Path(out).stat().st_mtime,
                    "at": datetime.datetime.now().isoformat(timespec="seconds")})


def delivery_problem(d, main):
    """'' when this finished file shows the last edit. Projects that were never edited have no opinion."""
    if not exists(d):
        return ""
    done = statusio.read(file_of(d).with_name("rendered.json"), {})
    if done.get("digest") != _cut_digest(view(d)):
        return "ลำดับภาพถูกแก้หลังประกอบ MV กรุณาประกอบใหม่"
    if Path(main).stat().st_mtime < done["mtime"]:
        return "ประกอบ MV ใหม่แล้ว แต่ยังไม่ได้ทำขั้นจบงาน (สี ซับ) จากภาพชุดล่าสุด"
    return ""
