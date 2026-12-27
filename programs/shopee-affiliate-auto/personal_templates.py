"""The customer's own clip templates ("ของฉัน"). They live only on this computer, in one file of the data folder:

  personal-templates.json  {schemaVersion, revision, templates: [{id, version, createdAt, updatedAt, fields,
                            history: [{version, at, fields}, ...]}]}
  personal-templates.backup.json  the content before the last change, read when the file itself is damaged

A sync of the server catalog (template_center.py) never opens these files, and own ids start with ``my_`` while
server ids start with ``tpl_``, so neither can take the place of the other.

``style()`` turns a template into the shape of a server style. Every field ends up in words the AI reads
(creative_plan.build_request), and voice, lengths, forbidden words and hashtags also stay as data the answer is
checked against (creative_plan.style_errors). A field that changes nothing in the clip has no place in FIELDS.
"""
from datetime import datetime
import json
from pathlib import Path
import re
import threading
import time
import unicodedata
from urllib.parse import quote
import uuid

import creative_plan
from posted_text import has_link
from render_plan import keep as write     # storage.write, retried while another thread reads the file

FILE, BACKUP = "personal-templates.json", "personal-templates.backup.json"
PROGRAM, KIND = "shopee-affiliate-auto", "personal-templates"
SCHEMA_VERSION = 1
SOURCE = "personal"
ID = re.compile(r"my_[a-f0-9]{12}")
MAX_TEMPLATES = 200
MAX_IMPORT = 50
MAX_IMPORT_BYTES = 512 * 1024
KEEP_VERSIONS = 5
NAME_MAX = 80
WORD_MAX, FORBIDDEN_MAX, HASHTAGS_MAX = 40, 30, 10
READ_TRIES = 20
VOICE_NAMES = dict(woman="ผู้หญิงพูด", man="ผู้ชายพูด", voiceover="เสียงบรรยาย ไม่เห็นคนพูด")


def _field(key, label, kind, limit, group, hint="", required=False):
    return dict(key=key, label=label, kind=kind, limit=limit, group=group, hint=hint, required=required)


# What the form shows, in order. kind: text (one line), area, voice, lengths, words (a list), tags (a list).
FIELDS = (
    _field("name", "ชื่อแนว", "text", NAME_MAX, "main", "เช่น รีวิวครัวตอนเช้า", True),
    _field("scene", "ฉาก", "area", 600, "picture", "เช่น ครัวบ้านช่วงเช้า เคาน์เตอร์ไม้ แสงเข้าจากซ้าย", True),
    _field("presenter", "ผู้นำเสนอ", "area", 600, "picture",
           "เช่น แม่บ้านวัย 35 ถือสินค้าใกล้กล้อง ยิ้มเป็นกันเอง", True),
    _field("motion", "การเคลื่อนกล้อง", "area", 600, "picture", "เช่น เริ่มจากภาพกว้าง แล้วเข้าใกล้มือที่กำลังสาธิต"),
    _field("videoPrompt", "รายละเอียดวิดีโอเพิ่มเติม", "area", 2000, "picture",
           "เช่น ภาพสมจริง โทนอุ่น ไม่มีตัวหนังสือบนภาพ"),
    _field("hook", "ประโยคเปิดคลิป", "area", 600, "script", "เช่น เปิดด้วยคำถาม “เคยทอดไก่แล้วน้ำมันกระเด็นไหม”"),
    _field("scriptGuide", "ลำดับจุดขาย", "area", 600, "script",
           "เช่น ปัญหาก่อน แล้วค่อยบอกจุดเด่น 2 ข้อ ปิดด้วยวิธีใช้"),
    _field("tone", "น้ำเสียง", "text", 200, "script", "เช่น เป็นกันเอง พูดเหมือนเพื่อนบอกต่อ"),
    _field("voice", "เสียงพูด", "voice", 0, "script"),
    _field("cta", "คำชวนปิดท้าย (CTA)", "area", 300, "script", "เช่น ใครสนใจกดดูที่ตะกร้าได้เลย"),
    _field("lengths", "ความยาวที่ใช้ได้", "lengths", 0, "script"),
    _field("captionGuide", "แนวทางแคปชัน", "area", 600, "caption", "เช่น เล่าประโยชน์ 2 บรรทัด แล้วถามกลับ 1 คำถาม"),
    _field("hashtags", "แฮชแท็ก", "tags", HASHTAGS_MAX, "caption", "เช่น #ของใช้ในครัว #รีวิวของดี"),
    _field("forbidden", "คำที่ห้ามใช้", "words", FORBIDDEN_MAX, "caption", "คั่นด้วยจุลภาค เช่น ถูกที่สุด, การันตี"),
)
_BY_KEY = {f["key"]: f for f in FIELDS}
_HINTS = ("scene", "presenter", "motion", "hook", "videoPrompt")      # go to the AI as they are
_ENVELOPE = {"program", "kind", "schemaVersion", "exportedAt", "templates"}

