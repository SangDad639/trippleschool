"""Measure a song in detail, and score how close a generated song is to a reference.

  py tools/song_analysis.py analyze <audio_or_video> <out.json>
  py tools/song_analysis.py compare <reference.json> <candidate_audio> [<candidate_audio> ...]
  py tools/song_analysis.py table <reference.json|audio> <take> [<take> ...]   side-by-side rows + 15-s energy sparkline

analyze -> tempo (+ stability), key & mode, time feel, sections with times / energy / brightness / density,
           energy curve, harmonic vs percussive balance, brightness, dynamics, vocal-presence estimate,
           plus a ready-to-edit Suno style line built only from measurements.
compare -> per candidate: similarity 0-100 (tempo, key/mode, energy curve shape, timbre, density) + the
           biggest differences in plain words, so the closest take can be picked automatically.
Analysis only: the reference is never fed to a generator.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import librosa
import numpy as np

SR = 22050
KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Krumhansl-Schmuckler key profiles
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
N_SECTIONS = 8
CURVE_POINTS = 48


def load(path):
    p = Path(path)
    if p.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".m4v"}:
        tmp = Path(tempfile.gettempdir()) / (p.stem + ".analysis.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-vn", "-ac", "1", "-ar", str(SR), str(tmp)], check=True)
        y, _ = librosa.load(str(tmp), sr=SR)
        tmp.unlink(missing_ok=True)
        return y
    y, _ = librosa.load(str(p), sr=SR, mono=True)
    return y


def key_of(chroma_mean):
    best = (-2, "", "")
    for i in range(12):
        for name, prof in (("major", MAJOR), ("minor", MINOR)):
            r = np.corrcoef(np.roll(prof, i), chroma_mean)[0, 1]
            if r > best[0]:
                best = (r, KEYS[i], name)
    return {"key": best[1], "mode": best[2], "confidence": round(float(best[0]), 2)}


def label(v, lo, hi, words):
    return words[0] if v < lo else words[2] if v > hi else words[1]


def analyze(path):
    y = load(path)
    dur = len(y) / SR
    harm, perc = librosa.effects.hpss(y)
    onset_env = librosa.onset.onset_strength(y=y, sr=SR)
    tempo, beats = librosa.beat.beat_track(onset_envelope=onset_env, sr=SR, units="time")
    tempo = float(np.atleast_1d(tempo)[0])
    local = librosa.feature.tempo(onset_envelope=onset_env, sr=SR, aggregate=None)
    tempo_std = float(np.std(local))
    chroma = librosa.feature.chroma_cqt(y=harm, sr=SR)
    key = key_of(chroma.mean(axis=1))
    rms = librosa.feature.rms(y=y)[0]
    cent = librosa.feature.spectral_centroid(y=y, sr=SR)[0]
    flat = librosa.feature.spectral_flatness(y=y)[0]
    mfcc = librosa.feature.mfcc(y=y, sr=SR, n_mfcc=13)
    times = librosa.times_like(rms, sr=SR)
    onsets = librosa.onset.onset_detect(onset_envelope=onset_env, sr=SR, units="time")

    # vocal-ish energy: harmonic energy in 300-3400 Hz relative to total
    S = np.abs(librosa.stft(harm))
    freqs = librosa.fft_frequencies(sr=SR)
    band = (freqs > 300) & (freqs < 3400)
    vocal_ratio = float(S[band].sum() / (S.sum() + 1e-9))

    # sections: agglomerative segmentation on chroma + mfcc
    feats = np.vstack([librosa.util.normalize(chroma, axis=1), librosa.util.normalize(mfcc, axis=1)])
    beat_frames = librosa.time_to_frames(beats, sr=SR) if len(beats) > 16 else None
    if beat_frames is not None:
        feats = librosa.util.sync(feats, beat_frames)
    k = max(2, min(N_SECTIONS, feats.shape[1] // 8))
    bounds = librosa.segment.agglomerative(feats, k)
    bt = (beats[np.clip(bounds, 0, len(beats) - 1)] if beat_frames is not None else librosa.frames_to_time(bounds, sr=SR))
    edges = sorted(set([0.0] + [float(t) for t in bt if t > 1] + [dur]))
    rms_all = float(rms.mean()) + 1e-9
    sections = []
    for a, b in zip(edges, edges[1:]):
        if b - a < 2:
            continue
        m = (times >= a) & (times < b)
        e = float(rms[m].mean() / rms_all) if m.any() else 0
        sections.append({"start": round(a, 1), "end": round(b, 1), "bars": round((b - a) * tempo / 240, 1),
                         "energy": round(e, 2), "energy_word": label(e, 0.75, 1.2, ["เบา", "กลาง", "หนัก"]),
                         "brightness_hz": int(cent[m].mean()) if m.any() else 0,
                         "onsets_per_s": round(float(((onsets >= a) & (onsets < b)).sum() / (b - a)), 1)})

    curve = np.interp(np.linspace(0, dur, CURVE_POINTS), times, rms / (rms.max() + 1e-9))
    # energy per 15 s (the view that found the Forsaken fix): when does it get heavy, does it stay there?
    blocks = np.array([rms[(times >= a) & (times < a + 15)].mean() for a in np.arange(0, dur, 15)])
    blocks = blocks / (blocks.max() + 1e-9)
    win = int(SR / 512 * 2)  # ~2 s smoothing
    smooth = np.convolve(rms, np.ones(win) / win, mode="same") / (rms.max() + 1e-9)
    heavy_idx = np.argmax(smooth > 0.6 * smooth.max())
    heavy_at = float(times[heavy_idx])
    after = smooth[heavy_idx:]
    plateau = float(np.std(after) / (np.mean(after) + 1e-9)) if len(after) else 0.0
    perc_ratio = float(np.mean(np.abs(perc)) / (np.mean(np.abs(harm)) + 1e-9))
    dyn_db = float(20 * np.log10((np.percentile(rms, 95) + 1e-9) / (np.percentile(rms, 10) + 1e-9)))
    bright = float(cent.mean())
    density = float(len(onsets) / dur)
    res = {
        "file": str(path), "duration": round(dur, 1),
        "tempo_bpm": round(tempo, 1), "tempo_stability": label(tempo_std, 3, 10, ["คงที่", "มีเปลี่ยนบ้าง", "เปลี่ยนบ่อย"]),
        "key": key["key"], "mode": key["mode"], "key_confidence": key["confidence"],
        "brightness_hz": int(bright), "brightness_word": label(bright, 1500, 2800, ["ทุ้ม มืด", "กลาง", "สว่าง แหลม"]),
        "percussive_ratio": round(perc_ratio, 2), "drive_word": label(perc_ratio, 0.35, 0.7, ["นุ่ม เน้นเมโลดี้", "สมดุล", "กลองหนัก ดุดัน"]),
        "dynamics_db": round(dyn_db, 1), "dynamics_word": label(dyn_db, 8, 18, ["อัดแน่นเท่ากันตลอด", "มีขึ้นลง", "เบาสุดถึงดังสุด ต่างกันมาก"]),
        "onset_density": round(density, 2), "busy_word": label(density, 2.5, 5, ["โล่ง", "กำลังดี", "แน่นถี่"]),
        "vocal_band_ratio": round(vocal_ratio, 2), "noisiness": round(float(flat.mean()), 3),
        "heavy_at_s": round(heavy_at, 1),
        "after_peak_word": label(plateau, 0.25, 0.45, ["หนักต่อเนื่องเท่ากันตลอด", "มีขึ้นลงบ้าง", "ขึ้นลงเยอะ ไต่จากเบาไปหนัก"]),
        "energy_15s": "".join(" ▁▂▃▄▅▆▇█"[int(round(v * 8))] for v in blocks),
        "sections": sections, "energy_curve": [round(float(v), 3) for v in curve],
        "timbre": [round(float(v), 2) for v in mfcc.mean(axis=1)],
    }
    res["suno_measured"] = (f"{res['tempo_bpm']:.0f} BPM, {res['key']} {res['mode']}, "
                            f"{'driving heavy drums' if perc_ratio > 0.7 else 'balanced rhythm section' if perc_ratio > 0.35 else 'soft melodic arrangement'}, "
                            f"{'dark low-end heavy mix' if bright < 1500 else 'bright crisp mix' if bright > 2800 else 'warm balanced mix'}, "
                            f"{'wide dynamics with quiet verses and explosive peaks' if dyn_db > 18 else 'steady dense energy' if dyn_db < 8 else 'clear build-ups and drops'}")
    return res


def similarity(ref, cand):
    s_tempo = max(0.0, 1 - min(abs(ref["tempo_bpm"] - cand["tempo_bpm"]),
                               abs(ref["tempo_bpm"] - 2 * cand["tempo_bpm"]), abs(2 * ref["tempo_bpm"] - cand["tempo_bpm"])) / 30)
    ki, kj = KEYS.index(ref["key"]), KEYS.index(cand["key"])
    s_key = (1.0 if ki == kj else 0.6 if abs(ki - kj) in (5, 7) else 0.3) * (1.0 if ref["mode"] == cand["mode"] else 0.6)
    a, b = np.array(ref["energy_curve"]), np.array(cand["energy_curve"])
    s_curve = max(0.0, float(np.corrcoef(a, b)[0, 1])) if a.std() and b.std() else 0.5
    ta, tb = np.array(ref["timbre"]), np.array(cand["timbre"])
    s_timbre = max(0.0, 1 - float(np.linalg.norm(ta - tb)) / (np.linalg.norm(ta) + 1e-9))
    s_dense = max(0.0, 1 - abs(ref["onset_density"] - cand["onset_density"]) / max(ref["onset_density"], 1))
    s_drive = max(0.0, 1 - abs(ref["percussive_ratio"] - cand["percussive_ratio"]) / max(ref["percussive_ratio"], 0.2))
    parts = {"จังหวะ (BPM)": s_tempo, "คีย์": s_key, "การไล่อารมณ์ทั้งเพลง": s_curve, "โทนเสียง/เครื่องดนตรี": s_timbre,
             "ความแน่นของโน้ต": s_dense, "ความหนักของกลอง": s_drive}
    weights = {"จังหวะ (BPM)": 0.2, "คีย์": 0.15, "การไล่อารมณ์ทั้งเพลง": 0.2, "โทนเสียง/เครื่องดนตรี": 0.25,
               "ความแน่นของโน้ต": 0.1, "ความหนักของกลอง": 0.1}
    score = round(100 * sum(parts[k] * weights[k] for k in parts))
    worst = sorted(parts.items(), key=lambda kv: kv[1])[:2]
    notes = []
    for name, v in worst:
        if v > 0.8:
            continue
        if name.startswith("จังหวะ"):
            notes.append(f"BPM {cand['tempo_bpm']:.0f} vs ต้นฉบับ {ref['tempo_bpm']:.0f}")
        elif name == "คีย์":
            notes.append(f"คีย์ {cand['key']} {cand['mode']} vs {ref['key']} {ref['mode']}")
        elif name == "ความหนักของกลอง":
            notes.append(f"กลอง{'เบา' if cand['percussive_ratio'] < ref['percussive_ratio'] else 'หนัก'}กว่าต้นฉบับ")
        elif name == "ความแน่นของโน้ต":
            notes.append(f"{'โล่ง' if cand['onset_density'] < ref['onset_density'] else 'แน่น'}กว่าต้นฉบับ")
        else:
            notes.append(f"{name}ต่างจากต้นฉบับ")
    return {"score": score, "parts": {k: round(100 * v) for k, v in parts.items()}, "diff": notes}


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd == "analyze":
        res = analyze(sys.argv[2])
        Path(sys.argv[3]).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({k: res[k] for k in ("duration", "tempo_bpm", "key", "mode", "brightness_word", "drive_word", "dynamics_word", "busy_word")}, ensure_ascii=False))
        print("sections:", " | ".join(f"{s['start']}-{s['end']}s {s['energy_word']}" for s in res["sections"]))
        print("suno:", res["suno_measured"])
    elif cmd == "compare":
        ref = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        out = []
        for c in sys.argv[3:]:
            r = similarity(ref, analyze(c))
            r["file"] = c
            out.append(r)
            print(f"{Path(c).name}: {r['score']}/100  {r['parts']}  {'; '.join(r['diff'])}")
        Path(sys.argv[2]).with_name("compare.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    elif cmd == "table":
        # side-by-side view of the reference and every take — read it like a mixing engineer
        rows = []
        for f in sys.argv[2:]:
            r = json.loads(Path(f).read_text(encoding="utf-8")) if f.endswith(".json") else analyze(f)
            rows.append(r)
            print(f"{Path(r['file']).name[:22]:22s} {r['duration'] / 60:4.1f}m  {r['tempo_bpm']:5.1f} BPM  {r['key']:2s} {r['mode'][:3]}  "
                  f"bright {r['brightness_hz']:5d}  onsets/s {r['onset_density']:4.1f}  heavy@{r['heavy_at_s']:5.1f}s  "
                  f"{r['after_peak_word']:22s} |{r['energy_15s']}|")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
