"""Shopee's AI disclosure switch, adapted from Triple Bot 35bb2014 phone_runner.py.

The custom View reports neither its state nor a reliable clickable attribute.
Use the exact switch's bounds, never a guessed location near the send buttons.
"""
from io import BytesIO

from PIL import Image, ImageStat

from . import ui


def switch_on_page(nodes):
    """Return the switch only on an unambiguous, unobstructed publish page."""
    own = [n for n in nodes if n.package == ui.SHOPEE and n.enabled]
    if not ui.on_publish_screen(own) or ui.asks_something(own) or ui.find(own, texts=("Done",)):
        return None
    if not any(n.resource_id.endswith(":id/tv_ai_generated_title") or
               n.label.strip() == "ครีเอเตอร์เพิ่มป้ายกำกับ AI ไปยังเนื้อหานี้" for n in own):
        return None
    switches = [n for n in own if n.resource_id.endswith(":id/ai_generated_toggle")]
    if not switches:
        return None
    switch = min(switches, key=lambda n: n.area)
    x, y = switch.center
    if any(not (l <= x < r and t <= y < b) for l, t, r, b in (n.bounds for n in switches)):
        return None
    for key in ("post", "save_draft"):
        button = ui.control(own, key)
        if button:
            _, top, _, bottom = button.bounds
            if switch.bounds[3] >= top - (bottom - top) // 2:
                return None
    return switch


def state(png, bounds):
    """Return True for on, False for off, None if the pixels cannot prove either.

    Triple Bot measured mean HSV saturation ~130 when on and ~0 when off.
    A colour change alone could be a popup or an animation. Reject the gap.
    """
    left, top, right, bottom = bounds
    try:
        with Image.open(BytesIO(png)) as image:
            if not (0 <= left < right <= image.width and 0 <= top < bottom <= image.height):
                return None
            if not (8 <= bottom - top < right - left <= image.width / 3):
                return None
            tile = image.crop(bounds).convert("RGB").convert("HSV")
            _, saturation, brightness = ImageStat.Stat(tile).mean
            # The track is green on Shopee TH. Red/orange buttons or an
            # unrelated coloured overlay must never count as an enabled switch.
            hues = tile.getchannel("H").histogram(mask=tile.getchannel("S").point(lambda s: 255 if s >= 60 else 0))
    except (OSError, ValueError):
        return None
    if brightness < 35:
        return None
    if saturation >= 60:
        return True if sum(hues[50:126]) > sum(hues) * 0.65 else None
    if saturation <= 15:
        return False
    return None
