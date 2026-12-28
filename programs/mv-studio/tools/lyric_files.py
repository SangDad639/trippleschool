"""Lyrics as files: SRT, LRC, and ASS with the Thai styles, karaoke highlight and moving letters.

  py lyric_files.py export .      final/lyrics/lyrics.srt + .lrc + .ass (from edit/lyrics.json, or the song analysis)
"""
import functools
import re
import shutil
import sys
import tempfile
from pathlib import Path

import entitlement
import processutil as subprocess
import reviews
from lyric_edit import MARK, load

FONTS = Path(__file__).resolve().parents[1] / "pro" / "tools" / "fonts"
FONT, FONT_FILE = "Kanit Medium", "Kanit-Medium.ttf"
BASE = 0.056            # letter size as a share of the short side of the frame
LINE = 1.495            # ASS sizes are line heights: Kanit's line is this much higher than its letter size
TALL = 1.3              # letters are this much bigger on a phone-shaped frame
LEAST = 0.62            # a line is never made smaller than this share of its size
SIDE = 0.07             # empty space at both sides
PHONE = (1080, 1920)
# colours are RGB; motion: fade, pop, rise, words (each word appears when it is sung)
PRESETS = {
    "clean": dict(name="เรียบ", color="FFFFFF", accent="FFFFFF", edge="101010", outline=2.2, shadow=1, motion="fade"),
    "karaoke": dict(name="คาราโอเกะ", color="FFFFFF", accent="FFB020", edge="101010", outline=3, shadow=0, motion="fade", sweep=True),
    "luktung": dict(name="ลูกทุ่ง", color="FFF3B0", accent="FF4B3A", edge="5A0A0A", outline=4, shadow=1, motion="fade", sweep=True),
    "neon": dict(name="นีออน", color="EFFFFF", accent="38E0FF", edge="1787B8", outline=3, shadow=0, blur=5, motion="pop", sweep=True),
    "big": dict(name="ตัวใหญ่กลางจอ", color="FFFFFF", accent="FFB020", edge="000000", outline=1.5, shadow=0, motion="words", scale=1.7, place="middle"),
    "float": dict(name="ลอยขึ้น", color="FFFFFF", accent="FFFFFF", edge="202020", outline=1.6, shadow=1, motion="rise"),
}


# ---------- text ----------

def syllables(text):
    """Pieces that may be coloured one by one: a letter with everything that sits on it, leading vowels with theirs."""
    out = []
    for ch in text:
        if out and (MARK.match(ch) or ch in "ะา" or re.fullmatch("[เแโใไ]", out[-1])):
            out[-1] += ch
        else:
            out.append(ch)
    return out


@functools.lru_cache(maxsize=16)
def _font(size):
    from PIL import ImageFont
    path = FONTS / FONT_FILE
    return ImageFont.truetype(str(path), size) if path.exists() else None


def width(text, size):
    """Pixels this text takes (an estimate when the font is not installed)."""
    font = _font(100)
    letters = sum(not MARK.match(c) for c in text)
    return (font.getlength(text) if font else letters * 58) * size / 100


def fitted(text, room, size):
    """(text with line breaks, letter size) so that it fits: break at the best space first, then make it smaller."""
    if "\n" not in text and width(text, size) > room and " " in text:
        spots = [m.start() for m in re.finditer(" ", text)]
        at = min(spots, key=lambda i: max(width(text[:i], size), width(text[i + 1:], size)))
        text = text[:at] + "\n" + text[at + 1:]
    widest = max(width(part, size) for part in text.split("\n"))
    return text, size if widest <= room else max(size * LEAST, size * room / widest)


def too_wide(text):
    size = BASE * TALL * min(PHONE)
    room = PHONE[0] * (1 - 2 * SIDE)
    text, fitting = fitted(text, room, size)
    return max(width(part, fitting) for part in text.split("\n")) > room + 1


# ---------- SRT and LRC ----------

