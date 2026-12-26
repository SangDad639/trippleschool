"""Getting the clip onto the phone, and proving it is the one Shopee's picker will show first.

Ported from Triple Bot ``triple_bot_app/phone_media.py`` (``parse_media_rows``, ``clip_gate``,
``push_clip``, ``rescan``, ``delete_clips``) and ``phone_runner._step_gate``.

A picker shows thumbnails, not names, so the flow ticks the first tile and must know beforehand
that the first tile is ours. MediaStore — the catalogue the picker reads — is the only shared
ground truth, so the gate is built from it and refuses whenever the answer is not unambiguous:

* our clip is found by its PATH in the push folder (``/sdcard`` is a symlink; MediaStore reports
  the canonical path), a name only when no row has a path and exactly one row has the name;
* it must have a duration (a half-indexed file has none — that is waited for, not refused);
* it must be newest under every recency column it can be ranked on. A pushed file never has
  ``datetaken``, which every camera video has, so that column is skipped for ours; Shopee's picker
  was measured not to sort by it. The tile's own duration is then checked on the screen too.

``adb push`` stamps the file with the PC's clock, so the push is followed by ``touch`` with the
PHONE's clock: the gate compares phone time with phone time only.

Our files are named ``sa_<task id>.mp4``. A blocker is deleted only when it is one of ours by that
exact shape AND sits in the push folder; a person's own video is never touched. The same rule holds for
the clips cleaned up later (``care.py``): ``remove`` takes a name of ours, never a path from the phone.
"""
import re
import shlex

from .discovery import MB, parse_free, size_text

PUSH_DIR = "/sdcard/DCIM/Camera"
PUSH_DIR_ALIASES = (PUSH_DIR, "/storage/emulated/0/DCIM/Camera", "/storage/self/primary/DCIM/Camera",
                    "/mnt/sdcard/DCIM/Camera")
CLIP_PREFIX = "sa_"
OUR_CLIP_RE = re.compile(rf"^{CLIP_PREFIX}[0-9a-f]{{32}}\.mp4$")
MEDIA_URI = "content://media/external/video/media"
PROJECTION = "_id:_data:_display_name:duration:date_added:date_modified:datetaken"
ORDER_KEYS = ("date_modified", "date_added", "datetaken")
_ROW_RE = re.compile(r"_id=(?P<id>[^,]*), _data=(?P<data>.*?), _display_name=(?P<name>.*?), "
                     r"duration=(?P<duration>[^,]*), date_added=(?P<date_added>[^,]*), "
                     r"date_modified=(?P<date_modified>[^,]*), datetaken=(?P<datetaken>.*)$")
SCAN = "am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file://"
OLD_DAYS = 7
FIND_OLD = f"find {PUSH_DIR} -maxdepth 1 -type f -name '{CLIP_PREFIX}*.mp4' -mtime +{OLD_DAYS}"
SPARE = 300 * MB            # Shopee keeps its own copy of the clip and works on it before the upload


def clip_name(task_id):
    name = f"{CLIP_PREFIX}{task_id}.mp4"
    if not OUR_CLIP_RE.match(name):
        raise ValueError("รหัสงานไม่ถูกต้อง")
    return name


def is_push_path(path, name=""):
    return any((path == f"{base}/{name}") if name else path.startswith(base + "/") for base in PUSH_DIR_ALIASES)


def _int(text):
    text = (text or "").strip()
    try:
        return None if not text or text.upper() == "NULL" else int(text)
    except ValueError:
        return None


def parse_media_rows(out):
    """``content query`` -> rows. A line that says Row: and does not parse becomes an unreadable row,
    so the gate refuses on it instead of passing without it."""
    rows = []
    for raw in (out or "").splitlines():
        line = raw.strip()
        if not line.startswith("Row:"):
            continue
        match = _ROW_RE.search(line)
        if not match:
            rows.append(dict(id=None, data="", name=None, duration=None, date_added=None,
                             date_modified=None, datetaken=None))
            continue
        rows.append(dict(id=_int(match["id"]), data=match["data"].strip(), name=match["name"].strip(),
                         duration=_int(match["duration"]), date_added=_int(match["date_added"]),
                         date_modified=_int(match["date_modified"]), datetaken=_int(match["datetaken"])))
    return rows


def verdict(ok, reason="", wait=False, blockers=(), row=None):
    return dict(ok=ok, reason=reason, wait=wait, blockers=list(blockers), row=row)


