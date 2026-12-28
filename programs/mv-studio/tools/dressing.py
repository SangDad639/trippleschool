"""How a shot is shown: colour, how it begins, speed, and where the face is for narrower frames.

Kept in the shot as `dress` (only what differs from normal), so moving, undo and history work without extra rules:
  look  {preset, light, contrast, color, warm}   each amount -1..1
  into  {type: fade_black | fade_white | dissolve, frames}   the change from the shot before, on the cut
  rate  0.25..4   1 = as recorded
  focus 0..1      horizontal middle of the crop for 9:16 and 1:1 (empty = found automatically)
"""
import math

import reviews

AMOUNTS = ("light", "contrast", "color", "warm")
PRESETS = {
    "none": {}, "warm": {"warm": .45, "color": .1}, "cool": {"warm": -.45}, "bw": {"color": -1, "contrast": .15},
    "film": {"contrast": -.15, "color": -.2, "warm": .15, "light": .04}, "night": {"light": -.18, "warm": -.35, "contrast": .1},
    "vivid": {"color": .4, "contrast": .15},
}
INTO = ("fade_black", "fade_white", "dissolve")
MAX_INTO = 48
RATES = (0.25, 4.0)


def _bad():
    return reviews.Blocked("ค่าที่ตั้งไม่ถูกต้อง")


def _amount(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise _bad()
    return value


def _look(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - {"preset", *AMOUNTS} or value.get("preset", "none") not in PRESETS:
        raise _bad()
    kept = {k: round(_amount(value[k], -1, 1), 3) for k in AMOUNTS if k in value}
    out = {**({"preset": value["preset"]} if value.get("preset", "none") != "none" else {}), **{k: v for k, v in kept.items() if v}}
    return out or None


def _into(value):
    if value is None or value == {"type": "cut"}:
        return None
    if not isinstance(value, dict) or value.get("type") not in INTO or type(value.get("frames")) is not int:
        raise _bad()
    return {"type": value["type"], "frames": _amount(value["frames"], 2, MAX_INTO)}


def _rate(value):
    return None if value is None or _amount(value, *RATES) == 1 else float(value)


def _focus(value):
    return None if value is None else round(_amount(value, 0, 1), 3)


FIELDS = {"look": _look, "into": _into, "rate": _rate, "focus": _focus}


def dress(tl, sid, changes):
    """Set some of the fields of one shot; None puts a field back to normal."""
    import timeline_ops as ops
    if not isinstance(changes, dict) or not changes or set(changes) - set(FIELDS):
        raise _bad()
    i = ops.index_of(tl, sid)
    shot = tl["shots"][i]
    if shot["locked"]:
        raise reviews.Blocked("ช็อตนี้ล็อกอยู่ ปลดล็อกก่อนแก้")
    worn = {**shot.get("dress", {}), **{k: FIELDS[k](v) for k, v in changes.items()}}
    worn = {k: v for k, v in worn.items() if v is not None}
    new = {**{k: v for k, v in shot.items() if k != "dress"}, **({"dress": worn} if worn else {})}
    take = tl["takes"].get(shot["take"])
    if "rate" in changes and worn.get("rate") and not take:
        raise reviews.Blocked("ปรับความเร็วได้หลังสร้างภาพของช็อตนี้แล้ว")
    if "rate" in changes and take and not ops.covers(take, new):
        raise reviews.Blocked("ภาพที่สร้างไว้ไม่พอสำหรับความเร็วนี้")
    if (changes.get("into") or {}).get("type") == "dissolve" and spare_after(tl, i) < 2:
        raise reviews.Blocked("ช็อตก่อนหน้าไม่มีภาพเผื่อสำหรับซ้อนภาพ เลือกเฟดดำหรือเฟดขาวแทน")
    return {**tl, "shots": [*tl["shots"][:i], new, *tl["shots"][i + 1:]]}


def dress_all(tl, look):
    """The same colour for every shot that is not locked."""
    for s in tl["shots"]:
        if not s["locked"]:
            tl = dress(tl, s["id"], {"look": look})
    return tl


def spare_after(tl, i):
    """Frames the shot before number i could still show after its end."""
    import timeline_ops as ops
    if i == 0:
        return 0
    before = tl["shots"][i - 1]
    take = tl["takes"].get(before["take"])
    if not take:
        return 0
    left = take["secs"] * ops.FPS - (take["head"] * ops.FPS + before["in"] + ops.used(before))
    return max(0, int(left / ops.rate_of(before) + 1e-6))


# ---------- ffmpeg ----------

def look_filter(look):
    """ffmpeg filter for a look, "" for none."""
    if not look:
        return ""
    base = PRESETS[look.get("preset", "none")]
    v = {k: max(-1.0, min(1.0, base.get(k, 0) + look.get(k, 0))) for k in AMOUNTS}
    warm = v["warm"] * .25
    parts = [f"eq=brightness={v['light'] * .3:.3f}:contrast={1 + v['contrast'] * .5:.3f}:saturation={1 + v['color']:.3f}"]
    if warm:
        parts.append(f"colorbalance=rm={warm:.3f}:bm={-warm:.3f}:rh={warm / 2:.3f}:bh={-warm / 2:.3f}")
    return ",".join(parts)