_HTML = re.compile(r"<\s*[/!?a-z]|&#|\b(?:javascript|vbscript)\s*:|\bdata\s*:\s*\w+/"
                   r"|\bon(?:error|load|click|focus|mouse\w+)\s*=",
                   re.I)
_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|\\\\\w|\.\.[\\/]|\bfile\s*:|%[A-Za-z_]+%|~[\\/]"
                   r"|(?:^|\s)/(?:etc|usr|home|var|tmp|bin|root)\b", re.I | re.M)
_BIDI = set("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff")
_TAG = re.compile(r"#[\w\u0e01-\u0e3a\u0e40-\u0e4e\u0e50-\u0e59]+")


class Unreadable(ValueError):
    """The file is there but cannot be read now. Nothing is written over it, and no template counts as deleted."""


# ----- one template's fields ------------------------------------------------------------------------

def _bad_text(text):
    """Why this text cannot be part of a template, or ""."""
    if any(c in _BIDI or (unicodedata.category(c) in ("Cc", "Cs") and c not in "\n\t") for c in text):
        return "มีอักขระซ่อนที่ใช้ไม่ได้ ลบแล้วพิมพ์ใหม่"
    if _HTML.search(text):
        return "ห้ามมีโค้ด HTML หรือสคริปต์"
    if _PATH.search(text):
        return "ห้ามมีที่อยู่ไฟล์ในเครื่อง"
    if has_link(text, strict=True):
        return "ห้ามใส่ลิงก์หรือชื่อเว็บ ระบบวางลิงก์ Affiliate ให้เอง"
    return ""


def _clean_text(value, field):
    """``(text, problem)``"""
    if not isinstance(value, str):
        return "", "ต้องเป็นข้อความ"
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return "", "กรอกช่องนี้ก่อนบันทึก" if field["required"] else ""
    if len(text) > field["limit"]:
        return text, f"ยาวไม่เกิน {field['limit']:,} ตัวอักษร (ตอนนี้ {len(text):,})"
    if field["kind"] == "text" and "\n" in text:
        return text, "ช่องนี้ใส่ได้บรรทัดเดียว"
    return text, _bad_text(text)


def _clean_words(value, field):
    if not isinstance(value, list) or any(not isinstance(w, str) for w in value):
        return [], "ต้องเป็นรายการคำ"
    words = [w.strip() for w in value if w.strip()]
    if field["kind"] == "tags":
        words = ["#" + w.lstrip("#") for w in words]
    words = list({w.casefold(): w for w in reversed(words)}.values())[::-1]       # the first spelling stays, once
    if len(words) > field["limit"]:
        return words, f"ใส่ได้ไม่เกิน {field['limit']} คำ"
    for word in words:
        if len(word) > WORD_MAX or "\n" in word:
            return words, f"แต่ละคำยาวไม่เกิน {WORD_MAX} ตัวอักษร"
        if field["kind"] == "tags" and (not _TAG.fullmatch(word) or word[1:].isdigit()):
            return words, f"แฮชแท็ก {word[:WORD_MAX]} ใช้ไม่ได้ ใส่ได้เฉพาะตัวอักษร ตัวเลข และ _ ไม่มีเว้นวรรค"
        if _bad_text(word):
            return words, _bad_text(word)
    return words, ""


def _clean_choice(value, field):
    if field["kind"] == "voice":
        ok = value == "" or (isinstance(value, str) and value in creative_plan.VOICES)
        return (value, "") if ok else ("", "เลือกเสียงพูดจากรายการ")
    lengths = value if isinstance(value, list) else []
    if any(type(n) is not int or n not in creative_plan.LENGTHS for n in lengths) or not lengths:
        return [], "เลือกอย่างน้อย 1 ความยาว (10, 20 หรือ 30 วินาที)"
    return sorted(set(lengths)), ""


def blank():
    return {f["key"]: {"words": [], "tags": [], "lengths": list(creative_plan.LENGTHS)}.get(f["kind"], "")
            for f in FIELDS}


