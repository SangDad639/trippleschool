"""Compose a location sheet (3 per row) from separate real photos.

  py compose_locations.py <out.jpg> <photo1> [<photo2> …] [--names "A|B|…"] [--subs "x|y|…"]
        [--notes "light 1|light 2|…"] [--title "L O C A T I O N   S H E E T"] [--subtitle "<world / project>"]

Cells take the aspect of the first photo (16:9, 9:16, 1:1 …); every photo is letterboxed into its cell
(never cropped or stretched). --names (big, any script), --subs (English line), --notes (italic light note)
are matched to the photos in order; missing entries are left blank.
"""
import argparse
import sys

from PIL import Image, ImageDraw, ImageFont, ImageOps

W = 3600
COLS = 3
MARGIN, GAP, HEADER = 80, 60, 220
CAPTION_H = 300
CELL_MAX_H = 1200
BG, INK, SUB = (232, 231, 227), (35, 35, 35), (90, 90, 90)
FONT_DIRS = ["C:/Windows/Fonts/", "/System/Library/Fonts/Supplemental/", "/System/Library/Fonts/", ""]
SERIF, ITALIC = ["georgia.ttf", "Georgia.ttf", "times.ttf"], ["georgiai.ttf", "Georgia Italic.ttf", "timesi.ttf"]
NAME = ["LeelawUI.ttf", "msyh.ttc", "tahoma.ttf", "Thonburi.ttc", "PingFang.ttc"]


def font(names, size):
    for d in FONT_DIRS:
        for n in names:
            try:
                return ImageFont.truetype(d + n, size)
            except OSError:
                continue
    return ImageFont.load_default()


def load(path):
    im = ImageOps.exif_transpose(Image.open(path))
    if im.mode in ("RGBA", "LA", "P"):
        base = Image.new("RGB", im.size, BG)
        base.paste(im.convert("RGBA"), mask=im.convert("RGBA"))
        return base
    return im.convert("RGB")


def split(s, n):
    parts = s.split("|") if s else []
    return (parts + [""] * n)[:n]


def main():
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out"); ap.add_argument("photos", nargs="+")
    ap.add_argument("--names", default=""); ap.add_argument("--subs", default=""); ap.add_argument("--notes", default="")
    ap.add_argument("--title", default="L O C A T I O N     S H E E T"); ap.add_argument("--subtitle", default="")
    a = ap.parse_args()
    ims = [load(p) for p in a.photos]
    n = len(ims)
    names, subs, notes = split(a.names, n), split(a.subs, n), split(a.notes, n)
    cols = min(COLS, n)
    cw = (W - 2 * MARGIN - GAP * (cols - 1)) // cols
    ch = min(CELL_MAX_H, round(cw * ims[0].height / ims[0].width))
    if ch == CELL_MAX_H:  # very tall photos: narrow the cell instead of making a huge page
        cw = round(ch * ims[0].width / ims[0].height)
    rows = (n + cols - 1) // cols
    page = Image.new("RGB", (W, HEADER + rows * (ch + CAPTION_H) + MARGIN // 2), BG)
    d = ImageDraw.Draw(page)
    d.text((MARGIN, 55), a.title, font=font(SERIF, 64), fill=INK)
    if a.subtitle:
        d.text((W // 2 - 100, 70), a.subtitle, font=font(NAME, 46), fill=INK)
    d.line((MARGIN, 165, W - MARGIN, 165), fill=INK, width=2)
    col_w = (W - 2 * MARGIN - GAP * (cols - 1)) // cols
    for i, im in enumerate(ims):
        col, row = i % cols, i // cols
        x, y = MARGIN + col * (col_w + GAP) + (col_w - cw) // 2, HEADER + row * (ch + CAPTION_H)
        fitted = ImageOps.contain(im, (cw, ch), Image.LANCZOS)
        page.paste(fitted, (x + (cw - fitted.width) // 2, y + (ch - fitted.height) // 2))
        d.text((x, y + ch + 25), str(i + 1), font=font(SERIF, 72), fill=INK)
        if names[i]:
            d.text((x + 70, y + ch + 30), names[i], font=font(NAME, 56), fill=INK)
        if subs[i]:
            d.text((x + 70, y + ch + 115), subs[i], font=font(SERIF, 40), fill=INK)
        if notes[i]:
            d.line((x + 70, y + ch + 175, x + cw, y + ch + 175), fill=SUB, width=1)
            d.text((x + 70, y + ch + 190), notes[i], font=font(ITALIC, 38), fill=SUB)
    page.save(a.out, quality=92)
    print("saved", a.out)


if __name__ == "__main__":
    main()
