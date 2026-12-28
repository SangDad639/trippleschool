"""Where the people are in every shot, so a wide film can be cropped to 9:16 or 1:1 without cutting a face away.

Faces are looked for in three pictures of each shot. The answer is kept in work/framing.json per recorded picture.
A place set by hand in the shot (dress.focus) always wins. Without OpenCV or the face model (pro/tools/models)
everything is centred.
"""
import functools
from pathlib import Path

import processutil as subprocess
import statusio
import timeline
from timeline_ops import FPS, length, rate_of

SAMPLES = (0.2, 0.5, 0.8)
LOOK_W = 480
SURE = 0.75        # how certain the face model must be
MODEL = Path(__file__).resolve().parents[1] / "pro" / "tools" / "models" / "face_detection_yunet_2023mar.onnx"
APART = 0.42       # faces further apart than this do not fit into one 9:16 crop


@functools.lru_cache(maxsize=1)
def detector():
    """The face model, or None when it cannot be used here."""
    try:
        import cv2
        import numpy
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        model = numpy.frombuffer(MODEL.read_bytes(), numpy.uint8)  # from memory: the folder may have Thai letters
        return cv2.FaceDetectorYN.create("onnx", model, numpy.empty(0, numpy.uint8), (LOOK_W, LOOK_W), SURE)
    except Exception:  # noqa: BLE001 - not installed, too old or damaged: everything is centred
        return None


def picture(path, at, height):
    """One picture of a film (at=None: a picture file) as a small colour array, None when there is none."""
    seek = [] if at is None else ["-ss", f"{max(0, at):.3f}"]
    raw = subprocess.run(["ffmpeg", "-v", "error", *seek, "-i", str(path), "-frames:v", "1", "-vf",
                          f"scale={LOOK_W}:{height}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    if len(raw) != LOOK_W * height * 3:
        return None
    import numpy
    return numpy.frombuffer(raw, numpy.uint8).reshape(height, LOOK_W, 3)


def look_height(path):
    import clips
    video = clips.media_streams(path).get("video", {})
    return max(2, round(LOOK_W * video.get("height", 9) / max(1, video.get("width", 16)) / 2) * 2)


def boxes(image):
    """[(left, top, right, bottom)] of the faces in a picture as shares of it, biggest first."""
    if image is None or detector() is None:
        return []
    h, w = image.shape[:2]
    detector().setInputSize((w, h))
    found = detector().detect(image)[1]
    out = [(float(f[0]) / w, float(f[1]) / h, float(f[0] + f[2]) / w, float(f[1] + f[3]) / h) for f in (found if found is not None else [])]
    return sorted(out, key=lambda b: -(b[2] - b[0]))


def faces_in(image):
    """[(middle 0..1, width 0..1)] of the faces in a picture, biggest first."""
    return [((a + b) / 2, b - a) for a, _, b, _ in boxes(image)]


def _look(d, tl, shot):
    take = tl["takes"].get(shot["take"])
    path = timeline.take_file(d, take) if take else None
    if not path or not detector():
        return {"x": .5, "faces": 0, "wide": False}
    height = look_height(path)
    first, secs = timeline.seek_of(take, shot), length(shot) * rate_of(shot) / FPS
    seen = [f for f in (faces_in(picture(path, first + secs * k, height)) for k in SAMPLES) if f]
    if not seen:
        return {"x": .5, "faces": 0, "wide": False}
    main = sorted(f[0][0] for f in seen)[len(seen) // 2]
    spread = max(max(x for x, _ in f) - min(x for x, w in f) for f in seen)
    return {"x": round(main, 3), "faces": max(map(len, seen)), "wide": spread > APART}


def middle_of(film, start, end):
    """Where the people are in a part of a film that has no clip plan: one place for all of it."""
    if not detector():
        return .5
    height, n = look_height(film), min(12, max(3, round((end - start) / 2)))
    seen = [f[0][0] for i in range(n) if (f := faces_in(picture(film, start + (end - start) * (i + .5) / n, height)))]
    return round(sorted(seen)[len(seen) // 2], 3) if seen else .5


def of(d, tl, progress=lambda share: None):
    """{shot id: {x, faces, wide}} for the present cut."""
    d = Path(d)
    path = d / "work" / "framing.json"
    try:
        known = statusio.read(path)
    except (FileNotFoundError, ValueError):
        known = {}
    out, kept = {}, {}
    for i, s in enumerate(tl["shots"]):
        take = tl["takes"].get(s["take"]) or {}
        key = f"{s['take']}:{take.get('size')}:{take.get('mtime')}:{s['in']}:{length(s)}"
        kept[key] = out[s["id"]] = known.get(key) or _look(d, tl, s)
        progress((i + 1) / len(tl["shots"]))
    if kept != known:
        path.parent.mkdir(exist_ok=True)
        statusio.write(path, kept)
    return out


def track(d, tl, first, last, progress=lambda share: None):
    """[(from frame, to frame, middle 0..1)] for frames first..last of the song, counted from `first`."""
    found, out = of(d, tl, progress), []
    for s in tl["shots"]:
        a, b = max(first, s["start"]), min(last, s["end"])
        if a >= b:
            continue
        x = s.get("dress", {}).get("focus", found[s["id"]]["x"])
        if out and out[-1][2] == x:
            out[-1] = (out[-1][0], b - first, x)
        else:
            out.append((a - first, b - first, x))
    return out
