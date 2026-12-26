"""Problem reports for the sold build.

A technical problem becomes a short text draft on this computer. Personal data is scrubbed out first, the
person reads (and may shorten) the exact text, and it moves on only when they press the button with the
digest of the text they saw. Nothing here runs Codex, edits program files, or attaches data folders,
profiles, cookies, databases or screenshots.

Where it goes: into the feedback chat on this computer (feedback_host.py), as the person's own message. Their
AI helps there first, and a report reaches the team only after a second button, ส่งให้ทีมงาน. This file never
talks to the network.

Contract for the screen (assets/feedback-issues.js, inside the chat panel):
  ACTIONS issueEdit {id, text} -> the saved draft with ``reviewed`` · issueSend {id, reviewed, scope} · issueDiscard {id}
  public() -> {"issues": [{id, created, stage, kind, text, reviewed}]}
"""
import hashlib
import os
import platform
import re
import sys
import time
from pathlib import Path

from storage import read, write

APP = Path(__file__).resolve().parent
NAME = "Shopee Affiliate Auto"
FOLDER = "issues"
MAX_TEXT = 4000
MAX_SHOWN = 20
_ID = re.compile(r"[a-f0-9]{16}")

CHANGED = "ข้อความเปลี่ยนไปแล้ว อ่านรายงานอีกครั้งก่อนกดใส่ในแชท"
GONE = "รายงานนี้อยู่ในแชทหรือลบไปแล้ว"
SEND_FAILED = "ใส่ในแชทไม่สำเร็จ ลองใหม่อีกครั้ง รายงานยังเก็บไว้ในเครื่อง"

_HIDE = "[ซ่อน]"
# Order matters: whole tokens and URLs go before the shorter patterns that would split them.
_RULES = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), _HIDE),
    (re.compile(r"eyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]{5,}"), "[ซ่อนโทเค็น]"),
    (re.compile(r"(?im)\b((?:set-)?cookie)\s*:[^\r\n]*"), r"\1: " + _HIDE),     # every cookie on the line
    (re.compile(r"(?i)\b(bearer)\s+[^\s\"',;]+"), r"\1 " + _HIDE),
    (re.compile(r"(?i)\b(token|cookie|password|passwd|secret|api[_-]?key|authorization|session)"
                r"(\s*[\"']?\s*[:=]\s*[\"']?)[^\s\"',;]+"), r"\1\2" + _HIDE),
    (re.compile(r"(?i)\b(https?)://([^/\s\"'<>?#]+)[^\s\"'<>]*"), r"\1://\2/…"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[อีเมล]"),
    (re.compile(r"(?i)(?<![\w])(?:[a-z]:[\\/]|\\\\|/(?:users|home)/)(?:[^\\/\"'<>|\r\n]+[\\/])+"), "…\\\\"),
    (re.compile(r"\b(?:sk|ghp|gho|github_pat|xox[abpr]|AKIA|AIza|ya29|GOCSPX)[\w.-]{10,}"), _HIDE),
    (re.compile(r"\b[A-Za-z0-9_+/=-]{40,}\b"), _HIDE),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "[IP]"),
    (re.compile(r"(?<![\w])(?:\+66|0)[-\s]?\d(?:[-\s]?\d){7,8}(?![\w])"), "[เบอร์โทร]"),
    (re.compile(r"\b\d{9,}\b"), "[ตัวเลข]"),
)


def _this_person():
    """The Windows account name shows up in paths and messages; it is never needed to fix a problem."""
    names = {os.environ.get("USERNAME", ""), os.environ.get("USER", "")}
    try:
        names.add(Path.home().name)
    except (RuntimeError, OSError):
        pass
    return {n for n in names if n and n.lower() not in ("user", "admin", "public", "default")}


def scrub(text, extra=()):
    """Remove personal data and secrets. ``extra`` = literal values known to be private (names, serials)."""
    text = str(text or "")
    private = {*extra, *_this_person()}
    for value in sorted({str(v) for v in private if v and len(str(v)) >= 3}, key=len, reverse=True):
        text = text.replace(value, _HIDE)
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return text[:MAX_TEXT]


