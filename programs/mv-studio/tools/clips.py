"""Clip-per-lyric-line video: plan small clips, generate each with only its own references, assemble.

  py tools/clips.py plan <project_dir> [--min 2.5] [--max 10] [--bars 4] [--force]
      song/lyrics_words.json (Suno words) or reference-free song/lines.json ([{start,end,text}]) +
      work/beatmap.json (beats, downbeats) -> clips/clips.json. One clip per sung line, instrumental
      stretches cut every --bars bars, all cuts snapped to beats. Without work/beatmap.json
      cuts follow the sung lines and a "bar" is NO_BEAT_BAR seconds. --max is clamped to 2..44.4 s (HappyWan
      takes at most 45 s per call incl. handles); clips under 1 s are merged into a neighbour.
      Claude then fills each clip's "chars", "location", "props" and writes clips/<id>.txt (shots with
      left/right blocking).
  py tools/clips.py run <project_dir> <id ...|all|todo|section:<name>> [--res 480P] [--parallel 0=all] [--dry]
                        [--redo] [--over-cap] [--force] [--resend]
      Builds one HappyWan request per clip: refs = its characters, its location grid, its props (numbered
      Image1..N automatically, with each ref's .txt description), clips/_header.txt (world + style), then
      clips/<id>.txt. Audio = that slice of the song plus HANDLE seconds each side. Old takes go to clips/old/.
      Never pays twice: clips already done (or running in another live process) are skipped unless --redo;
      `todo` = todo + error clips (+ stale "run" clips). A clip with a saved KIE task id that is not done
      resumes polling that task; a new task is created only if KIE reports it failed, or with --redo.
      Refuses (exit 2) when creditsUsed + held by unfinished clips + estimate > job.json budget.capCredits, unless
      --over-cap. Refuses when the new clips cost more than the confirmed price: the user must confirm again.
      A clip whose request got no answer may already be billed: it is skipped until `adopt` or --resend.
      Clips whose shots are all locked in the timeline (tools/timeline.py) are not remade.
      Refuses prompts that broke before: sung words on wide/back shots, per-shot mouth boilerplate, too few shots
      for a 45-s part, sides that contradict the facing, a _continuity.txt that bans story events (--force skips).
  py tools/clips.py reshoot <project_dir> <r01> [--resend]
      Make one reshoot the user ordered and agreed to in the page (tools/reshoot.py). Edit clips/r01.txt first.
  py tools/clips.py adopt <project_dir> <id> <task id>
      Take over a task found in the KIE history for a clip that got no answer; `run` then collects it for free.
  py tools/clips.py assemble <project_dir> [--out final/mv_raw.mp4]
      Trims the handles, joins all clips on the song timeline (frame-exact, short clips padded with their
      last frame) and lays the original song on top. Follows edit/timeline.json when the cut was edited.

Reference files (each image may have a same-name .txt description):
  design/cast/<name>.jpg   design/locations/<name>.jpg (4-view grid)   design/props/<name>.jpg
"""
import argparse
import concurrent.futures
import json
import math
import os
import re
import shutil
import processutil as subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kie  # noqa: E402
import statusio  # noqa: E402
import vocal_sync
import reviews
import dressing
import entitlement
import reshoot
import spend
import stills
import timeline
import hashlib

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Thai lyrics on a cp874/cp1252 console
except (AttributeError, ValueError):
    pass

HANDLE = 0.3          # extra seconds generated before/after each clip, trimmed when assembling
MIN_CALL = 2          # HappyWan accepts 2-45 s per call
MAX_CALL = 45
MAX_CLIP = MAX_CALL - 2 * HANDLE  # longest planned clip so clip + both handles still fits one call
MIN_CLIP = 1.0        # shorter planned clips are merged into a neighbour
MAX_REFS = 10         # reference images per call
RATE = {"480P": 10, "720P": 20, "1080P": 40}  # credits per second
REF_DIRS = {"chars": "design/cast", "location": "design/locations", "props": "design/props"}
IS_PRO = (Path(__file__).resolve().parent.parent / "pro" / "PRO.md").exists()  # pro pack installed
if IS_PRO:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pro/tools"))
    import shotmap as reference_map
NO_BEAT_BAR = 2.0  # seconds treated as one "bar" when there is no beat map (instrumental clip = --bars x this)
FPS = 24
POLL_ERRORS = 3       # consecutive failed status polls before a clip is marked error (task id is kept)
FILE_RETRY_S = 5.0
LOCK = threading.Lock()


def load(p):
    return statusio.read(p)


def save(p, data):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    statusio.write(p, data)


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout
    try:
        return float(out.strip() or 0)
    except ValueError:
        return 0.0


# ---------- plan ----------

SUNG_MIN = 0.08  # average seconds per word; below this Suno did not really sing the line


def word_lines(words):
    """Suno aligned words -> lines of [{t, start, end}]. '[Tag ...]' spans (may cover several words) are skipped,
    '\n' ends a line, and lines Suno squeezed into almost no time (not actually sung) are dropped.
    A word split by a newline gives its first half the word's times and its second half start=word end. `heard` =
    when the piece really began: the word's own start if nothing but a tag or line break came before it."""
    lines, cur, in_tag = [], [], False
    for w in words:
        text, seg_start, heard = "", w["start"], w["start"]
        for ch in w["word"]:
            if ch == "[":
                in_tag = True
            elif ch == "]":
                in_tag = False
            elif ch == "\n" and not in_tag:
                if text.strip():
                    cur.append({"t": text, "start": seg_start, "end": w["end"], "heard": heard})
                    heard = w["end"]
                text, seg_start = "", w["end"]
                if cur:
                    lines.append(cur); cur = []
            elif not in_tag:
                text += ch
        if text.strip():
            cur.append({"t": text, "start": seg_start, "end": w["end"], "heard": heard})
    if cur:
        lines.append(cur)
    return [ws for ws in lines if "".join(x["t"] for x in ws).strip() and (ws[-1]["end"] - ws[0]["start"]) / len(ws) >= SUNG_MIN]


def lines_from_words(words):
    """[{start,end,text}] of word_lines."""
    return [{"start": ws[0]["start"], "end": ws[-1]["end"], "text": " ".join("".join(x["t"] for x in ws).split())} for ws in word_lines(words)]


def section_at(t, sections):
    name = sections[0][1] if sections else ""
    for start, n, *_ in sections:
        if start <= t + 0.5:
            name = n
    return name


def snap(t, beats, tol=0.4):
    near = min(beats, key=lambda b: abs(b - t)) if beats else t
    return round(near if abs(near - t) <= tol else t, 3)


def join_text(a, b):
    return " / ".join(x for x in (a, b) if x)


