"""Validated Shopee product rules shared by the UI and worker.

Rules added after the first version (``LATER``) are stored only when they are set. Rules saved before them validate
to exactly what they were, so no queued work and no saved search result goes stale. Read those with ``setting``."""
import math
import re

ORDERS = {"payout", "rate", "sold", "rating", "balanced", "low", "high"}
PICKS = {"first", "top", "all"}
# soldMin: pieces ever sold. ratingMin: stars. inStock: also leave out products whose stock Shopee does not tell.
# categories: Shopee's own category numbers. repeatDest: days on one Page, channel or phone (None: same as ``repeat``).
LATER = dict(soldMin=0, ratingMin=0, inStock=False, categories=[], repeatDest=None)
MAX_CATEGORIES = 10
MAX_REPEAT = 3650
_CATEGORY = re.compile(r"[1-9][0-9]{0,11}")


def _number(value, name, nullable=False, maximum=None):
    if nullable and value in (None, ""):
        return None
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} ต้องเป็นตัวเลขตั้งแต่ 0 ขึ้นไป")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} ต้องไม่เกิน {maximum}")
    return value


def validate_product_rules(value):
    if not isinstance(value, dict):
        raise ValueError("กฎสินค้าต้องเป็นชุดการตั้งค่า")
    result = {}
    for key, name in (("terms", "คำค้น"), ("avoid", "คำที่ไม่ต้องการ")):
        text = value.get(key, "")
        if not isinstance(text, str) or len(text) > 2000:
            raise ValueError(f"{name} ต้องเป็นข้อความไม่เกิน 2,000 ตัวอักษร")
        result[key] = text.strip()
    queries = split_terms(result["terms"])
    if len(queries) > 8 or any(len(term) > 160 for term in queries):
        raise ValueError("ใส่คำค้นได้ไม่เกิน 8 คำ คำละไม่เกิน 160 ตัวอักษร")
    for key, name in (("min", "ราคาต่ำสุด"), ("max", "ราคาสูงสุด")):
        result[key] = _number(value.get(key), name, nullable=True)
    if result["min"] is not None and result["max"] is not None and result["min"] > result["max"]:
        raise ValueError("ราคาสูงสุดต้องไม่น้อยกว่าราคาต่ำสุด")
    result["rate"] = _number(value.get("rate", 0), "คอมขั้นต่ำ (%)", maximum=100)
    result["payout"] = _number(value.get("payout", 0), "คอมขั้นต่ำ (บาท)")
    result["order"] = value.get("order", "payout")
    result["pick"] = value.get("pick", "first")
    if (not isinstance(result["order"], str) or result["order"] not in ORDERS
            or not isinstance(result["pick"], str) or result["pick"] not in PICKS):
        raise ValueError("วิธีเรียงหรือเลือกสินค้าไม่ถูกต้อง")
    result["repeat"] = _days(value.get("repeat", 7))
    result["extra"] = value.get("extra") is True
    return {**result, **_later(value)}


def _days(value):
    if type(value) is not int or not 0 <= value <= MAX_REPEAT:
        raise ValueError(f"วันป้องกันซ้ำต้องเป็นจำนวนเต็มตั้งแต่ 0 ถึง {MAX_REPEAT}")
    return value


def _categories(value):
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(c, str) or not _CATEGORY.fullmatch(c) for c in value):
        raise ValueError("หมวดสินค้าไม่ถูกต้อง เลือกจากหมวดที่พบในผลค้นหา")
    if len(set(value)) > MAX_CATEGORIES:
        raise ValueError(f"เลือกหมวดสินค้าได้ไม่เกิน {MAX_CATEGORIES} หมวด")
    return sorted(set(value))


def _later(value):
    """Only the later rules that are really set."""
    sold = _number(value.get("soldMin"), "ยอดขายขั้นต่ำ", nullable=True) or 0
    if sold != int(sold):
        raise ValueError("ยอดขายขั้นต่ำต้องเป็นจำนวนเต็ม")
    stock, there = value.get("inStock"), value.get("repeatDest")
    if stock is not None and type(stock) is not bool:
        raise ValueError("ตัวเลือกเฉพาะสินค้ามีสต็อกไม่ถูกต้อง")
    found = dict(soldMin=int(sold), inStock=bool(stock), categories=_categories(value.get("categories")),
                 ratingMin=_number(value.get("ratingMin"), "คะแนนรีวิวขั้นต่ำ", nullable=True, maximum=5) or 0)
    if there not in (None, "") or there is False:
        found["repeatDest"] = _days(there)      # 0 is a choice of its own: no limit per destination
    return {k: v for k, v in found.items() if k == "repeatDest" or v != LATER[k]}


def setting(rules, name):
    """One of the later rules, or what it means when it was never set."""
    return rules.get(name, LATER[name])


def repeat_days(rules):
    """``(days in the same set, days on the same Page, channel or phone)``."""
    there = setting(rules, "repeatDest")
    return rules["repeat"], rules["repeat"] if there is None else there


def split_terms(text):
    return list(dict.fromkeys(term.strip() for term in text.replace("，", ",").split(",") if term.strip()))
