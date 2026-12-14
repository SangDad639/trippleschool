"""Label reference sheets with code (never let the AI draw text).

  py pro/tools/sheet.py grid <grid.jpg> <out.jpg> --title "<location name>"
      A ONE-shot 2x2 location image (top-left front, top-right right, bottom-left back, bottom-right left)
      -> same image with direction labels on each quarter + title bar.
  py pro/tools/sheet.py states <out.jpg> <img1> <img2> [...] --labels "ก่อน|หลัง" --title "<prop name>"
      Prop that changes: the states side by side with arrows, in order.
"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = ["C:/Windows/Fonts/LeelawUI.ttf", "C:/Windows/Fonts/tahoma.ttf", "/System/Library/Fonts/Supplemental/Thonburi.ttc"]
VIEWS = ["หน้า · FRONT", "ขวา · RIGHT (หมุนขวา 90°)", "หลัง · BACK (หมุน 180°)", "ซ้าย · LEFT (หมุนซ้าย 90°)"]
TITLE_H = 56
ACCENT = (255, 160, 40)


def font(size):
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def tag(dr, xy, text, f):
    x, y = xy
    box = dr.textbbox((x, y), text, font=f)
    dr.rectangle((box[0] - 8, box[1] - 5, box[2] + 8, box[3] + 5), fill=(0, 0, 0))
    dr.text((x, y), text, fill=ACCENT, font=f)


def titled(img, title):
    th = max(TITLE_H, img.width // 34)
    page = Image.new("RGB", (img.width, img.height + th), (14, 14, 14))
    page.paste(img, (0, th))
    ImageDraw.Draw(page).text((16, th // 6), title, fill=(255, 255, 255), font=font(th * 3 // 5))
    return page


def arrow(dr, x, y, length, size):
    dr.line((x, y, x + length - size, y), fill=ACCENT, width=max(4, size // 3))
    dr.polygon([(x + length - size, y - size), (x + length, y), (x + length - size, y + size)], fill=ACCENT)


def grid(a):
    img = Image.open(a.src).convert("RGB")
    dr = ImageDraw.Draw(img)
    w, h = img.width // 2, img.height // 2
    f = font(max(18, img.width // 60))
    for i, label in enumerate(VIEWS):
        tag(dr, ((i % 2) * w + 14, (i // 2) * h + 12), label, f)
    dr.line((w, 0, w, img.height), fill=(0, 0, 0), width=4)
    dr.line((0, h, img.width, h), fill=(0, 0, 0), width=4)
    titled(img, a.title).save(a.out, quality=92)
    print(f"grid -> {a.out}")


def states(a):
    ims = [Image.open(p).convert("RGB") for p in a.imgs]
    hgt = min(i.height for i in ims)
    ims = [i.resize((round(i.width * hgt / i.height), hgt)) for i in ims]
    gap = max(70, hgt // 8)
    page = Image.new("RGB", (sum(i.width for i in ims) + gap * (len(ims) - 1), hgt), (14, 14, 14))
    dr = ImageDraw.Draw(page)
    labels = a.labels.split("|") if a.labels else []
    f = font(max(20, hgt // 22))
    x = 0
    for n, im in enumerate(ims):
        page.paste(im, (x, 0))
        if n < len(labels):
            tag(dr, (x + 14, 12), labels[n], f)
        x += im.width
        if n < len(ims) - 1:
            arrow(dr, x + 10, hgt // 2, gap - 20, max(16, gap // 5))
            x += gap
    titled(page, a.title).save(a.out, quality=92)
    print(f"states -> {a.out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("grid"); g.add_argument("src"); g.add_argument("out"); g.add_argument("--title", default="")
    s = sub.add_parser("states"); s.add_argument("out"); s.add_argument("imgs", nargs="+")
    s.add_argument("--labels", default=""); s.add_argument("--title", default="")
    a = ap.parse_args()
    {"grid": grid, "states": states}[a.cmd](a)
