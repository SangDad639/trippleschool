"""Row settings: one product set, its schedule and its destinations."""
import copy
import re

from product_rules import validate_product_rules

DESTS = ("fb", "yt", "ph")
SERVICES = ("sp", "ai") + DESTS
LENGTHS = ("auto", 10, 20, 30)
MAX_PER_DAY = 96
EVERY_DAY = [0, 1, 2, 3, 4, 5, 6]       # Monday is 0
PRIORITIES = (-1, 0, 1)
_TIME = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
_PHOTO = re.compile(r"data:image/(?:jpeg|png|webp);base64,[A-Za-z0-9+/=]+")
RESERVE_TARGETS = (0, 6, 12, 15, 24, 30, 40, 50, 60, 90, 100, 120)
AUTO_RESERVE_MIN = 100
RESERVE_POOL_LIMIT = 1000
_EDITABLE = ("name", "photo", "sp", "ai", "dest", "schedule", "productRules", "reserveTarget", "reserveAuto", "primeReserve",
             "reserveFallback", "length", "designs", "styles", "custom", "autoTemplates", "seenTemplates", "priority")
SEEN_MAX = 1000


def validate_schedule(value):
    times = value.get("times", [])
    if not 1 <= len(times) <= MAX_PER_DAY or len(set(times)) != len(times):
        raise ValueError(f"เวลาโพสต์ต้องไม่ซ้ำ มี 1 ถึง {MAX_PER_DAY} รอบต่อวัน")
    if any(not isinstance(t, str) or not _TIME.fullmatch(t) for t in times):
        raise ValueError("เวลาไม่ถูกต้อง")
    for key, high in (("lead", 1440), ("jitter", 15)):
        if type(value.get(key)) is not int or not 0 <= value[key] <= high:
            raise ValueError("ค่าระยะเวลาไม่ถูกต้อง")
    if not isinstance(value.get("auto", False), bool):
        raise ValueError("เลือกเวลาที่ตั้งเองหรือเกลี่ยเวลาอัตโนมัติ")
    days = value.get("days", EVERY_DAY)
    if (not isinstance(days, list) or not days or len(set(days)) != len(days)
            or any(type(d) is not int or d not in EVERY_DAY for d in days)):
        raise ValueError("เลือกวันที่จะโพสต์อย่างน้อย 1 วัน")
    # auto: the Auto Agent spreads len(times) clips a day over every such set; the times themselves are then unused.
    return {"times": sorted(times), "lead": value["lead"], "jitter": value["jitter"], "auto": value.get("auto", False),
            "days": sorted(days)}


def blank_row(row_id):
    schedule = dict(times=["09:00"], lead=60, jitter=0, auto=False)
    return dict(id=row_id, name="", photo="", sp="", ai="",
                dest=dict(fb=dict(on=False, account="", page="", link="comment"),
                          yt=dict(on=False, account="", link="comment"),
                          ph=dict(on=False, account="")),
                schedule=schedule, productRules=None, reserveAuto=True, reserveTarget=reserve_goal(schedule),
                length="auto", designs=[], styles=[], custom="", autoTemplates=False, seenTemplates=[],
                active=False, events=[])


def _has_account(state, account_id, service):
    return any(a["id"] == account_id and a["service"] == service for a in state["accounts"])


def _clean_dest(state, value):
    if not isinstance(value, dict):
        raise ValueError("ปลายทางไม่ถูกต้อง")
    result = {}
    for key in DESTS:
        given = value.get(key) or {}
        item = dict(on=given.get("on") is True, account=str(given.get("account") or ""))
        if item["account"] and not _has_account(state, item["account"], key):
            raise ValueError("บัญชีปลายทางไม่ถูกต้อง")
        if key != "ph":
            item["link"] = given.get("link", "comment")
            if item["link"] not in ("comment", "caption"):
                raise ValueError("เลือกตำแหน่งลิงก์ในคำอธิบายหรือคอมเมนต์แรก")
        if key == "fb":
            item["page"] = str(given.get("page") or "")
            account = next((a for a in state["accounts"] if a["id"] == item["account"]), {})
            if item["page"] and not any(p["id"] == item["page"] for p in account.get("pages", [])):
                raise ValueError("เพจไม่อยู่ในบัญชีที่เลือก")
        if key == "yt":
            # Empty is fine for an account with one channel; with several, needs_channel() asks for one.
            item["channel"] = str(given.get("channel") or "")
            account = next((a for a in state["accounts"] if a["id"] == item["account"]), {})
            if item["channel"] and not any(c.get("id") == item["channel"] for c in account.get("channels") or []):
                raise ValueError("ช่องไม่อยู่ในบัญชี YouTube ที่เลือก")
        result[key] = item
    return result


def _check_text(row):
    if any(not isinstance(row[k], str) or len(row[k]) > 1200 for k in ("name", "custom")):
        raise ValueError("ข้อความไม่ถูกต้อง")
    photo = row["photo"]
    if not isinstance(photo, str) or len(photo) > 150000 or (photo and not _PHOTO.fullmatch(photo)):
        raise ValueError("รูปโปรไฟล์ไม่ถูกต้องหรือใหญ่เกินไป")
    for key in ("designs", "styles"):
        items = row[key]
        if not isinstance(items, list) or len(items) > 100 or any(not isinstance(i, str) for i in items):
            raise ValueError("รายการแนวคลิปหรือสไตล์ไม่ถูกต้อง")


