"""Safe JSON state files shared by start.py, status.py and clips.py (several processes, Windows).

On Windows os.replace() fails with PermissionError while another process has the target open (the UI
server reads status.json every 2 s), and plain read-modify-write from two processes loses updates. So:
  - update(path, fn)   cross-process lock + fresh read + fn(data) + atomic write, with retries
  - read(path)         retries on PermissionError / half-written JSON; raises if it still fails
  - write(path, data)  unique temp name + replace with retries
Never fall back to {} on a failed read and then write it back — that wipes the file.
"""
import contextlib
import json
import os
import time
import uuid
from pathlib import Path

RETRY_S = 5.0       # how long to keep retrying a busy file
STEP_S = 0.02
LOCK_WAIT_S = 120   # a writer may wait this long for its turn


@contextlib.contextmanager
def lock(path):
    """Exclusive cross-process lock on <path>.lock (msvcrt on Windows, fcntl elsewhere)."""
    lf = Path(path).with_name(Path(path).name + ".lock")
    fh = open(lf, "a+")
    try:
        deadline = time.time() + LOCK_WAIT_S
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)  # blocks (Windows retries ~10 s itself)
                else:
                    import fcntl
                    fcntl.flock(fh, fcntl.LOCK_EX)
                break
            except OSError:
                if time.time() > deadline:
                    raise TimeoutError(f"{lf} is locked by another process")
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        fh.close()


def read(path, default=None):
    """Parsed JSON. Missing file -> default (if given). Busy/half-written -> retry, then raise."""
    p = Path(path)
    deadline = time.time() + RETRY_S
    while True:
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            if default is not None:
                return default
            raise
        except (PermissionError, json.JSONDecodeError):
            if time.time() > deadline:
                raise
            time.sleep(STEP_S)


def write(path, data):
    p = Path(path)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    deadline = time.time() + RETRY_S
    while True:
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            if time.time() > deadline:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(STEP_S)


def update(path, fn, default=None):
    """Locked read-modify-write. fn(data) mutates data in place (or returns a new dict)."""
    with lock(path):
        data = read(path, default)
        out = fn(data)
        data = data if out is None else out
        write(path, data)
        return data