def clip_gate(rows, name):
    """Is ``name`` unambiguously the video the picker shows first? Pure."""
    keep = " — ไม่ส่งคลิปเพื่อกันหยิบคลิปผิด"
    if not rows:
        return verdict(False, "อ่านคลังวิดีโอของมือถือไม่ได้" + keep, wait=True)
    if any(r.get("name") is None for r in rows):
        return verdict(False, "อ่านรายการวิดีโอในมือถือได้ไม่ครบ" + keep)
    by_path = [r for r in rows if is_push_path(str(r.get("data") or ""), name)]
    if len(by_path) > 1:
        return verdict(False, f"คลังวิดีโอมีรายการซ้ำของคลิปนี้ ({name})" + keep)
    ours = by_path[0] if by_path else None
    if ours is None:
        named = [r for r in rows if r.get("name") == name]
        if len(named) > 1:
            return verdict(False, f"มีไฟล์ชื่อซ้ำกันในเครื่อง ({name})" + keep)
        ours = named[0] if named else None
    if ours is None:
        return verdict(False, f"มือถือยังไม่เห็นคลิปที่ส่งไป ({name})" + keep, wait=True)
    if not ours.get("duration"):
        return verdict(False, f"มือถือยังอ่านคลิปที่ส่งไปไม่จบ ({name})" + keep, wait=True)
    if not any(ours.get(k) is not None for k in ORDER_KEYS):
        return verdict(False, f"คลังวิดีโอไม่มีเวลาไฟล์ของคลิปที่ส่งไป ({name})" + keep)
    blockers = []
    for key in ORDER_KEYS:
        mine = ours.get(key)
        if mine is None:
            continue
        for other in rows:
            if other is not ours and other.get(key) is not None and other[key] >= mine and other not in blockers:
                blockers.append(other)
    if blockers:
        own = [b for b in blockers if OUR_CLIP_RE.match(str(b.get("name") or ""))
               and is_push_path(str(b.get("data") or ""), str(b.get("name")))]
        first = str(blockers[0].get("name") or "?")
        if len(own) == len(blockers):
            return verdict(False, "มีคลิปเก่าของโปรแกรมนี้ค้างในเครื่องและใหม่กว่าคลิปนี้", blockers=own)
        return verdict(False, f"มีวิดีโออื่นในเครื่องที่ใหม่กว่าคลิปนี้ ({first[:40]})" + keep
                       + " · ลบหรือย้ายวิดีโอนั้นแล้วสั่งใหม่")
    return verdict(True, row=ours)


def space_problem(free, size):
    """"" when a clip of ``size`` bytes fits with room for the app to work, or the phone did not say how much
    is free; else what is missing, for the person. Pure."""
    need = 2 * size + SPARE
    if free is None or free >= need:
        return ""
    return (f"พื้นที่ในมือถือไม่พอ · คลิปนี้ต้องใช้ {size_text(need)} แต่เหลือ {size_text(free)} "
            "· ลบวิดีโอหรือแอปที่ไม่ใช้บนมือถือแล้วสั่งใหม่")


class PhoneFull(RuntimeError):
    """The phone ran out of room. The message is Thai."""


# ----- the device half ---------------------------------------------------------------------------

def free_bytes(device):
    _, out, _ = device.shell("df -k /sdcard")
    return parse_free(out)


def push(device, local, name):
    """Push, stamp with the phone's clock, ask MediaStore to read it. Returns the remote path."""
    if not OUR_CLIP_RE.match(name):
        raise ValueError("ชื่อคลิปไม่ถูกต้อง")
    remote = f"{PUSH_DIR}/{name}"
    rc, _, err = device.run("push", str(local), remote, timeout=600.0)
    if rc != 0 and "no space" in (err or "").lower():
        raise PhoneFull("มือถือเต็มระหว่างส่งคลิป · ลบวิดีโอหรือแอปที่ไม่ใช้บนมือถือแล้วสั่งใหม่")
    if rc != 0:
        raise RuntimeError("ส่งไฟล์เข้ามือถือไม่สำเร็จ · " + ((err or "").strip().splitlines() or ["adb push"])[0][:120])
    device.shell("touch " + shlex.quote(remote))       # non-fatal: some ROMs refuse touch on sdcard
    rescan(device, name)
    return remote


def rescan(device, name):
    device.shell(SCAN + shlex.quote(f"{PUSH_DIR}/{name}"), timeout=30.0)


def read_rows(device):
    rc, out, _ = device.shell(f"content query --uri {MEDIA_URI} --projection {PROJECTION}", timeout=60.0)
    return parse_media_rows(out) if rc == 0 else []


def delete_own(device, rows, task_names):
    """Delete blockers that are ours: our exact name shape, in the push folder. Returns the names
    proven gone (``ls`` says no such file), never a count of commands that exited 0."""
    gone = []
    for row in rows:
        name, path = str(row.get("name") or ""), str(row.get("data") or "")
        if not OUR_CLIP_RE.match(name) or name in task_names or not is_push_path(path, name):
            continue
        if _delete(device, path):
            gone.append(name)
    return gone


def _delete(device, path):
    quoted = shlex.quote(path)
    device.shell("rm -f " + quoted)
    rc, out, _ = device.shell("ls " + quoted)
    if rc == 0 and "No such file" not in (out or ""):
        return False
    device.shell(SCAN + quoted, timeout=30.0)       # the phone's video list forgets it too
    return True


def remove(device, name):
    """Take one clip of ours off the phone, by its exact name in the push folder. True when it is gone."""
    if not OUR_CLIP_RE.match(name):
        raise ValueError("ชื่อคลิปไม่ถูกต้อง")
    return _delete(device, f"{PUSH_DIR}/{name}")


def old_clips(device):
    """Names of our own clips that have been in the push folder for over a week, whoever recorded them."""
    _, out, _ = device.shell(FIND_OLD, timeout=30.0)
    found = [line.strip().rsplit("/", 1) for line in (out or "").splitlines()]
    return sorted({parts[1] for parts in found if len(parts) == 2 and parts[0] == PUSH_DIR
                   and OUR_CLIP_RE.match(parts[1])})
