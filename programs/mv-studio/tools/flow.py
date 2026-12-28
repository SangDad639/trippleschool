"""Small deterministic transitions for new watch --prepare jobs. No background agent required."""
import argparse
import hashlib
import json
import math
import re
import shutil
import processutil as subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import status
import statusio
import entitlement
import reviews
import modes
import spend
import stills

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
TASKS = [("song", "เพลง"), ("analyze", "วิเคราะห์เพลง"), ("story", "เรื่องราว"),
         ("cast", "นักแสดง + ตัวประกอบ"), ("scenes", "ฉาก"), ("props", "พร็อพ"),
         ("clips", "วางคลิปทีละบรรทัด"), ("video", "วิดีโอทีละคลิป"), ("finish", "ประกอบ ซับ")]


class StopFlow(Exception):
    """An approval no longer covers the action or an input needs human review."""


def pro(job):
    return job.get("edition") != "free" and (ROOT / "pro/PRO.md").is_file()


def tasks_of(job):
    """[(key, label)] of the steps this job needs."""
    if modes.of(job)["kind"] == "pictures":
        return modes.PICTURE_TASKS
    full = pro(job)
    named = {"scenes": "ฉาก 4 มุม", "finish": "ประกอบ เกรดสี ซับ"} if full else {}
    return [(k, named.get(k, label)) for k, label in TASKS if full or k != "props"]


def job_for(d):
    job = statusio.read(d / "job.json")
    if d.resolve().parent != status.PROJECTS.resolve() or job.get("id") != d.name:
        raise StopFlow("Wrong project")
    return job


def task(st, key, state, detail=""):
    t = next(t for t in st["tasks"] if t["key"] == key)
    t.update(state=state, detail=detail)


def launch(d, name, *args):
    subprocess.run([sys.executable, str(TOOLS / "bg.py"), "start", name, "--",
                    sys.executable, str(TOOLS / "flow.py"), *args], cwd=d, check=True)


def run_tool(d, script, *args):
    subprocess.run([sys.executable, str(ROOT / script), *args], cwd=d, check=True)


def prepare(d):
    job_for(d)  # right folder, before anything in it may change
    status.admit(d)
    job = job_for(d)
    song = job["song"]
    full = pro(job)
    own = song.get("mode") == "have"
    link = song.get("link" if own else "reference") or ""
    source = song.get("file" if own else "referenceFile")
    name = "own-audio" if own else "ref-audio"
    auto = full and (source or (link.startswith("https://") and "spotify.com" not in link.lower()))

    def init(st):
        if st.get("state") != "queued" or st.get("gate") or st.get("tasks"):
            raise StopFlow("Existing work, inspect status before resuming")
        tasks = [dict(key=k, label=label, state="todo", detail="", credits=0) for k, label in tasks_of(job)]
        st.update(tasks=tasks, state="running", flowEnabled=True, message="กำลังเตรียมเพลง",
                  meta=" · ".join(filter(None, [str(song.get("genre") or ""),
                                                str(job.get("models", {}).get("videoRes") or "")])))
        task(st, "song", "run")
        status.finish(st)

    if status.claim(d.name, fresh_only=True, admitted=True) is False:
        return False
    (d / ".alive").write_text(str(time.time()))
    cur = d / ".cmd_cursor"
    with statusio.lock(cur):
        if not cur.exists():
            statusio.write(cur, 0)
    statusio.update(d / "status.json", init)
    print(f"JOB {d.name}", flush=True)
    print("PREPARED claimed, tasks ready, song running. Read job.json now.", flush=True)
    if auto:
        launch(d, name, "audio")
    return True


def audio(d):
    entitlement.require("work")
    job = job_for(d)
    song = job["song"]
    own = song["mode"] == "have"
    source = song.get("file" if own else "referenceFile")
    dest = d / ("song/song_1.mp3" if own else "reference/ref.mp4")
    dest.parent.mkdir(exist_ok=True)
    if dest.exists() or not pro(job):
        raise StopFlow("Check existing audio or edition")
    if source:
        src = Path(source).resolve(strict=True)
        if (src.parent not in ((ROOT / "library/uploads").resolve(), Path.home() / "Downloads")
                or src.suffix.lower() not in (".mp3", ".mp4", ".wav", ".m4a", ".webm", ".flac", ".mov", ".ogg")
                or not src.is_file()):
            raise StopFlow("Use an uploaded audio file")
        shutil.copyfile(src, dest)
    else:
        run_tool(d, "tools/fetch_song.py" if own else "pro/tools/fetch_ref.py",
                 song["link" if own else "reference"], str(dest))
    if own:
        analyze(d, 1, own=True)
    else:
        run_tool(d, "pro/tools/stems.py", "layers", "reference/ref.mp4", "reference/layers.json",
                 "--sections", "reference/song.json", "--analyze")


