"""Remove local projects after typed confirmation, retaining a recovery copy."""
import uuid

import core
import studio


def details(key):
    d = core.project(key)
    root = core.DATA.resolve()
    if d.is_symlink() or d.resolve().parent != root or not d.is_dir():
        raise ValueError("ไม่พบงานนี้")
    job = core.read(d/"job.json") if (d/"job.json").exists() else {}
    draft = core.read(d/"draft.json") if (d/"draft.json").exists() else {}
    if not job and not draft:
        raise ValueError("ไม่พบงานนี้")
    status = core.read(d/"status.json") if (d/"status.json").exists() else {}
    busy = key in studio.ACTIVE or key in studio.FILLING or key in studio.daily_content.BUILDING or status.get("state") in ("running","queued")
    if job.get("series"):
        raise ValueError("ลบจากการ์ดโปรเจกต์หลักพร้อมประวัติรายวัน")
    for child in list(studio.routine.members(d))[1:]:
        if child.is_symlink() or child.resolve().parent!=root:
            raise ValueError("ตำแหน่งรอบรายวันไม่ถูกต้อง")
        busy |= child.name in studio.ACTIVE or studio.routine.get(child,"status").get("state") in ("running","queued")
    return dict(id=key, name=studio.routine.get(d,"title").get("name") or job.get("page") or job.get("keyword") or draft.get("state",{}).get("keyword") or "โปรเจกต์ใหม่",
                confirmation="ลบ #"+key[-4:], busy=busy)


def remove(key, confirmation):
    with core.LOCK:
        info = details(key)
        if not isinstance(confirmation,str) or confirmation.strip() != info["confirmation"]:
            raise ValueError("พิมพ์คำยืนยันให้ตรงกับข้อความที่แสดง")
        if info["busy"]:
            raise ValueError("งานนี้กำลังทำงาน รอให้จบหรือพักงานก่อนลบ")
        d = core.project(key)
        trash = core.DATA/".trash"
        deleted = core.DATA/".deleted"
        for path in (trash,deleted):
            if path.is_symlink() or path.resolve().parent != core.DATA.resolve():
                raise ValueError("ตำแหน่งเก็บงานที่ลบไม่ถูกต้อง")
        token = uuid.uuid4().hex
        destination = trash/(key+"-"+token)
        # All source/destination paths are within the verified local project root.
        trash.mkdir(exist_ok=True)
        marker = deleted/(key+".json")
        daily_path = core.ROOT/"daily.json"
        daily = core.read(daily_path) if daily_path.exists() else {}
        owns_daily = daily.get("enabled") and daily.get("job",{}).get("id")==key
        children=list(studio.routine.members(d))[1:]
        core.write(marker,dict(id=key,folder=destination.name,time=core.now().isoformat()))
        moved = False
        moved_children=[]
        try:
            d.rename(destination)
            moved = True
            if children:
                (destination/"rounds").mkdir()
            for child in children:
                target=destination/"rounds"/child.name
                child.rename(target)
                moved_children.append((child,target))
                core.write(deleted/(child.name+".json"),dict(id=child.name,folder=str(target.relative_to(trash)),time=core.now().isoformat()))
            if owns_daily:
                core.write(daily_path,dict(daily,enabled=False))
        except Exception:
            for child,target in reversed(moved_children):
                target.rename(child)
                (deleted/(child.name+".json")).unlink(missing_ok=True)
            if moved_children:
                (destination/"rounds").rmdir()
            if moved:
                destination.rename(d)
            marker.unlink(missing_ok=True)
            raise
        for cache in (studio.SEARCH_CACHE,studio.TERM_CACHE):
            cache.clear()
        studio.SEARCH_PAUSES = {parent:value for parent,value in studio.SEARCH_PAUSES.items()
                                if value[1] != d}
        return dict(ok=True,id=key)
