"""A still picture with a slow camera move, rendered on this computer (no video credits).

The plan row has "still": true. Its picture is clips/<id>_still.jpg (or .png/.webp), made with the job's image model.
The result is an ordinary take: same handles, same length as a paid clip, so everything after it works unchanged.
"""
import os
import re
import tempfile
from pathlib import Path

import processutil as subprocess

FPS = 24
ZOOM = 0.12     # how far a move travels, as a share of the frame
OVERSCAN = 2    # render the move on a larger picture, so it does not shake
SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")
MOVES = (("out", r"pull[- ]?(?:out|back)|zoom[- ]?out|dolly[- ]?(?:back|out)"), ("right", r"(?:pan|track|truck)\w*\s+right"),
         ("left", r"(?:pan|track|truck)\w*\s+left"), ("up", r"(?:tilt|crane|boom|pedestal)\w*\s+up"),
         ("down", r"(?:tilt|crane|boom|pedestal)\w*\s+down"))


def picture(d, cid):
    return next((p for p in (Path(d) / "clips" / f"{cid}_still{s}" for s in SUFFIXES) if p.is_file() and p.stat().st_size), None)


def move_of(text):
    """The camera move the shot asks for; a slow push in when it names none."""
    return next((name for name, words in MOVES if re.search(words, text, re.I)), "in")


def _path(move, frames):
    """zoompan expressions (zoom, x, y) over the whole take."""
    t = f"(on/{max(1, frames - 1)})"
    middle = ("iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)")
    fixed = f"{1 + ZOOM}"
    return {"in": (f"1+{ZOOM}*{t}", *middle), "out": (f"{1 + ZOOM}-{ZOOM}*{t}", *middle),
            "right": (fixed, f"(iw-iw/zoom)*{t}", middle[1]), "left": (fixed, f"(iw-iw/zoom)*(1-{t})", middle[1]),
            "down": (fixed, middle[0], f"(ih-ih/zoom)*{t}"), "up": (fixed, middle[0], f"(ih-ih/zoom)*(1-{t})")}[move]


def render(source, out, seconds, size, move):
    w, h = size
    frames = round(seconds * FPS)
    z, x, y = _path(move, frames)
    big = f"{w * OVERSCAN}:{h * OVERSCAN}"
    with tempfile.TemporaryDirectory(dir=Path(out).parent) as folder:
        tmp = Path(folder) / "still.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-vf",
                        f"scale={big}:force_original_aspect_ratio=increase,crop={big},"
                        f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={FPS},setsar=1",
                        "-frames:v", str(frames), "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", str(tmp)], check=True)
        os.replace(tmp, out)
