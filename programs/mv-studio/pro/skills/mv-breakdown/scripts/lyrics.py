"""Timed lyrics of a song/video with faster-whisper large-v3 (CPU int8; GPU cuBLAS is broken on this PC).

  py lyrics.py <audio_or_video> <out.json> [--lang en|th|ja]

Writes [{"start","end","text"}]. Loud mixes hide vocals — Whisper may skip lines or hallucinate in
instrumental parts ("Thanks for watching"); drop lines that are clearly not lyrics.
Used to understand what each section MEANS — quote only short fragments in write-ups.
"""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel

HALLUCINATIONS = ("thanks for watching", "subscribe", "thank you for watching")

ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("out"); ap.add_argument("--lang")
ap.add_argument("--vad", action="store_true", help="VAD drops vocals under loud bands — only for quiet mixes")
a = ap.parse_args()
# vocal-band emphasis: cut bass/kick and cymbal hiss so the singer stands out under a loud band
vocal_eq = "highpass=f=180,lowpass=f=5000,equalizer=f=2500:t=q:w=1.2:g=6,dynaudnorm"
pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", a.src, "-vn", "-ac", "1", "-ar", "16000", "-af", vocal_eq, "-f", "s16le", "-"],
                     capture_output=True, check=True).stdout
audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768
model = WhisperModel("large-v3", device="cpu", compute_type="int8")
segs, info = model.transcribe(audio, language=a.lang, beam_size=5, vad_filter=a.vad, condition_on_previous_text=False)
lines = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()} for s in segs
         if s.text.strip() and not any(h in s.text.lower() for h in HALLUCINATIONS)]
Path(a.out).write_text(json.dumps(lines, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"{len(lines)} lines ({info.language}) -> {a.out}")
