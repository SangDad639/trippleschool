"""The cut as files other editing programs read: Final Cut Pro 7 XML (xmeml 5) and EDL (CMX 3600).

Both name the clips of the project where they are, so keep the project folder in place. Cuts, transitions and speed
are written; colour is not (it is listed in `notes`).
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import reviews
import statusio
import timeline
from timeline_ops import FPS, rate_of, used

FOLDER = "final/timeline"
LEAD = 3600 * FPS  # EDL record times start at 01:00:00:00, as editors expect


def _tc(frame):
    s, f = divmod(frame, FPS)
    return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}:{f:02d}"


def _items(d, tl):
    """[{name, file, first (frame in the file), take_frames, start, end, rate, into, look}]"""
    out = []
    for shot, frames in timeline.runs(tl):
        take, worn = tl["takes"][shot["take"]], shot.get("dress", {})
        out.append({"name": shot["take"], "file": timeline.take_file(d, take), "first": round(take["head"] * FPS) + shot["in"],
                    "take_frames": round(take["secs"] * FPS), "start": shot["start"], "end": shot["start"] + frames, "rate": rate_of(shot),
                    "used": used(shot, frames), "into": worn.get("into"), "look": worn.get("look")})
    return out


def _add(parent, tag, text=None, **attrs):
    node = ET.SubElement(parent, tag, attrs)
    if text is not None:
        node.text = str(text)
    return node


def _rate(parent):
    rate = _add(parent, "rate")
    _add(rate, "timebase", FPS)
    _add(rate, "ntsc", "FALSE")


def _file(parent, seen, path, frames, kind, size=None):
    """The first mention of a file describes it, later ones only name its id."""
    known = path in seen
    node = _add(parent, "file", id=seen.setdefault(path, f"file-{len(seen) + 1}"))
    if known:
        return
    _add(node, "name", path.name)
    _add(node, "pathurl", path.resolve().as_uri().replace("file:///", "file://localhost/"))
    _rate(node)
    _add(node, "duration", frames)
    media = _add(_add(node, "media"), kind)
    if size:
        sample = _add(media, "samplecharacteristics")
        _add(sample, "width", size[0])
        _add(sample, "height", size[1])


def _transition(track, item):
    into = item["into"]
    n = into["frames"]
    node = _add(track, "transitionitem")
    _rate(node)
    start = item["start"] if into["type"] == "dissolve" else item["start"] - n // 2
    _add(node, "start", max(0, start))
    _add(node, "end", start + n)
    _add(node, "alignment", "start-black" if item["start"] == 0 else "start" if into["type"] == "dissolve" else "center")
    effect = _add(node, "effect")
    name = {"dissolve": "Cross Dissolve", "fade_black": "Dip to Color Dissolve", "fade_white": "Dip to Color Dissolve"}[into["type"]]
    _add(effect, "name", name)
    _add(effect, "effectid", name)
    _add(effect, "effecttype", "transition")
    _add(effect, "mediatype", "video")


def _speed(clip, rate):
    effect = _add(_add(clip, "filter"), "effect")
    for tag, text in (("name", "Time Remap"), ("effectid", "timeremap"), ("effectcategory", "motion"), ("effecttype", "motion"), ("mediatype", "video")):
        _add(effect, tag, text)
    for pid, value in (("variablespeed", 0), ("speed", rate * 100), ("reverse", "FALSE"), ("frameblending", "FALSE")):
        parameter = _add(effect, "parameter", authoringApp="PremierePro")
        _add(parameter, "parameterid", pid)
        _add(parameter, "name", pid)
        _add(parameter, "value", value)


def _xml(d, title, tl, items, size):
    root = ET.Element("xmeml", version="5")
    seq = _add(root, "sequence", id="sequence-1")
    _add(seq, "name", title)
    _add(seq, "duration", tl["frames"])
    _rate(seq)
    media, seen = _add(seq, "media"), {}
    video = _add(media, "video")
    sample = _add(_add(video, "format"), "samplecharacteristics")
    _rate(sample)
    _add(sample, "width", size[0])
    _add(sample, "height", size[1])
    track = _add(video, "track")
    for i, item in enumerate(items, 1):
        if item["into"]:
            _transition(track, item)
        clip = _add(track, "clipitem", id=f"clipitem-{i}")
        _add(clip, "name", item["name"])
        _add(clip, "duration", item["take_frames"])
        _rate(clip)
        first = round(item["first"] / item["rate"])
        for tag, value in (("start", item["start"]), ("end", item["end"]), ("in", first), ("out", first + item["end"] - item["start"])):
            _add(clip, tag, value)
        _file(clip, seen, item["file"], item["take_frames"], "video", size)
        if item["rate"] != 1:
            _speed(clip, item["rate"])
    song = _add(_add(_add(media, "audio"), "track"), "clipitem", id="clipitem-song")
    _add(song, "name", "song")
    _add(song, "duration", tl["frames"])
    _rate(song)
    for tag, value in (("start", 0), ("end", tl["frames"]), ("in", 0), ("out", tl["frames"])):
        _add(song, tag, value)
    _file(song, seen, d / "song/song.mp3", tl["frames"], "audio")
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _edl(title, items):
    lines = [f"TITLE: {re.sub(r'[^A-Za-z0-9 _-]', '', title).strip() or 'MV STUDIO'}", "FCM: NON-DROP FRAME", ""]
    for i, item in enumerate(items, 1):
        dissolve = (item["into"] or {}).get("type") == "dissolve"
        kind = f"D    {item['into']['frames']:03d}" if dissolve else "C        "
        source, record = (item["first"], item["first"] + item["used"]), (LEAD + item["start"], LEAD + item["end"])
        lines.append(f"{i:03d}  AX       V     {kind} {' '.join(_tc(f) for f in (*source, *record))}")
        if item["rate"] != 1:
            lines.append(f"M2   AX       {item['rate'] * FPS:05.1f}                {_tc(item['first'])}")
        lines += [f"* FROM CLIP NAME: {item['file'].name}", ""]
    return "\n".join(lines)


def write(d):
    """Save both files of the present cut: {"files": [xml, edl], "notes": [what to redo by hand]}."""
    import clips
    d = Path(d)
    tl = timeline.view(d)
    if timeline.problems(d, tl):
        raise reviews.Blocked("ยังมีช็อตที่ไม่มีภาพ สร้างให้ครบก่อนส่งออกไทม์ไลน์")
    title = str(statusio.read(d / "job.json", {}).get("title") or "MV") if (d / "job.json").exists() else "MV"
    items, folder = _items(d, tl), d / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    files = [folder / "timeline.xml", folder / "timeline.edl"]
    files[0].write_text(_xml(d, title, tl, items, clips.frame_size(d)), encoding="utf-8")
    files[1].write_text(_edl(title, items), encoding="utf-8")
    looks = sum(bool(item["look"]) for item in items)
    notes = [f"สีที่ปรับไว้ {looks} ช่วงไม่ได้ส่งไปด้วย ต้องปรับในโปรแกรมตัดต่อ"] if looks else []
    fades = sum((item["into"] or {}).get("type", "").startswith("fade_") for item in items)
    return {"files": files, "notes": notes + ([f"เฟดดำและเฟดขาว {fades} จุดไม่อยู่ในไฟล์ EDL ใช้ไฟล์ XML แทน"] if fades else [])}
