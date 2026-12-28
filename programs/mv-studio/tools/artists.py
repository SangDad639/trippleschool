"""AI Artist Studio: solo artists and bands that make more than one song.

  library/artists/<id>.json   {id, rev, kind, name, members: [{name, role, sings, face, hair, body, personality, outfits}],
                               colors, music, note}
  <job>/job.json "artist"     a copy of the profile as it was when the job began, with its pictures in <job>/design/artist/

A job never reads the profile again, so changing or removing a profile cannot change an earlier song.
"""
import datetime
import re
import shutil
import uuid
from pathlib import Path
from urllib.parse import unquote

import paths
import reviews
import statusio
import storyboard
from timeline import Stale

KINDS = {"solo": (1, 1), "band": (1, 4)}
TEXT = {"name": 60, "role": 60, "hair": 200, "body": 200, "personality": 300}
MAX_OUTFITS, MAX_COLORS = 8, 6
UI = Path(__file__).resolve().parents[1] / "ui"
ID = re.compile(r"a[0-9a-f]{10}")


def _folder(library):
    return Path(library) / "artists"


def _bad(why="ข้อมูลศิลปินไม่ถูกต้อง กรุณาโหลดหน้าใหม่"):
    return reviews.Blocked(why)


def _text(value, limit, needed=""):
    if not isinstance(value, str) or len(value) > limit:
        raise _bad()
    if needed and not value.strip():
        raise _bad(needed)
    return value.strip()


def picture(library, url):
    """The file behind a picture of the library page, or Blocked."""
    clean = unquote(str(url).partition("?")[0])
    places = {"/library/uploads/": Path(library) / "uploads", "assets/": UI / "assets"}
    path = next((paths.inside(base, clean[len(start):]) for start, base in places.items() if clean.startswith(start)), None)
    if not path or path.suffix.lower() not in storyboard.PICTURES:
        raise _bad("เลือกรูปจากคลังหรืออัปโหลดใหม่")
    if not path.is_file():
        raise _bad(f"ไม่พบรูป {path.name} แล้ว เลือกใหม่")
    return path


def _member(library, raw):
    if not isinstance(raw, dict) or type(raw.get("sings", False)) is not bool or not isinstance(raw.get("outfits", []), list) or len(raw.get("outfits", [])) > MAX_OUTFITS:
        raise _bad()
    out = {k: _text(raw.get(k, ""), limit, "ใส่ชื่อสมาชิกให้ครบ" if k == "name" else "") for k, limit in TEXT.items()}
    outfits = []
    for o in raw.get("outfits", []):
        if not isinstance(o, dict):
            raise _bad()
        picture(library, o.get("img"))
        outfits.append({"name": _text(o.get("name", ""), 60, "ตั้งชื่อชุดให้ครบ"), "img": o["img"]})
    if raw.get("face"):
        picture(library, raw["face"])
    if len({o["name"] for o in outfits}) != len(outfits):
        raise _bad("ชื่อชุดซ้ำกัน")
    return {**out, "sings": raw.get("sings", False), "face": raw.get("face") or None, "outfits": outfits}


def _checked(library, raw):
    members, colors = raw.get("members"), raw.get("colors") or []
    if raw.get("kind") not in KINDS or not isinstance(members, list) or not isinstance(colors, list):
        raise _bad()
    least, most = KINDS[raw["kind"]]
    if not least <= len(members) <= most:
        raise _bad("ศิลปินเดี่ยวมี 1 คน วงมีได้ถึง 4 คน")
    if len(colors) > MAX_COLORS or not all(isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in colors):
        raise _bad()
    members = [_member(library, m) for m in members]
    if len({m["name"] for m in members}) != len(members):
        raise _bad("ชื่อสมาชิกซ้ำกัน")
    return {"kind": raw["kind"], "name": _text(raw.get("name"), 60, "ใส่ชื่อศิลปินหรือชื่อวง"), "members": members, "colors": colors,
            "music": _text(raw.get("music", ""), 300), "note": _text(raw.get("note", ""), 1000)}


def _path(library, artist_id):
    if not isinstance(artist_id, str) or not ID.fullmatch(artist_id):
        raise _bad()
    return _folder(library) / f"{artist_id}.json"


