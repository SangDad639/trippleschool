"""Video library: every clip kept on this computer, its size, where it went, and removing the ones no longer needed.

  GET  /api/library?before=&q=     clips, newest first, a page at a time, with the room they take
  libraryDelete {id}               remove one clip's files; its job, links and proof of posts stay

The list is read from the folders themselves, so a clip is shown even when its job left the live state long ago.
"""
import os
from pathlib import Path
import re
import shutil

import clip_store
from features import media

PAGE = 24
SCAN = 3000
_ID = re.compile(r"[a-f0-9]{32}")


def _folders(root):
    """(when, id, size) of every stored clip, newest first."""
    base, found = Path(root) / "tasks", []
    if not base.is_dir():
        return found
    with os.scandir(base) as entries:
        for entry in entries:
            if _ID.fullmatch(entry.name):
                try:
                    clip = os.stat(os.path.join(entry.path, media.CLIP))
                except OSError:
                    continue
                if clip.st_size:
                    found.append((clip.st_mtime, entry.name, clip.st_size))
    return sorted(found, reverse=True)


def _record(engine, tasks, ident):
    task = tasks.get(ident)
    if task:
        return task
    with engine.lock:
        return engine.history.full(ident)


def _clip(engine, tasks, ident, at, size):
    task = _record(engine, tasks, ident)
    saved = media.info(engine.root, ident) or {}
    video = (task or {}).get("video") if isinstance((task or {}).get("video"), dict) else {}
    product = (task or {}).get("product") or {}
    return dict(id=ident, at=at, size=size, seconds=video.get("seconds") or saved.get("seconds") or 0,
                width=video.get("width") or 0, height=video.get("height") or 0,
                name=product.get("name") or saved.get("name") or "คลิป", image=product.get("image") or "",
                kind="job" if task else "upload", live=ident in tasks, stage=(task or {}).get("stage", ""),
                legs={k: leg["state"] for k, leg in ((task or {}).get("legs") or {}).items()},
                keep=clip_store.why_kept(task) if task and ident in tasks else "")


def listing(server, before=0.0, text="", limit=PAGE):
    engine = server.engine
    tasks = {t["id"]: t for t in engine.snapshot()["tasks"]}
    every = _folders(engine.root)
    found, last, more = [], 0.0, False
    for looked, (at, ident, size) in enumerate(c for c in every if not before or c[0] < before):
        if len(found) >= limit or looked >= SCAN:
            more = True
            break
        last = at
        clip = _clip(engine, tasks, ident, at, size)
        if not text or text in clip["name"].lower():
            found.append(clip)
    free = shutil.disk_usage(engine.root).free
    return dict(items=found, before=last if more else 0, usage=dict(
        clips=len(every), bytes=sum(c[2] for c in every), free=free, low=free < clip_store.WARN_BELOW))


def page(handler, query):
    first = lambda key: (query.get(key) or [""])[0].strip()[:200]       # noqa: E731
    try:
        before = float(first("before") or 0)
    except ValueError:
        before = 0.0
    return handler.reply(listing(handler.server, before, first("q").lower()))


def delete(server, payload):
    engine, ident = server.engine, str(payload.get("id") or "")
    folder = clip_store.folder_of(engine.root, ident)
    with engine.lock:
        state = engine.get("state")
        task = next((t for t in state["tasks"] if t["id"] == ident), None)
        why = clip_store.why_kept(task) if task else ""
        if why:
            raise ValueError(why + " จึงยังลบคลิปไม่ได้")
        freed = clip_store.remove_files(folder)
        if clip_store.clip_files(folder):
            raise ValueError("ไฟล์คลิปกำลังเปิดอยู่ ปิดวิดีโอแล้วลองอีกครั้ง")
        if not freed:
            raise ValueError("ไม่พบไฟล์คลิปนี้")
        if task:
            clip_store.mark_removed(task, engine.clock())
            engine.commit(state)
    return dict(ok=True, freed=freed)


ACTIONS = dict(libraryDelete=delete)
GETS = {"/api/library": page}
