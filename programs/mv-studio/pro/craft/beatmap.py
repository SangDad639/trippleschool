"""Beat map of a song: tempo, beats, downbeats (4/4) and named sections -> beatmap.json.

  py beatmap.py <song.mp3> [<out.json>] [--bpm 120] [--sections <file.json | "0=intro,19.4=verse1,29.1=chorus1">]

  out.json   default work/beatmap.json (folder is created).
  --bpm      start tempo for the tracker (the measured BPM, e.g. from song_analysis.py) — helps it lock on.
  --sections section starts in seconds + names. Either inline "sec=name,…" (optional cut length in beats:
             "29.1=chorus1:2"), or a JSON file: [[start, name, beats_per_cut?], …], [{"start", "name"|"label"}, …],
             or a song_analysis.py song.json ({"sections": [...]} — unnamed sections become s1, s2 …).
             These names are what `clips.py run . section:<name>` selects — use THIS song's real section names.
Writes {"tempo", "beats", "downbeats", "sections": [[start, name, beats_per_cut], …]}.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import processutil as subprocess

import numpy as np

BEATS_PER_BAR = 4
DEFAULT_CUT = 4      # beats per cut when a section doesn't say
MIN_BEATS = 4
SR = 22050


def load_audio(path):
    """Decode with ffmpeg (librosa/soundfile can't open non-ASCII paths on Windows, e.g. Thai folders)."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True)
    if r.returncode != 0 or not r.stdout:
        sys.exit("ffmpeg could not read the song: " + (r.stderr.decode("utf-8", "replace").strip() or "no audio"))
    return np.frombuffer(r.stdout, dtype=np.float32).copy(), SR


def parse_sections(spec):
    if not spec:
        return []
    p = Path(spec)
    if p.suffix.lower() == ".json" or p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("sections") or []
        out = []
        for i, s in enumerate(data, 1):
            if isinstance(s, (list, tuple)):
                out.append([float(s[0]), str(s[1]), int(s[2]) if len(s) > 2 else DEFAULT_CUT])
            else:
                name = s.get("name") or s.get("label") or s.get("section") or f"s{i}"
                out.append([float(s["start"]), str(name), int(s.get("cut", DEFAULT_CUT))])
    else:
        out = []
        for part in filter(None, (x.strip() for x in spec.split(","))):
            t, _, rest = part.partition("=")
            name, _, cut = rest.partition(":")
            if not name:
                sys.exit(f"bad --sections item '{part}' (want sec=name or sec=name:beats)")
            out.append([float(t), name.strip(), int(cut) if cut else DEFAULT_CUT])
    return sorted(out, key=lambda s: s[0])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("song"); ap.add_argument("out", nargs="?", default="work/beatmap.json")
    ap.add_argument("--bpm", type=float, default=120.0); ap.add_argument("--sections")
    a = ap.parse_args()
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8", errors="replace")
    import librosa

    sections = parse_sections(a.sections)
    y, sr = load_audio(a.song)
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, start_bpm=a.bpm, tightness=400, units="time")
    beats = np.asarray(beats, dtype=float)
    tempo = float(np.atleast_1d(tempo)[0]) or a.bpm
    if len(beats) < MIN_BEATS:
        # no usable beat (ambient / silence): fall back to a grid at the given BPM
        print(f"WARNING only {len(beats)} beats found — using a {a.bpm:.0f} BPM grid", file=sys.stderr)
        tempo = a.bpm
        beats = np.arange(0, len(y) / sr, 60 / tempo)
        downbeats = beats[::BEATS_PER_BAR]
    else:
        onset = librosa.onset.onset_strength(y=y, sr=sr)
        strength = np.interp(beats, librosa.times_like(onset, sr=sr), onset)
        # downbeat phase = beat offset (0..3) whose beats are loudest on average
        phase = int(np.argmax([strength[p::BEATS_PER_BAR].mean() for p in range(BEATS_PER_BAR)]))
        downbeats = beats[phase::BEATS_PER_BAR]
    if not sections:
        sections = [[0.0, "song", DEFAULT_CUT]]
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"tempo": round(tempo, 2), "beats": beats.round(3).tolist(),
                               "downbeats": downbeats.round(3).tolist(), "sections": sections}, indent=1), encoding="utf-8")
    print(f"tempo {tempo:.1f} BPM, {len(beats)} beats, {len(sections)} sections "
          f"({', '.join(s[1] for s in sections)}), first downbeats {downbeats[:6].round(2).tolist()} -> {out}")


if __name__ == "__main__":
    main()
