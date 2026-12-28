"""Thai Lyric Studio: the words of the song as the owner wants them, with a time for every line and word.

Until the first change the lines come from the song analysis (song/lyrics_words.json or song/lines.json). Changes are
kept in edit/lyrics.json; those files are never touched.

  edit/lyrics.json  {format, rev, lines: [{id, start, end, text, words, sub}], style, names, back}
    words  [{text, start, end}] - together exactly the text, or [] when only the line is timed
    sub    a second line shown smaller (translation), optional
    names  words whose spelling is locked
    back   earlier versions, newest last (undo)
"""
import difflib
import math
import re
import unicodedata
from pathlib import Path

import reviews
import statusio
from timeline import Stale

FORMAT = 1
MAX_LINES, MAX_TEXT, MAX_NAMES, UNDO = 600, 300, 100, 20
SHORT_S, FAST_CPS = 0.4, 22        # a line this short, or this many letters per second, cannot be read
MARK = re.compile("[\u0e31\u0e33-\u0e3a\u0e47-\u0e4e]")   # Thai vowels and tone marks that sit on another letter
DOUBLED = re.compile("[\u0e48-\u0e4b]{2}|[\u0e34-\u0e39\u0e31]{2}|(?:^|\\s)[\u0e31\u0e34-\u0e3a\u0e47-\u0e4e]")
STYLE = {"preset": "clean", "accent": "", "size": 1.0, "place": "bottom"}
PLACES = ("bottom", "middle", "top")
WHY = {"overlap": "เวลาทับกับบรรทัดก่อนหน้า", "short": "ขึ้นจอสั้นเกินไป", "fast": "คำเยอะเกินเวลา อ่านไม่ทัน", "outside": "อยู่นอกเพลง",
       "marks": "สระหรือวรรณยุกต์ซ้อนกัน", "spelling": "สะกดไม่ตรงกับคำที่ล็อกไว้", "wide": "ยาวเกินจอมือถือ เว้นวรรคหรือแบ่งบรรทัด"}


def file_of(d):
    return Path(d) / "edit" / "lyrics.json"


def clean(text):
    """Repair what looks right but is typed wrong: เเ -> แ, a taken-apart ำ, marks in the wrong order, invisible characters."""
    text = unicodedata.normalize("NFC", text)
    text = re.sub("[\u200b-\u200f\u2028\u2029\ufeff]", "", text).replace("เเ", "แ")
    text = re.sub("\u0e4d([\u0e48-\u0e4b]?)\u0e32", "\\1\u0e33", text)       # ํ + tone + า -> tone + ำ
    text = re.sub("([\u0e48-\u0e4b])\u0e4d\u0e32", "\\1\u0e33", text)
    text = re.sub("([\u0e48-\u0e4b])([\u0e34-\u0e39\u0e31])", "\\2\\1", text)  # the vowel comes before the tone mark
    return "\n".join(re.sub(r"[^\S\n]+", " ", part).strip() for part in text.split("\n")).strip()


# ---------- loading ----------

def _from_words(words):
    import clips
    out = []
    for group in clips.word_lines(words):
        parts = [{"text": w["t"], "start": w["heard"], "end": w["end"]} for w in group]
        parts[0]["text"], parts[-1]["text"] = parts[0]["text"].lstrip(), parts[-1]["text"].rstrip()
        text = "".join(p["text"] for p in parts)
        out.append({"start": parts[0]["start"], "end": group[-1]["end"], "text": text, "words": parts})
    return out


def _from_song(d):
    words, lines = Path(d) / "song/lyrics_words.json", Path(d) / "song/lines.json"
    try:
        found = _from_words(statusio.read(words)) if words.exists() else []
        if not found and lines.exists():
            found = [{"start": x["start"], "end": x["end"], "text": clean(str(x["text"])), "words": []} for x in statusio.read(lines)]
    except (ValueError, KeyError, TypeError) as e:
        raise reviews.Blocked("ไฟล์เนื้อเพลงของงานนี้อ่านไม่ได้ ให้ AI ถอดเนื้อใหม่") from e
    return [{"id": f"l{i:02d}", **line} for i, line in enumerate(found, 1)]


