"""Story pass: big, ordered film strips so the plot can be followed shot by shot, with the sung lyric line.

  py story_strips.py <breakdown_dir> [--lyrics lyrics.json] [--per 8]

Needs <breakdown_dir>/shots.json + frames/ from breakdown.py. lyrics.json (optional) is a list of
{"start","end","text"} (e.g. from Whisper) — each shot gets the line being sung while it is on screen.
Writes <breakdown_dir>/story/strip_NN.jpg: 8 shots per image, one row per shot = first / middle / last frame
(large, in the video's own aspect — portrait videos get portrait cells), with shot number, time, duration and
the lyric wrapped under it. Read them IN ORDER to follow who does what to whom.
"""
import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

THUMB_LONG = 420      # long side of each frame cell
PAD = 8
LYRIC_LINES = 2       # lyric is wrapped to at most this many lines, then shortened with "…"
FONTS = ["C:/Windows/Fonts/LeelawUI.ttf", "C:/Windows/Fonts/tahoma.ttf", "/System/Library/Fonts/Supplemental/Thonburi.ttc"]


def font(size):
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def lyric_at(lyrics, a, b):
    lines = [l["text"].strip() for l in lyrics if l["start"] < b and l["end"] > a]
    return " / ".join(dict.fromkeys(lines))


def wrap(dr, text, fnt, width, max_lines):
    """Greedy wrap by pixel width: by words, and character by character inside a word too long for a line
    (Thai has no spaces). The last kept line ends with … when text is cut."""
    fits = lambda t: dr.textlength(t, font=fnt) <= width
    lines, cur = [], ""
    for word in text.split(" "):
        piece = (" " if cur else "") + word
        if fits(cur + piece):
            cur += piece
        elif fits(word):
            lines.append(cur); cur = word
        else:
            for ch in piece:
                if cur and not fits(cur + ch):
                    lines.append(cur); cur = ch.strip()
                else:
                    cur += ch
    if cur:
        lines.append(cur)
    lines = [l for l in lines if l]
    if len(lines) > max_lines:
        last = lines[max_lines - 1]
        while last and not fits(last + "…"):
            last = last[:-1]
        lines = lines[:max_lines - 1] + [last.rstrip() + "…"]
    return lines


def frame_aspect(d, shots):
    for s in shots:
        for rel in s.get("frames", []):
            p = d / rel
            if p.exists():
                with Image.open(p) as im:
                    return im.width / im.height
    return 16 / 9


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir"); ap.add_argument("--lyrics"); ap.add_argument("--per", type=int, default=8)
    a = ap.parse_args()
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8", errors="replace")
    d = Path(a.dir)
    shots = json.loads((d / "shots.json").read_text(encoding="utf-8"))
    lyrics = json.loads(Path(a.lyrics).read_text(encoding="utf-8")) if a.lyrics else []
    out = d / "story"
    out.mkdir(exist_ok=True)
    ar = frame_aspect(d, shots)
    tw, th = (THUMB_LONG, round(THUMB_LONG / ar)) if ar >= 1 else (round(THUMB_LONG * ar), THUMB_LONG)
    page_w = 3 * tw
    f_lab, f_txt = font(18), font(16)
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    line_h = 22
    missing = 0
    for i in range(0, len(shots), a.per):
        group = shots[i:i + a.per]
        rows = []
        for s in group:
            lyr = lyric_at(lyrics, s["start"], s["end"])
            rows.append(wrap(probe, "LYRIC: " + lyr, f_txt, page_w - 2 * PAD, LYRIC_LINES) if lyr else [])
        heights = [line_h + 6 + len(r) * line_h + 4 + th for r in rows]
        page = Image.new("RGB", (page_w, sum(heights)), (14, 14, 14))
        dr = ImageDraw.Draw(page)
        y = 0
        for s, lyr_lines, h in zip(group, rows, heights):
            dr.text((PAD, y + 5), f"#{s['n']}  {int(s['start'] // 60)}:{s['start'] % 60:04.1f}  ({s['dur']:.1f}s)  "
                    f"{s.get('motion', {}).get('move', '')}", fill=(255, 180, 80), font=f_lab)
            for k, ln in enumerate(lyr_lines):
                dr.text((PAD, y + line_h + 6 + k * line_h), ln, fill=(200, 220, 255), font=f_txt)
            top = y + h - th
            for c, rel in enumerate(s.get("frames", [])):
                p = d / rel
                if not p.exists():
                    missing += 1
                    continue
                im = ImageOps.contain(Image.open(p).convert("RGB"), (tw, th))
                page.paste(im, (c * tw + (tw - im.width) // 2, top + (th - im.height) // 2))
            y += h
        page.save(out / f"strip_{i // a.per + 1:02d}.jpg", quality=82)
    if missing:
        print(f"WARNING {missing} frame file(s) missing — those cells are blank", file=sys.stderr)
    print(f"{(len(shots) + a.per - 1) // a.per} story strips in {out}")


if __name__ == "__main__":
    main()
