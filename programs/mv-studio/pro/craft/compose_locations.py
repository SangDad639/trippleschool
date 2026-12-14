"""Compose a 3x2 location sheet from separate real photos."""
from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H = 3600, 2400
BG, INK, SUB = (232, 231, 227), (35, 35, 35), (90, 90, 90)
DIR = "design/img/locations/"
LOCS = [
    ("loc1_peak_palace", "云巅霜宫", "PEAK PALACE EXTERIOR", "lightning strobe + cold moonlight"),
    ("loc2_rain_library", "听雨藏书阁", "RAIN PAVILION LIBRARY", "cold window key, candle practical"),
    ("loc3_courtyard_stage", "霜庭", "FROST COURTYARD STAGE", "hard backlight through rain"),
    ("loc4_lantern_hall", "千灯殿", "HALL OF A THOUSAND LANTERNS", "lantern practicals + moon shafts"),
    ("loc5_ice_corridor", "冰廊", "ICE CORRIDOR", "flickering torch rim light"),
    ("loc6_thunder_rooftop", "雷顶", "THUNDER ROOFTOP", "lightning key, wet tile reflections"),
]

# Windows font name -> same font on Windows, else the closest macOS font (Thai / serif / Chinese)
FONT_FILES = {
    "LeelawUI.ttf": ["C:/Windows/Fonts/LeelawUI.ttf", "/System/Library/Fonts/Supplemental/Thonburi.ttc",
                     "/System/Library/Fonts/Thonburi.ttc"],
    "georgia.ttf": ["C:/Windows/Fonts/georgia.ttf", "/System/Library/Fonts/Supplemental/Georgia.ttf"],
    "msyh.ttc": ["C:/Windows/Fonts/msyh.ttc", "/System/Library/Fonts/PingFang.ttc",
                 "/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/STHeiti Medium.ttc"],
}


def f(name, size):
    for path in FONT_FILES.get(name, ["C:/Windows/Fonts/" + name]):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size)

page = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(page)
d.text((80, 55), "L O C A T I O N     S H E E T", font=f("georgia.ttf", 64), fill=INK)
d.text((1700, 70), "霜焰 · SHUANG YAN — ICE SECT MOUNTAIN PALACE", font=f("msyh.ttc", 46), fill=INK)
d.line((80, 165, W - 80, 165), fill=INK, width=2)
cw, ch, gap = 1120, 630, 60
for i, (file, zh, en, note) in enumerate(LOCS):
    col, row = i % 3, i // 3
    x, y = 80 + col * (cw + gap), 220 + row * (ch + 470)
    page.paste(ImageOps.fit(Image.open(DIR + file + ".jpeg").convert("RGB"), (cw, ch), Image.LANCZOS), (x, y))
    d.text((x, y + ch + 25), str(i + 1), font=f("georgia.ttf", 72), fill=INK)
    d.text((x + 70, y + ch + 30), zh, font=f("msyh.ttc", 56), fill=INK)
    d.text((x + 70, y + ch + 115), en, font=f("georgia.ttf", 40), fill=INK)
    d.line((x + 70, y + ch + 175, x + cw, y + ch + 175), fill=SUB, width=1)
    d.text((x + 70, y + ch + 190), note, font=f("georgiai.ttf", 38), fill=SUB)
page.save(DIR + "location_sheet.jpg", quality=92)
print("saved", DIR + "location_sheet.jpg")
