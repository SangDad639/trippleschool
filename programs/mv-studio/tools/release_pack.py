"""Everything for the release day in one ZIP, made on this computer from the finished MV. Nothing is posted anywhere.

  edit/release.json   {rev, title, artist, date, closing, texts: {youtube, short, tags}, done, moved, notes}
  final/release/      the files, and <title>.zip with all of them

  py release_pack.py texts . <file.json>      the AI saves better post texts ({"youtube", "short", "tags"})
"""
import datetime
import json
import re
import sys
import zipfile
from pathlib import Path

import budget
import covers
import entitlement
import lyric_edit
import outputs
import reviews
import statusio
from timeline import Stale

EMPTY = {"rev": 0, "title": "", "artist": "", "date": "", "closing": "", "texts": {}, "done": [], "moved": {}, "notes": {}}
TEXTS = ("youtube", "short", "tags")
LONGEST = {"title": 80, "artist": 60, "closing": 60, "youtube": 5000, "short": 2200, "tags": 500, "note": 1000}
MAX_MOVE = 60
ITEMS = {  # id: (name, what it is, files)
    "mv": ("MV เต็มเพลง", "ไฟล์ล่าสุดที่ประกอบแล้ว", ["MV.mp4"]),
    "mv_sub": ("MV พร้อมเนื้อร้อง", "ตัวหนังสือจากแท็บเนื้อร้อง", ["MV-เนื้อร้อง.mp4"]),
    "hook15": ("คลิปฮุก 15 วินาที", "แนวตั้ง ครอปตามตัวละคร มีเนื้อร้อง", ["ฮุก-15วิ-แนวตั้ง.mp4"]),
    "hook30": ("คลิปฮุก 30 วินาที", "แนวตั้ง ครอปตามตัวละคร มีเนื้อร้อง", ["ฮุก-30วิ-แนวตั้ง.mp4"]),
    "teaser": ("ทีเซอร์", "แนวนอน 15–20 วินาที มีชื่อเพลงและวันปล่อย", ["ทีเซอร์.mp4"]),
    "canvas": ("ลูปสั้นไม่มีเสียง", "แนวตั้ง 3–8 วินาที สำหรับหน้าเพลง", ["ลูป-แนวตั้ง.mp4"]),
    "covers": ("ปก YouTube 3 แบบ", "1280×720", ["ปก-YouTube-1.jpg", "ปก-YouTube-2.jpg", "ปก-YouTube-3.jpg"]),
    "single": ("ปกซิงเกิล", "3000×3000", ["ปกซิงเกิล.jpg"]),
    "poster": ("โปสเตอร์", "แนวตั้ง 1600×2400", ["โปสเตอร์.jpg"]),
    "texts": ("ข้อความและแฮชแท็ก", "คำบรรยาย YouTube โพสต์สั้น และแฮชแท็ก", ["ข้อความโพสต์.txt"]),
}
EXTRAS = {"cover_ai": "ปกภาพใหม่จาก AI", "poster_ai": "โปสเตอร์ภาพใหม่จาก AI"}


def file_of(d):
    return Path(d) / "edit" / "release.json"


def folder_of(d):
    return Path(d) / "final" / "release"


# ---------- what the owner filled in ----------

def _job(d):
    path = Path(d) / "job.json"
    return statusio.read(path) if path.exists() else {}


def _saved(d):
    path = file_of(d)
    return {**EMPTY, **(statusio.read(path) if path.exists() else {})}


def _tag(text):
    text = re.sub(r"[^\w\u0e00-\u0e7f]+", "", text)
    return f"#{text}" if text else ""


def _catchy(lines):
    """The line that is sung most often (the hook), else the longest one."""
    texts = [x["text"].replace("\n", " ") for x in lines]
    return max(texts, key=lambda t: (texts.count(t), len(t)), default="")


def draft(doc, lines):
    """Post texts from the song itself; the AI or the owner can write better ones over them."""
    title, artist, hook = doc["title"], doc["artist"], _catchy(lines)
    head = f"{title} - {artist}" if artist else title
    when = f"\nปล่อย {thai_date(doc['date'])}" if doc["date"] else ""
    tags = " ".join(dict.fromkeys(t for t in (_tag(title), _tag(artist), "#เพลงใหม่", "#MV", "#เพลงไทย") if t))
    words = "\n".join(x["text"].replace("\n", " ") for x in lines)
    return {"youtube": "\n\n".join(p for p in (f"{head} [Official MV]", f"“{hook}”" if hook else "", f"เนื้อเพลง\n{words}" if words else "", tags) if p)[:LONGEST["youtube"]],
            "short": "\n".join(p for p in (f"“{hook}”" if hook else head, f"{head}{when}", "ฟังเต็มเพลงที่ลิงก์หน้าโปรไฟล์") if p), "tags": tags}