def make_cuts(lines, beats, downs, bar, total, a):
    """[(time, kind, line, section)] - each sung line starts a clip; long silences get bar-sized clips."""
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
            cuts.append((t, "inst", "", ""))
    t = cuts[-1][0] + a.bars * bar if cuts[-1][1] == "inst" else cuts[-1][0] + a.max
    while t < total - a.min:
        t = snap(t, downs, tol=bar / 2)
        cuts.append((t, "inst", "", "Outro"))
        t += a.bars * bar
    # strictly increasing and inside the song (snapping can reorder neighbours)
    clean = []
    for cut in cuts:
        if clean and (cut[0] <= clean[-1][0] + 1e-3 or cut[0] >= total - 1e-3):
            p = clean[-1]
            clean[-1] = (p[0], "vocal" if "vocal" in (p[1], cut[1]) else p[1], join_text(p[2], cut[2]), p[3])
            continue
        clean.append(cut)
    return clean


def split_long(clips, beats, max_len):
    """Split anything longer than max_len at the beat nearest its middle (exact middle if that leaves a sliver)."""
    i = 0
    while i < len(clips):
        c = clips[i]
        if c["dur"] > max_len + 1e-6:
            mid = snap(c["start"] + c["dur"] / 2, beats, tol=1)
            if mid - c["start"] < MIN_CLIP or c["end"] - mid < MIN_CLIP or max(mid - c["start"], c["end"] - mid) >= c["dur"]:
                mid = round(c["start"] + c["dur"] / 2, 3)
            second = dict(c, start=mid, dur=round(c["end"] - mid, 3), line=c["line"] and c["line"] + " (ต่อ)")
            c.update(end=mid, dur=round(mid - c["start"], 3))
            clips.insert(i + 1, second)
            continue
        i += 1


def merge_short(clips, max_len):
    """Merge every clip shorter than MIN_CLIP into a neighbour (the one that stays within max_len, else the shorter)."""
    while len(clips) > 1:
        i = next((k for k, c in enumerate(clips) if c["dur"] < MIN_CLIP), None)
        if i is None:
            return
        c = clips[i]
        options = [k for k in (i - 1, i + 1) if 0 <= k < len(clips)]
        fits = [k for k in options if clips[k]["dur"] + c["dur"] <= max_len]
        k = min(fits or options, key=lambda k: clips[k]["dur"])
        n = clips[k]
        if k < i:
            n.update(end=c["end"], line=join_text(n["line"], c["line"]))
        else:
            n.update(start=c["start"], line=join_text(c["line"], n["line"]))
        n["kind"] = "vocal" if "vocal" in (n["kind"], c["kind"]) else n["kind"]
        n["dur"] = round(n["end"] - n["start"], 3)
        del clips[i]


PART_SNAP_S = 3.0  # a part boundary may move this far to land on a downbeat


def match_reference(d):
    """Only new reference jobs with moving pictures use the source edit."""
    if not IS_PRO or not (d / "job.json").exists():
        return False
    song = load(d / "job.json").get("song") or {}
    if song.get("referenceMode") != "match" or song.get("mode") != "new":
        return False
    if "spotify.com" in (song.get("reference") or "").lower() and not song.get("referenceFile"):
        return False
    return "video" in media_streams(d / "reference/ref.mp4")


def plan_parts(lines, downs, total, part_s):
    """Equal parts of at most part_s seconds (HappyWan max per call minus handles), boundaries on downbeats."""
    part_s = min(max(part_s, MIN_CALL), MAX_CLIP)
    n = max(1, math.ceil(total / part_s))
    bounds = [0.0]
    for k in range(1, n):
        t = total * k / n
        # Reserve room for every remaining part, including the final one.
        lo = max(bounds[-1] + MIN_CLIP, total - (n - k) * MAX_CLIP)
        hi = min(bounds[-1] + MAX_CLIP, total - (n - k) * MIN_CLIP)
        feasible = (b for b in downs if lo <= b <= hi and abs(b - t) <= PART_SNAP_S)
        bounds.append(round(min(feasible, key=lambda b: abs(b - t), default=max(lo, min(t, hi))), 3))
    bounds.append(round(total, 3))
    return clips_from_bounds(lines, bounds)


def clips_from_bounds(lines, bounds):
    clips = []
    for i, (a0, b0) in enumerate(zip(bounds, bounds[1:])):
        sung = [ln["text"] for ln in lines if ln["start"] < b0 and ln["end"] > a0]
        clips.append({"id": f"c{i + 1:02d}", "start": a0, "end": b0, "dur": round(b0 - a0, 3), "section": "",
                      "kind": "part", "line": " / ".join(sung), "chars": [], "location": "", "props": [],
                      "state": "todo", "version": 0})
    return clips


def plan(a):
    d = Path(a.project).resolve()  # resolve: "." must still give the project id for UI URLs
    reviews.check_project(d, "clips")
    entitlement.require("plan")
    out = d / "clips" / "clips.json"
    if out.exists() and not a.force:
        sys.exit(f"{out} exists — pass --force to re-plan (clears per-clip chars/location/props)")
    timeline.refuse_new_plan(d)
    if a.bars <= 0:
        sys.exit("--bars must be positive")
    a.max = min(max(a.max, MIN_CALL), MAX_CLIP)
    a.min = min(max(a.min, MIN_CLIP), a.max)
    song = d / "song" / "song.mp3"
    total = duration(song)
    if total <= 0:
        sys.exit(f"cannot read the song length of {song}")
    if (d / "song" / "lines.json").exists():
        lines = load(d / "song" / "lines.json")
    else:
        lines = lines_from_words(load(d / "song" / "lyrics_words.json"))
    # Keep the closing lyric. Merge a short tail rather than discarding its words.
    lines = [dict(ln, end=min(ln["end"], total)) for ln in lines if ln["start"] < total]
    bm_path = d / "work" / "beatmap.json"
    if bm_path.exists():
        bm = load(bm_path)
        beats, downs = bm["beats"], bm.get("downbeats") or bm["beats"][::4]
        tempo = float(bm.get("tempo") or 0)
        bar = 240 / tempo if math.isfinite(tempo) and tempo > 0 else NO_BEAT_BAR
        sections = bm.get("sections") or []
    else:  # no beat map yet - cuts follow the sung lines, sections come from the lyric tags
        beats, downs, bar, sections = [], [], NO_BEAT_BAR, []
    for ln in lines:
        ln.setdefault("section", "")

    source = None
    if match_reference(d):
        try:
            source = reference_map.timeline(d, round(total, 3))
        except ValueError as exc:
            sys.exit(str(exc))
        limit = min(MAX_CLIP, max(MIN_CALL, a.parts or a.max))
        clips = clips_from_bounds(lines, reference_map.bounds(source, limit))
    elif a.parts:  # user picked "ช่วงละ 45 วิ": few long multi-shot parts (smoother look) instead of one clip per line
        clips = plan_parts(lines, downs, total, a.parts)
    else:
        cuts = make_cuts(lines, beats, downs, bar, total, a)
        clips = []
        for i, (start, kind, line, section) in enumerate(cuts):
            end = cuts[i + 1][0] if i + 1 < len(cuts) else round(total, 3)
            clips.append({"id": f"c{i + 1:02d}", "start": start, "end": end, "dur": round(end - start, 3),
                          "section": section, "kind": kind, "line": line,
                          "chars": [], "location": "", "props": [], "state": "todo", "version": 0})
        split_long(clips, beats, a.max)
        merge_short(clips, a.max)
        split_long(clips, beats, a.max)  # a merge may have pushed a clip past --max
    for n, c in enumerate(clips, 1):
        c["id"] = f"c{n:02d}"
        if sections:
            c["section"] = section_at(c["start"] + c["dur"] / 2, sections)
    bad = [c["id"] for c in clips if not (0 < c["dur"] <= MAX_CLIP + 1e-6)]
    assert not bad, f"plan produced invalid clip lengths: {bad}"
    cj = {"song": "song/song.mp3", "handle": HANDLE, "total": round(total, 3), "clips": clips}
    save(out, cj)
    if source:
        reference_map.write_match(d, cj, source)
    for c in clips:
        print(f"{c['id']}  {c['start']:6.2f}-{c['end']:6.2f}  {c['dur']:5.2f}s  {c['section']:<14} {c['line'][:60]}")
    print(f"{len(clips)} clips -> {out}")