def sections(words, downs):
    # Tags can span several aligned words. Ignore instrumental directions inside a tag.
    result, counts, tag = [], {}, None
    for word in words:
        for char in word["word"]:
            if char == "[":
                tag = ""
            elif tag is not None and char == "]":
                match = re.match(r"\s*(pre[- ]?chorus|verse|chorus|hook|intro|outro|bridge|instrumental|solo|break)(?![a-z])",
                                 tag, re.I)
                tag = None
                if match:
                    k = re.sub("[- ]", "", match[1].lower())
                    start = next((t for t in downs if t >= word["start"]), None)
                    if start is not None and (not result or start > result[-1][0]):
                        counts[k] = counts.get(k, 0) + 1
                        result.append([start, k + str(counts[k]), 4])
            elif tag is not None:
                tag += char
    if result and result[0][0] > 0:
        result.insert(0, [0, "intro", 4])
    return result


def analyze(d, pick, own=False):
    import clips
    import suno
    job = job_for(d)
    reviews.check_project(d, "analyze")
    out = d / "song"
    (d / "work").mkdir(exist_ok=True)
    if any((out / f).exists() for f in ("song.mp3", "lyrics_words.json", "lines.json")):
        raise StopFlow("Existing song analysis, inspect before continuing")
    shutil.copyfile(out / f"song_{pick}.mp3", out / "song.mp3")
    bm = d / "work/beatmap.json"
    with ThreadPoolExecutor(1) as pool:
        beat = pool.submit(run_tool, d, "pro/craft/beatmap.py", "song/song.mp3", str(bm)) if pro(job) else None
        if own:
            lang = {"ไทย": "th", "อังกฤษ": "en", "ญี่ปุ่น": "ja", "เกาหลี": "ko", "จีน": "zh"}.get(job["song"].get("language"), "auto")
            run_tool(d, "pro/craft/transcribe.py", "song/song.mp3", "song/lines.json", "--lang", lang)
        else:
            words_file = out / f"lyrics_{pick}.json"
            if not words_file.exists():
                suno.lyrics(SimpleNamespace(out_dir=out, n=pick))
            words = statusio.read(words_file)
            lines = clips.lines_from_words(words)
            if not lines:
                raise StopFlow("No timed lyrics, check the song before continuing")
            statusio.write(out / "lyrics_words.json", words)
            statusio.write(out / "lines.json", lines)
        if beat:
            beat.result()
            data = statusio.read(bm)
            marks = [] if own else sections(words, data["downbeats"])
            if marks:
                data["sections"] = marks
                statusio.write(bm, data)
            else:
                print("Check section names against the lyrics before clip planning.")
    mode = (job.get("style") or {}).get("videoMode")
    if clips.match_reference(d):
        print("วางคลิปหลังแกะภาพครบทุกช็อตแล้ว ใช้ clips.py plan ตามโหมดที่เลือก")
    elif modes.of(job)["kind"] == "pictures":
        print("Nothing is filmed in this job. Follow modes.py brief.")
    elif modes.of(job)["kind"] == "part":
        print("Run modes.py cut now, then the story. Only those seconds are planned and filmed.")
    elif "reviewSteps" in statusio.read(d / "status.json"):
        print("Run clips.py plan after story and enabled visual reviews are approved.")
    elif mode in ("parts45", "clips") and not (d / "clips/clips.json").exists():
        clips.plan(SimpleNamespace(project=d, min=2.5, max=10, bars=4, parts=44 if mode == "parts45" else 0, force=False))

    def done(st):
        if st.get("state") != "running" or st.get("gate"):
            raise StopFlow("Status changed during analysis")
        task(st, "song", "done")
        task(st, "analyze", "done")
        st.update(message="วิเคราะห์เพลงแล้ว · " + ("เตรียมภาพ" if modes.of(job)["kind"] == "pictures" else "เตรียมเรื่องราว"), preview=status.url(d.name, "song/song.mp3"))
        status.finish(st)
    statusio.update(d / "status.json", done)


