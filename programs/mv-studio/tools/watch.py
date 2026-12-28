"""Emit one line per event for Claude's Monitor: new jobs and new UI commands.

  py -u tools/watch.py --job <id>   ONE project (normal mode: one Claude session per project)
      DUPLICATE <id>    another watcher already holds projects/<id>/.watch.lock -> this one exits (code 0)
      JOB <id>          once, if the job is still queued (start working it)
      CMD <id> <n> <json>
                        a button press / chat message not handled yet; n = its 1-based line number in
                        commands.jsonl. When it is handled, run `py tools/status.py <id> ack <n>`.
                        Only acks move projects/<id>/.cmd_cursor (= number of handled lines), so a restarted
                        watcher re-prints every command after the cursor (unacked), each once per watcher.
      While running it holds an exclusive lock on projects/<id>/.watch.lock (the server reads that as
      "this project's window is alive") and touches projects/<id>/.alive every poll.
  py -u tools/watch.py              all projects (legacy): JOB for queued jobs, CMD <id> <json> for new commands.
Runs forever; poll interval 2 s.
"""
import argparse
import re
import processutil as subprocess
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import statusio  # noqa: E402
import entitlement  # noqa: E402
import feedback  # noqa: E402  (💬 chat messages for the AI: FEEDBACK <n> <json>)

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # Thai notes must reach Claude intact
PROJECTS = Path(__file__).resolve().parent.parent / "projects"
POLL = 2
WAIT_S = 540  # under a typical 10-minute command timeout


def lines(d):
    """Complete lines of commands.jsonl (a line still being appended - no newline, not valid JSON - waits)."""
    c = d / "commands.jsonl"
    try:
        text = c.read_text(encoding="utf-8")
    except (FileNotFoundError, PermissionError, UnicodeDecodeError):
        return []
    ls = text.splitlines()
    if ls and not text.endswith("\n"):
        try:
            json.loads(ls[-1])
        except ValueError:
            ls.pop()
    return ls


