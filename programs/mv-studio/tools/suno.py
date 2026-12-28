"""Suno via KIE: generate a song (2 versions) and fetch timestamped lyrics.

  py tools/suno.py generate <out_dir> --style "..." --title "..." [--lyrics-file f.txt | --prompt "..."]
                    [--gender f|m] [--model V6] [--duration 180] [--negative "..."] [--over-cap]
      -> out_dir/song_<n>.mp3 (2 new takes), suno.json (taskId saved BEFORE waiting, then tracks)
      Refuses when the project budget (job.json budget.capCredits vs status.json creditsUsed, project =
      out_dir's parent) would be passed by this run (~12 credits) unless --over-cap (exit 2).
      Timeout / network error while waiting: exit 3, prints the resume command.
      No answer to the request itself: it may be billed. Check the KIE log, then resume, or generate with --checked.
  py tools/suno.py resume <out_dir> <taskId>
      -> download a task that already finished (after a timeout / crash) without paying again
  py tools/suno.py lyrics <out_dir> <n>
      -> out_dir/lyrics_<n>.json  [{word, start, end}] from Suno's aligned lyrics
Credits are charged by KIE; quote before running.
"""
import argparse
import json
import os
import pathlib
import re
import processutil as subprocess
import sys
import time
import urllib.request

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import kie  # noqa: E402
import statusio  # noqa: E402
import reviews
import entitlement

POLL = 10
TIMEOUT = 20 * 60
SUNO_CREDITS = 12      # what one generate (2 takes) costs on KIE
CUT_DB = -30           # last-second loudness above this = song stops mid-music
DL_TIMEOUT = 300
CHUNK = 1 << 16
EXIT_OVER_CAP = 2      # budget refusal: ask the user, then --over-cap
UNANSWERED = ".unanswered"  # a paid request whose answer never came: the next generate asks for a look first
EXIT_PENDING = 3       # task created (paid) but not downloaded yet: use `resume`, never generate again


class TaskFailed(Exception):
    pass


class TaskTimeout(Exception):
    pass


def call(method, url, body=None):
    """kie.request, whether kie raises RuntimeError or (older versions) sys.exit."""
    try:
        return kie.request(method, url, body)
    except SystemExit as e:
        raise RuntimeError(str(e.code)) from None


def record(task_id):
    return call("GET", f"{kie.API}/jobs/recordInfo?taskId={task_id}")["data"]


def wait(task_id):
    deadline = time.time() + TIMEOUT
    while time.time() < deadline:
        d = record(task_id)
        if d["state"] == "success":
            return d
        if d["state"] == "fail":
            raise TaskFailed(f"Suno failed: {d.get('failCode')} {d.get('failMsg')}")
        time.sleep(POLL)
    raise TaskTimeout(f"Suno timeout after {TIMEOUT // 60} min")


def walk(x, fn):
    if isinstance(x, dict):
        fn(x)
        for v in x.values():
            walk(v, fn)
    elif isinstance(x, list):
        for v in x:
            walk(v, fn)


def tracks(result):
    """Find audio entries in whatever shape KIE returns (resultUrls or nested track dicts)."""
    out = []

    def grab(d):
        url = d.get("audio_url") or d.get("audioUrl")
        if url:
            out.append({"url": url, "id": d.get("id") or d.get("audio_id") or d.get("audioId"), "duration": d.get("duration")})

    walk(result, grab)
    if not out:
        out = [{"url": u, "id": None, "duration": None} for u in result.get("resultUrls", [])]
    return out


# ---------- suno.json: always re-read right before writing, write atomically ----------

def read_meta(out):
    f = out / "suno.json"
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        bad = f.with_name(f"suno.broken.{int(time.time())}.json")
        f.replace(bad)
        print(f"warning: suno.json was unreadable, kept as {bad.name}", file=sys.stderr)
        return {}


def find_run(meta, task_id):
    return next((r for r in meta.get("runs", []) if r.get("taskId") == task_id), None)


