"""Shot map: new match projects cover the complete reference timeline in order.
For legacy projects only, map by section as described below.

  <PY> shotmap.py <project_dir>

Needs reference/shots.json with "look" per shot (mv-breakdown Step 2) and clips/clips.json (clips.py plan).
Writes clips/_shotmap.json ({clip id: [ref shot numbers]}) and clips/_shotmap.txt (readable, one block per clip:
size · angle · lens feel · camera move · what the performers do). Matching is by section KIND (intro / verse / pre /
chorus / bridge / break / outro, same occurrence when the reference has it) and relative position inside that
section; anything else falls back to the same relative position in the whole song.
Use it as a guide for shot sizes, moves and rhythm; the story beat and the singing rule decide each shot (PRO.md).
"""
import json
import math
import re
import sys
from pathlib import Path

KINDS = [("intro", "intro"), ("pre", "pre"), ("verse", "verse"), ("bridge", "bridge"), ("outro", "outro"),
         ("break", "break"), ("dance", "break"), ("solo", "break"), ("hook", "chorus"), ("chorus", "chorus")]
LENS_MM = {"wide": "18-24mm", "normal": "35-50mm", "tele": "85mm+"}
ANGLES = {"eye": "eye-level", "low": "low-angle", "high": "high-angle", "rear": "rear angle"}
FOCAL = {"wide": "20mm", "normal": "40mm", "tele": "85mm"}
FIELDS = ("size", "angle", "lens_feel", "move", "subject_action", "blocking", "light",
          "location", "props", "wardrobe", "transition")


def timeline(d, total):
    """Map source edges once, keeping adjacent shots on the same output frame boundary."""
    file = d / "reference/shots.json"
    if not file.exists():
        raise ValueError("แกะ MV ให้ครบทุกช็อตลง reference/shots.json ก่อนวางคลิป")
    shots = json.loads(file.read_text(encoding="utf-8-sig"))
    if not shots:
        raise ValueError("ไม่พบช็อตต้นฉบับ")
    stats = d / "reference/stats.json"
    if stats.exists():
        info = json.loads(stats.read_text(encoding="utf-8-sig"))
        if info["shots"] != len(shots) or abs(info["duration"] - shots[-1]["end"]) > .1:
            raise ValueError("ช็อตไม่ครบตาม reference/stats.json")
    previous = 0
    for n, shot in enumerate(shots, 1):
        if (shot["n"] != n or not math.isfinite(shot["end"]) or
                not abs(shot["start"] - previous) <= .02 or not shot["end"] > shot["start"]):
            raise ValueError(f"ตรวจลำดับและเวลา ref #{n}")
        previous = shot["end"]
        look = shot.get("look") or {}
        missing = [k for k in FIELDS if not isinstance(look.get(k), str) or not look[k].strip()]
        if missing:
            raise ValueError(f"ref #{n} ขาดข้อมูล " + ", ".join(missing))
        if look["lens_feel"] not in FOCAL:
            raise ValueError(f"ref #{n} lens_feel ต้องเป็น wide, normal หรือ tele")
    scale = total / shots[-1]["end"]
    start = 0
    for shot in shots:
        end = round(shot["end"] * scale, 3)
        if round(end * 24) <= round(start * 24):
            raise ValueError(f"ref #{shot['n']} สั้นกว่าหนึ่งเฟรม เลือกความยาวที่มากขึ้น")
        shot["start"], shot["end"] = start, end
        start = end
    return shots


def bounds(shots, limit):
    """Batch calls at real cuts. Only a shot longer than a call needs a continuation."""
    edges = [0.0]
    for shot in shots:
        start, end = shot["start"], shot["end"]
        if end - edges[-1] > limit and start > edges[-1]:
            edges.append(start)
        count = math.ceil(round(end - start, 3) / limit)
        edges.extend(round(start + (end - start) * i / count, 3) for i in range(1, count))
    return edges + [shots[-1]["end"]]


def cues(clip, shots, handle):
    """Output time is local to Audio1, including the opening trim."""
    a, b = clip["start"], clip["end"]
    origin = max(a - handle, 0)
    rows = []
    for s in shots:
        if s["start"] >= b or s["end"] <= a:
            continue
        lk = s["look"]
        angle = ANGLES.get(lk["angle"], lk["angle"])
        lens = lk.get("lens_mm") or FOCAL[lk["lens_feel"]]
        t0, t1 = max(a, s["start"]) - origin, min(b, s["end"]) - origin
        prefix = (f"[{t0:.3f}-{t1:.3f}s] Shot {len(rows)+1} (ref #{s['n']}; "
                  f"{lk['size']}, {angle}, {lens}, {lk['move']}):")
        detail = {k: lk[k] for k in FIELDS[4:]}
        if s["start"] < a:
            detail["transition"] = "continue same take, no cut"
        rows.append((s["n"], prefix, " | ".join(f"{k}: {v}" for k, v in detail.items())))
    return rows


