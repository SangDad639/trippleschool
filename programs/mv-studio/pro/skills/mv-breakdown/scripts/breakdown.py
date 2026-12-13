"""Measure a music video shot by shot: cuts, timing vs beats, camera motion, brightness, colour.

  py breakdown.py <video> <out_dir> [--threshold 3.0] [--min-shot 0.25]

Writes to out_dir:
  shots.json        one entry per shot (times, duration, motion, colour, beat alignment, frame paths)
  stats.json        totals: shot count, average/median length, cuts per section, BPM, % cuts on beat
  frames/sNNN_{a,b,c}.jpg   first / middle / last frame of every shot (640 px)
  sheets/sheet_NN.jpg       labelled contact sheets, 20 shots each (middle frame + time + number)
  palette.jpg       colour strip of every shot (the colour script)
Claude then reads the sheets and fills in the human part (shot size, angle, lens, light, action).
"""
import argparse
import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

FRAME_W = 640
SHEET_COLS, SHEET_ROWS = 5, 4
THUMB_W, THUMB_H = 384, 216
BEAT_TOL = 0.08  # s — a cut counts as "on the beat" within this window
FLOW_SIZE = 320


def detect_shots(video, threshold, min_shot):
    from scenedetect import AdaptiveDetector, detect
    fps = cv2.VideoCapture(str(video)).get(cv2.CAP_PROP_FPS) or 24
    scenes = detect(str(video), AdaptiveDetector(adaptive_threshold=threshold, min_scene_len=max(1, int(min_shot * fps))))
    return [(s.get_seconds(), e.get_seconds()) for s, e in scenes]


def grab(cap, t):
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, frame = cap.read()
    return frame if ok else None