def load(library, artist_id):
    path = _path(library, artist_id)
    if not path.exists():
        raise reviews.Blocked("ไม่พบโปรไฟล์ศิลปินนี้แล้ว")
    return statusio.read(path)


def save(library, raw):
    """Add a profile (no id) or replace the version the page was showing."""
    if not isinstance(raw, dict):
        raise _bad()
    fields = _checked(library, raw)
    artist_id = raw.get("id") or f"a{uuid.uuid4().hex[:10]}"
    path = _path(library, artist_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with statusio.lock(path):
        rev = statusio.read(path)["rev"] if path.exists() else 0
        if raw.get("id") and raw.get("rev") != rev:
            raise Stale("โปรไฟล์ถูกแก้จากอีกหน้าต่าง โหลดล่าสุดให้แล้ว กรุณาลองอีกครั้ง")
        artist = {"id": artist_id, "rev": rev + 1, **fields}
        statusio.write(path, artist)
    return artist


def remove(library, artist_id):
    """Put a profile aside. The songs made with it keep their own copy."""
    path = _path(library, artist_id)
    if not path.exists():
        raise reviews.Blocked("ไม่พบโปรไฟล์ศิลปินนี้แล้ว")
    aside = path.parent / "removed"
    aside.mkdir(exist_ok=True)
    path.replace(aside / f"{path.stem}-{datetime.datetime.now():%Y%m%d%H%M%S%f}.json")


# ---------- songs ----------

def _songs(projects):
    """{artist id: [{id, title, at}]}, newest first."""
    out = {}
    for path in Path(projects).glob("*/job.json"):
        try:
            job = statusio.read(path)
            artist = job["artist"]["id"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        out.setdefault(artist, []).append({"id": path.parent.name, "title": job.get("title") or path.parent.name, "at": job.get("created") or "",
                                           "_": path.stat().st_mtime_ns})
    return {k: [{a: b for a, b in s.items() if a != "_"} for s in sorted(v, key=lambda s: (s["at"], s["_"]), reverse=True)] for k, v in out.items()}


def listing(library, projects):
    songs, out = _songs(projects), []
    for path in sorted(_folder(library).glob("*.json")):
        try:
            artist = statusio.read(path)
            out.append({**artist, "songs": songs.get(artist["id"], [])})
        except (OSError, ValueError, KeyError):
            continue  # one damaged file must not hide the others
    return sorted(out, key=lambda a: a["name"])


def _copy(source, d, name):
    folder = Path(d) / "design" / "artist"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{re.sub(r'[^0-9A-Za-z_-]+', '-', name).strip('-') or 'picture'}{source.suffix.lower()}"
    shutil.copy2(source, target)
    return target.relative_to(d).as_posix()


def _sheet(projects, songs, name, new):
    """The character sheet of this member from the newest earlier song: (job id, file) or None."""
    for song in songs:
        if song["id"] == new:
            continue
        for path in sorted((Path(projects) / song["id"] / "design" / storyboard.FOLDERS["chars"]).glob("*")):
            if path.suffix.lower() in storyboard.PICTURES and path.stem.casefold() == name.casefold():
                return song["id"], path
    return None


def attach(library, projects, d, job):
    """The job with a copy of its artist: {"artist": {"id", "outfits": {member: outfit name}}} becomes the whole profile."""
    wanted = job.get("artist")
    if not wanted:
        return job
    if not isinstance(wanted, dict) or not isinstance(wanted.get("outfits", {}), dict):
        raise _bad()
    artist, d = load(library, wanted.get("id")), Path(d)
    songs, members, source = _songs(projects).get(artist["id"], []), [], None
    for n, m in enumerate(artist["members"], 1):
        chosen = next((o for o in m["outfits"] if o["name"] == wanted.get("outfits", {}).get(m["name"])), (m["outfits"] or [None])[0])
        outfit = {"name": chosen["name"], "img": _copy(picture(library, chosen["img"]), d, f"{n}-outfit")} if chosen else None
        found = _sheet(projects, songs, m["name"], d.name)
        source = source or (found and found[0])
        members.append({**{k: v for k, v in m.items() if k != "outfits"}, "face": _copy(picture(library, m["face"]), d, f"{n}-face") if m["face"] else None,
                        "outfit": outfit, "sheet": _copy(found[1], d, f"{n}-sheet") if found else None})
    return {**job, "artist": {**artist, "members": members, "from": source}}
