"""กราฟิกไทยเป็น PNG โปร่งใส 1080x1920 วาดด้วย Chrome (สระและวรรณยุกต์ถูกตำแหน่ง)

โซนปลอดภัย: พาดหัวอยู่บน y<430 · ป้ายวงกลมอยู่ริมซ้าย · แถบชวนอยู่ y 1500-1612 (เหนือปุ่ม/แคปชันของแอป)
ช่วงกลางภาพ (หน้าและฉลากสินค้า) ปล่อยว่างเสมอ
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
import html
import os
import re
from pathlib import Path

FONTS = Path(__file__).resolve().parent / "fonts"
WIDTH, HEIGHT = 1080, 1920
# กรอบกลางภาพที่กราฟิกห้ามเข้า (x0, y0, x1, y1) — หน้าและฉลากของภาพพรีเซนเตอร์ถือสินค้า
KEEP_CLEAR = (260, 440, 1040, 1470)
_SIZES = {"normal": dict(top=84, h1=118, h2=62, ribbon=44), "compact": dict(top=56, h1=90, h2=50, ribbon=38)}

_BRUSH = ("M18,52 C60,14 190,30 300,18 C470,2 640,24 800,10 C900,2 970,20 985,44 C1000,72 965,96 930,104 "
          "C960,118 900,142 820,134 C640,150 470,124 320,140 C190,152 70,146 40,122 C4,110 -4,76 18,52 Z")


_POSTER_BRUSH = ("M8 53l31-6-9-8 48-5-5-10 98-1 48-9 80 5 90-6 61 3L596 9l81 6 112-6 45 8 96-5 "
                 "27 14-18 5 53 11-20 10 25 11-16 13 12 10-41 10 20 13-54 9 11 14-134 3-58-3-122 12-101-3-98 8 "
                 "-54-7-77 8-100-5-42 8-51-10-51 5-19-9 13-6-49-8 24-12-44-8 11-10-24-4 28-19z")


def _font(name: str, weight: int, family="C10") -> str:
    data = base64.b64encode((FONTS / name).read_bytes()).decode()
    return (f"@font-face{{font-family:'{family}';font-weight:{weight};"
            f"src:url(data:font/ttf;base64,{data}) format('truetype')}}")


def _outlined(text: str, cls: str) -> str:
    safe = html.escape(text)
    return f'<div class="stack {cls}" data-fit><span class="rim">{safe}</span><span>{safe}</span></div>'


def build_html(graphics: dict) -> str:
    size = _SIZES.get(graphics.get("size"), _SIZES["normal"])
    get = lambda key: str(graphics.get(key) or "").strip()
    top = []
    poster = graphics.get("poster")
    if poster:
        top.append(f'<div class="head poster"><svg viewBox="0 0 1000 156" preserveAspectRatio="none">'
                   f'<path d="{_POSTER_BRUSH}"/></svg>'
                   f'<div data-g="headline">{_outlined(get("headline"), "h1")}</div>'
                   f'<div data-g="subline">{_outlined(get("subline"), "h2")}</div></div>')
    elif get("headline"):
        top.append('<div class="head" data-g="headline"><svg viewBox="0 0 1000 156" preserveAspectRatio="none">'
                   f'<path fill="#FFD21E" d="{_BRUSH}"/></svg>{_outlined(get("headline"), "h1")}</div>')
    if not poster and get("subline"):
        top.append(f'<div data-g="subline">{_outlined(get("subline"), "h2")}</div>')
    if get("ribbon"):
        top.append(f'<div data-g="ribbon"><div class="ribbon" data-fit>{html.escape(get("ribbon"))}</div></div>')
    badge = f'<div class="badge" data-g="badge"><b data-fit>{html.escape(get("badge"))}</b></div>' if get("badge") else ""
    cta = f'<div class="cta" data-g="cta"><b data-fit>{html.escape(get("cta"))}</b></div>' if get("cta") else ""
    css = (
        _font("Kanit-Black.ttf", 900) + _font("Kanit-SemiBold.ttf", 600) +
        "html,body{margin:0;padding:0;background:transparent}"
        f"body{{width:{WIDTH}px;height:{HEIGHT}px;overflow:hidden;position:relative;"
        "font-family:'C10','Leelawadee UI',sans-serif}"
        f".top{{position:absolute;top:{size['top']}px;left:60px;width:960px;display:flex;flex-direction:column;"
        "align-items:center;gap:6px}"
        ".head{position:relative;padding:0 46px}"
        ".head svg{position:absolute;left:0;top:8%;width:100%;height:84%;filter:drop-shadow(0 6px 8px rgba(0,0,0,.28))}"
        ".stack{display:grid;justify-items:center;position:relative;white-space:nowrap;line-height:1.42;font-weight:900}"
        ".stack>span{grid-area:1/1;position:relative}"     # ตัวอักษรต้องอยู่เหนือขอบขาว (.rim มี filter)
        ".rim{-webkit-text-stroke:16px #fff;color:#fff;filter:drop-shadow(0 5px 6px rgba(0,0,0,.35))}"
        f".h1{{font-size:{size['h1']}px;color:#17110C}}"
        f".h2{{font-size:{size['h2']}px;color:#E23A12}}"
        f".ribbon{{font-size:{size['ribbon']}px;font-weight:600;color:#fff;background:#E5457C;white-space:nowrap;"
        "padding:2px 44px 6px;line-height:1.45;box-shadow:0 6px 10px rgba(0,0,0,.25);"
        "clip-path:polygon(0 0,100% 0,95% 50%,100% 100%,0 100%,5% 50%)}"
        ".badge{position:absolute;left:36px;top:470px;width:200px;height:200px;border-radius:50%;background:#fff;"
        "border:10px solid #D7191F;box-sizing:border-box;display:flex;align-items:center;justify-content:center;"
        "box-shadow:0 8px 14px rgba(0,0,0,.3)}"
        ".badge b{font-size:52px;font-weight:900;color:#D7191F;white-space:nowrap;line-height:1.45}"
        ".cta{position:absolute;left:90px;top:1500px;width:820px;height:112px;border-radius:60px;background:#D7191F;"
        "border:6px solid #fff;box-sizing:border-box;display:flex;align-items:center;justify-content:center;"
        "box-shadow:0 8px 14px rgba(0,0,0,.35)}"
        ".cta b{font-size:56px;font-weight:900;color:#fff;white-space:nowrap;line-height:1.45}"
    )
    if poster:
        def color(key, default):
            value = poster.get(key, "")
            return value if re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)) else default
        stroke = poster.get("stroke", 19)
        stroke = min(20, max(1, stroke)) if type(stroke) is int else 19
        weight = 600 if poster.get("weight") == 600 else 900
        rounded = poster.get("family") != "kanit"
        backing = poster.get("backing")
        extra = {
            "bar": f".poster{{background:{color('brush', '#ffd530')};border-radius:26px;transform:none}}.poster svg{{display:none}}",
            "none": ".poster svg{display:none}",
        }
        css += (
            (_font("Mitr-Bold.ttf", 700, "Poster Thai") + ".poster .stack{font-family:'Poster Thai',C10}" if rounded else "") +
            extra.get(backing, "") +
            ".top{top:60px}.poster{max-width:920px;padding:2px 36px 15px;transform:rotate(-2deg)}"
            f".poster svg{{top:12%;height:82%}}.poster .stack{{line-height:1.12;font-weight:{700 if rounded else weight}}}"
            f".poster svg path{{fill:{color('brush', '#ffd530')}}}"
            f".poster .h1{{font-size:124px;color:{color('main', '#18110d')}}}"
            f".poster .h2{{font-size:112px;color:{color('secondary', '#ee4417')}}}"
            f".poster .rim{{-webkit-text-stroke:{stroke}px {color('outline', '#fff6e7')};"
            f"filter:drop-shadow(0 7px 1px {color('shadow', '#754621')})}}"
        )
    return (f'<!doctype html><html lang="th"><head><meta charset="utf-8"><style>{css}</style></head><body>'
            f'<div class="top">{"".join(top)}</div>{badge}{cta}</body></html>')


_FIT_JS = """async () => {
  await document.fonts.load("900 40px C10"); await document.fonts.load("600 40px C10"); await document.fonts.ready;
  const room = {h1: 815, h2: 815, ribbon: 900, B: 0};
  for (const el of document.querySelectorAll('[data-fit]')) {
    const box = el.closest('[data-g]').dataset.g;
    const limit = box === 'badge' ? 160 : box === 'cta' ? 760 : el.classList.contains('h1') ? room.h1
      : el.classList.contains('h2') ? room.h2 : room.ribbon;
    let size = parseFloat(getComputedStyle(el).fontSize);
    while (el.scrollWidth > limit && size > 24) { size -= 2; el.style.fontSize = size + 'px'; }
  }
  return [...document.querySelectorAll('[data-g]')].map(el => {
    const r = el.getBoundingClientRect();
    return {name: el.dataset.g, box: [Math.floor(r.left), Math.floor(r.top), Math.ceil(r.right), Math.ceil(r.bottom)]};
  });
}"""


def covered(boxes: list[dict]) -> list[str]:
    """ชื่อชิ้นกราฟิกที่ล้ำเข้ากรอบหน้า/ฉลากกลางภาพ"""
    x0, y0, x1, y1 = KEEP_CLEAR
    return [b["name"] for b in boxes
            if b["box"][0] < x1 and b["box"][2] > x0 and b["box"][1] < y1 and b["box"][3] > y0]


def render(page, graphics: dict, out: Path) -> list[dict]:
    """``page`` = หน้า Playwright ขนาด 1080x1920 · คืนตำแหน่งของแต่ละชิ้น"""
    page.set_content(build_html(graphics), wait_until="load")
    boxes = page.evaluate(_FIT_JS)
    part = out.with_name(out.stem + ".part.png")
    try:
        page.screenshot(path=str(part), omit_background=True)
        os.replace(part, out)
    finally:
        part.unlink(missing_ok=True)
    return boxes


@contextmanager
def headless_page(executable: str | None = None):
    """Chrome แบบไม่มีหน้าต่าง โปรไฟล์ชั่วคราว ไม่แตะบัญชีใด"""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        options = {"headless": True}
        if executable and Path(executable).is_file():
            options["executable_path"] = executable
        else:
            options["channel"] = "chrome"
        browser = pw.chromium.launch(**options)
        try:
            yield browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1)
        finally:
            browser.close()