# ---------- run ----------

def aspect(d):
    """The job's aspect ratio (job.json style.aspect), default 16:9."""
    jf = d / "job.json"
    a = (load(jf).get("style") or {}).get("aspect") if jf.exists() else None
    return a if a in ("16:9", "9:16", "1:1") else "16:9"


def video_resolution(d):
    job = load(d / "job.json") if (d / "job.json").exists() else {}
    models = job.get("models") or {}
    if models.get("video", "HappyWan") != "HappyWan":
        sys.exit("Only HappyWan is supported. Choose a supported model before continuing.")
    res = models.get("videoRes")
    if res is not None and res not in RATE:
        sys.exit("Unsupported video resolution")
    return res


def frame_size(d):
    if video_resolution(d) == "1080P":
        return {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}[aspect(d)]
    return {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (960, 960)}[aspect(d)]


def call_window(clip):
    """(head, billed seconds) of the HappyWan call for this clip."""
    head = max(0.0, clip["start"] - HANDLE)
    return head, min(MAX_CALL, max(MIN_CALL, math.ceil(clip["end"] + HANDLE - head)))


def prop_direction(path):
    meta = path.with_suffix(".sides.json")
    if not meta.exists():
        raise ValueError(f"{path.stem}: ต้องสร้างภาพสองด้านด้วย sheet.py sides ก่อนส่งวิดีโอ")
    data = load(meta)
    if (data.get("sha256") != hashlib.sha256(path.read_bytes()).hexdigest()
            or not data.get("anchor", "").strip() or not data.get("states")
            or data.get("axis") not in (["LEFT", "RIGHT"], ["FRONT", "BACK"])):
        raise ValueError(f"{path.stem}: ตรวจภาพสองด้านและตำแหน่งลายอีกครั้ง")
    return (f" One object, columns show physical {' and '.join(data['axis'])}, independent of screen side. "
            f"Rows in order: {', '.join(data['states'])}. {data['anchor']}. "
            "Never mirror the object or transfer markings to the opposite side.")


def refs_for(d, clip):
    """[(path, kind, name, description)] in prompt order: characters, location grid, props. ValueError if broken."""
    out = []
    for key in ("chars", "location", "props"):
        names = clip.get(key) or []
        for name in [names] if isinstance(names, str) else names:
            if not name:
                continue
            p = next((q for q in (d / REF_DIRS[key]).glob(f"{name}.*") if q.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")), None)
            if not p or not p.is_file() or not p.stat().st_size:
                raise ValueError(f"{clip['id']}: missing {REF_DIRS[key]}/{name}.jpg")
            txt = p.with_suffix(".txt")
            kind = {"chars": "character",
                    "location": "location (4-view grid: front / right / back / left from one spot)" if IS_PRO else "location",
                    "props": "prop"}[key]
            desc = txt.read_text(encoding="utf-8").strip() if txt.exists() else ""
            if key == "props" and (d / "job.json").exists() and load(d / "job.json").get("checkpoints", {}).get("propSides"):
                desc += prop_direction(p)
            out.append((p, kind, name, desc))
    if len(out) > MAX_REFS:
        raise ValueError(f"{clip['id']}: {len(out)} reference images (max {MAX_REFS})")
    return out


class SharedUploads:
    """Submit each approved reference once. Never hold the status lock during network I/O."""
    def __init__(self, pool):
        self.pool = pool
        self.pending = {}
        self.lock = threading.Lock()

    def urls(self, refs):
        with self.lock:
            for path, *_ in refs:
                if path not in self.pending:
                    self.pending[path] = self.pool.submit(kie.upload, path)
            futures = [self.pending[path] for path, *_ in refs]
        return [future.result() for future in futures]


def build(d, clip, res, uploads):
    refs = refs_for(d, clip)
    head, secs = call_window(clip)
    audio = d / "clips" / "audio" / f"{clip['id']}.mp3"
    audio.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{head:.3f}", "-t", f"{secs:.3f}", "-i", str(d / "song" / "song.mp3"),
                    "-c:a", "libmp3lame", "-b:a", "192k", str(audio)], check=True)
    ref_lines = [f"Image{i} is {name.upper()} — the {kind}. {desc}".strip() for i, (_, kind, name, desc) in enumerate(refs, 1)]
    if refs:
        ref_lines.append("Keep every face, outfit, location layout and prop identical to its reference image.")
    header = (d / "clips" / "_header.txt").read_text(encoding="utf-8").strip() if (d / "clips" / "_header.txt").exists() else ""
    cont_f = d / "clips" / "_continuity.txt"  # who holds what in which hand / stands where — same in every clip
    continuity = ("CONTINUITY (keep exactly, every shot): " + cont_f.read_text(encoding="utf-8").strip()) if cont_f.exists() else ""
    body_txt = (d / "clips" / f"{clip['id']}.txt").read_text(encoding="utf-8").strip()
    if vocal_checks_enabled(d):
        header = vocal_sync.directions(vocal_sync.cues(body_txt, clip, head, vocal_sync.alignment(d))) + "\n" + header
    body_txt = REF_TAG.sub("(", body_txt).replace("()", "")  # ref tags are for the agent, not the video model
    prompt = "\n".join(x for x in [f"A {secs}-second clip of a music video. Audio1 is the song for exactly this clip.",
                                   *ref_lines, header, continuity, body_txt] if x)
    urls = uploads.urls(refs)
    return {"model": "happywan/video", "input": {
        "prompt": prompt, "reference_image_urls": urls, "reference_audio_urls": [kie.upload(audio)],
        "reference_task_type": "reference", "resolution": res, "aspect_ratio": aspect(d),
        "duration": secs, "audio": True}}, head, secs


def mirror(d, cj, credits=0):
    """Copy the clip list into status.json for the UI timeline (and add credits)."""
    sf = d / "status.json"
    if not sf.exists():
        return
    pid = d.name

    def fn(st):
        st["clips"] = [{k: c.get(k) for k in ("id", "start", "end", "section", "kind", "line", "state", "version")}
                       | ({"url": f"/projects/{pid}/clips/{c['id']}.mp4?v={c['version']}"} if c.get("version") else {})
                       for c in cj["clips"]]
        if credits:
            st["creditsUsed"] = round((st.get("creditsUsed") or 0) + credits, 2)
    statusio.update(sf, fn)


