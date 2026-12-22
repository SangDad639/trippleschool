"""Which instruments play WHEN: split a song into stems (demucs) and describe each section's layers.

  py tools/stems.py layers <audio_or_video> <out.json> [--sections song.json]
      vocals / drums / bass / other per section: how much of the time each plays, and its character
      (dark/bright, sustained/rhythmic, deep sub vs mid bass, sparse vs busy drums) + ready Suno section tags.
  py tools/stems.py compare <ref_layers.json> <take_audio> [<take_audio> ...]
      Same measurement for each take, matched to the reference by relative position in the song; prints the
      instrument score 0-100 and where a take has layers the reference doesn't (or misses ones it has).

Stems are cached next to out.json in stems/<name>_<sha1[:10] of the file>/ (htdemucs on CPU, ~1 min per song),
so a different file with the same name never reuses old stems. Take layers are written next to the reference
as layers_<name>_<sha1[:10]>.json (see layers_path). Analysis only — the reference is never fed to a generator.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import processutil as subprocess

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

import librosa  # noqa: E402
import numpy as np  # noqa: E402

SR = 22050
STEMS = ("vocals", "drums", "bass", "other")
ACTIVE_DB = 18      # a stem is "playing" when within this many dB of its own loud level (95th pct)
SILENT_DB = -45     # ... and above this absolute level
POINTS = 64         # resolution of the activity timeline used to compare songs of different length
NAMES = {"vocals": "ร้อง", "drums": "กลอง", "bass": "เบส", "other": "เครื่องอื่น/ซินธ์"}


def content_id(src):
    """<safe name>_<sha1[:10] of the file bytes>: identifies the CONTENT, not just the file name."""
    h = hashlib.sha1()
    with open(src, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    name = re.sub(r"[^\w.-]+", "_", Path(src).stem).strip("._")[:40] or "audio"
    return f"{name}_{h.hexdigest()[:10]}"


def layers_path(ref_dir, src):
    """Where compare writes a take's layers (shared by stems.py and song_analysis.py)."""
    return Path(ref_dir) / f"layers_{content_id(src)}.json"


def _tail(text, n=15):
    return "\n".join((text or "").strip().splitlines()[-n:])


