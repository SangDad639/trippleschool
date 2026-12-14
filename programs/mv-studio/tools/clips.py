"""Clip-per-lyric-line video: plan small clips, generate each with only its own references, assemble.

  py tools/clips.py plan <project_dir> [--min 2.5] [--max 10] [--bars 4] [--force]
      song/lyrics_words.json (Suno words) or song/lines.json ([{start,end,text}]) [+ work/beatmap.json]
      -> clips/clips.json. One clip per sung line, instrumental stretches cut every --bars bars; sections
      come from Suno's [Verse]/[Chorus] tags. Claude then fills each clip's "chars" and "location" and
      writes clips/<id>.txt (with left/right blocking).
  py tools/clips.py run <project_dir> <id ...|all|todo|section:<name>> [--res 480P] [--parallel 4] [--dry]
      Builds one HappyWan request per clip: refs = its characters and its location (numbered Image1..N
      automatically, with each ref's .txt description), clips/_header.txt, then clips/<id>.txt.
      Audio = that slice of the song plus HANDLE seconds each side. Old takes go to clips/old/.
  py tools/clips.py assemble <project_dir> [--out final/mv_raw.mp4]
      Trims the handles, joins all clips on the song timeline and lays the original song on top.

Reference files (each image may have a same-name .txt description): design/cast/<name>.jpg, design/locations/<name>.jpg
"""
import argparse
import concurrent.futures
import json
import math
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kie  # noqa: E402

HANDLE = 0.3          # extra seconds generated before/after each clip, trimmed when assembling
MIN_CALL = 2          # HappyWan accepts 2-45 s per call
MAX_CALL = 45
MAX_REFS = 10         # reference images per call
RATE = {"480P": 10, "720P": 20, "1080P": 40}  # credits per second
REF_DIRS = {"chars": "design/cast", "location": "design/locations", "props": "design/props"}
IS_PRO = (Path(__file__).resolve().parent.parent / "pro" / "PRO.md").exists()
REF_KIND = {"chars": "character", "props": "prop",
            "location": "location (4-view grid: front / right / back / left from one spot)" if IS_PRO else "location"}
LOCK = threading.Lock()


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p, data):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(p).with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout
    return float(out or 0)


# ---------- plan ----------

SECTION_WORDS = re.compile(r"^(intro|verse|pre-?\s?chorus|post-?\s?chorus|chorus|hook|refrain|bridge|break(down)?|"
                           r"drop|build|interlude|instrumental|solo|guitar solo|outro|ending)\b", re.I)


def section_name(tag):
    """'[Chorus 2 - 16 bars, explosive]' -> 'Chorus 2'; style-only tags like '[Whisper]' -> '' (keep the section)."""
    name = re.split(r"\s+-\s+|,|:", tag, maxsplit=1)[0].strip()
    return name if SECTION_WORDS.match(name) else ""


def lines_from_words(words):
    """Suno aligned words -> [{start,end,text,section}]. '[Tag ...]' spans (may cover several words) are skipped
    but remembered as the section of the lines after them, '\n' ends a line, and lines Suno squeezed into
    almost no time (not actually sung) are dropped."""
    lines, cur, in_tag, tag, section = [], [], False, "", ""
    for w in words:
        text = ""
        for ch in w["word"]:
            if ch == "[":
                in_tag, tag = True, ""
            elif ch == "]":
                in_tag = False
                section = section_name(tag) or section
            elif in_tag:
                tag += ch
            elif ch == "\n":
                if text.strip():
                    cur.append({"t": text, "start": w["start"], "end": w["end"]})
                text = ""
                if cur:
                    lines.append((cur, section)); cur = []
            else:
                text += ch
        if text.strip():
            cur.append({"t": text, "start": w["start"], "end": w["end"]})
    if cur:
        lines.append((cur, section))
    out = []
    for ws, sec in lines:
        line = {"start": ws[0]["start"], "end": ws[-1]["end"], "section": sec,
                "text": " ".join("".join(x["t"] for x in ws).split())}
        if line["text"] and (line["end"] - line["start"]) / len(ws) >= SUNG_MIN:
            out.append(line)
    return out


SUNG_MIN = 0.08  # average seconds per word; below this Suno did not really sing the line
NO_BEAT_BAR = 2.0  # seconds treated as one "bar" when there is no beat map (instrumental clip = --bars x this)


