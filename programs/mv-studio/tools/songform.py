"""Estimate recurring sung phrases, independently of changes in volume."""
import json
import re


def recurring(vocal_file):
    import numpy as np
    import soundfile as sf
    from scipy.ndimage import uniform_filter1d

    # Quarter-second pitch spectra. Remove the average voice colour so that
    # two loud passages alone do not count as the same phrase.
    with sf.SoundFile(vocal_file) as audio:
        hop = audio.samplerate // 4
        bins = np.geomspace(85, 2200, 81)
        indices = np.unique(np.round(bins * hop / audio.samplerate).astype(int))
        window = np.hanning(hop)
        rows = []
        for block in audio.blocks(blocksize=hop, dtype="float32", always_2d=True):
            if len(block) == hop:
                spec = np.abs(np.fft.rfft(block.mean(axis=1) * window))
                rows.append(np.add.reduceat(spec[:indices[-1]+1], indices)[:-1])
    if len(rows) < 96:
        return []
    x = np.sqrt(rows)
    level = np.linalg.norm(x, axis=1)
    active = level > max(0.001, np.percentile(level, 95) * .27)
    if active.sum() < 32:
        return []
    x /= np.maximum(level[:, None], 1e-7)
    x -= x[active].mean(axis=0)
    x[~active] = 0
    x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-7)
    similarity = x @ x.T
    # Look for matching eight-second passages separated by at least 16s.
    candidates = []
    for offset in range(64, len(rows)-31):
        scores = uniform_filter1d(similarity.diagonal(offset), 32, mode="constant")
        center = int(scores[16:len(scores)-15].argmax()) + 16
        if (scores[center] >= .28 and active[center-16:center+16].sum() >= 18
                and active[center-16+offset:center+16+offset].sum() >= 18):
            candidates.append((float(scores[center]), center-16, center-16+offset))
    hits = []
    for score, a, b in sorted(candidates, reverse=True):
        if any(abs(a-u) < 32 and abs(b-v) < 32 for u, v in hits):
            continue
        hits.append((a, b))
        if len(hits) == 8:
            break
    return [[a/4, b/4] for a, b in hits]


def repeat_chain(pairs):
    """Estimate repeated entries from overlapping matches, allowing a shifted window."""
    best = []
    for a, b in pairs:
        starts = [a, b]
        for u, v in pairs:
            for x, y in ((u, v), (v, u)):
                nearest = min(starts, key=lambda t: abs(t-x))
                if abs(nearest-x) <= 4 and all(abs(t-y) > 15 for t in starts):
                    starts.append(round(y + nearest-x, 2))
        if len(starts) > len(best):
            best = sorted(starts)
    return best


def analyze(directory, vocal_file):
    pairs = recurring(vocal_file)
    data = {"windowSeconds": 8, "possibleRepeats": pairs, "recurringPhrase": repeat_chain(pairs)}
    (directory / "form.json").write_text(json.dumps(data, indent=2), encoding="utf8")
    print("ช่วงเสียงร้องที่อาจซ้ำกัน (วินาที) ตรวจท่อนจริงก่อนแต่ง", pairs or "ยังไม่พบคู่ที่ชัดเจน")


def prepare(project, lyrics, target, style):
    song = json.loads((project / "job.json").read_text(encoding="utf-8-sig")).get("song") or {}
    if song.get("songForm") != "reference" or song.get("mode") != "new":
        return style
    path = project / "reference/form.json"
    pairs = json.loads(path.read_text(encoding="utf8"))["possibleRepeats"] if path.exists() else []
    if pairs:
        print("ท่อนซ้ำโดยประมาณจากเสียงร้อง", pairs)
    chain = repeat_chain(pairs)
    # Similar passages may include verses or ad-libs. Do not add extra
    # choruses solely because the recording contains many matches.
    required = 2 if len(chain) == 2 else 3
    if target < 150:
        required = 2
    if not (song.get("lyrics") or "").strip() and target >= 60:
        hooks = {}
        intervening = 0
        sections = re.split(r"\[([^\]]+)\]", lyrics)
        before_hook = sum(bool(s.strip()) for s in sections[0].splitlines())
        for label, body in zip(sections[1::2], sections[2::2]):
            if re.match(r"(?i)^\s*(?:final\s+)?(?:chorus|hook|ฮุก|ท่อนฮุก)(?![a-z])", label):
                lines = [re.sub(r"[\s.,!?]+", "", s) for s in body.splitlines() if s.strip()]
                if lines:
                    hooks.setdefault(tuple(lines), []).append(intervening)
            elif body.strip():
                intervening += 1
                if not hooks:
                    before_hook += sum(bool(s.strip()) for s in body.splitlines())
        if before_hook > 12:
            raise SystemExit("ก่อนฮุกแรกมีเนื้อร้องเกิน 12 บรรทัด ย่อท่อนเล่าก่อนสร้างเพลง")
        if not any(1 <= len(h) <= 4 and len(entries) >= required
                   and (target < 120 or len(set(entries)) >= 2) for h, entries in hooks.items()):
            raise SystemExit(f"เขียน [Chorus] 1–4 บรรทัด ซ้ำคำเดิมอย่างน้อย {required} รอบ "
                             "ให้ฮุกกลับมาหลังท่อนอื่น ตรวจโครงเพลงกับเสียงอ้างอิงก่อนส่ง")
    direction = ("Repeat the exact hook melody and phrasing on every chorus. Reuse verse melody. "
                 "Short intro, first hook in first third, brief bridge, clear ending. ")
    if chain and not song.get("lyrics") and target >= 60:
        direction += f"Bring the same vocal refrain back across {required} chorus sections. "
    return (direction + style)[:1000]
