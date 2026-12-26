r"""Draw the program's icon: a clip that repeats by itself, in the program's own orange. Development only.

    .venv\Scripts\python.exe tools\make_icon.py

Writes assets/icon.ico (shortcuts, the installer, Windows' list of programs) and tools/installer/wizard.png
(the installer's corner picture). It is our own drawing: no Shopee, Facebook or YouTube mark is in it.
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

APP = Path(__file__).resolve().parent.parent
ORANGE, DARK = "#ff9a1f", "#191714"     # style.css .logo
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SCALE = 8                               # drawn larger, then reduced: smooth edges


def _point(centre, radius, degrees):
    return centre + radius * math.cos(math.radians(degrees)), centre + radius * math.sin(math.radians(degrees))


def draw(size):
    """One picture. Small ones leave the ring out: at 16 to 24 pixels only the triangle can be read."""
    full, small = size * SCALE, size < 32
    image = Image.new("RGBA", (full, full), (0, 0, 0, 0))
    pen, c = ImageDraw.Draw(image), full / 2
    pen.rounded_rectangle((0, 0, full - 1, full - 1), radius=full * .22, fill=ORANGE)
    if not small:
        ring, width = full * .335, full * .075
        pen.arc((c - ring, c - ring, c + ring, c + ring), -30, 270, fill=DARK, width=round(width))
        middle = ring - width / 2
        x, y = _point(c, middle, 270)
        pen.polygon([(x + full * .15, y), (x - full * .01, y - full * .105), (x - full * .01, y + full * .105)], fill=DARK)
    reach = full * (.30 if small else .165)
    shift = reach * .16                 # the triangle's weight sits left of its middle
    pen.polygon([(c + shift + reach * math.cos(a), c + reach * math.sin(a))
                 for a in (0, 2 * math.pi / 3, 4 * math.pi / 3)], fill=DARK)
    return image.resize((size, size), Image.LANCZOS)


def main():
    pictures = [draw(size) for size in SIZES]
    pictures[-1].save(APP / "assets" / "icon.ico", sizes=[(s, s) for s in SIZES], append_images=pictures[:-1])
    draw(256).save(APP / "tools" / "installer" / "wizard.png")


if __name__ == "__main__":
    main()
