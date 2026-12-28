"""Quality control of the finished film: what is wrong, at which second, and what nobody looked at yet.

The app measures the file, the sound, broken or standing pictures, stutter and moved singing shots. Faces, outfits,
hands, mouths and continuity need eyes: the AI looks at the sheets and adds what it sees.

  py quality.py check .                 measure the film, write edit/quality.json
  py quality.py sheet .                 pictures of every shot with their times, for the AI to look at
  py quality.py add . findings.json     {"looked": ["face", "outfit", ...], "items": [{"start", "end", "kind", "text"}]}

Nothing here makes a picture again. Doing that is a click of the owner, with its price.
"""
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

import entitlement
import modes
import processutil as subprocess
import reviews
import statusio
import timeline
from timeline_ops import FPS, length

W, H = 96, 54
KINDS = {  # kind: (name, who can check it)
    "file": ("ไฟล์และเสียง", "app"), "broken": ("ภาพเสียหรือกะพริบ", "app"), "stutter": ("ภาพกระตุกหรือหยุดนิ่ง", "app"), "lipsync": ("ช็อตร้องอยู่ตรงเพลง", "app"),
    "subtitle": ("เนื้อร้องบนจอ", "app"), "mouth": ("ปากตรงคำร้อง", "ai"), "face": ("ใบหน้าเหมือนเดิม", "ai"), "outfit": ("ชุดและทรงผม", "ai"),
    "hands": ("มือและนิ้ว", "ai"), "continuity": ("ความต่อเนื่องระหว่างช็อต", "ai")}
GROUP = {"black": "broken", "flash": "broken", "broken": "broken", "freeze": "stutter", "stutter": "stutter", "silence": "file", "length": "file", "size": "file", "sound": "file",
         "loud": "file", "speed": "file", "short": "stutter"}
CANNOT = ["ลิขสิทธิ์ของเพลง ภาพ และใบหน้าคนจริง", "ความรู้สึกของเพลงกับภาพ ต้องดูเต็มเพลงด้วยตัวเอง",
          "ปากตรงคำร้องทุกคำ เครื่องวัดได้แค่ว่าช็อตร้องยังอยู่ตรงเพลง ส่วนรูปปากให้ AI ดูจากภาพนิ่งซึ่งไม่ครบทุกเฟรม"]
SAME, SPIKE = 0.35, 22        # mean grey difference of two equal pictures; of a picture that does not belong
MAX_ITEMS, MAX_TEXT = 200, 300
SHEET = (5, 4)


def file_of(d):
    return Path(d) / "edit" / "quality.json"


def _item(kind, start, end, text, level="warn", by="app"):
    key = hashlib.sha1(f"{kind}:{round(start * 2)}:{by}".encode()).hexdigest()[:10]
    return {"id": key, "kind": kind, "start": round(start, 2), "end": round(max(end, start), 2), "text": text, "level": level, "by": by}


# ---------- measuring ----------