def load(d):
    """What is saved, with drafts where nothing was written. `own` = texts the owner or the AI wrote."""
    saved = _saved(d)
    doc = {**saved, "title": saved["title"] or str(_job(d).get("title") or "")[:LONGEST["title"]], "artist": saved["artist"] or str((_job(d).get("artist") or {}).get("name") or "")}
    try:
        lines = lyric_edit.load(d)["lines"]
    except reviews.Blocked:
        lines = []
    return {**doc, "texts": {**draft(doc, lines), **saved["texts"]}, "own": sorted(saved["texts"])}


def _bad():
    return reviews.Blocked("ข้อมูลชุดปล่อยเพลงไม่ถูกต้อง กรุณาโหลดหน้าใหม่")


def _words(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise _bad()
    return value.strip()


def _checked(key, value):
    if key in ("title", "artist", "closing"):
        return _words(value, LONGEST[key])
    if key == "date":
        try:
            return datetime.date.fromisoformat(value).isoformat() if value else ""
        except (ValueError, TypeError) as e:
            raise reviews.Blocked("วันที่ไม่ถูกต้อง") from e
    import promo
    if key == "done" and isinstance(value, list) and set(value) <= set(promo.PLAN):
        return sorted(set(value))
    if isinstance(value, dict):
        if key == "texts" and set(value) <= set(TEXTS):
            return {k: _words(v, LONGEST[k]) for k, v in value.items()}
        if key == "notes" and set(value) <= set(promo.PLAN):
            return {k: _words(v, LONGEST["note"]) for k, v in value.items()}
        if key == "moved" and set(value) <= set(promo.PLAN) and all(type(v) is int and abs(v) <= MAX_MOVE for v in value.values()):
            return value
    raise _bad()


def save(d, *, rev, changes):
    if not isinstance(changes, dict) or not changes or set(changes) - (set(EMPTY) - {"rev"}):
        raise _bad()
    changes = {k: _checked(k, v) for k, v in changes.items()}
    path = file_of(d)
    path.parent.mkdir(exist_ok=True)
    with statusio.lock(path):
        now = _saved(d)
        if now["rev"] != rev:
            raise Stale("ข้อมูลถูกแก้จากอีกหน้าต่าง โหลดล่าสุดให้แล้ว กรุณาลองอีกครั้ง")
        merged = {k: {**now[k], **v} if isinstance(v, dict) else v for k, v in changes.items()}
        merged = {k: {a: b for a, b in v.items() if b not in ("", 0)} if isinstance(v, dict) else v for k, v in merged.items()}
        statusio.write(path, {**now, **merged, "rev": rev + 1})
    return load(d)


THAI_MONTHS = "ม.ค. ก.พ. มี.ค. เม.ย. พ.ค. มิ.ย. ก.ค. ส.ค. ก.ย. ต.ค. พ.ย. ธ.ค.".split()


def thai_date(iso):
    day = datetime.date.fromisoformat(iso)
    return f"{day.day} {THAI_MONTHS[day.month - 1]} {day.year + 543}"


# ---------- what can be made ----------

def _ready(d, item):
    files = [folder_of(d) / n for n in ITEMS[item][2]]
    return min(f.stat().st_mtime for f in files) if all(f.exists() for f in files) else None


def offer(d):
    """{"items": free files with the time they were made, "extras": what the AI can make for credits}"""
    price, ready_words = budget.image_price(_job(d)), outputs._pictures_only(d)
    return {"items": [{"id": k, "name": name, "what": what, "ready": _ready(d, k), "files": files} for k, (name, what, files) in ITEMS.items()
                      if not (k == "mv_sub" and ready_words)],
            "extras": [{"id": k, "name": name, "credits": price} for k, name in EXTRAS.items()]}


def _window(d, seconds, total):
    """The catchiest part of this length."""
    import hook
    found = hook.windows(d, total)
    start, end = found[0][0] if found else (total * .4, total * .4 + 20)
    seconds = min(seconds, total)
    if end - start < seconds:   # a longer clip begins a little before the hook
        start = max(0, end - seconds)
    start = max(0, min(start, total - seconds))
    return round(start, 3), round(start + seconds, 3)


def _clip(d, doc, item, report):
    total = outputs._probe(outputs.film_of(d))[2]
    seconds = {"hook15": 15, "hook30": 30, "teaser": 18}[item]
    start, end = _window(d, seconds, total)
    args = {"shape": "9:16", "start": start, "end": end, "lyrics": True, "fades": True}
    if item == "teaser":
        when = f"ปล่อย {thai_date(doc['date'])}" if doc["date"] else "เร็ว ๆ นี้"
        args = {**args, "shape": "16:9", "lyrics": False, "title": doc["title"], "closing": doc["closing"] or when}
    outputs.make(d, "clip", args, report, out=folder_of(d) / ITEMS[item][2][0])
    return []


def _newest(d):
    """The MV as it was delivered: the newest finished file of the edited cut."""
    import timeline
    if outputs._pictures_only(d):
        return outputs.film_of(d)
    ready = [p for p in (Path(d) / "final").glob("*.mp4") if p.is_file() and p.name not in ("hook.mp4", "mv_sub.mp4")]
    if not ready:
        raise reviews.Blocked("ยังไม่มี MV ที่ประกอบแล้ว")
    newest = max(ready, key=lambda p: p.stat().st_mtime)
    if why := timeline.delivery_problem(d, newest):
        raise reviews.Blocked(why)
    return newest


def _copy(source, out):
    fresh = out.with_name(f".{out.name}.tmp")
    fresh.write_bytes(b"")
    with source.open("rb") as a, fresh.open("wb") as b:
        while chunk := a.read(1 << 20):
            b.write(chunk)
    fresh.replace(out)


def _make(d, doc, item, ranked, report):
    """Make one item. Returns what the owner should look at."""
    folder, names = folder_of(d), ITEMS[item][2]
    line = f"ปล่อย {thai_date(doc['date'])}" if doc["date"] else ""
    if item == "mv":
        _copy(_newest(d), folder / names[0])
    elif item == "mv_sub":
        outputs.make(d, "sub", {}, report, out=folder / names[0])
    elif item == "canvas":
        outputs.make(d, "canvas", {}, report, out=folder / names[0])
    elif item in ("hook15", "hook30", "teaser"):
        return _clip(d, doc, item, report)
    elif item == "texts":
        texts = doc["texts"]
        (folder / names[0]).write_text(f"YouTube\n{'=' * 20}\n{texts['youtube']}\n\n\nโพสต์สั้น\n{'=' * 20}\n{texts['short']}\n\n{texts['tags']}\n", encoding="utf-8-sig")
    else:
        kinds = ("cover1", "cover2", "cover3") if item == "covers" else (item,)
        made = [covers.make(d, kind, folder / name, title=doc["title"], artist=doc["artist"], line=line if item == "poster" else "", ranked=ranked())
                for kind, name in zip(kinds, names)]
        return [f"{name}: {p}" for m, name in zip(made, names) for p in m["problems"]]
    return []


def _describe(path, item):
    entry = {"item": item, "file": path.name, "size": path.stat().st_size}
    if path.suffix == ".txt":
        return entry
    w, h, secs = outputs._probe(path)
    return {**entry, "width": w, "height": h, **({"seconds": round(secs, 2)} if path.suffix == ".mp4" else {})}


def _zip(d, doc):
    folder, listed = folder_of(d), []
    name = re.sub(r'[\\/:*?"<>|\s]+', "-", doc["title"]).strip("-.")[:60] or "release"
    fresh, target = folder / ".pack.tmp", folder / f"{name}.zip"
    with zipfile.ZipFile(fresh, "w", zipfile.ZIP_STORED) as z:
        for item, (_, _, names) in ITEMS.items():
            for path in (folder / n for n in names if (folder / n).exists()):
                listed.append(_describe(path, item))
                z.write(path, path.name)
        z.writestr("รายการไฟล์.json", json.dumps({"title": doc["title"], "artist": doc["artist"], "date": doc["date"], "files": listed}, ensure_ascii=False, indent=1))
    for old in folder.glob("*.zip"):
        old.unlink()
    fresh.replace(target)
    return target


def teaser_work(d, args, report):
    """Cut a teaser from this project's finished film without rebuilding the release pack."""
    d = Path(d)
    _clip(d, load(d), "teaser", report)
    return {"files": [folder_of(d) / ITEMS["teaser"][2][0]]}


def work(d, args, report):
    """Make the chosen items, then the ZIP of everything that is ready. One that fails does not stop the others."""
    d, items = Path(d), args.get("items")
    if not isinstance(items, list) or not items or not all(isinstance(i, str) and i in ITEMS for i in items):
        raise reviews.Blocked("เลือกไฟล์ที่ต้องการก่อน")
    doc, notes, kept = load(d), [], []
    folder_of(d).mkdir(parents=True, exist_ok=True)

    def ranked():
        if not kept:
            kept.extend(covers.moments(d))
        return kept
    items = [i for i in ITEMS if i in items]
    for n, item in enumerate(items):
        report(n / len(items), ITEMS[item][0])
        try:
            notes += _make(d, doc, item, ranked, lambda share, n=n: report((n + share) / len(items)))
        except reviews.Blocked as e:
            notes.append(f"{ITEMS[item][0]}: {e}")
    if not any(_ready(d, i) for i in items):
        raise reviews.Blocked(" · ".join(notes))
    report(.98, "กำลังรวมไฟล์")
    return {"files": [_zip(d, doc)], "notes": notes}


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != "texts":
        sys.exit(__doc__)
    try:
        entitlement.require("assemble")
        save(sys.argv[2], rev=_saved(sys.argv[2])["rev"], changes={"texts": json.loads(Path(sys.argv[3]).read_text(encoding="utf-8-sig"))})
    except (reviews.Blocked, entitlement.Denied, OSError, ValueError) as e:
        sys.exit(entitlement.cli_text(e))
    print("saved")