def section_at(t, sections):
    name = sections[0][1] if sections else ""
    for start, n, *_ in sections:
        if start <= t + 0.5:
            name = n
    return name


def snap(t, beats, tol=0.4):
    near = min(beats, key=lambda b: abs(b - t)) if beats else t
    return round(near if abs(near - t) <= tol else t, 3)


def plan(a):
    d = Path(a.project)
    out = d / "clips" / "clips.json"
    if out.exists() and not a.force:
        sys.exit(f"{out} exists — pass --force to re-plan (clears per-clip chars/location/props)")
    song = d / "song" / "song.mp3"
    total = duration(song)
    if (d / "song" / "lines.json").exists():
        lines = load(d / "song" / "lines.json")
    else:
        lines = lines_from_words(load(d / "song" / "lyrics_words.json"))
    bm_path = d / "work" / "beatmap.json"
    if bm_path.exists():
        bm = load(bm_path)
        beats, downs = bm["beats"], bm.get("downbeats") or bm["beats"][::4]
        bar = 60 / bm["tempo"] * 4
        sections = bm.get("sections") or []
    else:  # free edition: no beat map — cuts follow the sung lines, sections come from the lyric tags
        beats, downs, bar, sections = [], [], NO_BEAT_BAR, []
    for ln in lines:
        ln.setdefault("section", "")

    # cut points: each sung line starts a clip; long silences get bar-sized instrumental clips
    cuts = [(0.0, "inst", "", "Intro")]
    for i, ln in enumerate(lines):
        start = snap(max(0.0, ln["start"] - 0.15), beats)
        prev_end = cuts[-1][0]
        if start - prev_end > a.max:  # instrumental stretch before this line
            last_line_end = snap(lines[i - 1]["end"] + bar / 4, beats) if i else prev_end
            t = max(last_line_end, prev_end + a.min) if i else prev_end
            if i and t < start - a.min:
                cuts.append((t, "inst", "", ln["section"]))
            step = a.bars * bar
            t = cuts[-1][0] + step
            while t < start - a.min:
                cuts.append((snap(t, downs, tol=bar / 2), "inst", "", cuts[-1][3]))
                t += step
        if start - cuts[-1][0] < a.min and cuts[-1][1] == "vocal":  # too short: join with previous line
            c = cuts[-1]
            cuts[-1] = (c[0], "vocal", c[2] + " / " + ln["text"], c[3])
            continue
        if start - cuts[-1][0] < a.min:
            cuts[-1] = (cuts[-1][0], "vocal", ln["text"], ln["section"])
            continue
        cuts.append((start, "vocal", ln["text"], ln["section"]))
    # tail after the last line: close the sung clip one beat after the line, then bar-sized clips
    if lines:
        t = snap(lines[-1]["end"] + bar / 4, beats)
        if t - cuts[-1][0] >= a.min and total - t >= a.min:
            cuts.append((t, "inst", "", "Outro"))
    t = cuts[-1][0] + a.bars * bar if cuts[-1][1] == "inst" else cuts[-1][0] + a.max
    while t < total - a.min:
        t = snap(t, downs, tol=bar / 2)
        cuts.append((t, "inst", "", "Outro"))
        t += a.bars * bar

    clips = []
    for i, (start, kind, line, section) in enumerate(cuts):
        end = cuts[i + 1][0] if i + 1 < len(cuts) else round(total, 3)
        clips.append({"id": f"c{i + 1:02d}", "start": start, "end": end, "dur": round(end - start, 3),
                      "section": section, "kind": kind, "line": line,
                      "chars": [], "location": "", "props": [], "state": "todo", "version": 0})
    # split anything still longer than --max at the beat nearest its middle
    i = 0
    while i < len(clips):
        c = clips[i]
        if c["dur"] > a.max:
            mid = snap(c["start"] + c["dur"] / 2, beats, tol=1)
            second = dict(c, start=mid, dur=round(c["end"] - mid, 3), line=c["line"] and c["line"] + " (ต่อ)")
            c.update(end=mid, dur=round(mid - c["start"], 3))
            clips.insert(i + 1, second)
            continue
        i += 1
    for n, c in enumerate(clips, 1):
        c["id"] = f"c{n:02d}"
        if sections:
            c["section"] = section_at(c["start"] + c["dur"] / 2, sections)
    save(out, {"song": "song/song.mp3", "handle": HANDLE, "total": round(total, 3), "clips": clips})
    for c in clips:
        print(f"{c['id']}  {c['start']:6.2f}-{c['end']:6.2f}  {c['dur']:5.2f}s  {c['section']:<14} {c['line'][:60]}")
    print(f"{len(clips)} clips -> {out}")


