"""Update a project's status.json so the MV Studio UI shows progress (used by Claude while working).

  py tools/status.py <id> claim                                take the job (once per project; a project
                                                               with a "session" in status.json may re-claim)
  py tools/status.py <id> start "<title>" "<meta>"           job accepted
  py tools/status.py <id> tasks song:สร้างเพลง cast:นักแสดง ...   define the task list (keeps existing states)
  py tools/status.py <id> task <key> run|done|wait|error|todo [--detail "..."] [--credits N] [--preview rel/path]
  py tools/status.py <id> gate <key> "<title>" "<question>" <rel/file> [<rel/file> ...] [--labels "a|b|c"]
                               [--pick] [--text-file rel/file.txt]
                               --pick: the user chooses one item; --text-file: show that text in the gate
  py tools/status.py <id> ungate
  py tools/status.py <id> output "<label>" <rel/file> [--main]
  py tools/status.py <id> say "<text>"                       chat reply shown in the UI chat box
  py tools/status.py <id> message "<text>"
  py tools/status.py <id> done | error "<text>"
  py tools/status.py <id> credits <N>                          add N to creditsUsed
  py tools/status.py <id> ack <n>                              command line n (1-based in commands.jsonl) handled

File paths are relative to the project folder; the UI loads them from /projects/<id>/<path>.
"""
import argparse
import datetime
import os
import shutil
import time
import processutil as subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import statusio  # noqa: E402
import entitlement
import reviews

for _s in (sys.stdout, sys.stderr):  # Thai usage / messages must not crash a cp874/cp1252 console
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

PROJECTS = Path(__file__).resolve().parent.parent / "projects"


class Usage(Exception):
    pass


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def finish(st):
    st.setdefault("tasks", [])
    done = sum(t["state"] == "done" for t in st["tasks"])
    if st["tasks"] and st.get("state") != "done":
        st["progress"] = min(99, round(done / len(st["tasks"]) * 100))
    st["updated"] = now()


def url(pid, rel):
    return f"/projects/{pid}/{rel.replace(chr(92), '/')}"


TAKEOVER_QUIET_S = 20 * 60  # the old window's last watch.py heartbeat older than this = it's gone
TRANSCRIPTS = Path.home() / ".claude" / "projects"
TRANSCRIPT_RECENT_S = 120   # only transcripts written this recently can be the one running this claim
TRANSCRIPT_TAIL = 256 * 1024


def my_transcript(pid):
    """The Claude Code transcript that is running `status.py <pid> claim` right now ('' for other AIs).
    Only recently written files are opened, and only their tail is read."""
    needle, best = f"{pid} claim", None
    try:
        recent = [t for t in TRANSCRIPTS.glob("*/*.jsonl") if time.time() - t.stat().st_mtime < TRANSCRIPT_RECENT_S]
    except OSError:
        return ""
    for t in recent:
        try:
            with open(t, "rb") as fh:
                fh.seek(max(0, t.stat().st_size - TRANSCRIPT_TAIL))
                if needle in fh.read().decode("utf-8", errors="ignore") and (best is None or t.stat().st_mtime > best.stat().st_mtime):
                    best = t
        except OSError:
            continue
    return str(best) if best else ""


def listener_alive(d):
    """Another AI window still works this project: it holds .watch.lock or listened recently."""
    lockf = d / ".watch.lock"
    if lockf.exists():
        try:
            fh = open(lockf, "a+")
            try:
                if os.name == "nt":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(fh, fcntl.LOCK_UN)
            finally:
                fh.close()
        except OSError:
            return True  # lock held right now
    try:
        return time.time() - float((d / ".alive").read_text() or 0) < TAKEOVER_QUIET_S
    except (OSError, ValueError):
        return False


def upgrade_free_job(d):
    """An old free-edition project continued by a paying account: keep a copy of job.json, then drop the free mark."""
    path = d / "job.json"
    job = statusio.read(path, {}) if path.is_file() else {}
    if job.get("edition") != "free":
        return False
    backup = d / "job.before-upgrade.json"
    if not backup.exists():
        shutil.copy2(path, backup)
    statusio.write(path, {k: v for k, v in job.items() if k != "edition"})
    return True


def admit(d):
    """Before a project is worked on: the account must be entitled, and an old free project is converted."""
    entitlement.require("claim")
    upgrade_free_job(d)