def clean(value):
    """``(fields, problems)``: every field of FIELDS filled, and {key: Thai reason} for what cannot be saved."""
    if not isinstance(value, dict):
        raise ValueError("ข้อมูลเทมเพลตไม่ถูกต้อง")
    unknown = [str(k)[:40] for k in value if k not in _BY_KEY]
    if unknown:
        raise ValueError("มีช่องข้อมูลที่โปรแกรมไม่รู้จัก: " + ", ".join(sorted(unknown)[:5]))
    fields, problems, start = {}, {}, blank()
    for key, field in _BY_KEY.items():
        kind = field["kind"]
        read = _clean_text if kind in ("text", "area") else _clean_words if kind in ("words", "tags") else _clean_choice
        fields[key], problem = read(value.get(key, start[key]), field)
        if problem:
            problems[key] = problem
    return fields, problems


def warnings(fields):
    """Things that may be saved but often make the finished script fail its check. Shown with the preview."""
    found = []
    for key in ("hook", "cta"):
        if creative_plan.unverified_promotion(fields[key]):
            found.append(f"ช่อง “{_BY_KEY[key]['label']}” พูดถึงโปรโมชันหรือส่วนลด "
                         "บทที่อ้างโปรที่ยืนยันไม่ได้จะไม่ผ่านการตรวจ")
        clash = [w for w in fields["forbidden"] if w.casefold() in fields[key].casefold()]
        if clash:
            found.append(f"ช่อง “{_BY_KEY[key]['label']}” มีคำที่คุณห้ามใช้เอง: " + ", ".join(clash))
    return found


# ----- what the AI gets -----------------------------------------------------------------------------

def _lines(*lines):
    return "\n".join(line for line in lines if line)


def _said(label, text):
    return f"{label}: {text}" if text else ""


def style(item):
    """The template in the shape of a server style (template_catalog.adapters.shopee_style)."""
    fields = item["fields"]
    some = fields["lengths"] != list(creative_plan.LENGTHS)
    banned = _said("ห้ามใช้คำเหล่านี้ทั้งในบทพูดและแคปชัน", ", ".join(fields["forbidden"]))
    voice = f"{fields['voice']} ({VOICE_NAMES[fields['voice']]})" if fields["voice"] else ""
    words = dict({k: fields[k] for k in _HINTS}, scriptGuide=_lines(
        fields["scriptGuide"], _said("น้ำเสียง", fields["tone"]), _said("voice ต้องเป็น", voice),
        _said("ช่วงสุดท้ายชวนปิดท้ายแบบนี้", fields["cta"]),
        _said("length ต้องเป็น", " หรือ ".join(map(str, fields["lengths"])) + " วินาที" if some else ""), banned,
    ), captionGuide=_lines(
        fields["captionGuide"], _said("captions.fb ต้องลงท้ายด้วยแฮชแท็ก", " ".join(fields["hashtags"])), banned))
    limits = dict(voice=fields["voice"], lengths=fields["lengths"] if some else [], forbidden=fields["forbidden"],
                  hashtags=fields["hashtags"])
    return dict(id=item["id"], name=fields["name"], preview=cover(item["id"], fields["name"]), source=SOURCE, mine=True,
                revision=item["version"], **{k: v for k, v in words.items() if v},
                **{k: list(v) if isinstance(v, list) else v for k, v in limits.items() if v})


_COVERS = (("#2b2118", "#ff9a1f"), ("#17261f", "#62dc95"), ("#1a2230", "#7fb4ff"), ("#271c2c", "#d3a2f2"),
           ("#2c1c1e", "#ff9097"), ("#252414", "#e6d26a"))


def cover(ident, name):
    """A picture made from the name, since an own template has no photo: the letter tells them apart."""
    letter = next((c for c in name if c.isalnum() and c not in "เแโใไ"), "?").upper()
    ground, ink = _COVERS[sum(map(ord, ident)) % len(_COVERS)]
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240" width="240" height="240">'
           f'<rect width="240" height="240" fill="{ground}"/>'
           '<rect x="58" y="22" width="124" height="196" rx="18" fill="none" '
           f'stroke="{ink}" stroke-opacity=".45" stroke-width="3"/><text x="120" y="122" fill="{ink}" font-size="92" '
           'font-weight="600" text-anchor="middle" dominant-baseline="central" '
           f'font-family="Leelawadee UI,Tahoma,sans-serif">{letter}</text></svg>')
    return "data:image/svg+xml," + quote(svg)