def save_run(out, task_id, **fields):
    """Merge fields into the run with this taskId (creating it) and write suno.json."""
    meta = read_meta(out)
    runs = meta.get("runs")
    if runs is None:  # legacy single-run file
        runs = ([{"taskId": meta["taskId"], "status": "done",
                  "tracks": [dict(t, file=t.get("file") or f"song_{i}.mp3") for i, t in enumerate(meta.get("tracks", []), 1)]}]
                if meta.get("taskId") else [])
    run = next((r for r in runs if r.get("taskId") == task_id), None)
    if run is None:
        run = {"taskId": task_id}
        runs.append(run)
    run.update(fields)
    meta["runs"] = runs
    if run.get("status") in ("done", "partial"):  # top level mirrors the latest finished run
        meta.update({"taskId": task_id, "tracks": run.get("tracks", []), "credits": run.get("credits"),
                     "raw": run.get("raw")})
    tmp = out / f"suno.json.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(out / "suno.json")
    return run


# ---------- budget ----------

def _read_json(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def budget_check(out, over_cap):
    """Refuse when creditsUsed + SUNO_CREDITS would pass job.json budget.capCredits (project = out's parent)."""
    for proj in (out.resolve().parent, out.resolve()):
        job = _read_json(proj / "job.json")
        if not isinstance(job, dict):
            continue
        cap = (job.get("budget") or {}).get("capCredits")
        if not cap:
            return
        used = float((_read_json(proj / "status.json") or {}).get("creditsUsed") or 0)
        if used + SUNO_CREDITS > float(cap):
            msg = f"budget: used {used:g} + Suno {SUNO_CREDITS} > cap {float(cap):g} credits"
            if not over_cap:
                print(msg + " - ask the user, then re-run with --over-cap", file=sys.stderr)
                sys.exit(EXIT_OVER_CAP)
            print("warning: " + msg + " (--over-cap)")
        return


# ---------- downloads ----------

def claim(out):
    """Atomically reserve the next free song_<n>.mp3 (never overwrite an earlier take)."""
    nums = [int(p.stem.split("_")[1]) for p in out.glob("song_*.mp3") if p.stem.split("_")[1].isdigit()]
    n = 1 + max(nums or [0])
    while True:
        dest = out / f"song_{n}.mp3"
        try:
            return dest, open(dest, "xb")
        except FileExistsError:
            n += 1


def fetch(url, fh):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=DL_TIMEOUT) as r:
        while True:
            chunk = r.read(CHUNK)
            if not chunk:
                break
            fh.write(chunk)


def download(out, todo):
    """Download each take into its own claimed file; a failed take is recorded, never fatal."""
    for t in todo:
        dest, fh = claim(out)
        try:
            with fh:
                fetch(t["url"], fh)
            t.pop("error", None)
            t["file"] = dest.name
            t["ending"] = ending(dest)
            print(f"saved {dest}  ending={t['ending']}" + ("  <- cut mid-song, no real ending" if t["ending"] == "cut" else ""))
        except Exception as e:  # noqa: BLE001 - keep the run record whatever went wrong
            dest.unlink(missing_ok=True)
            t.pop("file", None)
            t["error"] = f"{type(e).__name__}: {e}"[:300]
            print(f"download failed for {t['url']}: {t['error']}", file=sys.stderr)


def finish(out, task_id, d, style=None):
    """Download a finished task's takes (skipping ones already on disk) and record them in suno.json."""
    result = json.loads(d.get("resultJson") or "{}")
    found = tracks(result)[:2]
    run = find_run(read_meta(out), task_id) or {}
    have = {t.get("url"): t for t in run.get("tracks", []) if t.get("file") and (out / t["file"]).exists()}
    merged = [dict(have[t["url"]]) if t["url"] in have else t for t in found]
    download(out, [t for t in merged if t["url"] not in have])
    ok = sum(1 for t in merged if t.get("file"))
    status = "done" if found and ok == len(found) else "partial" if ok else "download_failed"
    fields = {"status": status, "tracks": merged, "credits": d.get("creditsConsumed"), "raw": result}
    if style is not None:
        fields["style"] = style
    save_run(out, task_id, **fields)
    print(f"credits used: {d.get('creditsConsumed')}")
    if status != "done":
        print(f"not every take downloaded - retry without paying: {resume_hint(out, task_id)}", file=sys.stderr)
    return status