def clip_args(d, dry, ids=("todo",)):
    return SimpleNamespace(project=d, ids=list(ids), res=None, dry=dry, redo=False, force=False,
                           parallel=0, over_cap=False)


def fresh(c):
    return c.get("state") == "todo" and not c.get("task") and not c.get("version") and bool(re.fullmatch(r"c\d+", c["id"]))


def next_batch(d, cj):
    """(clips to confirm now, "hook" | "rest" | ""): the chosen hook first, then everything else."""
    import hook
    import timeline
    first, rest = hook.rows(timeline.view(d), cj) if timeline.exists(d) else ([], cj["clips"])
    variant = statusio.read(d / "job.json", {}).get("aspectVariant")
    if first and (variant or all(map(fresh, cj["clips"]))):
        missing = [c for c in first if c.get("state") != "done"]
        if missing and all(map(fresh, missing)):
            return missing, "hook"
    todo = [c for c in rest if c.get("state") != "done"]  # parts of an old film on a new song are done already
    if todo and all(map(fresh, todo)) and all(c.get("state") == "done" for c in first):
        return todo, "rest" if first else ""
    raise StopFlow("Only a fresh plan can start automatically")


def video_plan(d, st):
    import clips
    job = job_for(d)
    res = clips.video_resolution(d) or "480P"
    cj = statusio.read(d / "clips/clips.json")
    rows, batch = next_batch(d, cj)
    secs = sum(clips.call_window(c)[1] for c in rows if not c.get("still"))
    cost = secs * clips.RATE[res]
    cap = spend.cap_of(d) - spend.reserve_left(d)
    used, waiting = float(st["creditsUsed"]), spend.held_everywhere(d, {c["id"] for c in rows})
    if not (math.isfinite(cap) and 0 <= used <= cap - waiting - cost):
        raise StopFlow("Missing or insufficient budget, review required")
    digest = hashlib.sha256(json.dumps([job, cj, used], sort_keys=True).encode())
    paths = {d / "song/song.mp3"}
    if clips.vocal_checks_enabled(d):
        paths.update((d / "song").glob("lyrics_words.json"))
        paths.update((d / "song").glob("lines.json"))
    paths.update((d / "clips").glob("_*.txt"))
    paths.update((d / "clips").glob("_shotmap.json"))
    matched = clips.match_reference(d)
    if matched:
        paths.add(d / "reference/shots.json")
    samples = {}
    for c in rows:
        paths.add(d / "clips" / (c["id"] + ".txt"))
        if c.get("still"):
            paths.update(filter(None, [stills.picture(d, c["id"])]))
        for path, kind, *_ in clips.refs_for(d, c):
            paths.add(path)
            if path.with_suffix(".txt").exists():
                paths.add(path.with_suffix(".txt"))
            if path.with_suffix(".sides.json").exists():
                paths.add(path.with_suffix(".sides.json"))
            key = kind.split()[0]
            if key in ("character", "location"):
                samples.setdefault(key, path)
    for path in sorted(paths):
        rel = path.resolve().relative_to(d).as_posix()
        digest.update(json.dumps(rel).encode())
        with path.open("rb") as f:
            h = hashlib.sha256()
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
            digest.update(h.digest())
    items = [dict(url=status.url(d.name, path.relative_to(d).as_posix()),
                  label="นักแสดง" if key == "character" else "ฉากหลัก") for key, path in samples.items()]
    style = job.get("style") or {}
    pace = f"ตามต้นฉบับ {len(statusio.read(d / 'reference/shots.json'))} ช็อต" if matched else style.get('cut') or '-'
    grade = "ตามต้นฉบับ" if matched and style.get("matchGrade") else style.get("grade") or "-"
    what = {"hook": "ยืนยันสร้างท่อนฮุกก่อน", "rest": "ยืนยันสร้างส่วนที่เหลือของเพลง"}.get(batch, "ยืนยันสร้างวิดีโอ")
    count = {"hook": "สร้างเฉพาะท่อนฮุก", "rest": "สร้างส่วนที่เหลือ ฮุกใช้ภาพเดิม"}.get(batch, "สร้างทั้งหมด")
    text = (f"# {what}\n{count} {len(rows)} คลิป · {secs} วินาทีที่คิดเงิน · {res}\n"
            f"ประมาณ {cost} เครดิต (~฿{cost * 0.17:.2f}) · ใช้แล้ว {used:g} จาก {cap:g} เครดิต\n"
            f"{clips.aspect(d)} · จังหวะ {pace}"
            f" · โทนสี {grade} · ซับ {style.get('subtitles') or 'ปิด'}")
    return digest.hexdigest(), cost, items, text, cj, [c["id"] for c in rows], batch