# ----- the file -------------------------------------------------------------------------------------

def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _parse(raw):
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("templates"), list):
        raise ValueError("not a template file")
    return data


def _ident(item):
    return item.get("id") if isinstance(item, dict) else None


def _sound(item):
    """An item this version can use. Others (edited by hand, or damaged) stay in the file but are not offered."""
    try:
        return (ID.fullmatch(item["id"]) is not None and type(item["version"]) is int
                and isinstance(item["history"], list) and not clean(item["fields"])[1])
    except (KeyError, TypeError, ValueError):
        return False


class Store:
    """One data folder's templates. Use ``store(root)``: threads must share the lock."""

    def __init__(self, root):
        self.path, self.backup = Path(root) / FILE, Path(root) / BACKUP
        self.lock = threading.RLock()
        self.restored = False           # the last read came from the backup: the newest change may be missing
        self._seen = (None, None, ())   # (signature of the file, its content, the usable templates)

    def _raw(self, path):
        for left in range(READ_TRIES - 1, -1, -1):
            try:
                return path.read_text("utf-8-sig")
            except FileNotFoundError:
                return None
            except (PermissionError, UnicodeDecodeError) as error:
                if not left or isinstance(error, UnicodeDecodeError):
                    raise
                time.sleep(.05)

    def _read(self):
        try:
            raw = self._raw(self.path)
        except UnicodeDecodeError:
            raw = ""
        except OSError as error:
            raise Unreadable("อ่านคลังเทมเพลตของฉันไม่ได้ในตอนนี้ ลองใหม่อีกครั้ง") from error
        self.restored = False
        if raw is not None:
            try:
                return _parse(raw)
            except (ValueError, RecursionError):
                pass
        try:
            saved = self._raw(self.backup)
            if saved is not None:
                data, self.restored = _parse(saved), True
                return data
        except (OSError, ValueError, RecursionError):
            pass
        if raw is None:
            return dict(schemaVersion=SCHEMA_VERSION, revision=0, templates=[])
        raise Unreadable("ไฟล์คลังเทมเพลตของฉันเสีย โปรแกรมเก็บไฟล์เดิมไว้และไม่เขียนทับ แจ้งทีมงานเพื่อกู้คืน")

    def _signature(self):
        try:
            found = self.path.stat()
            return found.st_mtime_ns, found.st_size
        except OSError:
            return None

    def data(self):
        """The content of the file. Read only: a change makes new objects and goes through ``_save``."""
        with self.lock:
            signature = self._signature()
            if signature is None or self._seen[0] != signature:
                data = self._read()
                if data.get("schemaVersion") != SCHEMA_VERSION:
                    raise Unreadable("คลังเทมเพลตของฉันมาจากโปรแกรมรุ่นใหม่กว่า อัปเดตโปรแกรมก่อน")
                self._seen = (signature, data, tuple(t for t in data["templates"] if _sound(t)))
            return self._seen[1]

    def _save(self, data, templates):
        try:
            if data["templates"] or self.path.exists():
                write(self.backup, data)
            write(self.path, dict(data, revision=int(data.get("revision") or 0) + 1, templates=templates))
        except OSError as error:
            raise ValueError("บันทึกเทมเพลตลงเครื่องไม่ได้ ตรวจพื้นที่ว่างแล้วลองใหม่") from error
        finally:
            self._seen = (None, None, ())

    def templates(self):
        with self.lock:
            self.data()
            return list(self._seen[2])

    def damaged(self):
        with self.lock:
            return len(self.data()["templates"]) - len(self._seen[2])

    def get(self, ident):
        found = next((t for t in self.templates() if t["id"] == ident), None)
        if not found:
            raise ValueError("ไม่พบเทมเพลตนี้ อาจถูกลบไปแล้ว")
        return found

    def _taken(self, but=None):
        return {t["fields"]["name"].casefold() for t in self.templates() if t["id"] != but}

    def _new(self, fields):
        at = _now()
        return dict(id=creative_plan.OWN_PREFIX + uuid.uuid4().hex[:12], version=1, createdAt=at, updatedAt=at,
                    fields=fields, history=[])

    def _add(self, many):
        """``many`` clean field sets become new templates in one write. A name already used gets a number."""
        data = self.data()
        if len(data["templates"]) + len(many) > MAX_TEMPLATES:
            raise ValueError(f"เก็บเทมเพลตของฉันได้ไม่เกิน {MAX_TEMPLATES} แนว ลบแนวที่ไม่ใช้ก่อน")
        taken, made = self._taken(), []
        for fields in many:
            name = free_name(fields["name"], taken)
            taken.add(name.casefold())
            made.append(self._new(dict(fields, name=name)))
        self._save(data, [*data["templates"], *made])
        return made

    def create(self, fields):
        """``(template, problems)``; nothing is saved while there are problems."""
        with self.lock:
            fields, problems = clean(fields)
            if "name" not in problems and fields["name"].casefold() in self._taken():
                problems = dict(problems, name="มีเทมเพลตของฉันชื่อนี้แล้ว ใช้ชื่ออื่น")
            return (None, problems) if problems else (self._add([fields])[0], {})

    def update(self, ident, version, fields):
        """Save over ``version``, which goes to the history. Tasks that already froze it keep what they have."""
        with self.lock:
            old = self.get(ident)
            if version != old["version"]:
                raise ValueError("เทมเพลตนี้ถูกแก้จากอีกหน้าต่างแล้ว บันทึกเป็นแนวใหม่ หรือปิดแล้วเปิดแก้อีกครั้ง")
            fields, problems = clean(fields)
            if "name" not in problems and fields["name"].casefold() in self._taken(but=ident):
                problems = dict(problems, name="มีเทมเพลตของฉันชื่อนี้แล้ว ใช้ชื่ออื่น")
            if problems:
                return None, problems
            if fields == old["fields"]:
                return old, {}
            before = dict(version=old["version"], at=old["updatedAt"], fields=old["fields"])
            new = dict(old, version=old["version"] + 1, updatedAt=_now(), fields=fields,
                       history=[before, *old["history"]][:KEEP_VERSIONS])
            data = self.data()
            self._save(data, [new if _ident(t) == ident else t for t in data["templates"]])
            return new, {}

    def copy(self, fields):
        """A new template from the fields of another one (own or from the server), named as a copy."""
        with self.lock:
            fields, problems = clean({**fields, "name": ("สำเนา " + fields["name"])[:NAME_MAX]})
            if problems:
                key = next(iter(problems))
                raise ValueError(f"คัดลอกไม่ได้ · {_BY_KEY[key]['label']}: {problems[key]}")
            return self._add([fields])[0]

    def delete(self, ident):
        with self.lock:
            gone, data = self.get(ident), self.data()
            self._save(data, [t for t in data["templates"] if _ident(t) != ident])
            return gone

    # ----- files the customer passes on

    def export(self, ident=None):
        chosen = [self.get(ident)] if ident else self.templates()
        if not chosen:
            raise ValueError("ยังไม่มีเทมเพลตของฉันให้ส่งออก")
        return dict(program=PROGRAM, kind=KIND, schemaVersion=SCHEMA_VERSION, exportedAt=_now(),
                    templates=[t["fields"] for t in chosen])

    def import_file(self, raw):
        """All templates of the file, or none: one bad entry refuses the whole file and says which."""
        many = parse_import(raw)
        with self.lock:
            return self._add(many)


