"""Covers and posters from moments of the finished film (or the design pictures): no KIE credits.

The best moments are found by themselves: a clear face, sharp, not too dark. The picture is cropped around the face
and the title goes where the face is not. Text is drawn by libass, which places Thai vowels and tone marks right.
"""
import tempfile
from pathlib import Path

import framing
import lyric_edit
import lyric_files
import processutil as subprocess
import reviews
import storyboard

KINDS = {"cover1": (1280, 720), "cover2": (1280, 720), "cover3": (1280, 720), "single": (3000, 3000), "poster": (1600, 2400)}
LOOKS = {"cover1": "side", "cover2": "low", "cover3": "accent", "single": "low", "poster": "low"}  # how the title sits
EARLIER = {"cover2": ("cover1",), "cover3": ("cover1", "cover2"), "poster": ("single",)}         # never the same moment as these
MOMENTS = 24          # pictures looked at
EDGE = 0.012          # a face closer to the edge than this counts as cut
SMALL = 0.6           # a side title smaller than this share of its size goes below the picture instead


# ---------- the best moments ----------

def _marks(image):
    """How good a picture is for a cover."""
    import numpy
    grey = image.mean(axis=2)
    sharp = float(numpy.abs(numpy.diff(grey, axis=1)).mean() + numpy.abs(numpy.diff(grey, axis=0)).mean())
    light, faces = float(grey.mean()) / 255, framing.boxes(image)
    face = min(.35, faces[0][2] - faces[0][0]) if faces else 0
    whole = not faces or all(EDGE < v < 1 - EDGE for v in faces[0])
    return face * 6 + min(1, sharp / 12) + (.3 if .12 < light < .8 else 0) - (0 if whole else 1.5), faces


def _times(d, secs):
    import timeline
    from timeline_ops import FPS
    try:
        shots = timeline.view(d)["shots"]
        middles = [(s["start"] + s["end"]) / 2 / FPS for s in shots]
    except reviews.Blocked:
        middles = [secs * (i + .5) / MOMENTS for i in range(MOMENTS)]
    step = max(1, len(middles) / MOMENTS)
    return [min(secs - .1, middles[int(i * step)]) for i in range(min(MOMENTS, len(middles)))]


def moments(d):
    """[{source, at (second or None), faces, size}] best first: moments of the film, else the pictures of the project."""
    import outputs
    d = Path(d)
    try:
        film = outputs.film_of(d)
    except reviews.Blocked:
        found = [(small(p), p, None) for folder in storyboard.FOLDERS.values() for p in sorted((d / "design" / folder).glob("*"))
                 if p.suffix.lower() in storyboard.PICTURES]
        if not found:
            raise
    else:
        height = framing.look_height(film)
        found = [(framing.picture(film, t, height), film, t) for t in _times(d, outputs._probe(film)[2])]
    ranked = sorted(((*_marks(image), source, at) for image, source, at in found if image is not None), key=lambda x: -x[0])
    if not ranked:
        raise reviews.Blocked("ไม่พบภาพที่ใช้ทำปกได้")
    return [{"source": source, "at": at, "faces": faces, "size": outputs._probe(source)[:2]} for _, faces, source, at in ranked]


def small(path):
    """A picture file as a small colour array."""
    return framing.picture(path, None, framing.look_height(path))


# ---------- laying out ----------

def _window(size, target, face):
    """(left, top, width, height) in source pixels: the target shape around the face."""
    (w, h), (tw, th) = size, target
    scale = min(w / tw, h / th)
    cw, ch = tw * scale, th * scale
    x = ((face[0] + face[2]) / 2 * w if face else w / 2) - cw / 2
    y = ((face[1] + face[3]) / 2 * h if face else h / 2) - ch * .4
    return max(0, min(w - cw, x)), max(0, min(h - ch, y)), cw, ch


def _seen(box, size, window):
    """A face box of the source inside the cropped window."""
    (w, h), (x, y, cw, ch) = size, window
    return (box[0] * w - x) / cw, (box[1] * h - y) / ch, (box[2] * w - x) / cw, (box[3] * h - y) / ch