def book_of(d, cid):
    """The file that holds this clip: reshoots (r01, ...) live apart from the plan."""
    return d / "clips" / (spend.UNITS if cid.startswith("r") else "clips.json")


def set_clip(d, cid, **kw):
    """Update the clip in clips.json (reshoots: units.json) and mirror the list into status.json for the UI timeline."""
    with LOCK:
        def fn(cj):
            for c in cj["clips"]:
                if c["id"] == cid:
                    c.update(kw)
        statusio.update(book_of(d, cid), fn)
        mirror(d, load(d / "clips" / "clips.json"), kw.get("credits") or 0)


def safe_set_clip(d, cid, **kw):
    """set_clip that never raises (used from error paths). False if the state could not be saved."""
    try:
        set_clip(d, cid, **kw)
        return True
    except BaseException as e:  # noqa: BLE001 - error handler must not die
        print(f"{cid} WARNING could not save clip state {kw}: {e}", flush=True)
        return False


def pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return k.GetLastError() == 5  # access denied: it exists
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running_elsewhere(c):
    return c.get("state") == "run" and pid_alive(c.get("runPid")) and int(c.get("runPid") or 0) != os.getpid()


def stale_run(c):
    """A "run" clip whose process is gone. Old clips without runPid count only if they have no task id
    (a task id without runPid may still be polled by an older clips.py process)."""
    return c.get("state") == "run" and not pid_alive(c.get("runPid")) and bool(c.get("runPid") or not c.get("task"))


def selectable(c, redo):
    if redo:
        return not running_elsewhere(c)
    return c.get("state") not in ("done", "run") or stale_run(c)


def pick(clips, sel, redo=False):
    """Clips to generate. Done / running clips are skipped unless --redo (never pay twice by accident)."""
    if sel == ["todo"]:
        return [c for c in clips if c.get("state") in ("todo", "error") or stale_run(c)]
    if sel == ["all"]:
        wanted = clips
    elif len(sel) == 1 and sel[0].startswith("section:"):
        name = sel[0].split(":", 1)[1].lower()
        wanted = [c for c in clips if c["section"].lower() == name]
    else:
        ids = set(sel)
        wanted = [c for c in clips if c["id"] in ids]
    for c in wanted:
        if not selectable(c, redo):
            why = "running in another process" if running_elsewhere(c) else c.get("state")
            print(f"skip {c['id']} ({why})" + ("" if redo or c.get("state") == "run" else " - pass --redo to generate it again (costs credits)"))
    return [c for c in wanted if selectable(c, redo)]


def resumes(c, redo):
    """A saved task that is not finished is collected, not paid for again."""
    return bool(c.get("task")) and c.get("state") != "done" and not redo


def cost_of(c, res):
    return 0 if c.get("still") else call_window(c)[1] * RATE[res]


def cap_check(d, rows, redo, res):
    """spend.over_cap for the rows that are paid now. A saved task was paid before: it is collected whatever the cap says."""
    fresh = [c for c in rows if not resumes(c, redo)]
    return spend.over_cap(d, fresh, sum(cost_of(c, res) for c in fresh))


def first_takes_price(d):
    """What the clips of the plan without a finished picture cost, or None before there is a plan."""
    path = d / "clips" / "clips.json"
    if not path.exists():
        return None
    res = video_resolution(d) or "480P"
    return sum(cost_of(c, res) for c in load(path)["clips"] if c.get("state") != "done" and not spend.is_remake(c))


def claim_clips(d, chosen, redo, approved=None, res="480P", may_exceed=True):
    """Atomically mark the chosen clips as ours (state run, runPid) unless another process took them first, and hold
    their credits. Returns fresh copies; "_resume" = poll the saved task instead of paying for a new one."""
    ids, got = {c["id"] for c in chosen}, []

    def fn(cj):
        if approved is not None and cj != approved:
            raise ValueError("Clip plan changed after confirmation")
        mine = [c for c in cj["clips"] if c["id"] in ids and selectable(c, redo)]
        text, over = cap_check(d, mine, redo, res)
        if over and not may_exceed:  # another run took credits since the first check
            raise reviews.Blocked(text)
        for c in mine:
            resume = resumes(c, redo)
            if not resume:
                past = [*c.get("pastTasks", []), c["task"]] if c.get("task") else c.get("pastTasks", [])
                c.update(task="", sent="", held=cost_of(c, res), **({"pastTasks": past} if past else {}))
            c.update(state="run", runPid=os.getpid())
            got.append(dict(c, _resume=resume, _may_exceed=may_exceed))
    with LOCK:
        statusio.update(book_of(d, chosen[0]["id"]), fn)
        mirror(d, load(d / "clips" / "clips.json"))
    lost = ids - {c["id"] for c in got}
    if lost:
        print(f"skip {', '.join(sorted(lost))} (taken by another process meanwhile)")
    return got


def poll(tid):
    """recordInfo until success/fail. Returns data (state success or fail). Raises on timeout / repeated errors."""
    deadline, errors = time.time() + kie.TIMEOUT_SECONDS, 0
    while time.time() < deadline:
        try:
            data = kie.request("GET", f"{kie.API}/jobs/recordInfo?taskId={tid}")["data"]
            errors = 0
        except (RuntimeError, KeyError, TypeError) as e:
            errors += 1
            if errors >= POLL_ERRORS:
                raise RuntimeError(f"task {tid}: status check failed {errors}x: {e}") from None
            time.sleep(kie.POLL_SECONDS)
            continue
        if data.get("state") in ("success", "fail"):
            return data
        time.sleep(kie.POLL_SECONDS)
    raise RuntimeError(f"task {tid}: timeout")


def fetch(url, path):
    urllib.request.urlretrieve(url, path)


def retry_file_op(fn):
    deadline = time.time() + FILE_RETRY_S
    while True:
        try:
            return fn()
        except PermissionError:
            if time.time() > deadline:
                raise
            time.sleep(0.2)


def archive(dest, old_dir, stem):
    """Move the previous take into clips/old/ (a free name). If it is locked (being played), copy it there."""
    old_dir.mkdir(exist_ok=True)
    target = old_dir / f"{stem}.mp4"
    if target.exists():
        target = old_dir / f"{stem}_{time.strftime('%Y%m%d-%H%M%S')}_{os.getpid()}.mp4"
    try:
        retry_file_op(lambda: shutil.move(str(dest), str(target)))
    except PermissionError:
        shutil.copy2(dest, target)  # keep the old take under its new name; dest is replaced below if possible
        print(f"WARNING {dest.name} is locked - old take copied to {target.name}", flush=True)


def download(d, cid, url, version):
    dest = d / "clips" / f"{cid}.mp4"
    part = d / "clips" / f"{cid}.mp4.part"
    fetch(url, part)
    if not part.exists() or part.stat().st_size == 0:
        raise RuntimeError("downloaded file is empty")
    if dest.exists():  # keep every earlier take
        archive(dest, d / "clips" / "old", f"{cid}_v{version}")
    try:
        retry_file_op(lambda: os.replace(part, dest))
    except PermissionError:
        raise RuntimeError(f"{dest.name} is locked by another program - new take kept as {part.name}; "
                           f"close the player and run this clip again (no new payment: the task is resumed)") from None


