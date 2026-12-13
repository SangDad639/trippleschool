"""Story pass: big, ordered film strips so the plot can be followed shot by shot, with the sung lyric line.

  py story_strips.py <breakdown_dir> [--lyrics lyrics.json] [--per 8]

Needs <breakdown_dir>/shots.json + frames/ from breakdown.py. lyrics.json (optional) is a list of
{"start","end","text"} (e.g. from Whisper) — each shot gets the line being sung while it is on screen.
Writes <breakdown_dir>/story/strip_NN.jpg: 8 shots per image, one row per shot = first / middle / last frame
(large), with shot number, time, duration and lyric. Read them IN ORDER to follow who does what to whom.
"""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

THUMB_W, THUMB_H = 420, 236
LABEL_H = 30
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
    return " / ".join(dict.fromkeys(lines))[:140]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir"); ap.add_argument("--lyrics"); ap.add_argument("--per", type=int, default=8)
    a = ap.parse_args()
    d = Path(a.dir)
    shots = json.loads((d / "shots.json").read_text(encoding="utf-8"))
    lyrics = json.loads(Path(a.lyrics).read_text(encoding="utf-8")) if a.lyrics else []
    out = d / "story"
    out.mkdir(exist_ok=True)
    f_lab, f_txt = font(18), font(16)
    for i in range(0, len(shots), a.per):
        group = shots[i:i + a.per]
        page = Image.new("RGB", (3 * THUMB_W, len(group) * (THUMB_H + LABEL_H)), (14, 14, 14))
        dr = ImageDraw.Draw(page)
        for r, s in enumerate(group):
            y = r * (THUMB_H + LABEL_H)
            for c, rel in enumerate(s["frames"]):
                p = d / rel
                if p.exists():
                    page.paste(Image.open(p).convert("RGB").resize((THUMB_W, THUMB_H)), (c * THUMB_W, y + LABEL_H))
            lyr = lyric_at(lyrics, s["start"], s["end"])
            dr.text((8, y + 5), f"#{s['n']}  {int(s['start'] // 60)}:{s['start'] % 60:04.1f}  ({s['dur']:.1f}s)  {s.get('motion', {}).get('move', '')}",
                    fill=(255, 180, 80), font=f_lab)
            if lyr:
                dr.text((560, y + 6), "LYRIC: " + lyr, fill=(200, 220, 255), font=f_txt)
        page.save(out / f"strip_{i // a.per + 1:02d}.jpg", quality=82)
    print(f"{(len(shots) + a.per - 1) // a.per} story strips in {out}")


if __name__ == "__main__":
    main()