def _clock(t, comma):
    ms = max(0, round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{comma}{ms % 1000:03d}"


def srt_text(lines):
    return "\n".join(f"{i}\n{_clock(x['start'], ',')} --> {_clock(x['end'], ',')}\n{x['text']}{chr(10) + x['sub'] if x.get('sub') else ''}\n"
                     for i, x in enumerate(lines, 1))


def lrc_text(lines, title=""):
    def stamp(t):
        cs = max(0, round(t * 100))
        return f"[{cs // 6000:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}]"
    head = [f"[ti:{title}]"] if title else []
    return "\n".join(head + [stamp(x["start"]) + x["text"].replace("\n", " ") for x in lines]) + "\n"


# ---------- ASS ----------

def _ass_time(t):
    cs = max(0, round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _colour(rgb, alpha="00"):
    rgb = rgb.lstrip("#")
    return f"&H{alpha}{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}"


def _safe(text):
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", r"\N")


def _parts(line, text):
    """[(piece, centiseconds)] of the line: the sung words when they are known, else even syllables."""
    total = max(1, round((line["end"] - line["start"]) * 100))
    if line["words"]:
        starts = [round((w["start"] - line["start"]) * 100) for w in line["words"]] + [total]
        pieces = [w["text"] for w in line["words"]]
        times = [max(0, b - a) for a, b in zip(starts, starts[1:])]
        if len(pieces) == 1 or "".join(pieces) == text:
            return list(zip(pieces, times))
    pieces = syllables(text)
    voiced = max(1, sum(bool(p.strip()) for p in pieces))
    edges, seen = [0], 0
    for p in pieces:
        seen += bool(p.strip())
        edges.append(round(total * seen / voiced))
    return [(p, b - a) for p, a, b in zip(pieces, edges, edges[1:])]


def _broken(parts, text):
    """The pieces of `parts` with the line breaks `text` got (same letters, a space became a break)."""
    out, at = [], 0
    for piece, cs in parts:
        out.append((text[at:at + len(piece)], cs))
        at += len(piece)
    return out


def _body(line, text, look):
    if look["motion"] == "words":
        out, at = "", 0
        for piece, cs in _broken(_parts(line, line["text"]), text):
            out += rf"{{\alpha&HFF&\t({at * 10},{at * 10 + 120},\alpha&H00&)}}{_safe(piece)}"
            at += cs
        return out
    if look.get("sweep"):
        return "".join(rf"{{\kf{cs}}}{_safe(piece)}" for piece, cs in _broken(_parts(line, line["text"]), text))
    return _safe(text)


def _motion(look, size, x, y, scale):
    blur = rf"\blur{look['blur'] * scale:.1f}" if look.get("blur") else ""
    if look["motion"] == "pop":
        return rf"{{\fad(80,160){blur}\fscx86\fscy86\t(0,140,\fscx100\fscy100)}}"
    if look["motion"] == "rise":
        return rf"{{\fad(220,220){blur}\move({x},{y + size * .7:.0f},{x},{y},0,320)}}"
    return rf"{{\fad({0 if look['motion'] == 'words' else 120},140){blur}}}"


HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{styles}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _look(style):
    preset = PRESETS[style.get("preset", "clean")]
    place = preset.get("place", "bottom") if style.get("place", "bottom") == "bottom" else style["place"]
    return {**preset, "accent": (style.get("accent") or preset["accent"]).lstrip("#"), "place": place}


def ass_text(doc, frame, style, *, start=0.0, end=None, notes=()):
    """The subtitle file for a film that shows seconds start..end of the song.
    notes = [(from second, to second, text, size share, place)] on the film's own clock: titles, release dates."""
    w, h = frame
    look, short = _look(style), min(w, h)
    scale, size = short / 1080, short * BASE * (TALL if h > w else 1) * look.get("scale", 1) * style.get("size", 1)
    room = w * (1 - 2 * SIDE)
    up = {"bottom": h * (0.17 if h > w else 0.08), "middle": 0, "top": h * (0.14 if h > w else 0.08)}  # clear of the buttons of a phone app
    where = {"bottom": 2, "middle": 5, "top": 8}
    y = {"bottom": h - up["bottom"], "middle": h / 2, "top": up["top"]}
    accent, plain = _colour(look["accent"]), _colour(look["color"])
    first, second = (accent, plain) if look.get("sweep") else (plain, plain)

    def row(name, height, one, two, place):
        return (f"Style: {name},{FONT},{height * LINE:.0f},{one},{two},{_colour(look['edge'])},{_colour('000000', '70')},0,0,0,0,100,100,0,0,1,"
                f"{look['outline'] * scale:.1f},{look['shadow'] * scale:.1f},{where[place]},{w * SIDE:.0f},{w * SIDE:.0f},{up[place]:.0f},1")
    styles = [row("Line", size, first, second, look["place"]), *(row(f"Note{p}", size, plain, plain, p) for p in where)]
    out, end = [], end if end is not None else max((x["end"] for x in doc["lines"]), default=0) + 1

    def event(name, a, b, text):
        out.append(f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},{name},,0,0,0,,{text}")
    for line in doc["lines"]:
        if line["end"] <= start or line["start"] >= end:
            continue
        if line["start"] < start - 0.05:  # already half sung when the film starts: no highlight that would be late
            line = {**line, "start": start, "words": []}
        text, fit = fitted(line["text"], room, size)
        tags = _motion(look, size, round(w / 2), round(y[look["place"]]), scale) + (rf"{{\fs{fit * LINE:.0f}}}" if fit != size else "")
        sub = rf"\N{{\r\fs{size * .62 * LINE:.0f}\1c{plain}&}}{_safe(line['sub'])}" if line.get("sub") else ""
        event("Line", line["start"] - start, min(line["end"], end) - start, tags + _body(line, text, look) + sub)
    for a, b, text, share, place in notes:
        text, fit = fitted(text, room, size * share)
        event(f"Note{place}", a, b, rf"{{\fad(250,250)\fs{fit * LINE:.0f}}}{_safe(text)}")
    return HEAD.format(w=w, h=h, styles="\n".join(styles)) + "\n".join(out) + "\n"


def put(folder, text):
    """Save an ASS file and its font next to each other: the ffmpeg filter for it (run ffmpeg in that folder)."""
    folder = Path(folder)
    (folder / "lyrics.ass").write_text(text, encoding="utf-8-sig")
    fonts = folder / "fonts"
    fonts.mkdir(exist_ok=True)
    if (FONTS / FONT_FILE).exists():
        shutil.copy2(FONTS / FONT_FILE, fonts)
    return "ass=lyrics.ass:fontsdir=fonts"


def sample(d, frame, style, at):
    """One picture of the style at second `at`, as raw grey pixels (for a quick look and for tests)."""
    doc = load(d)
    with tempfile.TemporaryDirectory() as tmp:
        ass = put(tmp, ass_text(doc, frame, style))
        return subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=0x303030:s={frame[0]}x{frame[1]}:r=10:d={at + .2}",
                               "-vf", f"{ass},select='gte(t,{at})'", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                              capture_output=True, check=True, cwd=tmp).stdout


def look(d, style, at, vertical=False):
    """A JPEG of these letters at second `at`, on the finished film or a picture of the project."""
    import outputs
    d, doc = Path(d).resolve(), load(d)
    frame = (540, 960) if vertical else (960, 540)
    try:
        source = ["-ss", f"{at:.3f}", "-i", str(outputs.film_of(d))]
    except reviews.Blocked:
        found = sorted(p for p in (d / "design/locations").glob("*") if p.suffix.lower() in outputs.PICTURES)
        source = ["-i", str(found[0])] if found else ["-f", "lavfi", "-i", "color=0x303030:s=960x540"]
    with tempfile.TemporaryDirectory() as tmp:
        words = put(tmp, ass_text(doc, frame, style))
        w, h = frame
        made = subprocess.run(["ffmpeg", "-v", "error", "-y", *source, "-frames:v", "1", "-vf",
                               f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setpts={at:.3f}/TB,{words}", "-q:v", "4", "look.jpg"], capture_output=True, cwd=tmp)
        path = Path(tmp) / "look.jpg"
        if made.returncode or not path.exists():
            raise reviews.Blocked("ทำภาพตัวอย่างไม่สำเร็จ ลองอีกครั้ง")
        return path.read_bytes()


def export(d):
    """Write the three files to final/lyrics."""
    import clips
    import statusio
    d = Path(d)
    doc = load(d)
    if not doc["lines"]:
        raise reviews.Blocked("ยังไม่มีเนื้อเพลงให้ส่งออก")
    folder = d / "final" / "lyrics"
    folder.mkdir(parents=True, exist_ok=True)
    title = str(statusio.read(d / "job.json", {}).get("title") or "") if (d / "job.json").exists() else ""
    files = {"srt": (srt_text(doc["lines"]), "utf-8"), "lrc": (lrc_text(doc["lines"], title), "utf-8"),
             "ass": (ass_text(doc, clips.frame_size(d), doc["style"]), "utf-8-sig")}
    for kind, (text, encoding) in files.items():
        (folder / f"lyrics.{kind}").write_text(text, encoding=encoding)
    return {kind: folder / f"lyrics.{kind}" for kind in files}


if __name__ == "__main__":
    if sys.argv[1:2] != ["export"]:
        sys.exit(__doc__)
    try:
        entitlement.require("assemble")
        for name in export(sys.argv[2] if len(sys.argv) > 2 else ".").values():
            print(name)
    except (reviews.Blocked, entitlement.Denied) as e:
        sys.exit(entitlement.cli_text(e))