ASK = {"": "กด ✓ ตกลง เพื่อเริ่มสร้างทั้งเพลง", "hook": "กด ✓ ตกลง เพื่อสร้างท่อนฮุกก่อน ส่วนที่เหลือจะถามราคาอีกครั้ง",
       "rest": "กด ✓ ตกลง เพื่อสร้างส่วนที่เหลือของเพลง"}


def pending(d):
    f = d / "commands.jsonl"
    return len(f.read_text(encoding="utf8").splitlines()) if f.exists() else 0


def review(d, summary):
    import clips
    entitlement.require("work")
    st = statusio.read(d / "status.json")
    if not (st.get("flowEnabled") or "reviewSteps" in st) or st.get("state") != "running" or st.get("gate"):
        raise StopFlow("Review requires a running project with no open decision")
    reviews.require(st, "video")
    digest, cost, items, text, _, ids, batch = video_plan(d, st)
    clips.run(clip_args(d, True, ids))
    if summary:
        text += "\n" + summary
    (d / "video").mkdir(exist_ok=True)
    (d / "video/confirm.md").write_text(text, encoding="utf8")
    def open_gate(state):
        if (state.get("flowStep") or {}).get("state") in ("queued", "running"):
            raise StopFlow("Existing worker is active")
        cursor = statusio.read(d / ".cmd_cursor", 0)
        if state != st or pending(d) != cursor:
            raise StopFlow("Handle pending changes first")
        gate = dict(key="video-" + uuid.uuid4().hex, auto="video", digest=digest, credits=cost, items=items, summary=summary,
                    nextCommand=cursor + 1,
                    title="ยืนยันสร้างวิดีโอ", question=ASK.get(batch, ASK[""]), text=text, pick=False)
        task(state, "video", "wait")
        state["flowEnabled"] = True  # from here Python sends what was approved, also for a project claimed by hand
        reviews.open_gate(state, gate)
        status.finish(state)
    statusio.update(d / "status.json", open_gate)


def reprice(d):
    """The plan changed while its price waited for an answer: count it again and ask again. Sends nothing."""
    import contextlib
    import io
    path = d / "status.json"
    entitlement.require("work")

    def reopen(st):
        gate = st.get("gate") or {}
        if reviews.stage(gate) != "video" or not gate.get("stale") or gate.get("answered"):
            raise reviews.Blocked("ราคานี้ยังตรงกับแผน ไม่ต้องคิดใหม่")
        if pending(d) != statusio.read(d / ".cmd_cursor", 0):
            raise reviews.Blocked("AI กำลังทำตามข้อความก่อนหน้า รอสักครู่แล้วกดอีกครั้ง")
        waiting["gate"] = gate
        st.update(gate=None, state="running")
    waiting = {}
    statusio.update(path, reopen)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            review(d, waiting["gate"].get("summary") or "")
    except (Exception, SystemExit) as e:
        def restore(st):
            if not st.get("gate"):
                st.update(gate=waiting["gate"], state="waiting")
        statusio.update(path, restore)
        raise reviews.Blocked(PRICE_AGAIN.get(str(e)) or f"คิดราคาใหม่ไม่สำเร็จ · {e}") from e


PRICE_AGAIN = {"Missing or insufficient budget, review required": "ราคาใหม่เกินเพดานงบของงานนี้ ลดจำนวนวินาทีหรือเพิ่มเพดานก่อน"}