def create_task(d, cid, body):
    """Send the one paid request. `sent` is saved first, so a lost answer or a closed program is never paid twice."""
    set_clip(d, cid, sent=time.strftime("%Y-%m-%dT%H:%M:%S"))
    try:
        res = kie.request("POST", f"{kie.API}/jobs/createTask", body)
        tid = kie.task_id(res)
    except (kie.Unsure, KeyboardInterrupt):
        raise
    except BaseException:
        safe_set_clip(d, cid, sent="", held=0)
        raise
    if not safe_set_clip(d, cid, task=tid, sent="", state="run", runPid=os.getpid()):
        print(f"{cid} PAID TASK {tid} - record it in clips.json by hand to resume", flush=True)
    return tid


def drop_task(d, cid, held):
    """KIE says this task failed: keep its id in pastTasks and make room for a new one that holds these credits."""
    clip = next(c for c in load(book_of(d, cid))["clips"] if c["id"] == cid)
    set_clip(d, cid, task="", sent="", held=held, pastTasks=[*clip.get("pastTasks", []), clip["task"]])


def again(d, clip, res):
    """KIE failed the saved task, so a new one is paid: only when the cap still allows it."""
    cost = cost_of(clip, res)
    text, over = spend.over_cap(d, [clip], cost)
    refused = over and not clip.get("_may_exceed", True)
    drop_task(d, clip["id"], 0 if refused else cost)
    if refused:
        raise reviews.Blocked(text)


def adopt(a):
    """A task the user found in the KIE history belongs to this clip: collect it instead of paying again."""
    d = Path(a.project).resolve()
    reviews.check_project(d, "video")
    clip = next((c for c in load(book_of(d, a.id))["clips"] if c["id"] == a.id), None)
    if not clip or clip.get("state") == "done" or running_elsewhere(clip):
        sys.exit(f"{a.id}: รับ task ได้เฉพาะคลิปที่ยังไม่เสร็จและไม่ได้กำลังสร้าง")
    if not re.fullmatch(r"[\w-]{4,80}", a.task):
        sys.exit("task id ไม่ถูกต้อง")
    if not ((kie.request("GET", f"{kie.API}/jobs/recordInfo?taskId={a.task}") or {}).get("data") or {}).get("state"):
        sys.exit(f"ไม่พบ task {a.task} ใน KIE")
    set_clip(d, a.id, task=a.task, sent="", state="error", error="รอรับผลงาน")
    print(f"{a.id}: task {a.task} saved, now: clips.py run . {a.id}")


def make_still(d, clip):
    """A still shot is rendered here and becomes an ordinary finished take."""
    cid, (head, secs) = clip["id"], call_window(clip)
    dest, version = d / "clips" / f"{cid}.mp4", clip.get("version", 0)
    fresh = d / "clips" / f"{cid}.still.mp4"
    text = (d / "clips" / f"{cid}.txt").read_text(encoding="utf-8-sig")
    stills.render(stills.picture(d, cid), fresh, secs, frame_size(d), stills.move_of(text))
    if dest.exists():
        archive(dest, d / "clips" / "old", f"{cid}_v{version}")
    retry_file_op(lambda: os.replace(fresh, dest))
    set_clip(d, cid, state="done", version=version + 1, head=round(clip["start"] - head, 3), credits=0, task="", error="", held=0, sent="")
    print(f"{cid} done ({secs}s still picture, 0 credits)", flush=True)


def run_one(d, clip, res, uploads):
    cid = clip["id"]
    try:
        if clip.get("still") and not clip.get("_resume"):
            return make_still(d, clip)
        head, secs = call_window(clip)
        tid, data = clip.get("task") if clip.get("_resume") else None, None
        if tid:
            print(f"{cid} resuming task {tid}", flush=True)
            data = poll(tid)
            if data.get("state") == "fail":
                print(f"{cid} task {tid} failed ({data.get('failCode')} {data.get('failMsg')}) - creating a new one", flush=True)
                again(d, clip, res)
                tid = data = None
        if not tid:
            body, head, secs = build(d, clip, res, uploads)
            save(d / "req" / f"clip_{cid}.json", body)
            if getattr(uploads, "guard", None):
                uploads.guard()
            tid = create_task(d, cid, body)
            data = poll(tid)
            if data.get("state") == "fail":
                drop_task(d, cid, 0)
                raise RuntimeError(f"{data.get('failCode')} {data.get('failMsg')}")
        url = json.loads(data["resultJson"])["resultUrls"][0]
        download(d, cid, url, clip.get("version", 0))
        consumed = data.get("creditsConsumed")
        credits = float(consumed) if consumed is not None else float(secs * RATE.get(res, RATE["480P"]))
        set_clip(d, cid, state="done", version=clip.get("version", 0) + 1, head=round(clip["start"] - head, 3),
                 credits=credits, task=tid, error="", held=0, sent="")
        if spend.is_remake(clip):
            spend.separate_remake(d, credits)
        print(f"{cid} done ({secs}s, {credits} credits)", flush=True)
    except KeyboardInterrupt:
        safe_set_clip(d, cid, state="error", error="interrupted")
        raise
    except BaseException as e:  # noqa: BLE001 - one bad clip (even a SystemExit) must not stop the others
        safe_set_clip(d, cid, state="error", error=str(e)[:200])
        print(f"{cid} ERROR {e}", flush=True)


WORD_END = r"(?:s|es|ed|ing|ning|ped|ping|'s)?\b"
ANGLES = re.compile(r"\b(?:low[- ]angle|high[- ]angle|eye[- ]level|top[- ]down|overhead|bird|bird's[- ]eye|worm|"
                    r"worm's[- ]eye|dutch|over[- ]the[- ]shoulder|ots|pov|profile|rear angle|ground[- ]level)" + WORD_END)
MOVES = re.compile(r"\b(?:static|locked|locked[- ]off|push[- ]in|push|pull[- ]out|pull[- ]back|dolly|dollies|track|"
                   r"pan|tilt|crane|orbit|arc|handheld|hand[- ]held|whip|fpv|zoom|rack[- ]focus|boom|steadicam|gimbal|"
                   r"drone|speed ramp)" + WORD_END)
LENS = re.compile(r"\b\d{2,3}\s?mm\b")
SHOT = re.compile(r"\s*(?:\[[^\]]*\]\s*)?\[?\s*(Shot\s*\d+)\b", re.I)


SAME_SIDE = re.compile(r"\b(right|left)\b[^()]{0,40}\(\s*(?:=\s*)?screen[- ]\1\b")
BEHIND = re.compile(r"\b(from behind|seen from behind|back to (?:the )?camera|facing away|over (?:her|his|their) shoulder)\b")