def separate(src, cache):
    if not Path(src).is_file():
        raise RuntimeError(f"file not found: {src}")
    root = Path(cache) / "stems"
    out = root / content_id(src)
    if all((out / f"{s}.wav").exists() for s in STEMS):
        return out
    root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="_demucs_", dir=root))  # unique per run: parallel runs never collide
    fd, wav_name = tempfile.mkstemp(suffix=".wav", prefix="stems_in_")
    os.close(fd)
    wav = Path(wav_name)
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vn", "-ac", "2", "-ar", "44100", str(wav)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0 or wav.stat().st_size == 0:
            raise RuntimeError(f"could not read audio from {src} (no audio track?)\n{_tail(r.stderr)}")
        r = subprocess.run([sys.executable, "-m", "demucs", "-n", "htdemucs", "-d", "cpu", "-o", str(work), str(wav)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        made = work / "htdemucs" / wav.stem
        if r.returncode != 0 or not all((made / f"{s}.wav").exists() for s in STEMS):
            raise RuntimeError(f"demucs failed (exit {r.returncode}):\n{_tail(r.stderr or r.stdout)}")
        out.mkdir(parents=True, exist_ok=True)
        for s in STEMS:
            (made / f"{s}.wav").replace(out / f"{s}.wav")
        (out / "source.json").write_text(json.dumps({"file": str(src), "size": Path(src).stat().st_size,
                                                     "id": out.name}, ensure_ascii=False), encoding="utf-8")
        return out
    finally:
        wav.unlink(missing_ok=True)
        shutil.rmtree(work, ignore_errors=True)
        legacy = root / "_demucs"
        if legacy.is_dir() and not any(legacy.iterdir()):
            legacy.rmdir()


def stem_frames(path):
    y, _ = librosa.load(str(path), sr=SR, mono=True)
    rms = librosa.feature.rms(y=y)[0]
    db = 20 * np.log10(rms + 1e-9)
    loud = np.percentile(db, 95)
    active = (db > loud - ACTIVE_DB) & (db > SILENT_DB) if loud > SILENT_DB else np.zeros_like(db, bool)
    S = np.abs(librosa.stft(y))
    freqs = librosa.fft_frequencies(sr=SR)
    return {"y": y, "active": active, "times": librosa.times_like(rms, sr=SR), "S": S, "freqs": freqs,
            "cent": librosa.feature.spectral_centroid(S=S, sr=SR)[0],
            "onsets": librosa.onset.onset_detect(y=y, sr=SR, units="time"), "dur": len(y) / SR}


def character(name, f, a, b):
    """Plain words for one stem inside [a, b)."""
    m = (f["times"] >= a) & (f["times"] < b) & f["active"]
    if m.sum() < 3:
        return None
    hits = float(((f["onsets"] >= a) & (f["onsets"] < b)).sum() / max(b - a, 1e-9))
    cent = float(f["cent"][m].mean())
    if name == "bass":
        band = f["S"][:, m]
        sub = float(band[f["freqs"] < 90].sum() / (band.sum() + 1e-9))
        return "deep sub bass / 808" if sub > 0.55 else "mid bass line"
    if name == "drums":
        band = f["S"][:, m]
        low = float(band[f["freqs"] < 150].sum() / (band.sum() + 1e-9))
        busy = "busy" if hits > 5 else "steady" if hits > 2 else "sparse"
        return f"{busy} {'kick-heavy' if low > 0.45 else 'snappy light'} drums"
    if name == "other":
        tone = "dark" if cent < 1500 else "bright" if cent > 3000 else "warm"
        return f"{tone} {'rhythmic plucky synth' if hits > 3 else 'sustained pad/synth'}"
    return f"{'low breathy' if cent < 1800 else 'bright high'} vocal"


def sections_of(dur, sections_file):
    if sections_file:
        secs = json.loads(Path(sections_file).read_text(encoding="utf-8"))["sections"]
        return [(s["start"], s["end"]) for s in secs]
    step = dur / 8
    return [(i * step, (i + 1) * step) for i in range(8)]


def layers(src, out_json, sections_file=None):
    out_json = Path(out_json)
    d = separate(src, out_json.parent)
    frames = {s: stem_frames(d / f"{s}.wav") for s in STEMS}
    dur = frames["vocals"]["dur"]
    rows = []
    for a, b in sections_of(dur, sections_file):
        row = {"start": round(a, 1), "end": round(b, 1), "share": {}, "what": {}}
        for s, f in frames.items():
            m = (f["times"] >= a) & (f["times"] < b)
            row["share"][s] = round(float(f["active"][m].mean()) if m.any() else 0.0, 2)
            w = character(s, f, a, b) if row["share"][s] >= 0.25 else None
            if w:  # only stems that really play get a word, so what / tag / thai always agree
                row["what"][s] = w
        playing = list(row["what"].values())
        missing = [s for s in STEMS if s not in row["what"] and s != "vocals"]
        no_part = f"no {' or '.join('synths/pads' if s == 'other' else s for s in missing)}" if missing else ""
        row["tag"] = "; ".join(p for p in (", ".join(playing), no_part) if p)
        row["thai"] = " + ".join(NAMES[s] for s in row["what"]) or "เงียบ"
        rows.append(row)
    timeline = {s: np.interp(np.linspace(0, dur, POINTS), f["times"], f["active"].astype(float)).round(2).tolist()
                for s, f in frames.items()}
    layer_count = float(np.mean([sum(f["active"][min(i, len(f["active"]) - 1)] for f in frames.values())
                                 for i in range(0, len(frames["vocals"]["active"]), 10)]))
    res = {"file": str(src), "duration": round(dur, 1), "avg_layers": round(layer_count, 2),
           "sparse_word": "โล่ง ทีละไม่กี่ชิ้น" if layer_count < 2.3 else "แน่น หลายชิ้นพร้อมกัน" if layer_count > 3.2 else "กลางๆ",
           "sections": rows, "timeline": timeline}
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def compare_layers(ref, take):
    """0-1 per stem: how alike the on/off pattern is along the song (relative position)."""
    parts, notes = {}, []
    for s in STEMS:
        a, b = np.array(ref["timeline"][s]), np.array(take["timeline"][s])
        parts[s] = float(1 - np.abs(a - b).mean())
        extra, miss = float(np.clip(b - a, 0, 1).mean()), float(np.clip(a - b, 0, 1).mean())
        if extra > 0.2:
            notes.append(f"{NAMES[s]}เล่นเยอะกว่าต้นฉบับ ({extra:.0%} ของเพลง)")
        if miss > 0.2:
            notes.append(f"{NAMES[s]}น้อยกว่าต้นฉบับ ({miss:.0%} ของเพลง)")
    if take["avg_layers"] - ref["avg_layers"] > 0.5:
        notes.append(f"ใส่ของพร้อมกันเฉลี่ย {take['avg_layers']:.1f} ชิ้น vs ต้นฉบับ {ref['avg_layers']:.1f}")
    return round(100 * float(np.mean(list(parts.values())))), {NAMES[k]: round(100 * v) for k, v in parts.items()}, notes


def main():
    try:
        _main()
    except RuntimeError as e:
        sys.exit(f"error: {e}")


def _main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    l = sub.add_parser("layers"); l.add_argument("src"); l.add_argument("out"); l.add_argument("--sections")
    l.add_argument("--analyze", action="store_true", help="measure BPM and sections during stem separation")
    c = sub.add_parser("compare"); c.add_argument("ref"); c.add_argument("takes", nargs="+")
    a = ap.parse_args()
    if a.cmd == "layers":
        if a.analyze:
            if not a.sections:
                ap.error("--analyze requires --sections <output song.json>")
            # Demucs is an independent subprocess. Overlap it with tempo/key analysis.
            with concurrent.futures.ThreadPoolExecutor(1) as pool:
                split = pool.submit(separate, a.src, Path(a.out).parent)
                import song_analysis
                song = song_analysis.analyze(a.src)
                stem_dir = split.result()
            Path(a.sections).write_text(json.dumps(song, ensure_ascii=False, indent=1), encoding="utf-8")
            print(song["suno_measured"])
            directory = Path(a.sections).resolve().parent
            job = directory.parent / "job.json"
            if job.exists() and json.loads(job.read_text(encoding="utf-8-sig")).get("song", {}).get("songForm") == "reference":
                sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
                import songform
                songform.analyze(directory, stem_dir / "vocals.wav")
        r = layers(a.src, a.out, a.sections)
        print(f"avg layers {r['avg_layers']} ({r['sparse_word']})")
        for s in r["sections"]:
            print(f"{s['start']:6.1f}-{s['end']:6.1f}s  {s['thai']:<32} [{s['tag']}]")
    else:
        ref = json.loads(Path(a.ref).read_text(encoding="utf-8"))
        for t in a.takes:
            take = layers(t, layers_path(Path(a.ref).parent, t))
            score, parts, notes = compare_layers(ref, take)
            print(f"{Path(t).name}: เครื่องดนตรี {score}/100  {parts}  {'; '.join(notes) or 'ใกล้เคียง'}")


if __name__ == "__main__":
    main()
