"""Validated Shopee product rules shared by the UI and worker."""
import math

ORDERS = {"payout", "rate", "sold", "low", "high"}
PICKS = {"first", "top", "all"}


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
    repeat = value.get("repeat", 7)
    if type(repeat) is not int or not 0 <= repeat <= 3650:
        raise ValueError("วันป้องกันซ้ำต้องเป็นจำนวนเต็มตั้งแต่ 0 ถึง 3650")
    result["repeat"] = repeat
    result["extra"] = value.get("extra") is True
    return result


def split_terms(text):
    return list(dict.fromkeys(term.strip() for term in text.replace("，", ",").split(",") if term.strip()))