def consume(d, n, cmd):
    if not isinstance(cmd, dict) or cmd.get("action") != "approve" or cmd.get("files") or cmd.get("clip"):
        return False
    gate = statusio.read(d / "status.json").get("gate") or {}
    if gate.get("auto") in ("analysis", "video", "assemble"):
        entitlement.require("approve")  # before the approval is consumed, so it is still there later
    def take(st):
        g = st.get("gate") or {}
        ans = g.get("answered") or {}
        step = g.get("auto")
        pick = cmd.get("pick")
        if (not st.get("flowEnabled") or st.get("state") != "waiting" or step not in ("analysis", "video", "assemble")
                or not cmd.get("at") or cmd.get("gate") != g.get("key") or pending(d) != n
                or cmd.get("token") != g.get("token")
                or ans != dict(at=cmd["at"], pick=pick, note=cmd.get("note", ""))):
            raise StopFlow()
        if step == "video" and n != g.get("nextCommand"):
            raise StopFlow()
        if step == "analysis":
            if type(pick) is not int or not 1 <= pick <= len(g["items"]):
                raise StopFlow()
            label = g["items"][pick-1].get("label") or f"อันที่ {pick}"
            if cmd.get("note") not in ("", None, "เลือก " + label):
                raise StopFlow()
            task(st, "song", "done")
            task(st, "analyze", "run")
        elif pick is not None or cmd.get("note"):
            raise StopFlow()
        else:
            task(st, "video" if step == "video" else "finish", "run")
        reviews.record(st)
        msg = {"video": "กำลังตรวจงบและส่งวิดีโอ", "analysis": "กำลังวิเคราะห์เพลง", "assemble": "กำลังประกอบ MV"}
        st.update(state="running", gate=None, message=msg[step],
                  flowStep=dict(step=step, n=n, pick=pick, digest=g.get("digest"), state="queued"))
        status.finish(st)
    try:
        st = statusio.update(d / "status.json", take)
    except StopFlow:
        return False
    step = st["flowStep"]["step"]
    status.ack(d.name, [str(n)])
    try:
        launch(d, step, "worker", str(n))
    except (OSError, subprocess.CalledProcessError):
        failed(d, n)
        print(f"FAILED {step} could not launch, inspect status.json")
        return True
    return step


def failed(d, n, reason=""):
    def mark(st):
        current = st.get("flowStep") or {}
        if current.get("n") == n:
            current["state"] = "failed"
            if st.get("state") == "running" and not st.get("gate"):
                st["message"] = reason or "หยุดรอตรวจสอบ · ตรวจงานเดิมก่อนทำต่อ"
            status.finish(st)
    statusio.update(d / "status.json", mark)


def video(d, current):
    import clips
    import kie
    balance = float(kie.request("GET", f"{kie.API}/chat/credit")["data"])
    st = statusio.read(d / "status.json")
    digest, cost, _, _, approved, ids, batch = video_plan(d, st)
    if (st.get("flowStep") != current or st.get("state") != "running" or st.get("gate")
            or pending(d) != current["n"] or digest != current["digest"]):
        if digest != current["digest"]:  # the price was confirmed for something else
            statusio.update(d / "status.json", lambda state: reviews.invalidate(state, "video"))
        raise StopFlow("Plan or commands changed, review again")
    if not math.isfinite(balance) or balance < cost:
        raise StopFlow("Insufficient credits")
    def guard():
        latest = statusio.read(d / "status.json")
        if (pending(d) != current["n"] or latest.get("state") != "running" or latest.get("gate")
                or latest.get("flowStep") != current
                or not (latest.get("approvals") or {}).get("video")):
            raise StopFlow("New command or paused, check before continuing")
    args = clip_args(d, False, ids)
    args.approved, args.guard = approved, guard
    clips.run(args)
    if batch == "hook":
        return show_hook(d, current)
    check = job_for(d).get("checkpoints", {}).get("eachVideo", True)
    def ready(state):
        if state.get("state") != "running" or state.get("gate") or state.get("flowStep") != current:
            raise StopFlow("Video ready, inspect status")
        task(state, "video", "done")
        if check:
            gate = dict(key="assemble-" + uuid.uuid4().hex, auto="assemble", title="ตรวจวิดีโอ",
                        question="ดูคลิปที่ไทม์ไลน์ กดตกลงเพื่อประกอบเป็น MV", pick=False, text="", items=[])
            reviews.open_gate(state, gate)
        else:
            task(state, "finish", "run")
            state["message"] = "กำลังประกอบ MV"
        status.finish(state)
    statusio.update(d / "status.json", ready)
    return not check


