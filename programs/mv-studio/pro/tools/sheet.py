"""Label reference sheets with code (never let the AI draw text), in the MV Studio look (Kanit, dark + orange).

  py tools/sheet.py grid <grid.jpg> <out.jpg> --title "<location name>"
      A ONE-shot 2x2 location image (top-left front, top-right right, bottom-left back, bottom-right left)
      -> same image with direction labels on each quarter + title bar.
  py tools/sheet.py states <out.jpg> <img1> <img2> [...] --labels "ก่อน|หลัง" --title "<prop name>"
      Prop that changes: the states side by side with arrows, in order.
"""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps, ImageStat

FONT_DIR = Path(__file__).resolve().parent / "fonts"
FALLBACK = ["C:/Windows/Fonts/LeelawUI.ttf", "C:/Windows/Fonts/tahoma.ttf",
            "/System/Library/Fonts/Supplemental/Thonburi.ttc", "/System/Library/Fonts/Thonburi.ttc"]
# (Thai word, English word, how to turn the camera)
VIEWS = [("หน้า", "FRONT", ""), ("ขวา", "RIGHT", "หมุนขวา 90°"), ("หลัง", "BACK", "หมุน 180°"), ("ซ้าย", "LEFT", "หมุนซ้าย 90°")]
ACCENT = (255, 160, 40)
INK = (245, 245, 245)
MUTED = (170, 170, 170)
PANEL = (14, 14, 14)
PILL = (12, 12, 12, 190)   # dark glass behind labels
GUTTER = 6
MIN_FONT = 10


def load_image(path):
    """Open upright (EXIF orientation) and flatten any transparency onto the dark panel -> RGBA, opaque."""
    im = ImageOps.exif_transpose(Image.open(path))
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        base = Image.new("RGBA", im.size, PANEL + (255,))
        base.alpha_composite(im.convert("RGBA"))
        return base
    return im.convert("RGB").convert("RGBA")


def font(size, weight="Medium"):
    size = max(MIN_FONT, round(size))
    for f in [FONT_DIR / f"Kanit-{weight}.ttf", *FALLBACK]:
        try:
            return ImageFont.truetype(str(f), size)
        except OSError:
            continue
    return ImageFont.load_default()


def pill(img, xy, main, sub="", note="", scale=1.0, box=None):
    """Rounded dark label: orange main word, small grey English + note under it.
    box = (x0, y0, x1, y1) the pill must stay inside (its quarter); text shrinks to fit, then the pill is clamped."""
    x, y = xy
    box = box or (0, 0, img.width, img.height)
    line2 = "  ·  ".join(t for t in (sub, note) if t)
    probe = ImageDraw.Draw(img)
    s = scale
    while True:
        f_main, f_sub = font(30 * s, "SemiBold"), font(16 * s, "Medium")
        mw, mh = probe.textbbox((0, 0), main, font=f_main)[2:]
        sw, sh = probe.textbbox((0, 0), line2, font=f_sub)[2:] if line2 else (0, 0)
        pad = max(4, round(12 * s))
        w, h = max(mw, sw) + 2 * pad, mh + (sh + round(4 * s) if line2 else 0) + 2 * pad
        if (w <= box[2] - box[0] and h <= box[3] - box[1]) or 16 * s <= MIN_FONT:
            break
        s *= 0.9
    x = max(box[0], min(x, box[2] - w))
    y = max(box[1], min(y, box[3] - h))
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle((x, y, x + w, y + h), radius=max(3, round(12 * s)), fill=PILL)
    d.rounded_rectangle((x, y + pad, x + max(2, round(4 * s)), y + h - pad), radius=2, fill=ACCENT)  # accent tick
    d.text((x + pad, y + pad - round(4 * s)), main, font=f_main, fill=ACCENT)
    if line2:
        d.text((x + pad, y + pad + mh), line2, font=f_sub, fill=MUTED)
    img.alpha_composite(layer)


def fit_font(d, text, size, weight, max_w):
    """Largest font <= size whose text fits max_w; if even MIN_FONT is too wide, shorten the text with …"""
    size = round(size)
    while size > MIN_FONT and d.textlength(text, font=font(size, weight)) > max_w:
        size = max(MIN_FONT, round(size * 0.92))
    f = font(size, weight)
    if d.textlength(text, font=f) > max_w:
        while text and d.textlength(text + "…", font=f) > max_w:
            text = text[:-1]
        text = text + "…" if text else ""
    return f, text


