"""Small JSON files written so a crash never leaves half a file."""
import json
import os
from pathlib import Path


class FolderInUse(RuntimeError):
    """Another running copy already owns this data folder."""


def lock_folder(folder):
    """Claim ``folder`` for this process. Close the returned descriptor to release it."""
    import msvcrt
    handle = os.open(Path(folder) / "app.lock", os.O_RDWR | os.O_CREAT)
    try:
        msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
    except OSError:
        os.close(handle)
        raise FolderInUse("โปรแกรมเปิดอยู่แล้ว") from None
    return handle


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    temp.replace(path)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))