def status(d):
    try:
        return json.loads((d / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def first_cursor(d):
    """No cursor yet (project from before cursors): commands newer than the last status update are unhandled."""
    ls, updated = lines(d), status(d).get("updated", "")
    n = len(ls)
    while n:
        try:
            at = json.loads(ls[n - 1]).get("at", "")
        except (ValueError, AttributeError):
            n -= 1  # malformed line: step over it
            continue
        if str(at) > updated:
            n -= 1
            continue
        break
    return n


def read_cursor(cursor, last):
    try:
        return int(cursor.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return last  # busy / mid-replace: keep the last good value


def hold_lock(path):
    """Exclusive non-blocking lock on byte 0 for the whole process lifetime. None if someone else has it."""
    fh = open(path, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    return fh  # keep the handle referenced: closing it releases the lock


def one(pid):
    d = PROJECTS / pid
    if not d.is_dir():
        sys.exit(f"no such project: {d}")
    if status(d).get("state") == "queued" and blocked("claim"):
        return
    held = hold_lock(d / ".watch.lock")  # noqa: F841 - must stay open for the process lifetime
    if held is None:
        print(f"DUPLICATE {pid}", flush=True)
        return
    cursor = d / ".cmd_cursor"
    if not cursor.exists():
        with statusio.lock(cursor):
            if not cursor.exists():
                statusio.write(cursor, first_cursor(d))
    if status(d).get("state") == "queued":
        print(f"JOB {pid}", flush=True)
    acked = printed = 0
    while True:
        try:
            (d / ".alive").write_text(str(time.time()))  # heartbeat: this project's Claude window is listening
        except OSError:
            pass
        acked = read_cursor(cursor, acked)
        ls = lines(d)
        printed = min(printed, len(ls))  # file replaced/shortened: never point past its end
        for n in range(max(acked, printed) + 1, len(ls) + 1):
            if ls[n - 1].strip():
                print(f"CMD {pid} {n} {ls[n - 1]}", flush=True)
        printed = max(printed, len(ls))
        time.sleep(POLL)


def every():
    seen_jobs, seen = set(), {d.name: len(lines(d)) for d in PROJECTS.glob("*")}
    while True:
        for st_file in PROJECTS.glob("*/status.json"):
            d, pid = st_file.parent, st_file.parent.name
            if status(d).get("state") == "queued" and pid not in seen_jobs:
                seen_jobs.add(pid)
                print(f"JOB {pid}", flush=True)
            ls = lines(d)
            for line in ls[seen.get(pid, 0):]:
                print(f"CMD {pid} {line}", flush=True)
            seen[pid] = len(ls)
        time.sleep(POLL)


def completed_tasks(d, names):
    """Read only the named bg.py exit markers, not old jobs in this project."""
    for name in names:
        f = d / "work" / "bg" / f"{name}.exit"
        try:
            code = int(f.read_text().strip())
        except (FileNotFoundError, PermissionError, ValueError):
            continue  # bg.py may still be writing the code
        yield f"{'DONE' if code == 0 else 'FAILED'} {name} (exit {code})"


ACCESS_RETRY_S = 5  # how often a waiting AI asks again while the user logs in, installs or gets back online


def blocked(action):
    """True (and say why) when the account may not start new work: the AI must stop and tell the user."""
    try:
        entitlement.require(action)
    except entitlement.Denied as e:
        print(entitlement.cli_text(e), flush=True)
        return True
    return False


class AccessWait:
    """A refused start. The user can solve some of them in the page: say so once and keep listening."""

    def __init__(self):
        self.noted, self.retry_at = "", 0.0

    def due(self):
        return time.monotonic() >= self.retry_at

    def keep_waiting(self, refusal):
        if refusal.state not in entitlement.WAITABLE:
            print(entitlement.cli_text(refusal), flush=True)
            return False
        if refusal.state != self.noted:
            print(f"NOTE {refusal.state}: {refusal}", flush=True)
        self.noted, self.retry_at = refusal.state, time.monotonic() + ACCESS_RETRY_S
        return True


def dispatch_idle(d):
    """An automatic button can arrive between listener calls. Use the same lock and consumer."""
    held = hold_lock(d / ".watch.lock")
    if held is None:
        return
    with held:
        import flow
        cursor = read_cursor(d / ".cmd_cursor", -1)
        entries = lines(d)
        if cursor < 0 or len(entries) != cursor + 1:
            return
        cmd = json.loads(entries[-1])
        try:
            step = flow.consume(d, len(entries), cmd)
        except entitlement.Denied as e:
            print(f"BLOCKED {e}", flush=True)
            return
        if isinstance(step, str):
            statusio.write(d / ".auto_notice", dict(step=step, n=len(entries)))


def next_cmds(pid, wait, until_bg=(), review=None):
    """Block until this project has unacked commands, print them, exit. Works for any AI that can run a command."""
    d = PROJECTS / pid
    if not d.is_dir():
        sys.exit(f"no such project: {d}")
    held = hold_lock(d / ".watch.lock")
    # A just-clicked automatic decision may be handing off to bg.py.
    for _ in range(12):
        if held is not None:
            break
        time.sleep(.08)
        held = hold_lock(d / ".watch.lock")
    if held is None:
        print(f"DUPLICATE {pid}", flush=True)
        return
    with held:
        return listen(d, wait, until_bg, review)


def listen(d, wait, until_bg, review):
    pid = d.name
    if review is not None:
        import flow
        try:
            flow.review(d, review)
        except (flow.StopFlow, ValueError) as exc:
            sys.exit(str(exc))
    cursor = d / ".cmd_cursor"
    if not cursor.exists():
        with statusio.lock(cursor):
            if not cursor.exists():
                statusio.write(cursor, first_cursor(d))
    deadline = time.time() + wait
    notice = d / ".auto_notice"
    if notice.exists() and (not until_bg or list(until_bg) == ["suno"]):
        sent = statusio.read(notice)
        current = status(d).get("flowStep") or {}
        if current.get("n") == sent["n"]:
            until_bg = (sent["step"],)
        else:
            notice.unlink(missing_ok=True)
    heartbeat = feedback_at = 0
    access = AccessWait()
    while True:
        if time.monotonic() >= heartbeat:
            heartbeat = time.monotonic() + 2
            try:
                (d / ".alive").write_text(str(time.time()))
            except OSError:
                pass
        acked = read_cursor(cursor, 0)
        ls = lines(d)
        new = [(n, ls[n - 1]) for n in range(acked + 1, len(ls) + 1) if ls[n - 1].strip()]
        if new and access.due():
            # Wait for the status/command pair to commit, including failed-write rollback.
            with statusio.lock(d / "status.json"):
                if lines(d) != ls:
                    continue
            if len(new) == 1 and status(d).get("flowEnabled"):
                import flow
                n, line = new[0]
                try:
                    cmd = json.loads(line)
                except ValueError:
                    cmd = None
                try:
                    step = flow.consume(d, n, cmd)
                except entitlement.Denied as e:  # the approval stays unanswered in the queue
                    if not access.keep_waiting(e):
                        return
                    continue
                if step is True:
                    return
                if step:
                    # Stay in Python until there is a result or another user request.
                    until_bg = (step,)
                    continue
            for n, line in new:
                print(f"CMD {pid} {n} {line}", flush=True)
            return
        if time.monotonic() >= feedback_at:
            feedback_at = time.monotonic() + .5
            if print_feedback():
                return
        ready = list(completed_tasks(d, until_bg))
        if ready and list(until_bg) == ["suno"] and ready[0].startswith("DONE"):
            st = status(d)
            if (st.get("gate") or {}).get("auto") == "analysis" and st.get("flowEnabled"):
                until_bg = ()
                continue
        if ready:
            if notice.exists() and statusio.read(notice)["step"] in until_bg:
                notice.unlink(missing_ok=True)
            print("\n".join(ready), flush=True)
            return
        remaining = deadline - time.time()
        if remaining <= 0:
            print(f"WAIT {pid}", flush=True)
            return
        time.sleep(min(remaining, 0.08))


def print_feedback():
    """💬 chat messages nobody answered yet -> `FEEDBACK <n> <json>` (see skills/mv-studio/references/feedback.md)."""
    todo = feedback.pending()
    for m in todo:
        print(f"FEEDBACK {m['n']} {json.dumps(m, ensure_ascii=False)}", flush=True)
    return bool(todo)


# Which AI runs this watcher: walk up the parent processes (the agent launched our shell).
AGENT_PROCS = [("codex", "codex"), ("antigravity", "antigravity"), ("gemini", "gemini"), ("grok", "grok"),
               ("copilot", "copilot"), ("opencode", "opencode"), ("qwen", "qwen"), ("claude", "claude")]
IMAGE_TOOLS = ("none", "gpt-image", "nano-banana")


def detect_agent():
    """'codex' | 'antigravity' | 'claude' | … | 'unknown' — from the names/paths of our ancestor processes."""
    try:
        if os.name == "nt":
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,ExecutablePath"
                                  " | ConvertTo-Json -Compress"], capture_output=True, text=True, timeout=20).stdout
            procs = {p["ProcessId"]: p for p in json.loads(out or "[]")}
        else:
            out = subprocess.run(["ps", "-eo", "pid=,ppid=,comm="], capture_output=True, text=True, timeout=10).stdout
            procs = {int(a): {"ProcessId": int(a), "ParentProcessId": int(b), "Name": c, "ExecutablePath": c}
                     for a, b, c in (l.split(None, 2) for l in out.splitlines() if l.strip())}
        pid, hops = os.getpid(), 0
        while pid in procs and hops < 25:
            p = procs[pid]
            text = f"{p.get('Name') or ''} {p.get('ExecutablePath') or ''}".lower()
            for key, name in AGENT_PROCS:
                if key in text:
                    return name
            pid, hops = p.get("ParentProcessId"), hops + 1
    except Exception:
        pass
    return "unknown"


def next_job(wait, image_tool="none", prepare=False):
    """Block until a project is queued and nobody has claimed it; print JOB <id> (newest first).
    Meanwhile projects/.listener says which AI waits and whether it can make images itself (the UI offers it)."""
    deadline = time.time() + wait
    agent = detect_agent()
    access = AccessWait()
    while True:
        try:
            (PROJECTS / ".listener").write_text(json.dumps({"t": time.time(), "agent": agent, "imageTool": image_tool}))
        except OSError:
            pass
        queued = [f.parent.name for f in PROJECTS.glob("*/status.json")
                  if not (f.parent / ".claimed").exists() and status(f.parent).get("state") == "queued"]
        if print_feedback():
            return
        if queued and access.due():
            pid = max(queued)
            try:
                if prepare and agent != "claude":  # Claude transcript lookup needs a literal manual claim
                    import flow
                    if not flow.prepare(PROJECTS / pid):
                        continue
                else:
                    entitlement.require("claim")
                    print(f"JOB {pid}", flush=True)
                return
            except entitlement.Denied as e:
                if not access.keep_waiting(e):
                    return
        if time.time() > deadline:
            print("WAIT", flush=True)
            return
        time.sleep(0.5)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="MV Studio events. Simple mode (any AI): --next-job, then --job ID --next.")
    ap.add_argument("--job")
    ap.add_argument("--review", metavar="SUMMARY", help="open the video confirmation and listen immediately")
    ap.add_argument("--prepare", action="store_true", help="claim and initialize new jobs and prepare audio")
    ap.add_argument("--next", action="store_true", help="with --job: wait for unacked commands, print them, exit")
    ap.add_argument("--next-job", action="store_true", help="wait for a new unclaimed project, print JOB <id>, exit")
    ap.add_argument("--wait", type=int, default=WAIT_S, help="seconds to wait before printing WAIT (default %(default)s)")
    ap.add_argument("--image-tool", default="none", choices=IMAGE_TOOLS,
                    help="with --next-job: your OWN built-in image generator that can SAVE a file (Codex: gpt-image, "
                         "Antigravity/Gemini: nano-banana). The UI then offers it so the user saves KIE credits.")
    ap.add_argument("--until-bg", nargs="+", default=[], metavar="NAME",
                    help="with --job ID --next, return on any named bg.py completion or UI event")
    a = ap.parse_args()
    if a.until_bg and (not a.job or not a.next or a.next_job or
                       any(not re.fullmatch(r"[\w.-]+", name) or name in (".", "..") for name in a.until_bg)):
        ap.error("--until-bg requires --job ID --next and plain task names")
    if a.next_job:
        next_job(a.wait, a.image_tool, a.prepare)
    elif a.job and a.next:
        next_cmds(a.job, a.wait, a.until_bg, a.review)
    else:
        one(a.job) if a.job else every()