# ---------- run ----------

def refs_for(d, clip):
    """[(path, description)] in prompt order: characters, location grid, props."""
    out = []
    for key in ("chars", "location", "props"):
        names = clip.get(key) or []
        for name in [names] if isinstance(names, str) else names:
            if not name:
                continue
            p = next((q for q in (d / REF_DIRS[key]).glob(f"{name}.*") if q.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")), None)
            if not p:
                sys.exit(f"{clip['id']}: missing {REF_DIRS[key]}/{name}.jpg")
            txt = p.with_suffix(".txt")
            kind = REF_KIND[key]
            out.append((p, kind, name, txt.read_text(encoding="utf-8").strip() if txt.exists() else ""))
    if len(out) > MAX_REFS:
        sys.exit(f"{clip['id']}: {len(out)} reference images (max {MAX_REFS})")
    return out


def build(d, clip, res, uploads):
    refs = refs_for(d, clip)
    head = max(0.0, clip["start"] - HANDLE)
    tail = clip["end"] + HANDLE
    secs = min(MAX_CALL, max(MIN_CALL, math.ceil(tail - head)))
    audio = d / "clips" / "audio" / f"{clip['id']}.mp3"
    audio.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{head:.3f}", "-t", f"{secs:.3f}", "-i", str(d / "song" / "song.mp3"),
                    "-c:a", "libmp3lame", "-b:a", "192k", str(audio)], check=True)
    ref_lines = [f"Image{i} is {name.upper()} — the {kind}. {desc}".strip() for i, (_, kind, name, desc) in enumerate(refs, 1)]
    if refs:
        ref_lines.append("Keep every face, outfit, location layout and prop identical to its reference image.")
    header = (d / "clips" / "_header.txt").read_text(encoding="utf-8").strip() if (d / "clips" / "_header.txt").exists() else ""
    body_txt = (d / "clips" / f"{clip['id']}.txt").read_text(encoding="utf-8").strip()
    prompt = "\n".join(x for x in [f"A {secs}-second clip of a music video. Audio1 is the song for exactly this clip.",
                                   *ref_lines, header, body_txt] if x)
    urls = []
    for p, *_ in refs:
        with LOCK:
            if p not in uploads:
                uploads[p] = kie.upload(p)
        urls.append(uploads[p])
    return {"model": "happywan/video", "input": {
        "prompt": prompt, "reference_image_urls": urls, "reference_audio_urls": [kie.upload(audio)],
        "reference_task_type": "reference", "resolution": res, "aspect_ratio": "16:9",
        "duration": secs, "audio": True}}, head, secs


def set_clip(d, cid, **kw):
    """Update the clip in clips.json and mirror the list into status.json for the UI timeline."""
    with LOCK:
        cj = load(d / "clips" / "clips.json")
        for c in cj["clips"]:
            if c["id"] == cid:
                c.update(kw)
        save(d / "clips" / "clips.json", cj)
        sf = d / "status.json"
        if sf.exists():
            st = load(sf)
            pid = d.name
            st["clips"] = [{k: c[k] for k in ("id", "start", "end", "section", "kind", "line", "state", "version")}
                           | ({"url": f"/projects/{pid}/clips/{c['id']}.mp4?v={c['version']}"} if c["version"] else {})
                           for c in cj["clips"]]
            if kw.get("credits"):
                st["creditsUsed"] = round(st.get("creditsUsed", 0) + kw["credits"], 2)
            save(sf, st)