REF_TAG = re.compile(r"\(\s*ref\s*#\s*\d+\s*[;,]?\s*", re.I)  # agent bookkeeping, stripped before sending
SINGS = re.compile(r"\bsings?\b[^\n]{0,40}:\s*[\"\u201c]", re.I)
WIDE_OR_BACK = re.compile(r"\b(extreme wide|very wide|wide shot|establishing|aerial|ews|ws|seen from behind|"
                          r"back to (?:the )?camera|insert)\b", re.I)
NOISE = re.compile(r"\b(instrumental in this window|all mouths closed|voice stays off-screen|otherwise voice)\b", re.I)
BANS = re.compile(r"\bno\b[^.\n]{0,60}\b(vampires?|blood|flight|flying|fly|bite|fangs|transformation|death|explosion)\b", re.I)
GOLD = "pro/craft/templates/prompt_part_gold_forsaken.txt"


def shot_gaps(text, dur, is_part):
    """Problems that made prompts fail (job 20261214-150338): sides that contradict the facing, sung words on wide or
    back shots (the mouth can't sync), per-shot mouth boilerplate, and too few shots for a 45-s part."""
    gaps, shots, sung = [], 0, 0
    for line in text.splitlines():
        m = SHOT.match(line)
        if not m:
            continue
        shots += 1
        low = line.lower()
        # "her RIGHT hand (screen-right)" is only true when she is seen from BEHIND; facing camera it is screen-LEFT.
        same_side = SAME_SIDE.search(low)
        if same_side and not BEHIND.search(low):
            gaps.append(f"{m.group(1)} says {same_side.group(1).upper()} = screen-{same_side.group(1)} but the person is not "
                        "seen from behind - facing camera their RIGHT is screen-LEFT (fix it, or write 'seen from behind')")
        if SINGS.search(line):
            sung += 1
            if WIDE_OR_BACK.search(line):
                gaps.append(f"{m.group(1)} puts sung words on a wide/back/insert shot - singing shots are face-forward CU/MCU")
        if NOISE.search(line):
            gaps.append(f"{m.group(1)} repeats mouth/instrumental boilerplate - the singing rule goes once in _header.txt")
    if is_part and dur > 20 and shots < dur / 3.5:
        gaps.append(f"only {shots} shots for {dur:.0f} s - about 3 s per shot in verses, 1.5 s in choruses ({GOLD})")
    return gaps


def continuity_gaps(d):
    f = d / "clips" / "_continuity.txt"
    if not f.exists():
        return []
    t = f.read_text(encoding="utf-8")
    out = []
    if BANS.search(t):
        out.append(f"_continuity.txt bans part of the story ('{BANS.search(t).group(0)}') - positive facts only")
    if len(t) > 600:
        out.append(f"_continuity.txt is {len(t)} characters - keep it to 3 short lines (who holds what, who stands where)")
    return out


def budget_check(d, chosen, res, a):
    """Exit 2 if this run could push the project past job.json budget.capCredits (unless --over-cap / --dry)."""
    msg, over = cap_check(d, chosen, a.redo, res)
    if not over:
        if msg:
            print(msg)
        return
    if a.over_cap or a.dry:
        print(("WARNING " if a.over_cap else "DRY RUN - would refuse: ") + msg)
        return
    print(msg, flush=True)
    sys.exit(2)


def check_reference(d, cj, mapping):
    """Validate the source, saved map and actual prompts together before spending."""
    shots = reference_map.timeline(d, cj["total"])
    for c in cj["clips"]:
        cid = c["id"]
        expected = reference_map.cues(c, shots, HANDLE)
        if not expected or mapping.get(cid) != [n for n, _, _ in expected]:
            raise ValueError(f"{cid}: ผังช็อตไม่ตรงกับต้นฉบับ ตรวจ clips/_shotmap.json")
        path = d / "clips" / f"{cid}.txt"
        if not path.exists():
            raise ValueError(f"ยังไม่มี {cid}.txt")
        lines = [line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines() if SHOT.match(line)]
        if len(lines) != len(expected):
            raise ValueError(f"{cid}: ต้องมี {len(expected)} ช็อตตามต้นฉบับ พบ {len(lines)}")
        for line, (n, prefix, _) in zip(lines, expected):
            body = line[len(prefix):].strip()
            if not line.startswith(prefix) or not body or re.search(r"\bref\s*#\s*\d+", body, re.I):
                raise ValueError(f"{cid}: ใช้เวลา ลำดับ และกล้องตาม _shotmap.txt พร้อมคำบรรยาย {prefix}")
            fields = {key.strip().lower(): value.strip() for key, _, value in
                      (item.partition(":") for item in body.split("|"))}
            if not all(fields.get(field) for field in reference_map.FIELDS[4:]):
                raise ValueError(f"{cid} ref #{n}: ข้อมูลฉากไม่ครบ ใช้ทุกหัวข้อจาก _shotmap.txt")


def vocal_checks_enabled(d):
    job = d / "job.json"
    checks = load(job).get("checkpoints", {}) if job.is_file() else {}
    return checks.get("vocalTiming", checks.get("lipPreview", False))


def validate_vocal_cues(d, rows):
    if not vocal_checks_enabled(d):
        return None
    chunks = vocal_sync.alignment(d)
    errors = []
    for clip in rows:
        text = (d / "clips" / (clip["id"] + ".txt")).read_text(encoding="utf-8-sig")
        try:
            vocal_sync.cues(text, clip, call_window(clip)[0], chunks)
        except ValueError as error:
            errors.append(f"{clip['id']}: {error}")
    if errors:
        raise ValueError("\n".join(errors))


def send(d, chosen, res, parallel=0, guard=None):
    """Make the claimed clips, all at once unless `parallel` limits them."""
    workers = len(chosen) if parallel <= 0 else parallel
    with concurrent.futures.ThreadPoolExecutor(4) as uploads_pool:
        uploads = SharedUploads(uploads_pool)
        uploads.guard = guard
        with concurrent.futures.ThreadPoolExecutor(max(1, workers)) as pool:
            list(pool.map(lambda c: run_one(d, c, res, uploads), chosen))