def free_name(name, taken):
    """``name``, or the first of "name (2)", "name (3)"… that is not in ``taken`` (casefolded names)."""
    number, found = 2, name
    while found.casefold() in taken:
        tail = f" ({number})"
        found, number = name[:NAME_MAX - len(tail)] + tail, number + 1
    return found


def _once(pairs):
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("ไฟล์มีช่องข้อมูลซ้ำกัน")
    return found


def _no_constant(name):
    raise ValueError("ไฟล์มีตัวเลขที่ใช้ไม่ได้")


def parse_import(raw):
    """The clean field sets of an exported file. Everything in it is untrusted."""
    if len(raw) > MAX_IMPORT_BYTES:
        raise ValueError(f"ไฟล์ใหญ่เกิน {MAX_IMPORT_BYTES // 1024} KB")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_once, parse_constant=_no_constant)
    except (ValueError, RecursionError):
        raise ValueError("ไฟล์นี้อ่านไม่ได้ ใช้ไฟล์ .json ที่ส่งออกจากหน้าคลังเทมเพลตเท่านั้น") from None
    if not isinstance(data, dict) or data.get("program") != PROGRAM or data.get("kind") != KIND:
        raise ValueError("ไฟล์นี้ไม่ใช่ไฟล์เทมเพลตของ Shopee Affiliate Auto")
    if type(data.get("schemaVersion")) is not int or data["schemaVersion"] < 1:
        raise ValueError("ไฟล์นี้ไม่มีเลขรุ่นที่ถูกต้อง")
    if data["schemaVersion"] > SCHEMA_VERSION:
        raise ValueError("ไฟล์นี้มาจากโปรแกรมรุ่นใหม่กว่า อัปเดตโปรแกรมก่อนนำเข้า")
    if set(data) - _ENVELOPE or not isinstance(data.get("templates"), list):
        raise ValueError("ไฟล์มีข้อมูลที่โปรแกรมไม่รู้จัก")
    if not 1 <= len(data["templates"]) <= MAX_IMPORT:
        raise ValueError(f"ไฟล์ต้องมีเทมเพลต 1 ถึง {MAX_IMPORT} แนว")
    return [_imported(entry, number) for number, entry in enumerate(data["templates"], 1)]