def show_hook(d, current):
    """The hook is made: put it together and let the user judge it before the rest is priced."""
    import clips
    clips.assemble(SimpleNamespace(project=d, out="final/hook.mp4", hook=True))
    complete = all(c["state"] == "done" for c in statusio.read(d / "clips/clips.json")["clips"])

    def ready(state):
        if state.get("state") != "running" or state.get("gate") or state.get("flowStep") != current:
            raise StopFlow("Hook ready, inspect status")
        items = [dict(url=status.url(d.name, "final/hook.mp4"), label="ท่อนฮุก")]
        if complete:
            task(state, "video", "done")
            reviews.open_gate(state, dict(key="assemble-" + uuid.uuid4().hex, auto="assemble", title="ท่อนฮุกเสร็จแล้ว",
                                          pick=False, text="", question="คลิปครบแล้ว กด ✓ เพื่อประกอบ MV ทั้งเพลง · 0 เครดิต", items=items))
        else:
            reviews.invalidate(state, "video")  # that price was for the hook only
            reviews.open_gate(state, dict(key="hook-" + uuid.uuid4().hex, stage="hook", title="ท่อนฮุกเสร็จแล้ว", pick=False, text="",
                                          question="พอใจแล้วกด ✓ เพื่อดูราคาส่วนที่เหลือของเพลง · ท่อนฮุกจะใช้ภาพชุดนี้ ไม่สร้างซ้ำ",
                                          items=items))
        status.finish(state)
    statusio.update(d / "status.json", ready)
    return False


OUTAGE_RETRY_S = 10
OUTAGE_LIMIT_S = 300


def require_through_outage(action, limit=OUTAGE_LIMIT_S):
    """The user already approved this step: wait out a short outage instead of losing the approval. Real refusals
    stop at once."""
    deadline = time.monotonic() + limit
    while True:
        try:
            return entitlement.require(action)
        except entitlement.Denied as e:
            if e.state != "unreachable" or time.monotonic() >= deadline:
                raise
        time.sleep(OUTAGE_RETRY_S)


def worker(d, n):
    try:
        require_through_outage("work")
    except entitlement.Denied as e:
        failed(d, n, f"ยังไม่ได้เริ่ม · {e}")
        raise
    def claim(st):
        current = st.get("flowStep") or {}
        if (current.get("n") != n or current.get("state") != "queued" or st.get("state") != "running"
                or st.get("gate") or not st.get("flowEnabled")):
            raise StopFlow("Approval already used or inactive")
        current["state"] = "running"
    current = statusio.update(d / "status.json", claim)["flowStep"]
    try:
        job_for(d)
        if pending(d) != n:
            raise StopFlow("Handle new messages first")
        step = current["step"]
        if step == "analysis":
            analyze(d, current["pick"])
        elif step == "assemble" or (step == "video" and video(d, current)):
            import clips
            if pending(d) != n:
                raise StopFlow("Check new messages before assembly")
            if step == "assemble":  # the user just approved exactly these pictures
                import timeline
                timeline.approve(d)
            clips.assemble(SimpleNamespace(project=d, out="final/mv_raw.mp4"))
        def finish(st):
            if st.get("flowStep") == current:
                st["flowStep"]["state"] = "done"
                status.finish(st)
        statusio.update(d / "status.json", finish)
    except (Exception, SystemExit):
        failed(d, n)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["audio", "worker", "review"])
    parser.add_argument("n", nargs="?", type=int)
    parser.add_argument("--summary", default="")
    args = parser.parse_args()
    folder = Path.cwd().resolve()
    try:
        if args.command == "audio":
            audio(folder)
        elif args.command == "review":
            review(folder, args.summary)
        else:
            worker(folder, args.n)
    except (StopFlow, reviews.Blocked) as e:
        sys.exit(entitlement.cli_text(e))
    except Exception as e:
        sys.exit(f"Stopped: {type(e).__name__}. Check existing files and task IDs before retrying.")