def _place(look, target, face):
    """(area of the words in pixels, alignment left|center, does it sit at the top)"""
    w, h = target
    margin = w * .06
    if look == "side" and face:
        left, right = face[0] * w, (1 - face[2]) * w
        if max(left, right) > w * .36:
            return ((margin, h * .12, left - margin * .5, h * .9) if left >= right else (w - right + margin * .5, h * .12, w - margin, h * .9)), "left", False
    top = bool(face) and face[3] > .66 and face[1] > .3
    high = h * (.3 if w >= h else .26)
    return ((margin, h * .05, w - margin, h * .05 + high) if top else (margin, h * .95 - high, w - margin, h * .95)), "left" if look == "side" else "center", top


def check(target, faces, area):
    """What is wrong with a cover, in words for the owner. `area` = the letters in pixels, faces = shares of the picture."""
    w, h = target
    out = []
    if any(min(f[0], f[1]) < EDGE or max(f[2], f[3]) > 1 - EDGE for f in faces[:1]):
        out.append("ใบหน้าอาจโดนขอบภาพตัด เลือกจังหวะอื่น")
    if any(min(area[2], f[2] * w) - max(area[0], f[0] * w) > 0 and min(area[3], f[3] * h) - max(area[1], f[1] * h) > 0 for f in faces[:2]):
        out.append("ตัวหนังสือทับใบหน้า เลือกจังหวะอื่นหรือใช้ชื่อสั้นลง")
    return out


def _words(target, area, align, look, title, artist, line, accent):
    """(ASS text, the pixels the letters take)"""
    w, h = target
    room, tall = area[2] - area[0], area[3] - area[1]
    size = min(w, h) * (.15 if look != "accent" else .17)
    small_size = min(w, h) * .042
    title, big = _broken(title, room, size)
    rows = title.count("\n") + 1
    extra = bool(artist) * small_size * 1.6 + bool(line) * small_size * 1.6
    big = min(big, (tall - extra) / (rows * lyric_files.LINE))
    parts = [(artist, small_size, "FFFFFF"), (title, big, accent if look == "accent" else "FFFFFF"), (line, small_size, "FFFFFF")]
    if look == "side" and big < size * SMALL:
        return None
    parts = [(text, size, colour) for text, size, colour in parts if text]
    used = sum((t.count("\n") + 1) * s * lyric_files.LINE for t, s, _ in parts)
    y, x, an = (area[1] + area[3] - used) / 2 if look == "side" else area[3] - used, area[0] if align == "left" else (area[0] + area[2]) / 2, 7 if align == "left" else 8
    widest, events, start = 0, [], y
    for text, s, colour in parts:
        widest = max(widest, *(lyric_files.width(t, s) for t in text.split("\n")))
        events.append(rf"Dialogue: 0,0:00:00.00,0:00:05.00,Line,,0,0,0,,{{\an{an}\pos({x:.0f},{y:.0f})\fs{s * lyric_files.LINE:.1f}\1c{lyric_files._colour(colour, '')}&"
                      rf"\bord{max(1.5, s * .035):.1f}\shad{s * .03:.1f}\3c&H101010&}}{lyric_files._safe(text)}")
        y += (text.count("\n") + 1) * s * lyric_files.LINE
    style = f"Style: Line,{lyric_files.FONT},40,&H00FFFFFF,&H00FFFFFF,&H00101010,&H70000000,0,0,0,0,100,100,0,0,1,2,1,7,0,0,0,1"
    left, air = x if align == "left" else x - widest / 2, (lyric_files.LINE - 1) / 2  # a line is higher than its letters
    return (lyric_files.HEAD.format(w=w, h=h, styles=style) + "\n".join(events) + "\n",
            (left, start + parts[0][1] * air, left + widest, y - parts[-1][1] * air))


def _broken(title, room, size):
    """The title on one or two lines, as big as the room allows. Thai has no spaces: a long title gets smaller instead."""
    one = min(size, size * room / max(1, lyric_files.width(title, size)))
    if " " not in title or one > size * .85:
        return title, one
    two, fit = lyric_files.fitted(title, lyric_files.width(title, size) * .6, size)
    fit = min(size, size * room / max(lyric_files.width(t, size) for t in two.split("\n")))
    return (two, fit) if fit > one * 1.15 else (title, one)


