"""Wait for the next UI event, then exit — works with ANY agent CLI (no long-running watcher needed).

Kept for agents still following 1.0.x instructions. Since 1.1 the skill uses tools/watch.py instead:
  --next-job --wait 240            a new unclaimed project (JOB <id> | WAIT)
  --job <id> --next --wait 240     that project's unhandled commands (CMD <id> <n> <json> | WAIT | DUPLICATE),
                                   each acknowledged with `status.py <id> ack <n>` once handled.

  py tools/wait_event.py [--timeout 240] [--state <file>]
Prints every new event and exits as soon as there is at least one:
  JOB <id>                 a job was created in the UI (status queued)
  CMD <id> <json>          the user pressed a button / typed in the chat
or prints NO_EVENT after --timeout seconds (kept under ~4 min because agent CLIs cut long commands:
opencode 2 min, Codex 5 min). The agent simply runs it again in a loop.
What has been reported is remembered in a state file (default projects/.events_seen.json), so nothing is
reported twice and nothing is lost between runs. First run: existing commands count as seen; queued jobs
that nobody picked up are reported.
"""
import argparse
import json
import time
from pathlib import Path

PROJECTS = Path(__file__).resolve().parent.parent / "projects"
POLL = 2


def load_state(f):
    try:
        s = json.loads(f.read_text(encoding="utf-8"))
        return set(s.get("jobs", [])), dict(s.get("lines", {})), True
    except (OSError, ValueError):
        return set(), {}, False


def scan(seen_jobs, seen_lines):
    events = []
    for st_file in sorted(PROJECTS.glob("*/status.json")):
        pid = st_file.parent.name
        try:
            state = json.loads(st_file.read_text(encoding="utf-8")).get("state")
        except (OSError, ValueError):
            continue
        if state == "queued" and pid not in seen_jobs:
            seen_jobs.add(pid)
            events.append(f"JOB {pid}")
        c = st_file.parent / "commands.jsonl"
        if c.exists():
            lines = c.read_text(encoding="utf-8").splitlines()
            events += [f"CMD {pid} {line}" for line in lines[seen_lines.get(pid, 0):]]
            seen_lines[pid] = len(lines)
    return events


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=float, default=240)
    ap.add_argument("--state", default=str(PROJECTS / ".events_seen.json"))
    a = ap.parse_args()
    PROJECTS.mkdir(exist_ok=True)
    state_file = Path(a.state)
    seen_jobs, seen_lines, existed = load_state(state_file)
    if not existed:  # first run: old commands are history, not new events
        for d in PROJECTS.glob("*"):
            c = d / "commands.jsonl"
            if c.exists():
                seen_lines[d.name] = sum(1 for _ in open(c, encoding="utf-8"))
    deadline = time.time() + a.timeout
    events = []
    while True:
        events = scan(seen_jobs, seen_lines)
        if events or time.time() >= deadline:
            break
        time.sleep(POLL)
    state_file.write_text(json.dumps({"jobs": sorted(seen_jobs), "lines": seen_lines}), encoding="utf-8")
    print("\n".join(events) if events else "NO_EVENT — run wait_event.py again", flush=True)


if __name__ == "__main__":
    main()
