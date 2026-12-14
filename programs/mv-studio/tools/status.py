"""Update a project's status.json so the MV Studio UI shows progress (used by Claude while working).

  py tools/status.py <id> start "<title>" "<meta>"           job accepted
  py tools/status.py <id> tasks song:สร้างเพลง cast:นักแสดง ...   define the task list (keeps existing states)
  py tools/status.py <id> task <key> run|done|wait|error|todo [--detail "..."] [--credits N] [--preview rel/path]
  py tools/status.py <id> gate <key> "<title>" "<question>" <rel/file> [<rel/file> ...] [--labels "a|b|c"]
  py tools/status.py <id> ungate
  py tools/status.py <id> output "<label>" <rel/file> [--main]
  py tools/status.py <id> message "<text>"
  py tools/status.py <id> done | error "<text>"
  py tools/status.py <id> credits <N>                          add N to creditsUsed

File paths are relative to the project folder; the UI loads them from /projects/<id>/<path>.
"""
import argparse
import datetime
import json
import os
import sys
from pathlib import Path

PROJECTS = Path(__file__).resolve().parent.parent / "projects"


def load(pid):
    f = PROJECTS / pid / "status.json"
    return f, json.loads(f.read_text(encoding="utf-8"))


def save(f, st):
    done = sum(t["state"] == "done" for t in st["tasks"])
    if st["tasks"] and st["state"] != "done":
        st["progress"] = round(done / len(st["tasks"]) * 100)
    st["updated"] = datetime.datetime.now().isoformat(timespec="seconds")
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def last_pick(pid, gate_key):
    """The item number the user chose on a pick gate (latest approve with "pick" in commands.jsonl)."""
    c = PROJECTS / pid / "commands.jsonl"
    if not c.exists():
        return None
    for line in reversed(c.read_text(encoding="utf-8").splitlines()):
        try:
            cmd = json.loads(line)
        except ValueError:
            continue
        if cmd.get("action") == "approve" and cmd.get("pick") and cmd.get("gate") in (gate_key, None):
            return int(cmd["pick"])
    return None


def url(pid, rel):
    return f"/projects/{pid}/{rel.replace(chr(92), '/')}"


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    pid, cmd, rest = a[0], a[1], a[2:]
    if cmd == "claim":  # atomic: only one Claude session may work a job
        try:
            fd = os.open(PROJECTS / pid / ".claimed", os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            # remember which Claude Code transcript is doing the work, so the UI chat can mirror its messages
            recent = [t for t in (Path.home() / ".claude" / "projects").glob("*/*.jsonl")
                      if datetime.datetime.now().timestamp() - t.stat().st_mtime < 300]
            mine = [t for t in recent if f"{pid} claim" in t.read_text(encoding="utf-8", errors="ignore")]
            transcript = max(mine, key=lambda t: t.stat().st_mtime) if mine else ""
            os.write(fd, f"{os.getpid()} {datetime.datetime.now().isoformat(timespec='seconds')} {transcript}".encode())
            os.close(fd)
            print(f"{pid}: claimed")
            return
        except FileExistsError:
            sys.exit(f"{pid}: already claimed by another session - do not work this job")
    f, st = load(pid)
    p = argparse.ArgumentParser()
    if cmd == "start":
        st.update(state="running", title=rest[0], meta=rest[1] if len(rest) > 1 else "", message="กำลังทำงาน")
    elif cmd == "tasks":
        old = {t["key"]: t for t in st["tasks"]}
        st["tasks"] = [old.get(k, {"key": k, "label": lab, "state": "todo", "detail": "", "credits": 0})
                       for k, lab in (x.split(":", 1) for x in rest)]
    elif cmd == "task":
        p.add_argument("key"); p.add_argument("state"); p.add_argument("--detail"); p.add_argument("--credits", type=float); p.add_argument("--preview")
        o = p.parse_args(rest)
        t = next(t for t in st["tasks"] if t["key"] == o.key)
        t["state"] = o.state
        if o.detail is not None: t["detail"] = o.detail
        if o.credits is not None:
            t["credits"] = round(t.get("credits", 0) + o.credits, 2); st["creditsUsed"] = round(st["creditsUsed"] + o.credits, 2)
        if o.preview: st["preview"] = url(pid, o.preview)
        st["state"] = "running"
    elif cmd == "gate":
        p.add_argument("key"); p.add_argument("title"); p.add_argument("question"); p.add_argument("files", nargs="*"); p.add_argument("--labels", default=""); p.add_argument("--pick", action="store_true"); p.add_argument("--text-file")
        o = p.parse_args(rest)
        labels = o.labels.split("|") if o.labels else []
        text = (PROJECTS / pid / o.text_file).read_text(encoding="utf-8") if o.text_file else ""
        st["gate"] = {"key": o.key, "title": o.title, "question": o.question, "pick": o.pick, "text": text,
                      "items": [{"url": url(pid, x), "label": labels[i] if i < len(labels) else ""} for i, x in enumerate(o.files)]}
        st["state"] = "waiting"; st["message"] = o.title
        if o.files and not o.pick: st["preview"] = url(pid, o.files[0])  # pick gates: preview follows the user's choice
    elif cmd == "ungate":
        g = st.get("gate") or {}
        if g.get("pick"):  # show what the user actually picked, not the first option
            n = last_pick(pid, g.get("key"))
            if n and 0 < n <= len(g.get("items", [])):
                st["preview"] = g["items"][n - 1]["url"]
        st["gate"] = None; st["state"] = "running"; st["message"] = "กำลังทำงาน"
    elif cmd == "output":
        p.add_argument("label"); p.add_argument("file"); p.add_argument("--main", action="store_true")
        o = p.parse_args(rest)
        st["outputs"] = [x for x in st["outputs"] if x["url"] != url(pid, o.file)] + [{"label": o.label, "url": url(pid, o.file), "main": o.main}]
    elif cmd == "say":  # chat reply shown in the UI chat box
        st.setdefault("chat", []).append({"text": rest[0], "at": datetime.datetime.now().isoformat(timespec="seconds")})
    elif cmd == "message":
        st["message"] = rest[0]
    elif cmd == "credits":
        st["creditsUsed"] = round(st["creditsUsed"] + float(rest[0]), 2)
    elif cmd == "done":
        st.update(state="done", progress=100, gate=None, message="เสร็จแล้ว")
    elif cmd == "error":
        st.update(state="error", message=rest[0] if rest else "เกิดข้อผิดพลาด")
    else:
        sys.exit(__doc__)
    save(f, st)
    print(f"{pid}: {cmd} ok ({st['state']}, {st.get('progress', 0)}%)")


if __name__ == "__main__":
    main()