def show_first_picks(out, task_id):
    """Show downloaded first takes while optional comparison runs. Never replace a decision."""
    d = out.resolve().parent
    job = _read_json(d / "job.json") or {}
    if (out.resolve().name != "song" or not (job.get("checkpoints") or {}).get("song", True)
            or (job.get("song") or {}).get("mode") != "new"):
        return
    runs = read_meta(out).get("runs") or []
    if len(runs) != 1 or runs[0].get("taskId") != task_id or runs[0].get("status") != "done":
        return
    tracks = runs[0].get("tracks", [])
    if not tracks:
        return
    items = []
    for n, track in enumerate(tracks, 1):
        name = f"song_{n}.mp3"
        if track.get("file") != name or not (out / name).is_file() or not (out / name).stat().st_size:
            return
        suffix = " · จบไม่สุด" if track.get("ending") == "cut" else ""
        duration = track.get("duration")
        if isinstance(duration, (int, float)) and 0 < duration < 86400:
            seconds = round(duration)
            suffix = f" · {seconds//60}:{seconds%60:02d}" + suffix
            if job.get("song", {}).get("lengthMode") == "manual" and seconds > job["song"]["seconds"] * 1.1:
                suffix += " · ยาวเกินเป้าหมาย"
        items.append({"url": f"/projects/{d.name}/song/{name}", "label": f"เวอร์ชัน {n}{suffix}"})

    def offer(st):
        song = next((t for t in st.get("tasks", []) if t.get("key") == "song"), None)
        if (st.get("state") != "running" or st.get("gate") or not song or song.get("state") != "run"
                or st.get("songOffered") or any(t.get("state") == "run" and t is not song for t in st["tasks"])):
            return
        song.update(state="wait", detail="รอเลือกเพลง")
        gate = {"key": "song", "title": "เลือกเพลง", "question": "ฟังแล้วกดเลือกเวอร์ชันที่ชอบได้เลย",
                "pick": True, "text": "", "items": items}
        if job.get("song", {}).get("songForm") == "reference":
            gate["question"] = "ฟังว่าฮุกกลับมาด้วยคำและทำนองเดิม เช็กความยาวและตอนจบก่อนเลือกเพลง"
        if st.get("flowEnabled") and not song.get("credits"):
            import math
            try:
                cost = float(runs[0].get("credits"))
                if not math.isfinite(cost) or cost <= 0:
                    cost = SUNO_CREDITS
            except (ValueError, TypeError):
                cost = SUNO_CREDITS
            song["credits"] = cost
            st["creditsUsed"] = round(float(st.get("creditsUsed") or 0) + cost, 2)
            st["songCostLogged"] = True
            gate["auto"] = "analysis"
        reviews.open_gate(st, gate)
        st.update(songOffered=True,
                  updated=time.strftime("%Y-%m-%dT%H:%M:%S"))
        print("Song choices ready in MV Studio")

    # A first click can arrive in the same second as the gate, before watch.py starts.
    cursor = d / ".cmd_cursor"
    with statusio.lock(cursor):
        if not cursor.exists() and not (d / "commands.jsonl").exists():
            statusio.write(cursor, 0)
    statusio.update(d / "status.json", offer)


def resume_hint(out, task_id):
    return f'py tools/suno.py resume "{out}" {task_id}'


def unanswered_text(out):
    return ("KIE รับคำขอสร้างเพลงแล้วแต่ไม่ตอบกลับ อาจคิดเครดิตไปแล้ว อย่าเพิ่งสั่งใหม่\n"
            f"Look at https://kie.ai/logs with the user first. The task is there: {resume_hint(out, '<taskId>')}\n"
            "It is not there: run the same generate again with --checked")


def target_seconds(project, requested):
    song = (_read_json(project / "job.json") or {}).get("song") or {}
    if song.get("mode") != "new":
        return requested
    if song.get("referenceMode") != "match":
        return requested if requested is not None else song.get("seconds")
    if song.get("lengthMode") == "manual":
        return song["seconds"]
    measured = (_read_json(project / "reference/song.json") or {}).get("duration")
    if not isinstance(measured, (float, int)) or not 30 <= measured <= 480:
        sys.exit("ต้องวัดความยาวต้นฉบับก่อนสร้างเพลง หากวัดไม่ได้หรืออยู่นอกช่วง 30–480 วินาที ให้ผู้ใช้ระบุความยาวเอง")
    target = round(measured)
    print(f"ตามต้นฉบับ {measured:.2f}s → เป้าหมาย {target}s")
    return target