def camera_motion(a, b):
    """Rough camera move between two frames: dominant optical flow → pan/tilt/zoom/static/handheld."""
    if a is None or b is None:
        return {"move": "unknown", "strength": 0}
    g1 = cv2.cvtColor(cv2.resize(a, (FLOW_SIZE, FLOW_SIZE * a.shape[0] // a.shape[1])), cv2.COLOR_BGR2GRAY)
    g2 = cv2.cvtColor(cv2.resize(b, (g1.shape[1], g1.shape[0])), cv2.COLOR_BGR2GRAY)
    flow = cv2.calcOpticalFlowFarneback(g1, g2, None, 0.5, 3, 21, 3, 5, 1.2, 0)
    dx, dy = float(np.median(flow[..., 0])), float(np.median(flow[..., 1]))
    h, w = g1.shape
    ys, xs = np.mgrid[0:h, 0:w]
    radial = ((xs - w / 2) * flow[..., 0] + (ys - h / 2) * flow[..., 1]) / (np.hypot(xs - w / 2, ys - h / 2) + 1)
    zoom = float(np.median(radial))
    jitter = float(np.std(flow[..., 0]) + np.std(flow[..., 1]))
    mag = float(np.hypot(dx, dy))
    if abs(zoom) > max(mag, 0.6):
        move = "push-in / zoom-in" if zoom > 0 else "pull-out / zoom-out"
    elif mag < 0.6:
        move = "static / locked" if jitter < 3 else "static + subject motion"
    elif abs(dx) > abs(dy):
        move = "pan/track right" if dx < 0 else "pan/track left"
    else:
        move = "tilt/crane up" if dy > 0 else "tilt/crane down"
    return {"move": move, "strength": round(max(mag, abs(zoom)), 2), "jitter": round(jitter, 2)}


def colour(frame):
    small = cv2.resize(frame, (96, 54))
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    px = small.reshape(-1, 3).astype(np.float32)
    _, labels, centers = cv2.kmeans(px, 3, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1.0), 2, cv2.KMEANS_PP_CENTERS)
    order = np.argsort(-np.bincount(labels.ravel(), minlength=3))
    pal = ["#%02x%02x%02x" % tuple(int(c) for c in centers[i][::-1]) for i in order]
    b, g, r = [float(x) for x in small.reshape(-1, 3).mean(0)]
    return {"brightness": round(float(hsv[..., 2].mean()) / 255, 2), "saturation": round(float(hsv[..., 1].mean()) / 255, 2),
            "warmth": round((r - b) / 255, 2), "palette": pal}


def beats_of(video):
    try:
        import librosa
        wav = Path(video).with_suffix(".breakdown.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "22050", str(wav)], check=True)
        y, sr = librosa.load(str(wav), sr=22050)
        wav.unlink(missing_ok=True)
        tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
        return float(np.atleast_1d(tempo)[0]), np.asarray(beats, float)
    except Exception:
        return None, np.array([])


def sheet(shots, frames_dir, out, start):
    from PIL import Image, ImageDraw
    page = Image.new("RGB", (SHEET_COLS * THUMB_W, SHEET_ROWS * (THUMB_H + 26)), (18, 18, 18))
    d = ImageDraw.Draw(page)
    for k, s in enumerate(shots):
        x, y = (k % SHEET_COLS) * THUMB_W, (k // SHEET_COLS) * (THUMB_H + 26)
        f = frames_dir / f"s{s['n']:03d}_b.jpg"
        if f.exists():
            page.paste(Image.open(f).resize((THUMB_W, THUMB_H)), (x, y))
        d.text((x + 6, y + THUMB_H + 6), f"#{s['n']}  {s['start']:.1f}-{s['end']:.1f}s ({s['dur']:.1f}s)  {s['motion']['move']}", fill=(255, 190, 90))
    page.save(out, quality=85)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video"); ap.add_argument("out")
    ap.add_argument("--threshold", type=float, default=3.0); ap.add_argument("--min-shot", type=float, default=0.25)
    a = ap.parse_args()
    out = Path(a.out); frames = out / "frames"; sheets = out / "sheets"
    frames.mkdir(parents=True, exist_ok=True); sheets.mkdir(exist_ok=True)

    ranges = detect_shots(a.video, a.threshold, a.min_shot)
    tempo, beats = beats_of(a.video)
    cap = cv2.VideoCapture(str(a.video))
    shots = []
    for n, (s, e) in enumerate(ranges, 1):
        dur = e - s
        ts = {"a": s + min(0.05, dur / 4), "b": s + dur / 2, "c": max(s, e - min(0.08, dur / 4))}
        imgs = {k: grab(cap, t) for k, t in ts.items()}
        for k, im in imgs.items():
            if im is not None:
                cv2.imwrite(str(frames / f"s{n:03d}_{k}.jpg"), cv2.resize(im, (FRAME_W, FRAME_W * im.shape[0] // im.shape[1])))
        on_beat = bool(len(beats)) and float(np.min(np.abs(beats - s))) <= BEAT_TOL if n > 1 else None
        shots.append({"n": n, "start": round(s, 2), "end": round(e, 2), "dur": round(dur, 2),
                      "motion": camera_motion(imgs["a"], imgs["c"]),
                      "colour": colour(imgs["b"]) if imgs["b"] is not None else {},
                      "cut_on_beat": on_beat,
                      "frames": [f"frames/s{n:03d}_{k}.jpg" for k in "abc"]})
    cap.release()

    for i in range(0, len(shots), SHEET_COLS * SHEET_ROWS):
        sheet(shots[i:i + SHEET_COLS * SHEET_ROWS], frames, sheets / f"sheet_{i // (SHEET_COLS * SHEET_ROWS) + 1:02d}.jpg", i)

    from PIL import Image
    strip = Image.new("RGB", (max(1, len(shots)) * 12, 60))
    for i, s in enumerate(shots):
        for j, hexc in enumerate(s["colour"].get("palette", [])):
            strip.paste(tuple(int(hexc[k:k + 2], 16) for k in (1, 3, 5)), (i * 12, j * 20, i * 12 + 12, j * 20 + 20))
    strip.save(out / "palette.jpg")

    durs = np.array([s["dur"] for s in shots]) if shots else np.array([0])
    total = shots[-1]["end"] if shots else 0
    per_min = []
    for m in range(int(np.ceil(total / 30)) if total else 0):
        per_min.append({"from": m * 30, "to": (m + 1) * 30, "cuts": sum(1 for s in shots if m * 30 <= s["start"] < (m + 1) * 30)})
    beat_flags = [s["cut_on_beat"] for s in shots if s["cut_on_beat"] is not None]
    moves = {}
    for s in shots:
        moves[s["motion"]["move"]] = moves.get(s["motion"]["move"], 0) + 1
    stats = {"video": str(a.video), "duration": round(total, 2), "shots": len(shots),
             "avg_shot": round(float(durs.mean()), 2), "median_shot": round(float(np.median(durs)), 2),
             "shortest": round(float(durs.min()), 2), "longest": round(float(durs.max()), 2),
             "bpm": round(tempo, 1) if tempo else None,
             "cuts_on_beat_pct": round(100 * sum(beat_flags) / len(beat_flags)) if beat_flags else None,
             "cuts_per_30s": per_min, "camera_moves": dict(sorted(moves.items(), key=lambda x: -x[1])),
             "avg_brightness": round(float(np.mean([s["colour"].get("brightness", 0) for s in shots])), 2) if shots else 0,
             "avg_saturation": round(float(np.mean([s["colour"].get("saturation", 0) for s in shots])), 2) if shots else 0}
    (out / "shots.json").write_text(json.dumps(shots, indent=1), encoding="utf-8")
    (out / "stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
    print(json.dumps({k: stats[k] for k in ("duration", "shots", "avg_shot", "median_shot", "bpm", "cuts_on_beat_pct")}))
    print(f"{len(list(sheets.glob('*.jpg')))} contact sheets in {sheets}")


if __name__ == "__main__":
    main()
