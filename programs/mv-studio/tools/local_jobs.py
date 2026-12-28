"""Longer work on this computer (finished files, checks), started from the page and followed by it.

One at a time per project, in its own process so closing the page or restarting the app does not stop it.
edit/work.json = {id, kind, args, state: run|done|error, percent, step, error, files, notes, pid, at}
"""
import datetime
import os
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import entitlement
import processutil as subprocess
import reviews
import statusio

START_S = 20  # a job that has no process yet after this long never started


def file_of(d):
    return Path(d) / "edit" / "work.json"


def _outputs(kind):
    def work(d, args, report):
        import outputs
        report(0, "กำลังสร้างไฟล์")
        return {"files": [outputs.make(d, kind, args, lambda share: report(share))]}
    return work


def _module(name, function="work"):
    def work(d, args, report):
        return getattr(__import__(name), function)(d, args, report)
    return work


KINDS = {**{k: _outputs(k) for k in ("sub", "clip", "canvas", "lyric", "visualizer", "review", "hook_shape")},
         "release": _module("release_pack"), "check": _module("quality"),
         "teaser": _module("release_pack", "teaser_work"),
         "teaser_preview": _module("teaser", "preview"), "teaser_export": _module("teaser"),
         "compare": _module("new_master", "compare_work"), "master": _module("new_master", "replace_work")}


def current(d):
    """The last job of this project, or None. A job whose process is gone is an error."""
    import clips
    try:
        job = statusio.read(file_of(d))
    except (FileNotFoundError, ValueError):
        return None
    if job["state"] == "run" and not clips.pid_alive(job.get("pid")) and (job.get("pid") or time.time() - job["began"] > START_S):
        return {**job, "state": "error", "error": "โปรแกรมปิดก่อนทำเสร็จ กดทำอีกครั้งได้"}
    return job


def start(d, kind, args, spawn=None):
    d = Path(d)
    if kind not in KINDS or not isinstance(args, dict):
        raise reviews.Blocked("ไม่รู้จักงานนี้")
    entitlement.require("assemble")
    path = file_of(d)
    path.parent.mkdir(exist_ok=True)
    with statusio.lock(path):
        now = current(d)
        if now and now["state"] == "run":
            raise reviews.Blocked("กำลังทำอีกไฟล์อยู่ รอให้เสร็จก่อน")
        job = {"id": uuid.uuid4().hex[:12], "kind": kind, "args": args, "state": "run", "percent": 0, "step": "", "error": "", "files": [],
               "notes": [], "pid": None, "began": time.time(), "at": datetime.datetime.now().isoformat(timespec="seconds")}
        statusio.write(path, job)
    (spawn or _spawn)(d, job["id"])
    return current(d)


def _spawn(d, job_id):
    log = (file_of(d).with_name("work.log")).open("wb")
    flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    with log:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), str(d), job_id], stdin=subprocess.DEVNULL, stdout=log, stderr=log, **flags)


def _entry(d, path):
    path = Path(path).resolve()
    rel = path.relative_to(Path(d).resolve()).as_posix()
    return {"url": f"/projects/{quote(Path(d).name)}/{quote(rel)}?v={int(path.stat().st_mtime)}", "name": path.name, "size": path.stat().st_size}


def run(d, job_id):
    """The work itself (in its own process)."""
    d = Path(d).resolve()
    path = file_of(d)

    def put(**fields):
        def fn(job):
            if job["id"] != job_id:
                raise SystemExit("another job took over")
            job.update(fields)
        return statusio.update(path, fn)
    job, told = put(pid=os.getpid()), [0.0]

    def report(share, step=None):
        if step is None and time.time() - told[0] < .5:
            return
        told[0] = time.time()
        put(percent=min(99, round(share * 100)), **({"step": step} if step is not None else {}))
    try:
        result = KINDS[job["kind"]](d, job["args"], report)
        put(state="done", percent=100, step="", files=[_entry(d, f) for f in result.get("files", [])], notes=result.get("notes", []),
            **({"result": result["result"]} if "result" in result else {}))
    except (reviews.Blocked, entitlement.Denied) as e:
        put(state="error", error=str(e))
    except Exception as e:  # noqa: BLE001 - whatever went wrong must reach the page
        put(state="error", error=f"ทำไม่สำเร็จ ({type(e).__name__}) ลองอีกครั้ง หรือแจ้งปัญหาที่ปุ่มสีเขียว")
        raise


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