def digest(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def version():
    try:
        return (APP / "VERSION").read_text(encoding="utf-8-sig").strip()[:32] or "?"
    except OSError:
        return "?"


def _folder(root):
    return Path(root) / FOLDER


def _path(root, ident):
    if not isinstance(ident, str) or not _ID.fullmatch(ident):
        raise ValueError("ไม่พบรายงานนี้")
    return _folder(root) / (ident + ".json")


def _load(root, ident):
    path = _path(root, ident)
    try:
        item = read(path)
    except (OSError, ValueError):
        raise ValueError("ไม่พบรายงานนี้") from None
    if not isinstance(item, dict) or item.get("id") != ident:
        raise ValueError("ไม่พบรายงานนี้")
    return path, item


def compose(task, kind, detail=""):
    lines = [f"{NAME} {version()}",
             f"Windows {platform.release()} · Python {sys.version_info.major}.{sys.version_info.minor}",
             f"งาน {task.get('id', '?')} ขั้น {task.get('stage', '?')}",
             f"ปัญหา {kind}"]
    if detail:
        lines.append(str(detail))
    return "\n".join(lines)


def draft(root, task, kind, detail="", extra=()):
    """One draft per task, problem, stage and program version. Returns the saved draft."""
    key = "|".join((str(task.get("id")), str(kind), str(task.get("stage")), version()))
    ident = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    path = _path(root, ident)
    if path.exists():
        try:
            return read(path)
        except (OSError, ValueError):
            pass    # a damaged draft is replaced by a fresh one
    item = dict(id=ident, created=time.time(), status="draft", stage=str(task.get("stage", ""))[:40], task=task.get("id"),
                kind=scrub(kind)[:80], text=scrub(compose(task, kind, detail), extra))
    write(path, item)
    return item


def drafts(root):
    found = []
    for file in _folder(root).glob("*.json"):
        try:
            item = read(file)
        except (OSError, ValueError):
            continue
        if isinstance(item, dict) and item.get("status") == "draft" and _ID.fullmatch(str(item.get("id"))):
            found.append(item)
    return sorted(found, key=lambda i: i.get("created", 0), reverse=True)[:MAX_SHOWN]


def solved(root, task_id):
    """That job got past its problem by itself: a report nobody has touched is no longer offered."""
    for item in drafts(root):
        if item.get("task") == task_id and not item.get("edited"):
            write(_path(root, item["id"]), dict(item, status="solved", text="", at=time.time()))


def edit(root, ident, text):
    """The person may shorten or reword the text. It is scrubbed again; it can never gain private data."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("ใส่ข้อความรายงาน")
    path, item = _load(root, ident)
    if item.get("status") != "draft":
        raise ValueError(GONE)
    item = dict(item, text=scrub(text.strip()), edited=time.time())
    write(path, item)
    return dict(item, reviewed=digest(item["text"]))


def discard(root, ident):
    path, item = _load(root, ident)
    write(path, dict(item, status="discarded", text="", at=time.time()))
    return {"discarded": ident}


def send(root, ident, reviewed, deliver):
    """Hand on exactly the text the person reviewed. Changed text or a failure hands on nothing.
    ``deliver(text)`` raises ValueError with a Thai reason, or anything else, when it did not work."""
    path, item = _load(root, ident)
    if item.get("status") != "draft":
        raise ValueError(GONE)
    text = item.get("text", "")
    if not isinstance(reviewed, str) or reviewed != digest(text) or scrub(text) != text:
        raise ValueError(CHANGED)
    try:
        deliver(text)
    except ValueError:
        raise
    except Exception:
        raise ValueError(SEND_FAILED) from None
    write(path, dict(item, status="chat", at=time.time()))
    return {"chat": ident}


def public(server, state):
    return {"issues": [dict(id=i["id"], created=i.get("created", 0), stage=i.get("stage", ""),
                            kind=i.get("kind", ""), text=i.get("text", ""), reviewed=digest(i.get("text", "")))
                       for i in drafts(server.engine.root)]}


def _into_chat(server, scope):
    """The person's own message in the chat of the account that was on the screen when they read the text."""
    def deliver(text):
        import feedback_host
        feedback_host.service(server).add_user(dict(scope=scope, kind="bug", text=text))
    return deliver


ACTIONS = {
    "issueEdit": lambda server, p: edit(server.engine.root, p.get("id"), p.get("text")),
    "issueSend": lambda server, p: send(server.engine.root, p.get("id"), p.get("reviewed"),
                                        _into_chat(server, p.get("scope"))),
    "issueDiscard": lambda server, p: discard(server.engine.root, p.get("id")),
}