def write_match(d, cj, shots):
    mapping, lines = {}, []
    for c in cj["clips"]:
        rows = cues(c, shots, cj["handle"])
        mapping[c["id"]] = [n for n, _, _ in rows]
        lines.append(f"\n{c['id']} [{c['start']:.3f}-{c['end']:.3f}s]")
        lines.extend(f"{prefix} {details}" for _, prefix, details in rows)
    (d / "clips/_shotmap.json").write_text(json.dumps(mapping, indent=1), encoding="utf-8")
    (d / "clips/_shotmap.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(shots)} source shots → {len(mapping)} clips, full timeline → clips/_shotmap.txt")


def kind(section):
    s = str(section or "").lower()
    for key, k in KINDS:
        if key in s:
            return k
    return "other"


def runs(items, start_key, end_key, sec_key):
    """Consecutive items with the same section -> [(kind, start, end)] in song order."""
    out = []
    for it in items:
        k = kind(it.get(sec_key) if sec_key else None)
        if out and out[-1][0] == k and abs(out[-1][2] - it[start_key]) < 0.5:
            out[-1] = (k, out[-1][1], it[end_key])
        else:
            out.append((k, it[start_key], it[end_key]))
    return out


def ref_window(clip, ours, refs, ref_total, song_total):
    """Map the clip's [start, end) onto reference time."""
    if clip.get("kind") == "part":  # a 45-s part spans several sections: same stretch of the song, proportionally
        scale = ref_total / max(song_total, 1e-6)
        return clip["start"] * scale, clip["end"] * scale
    k = kind(clip.get("section"))
    mine = [r for r in ours if r[0] == k]
    theirs = [r for r in refs if r[0] == k]
    for i, r in enumerate(mine):
        if r[1] - 0.01 <= clip["start"] < r[2] + 0.01 and theirs:
            t = theirs[min(i, len(theirs) - 1)]
            span = max(r[2] - r[1], 1e-6)
            f0, f1 = (clip["start"] - r[1]) / span, (clip["end"] - r[1]) / span
            return t[1] + f0 * (t[2] - t[1]), t[1] + f1 * (t[2] - t[1])
    scale = ref_total / max(song_total, 1e-6)
    return clip["start"] * scale, clip["end"] * scale


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    d = Path(sys.argv[1]).resolve()
    job = d / "job.json"
    if job.exists() and json.loads(job.read_text(encoding="utf-8-sig")).get("song", {}).get("referenceMode") == "match":
        cj = json.loads((d / "clips/clips.json").read_text(encoding="utf-8-sig"))
        write_match(d, cj, timeline(d, cj["total"]))
        return
    shots = json.loads((d / "reference" / "shots.json").read_text(encoding="utf-8"))
    looked = [s for s in shots if s.get("look")]
    if len(looked) < len(shots) * 0.8:
        sys.exit("reference/shots.json has no 'look' for most shots — do mv-breakdown Step 2 first (never skip it)")
    cj = json.loads((d / "clips" / "clips.json").read_text(encoding="utf-8"))
    clips = cj["clips"]
    for s in shots:
        s["section"] = (s.get("look") or {}).get("section")
    refs = runs(shots, "start", "end", "section")
    ours = runs(clips, "start", "end", "section")
    ref_total, song_total = shots[-1]["end"], clips[-1]["end"]
    mapping, lines = {}, []
    for c in clips:
        a, b = ref_window(c, ours, refs, ref_total, song_total)
        picked = [s for s in shots if s["start"] < b and s["end"] > a] or [min(shots, key=lambda s: abs(s["start"] - a))]
        mapping[c["id"]] = [s["n"] for s in picked]
        lines.append(f"{c['id']} [{c['start']:.1f}-{c['end']:.1f}s · {c.get('section', '')}] -> reference {a:.1f}-{b:.1f}s")
        for s in picked:
            lk = s.get("look") or {}
            lines.append(f"   ref #{s['n']} ({s['dur']:.1f}s): {lk.get('size', '?')} · {lk.get('angle', '?')} · "
                         f"{lk.get('lens_feel', '?')} ({LENS_MM.get(lk.get('lens_feel'), '?')}) · {lk.get('move', '?')} · "
                         f"{lk.get('subject_action', '')}")
    (d / "clips" / "_shotmap.json").write_text(json.dumps(mapping, indent=1), encoding="utf-8")
    (d / "clips" / "_shotmap.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(clips)} clips mapped to {sum(len(v) for v in mapping.values())} reference shots -> clips/_shotmap.txt")


if __name__ == "__main__":
    main()