def _clean_templates(row):
    """autoTemplates: this set may use styles that appear on the server later. seenTemplates: the styles the
    person has already been shown, so one they left out is never taken as new."""
    if type(row.setdefault("autoTemplates", False)) is not bool:
        raise ValueError("ตัวเลือกเทมเพลตใหม่ไม่ถูกต้อง")
    seen = row.setdefault("seenTemplates", [])
    if not isinstance(seen, list) or len(seen) > SEEN_MAX or any(not isinstance(x, str) or len(x) > 120 for x in seen):
        raise ValueError("รายการเทมเพลตไม่ถูกต้อง")
    row["seenTemplates"] = list(dict.fromkeys(seen))


def reserve_goal(schedule):
    """One item per clip plus 25%, rounded up and bounded for automatic stock only."""
    goal = (5 * len(schedule["times"]) + 3) // 4
    return min(RESERVE_TARGETS[-1], max(AUTO_RESERVE_MIN, goal))


def updated_row(state, row, value):
    """A validated copy of ``row`` with the editable settings in ``value``."""
    new = copy.deepcopy(row)
    new.update({k: copy.deepcopy(v) for k, v in value.items() if k in _EDITABLE})
    for key in ("sp", "ai"):
        if new[key] and not _has_account(state, new[key], key):
            raise ValueError("บัญชีไม่ถูกต้อง")
    new["dest"] = _clean_dest(state, new["dest"])
    new["schedule"] = validate_schedule(new["schedule"])
    # Older clients select a number (including zero for off) without a mode flag.
    if "reserveTarget" in value and "reserveAuto" not in value:
        new["reserveAuto"] = False
    if type(new.get("reserveAuto", False)) is not bool:
        raise ValueError("ตัวเลือกคำนวณคลังอัตโนมัติไม่ถูกต้อง")
    if new.get("reserveAuto"):
        new["reserveTarget"] = reserve_goal(new["schedule"])
    target = new.get("reserveTarget", 0)
    if type(target) is not int or (not new.get("reserveAuto") and target not in RESERVE_TARGETS):
        raise ValueError("เลือกจำนวนสินค้าสำรองจากรายการ หรือใช้โหมดอัตโนมัติ สูงสุด 120 รายการ")
    if "productRules" in value:
        new["productRules"] = validate_product_rules(new["productRules"])
    if type(new.get("reserveFallback", True)) is not bool:
        raise ValueError("ตัวเลือกใช้สินค้าเก่าไม่ถูกต้อง")
    if type(new.get("primeReserve", False)) is not bool:
        raise ValueError("ตัวเลือกเติมคลังขณะพักไม่ถูกต้อง")
    if not target or any(row[k] != new[k] for k in ("sp", "productRules")):
        new.pop("primeReserve", None)
    if new.get("primeReserve") and not (new["sp"] and new["productRules"] and new["designs"]):
        raise ValueError("เลือกบัญชี Shopee กฎสินค้า และแนวคลิปก่อนเติมคลัง")
    if new["length"] not in LENGTHS:
        raise ValueError("ความยาวคลิปไม่ถูกต้อง")
    if new.setdefault("priority", 0) not in PRIORITIES or type(new["priority"]) is not int:
        raise ValueError("ลำดับความสำคัญไม่ถูกต้อง")
    _check_text(new)
    _clean_templates(new)
    return new


def needs_channel(account, dest):
    """A YouTube account with several channels posts only to a channel a person chose, never to a guess."""
    return len((account or {}).get("channels") or []) > 1 and not dest.get("channel")


def ensure_ready(state, row, look_only=False, clip_only=False, *, local_stock=False):
    """Raise unless the row has everything a clip needs. Looking at products and links needs only
    the Shopee account and the product rules; a clip that is not posted needs no destination."""
    connected = {a["id"] for a in state["accounts"] if a.get("connected")}
    if look_only:
        if row["sp"] not in connected and not local_stock:
            raise ValueError("เชื่อมบัญชี Shopee ของชุดนี้ก่อน")
        if not row["productRules"] or not row["designs"]:
            raise ValueError("ตั้งกฎสินค้าและเลือกแนวคลิปอย่างน้อย 1 แบบ")
        return
    if (row["sp"] not in connected and not local_stock) or row["ai"] not in connected:
        raise ValueError("เชื่อมบัญชี Shopee และ Meta AI ให้ครบ")
    if not row["productRules"] or not row["designs"] or not (row["styles"] or row["custom"]):
        raise ValueError("ตั้งกฎสินค้า แนวคลิป และสไตล์ให้ครบ")
    if clip_only:
        return
    used = [(k, row["dest"][k]) for k in DESTS if row["dest"][k]["on"]]
    # A phone never chosen is allowed: the clip is made and kept, and nothing goes to any phone (legs.NO_PHONE).
    chosen = [(k, d) for k, d in used if k != "ph" or d["account"]]
    if not used or any(d["account"] not in connected or (k == "fb" and not d["page"]) for k, d in chosen):
        raise ValueError("เลือกปลายทางอย่างน้อย 1 ช่องทาง และเลือกบัญชีให้ครบ")
    accounts = {a["id"]: a for a in state["accounts"]}
    if any(k == "yt" and needs_channel(accounts[d["account"]], d) for k, d in chosen):
        raise ValueError("บัญชี YouTube นี้มีหลายช่อง เลือกช่องที่จะโพสต์ในปลายทางก่อน")