def run(a):
    d = Path(a.project).resolve()  # resolve: "." must still give the project id for UI URLs
    reviews.check_project(d, "video", include=not a.dry)
    requested = video_resolution(d)
    if requested and a.res and requested != a.res:
        sys.exit(f"job.json requests {requested}, not {a.res}. Confirm changes before generating.")
    a.res = requested or a.res or "480P"
    timeline.recover(d)
    cj = load(d / "clips" / "clips.json")
    try:
        check_timeline(d, cj, require_done=False)
    except ValueError as e:
        sys.exit(str(e))
    chosen = pick(cj["clips"], a.ids, a.redo)
    unsure = [] if a.dry or getattr(a, "resend", False) else [c for c in chosen if spend.unsure(c)]
    chosen = [c for c in chosen if c not in unsure]
    if not chosen:
        sys.exit(spend.unsure_text(unsure) if unsure else "no clips selected")
    kept = timeline.locked_clips(d) & {c["id"] for c in chosen} if a.redo else set()
    if kept:
        sys.exit(f"{', '.join(sorted(kept))}: ล็อกภาพไว้ในลำดับภาพ ปลดล็อกก่อนสร้างใหม่")
    refusal, refused = None, []
    if not a.dry:
        try:
            entitlement.require("create")
        except entitlement.Denied as error:  # results already paid for are still collected, nothing new is sent
            paid = [c for c in chosen if c.get("task") and c.get("state") != "done" and not a.redo]
            if not paid:
                raise
            refusal, refused = error, [c["id"] for c in chosen if c not in paid]
            chosen = paid
            print(f"{error} · รับผลงานที่จ่ายแล้ว {len(paid)} คลิป ไม่ส่งงานใหม่", flush=True)
    missing = [c["id"] for c in chosen if not (d / "clips" / f"{c['id']}.txt").exists()]
    if missing:
        sys.exit(f"write the shot text first: clips/{missing[0]}.txt (missing for {', '.join(missing)})")
    try:
        validate_vocal_cues(d, chosen)
    except ValueError as error:
        sys.exit(str(error))
    matched = match_reference(d)
    if matched:
        try:
            shotmap_f = d / "clips/_shotmap.json"
            check_reference(d, cj, load(shotmap_f) if shotmap_f.exists() else {})
        except ValueError as exc:
            sys.exit(str(exc))
    flat = {}
    for c in chosen:
        cid = c["id"]
        text = (d / "clips" / f"{cid}.txt").read_text(encoding="utf-8-sig").strip()
        if not text:
            sys.exit(f"{cid}: empty shot description")
        shots = sum(bool(SHOT.match(line)) for line in text.splitlines())
        gaps = shot_gaps(text, c["dur"], not matched and c.get("kind") == "part")
        if not shots or (not matched and c.get("kind") == "part" and c["dur"] > 10 and shots < 2):
            gaps.append("use numbered Shot lines, multiple shots for long parts")
        if gaps:
            flat[cid] = gaps
    cont = continuity_gaps(d)
    if cont:
        flat["_continuity"] = cont
    if flat and not a.force:
        for cid, gaps in flat.items():
            print(f"{cid}: " + "; ".join(gaps))
        sys.exit(f"Fix the clips above to match the approved format ({GOLD}): short plain shot lines, sung words only "
                 "on face-forward close shots, the singing rule once in _header.txt (or --force).")
    refs, problems = {}, []
    for c in chosen:  # every reference must exist before anything is paid for
        try:
            if requested and not c.get("location"):
                raise ValueError(f"{c['id']}: select an approved location reference")
            refs[c["id"]] = refs_for(d, c)
            if c.get("still") and not stills.picture(d, c["id"]):
                raise ValueError(f"{c['id']}: make its still picture first, save it as clips/{c['id']}_still.jpg")
        except ValueError as e:
            problems.append(str(e))
    if problems:
        sys.exit("fix the references first:\n  " + "\n  ".join(problems))
    secs = sum(call_window(c)[1] for c in chosen if not c.get("still"))
    print(f"{len(chosen)} clips, {secs}s at {a.res} ~ {secs * RATE[a.res]} credits")
    if not refusal:
        budget_check(d, chosen, a.res, a)
    if a.dry:
        for c in chosen:
            how = f"resume task {c['task']}" if c.get("task") and c.get("state") != "done" and not a.redo else "new task"
            print(f"  {c['id']} refs: {', '.join(f'{k}:{n}' for _, k, n, _ in refs[c['id']]) or '-'}  ({how})")
        return
    new = [c for c in chosen if not resumes(c, a.redo) and not spend.is_remake(c)]
    if new:
        spend.check_price(d, new, sum(cost_of(c, a.res) for c in new))
    requested_ids = [c["id"] for c in chosen]
    chosen = claim_clips(d, chosen, a.redo, getattr(a, "approved", None), a.res, a.over_cap or bool(refusal))
    send(d, chosen, a.res, a.parallel, getattr(a, "guard", None))
    states = {c["id"]: c["state"] for c in load(d / "clips" / "clips.json")["clips"]}
    failed = [cid for cid in requested_ids if states.get(cid) != "done"]
    if failed:
        lost = [c for c in load(d / "clips" / "clips.json")["clips"] if c["id"] in failed and spend.unsure(c)] + unsure
        sys.exit("Clips incomplete, inspect before retrying: " + ", ".join(failed)
                 + ("\n" + spend.unsure_text(lost) if lost else ""))
    if refused:
        sys.exit(f"{refusal} · ยังไม่ได้ส่งคลิป {', '.join(refused)}")
    if unsure:
        sys.exit(spend.unsure_text(unsure))


# ---------- assemble ----------

def media_streams(path):
    """Probe tracks individually. Audio can outlast a broken video stream."""
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_type,width,height,duration:stream_disposition=attached_pic",
                        "-of", "json", str(path)], capture_output=True, text=True, timeout=30)
    if p.returncode:
        raise ValueError(f"อ่านไฟล์ไม่ได้: {path.name}")
    streams = json.loads(p.stdout).get("streams", [])
    return {s["codec_type"]: s for s in reversed(streams) if not s.get("disposition", {}).get("attached_pic")}


def track_seconds(stream):
    try:
        seconds = float(stream.get("duration", 0))
    except (TypeError, ValueError):
        return 0
    return seconds if math.isfinite(seconds) else 0


def check_output(d, path, total, size=None):
    streams = media_streams(path)
    video = streams.get("video", {})
    w, h = size or frame_size(d)
    if (video.get("width"), video.get("height")) != (w, h):
        raise ValueError(f"{path.name}: ต้องมีภาพขนาด {w}×{h}")
    for key, label in [("video", "ภาพ"), ("audio", "เสียง")]:
        actual = track_seconds(streams.get(key, {}))
        if actual <= 0 or abs(actual - total) > 0.15:
            raise ValueError(f"{path.name}: {label}ยาว {actual:.2f} วิ แต่เพลงยาว {total:.2f} วิ")


def check_timeline(d, cj, require_done=True):
    end = 0
    for c in cj["clips"]:
        if require_done and c.get("state") != "done":
            raise ValueError(f"{c['id']}: คลิปยังไม่เสร็จ")
        if (abs(c["start"] - end) > .001 or c["end"] <= c["start"]
                or abs(c["end"] - c["start"] - c["dur"]) > .002):
            raise ValueError(f"{c['id']}: เวลาในไทม์ไลน์ไม่ต่อเนื่อง")
        end = c["end"]
    if cj["song"].replace("\\", "/") != "song/song.mp3":
        raise ValueError("ต้องใช้เพลงที่เลือกไว้ใน song/song.mp3")
    if not end or abs(end - cj["total"]) > .002 or abs(end - duration(d / cj["song"])) > .1:
        raise ValueError("ความยาวไทม์ไลน์ไม่ตรงกับเพลง ตรวจเพลงและวางแผนคลิปใหม่")


def hook_pieces(d, cj):
    """The chosen hook alone: (pieces, timeline, first frame, seconds)."""
    cut = timeline.view(d)
    if not cut.get("hook"):
        raise ValueError("ยังไม่ได้เลือกท่อนฮุก")
    a, b = cut["hook"]
    part = {**cut, "shots": [{**s, "start": max(a, s["start"]), "end": min(b, s["end"]), "in": s["in"] + timeline.used(s, max(0, a - s["start"]))}
                             for s in cut["shots"] if s["start"] < b and s["end"] > a]}
    timeline.check_ready(d, part, cj)
    return timeline.segments(d, part), cut, a, (b - a) / FPS


