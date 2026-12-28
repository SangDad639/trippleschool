"""Loudness of a song for drawing its waveform: one number 0-100 per 1/20 second. Kept in memory only."""
import array
import functools
import sys
from pathlib import Path

import processutil as subprocess

PER_SECOND = 20
RATE = 4000


@functools.lru_cache(maxsize=8)
def _peaks(path, mtime):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                         capture_output=True, timeout=120).stdout
    samples = array.array("h", raw[:len(raw) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    step = RATE // PER_SECOND
    tops = [max(max(part), -min(part)) for i in range(0, len(samples), step) if (part := samples[i:i + step])]
    top = max(tops, default=0) or 1
    return tuple(round(100 * t / top) for t in tops)


def of(path):
    path = Path(path)
    return list(_peaks(str(path), path.stat().st_mtime_ns)) if path.exists() else []