def create_task(out, inp):
    """Send the one paid request. The mark is there before it leaves, so a closed program or a lost answer is never
    paid twice; only a clear no takes it away."""
    mark = out / UNANSWERED
    mark.write_text(str(int(time.time())), encoding="utf-8")
    try:
        return kie.task_id(call("POST", f"{kie.API}/jobs/createTask", {"model": "ai-music-api/generate", "input": inp}))
    except kie.Unsure:
        sys.exit(unanswered_text(out))
    except reviews.Blocked:
        mark.unlink(missing_ok=True)
        raise
    except RuntimeError as e:
        mark.unlink(missing_ok=True)
        sys.exit(f"createTask failed: {e}")


def generate(a):
    out = pathlib.Path(a.out_dir)
    reviews.check_project(out.resolve().parent, "song")
    out.mkdir(parents=True, exist_ok=True)
    budget_check(out, a.over_cap)
    if (out / UNANSWERED).exists() and not getattr(a, "checked", False):
        sys.exit(unanswered_text(out))
    inp = {"custom_mode": True, "instrumental": False, "model": a.model, "title": a.title[:80], "style": a.style[:1000]}
    if a.lyrics_file:
        lyrics = pathlib.Path(a.lyrics_file).read_text(encoding="utf-8-sig").strip()
        if not lyrics or len(lyrics) > 5000:
            sys.exit("เนื้อเพลงต้องมี 1–5,000 ตัวอักษร รวมชื่อท่อน กรุณาตรวจเนื้อเพลงก่อนส่ง")
        inp["lyrics"] = lyrics
    if a.prompt:
        inp["prompt"] = a.prompt[:5000]
    if a.gender:
        inp["vocal_gender"] = a.gender
    target = target_seconds(out.resolve().parent, a.duration)
    if target is not None:
        if type(target) is not int or target <= 0:
            sys.exit("ระบุความยาวเพลงเป็นจำนวนวินาทีที่มากกว่า 0")
        inp["duration"] = target
        if (out.resolve().parent / "job.json").is_file():
            import songform
            inp["style"] = songform.prepare(out.resolve().parent, inp.get("lyrics", ""), target, a.style)
    if a.negative:
        inp["negative_tags"] = a.negative
    if a.style_weight is not None:
        inp["style_weight"] = a.style_weight
    tid = create_task(out, inp)
    save_run(out, tid, status="pending", style=a.style, title=a.title, created=int(time.time()))
    (out / UNANSWERED).unlink(missing_ok=True)
    print(f"suno task {tid}", flush=True)
    try:
        d = wait(tid)
    except TaskFailed as e:
        save_run(out, tid, status="failed", error=str(e))
        sys.exit(str(e))
    except (TaskTimeout, RuntimeError, KeyError, TypeError) as e:
        print(f"{e}\nsuno task {tid} is saved in suno.json (pending). When it finishes, download it without paying again:\n"
              f"  {resume_hint(out, tid)}", file=sys.stderr)
        sys.exit(EXIT_PENDING)
    result = finish(out, tid, d, a.style)
    if result == "done" and (getattr(a, "show_picks", False) or (out.parent / "status.json").exists()):
        try:
            show_first_picks(out, tid)
        except (OSError, ValueError, TimeoutError) as exc:
            print(f"Songs saved. Open the song gate manually: {exc}", file=sys.stderr)


def resume(a):
    out = pathlib.Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tid = a.task_id
    run = find_run(read_meta(out), tid)
    if run and run.get("status") == "done" and run.get("tracks") and all(
            t.get("file") and (out / t["file"]).exists() for t in run["tracks"]):
        show_first_picks(out, tid)
        print(f"task {tid} already downloaded: {', '.join(t['file'] for t in run['tracks'])}")
        return
    try:
        d = record(tid)
    except (RuntimeError, KeyError, TypeError) as e:
        sys.exit(f"could not read task {tid}: {e}")
    if not run:
        (out / UNANSWERED).unlink(missing_ok=True)  # the lost request was found; a song of this list is another one
    state = d.get("state")
    if state == "fail":
        save_run(out, tid, status="failed", error=f"{d.get('failCode')} {d.get('failMsg')}")
        sys.exit(f"Suno failed: {d.get('failCode')} {d.get('failMsg')}")
    if state != "success":
        sys.exit(f"task {tid} not finished yet (state={state}) - try again later: {resume_hint(out, tid)}")
    if finish(out, tid, d) == "done":
        show_first_picks(out, tid)