def _shade(im, look, area, top):
    """Darker behind the words only."""
    from PIL import Image
    w, h = im.size
    side = look == "side" and area[3] - area[1] > h * .5
    ramp = Image.linear_gradient("L")                                    # black at the top, white at the bottom
    if side:
        ramp = ramp.rotate(-90 if area[0] < w * .3 else 90)
    elif top:
        ramp = ramp.rotate(180)
    ramp = ramp.point(lambda v: min(215, max(0, round((v - 90) * 1.45)))).resize((w, h))
    im.paste(Image.new("RGB", (w, h), (6, 6, 10)), (0, 0), ramp)
    return im


# ---------- making ----------

def _still(source, at, tmp):
    from PIL import Image, ImageOps
    if at is None:
        with Image.open(source) as im:
            return ImageOps.exif_transpose(im).convert("RGB")
    out = Path(tmp) / "frame.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.3f}", "-i", str(source), "-frames:v", "1", str(out)], capture_output=True)
    if not out.exists():
        raise reviews.Blocked("เปิดภาพจากวิดีโอไม่ได้ เลือกจังหวะอื่น")
    with Image.open(out) as im:
        return im.convert("RGB")


def _plan(moment, kind, words):
    """How this cover would look from this moment: {window, look, area, top, text, problems}. Nothing is drawn."""
    target, look = KINDS[kind], LOOKS[kind]
    window = _window(moment["size"], target, moment["faces"][0] if moment["faces"] else None)
    faces = [_seen(f, moment["size"], window) for f in moment["faces"]]
    for look in (look, "low"):
        area, align, top = _place(look, target, faces[0] if faces else None)
        if written := _words(target, area, align, look, *words):
            break
    text, letters = written
    return {"window": window, "look": look, "area": area, "top": top, "text": text, "problems": check(target, faces, letters)}


def _pick(ranked, kind, words):
    """The best moment for this cover where the words leave the face free, and that no earlier cover shows."""
    title, artist, _, accent = words
    taken = [_pick(ranked, k, (title, artist, "", accent)) for k in EARLIER.get(kind, ())]
    left = [m for m in ranked if m not in taken] or ranked
    return min(left, key=lambda m: 2 * len(_plan(m, kind, words)["problems"]) + (not m["faces"]))  # the first of the best: they are in order


def make(d, kind, out, *, title, artist="", line="", at=None, ranked=None):
    """Make one cover file: {"at": second of the film or None, "problems": [words for the owner]}"""
    import outputs
    d, target = Path(d), KINDS[kind]
    accent = lyric_files._look(lyric_edit.load(d)["style"])["accent"]
    words = (title.strip()[:80] or "MV", artist.strip()[:60], line.strip()[:60], "FFB020" if accent.upper() == "FFFFFF" else accent)
    if at is None:
        moment = _pick(ranked or moments(d), kind, words)
    else:
        film = outputs.film_of(d)
        moment = {"source": film, "at": at, "size": outputs._probe(film)[:2], "faces": framing.boxes(framing.picture(film, at, framing.look_height(film)))}
    plan = _plan(moment, kind, words)
    with tempfile.TemporaryDirectory() as tmp:
        from PIL import Image
        x, y, cw, ch = plan["window"]
        im = _still(moment["source"], moment["at"], tmp).resize(target, Image.LANCZOS, box=(x, y, x + cw, y + ch))
        text = plan["text"]
        _shade(im, plan["look"], plan["area"], plan["top"]).save(Path(tmp) / "back.png")
        words = lyric_files.put(tmp, text)
        done = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", "back.png", "-vf", words, "-frames:v", "1", "-q:v", "2", "cover.jpg"], cwd=tmp, capture_output=True)
        if done.returncode:
            raise reviews.Blocked("สร้างปกไม่สำเร็จ ลองอีกครั้ง")
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        fresh = Path(out).with_name(f".{Path(out).name}.tmp")
        fresh.write_bytes((Path(tmp) / "cover.jpg").read_bytes())
        fresh.replace(out)
    return {"at": moment["at"], "problems": plan["problems"]}
