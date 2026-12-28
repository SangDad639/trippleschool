"""Small made-up songs: chords, drums and a voice, always the same for the same seed."""
import subprocess
import wave
from pathlib import Path

import numpy as np

RATE = 22050
CHORDS = [(220.0, 261.6, 329.6), (174.6, 220.0, 261.6), (196.0, 246.9, 293.7), (164.8, 196.0, 246.9), (146.8, 174.6, 220.0), (130.8, 164.8, 196.0)]


def backing(seconds, seed=1):
    """Chords of about half a second with drums; no two seconds are alike."""
    rng = np.random.default_rng(seed)
    n = int(seconds * RATE)
    t, out, at = np.arange(n) / RATE, np.zeros(n), 0.0
    while at < seconds:
        length = float(rng.choice([.25, .5, .5, .75]))
        a, b = int(at * RATE), min(n, int((at + length) * RATE))
        s = t[a:b] - at
        for f in CHORDS[rng.integers(len(CHORDS))]:
            f *= float(rng.choice([1, 2, 1.5]))
            out[a:b] += np.sin(2 * np.pi * f * s) * np.exp(-s * 2) * .16
        hit = rng.normal(size=b - a) * np.exp(-s * float(rng.choice([18, 40]))) * float(rng.choice([.12, .3]))
        out[a:b] += hit
        at += length
    return out


def voice(seconds, seed=1, loud=.35):
    """A singing line: a wavering tone with overtones that changes note a few times a second."""
    rng = np.random.default_rng(1000 + seed)
    n = int(seconds * RATE)
    out, at = np.zeros(n), 0.0
    while at < seconds:
        length = float(rng.uniform(.15, .5))
        a, b = int(at * RATE), min(n, int((at + length) * RATE))
        s = np.arange(b - a) / RATE
        f = float(rng.uniform(280, 720)) * (1 + .01 * np.sin(2 * np.pi * 5.5 * s))
        shape = np.minimum(1, s * 30) * np.minimum(1, (length - s) * 20)
        out[a:b] += sum(np.sin(2 * np.pi * f * k * s) / k ** float(rng.uniform(.6, 1.4)) for k in range(1, 7)) * shape * loud * .4
        at += length + float(rng.uniform(0, .15))
    return out


def save(path, sound, *, filters=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = path.with_suffix(".raw.wav")
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes((np.clip(sound * .7, -1, 1) * 32767).astype("<i2").tobytes())
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), *(["-af", filters] if filters else []), "-b:a", "160k", str(path)], check=True)
    raw.unlink()
    return path
