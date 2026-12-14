"""Suno via KIE: generate a song (2 versions) and fetch timestamped lyrics.

  py tools/suno.py generate <out_dir> --style "..." --title "..." [--lyrics-file f.txt | --prompt "..."]
                    [--gender f|m] [--model V6] [--duration 180] [--negative "..."]
      -> out_dir/song_1.mp3, song_2.mp3, suno.json (taskId, audio ids, raw result)
  py tools/suno.py lyrics <out_dir> <1|2>
      -> out_dir/lyrics_<n>.json  [{word, start, end}] from Suno's aligned lyrics
Credits are charged by KIE; quote before running.
"""
import argparse
import json
import pathlib
import sys
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import kie  # noqa: E402

POLL = 10
TIMEOUT = 20 * 60


def wait(task_id):
    deadline = time.time() + TIMEOUT
    while time.time() < deadline:
        d = kie.request("GET", f"{kie.API}/jobs/recordInfo?taskId={task_id}")["data"]
        if d["state"] == "success":
            return d
        if d["state"] == "fail":
            sys.exit(f"Suno failed: {d.get('failCode')} {d.get('failMsg')}")
        time.sleep(POLL)
    sys.exit("Suno timeout")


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


def generate(a):
    inp = {"custom_mode": True, "instrumental": False, "model": a.model, "title": a.title[:80], "style": a.style[:1000]}
    if a.lyrics_file:
        inp["lyrics"] = pathlib.Path(a.lyrics_file).read_text(encoding="utf-8")[:5000]
    if a.prompt:
        inp["prompt"] = a.prompt[:5000]
    if a.gender:
        inp["vocal_gender"] = a.gender
    if a.duration:
        inp["duration"] = a.duration
    if a.negative:
        inp["negative_tags"] = a.negative
    if a.style_weight is not None:
        inp["style_weight"] = a.style_weight
    res = kie.request("POST", f"{kie.API}/jobs/createTask", {"model": "ai-music-api/generate", "input": inp})
    if res.get("code") != 200:
        sys.exit(f"createTask failed: {res}")
    tid = res["data"]["taskId"]
    print(f"suno task {tid}", flush=True)
    d = wait(tid)
    result = json.loads(d.get("resultJson") or "{}")
    out = pathlib.Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    found = tracks(result)
    # number new takes after the ones already there, so "make more" keeps every earlier version
    first = 1 + max([int(p.stem.split("_")[1]) for p in out.glob("song_*.mp3") if p.stem.split("_")[1].isdigit()] or [0])
    for i, t in enumerate(found[:2], first):
        dest = out / f"song_{i}.mp3"
        urllib.request.urlretrieve(t["url"], dest)
        t["file"] = dest.name
        t["ending"] = ending(dest)
        print(f"saved {dest}  ending={t['ending']}" + ("  ← ตัดกลางเพลง ไม่มีตอนจบ" if t["ending"] == "cut" else ""))
    meta_file = out / "suno.json"
    meta = {"taskId": tid, "tracks": found, "credits": d.get("creditsConsumed"), "raw": result}
    runs = json.loads(meta_file.read_text(encoding="utf-8")).get("runs", []) if meta_file.exists() else []
    meta["runs"] = runs + [{"taskId": tid, "tracks": found, "style": a.style}]
    meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"credits used: {d.get('creditsConsumed')}")


def ending(path):
    """'natural' if the take fades/rings out, 'cut' if it is still loud in its last second (Suno hard-stopped it)."""
    import re, subprocess
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                               capture_output=True, text=True).stdout or 0)
    log = subprocess.run(["ffmpeg", "-ss", str(max(dur - 1, 0)), "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    m = re.search(r"mean_volume: (-?[\d.]+)", log)
    return "natural" if not m or float(m.group(1)) < CUT_DB else "cut"


CUT_DB = -30  # last-second loudness above this = song stops mid-music


def lyrics(a):
    out = pathlib.Path(a.out_dir)
    meta = json.loads((out / "suno.json").read_text(encoding="utf-8"))
    want = f"song_{int(a.n)}.mp3"
    runs = meta.get("runs") or [{"taskId": meta["taskId"], "tracks": [dict(t, file=f"song_{i}.mp3") for i, t in enumerate(meta["tracks"], 1)]}]
    hit = next(((r["taskId"], t) for r in runs for t in r["tracks"] if t.get("file") == want), None)
    if not hit or not hit[1].get("id"):
        sys.exit(f"no audio id for {want} in suno.json; transcribe with Whisper instead")
    task_id, track = hit
    res = kie.request("POST", f"{kie.API}/jobs/createTask",
                      {"model": "ai-music-api/timeStamped-lyrics", "input": {"task_id": task_id, "audio_id": track["id"]}})
    if res.get("code") != 200:
        sys.exit(f"lyrics failed: {res}")
    data = res.get("data") or {}
    if "taskId" in data:  # async variant
        raw = json.loads(wait(data["taskId"]).get("resultJson") or "{}")
    else:  # KIE now answers synchronously: data.data.alignedWords
        raw = data
    words = []
    walk(raw, lambda x: words.extend({"word": w["word"], "start": w["startS"], "end": w["endS"]} for w in x.get("alignedWords", [])))
    dest = out / f"lyrics_{a.n}.json"
    dest.write_text(json.dumps(words, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(words)} words -> {dest}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("out_dir"); g.add_argument("--style", required=True); g.add_argument("--title", required=True)
    g.add_argument("--lyrics-file"); g.add_argument("--prompt"); g.add_argument("--gender"); g.add_argument("--model", default="V6")
    g.add_argument("--duration", type=int); g.add_argument("--negative"); g.add_argument("--style-weight", type=float)
    l = sub.add_parser("lyrics")
    l.add_argument("out_dir"); l.add_argument("n")
    args = ap.parse_args()
    generate(args) if args.cmd == "generate" else lyrics(args)