def _imported(entry, number):
    try:
        fields, problems = clean(entry)
    except ValueError as error:
        raise ValueError(f"นำเข้าไม่ได้ · แนวที่ {number}: {error}") from None
    if problems:
        key = next(iter(problems))
        raise ValueError(f"นำเข้าไม่ได้ · แนวที่ {number} ช่อง “{_BY_KEY[key]['label']}”: {problems[key]}")
    return fields


_stores, _guard = {}, threading.Lock()


def store(root):
    """The one Store of this data folder."""
    key = str(Path(root).resolve())
    with _guard:
        return _stores.setdefault(key, Store(root))


def offered(root):
    """What Provider.catalog() adds: ``(styles, info)``. An unreadable file offers nothing and says why, so the
    rest of the catalog still works and no set is told that its template was deleted."""
    found = info(root)
    return [] if found["error"] else [style(t) for t in store(root).templates()], found


def info(root):
    found = store(root)
    try:
        return dict(count=len(found.templates()), error="", revision=found.data().get("revision", 0))
    except Unreadable as error:
        return dict(count=0, error=str(error), revision=-1)


# ----- the preview ----------------------------------------------------------------------------------

SAMPLE = dict(name="หม้อทอดไร้น้ำมัน 5 ลิตร", price=1290, priceMax=1290, rating=4.8, sold=3200,
              shop="ร้านตัวอย่าง", sample=True)
_SHOWN = dict(name="ชื่อแนว", scene="ฉาก", presenter="ผู้นำเสนอ", motion="การเคลื่อนกล้อง", hook="ประโยคเปิดคลิป",
              videoPrompt="รายละเอียดวิดีโอ", scriptGuide="วิธีเขียนบท", captionGuide="แนวทางแคปชัน")


def preview(found, product, fields=None):
    """Exactly what the AI would be told about the style ``found``, and a filled-in outline. Asks no AI."""
    frozen = creative_plan.freeze_styles([found["id"]], dict(templates=[found]))
    task = dict(id="preview", product=product, config=dict(designs=[found["id"]], length="auto"),
                styleSet=dict(designs=[found["id"]], styles=frozen))
    sent = creative_plan.build_request(task, None)["enabledStyles"][0]
    return dict(instructions=[dict(label=label, text=sent[key]) for key, label in _SHOWN.items() if sent.get(key)],
                example=_example(sent, product, fields or {}), warnings=warnings(fields) if fields else [],
                product=dict(name=product["name"], sample=bool(product.get("sample"))))


def _example(sent, product, fields):
    price = product.get("price")
    money = f"{price:,.0f}" if isinstance(price, (int, float)) else "-"

    def fill(text):
        return text.replace("{สินค้า}", product["name"]).replace("{ราคา}", money)
    # of an own template the words as typed, without the rules style() adds to them
    guide = fields["captionGuide"] if fields else sent.get("captionGuide", "")
    lengths = fields.get("lengths") or list(creative_plan.LENGTHS)
    caption = _lines(f"{product['name']} ราคา {money} บาท", fill(guide),
                     " ".join(fields.get("hashtags") or []))
    return [
        dict(label="ภาพแรกของคลิป", text=fill(f"{sent['scene']}\n{sent['presenter']}\nถือหรือใช้ {product['name']}")),
        dict(label="ช่วงแรก (0–10 วินาที)", text=fill(sent.get("hook") or "AI เลือกประโยคเปิดเองจากข้อมูลสินค้า")),
        dict(label="ช่วงสุดท้าย", text=fill(fields.get("cta") or "ชวนดูสินค้าในตะกร้า")),
        dict(label="ความยาวคลิป", text=", ".join(map(str, lengths)) + " วินาที"),
        dict(label="แคปชัน Facebook", text=caption),
    ]
