"""Index completed renders and preserve their captions when reusing a clip."""
import hashlib
import json
import shutil
import uuid
from pathlib import Path


def metadata(path):
    try:
        if not path.is_symlink():
            data = json.loads(path.read_text(encoding="utf8"))
            if isinstance(data, dict):
                return data
    except (OSError, ValueError):
        pass
    return {}


def video_id(folder, path):
    if path.parent == folder / "library":
        return path.stem
    return hashlib.sha256(str(path).encode()).hexdigest()[:32]


def task_versions(root, channel):
    """Group finished renders by task, merging library copies with their originals."""
    folder = (root / channel["id"]).resolve()
    if not folder.is_relative_to(root.resolve()):
        return {}
    tasks = {t["id"]: t for t in channel["tasks"]
             if t["state"] in ("queued", "ready", "making", "sending", "pending")}
    versions = {key: {} for key in tasks}

    def include(key, path, current=False):
        try:
            p = path.resolve()
            if not p.is_relative_to(folder) or p.suffix.lower() != ".mp4" or not p.is_file():
                return
            stat = p.stat()
            if not stat.st_size:
                return
        except (OSError, RuntimeError):
            return
        token = video_id(folder, p)
        item = versions[key].setdefault(token, dict(id=token, modified=stat.st_mtime, current=False))
        if current:
            item["current"] = True

    for path in (folder / "chat-motion").glob("*/clip.mp4"):
        key, sep, suffix = path.parent.name.rpartition("-")
        if sep and suffix and key in tasks:
            include(key, path)
    for key, task in tasks.items():
        for field in ("file", "previousPath", "previewPath"):
            if task.get(field):
                include(key, Path(task[field]), field == "file")
    return {key: sorted(items.values(), key=lambda v: (v["modified"], v["id"]), reverse=True)
            for key, items in versions.items() if len(items) > 1}


def archive_pilot(channel):
    """Keep the library entry without giving the render a schedule or copying the MP4."""
    pilot = channel.get("pilot")
    if pilot and pilot.get("state") == "ready" and pilot.get("file"):
        channel.setdefault("pilotVideos", {})[pilot["id"]] = {
            k: pilot[k] for k in ("file", "title", "story", "caption", "direction", "seconds", "deck", "index")
            if k in pilot
        }


def rows(root, channels):
    found = {}
    for channel in list(channels.values()):
        folder = (root / channel["id"]).resolve()
        if not folder.is_relative_to(root.resolve()):
            continue
        pilots = list(channel.get("pilotVideos", {}).values())
        if channel.get("pilot", {}).get("state") == "ready":
            pilots.append(channel["pilot"])
        tasks = pilots + channel["tasks"]
        by_path = {Path(t["file"]).resolve(): t for t in tasks if t.get("file")}
        files = list(folder.glob("chat-motion/*/clip.mp4"))
        files.extend(Path(t[key]) for t in tasks for key in ("file", "previousPath", "previewPath") if t.get(key))
        for p in files:
            p = p.resolve()
            if not p.is_relative_to(folder) or p.suffix.lower() != ".mp4" or not p.is_file():
                continue
            copied = p.parent == folder / "library"
            token = video_id(folder, p)
            if copied and token in found:
                continue
            plan = metadata(p.with_suffix(".json") if copied else p.parent / "plan.json")
            task = by_path.get(p, {})
            caption = str(plan.get("caption") or task.get("caption") or "")[:1500]
            title = str(plan.get("title") or task.get("title") or caption or "คลิปจากคลัง")[:120]
            found[token] = dict(id=token, channel=channel["id"], channelName=channel["config"]["name"],
                title=title, caption=caption or title, story=plan.get("story") or task.get("story") or caption or title,
                direction=plan.get("direction") or task.get("direction",""), seconds=plan.get("seconds") if copied else task.get("seconds"),
                modified=p.stat().st_mtime, path=str(p))
    return sorted(found.values(), key=lambda r:r["modified"], reverse=True)


def copy_into(folder, row):
    library = folder / "library"
    library.mkdir(exist_ok=True)
    if library.resolve() != folder.resolve() / "library":
        raise ValueError("ตรวจตำแหน่งคลังวิดีโอ")
    target = library / (row["id"] + ".mp4")
    source = Path(row["path"])
    if source != target.resolve():
        temp = library / uuid.uuid4().hex
        try:
            shutil.copyfile(source, temp)
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    meta = {k:row[k] for k in ("title","caption","story","direction","seconds")}
    temp = library / uuid.uuid4().hex
    temp.write_text(json.dumps(meta), encoding="utf8")
    temp.replace(target.with_suffix(".json"))
    return target
