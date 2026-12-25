"""One running copy per data folder. Windows frees the lock when the process ends, even after a crash."""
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
