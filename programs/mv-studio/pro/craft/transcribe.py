"""Timed lyrics with word timestamps (faster-whisper large-v3, CPU int8 — GPU cuBLAS is broken on this PC).

  py transcribe.py <song.mp3> <out.json> [--lang en|th|ja|auto]

Writes [{"start","end","text","words":[{"w","s","e"}]}]. Use --lang th for Thai songs (auto-detect often
answers in English on sung Thai). Fix missed/hallucinated lines by hand from the written lyrics.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import processutil as subprocess


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("out")
    ap.add_argument("--lang", default="en", help="language code (en, th, ja …) or 'auto'")
    a = ap.parse_args()
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8", errors="replace")
    import numpy as np
    from faster_whisper import WhisperModel

    r = subprocess.run(["ffmpeg", "-v", "error", "-i", a.src, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                       capture_output=True)
    if r.returncode != 0 or not r.stdout:
        sys.exit("ffmpeg failed: " + r.stderr.decode("utf-8", "replace").strip())
    audio = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768
    model = WhisperModel("large-v3", device="cpu", compute_type="int8", cpu_threads=8)
    segs, info = model.transcribe(audio, language=None if a.lang == "auto" else a.lang, beam_size=5,
                                  word_timestamps=True, vad_filter=False)
    lines = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
              "words": [{"w": w.word.strip(), "s": round(w.start, 2), "e": round(w.end, 2)} for w in (s.words or [])]}
             for s in segs]
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(lines, f, ensure_ascii=False, indent=1)
    for ln in lines:
        print(f"{ln['start']:7.2f}-{ln['end']:7.2f}  {ln['text']}")
    print(f"{len(lines)} lines ({info.language}) -> {a.out}")


if __name__ == "__main__":
    main()