def ending(path):
    """'natural' if the take fades/rings out, 'cut' if it is still loud in its last second (Suno hard-stopped it),
    'unknown' whenever it could not be measured."""
    try:
        p = pathlib.Path(path)
        if not p.is_file() or p.stat().st_size == 0:
            return "unknown"
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        txt = (r.stdout or "").strip()
        if r.returncode != 0 or not txt:
            return "unknown"
        dur = float(txt.splitlines()[0])  # "N/A" -> ValueError -> unknown
        if not dur > 0 or dur == float("inf"):
            return "unknown"
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-ss", str(max(dur - 1, 0)), "-i", str(p),
                            "-af", "volumedetect", "-f", "null", "-"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        m = re.search(r"mean_volume: (-?[\d.]+|-inf) dB", r.stderr or "")
        if r.returncode != 0 or not m:
            return "unknown"
        return "natural" if float(m.group(1)) < CUT_DB else "cut"
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return "unknown"


def lyrics(a):
    out = pathlib.Path(a.out_dir)
    meta = read_meta(out)
    if not meta:
        sys.exit(f"no suno.json in {out}")
    want = f"song_{int(a.n)}.mp3"
    runs = meta.get("runs") or [{"taskId": meta["taskId"], "tracks": [dict(t, file=f"song_{i}.mp3") for i, t in enumerate(meta["tracks"], 1)]}]
    hit = next(((r["taskId"], t) for r in runs for t in r.get("tracks", []) if t.get("file") == want), None)
    if not hit or not hit[1].get("id"):
        sys.exit(f"no audio id for {want} in suno.json; transcribe with Whisper instead")
    task_id, track = hit
    try:
        res = call("POST", f"{kie.API}/jobs/createTask",
                   {"model": "ai-music-api/timeStamped-lyrics", "input": {"task_id": task_id, "audio_id": track["id"]}})
    except RuntimeError as e:
        sys.exit(f"lyrics failed: {e}")
    if res.get("code") != 200:
        sys.exit(f"lyrics failed: {res}")
    data = res.get("data") or {}
    if "taskId" in data:  # async variant
        try:
            raw = json.loads(wait(data["taskId"]).get("resultJson") or "{}")
        except (TaskFailed, TaskTimeout, RuntimeError) as e:
            sys.exit(f"lyrics failed: {e}")
    else:  # KIE now answers synchronously: data.data.alignedWords
        raw = data
    words = []
    walk(raw, lambda x: words.extend({"word": w["word"], "start": w["startS"], "end": w["endS"]} for w in x.get("alignedWords", [])))
    dest = out / f"lyrics_{a.n}.json"
    dest.write_text(json.dumps(words, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(words)} words -> {dest}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("out_dir"); g.add_argument("--style", required=True); g.add_argument("--title", required=True)
    g.add_argument("--lyrics-file"); g.add_argument("--prompt"); g.add_argument("--gender"); g.add_argument("--model", default="V6")
    g.add_argument("--duration", type=int); g.add_argument("--negative"); g.add_argument("--style-weight", type=float)
    g.add_argument("--show-picks", action="store_true", help="open the first song pick gate immediately if enabled")
    g.add_argument("--over-cap", action="store_true", help="run even if it passes the project's credit cap")
    g.add_argument("--checked", action="store_true", help="the user looked at the KIE log: the unanswered request made no task")
    r = sub.add_parser("resume")
    r.add_argument("out_dir"); r.add_argument("task_id")
    l = sub.add_parser("lyrics")
    l.add_argument("out_dir"); l.add_argument("n")
    args = ap.parse_args(argv)
    {"generate": generate, "resume": resume, "lyrics": lyrics}[args.cmd](args)


if __name__ == "__main__":
    try:
        main()
    except reviews.Blocked as e:
        sys.exit(entitlement.cli_text(e))