def _pictures(film, report, seconds):
    """Every picture of the film as a tiny grey one."""
    import numpy as np
    p = subprocess.Popen(["ffmpeg", "-v", "quiet", "-i", str(film), "-map", "0:v:0", "-vf", f"scale={W}:{H}:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE)
    out, size = [], W * H * FPS * 5
    with p.stdout:
        while block := p.stdout.read(size):
            block = block[:len(block) // (W * H) * (W * H)]
            out.append(np.frombuffer(block, np.uint8).reshape(-1, H, W))
            report(min(.6, .6 * sum(map(len, out)) / FPS / max(1, seconds)))
    p.wait()
    return np.concatenate(out) if out else np.empty((0, H, W), np.uint8)


def _spans(flags, least):
    out, start = [], None
    for i, on in enumerate([*flags, False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            if i - start >= least:
                out.append((start, i))
            start = None
    return out


def of_pictures(frames, still):
    """Faults that show in the pictures. still(second) tells whether the picture stands still there on purpose."""
    import numpy as np
    if len(frames) < 3:
        return [_item("broken", 0, 0, "ไฟล์นี้ไม่มีภาพ", "error")]
    f = frames.astype(np.int16)
    step = np.abs(f[1:] - f[:-1]).mean(axis=(1, 2))
    around = np.abs(f[2:] - f[:-2]).mean(axis=(1, 2))
    dark, n, out = f.mean(axis=(1, 2)) < 18, len(f), []
    flat = f.reshape(n, -1).std(axis=1) < 4
    for a, b in _spans(dark & flat, 4):
        if a > FPS and b < n - FPS and b - a > 1:
            out.append(_item("black", a / FPS, b / FPS, f"จอดำ {(b - a) / FPS:.1f} วินาทีกลางเพลง"))
    for i in range(1, n - 1):
        if step[i - 1] > SPIKE and step[i] > SPIKE and around[i - 1] < min(step[i - 1], step[i]) * .35:
            out.append(_item("flash", i / FPS, (i + 1) / FPS, "มีภาพแปลกปลอม 1 เฟรม", "error"))
    same = step < SAME
    for a, b in _spans(same, FPS):
        if not still((a + b) / 2 / FPS) and not (dark & flat)[a:b].all():
            out.append(_item("freeze", a / FPS, b / FPS, f"ภาพหยุดนิ่ง {(b - a) / FPS:.1f} วินาที"))
    # a repeated picture between moving ones, several times in a second
    lone = np.zeros(n - 1, bool)
    lone[1:-1] = same[1:-1] & (step[:-2] > SAME * 3) & (step[2:] > SAME * 3)
    often = np.convolve(lone, np.ones(FPS), mode="same") >= 5
    for a, b in _spans(often, 6):
        hit = np.flatnonzero(lone[a:b])
        if len(hit) and not still((a + b) / 2 / FPS):
            out.append(_item("stutter", (a + hit[0]) / FPS, (a + hit[-1]) / FPS, "ภาพกระตุก มีเฟรมซ้ำสลับ"))
    return out


def _spoken(film):
    """What ffmpeg says while it reads the whole file: damage, silence, loudness."""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(film), "-af", "silencedetect=n=-50dB:d=1.5,ebur128=peak=true", "-f", "null", "-"], capture_output=True)
    return p.stderr.decode("utf-8", "replace")


DAMAGE = re.compile(r"error while decoding|corrupt|Invalid data|concealing|non-existing|Error submitting|left block unavailable|cabac|decode_slice", re.I)


def of_file(d, film, total):
    import clips
    import outputs
    w, h, secs = outputs._probe(film)
    out, said = [], _spoken(film)
    if DAMAGE.search(said):
        out.append(_item("broken", 0, 0, "ไฟล์เสียหายบางส่วน ประกอบ MV ใหม่", "error"))
    want = modes.size_of(d) or clips.frame_size(d)
    if (w, h) != tuple(want):
        out.append(_item("size", 0, 0, f"ภาพขนาด {w}×{h} ไม่ตรงกับที่ตั้งไว้ {want[0]}×{want[1]}"))
    if total and abs(secs - total) > .3:
        out.append(_item("length", min(secs, total), max(secs, total), f"วิดีโอยาว {secs:.1f} วินาที แต่เพลงยาว {total:.1f} วินาที", "error"))
    if "Audio:" not in said:
        return [*out, _item("sound", 0, 0, "ไฟล์นี้ไม่มีเสียง", "error")]
    quiet = _silences(said, secs)
    song = Path(d) / "song/song.mp3"
    known = _silences(_spoken(song), total) if quiet and song.exists() else []
    out += [_item("silence", a, b, f"เสียงเงียบ {b - a:.1f} วินาที แต่เพลงต้นฉบับมีเสียง", "error") for a, b in quiet
            if not any(x - .5 <= a and b <= y + .5 for x, y in known) and a < secs - 2]
    peak = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", said)
    if peak and float(peak[-1]) > .5:
        out.append(_item("loud", 0, 0, f"เสียงดังเกินขีด {float(peak[-1]):.1f} dB อาจแตกบนบางเครื่อง", "info"))
    return out


def _silences(said, total):
    starts, ends = ([float(x) for x in re.findall(rf"silence_{k}: (-?[\d.]+)", said)] for k in ("start", "end"))
    return [(max(0, a), b) for a, b in zip(starts, [*ends, total])]


def of_timeline(d, tl):
    """Faults that are known from the cut itself."""
    out = [_item("lipsync", s["start"] / FPS, s["end"] / FPS, "ช็อตร้องถูกเลื่อนจากตำแหน่งเดิมของเพลง ปากจะไม่ตรง") for s in tl["shots"] if s["sung"] and not timeline.in_sync(tl, s)]
    out += [_item("short", s["start"] / FPS, s["end"] / FPS, f"ช็อตนี้สั้นแค่ {length(s)} เฟรม อาจดูเหมือนภาพกระตุก") for s in tl["shots"] if length(s) < 6]
    return out


def _of_words(d, total):
    import lyric_edit
    doc = lyric_edit.load(d)
    lines = {x["id"]: x for x in doc["lines"]}
    found = lyric_edit.check(doc["lines"], total, doc["names"])
    return [_item("subtitle", lines[x["id"]]["start"], lines[x["id"]]["end"], f"“{lines[x['id']]['text'][:40]}” {x['text']}") for x in found]


def work(d, args, report):
    """Measure the newest finished film and keep the result."""
    import clips
    import release_pack
    d = Path(d)
    film = release_pack._newest(d)
    song = d / "song/song.mp3"
    total = clips.duration(song) if song.exists() else 0
    try:
        tl = timeline.view(d)
    except reviews.Blocked:
        tl = None

    def still(second):
        if not tl:
            return modes.size_of(d) is not None  # one standing picture is what this project makes
        shot = next((s for s in tl["shots"] if s["start"] <= second * FPS < s["end"]), None)
        return bool(shot and (tl["cast"].get(shot["clip"]) or {}).get("still"))
    report(0, "กำลังดูภาพทุกเฟรม")
    items = of_pictures(_pictures(film, report, total or 1), still)
    report(.65, "กำลังฟังเสียงและตรวจไฟล์")
    items += of_file(d, film, total)
    report(.95, "กำลังตรวจลำดับภาพและเนื้อร้อง")
    items += (of_timeline(d, tl) if tl else []) + _of_words(d, total or 1e9)
    st = film.stat()

    def fn(old):
        return {"at": datetime.datetime.now().isoformat(timespec="seconds"), "film": film.relative_to(d).as_posix(), "size": st.st_size, "mtime": st.st_mtime_ns, "items": items[:MAX_ITEMS],
                "looked": [], "seen": [], "ignored": old.get("ignored", [])}
    _change(d, fn)
    return {"result": {"found": sum(i["level"] != "info" for i in items)}}


def _change(d, fn):
    path = file_of(d)
    path.parent.mkdir(exist_ok=True)
    with statusio.lock(path):
        statusio.write(path, fn(statusio.read(path) if path.exists() else {}))


# ---------- the report ----------

def report(d):
    """{"at", "film", "old", "items", "checks": [{kind, name, by}], "cannot"}; at = None when nothing was checked."""
    path = file_of(d)
    if not path.exists():
        return {"at": None, "film": "", "old": False, "items": [], "checks": [{"kind": k, "name": n, "by": None} for k, (n, _) in KINDS.items()], "cannot": CANNOT}
    saved = statusio.read(path)
    film = Path(d) / saved["film"]
    same = film.exists() and (film.stat().st_size, film.stat().st_mtime_ns) == (saved["size"], saved["mtime"])
    try:
        shots = timeline.view(d)["shots"]
    except reviews.Blocked:
        shots = []

    def shot_at(second):
        return next((s["id"] for s in shots if s["start"] <= second * FPS < s["end"]), None)
    items = [{**i, "group": GROUP.get(i["kind"], i["kind"]), "shot": shot_at(i["start"]), "ignored": i["id"] in saved["ignored"]} for i in [*saved["items"], *saved["seen"]]]
    order = {"error": 0, "warn": 1, "info": 2}
    return {"at": saved["at"], "film": film.name, "old": not same, "items": sorted(items, key=lambda i: (i["ignored"], order[i["level"]], i["start"])),
            "checks": [{"kind": k, "name": n, "by": by if by == "app" or k in saved["looked"] else None} for k, (n, by) in KINDS.items()], "cannot": CANNOT}


def ignore(d, item_id, on):
    if not isinstance(item_id, str) or type(on) is not bool or not file_of(d).exists():
        raise reviews.Blocked("ไม่พบรายการนี้แล้ว ตรวจใหม่อีกครั้ง")
    _change(d, lambda q: {**q, "ignored": [*[x for x in q["ignored"] if x != item_id], *([item_id] if on else [])][-MAX_ITEMS:]})


def add(d, found):
    """What the AI saw. `looked` names every kind it really looked at, also when nothing was wrong."""
    eyes = {k for k, (_, by) in KINDS.items() if by == "ai"}
    looked, items = (found.get("looked"), found.get("items", [])) if isinstance(found, dict) else (None, None)
    if not isinstance(looked, list) or not looked or not set(map(str, looked)) <= eyes or not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise reviews.Blocked(f"looked must name some of {sorted(eyes)}; items is a list")
    if not file_of(d).exists():
        raise reviews.Blocked("run quality.py check first")
    try:
        total = timeline.view(d)["frames"] / FPS
    except reviews.Blocked:
        total = 3600
    out = []
    for i in items:
        start, end = (i.get(k) for k in ("start", "end")) if isinstance(i, dict) else (None, None)
        if (type(start) not in (int, float) or not 0 <= start <= total or i.get("kind") not in looked or not isinstance(i.get("text"), str) or not i["text"].strip()
                or (end is not None and type(end) not in (int, float))):
            raise reviews.Blocked(f"bad item: {json.dumps(i, ensure_ascii=False)[:200]}")
        out.append(_item(i["kind"], start, min(end if end is not None else start, total), i["text"].strip()[:MAX_TEXT], by="ai"))

    def fn(q):
        kept = [x for x in q["seen"] if x["kind"] not in looked]
        return {**q, "looked": sorted({*q["looked"], *looked}), "seen": kept + out}
    _change(d, fn)


def sheets(d):
    """Contact sheets of the film, one early and one late picture per shot with their times: [files]"""
    import release_pack
    from PIL import Image, ImageDraw, ImageFont
    import lyric_files
    d = Path(d)
    film, folder = release_pack._newest(d), d / "work" / "quality"
    folder.mkdir(parents=True, exist_ok=True)
    import outputs
    w, h, secs = outputs._probe(film)
    try:
        times = [(s["start"] + length(s) * k) / FPS for s in timeline.view(d)["shots"] for k in ((.25, .75) if length(s) >= FPS else (.5,))]
    except reviews.Blocked:
        times = [secs * (i + .5) / 24 for i in range(24)]
    tile = (384, round(384 * h / w / 2) * 2)
    font_file = lyric_files.FONTS / lyric_files.FONT_FILE
    font = ImageFont.truetype(str(font_file), 20) if font_file.exists() else ImageFont.load_default()
    out, per = [], SHEET[0] * SHEET[1]
    for old in folder.glob("sheet-*.jpg"):
        old.unlink()
    for page in range(0, len(times), per):
        sheet = Image.new("RGB", (tile[0] * SHEET[0], (tile[1] + 26) * SHEET[1]), (20, 20, 20))
        draw = ImageDraw.Draw(sheet)
        for i, t in enumerate(times[page:page + per]):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(film), "-frames:v", "1", "-vf", f"scale={tile[0]}:{tile[1]}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                 capture_output=True).stdout
            x, y = i % SHEET[0] * tile[0], i // SHEET[0] * (tile[1] + 26)
            if len(raw) == tile[0] * tile[1] * 3:
                sheet.paste(Image.frombytes("RGB", tile, raw), (x, y + 26))
            draw.text((x + 6, y), f"{t:.2f}s", fill=(255, 220, 90), font=font)
        path = folder / f"sheet-{page // per + 1:02d}.jpg"
        sheet.save(path, quality=88)
        out.append(path)
    return out


if __name__ == "__main__":
    try:
        entitlement.require("assemble")
        if sys.argv[1:2] == ["check"]:
            work(sys.argv[2], {}, lambda *a, **k: None)
            for i in report(sys.argv[2])["items"]:
                print(f"{i['start']:7.2f}  {i['level']:5} {i['kind']:9} {i['text']}")
        elif sys.argv[1:2] == ["sheet"]:
            print("\n".join(map(str, sheets(sys.argv[2]))))
        elif sys.argv[1:2] == ["add"] and len(sys.argv) == 4:
            add(sys.argv[2], json.loads(Path(sys.argv[3]).read_text(encoding="utf-8-sig")))
            print("saved")
        else:
            sys.exit(__doc__)
    except (reviews.Blocked, entitlement.Denied, OSError, ValueError) as e:
        sys.exit(entitlement.cli_text(e))
