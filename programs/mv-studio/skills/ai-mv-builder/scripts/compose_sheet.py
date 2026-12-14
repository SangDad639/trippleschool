"""Compose a character turnaround sheet from separate real photos (no AI redraw)."""
import sys
from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H = 3600, 2400
BG = (226, 226, 224)
INK = (40, 40, 40)

# Windows font name -> same font on Windows, else the closest macOS font (Thai / serif / Chinese)
FONT_FILES = {
    "LeelawUI.ttf": ["C:/Windows/Fonts/LeelawUI.ttf", "/System/Library/Fonts/Supplemental/Thonburi.ttc",
                     "/System/Library/Fonts/Thonburi.ttc"],
    "georgia.ttf": ["C:/Windows/Fonts/georgia.ttf", "/System/Library/Fonts/Supplemental/Georgia.ttf"],
    "msyh.ttc": ["C:/Windows/Fonts/msyh.ttc", "/System/Library/Fonts/PingFang.ttc",
                 "/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/STHeiti Medium.ttc"],
}


def font(name, size):
    for path in FONT_FILES.get(name, ["C:/Windows/Fonts/" + name]):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size)

def fit(img, w, h):
    return ImageOps.fit(img, (w, h), Image.LANCZOS, centering=(0.5, 0.45))

def compose(out, zh, th, role, roman, front, side, back, cu):
    page = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(page)
    d.text((80, 60), "C H A R A C T E R     T U R N A R O U N D", font=font("georgia.ttf", 46), fill=INK)
    d.text((80, 150), zh, font=font("msyh.ttc", 120), fill=INK)
    d.text((80, 300), th, font=font("LeelawUI.ttf", 64), fill=INK)
    d.line((80, 400, 420, 400), fill=INK, width=3)
    d.text((80, 420), role, font=font("LeelawUI.ttf", 44), fill=INK)
    col_w, col_h, top = 760, 1750, 520
    for i, (path, label) in enumerate([(front, "FRONT"), (side, "SIDE"), (back, "BACK")]):
        x = 80 + i * (col_w + 40)
        page.paste(fit(Image.open(path).convert("RGB"), col_w, col_h), (x, top))
        f = font("georgia.ttf", 40)
        tw = d.textlength(label, font=f)
        d.text((x + (col_w - tw) / 2, top + col_h + 25), label, font=f, fill=INK)
    cx, cw = 80 + 3 * (col_w + 40) + 20, W - (80 + 3 * (col_w + 40) + 20) - 80
    page.paste(fit(Image.open(cu).convert("RGB"), cw, 1750), (cx, top))
    d.rectangle((cx, top, cx + cw, top + 1750), outline=(255, 255, 255), width=8)
    f = font("georgia.ttf", 52)
    tw = d.textlength(roman, font=f)
    d.text((cx + (cw - tw) / 2, top + 1750 + 20), roman, font=f, fill=INK)
    page.save(out, quality=92)
    print("saved", out)

if __name__ == "__main__":
    compose(*sys.argv[1:])
