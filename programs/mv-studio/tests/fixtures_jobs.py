"""Made-up projects in the exact file format of MV Studio 1.1.22-1.1.26 (both production modes)."""
import json
import os
import subprocess
from pathlib import Path

HANDLE = 0.3
FPS = 24
STEP = 4         # grey levels between neighbouring source frames
LEVELS = 50      # frames before the grey pattern repeats
QUIET = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


def grey(frame):
    return 20 + (frame % LEVELS) * STEP


def footage(path, seconds, shift=0):
    """A clip whose brightness tells which source frame is on screen."""
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=black:s=64x36:r={FPS}:d={seconds}",
                    "-vf", f"geq=lum='20+mod(N+{shift},{LEVELS})*{STEP}':cb=128:cr=128", "-c:v", "libx264", "-crf", "1",
                    "-pix_fmt", "yuv420p", str(path)], **QUIET)


def song(path, seconds):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}", "-b:a", "128k", str(path)], **QUIET)


def frames_of(path):
    """Mean grey of every frame of a rendered file."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=2:2:flags=area",
                          "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], capture_output=True, check=True).stdout
    return list(raw[::6])


def row(cid, start, end, **extra):
    head = round(start - max(0.0, start - HANDLE), 3)
    base = dict(id=cid, start=start, end=end, dur=round(end - start, 3), section="verse1", kind="vocal", line="ร้องนำ",
                chars=["mina"], location="street", props=[], state="done", version=1, head=head, credits=100,
                task=f"task-{cid}", error="", runPid=0)
    return {**base, **extra}


PARTS_TEXT = {
    "c01": "[0.000-2.000s] Shot 1 (wide): city\n[2.000-3.500s] Shot 2 (CU): Mina\n[3.500-6.040s] Shot 3 (MS): walk\n",
    "c02": "[0.000-2.300s] Shot 1 (wide): roof\n[2.300-6.500s] Shot 2 (CU): Mina\n",
}
CLIPS_BOUNDS = [0.0, 2.513, 5.029, 7.541, 10.047, 12.011]
PARTS_BOUNDS = [0.0, 6.04, 12.011]


def legacy_job(projects, mode, *, media=True, state="done", pid=None, bounds=None, texts=None):
    """mode "clips" (one clip per line) or "parts45" (long parts with many shots)."""
    d = Path(projects) / (pid or f"20261101-101500-{'clips' if mode == 'clips' else 'parts'}")
    (d / "clips").mkdir(parents=True)
    bounds = bounds or (CLIPS_BOUNDS if mode == "clips" else PARTS_BOUNDS)
    rows = [row(f"c{i + 1:02d}", a, b, state=state, version=1 if state == "done" else 0,
                kind="vocal" if mode == "clips" else "part") for i, (a, b) in enumerate(zip(bounds, bounds[1:]))]
    if state != "done":
        rows = [{k: v for k, v in r.items() if k not in ("head", "credits", "task", "error", "runPid")} for r in rows]
    write(d / "clips/clips.json", dict(song="song/song.mp3", handle=HANDLE, total=bounds[-1], clips=rows))
    for r in rows:
        text = (texts or PARTS_TEXT)[r["id"]] if mode != "clips" else "Shot 1 (CU, eye-level, 85mm, static): Mina looks up\n"
        (d / "clips" / f"{r['id']}.txt").write_text(text, encoding="utf-8")
    write(d / "job.json", dict(id=d.name, title="งานจำลอง", song=dict(mode="have", link=""), cast=[], scenes=dict(mode="auto"),
                               models=dict(video="HappyWan", videoRes="480P"), checkpoints=dict(song=False, cast=False,
                               scenes=False, eachVideo=False), style=dict(aspect="16:9", videoMode=mode),
                               budget=dict(capCredits=5000, estimate=900)))
    write(d / "status.json", dict(id=d.name, title="งานจำลอง", state="done" if state == "done" else "running", progress=100,
                                  message="เสร็จแล้ว", tasks=[], gate=None, outputs=[], creditsUsed=500))
    song(d / "song/song.mp3", bounds[-1])
    if media and state == "done":
        for i, r in enumerate(rows):
            secs = -(-(r["end"] + HANDLE - max(0.0, r["start"] - HANDLE)) // 1)
            footage(d / "clips" / f"{r['id']}.mp4", int(secs), shift=i * 7)
    return d


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def tree(d, skip=("edit",)):
    """{relative path: (size, mtime)} - to prove that looking changes nothing."""
    out = {}
    for folder, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x not in skip]
        for name in files:
            f = Path(folder) / name
            out[f.relative_to(d).as_posix()] = (f.stat().st_size, f.stat().st_mtime_ns)
    return out
