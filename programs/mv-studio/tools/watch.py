"""Emit one line per event for Claude's Monitor: new jobs and new UI commands.

  JOB <id>                      a job was created in the UI (status queued)
  CMD <id> <json>               the user pressed a button (approve / regen / note) on a gate
Runs forever; poll interval 2 s. Only reports things that appear after it starts,
plus queued jobs that nobody has picked up yet.
"""
import json
import time
from pathlib import Path

PROJECTS = Path(__file__).resolve().parent.parent / "projects"
POLL = 2
seen_jobs, seen_lines = set(), {}

for d in PROJECTS.glob("*"):
    c = d / "commands.jsonl"
    seen_lines[d.name] = sum(1 for _ in open(c, encoding="utf-8")) if c.exists() else 0

while True:
    for st_file in PROJECTS.glob("*/status.json"):
        pid = st_file.parent.name
        try:
            state = json.loads(st_file.read_text(encoding="utf-8")).get("state")
        except (OSError, ValueError):
            continue
        if state == "queued" and pid not in seen_jobs:
            seen_jobs.add(pid)
            print(f"JOB {pid}", flush=True)
        c = st_file.parent / "commands.jsonl"
        if c.exists():
            lines = c.read_text(encoding="utf-8").splitlines()
            for line in lines[seen_lines.get(pid, 0):]:
                print(f"CMD {pid} {line}", flush=True)
            seen_lines[pid] = len(lines)
    time.sleep(POLL)
