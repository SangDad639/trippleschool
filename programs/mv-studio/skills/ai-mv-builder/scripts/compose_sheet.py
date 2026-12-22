"""Compose a character turnaround sheet from separate real photos (no AI redraw).

  py compose_sheet.py <out.jpg> <front> [<side> [<back> [<closeup>]]]
        [--zh "<CJK name>"] [--th "<Thai name>"] [--role "<role>"] [--roman "R O M A N"]
  py compose_sheet.py <out.jpg> <one_shot_sheet.jpg> --split 4 [names…]
        ONE generated image holding 4 side-by-side panels (front, side, back, close-up) -> cut into the 4
        panels and laid out like the separate photos (cheapest: one image per character).

Any number of the 4 photos (1–4) — missing ones are simply left out. Photos keep their own aspect
(letterboxed into their column, never cropped or stretched), so portrait and landscape shots both work.
"""
import argparse
import sys

from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H = 3600, 2400
BG = (226, 226, 224)
INK = (40, 40, 40)
FONT_DIRS = ["C:/Windows/Fonts/", "/System/Library/Fonts/Supplemental/", "/System/Library/Fonts/", ""]
SERIF = ["georgia.ttf", "Georgia.ttf", "times.ttf"]
CJK = ["msyh.ttc", "simsun.ttc", "PingFang.ttc", "Hiragino Sans GB.ttc", "STHeiti Medium.ttc", "LeelawUI.ttf", "Thonburi.ttc"]
THAI = ["LeelawUI.ttf", "tahoma.ttf", "Thonburi.ttc"]
MARGIN, GAP, TOP = 80, 40, 520
COL_H = 1750
LABELS = ["FRONT", "SIDE", "BACK"]


def font(names, size):
    for d in FONT_DIRS:
        for n in names:
            try:
                return ImageFont.truetype(d + n, size)
            except OSError:
                continue
    return ImageFont.load_default()


def load(path):
    im = path if isinstance(path, Image.Image) else ImageOps.exif_transpose(Image.open(path))
    if im.mode in ("RGBA", "LA", "P"):
        base = Image.new("RGB", im.size, BG)
        base.paste(im.convert("RGBA"), mask=im.convert("RGBA"))
        return base
    return im.convert("RGB")


def place(page, im, x, y, w, h):
    """Fit inside w x h keeping aspect, centred horizontally, bottom-aligned (feet on the same line)."""
    im = ImageOps.contain(im, (w, h), Image.LANCZOS)
    page.paste(im, (x + (w - im.width) // 2, y + h - im.height))
    return im


def centred(d, text, x, w, y, f):
    d.text((x + (w - d.textlength(text, font=f)) / 2, y), text, font=f, fill=INK)


def split_panels(path, n):
    """Cut a one-shot sheet into n equal side-by-side panels, trimming the thin gutters between them."""
    im = load(path)
    w = im.width / n
    trim = round(w * 0.012)
    return [im.crop((round(i * w) + trim, 0, round((i + 1) * w) - trim, im.height)) for i in range(n)]


def compose(out, photos, zh="", th="", role="", roman=""):
    page = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(page)
    d.text((MARGIN, 60), "C H A R A C T E R     T U R N A R O U N D", font=font(SERIF, 46), fill=INK)
    if zh:
        d.text((MARGIN, 150), zh, font=font(CJK, 120), fill=INK)
    if th:
        d.text((MARGIN, 300), th, font=font(THAI, 64), fill=INK)
    d.line((MARGIN, 400, 420, 400), fill=INK, width=3)
    if role:
        d.text((MARGIN, 420), role, font=font(THAI, 44), fill=INK)
    body, cu = photos[:3], photos[3] if len(photos) > 3 else None
    cols = len(body) + (1 if cu else 0)
    col_w = (W - 2 * MARGIN - GAP * (cols - 1)) // cols
    f_lab = font(SERIF, 40)
    for i, path in enumerate(body):
        x = MARGIN + i * (col_w + GAP)
        place(page, load(path), x, TOP, col_w, COL_H)
        centred(d, LABELS[i], x, col_w, TOP + COL_H + 25, f_lab)
    if cu:
        x = MARGIN + len(body) * (col_w + GAP)
        im = place(page, load(cu), x, TOP, col_w, COL_H)
        ix, iy = x + (col_w - im.width) // 2, TOP + COL_H - im.height
        d.rectangle((ix, iy, ix + im.width, iy + im.height), outline=(255, 255, 255), width=8)
        if roman:
            centred(d, roman, x, col_w, TOP + COL_H + 20, font(SERIF, 52))
    page.save(out, quality=92)
    print("saved", out)


def main():
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out"); ap.add_argument("photos", nargs="+", help="front [side] [back] [closeup]")
    ap.add_argument("--zh", default=""); ap.add_argument("--th", default="")
    ap.add_argument("--role", default=""); ap.add_argument("--roman", default="")
    ap.add_argument("--split", type=int, default=0, help="the single photo is a one-shot sheet with N panels")
    a = ap.parse_args()
    if a.split:
        if len(a.photos) != 1 or not 1 <= a.split <= 4:
            ap.error("--split N needs exactly one sheet image and 1 <= N <= 4")
        a.photos = split_panels(a.photos[0], a.split)
    if len(a.photos) > 4:
        ap.error("at most 4 photos: front side back closeup")
    compose(a.out, a.photos, a.zh, a.th, a.role, a.roman)


if __name__ == "__main__":
    main()
