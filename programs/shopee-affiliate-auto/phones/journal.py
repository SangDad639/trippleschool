"""What this program remembers of a press on the phone: ``tasks/<id>/phone/journal.json``.

One entry per kind ("draft", "post"): ``{"phase": "pressing", "at", "serial"}`` is written before the send
button is touched, ``{"phase": "sent", "receipt"}`` once the app was seen to take it. "pressing" on its own
means nobody knows, and the button is never pressed again until a person has looked in the Shopee app:

* ``confirm_press`` — the person found the post (or the draft): it becomes a receipt marked as their word.
* ``forget_press`` — there is none: the old journal and the record of that run are set aside as evidence,
  never deleted, and one fresh send is allowed.

Both refuse while this very task is being driven on a phone.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import threading

from .media import clip_name

_ID = re.compile(r"[a-f0-9]{32}")
_ASIDE = "{stem}.set-aside-{stamp}{n}.json"
RUNNING = "กำลังทำงานนี้อยู่บนมือถือ รอให้ขั้นตอนนี้จบก่อน"
SEEN_SENT = ("โปรแกรมเห็นแอป Shopee รับงานนี้แล้ว จึงไม่เปิดให้ส่งใหม่ เพื่อกันโพสต์ซ้ำ · เลือก “โพสต์แล้ว” "
             "หรือถ้าในแอปไม่มีจริง ให้นำคลิปนี้เข้าคิวใหม่เป็นอีกงาน")
NEVER_PRESSED = "โปรแกรมไม่เคยกดส่งงานนี้บนมือถือ จึงยืนยันว่าโพสต์แล้วไม่ได้ · เลือก “ไม่มีโพสต์จริง” เพื่อส่งใหม่"

_driven = set()
_guard = threading.Lock()


def kind_of(intent):
    return "draft" if intent == "draft" else "post"


def now_text():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def write(path, data):
    """Atomic and on the disk before it returns: the journal is the only memory of a press."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    with open(temp, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temp, path)


def read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def folder_of(root, task_id):
    if not _ID.fullmatch(str(task_id or "")):
        raise ValueError("รหัสงานไม่ถูกต้อง")
    return Path(root) / "tasks" / task_id / "phone"


@contextmanager
def driving(root, task_id):
    """While a run of this task is alive nobody may settle its press by hand."""
    key = str(folder_of(root, task_id))
    with _guard:
        _driven.add(key)
    try:
        yield
    finally:
        with _guard:
            _driven.discard(key)


def _settling(root, task_id):
    """The task's phone folder, its journal (None: there but unreadable; {}: none yet)."""
    folder = folder_of(root, task_id)
    if str(folder) in _driven:
        raise ValueError(RUNNING)
    path = folder / "journal.json"
    found = read(path)
    if found is None and path.exists():
        return folder, None
    return folder, found if isinstance(found, dict) else {}


def _set_aside(folder, stem, copy=False):
    """Move (or copy) ``stem``.json to a name of its own, so nothing later writes over it."""
    path = folder / f"{stem}.json"
    if not path.exists():
        return
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    names = (_ASIDE.format(stem=stem, stamp=stamp, n=f"-{n}" if n else "") for n in range(1000))
    name = next(n for n in names if not (folder / n).exists())
    (shutil.copyfile if copy else os.rename)(path, folder / name)


def forget_press(root, task_id, intent):
    """A person looked in the Shopee app and it is not there: allow one fresh send. The old journal and run
    record stay beside the new ones. False when this kind was never pressed (nothing to forget).
    Raises ValueError (Thai) while the task runs, or when the app was seen to take it."""
    with _guard:
        folder, journal = _settling(root, task_id)
        kind = kind_of(intent)
        if journal is not None and not journal.get(kind):
            return False
        if journal and journal[kind].get("phase") == "sent":
            raise ValueError(SEEN_SENT)
        kept = {k: v for k, v in (journal or {}).items() if k != kind}
        _set_aside(folder, "journal", copy=True)    # cut off here, the press still stands and is asked about again
        if kept:
            write(folder / "journal.json", kept)
        else:
            (folder / "journal.json").unlink()
        _set_aside(folder, "run")
        return True


def confirm_press(root, task_id, intent):
    """A person found it in the Shopee app: the receipt, marked ``"confirmedBy": "person"``. Asking twice gives
    the same receipt, and one the program saw itself is returned as it is. Raises ValueError (Thai) while the
    task runs, or when this program never pressed send for it."""
    with _guard:
        folder, journal = _settling(root, task_id)
        kind = kind_of(intent)
        if journal is not None and not journal.get(kind):
            raise ValueError(NEVER_PRESSED)
        entry = (journal or {}).get(kind) or {}
        if entry.get("phase") == "sent" and entry.get("receipt"):
            return entry["receipt"]
        run = read(folder / "run.json")
        shots = [n for n in (run or {}).get("evidence", []) if isinstance(n, str)] if isinstance(run, dict) else []
        receipt = dict(kind=kind, clip=clip_name(task_id), phone=str(entry.get("serial") or "")[-4:],
                       at=entry.get("at") or now_text(),
                       confirmedBy="person", confirmedAt=now_text(), evidence=shots)
        if journal is None:
            _set_aside(folder, "journal")
        write(folder / "journal.json", {**(journal or {}), kind: dict(phase="sent", receipt=receipt)})
        return receipt


def kept_shots(folder):
    """Screenshot names that belong to a press set aside: a new run must not write over them."""
    found = set()
    for path in Path(folder).glob("run.set-aside-*.json"):
        run = read(path)
        found |= {n for n in (run or {}).get("evidence", []) if isinstance(n, str)} if isinstance(run, dict) else set()
    return found
