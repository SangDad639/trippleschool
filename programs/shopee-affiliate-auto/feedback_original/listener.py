import json
import time
from pathlib import Path

def read_text(path, default=""):
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return default


LISTENER_QUIET_S = 30  # watch.py --next-job polls every 2 s and is re-run right after each WAIT


def listener_info():
    """The AI waiting for the next ▶ (watch.py --next-job): {alive, agent, imageTool}."""
    raw = read_text(PROJECTS / ".listener", "")
    try:
        info = json.loads(raw) if raw.startswith("{") else {"t": float(raw or 0)}
    except ValueError:
        info = {}
    alive = time.time() - float(info.get("t") or 0) < LISTENER_QUIET_S
    tool = info.get("imageTool") if info.get("imageTool") in ("gpt-image", "nano-banana") else None
    return {"alive": alive, "agent": info.get("agent") if alive else None, "imageTool": tool if alive else None}


def listener_alive():
    """Some AI window is running `watch.py --next-job` right now (ready to take the next ▶)."""
    return listener_info()["alive"]