def run_one(d, clip, res, uploads):
    cid = clip["id"]
    try:
        set_clip(d, cid, state="run")
        body, head, secs = build(d, clip, res, uploads)
        req = d / "req" / f"clip_{cid}.json"
        save(req, body)
        res_ = kie.request("POST", f"{kie.API}/jobs/createTask", body)
        if res_.get("code") != 200:
            raise RuntimeError(f"createTask: {res_.get('msg') or res_}")
        tid = res_["data"]["taskId"]
        deadline = time.time() + kie.TIMEOUT_SECONDS
        while time.time() < deadline:
            data = kie.request("GET", f"{kie.API}/jobs/recordInfo?taskId={tid}")["data"]
            if data["state"] == "success":
                break
            if data["state"] == "fail":
                raise RuntimeError(f"{data.get('failCode')} {data.get('failMsg')}")
            time.sleep(kie.POLL_SECONDS)
        else:
            raise RuntimeError("timeout")
        url = json.loads(data["resultJson"])["resultUrls"][0]
        dest = d / "clips" / f"{cid}.mp4"
        if dest.exists():  # keep every earlier take
            old = d / "clips" / "old"
            old.mkdir(exist_ok=True)
            shutil.move(dest, old / f"{cid}_v{clip['version']}.mp4")
        urllib.request.urlretrieve(url, dest)
        credits = float(data.get("creditsConsumed") or 0)
        set_clip(d, cid, state="done", version=clip["version"] + 1, head=round(clip["start"] - head, 3),
                 credits=credits, task=tid)
        print(f"{cid} done ({secs}s, {credits} credits)", flush=True)
    except Exception as e:  # one bad clip must not stop the others
        set_clip(d, cid, state="error", error=str(e)[:200])
        print(f"{cid} ERROR {e}", flush=True)


def pick(clips, sel):
    if sel == ["all"]:
        return clips
    if sel == ["todo"]:
        return [c for c in clips if c["state"] in ("todo", "error")]
    if len(sel) == 1 and sel[0].startswith("section:"):
        name = sel[0].split(":", 1)[1].lower()
        return [c for c in clips if c["section"].lower() == name]
    ids = set(sel)
    return [c for c in clips if c["id"] in ids]


def run(a):
    d = Path(a.project)
    chosen = pick(load(d / "clips" / "clips.json")["clips"], a.ids)
    if not chosen:
        sys.exit("no clips selected")
    missing = [c["id"] for c in chosen if not (d / "clips" / f"{c['id']}.txt").exists()]
    if missing:
        sys.exit(f"write the shot text first: clips/{missing[0]}.txt (missing for {', '.join(missing)})")
    secs = sum(min(MAX_CALL, max(MIN_CALL, math.ceil(c["end"] + HANDLE - max(0, c["start"] - HANDLE)))) for c in chosen)
    print(f"{len(chosen)} clips, {secs}s at {a.res} ≈ {secs * RATE[a.res]} credits")
    if a.dry:
        for c in chosen:
            refs = refs_for(d, c)
            print(f"  {c['id']} refs: {', '.join(f'{k}:{n}' for _, k, n, _ in refs) or '-'}")
        return
    uploads = {}
    with concurrent.futures.ThreadPoolExecutor(a.parallel) as pool:
        list(pool.map(lambda c: run_one(d, c, a.res, uploads), chosen))


# ---------- assemble ----------

def assemble(a):
    d = Path(a.project)
    cj = load(d / "clips" / "clips.json")
    tmp = d / "clips" / "trim"
    tmp.mkdir(exist_ok=True)
    parts = []
    for c in cj["clips"]:
        src = d / "clips" / f"{c['id']}.mp4"
        dst = tmp / f"{c['id']}.ts"
        if src.exists():
            cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{c.get('head', 0):.3f}", "-i", str(src), "-t", f"{c['dur']:.3f}"]
        else:
            print(f"WARNING {c['id']} missing — black filler")
            cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=black:s=1280x720:r=24", "-t", f"{c['dur']:.3f}"]
        subprocess.run(cmd + ["-an", "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,fps=24,setsar=1",
                              "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-f", "mpegts", str(dst)], check=True)
        parts.append(dst)
    out = d / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", "concat:" + "|".join(str(p) for p in parts), "-i", str(d / cj["song"]),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-shortest",
                    "-movflags", "+faststart", str(out)], check=True)
    print(f"{len(parts)} clips -> {out} ({duration(out):.2f}s, song {cj['total']}s)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("project"); p.add_argument("--min", type=float, default=2.5)
    p.add_argument("--max", type=float, default=10); p.add_argument("--bars", type=int, default=4); p.add_argument("--force", action="store_true")
    r = sub.add_parser("run"); r.add_argument("project"); r.add_argument("ids", nargs="+")
    r.add_argument("--res", default="480P", choices=list(RATE)); r.add_argument("--parallel", type=int, default=4); r.add_argument("--dry", action="store_true")
    s = sub.add_parser("assemble"); s.add_argument("project"); s.add_argument("--out", default="final/mv_raw.mp4")
    a = ap.parse_args()
    {"plan": plan, "run": run, "assemble": assemble}[a.cmd](a)