def titled(img, title, kind):
    th = max(64, min(img.width, img.height) // 15)
    page = Image.new("RGBA", (img.width, img.height + th), PANEL)
    page.paste(img, (0, th))
    d = ImageDraw.Draw(page)
    d.rectangle((0, 0, round(th * 0.09), th), fill=ACCENT)
    tx, gap, margin = round(th * 0.35), round(th * 0.3), round(th * 0.2)
    avail = img.width - tx - margin
    f_k, kind = fit_font(d, kind, th * 0.22, "Light", avail * 0.4)
    kw = d.textlength(kind, font=f_k) if kind else 0
    f_t, title = fit_font(d, title, th * 0.46, "SemiBold", avail - (kw + gap if kind else 0))
    d.text((tx, round(th * 0.16)), title, font=f_t, fill=INK)
    tw = d.textbbox((tx, 0), title, font=f_t)[2] if title else tx
    if kind:
        d.text((tw + gap, round(th * 0.38)), kind, font=f_k, fill=MUTED)
    return page.convert("RGB")


def arrow(dr, x, y, length, size):
    dr.line((x, y, x + length - size, y), fill=ACCENT, width=max(4, size // 3))
    dr.polygon([(x + length - size, y - size), (x + length, y), (x + length - size, y + size)], fill=ACCENT)


def grid(a):
    img = load_image(a.src)
    w, h = img.width // 2, img.height // 2
    scale = min(img.width, img.height) / 1080   # vertical grids get the same label size as landscape ones
    dr = ImageDraw.Draw(img)
    dr.rectangle((w - GUTTER // 2, 0, w + GUTTER // 2, img.height), fill=PANEL)
    dr.rectangle((0, h - GUTTER // 2, img.width, h + GUTTER // 2), fill=PANEL)
    m = round(18 * scale)
    for i, (th, en, note) in enumerate(VIEWS):
        qx, qy = (i % 2) * w, (i // 2) * h
        pill(img, (qx + m, qy + m), th, en, note, scale, box=(qx + m // 2, qy + m // 2, qx + w - m // 2, qy + h - m // 2))
    titled(img, a.title, "ฉาก · 4 มุมจากจุดเดียวกัน").save(a.out, quality=92)
    print(f"grid -> {a.out}")


def states(a):
    ims = [load_image(p) for p in a.imgs]
    hgt = min(i.height for i in ims)
    ims = [i.resize((round(i.width * hgt / i.height), hgt)) for i in ims]
    gap = max(70, hgt // 8)
    page = Image.new("RGBA", (sum(i.width for i in ims) + gap * (len(ims) - 1), hgt), PANEL)
    labels = a.labels.split("|") if a.labels else []
    scale = hgt / 1080
    x = 0
    for n, im in enumerate(ims):
        page.paste(im, (x, 0))
        if n < len(labels):
            m = round(18 * scale)
            pill(page, (x + m, m), labels[n], f"STATE {n + 1}", "", scale, box=(x, 0, x + im.width, hgt))
        x += im.width
        if n < len(ims) - 1:
            arrow(ImageDraw.Draw(page), x + 10, hgt // 2, gap - 20, max(16, gap // 5))
            x += gap
    titled(page, a.title, "พร็อพ · เปลี่ยนสภาพตามลำดับ").save(a.out, quality=92)
    print(f"states -> {a.out}")


def sides(a):
    """Each row is the same physical object in one state, viewed from opposite sides."""
    names = a.labels.split("|")
    if not a.anchor.strip():
        raise SystemExit("ระบุตำแหน่งลายหรือจุดสังเกตของแต่ละด้าน")
    if len(a.imgs) != 2 * len(names) or not all(n.strip() for n in names):
        raise SystemExit("ต้องมีภาพสองด้านต่อหนึ่งสภาพ เรียงเป็นคู่ตาม --labels")
    axis = ("LEFT", "RIGHT") if a.axis == "lr" else ("FRONT", "BACK")
    canvas = Image.new("RGB", (1926, 610 * len(names)), PANEL)
    for i, name in enumerate(names):
        pair = [load_image(p).convert("RGB") for p in a.imgs[2*i:2*i+2]]
        first, second = [im.resize((96, 64)) for im in pair]
        if any(max(ImageStat.Stat(ImageChops.difference(view, second)).mean) < 1
               for view in (first, ImageOps.mirror(first))):
            raise SystemExit("ใช้ภาพคนละด้านจริง ห้ามใช้ภาพเดิมหรือกลับซ้ายขวา")
        for j, im in enumerate(pair):
            tile = ImageOps.contain(im, (960, 540), Image.Resampling.LANCZOS)
            canvas.paste(tile, (966*j+(960-tile.width)//2, 610*i+60+(540-tile.height)//2))
            draw = ImageDraw.Draw(canvas)
            label = f"{i+1}   {axis[j]}   ·   {name}"
            face, label = fit_font(draw, label, 32, "SemiBold", 910)
            draw.text((966*j+20, 610*i+4), label, font=face, fill=ACCENT)
    path = Path(a.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    titled(canvas, a.title, "พร็อพสองด้าน").save(path, quality=94)
    meta = dict(axis=axis, states=names, anchor=a.anchor.strip(),
                sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    path.with_suffix(".sides.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    import sys
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("grid"); g.add_argument("src"); g.add_argument("out"); g.add_argument("--title", default="")
    s = sub.add_parser("states"); s.add_argument("out"); s.add_argument("imgs", nargs="+")
    s.add_argument("--labels", default=""); s.add_argument("--title", default="")
    p = sub.add_parser("sides", help="Two real views per state, in pairs")
    p.add_argument("out")
    p.add_argument("imgs", nargs="+")
    p.add_argument("--axis", choices=("lr", "fb"), required=True)
    p.add_argument("--anchor", required=True, help="Physical side of each asymmetric feature")
    p.add_argument("--title", required=True)
    p.add_argument("--labels", default="ปกติ")
    a = ap.parse_args()
    {"grid": grid, "states": states, "sides": sides}[a.cmd](a)