def pieces_of(d, cj):
    """([{name, file, seek, frames}], edited timeline or None): what to cut from which file, in song order."""
    if not timeline.exists(d):
        # frame-exact on the song timeline: each clip ends on round(end*FPS), so rounding never accumulates
        return [dict(name=c["id"], file=d / "clips" / f"{c['id']}.mp4", seek=c.get("head", 0),
                     frames=max(1, round(c["end"] * FPS) - round(c["start"] * FPS))) for c in cj["clips"]], None
    cut = timeline.view(d)
    timeline.check_ready(d, cut, cj)
    return timeline.segments(d, cut), cut


def assemble(a, *, hook_preview=False):
    d = Path(a.project).resolve()  # resolve: "." must still give the project id for UI URLs
    only_hook = getattr(a, "hook", False)
    if not (only_hook and hook_preview):
        reviews.check_project(d, "video" if only_hook else "finish")
    entitlement.require("assemble")
    cj = load(d / "clips" / "clips.json")
    first, total = 0, cj["total"]
    try:
        check_timeline(d, cj, require_done=not timeline.exists(d))
        if only_hook:
            pieces, cut, first, total = hook_pieces(d, cj)
        else:
            pieces, cut = pieces_of(d, cj)
        for p in pieces:
            seconds = track_seconds(media_streams(p["file"]).get("video", {}))
            if seconds <= 0 or seconds + .15 < p["seek"] + p["frames"] * p.get("rate", 1) / FPS:
                raise ValueError(f"{p['file'].name}: ภาพสั้นเกินไป ตรวจคลิปก่อนประกอบ MV")
        out = d / a.out
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as folder:
            tmp = Path(folder)
            joined = tmp / out.name
            render_parts(d, cj, pieces, tmp, joined, window=(first / FPS, total) if only_hook else None)
            check_output(d, joined, total)
            if load(d / "clips" / "clips.json") != cj or (cut and timeline.view(d) != cut):
                raise ValueError("คลิปเปลี่ยนระหว่างประกอบ กรุณาประกอบใหม่")
            joined.replace(out)
        if cut and not only_hook:
            timeline.mark_rendered(d, cut, out)
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        sys.exit(f"ประกอบ MV ไม่สำเร็จ: {e}")
    print(f"{len(cj['clips'])} clips -> {out} ({duration(out):.2f}s, song {total}s)")


def _shown(p, size):
    """Filters that turn a stretch of a file into frames of the film: size, speed, colour."""
    w, h = size
    speed = f"setpts=PTS/{p['rate']}," if p.get("rate", 1) != 1 else ""
    look = dressing.look_filter(p.get("look"))
    return (f"{speed}scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps={FPS},setsar=1"
            f"{',' + look if look else ''},tpad=stop_mode=clone:stop_duration=0.15")  # only a few frames of rounding at the tail


def picture_args(p, following, size):
    """ffmpeg inputs and filters for one piece, with its share of the transitions at both ends."""
    into, inputs, shown = p.get("into") or {}, ["-ss", f"{p['seek']:.4f}", "-i", str(p["file"])], _shown(p, size)
    fades, frames = "", p["frames"]
    if into.get("type", "").startswith("fade_"):
        n = min(frames, max(1, into["frames"] // 2))
        fades += f",fade=t=in:s=0:n={n}:c={into['type'][5:]}"
    if following and following["type"].startswith("fade_"):
        n = min(frames, max(1, following["frames"] // 2))
        fades += f",fade=t=out:s={frames - n}:n={n}:c={following['type'][5:]}"
    if not p.get("under"):
        return [*inputs, "-vf", shown + fades]
    under, n = p["under"], into["frames"]
    graph = (f"[0:v]{shown}{fades}[new];[1:v]{_shown(under, size)},trim=end_frame={n},format=yuva420p,fade=t=out:s=0:n={n}:alpha=1[old];"
             f"[new][old]overlay=eof_action=pass:format=auto[out]")
    return [*inputs, "-ss", f"{under['seek']:.4f}", "-i", str(under["file"]), "-filter_complex", graph, "-map", "[out]"]


def render_parts(d, cj, pieces, tmp, out, window=None):
    """Cut the pieces and join them on the song; `window` = (start, seconds) of the song for a part of it."""
    parts = []
    size = frame_size(d)  # follows job.json style.aspect
    for i, p in enumerate(pieces):
        dst = tmp / f"p{i:04d}.ts"
        following = pieces[i + 1].get("into") if i + 1 < len(pieces) else None
        # Decode failures must stop assembly.
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-y", *picture_args(p, following, size), "-an", "-frames:v", str(p["frames"]),
                        "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-f", "mpegts", str(dst)], check=True)
        parts.append(dst)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", "concat:" + "|".join(str(p) for p in parts),
                    *(["-ss", f"{window[0]:.4f}", "-t", f"{window[1]:.4f}"] if window else []), "-i", str(d / cj["song"]),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
                    "-movflags", "+faststart", str(out)], check=True)



if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("project"); p.add_argument("--min", type=float, default=2.5)
    p.add_argument("--max", type=float, default=10); p.add_argument("--bars", type=int, default=4); p.add_argument("--force", action="store_true")
    p.add_argument("--parts", type=float, default=0, help="long multi-shot parts of at most N s (e.g. 44) instead of one clip per sung line")
    r = sub.add_parser("run"); r.add_argument("project"); r.add_argument("ids", nargs="+")
    r.add_argument("--res", choices=list(RATE)); r.add_argument("--parallel", type=int, default=0, help="clips sent to KIE at the same time (0 = all at once)"); r.add_argument("--dry", action="store_true")
    r.add_argument("--force", action="store_true", help="send shots even without camera language")
    r.add_argument("--redo", action="store_true", help="generate done clips again / new task instead of resuming (costs credits)")
    r.add_argument("--over-cap", action="store_true", help="spend even if it passes job.json budget.capCredits")
    r.add_argument("--resend", action="store_true", help="send again a clip whose request got no answer (may cost twice)")
    e = sub.add_parser("reshoot"); e.add_argument("project"); e.add_argument("id"); e.add_argument("--resend", action="store_true")
    o = sub.add_parser("adopt"); o.add_argument("project"); o.add_argument("id"); o.add_argument("task")
    s = sub.add_parser("assemble"); s.add_argument("project"); s.add_argument("--out", default="")
    s.add_argument("--hook", action="store_true", help="only the chosen hook -> final/hook.mp4")
    a = ap.parse_args()
    if a.cmd == "assemble":
        a.out = a.out or ("final/hook.mp4" if a.hook else "final/mv_raw.mp4")
    try:
        {"plan": plan, "run": run, "adopt": adopt, "assemble": assemble, "reshoot": reshoot.run}[a.cmd](a)
    except reviews.Blocked as e:
        sys.exit(entitlement.cli_text(e))