def _chosen(d):
    """The letters picked for a Lyric Video when the job was made."""
    import modes
    path = Path(d) / "job.json"
    letters = modes.of(statusio.read(path))["chosen"].get("letters") if path.exists() else None
    return {"preset": letters} if letters else {}


def load(d):
    path = file_of(d)
    if not path.exists():
        return {"format": FORMAT, "rev": 0, "lines": _from_song(d), "style": {**STYLE, **_chosen(d)}, "names": [], "back": []}
    doc = statusio.read(path)
    if doc.get("format", 0) > FORMAT:
        raise reviews.Blocked("เนื้อเพลงนี้แก้จาก MV Studio รุ่นใหม่กว่า อัปเดตโปรแกรมก่อน")
    return doc


# ---------- saving ----------

def _bad(why="ข้อมูลเนื้อเพลงไม่ถูกต้อง กรุณาโหลดหน้าใหม่"):
    return reviews.Blocked(why)


def _time(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise _bad()
    return round(value, 3)


def _word(w):
    if not isinstance(w, dict) or not isinstance(w.get("text"), str):
        raise _bad()
    return {"text": w["text"], "start": _time(w.get("start")), "end": _time(w.get("end"))}


def _carry(words, text):
    """The times of the words for a corrected text: every word keeps its place, [] when the text is another one."""
    old = "".join(w["text"] for w in words)
    if old == text or not words:
        return words
    match = difflib.SequenceMatcher(None, old, text, autojunk=False)
    if match.ratio() < 0.6:
        return []
    moved = [0] * (len(old) + 1)
    for _, a, b, x, y in match.get_opcodes():
        for i in range(a, b + 1):
            moved[i] = min(y, x + i - a) if i < b else y
    out, at, seen = [], 0, 0
    for n, w in enumerate(words):
        seen += len(w["text"])
        end = len(text) if n == len(words) - 1 else moved[seen]
        while end < len(text) and MARK.match(text[end]):
            end += 1
        if end > at:
            out.append({**w, "text": text[at:end]})
            at = end
    return out


def _line(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not isinstance(raw.get("text"), str) or len(raw["text"]) > MAX_TEXT:
        raise _bad()
    start, end, text = _time(raw.get("start")), _time(raw.get("end")), clean(raw["text"])
    if end <= start:
        raise _bad(f"บรรทัด “{text[:30]}” ต้องจบหลังเวลาเริ่ม")
    words = [_word(w) for w in raw.get("words") or []]
    words = _carry(words, text)
    fits = all(a["start"] <= a["end"] <= b["start"] + 1e-6 for a, b in zip(words, words[1:]))
    sub = clean(raw["sub"])[:MAX_TEXT] if isinstance(raw.get("sub"), str) else ""
    return {"id": raw["id"][:20], "start": start, "end": end, "text": text, "words": words if fits else [], **({"sub": sub} if sub else {})}


def _style(raw):
    from lyric_files import PRESETS
    if not isinstance(raw, dict) or set(raw) - set(STYLE):
        raise _bad()
    style = {**STYLE, **raw}
    if (style["preset"] not in PRESETS or style["place"] not in PLACES or type(style["size"]) not in (int, float)
            or not 0.6 <= style["size"] <= 1.6 or not re.fullmatch(r"(#[0-9a-fA-F]{6})?", str(style["accent"]))):
        raise _bad("รูปแบบตัวอักษรไม่ถูกต้อง")
    return style


def save(d, *, rev, lines, style, names):
    if not isinstance(lines, list) or len(lines) > MAX_LINES or not isinstance(names, list) or len(names) > MAX_NAMES:
        raise _bad()
    lines = sorted((line for line in map(_line, lines) if line["text"]), key=lambda x: x["start"])
    if len({line["id"] for line in lines}) != len(lines) or not all(isinstance(n, str) for n in names):
        raise _bad()
    names = list(dict.fromkeys(n for n in (clean(x)[:60] for x in names) if n))
    style = _style(style)

    def fn(now):
        keep = {"lines": now["lines"], "style": now["style"], "names": now["names"]}
        return {"lines": lines, "style": style, "names": names, "back": [*now["back"], keep][-UNDO:]}
    return _write(d, rev, fn)


def undo(d, *, rev):
    def fn(now):
        if not now["back"]:
            raise reviews.Blocked("ไม่มีขั้นให้ย้อนกลับแล้ว")
        return {**now["back"][-1], "back": now["back"][:-1]}
    return _write(d, rev, fn)


def _write(d, rev, fn):
    path = file_of(d)
    path.parent.mkdir(exist_ok=True)
    with statusio.lock(path):
        now = load(d)
        if rev != now["rev"]:
            raise Stale("เนื้อเพลงถูกแก้จากอีกหน้าต่าง โหลดล่าสุดให้แล้ว กรุณาลองอีกครั้ง")
        doc = {"format": FORMAT, "rev": rev + 1, **fn(now)}
        statusio.write(path, doc)
    return doc


# ---------- checking ----------

def _bones(text):
    """Letters without vowels above/below and tone marks, and where each came from."""
    kept = [(ch.casefold(), i) for i, ch in enumerate(text) if not MARK.match(ch)]
    return "".join(ch for ch, _ in kept), [i for _, i in kept]


def _misspelled(text, name):
    bones, where = _bones(text)
    want = _bones(name)[0]
    at = bones.find(want) if len(want) > 1 else -1
    while at >= 0:
        end = where[at + len(want)] if at + len(want) < len(where) else len(text)
        if text[where[at]:end].strip() != name:
            return True
        at = bones.find(want, at + 1)
    return False


def check(lines, total, names=()):
    """[{id, why, text}] for every line a person should look at."""
    from lyric_files import too_wide
    out = []
    for i, line in enumerate(lines):
        secs, letters = line["end"] - line["start"], len(_bones(line["text"])[0].replace(" ", ""))
        tests = {"overlap": i and line["start"] < lines[i - 1]["end"] - 0.05, "outside": line["end"] > total + 0.1, "short": secs < SHORT_S,
                 "fast": secs >= SHORT_S and letters / secs > FAST_CPS, "marks": DOUBLED.search(line["text"]),
                 "spelling": any(_misspelled(line["text"], n) for n in names), "wide": too_wide(line["text"])}
        out += [{"id": line["id"], "why": why, "text": WHY[why]} for why, wrong in tests.items() if wrong]
    return out


# ---------- the owner's own text ----------

def _same(a, b):
    a, b = (re.sub(r"[\s\W_]+", "", t).casefold() for t in (a, b))
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


def use_original(lines, original):
    """Put the owner's lines on the times that were heard, in order: {"lines", "missing": lines that found no place}."""
    wanted = [clean(t) for t in re.sub(r"\[[^\]]*\]", "", original).splitlines()]
    wanted = [t for t in wanted if t]
    gain = [[0.0] * (len(wanted) + 1) for _ in range(len(lines) + 1)]
    score = [[s if (s := _same(line["text"], t)) >= 0.45 else -1.0 for t in wanted] for line in lines]
    for i in range(len(lines) - 1, -1, -1):
        for k in range(len(wanted) - 1, -1, -1):
            gain[i][k] = max(gain[i + 1][k], gain[i][k + 1], gain[i + 1][k + 1] + score[i][k])
    out, missing, i, k = [], [], 0, 0
    while i < len(lines) and k < len(wanted):
        if score[i][k] > 0 and gain[i][k] == gain[i + 1][k + 1] + score[i][k]:
            text = wanted[k]
            out.append({**lines[i], "text": text, "words": _carry(lines[i]["words"], text)})
            i, k = i + 1, k + 1
        elif gain[i][k] == gain[i + 1][k]:
            out.append(lines[i])
            i += 1
        else:
            missing.append(wanted[k])
            k += 1
    return {"lines": out + lines[i:], "missing": missing + wanted[k:]}