def claim(pid, fresh_only=False, admitted=False):
    """Atomic: only one Claude session may work a job. Per-project session mode may resume its own claim."""
    d = PROJECTS / pid
    if not d.is_dir():
        sys.exit(f"{pid}: no such project")
    if not admitted:
        admit(d)
    session = statusio.read(d / "status.json", {}).get("session") or ""
    # 3rd field: the session id (server-launched window) or this Claude Code transcript path (simple mode) -
    # start.py mirrors that window's Thai text into the UI chat and spots permission prompts from it
    record = f"{os.getpid()} {now()} {session or my_transcript(pid)}".encode()
    try:
        fd = os.open(d / ".claimed", os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        if fresh_only:
            return False
        if not session and listener_alive(d):
            sys.exit(f"{pid}: already claimed by another session - do not work this job")
        # nobody is listening any more (window closed) or server-launched session: this window takes over.
        # watch.py's lock stops two live windows on one project.
        (d / ".claimed").write_bytes(record)
        print(f"{pid}: claimed (resumed)")
        return
    os.write(fd, record)
    os.close(fd)
    print(f"{pid}: claimed")


def ack(pid, rest):
    """Mark commands.jsonl line n (1-based) as handled: .cmd_cursor = max(cursor, n)."""
    d = PROJECTS / pid
    try:
        n = int(rest[0])
    except (IndexError, ValueError):
        sys.exit("usage: status.py <id> ack <n>   (n = 1-based line number in commands.jsonl)")
    c = d / "commands.jsonl"
    total = len(c.read_text(encoding="utf-8").splitlines()) if c.exists() else 0
    if n < 0 or n > total:
        sys.exit(f"{pid}: ack {n} out of range (commands.jsonl has {total} lines)")
    cur_file = d / ".cmd_cursor"
    with statusio.lock(cur_file):
        try:
            cur = int(cur_file.read_text(encoding="utf-8").strip() or 0)
        except (OSError, ValueError):
            cur = 0
        new = max(cur, n)
        if new != cur or not cur_file.exists():
            statusio.write(cur_file, new)
    print(f"{pid}: ack {n} ok (cursor {new})")


def parse(cmd, rest):
    """Parse arguments before taking the lock (argparse errors exit immediately)."""
    p = argparse.ArgumentParser(prog=f"status.py <id> {cmd}")
    if cmd == "task":
        p.add_argument("key"); p.add_argument("state"); p.add_argument("--detail")
        p.add_argument("--credits", type=float); p.add_argument("--preview")
    elif cmd == "gate":
        p.add_argument("key"); p.add_argument("title"); p.add_argument("question"); p.add_argument("files", nargs="*")
        p.add_argument("--labels", default=""); p.add_argument("--pick", action="store_true"); p.add_argument("--text-file")
    elif cmd == "output":
        p.add_argument("label"); p.add_argument("file"); p.add_argument("--main", action="store_true")
    elif cmd in ("start", "say", "message"):
        p.add_argument("text"); p.add_argument("more", nargs="*")
    elif cmd == "credits":
        p.add_argument("n", type=float)
    elif cmd == "tasks":
        p.add_argument("items", nargs="*")
    elif cmd in ("error", "pause"):
        p.add_argument("text", nargs="?")
    elif cmd not in ("ungate", "done"):
        raise Usage(f"unknown command '{cmd}'")
    o = p.parse_args(rest)
    if cmd == "tasks" and any(":" not in x for x in o.items):
        raise Usage("tasks: each item must be key:label")
    return o


def verify_delivery(pid, st):
    import clips
    import modes
    import timeline
    d = PROJECTS / pid
    mains = [x["url"] for x in st.get("outputs", []) if x.get("main")]
    prefix = url(pid, "")
    if len(mains) != 1 or not mains[0].startswith(prefix):
        raise ValueError("กำหนดไฟล์ MV หลักด้วย output --main ก่อน")
    path = (d / mains[0][len(prefix):]).resolve()
    if not path.is_relative_to(d.resolve()) or not path.is_file():
        raise ValueError("ไม่พบไฟล์ MV หลักในโปรเจกต์")
    plan = d / "clips" / "clips.json"
    if plan.exists():
        cj = clips.load(plan)
        edited = timeline.exists(d)
        clips.check_timeline(d, cj, require_done=not edited)
        if edited and timeline.delivery_problem(d, path):
            raise ValueError(timeline.delivery_problem(d, path))
        if not edited and any((d / "clips" / f"{c['id']}.mp4").stat().st_mtime > path.stat().st_mtime for c in cj["clips"]):
            raise ValueError("มีคลิปใหม่กว่า MV กรุณาประกอบใหม่")
    seconds = clips.duration(d / "song" / "song.mp3")
    if seconds <= 0:
        raise ValueError("อ่านความยาวเพลงไม่ได้")
    clips.check_output(d, path, seconds, modes.size_of(d))


def apply(pid, cmd, o, st):
    st.setdefault("tasks", [])
    if cmd in ("start", "done") or (cmd == "output" and o.main):
        reviews.require(st, "finish" if cmd != "start" else "song")
    if cmd == "task" and o.state in ("run", "wait", "done"):
        gate = st.get("gate") or {}
        if (o.state == "run" and gate and not gate.get("answered") and
                reviews.stage(gate) == o.key and o.key in st.get("reviewSteps", [])):
            # Editing this step retires the old button, never the required decision.
            st.update(gate=None, message="กำลังแก้ไข · ต้องตรวจอีกครั้ง")
        reviews.require(st, o.key)
        if o.state == "run":
            # Starting approved video consumes the plan. Any new footage needs a fresh assembly review.
            reviews.invalidate(st, {"video": "assemble", "props": "scenes"}.get(o.key, o.key))
    if cmd == "start":
        st.update(state="running", title=o.text, meta=o.more[0] if o.more else "", message="กำลังทำงาน")
    elif cmd == "tasks":
        old = {t["key"]: t for t in st["tasks"]}
        st["tasks"] = [old.get(k, {"key": k, "label": lab, "state": "todo", "detail": "", "credits": 0})
                       for k, lab in (x.split(":", 1) for x in o.items)]
    elif cmd == "task":
        t = next((t for t in st["tasks"] if t["key"] == o.key), None)
        if t is None:
            known = ", ".join(x["key"] for x in st["tasks"]) or "none - run 'tasks' first"
            raise Usage(f"task: unknown key '{o.key}' (known: {known})")
        t["state"] = o.state
        if o.detail is not None:
            t["detail"] = o.detail
        if o.credits is not None:
            t["credits"] = round(t.get("credits", 0) + o.credits, 2)
            st["creditsUsed"] = round(st.get("creditsUsed", 0) + o.credits, 2)
        if o.preview:
            st["preview"] = url(pid, o.preview)
        if not st.get("gate"):
            st["state"] = "running"
    elif cmd == "gate":
        labels = o.labels.split("|") if o.labels else []
        gate = {"key": o.key, "title": o.title, "question": o.question, "pick": o.pick, "text": o.text,
                      "items": [{"url": url(pid, x), "label": labels[i] if i < len(labels) else ""}
                                for i, x in enumerate(o.files)]}
        if o.key == "video" and any(t["key"] == "video" and t["state"] == "done" for t in st["tasks"]):
            gate["stage"] = "assemble"
        elif getattr(o, "price", None) is not None:
            gate["credits"] = o.price  # the yes is only for this price (spend.check_price)
        reviews.open_gate(st, gate)
        if o.files and not o.pick:
            st["preview"] = url(pid, o.files[0])  # pick gates: preview follows the user's choice
    elif cmd == "ungate":
        g = st.get("gate") or {}
        if g.get("auto"):
            raise Usage("จุดตรวจอัตโนมัติ ต้องรอให้ watch รับคำยืนยัน")
        reviews.record(st)
        if g.get("pick"):  # show what the user actually picked, not the first option
            n = g["answered"].get("pick")
            if n and 0 < n <= len(g.get("items", [])):
                st["preview"] = g["items"][n - 1]["url"]
        st["gate"] = None; st["state"] = "running"; st["message"] = "กำลังทำงาน"
    elif cmd == "output":
        if o.main:
            for output in st.get("outputs", []):
                output["main"] = False
        st["outputs"] = [x for x in st.get("outputs", []) if x["url"] != url(pid, o.file)] + \
                        [{"label": o.label, "url": url(pid, o.file), "main": o.main}]
    elif cmd == "say":  # chat reply shown in the UI chat box
        st.setdefault("chat", []).append({"text": o.text, "at": now()})
    elif cmd == "message":
        st["message"] = o.text
    elif cmd == "credits":
        st["creditsUsed"] = round(st.get("creditsUsed", 0) + o.n, 2)
    elif cmd == "done":
        try:
            verify_delivery(pid, st)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
            st.update(state="error", progress=min(99, st.get("progress", 0)), message=f"ตรวจไฟล์ MV ไม่ผ่าน: {e}")
        else:
            st.update(state="done", progress=100, gate=None, message="เสร็จแล้ว")
    elif cmd == "error":
        st.update(state="waiting" if st.get("gate") else "error", message=o.text or "เกิดข้อผิดพลาด")
    elif cmd == "pause":  # this window moves to another job; the project can be resumed later
        st.update(state="waiting" if st.get("gate") else "replaced", message=o.text or "พักไว้ · ทำต่อได้ด้วย mv-studio job <id>")
    finish(st)


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    pid, cmd, rest = a[0], a[1], a[2:]
    if cmd == "claim":
        try:
            return claim(pid)
        except entitlement.Denied as e:
            sys.exit(entitlement.cli_text(e))
    if cmd == "ack":
        return ack(pid, rest)
    try:
        o = parse(cmd, rest)
    except Usage as e:
        sys.exit(f"{e}\n{__doc__}")
    if cmd == "gate":
        o.text = (PROJECTS / pid / o.text_file).read_text(encoding="utf-8") if o.text_file else ""
        if o.key == "video":
            import clips
            o.price = clips.first_takes_price(PROJECTS / pid)
    sf = PROJECTS / pid / "status.json"
    if not sf.exists():
        sys.exit(f"{pid}: no status.json at {sf}")
    try:
        st = statusio.update(sf, lambda s: apply(pid, cmd, o, s))
    except entitlement.Denied as e:
        sys.exit(entitlement.cli_text(e))
    except (Usage, reviews.Blocked) as e:
        sys.exit(f"{pid}: {e}")
    if cmd == "done" and st.get("state") != "done":
        sys.exit(st["message"])
    print(f"{pid}: {cmd} ok ({st.get('state')}, {st.get('progress', 0)}%)")


if __name__ == "__main__":
    main()
