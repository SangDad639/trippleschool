"""Which products the rules leave out and why, and the order of the rest. Same input, same answer: no clock, no
network, no chance. The queue's search and the "สินค้า Shopee" page both use this (shopee_search.find)."""
from collections import Counter
import math

from product_rules import setting, split_terms

# Every reason a product can be left out for, by code, in the order the screen lists them.
LABELS = {
    "blockedProduct": "สินค้าอยู่ในบัญชีดำ",
    "blockedShop": "ร้านอยู่ในบัญชีดำ",
    "repeatSet": "เพิ่งใช้ในชุดเดียวกัน",
    "repeatDest": "เพิ่งใช้ในปลายทางเดียวกัน",
    "incomplete": "ชื่อหรือรูปสินค้าไม่ครบ",
    "avoid": "มีคำที่ไม่ต้องการ",
    "noPrice": "ไม่มีข้อมูลราคา",
    "min": "ราคาต่ำกว่าที่กำหนด",
    "max": "ราคาสูงกว่าที่กำหนด",
    "notAffiliate": "ไม่ใช่สินค้า Affiliate (ไม่มีค่าคอม)",
    "extra": "ไม่ใช่สินค้าค่าคอมพิเศษ",
    "rate": "ค่าคอม (%) ต่ำกว่าที่กำหนด",
    "payout": "ค่าคอม (บาท) ต่ำกว่าที่กำหนด",
    "sold": "ยอดขายต่ำกว่าที่กำหนด",
    "rating": "คะแนนรีวิวต่ำกว่าที่กำหนด",
    "category": "อยู่นอกหมวดที่เลือก",
    "stock": "สินค้าหมดหรือไม่รู้สต็อก",
    "held": "Shopee ไม่ออกลิงก์ให้ (พัก 1 วัน)",
    "aiLimit": "เกินจำนวนที่ให้ AI ตรวจในรอบนี้",
    "terms": "ไม่ตรงคำค้น",
    "claimed": "อีกชุดกำลังใช้กับปลายทางเดียวกัน",
    "link": "สร้างหรือยืนยันลิงก์ไม่ได้",
    "recheck": "เอาออกจากบัญชีดำแล้ว รอค้นหาใหม่",
}
BLOCKED = ("blockedProduct", "blockedShop")
_RANK = {"payout": "payout", "rate": "rate", "sold": "sold", "rating": "rating", "low": "price", "high": "price"}
# "balanced": out of 100. Each part is how many of the other products of the round this one beats, in percent; an
# equal one counts half. assets/products.js shows the same points while the rules are edited.
BALANCED = (("payout", 40), ("sold", 30), ("rating", 20), ("rate", 10))


def _by_product(product, rules):
    name = product["name"].casefold()
    if not name or not product["image"]:
        return "incomplete", "ข้อมูลชื่อหรือรูปสินค้าไม่ครบ"
    if any(word.casefold() in name for word in split_terms(rules["avoid"])):
        return "avoid", "มีคำที่ไม่ต้องการ"
    if product["price"] is None:
        return "noPrice", "ไม่มีข้อมูลราคา"
    if rules["min"] is not None and product["price"] < rules["min"]:
        return "min", "ราคาต่ำกว่าที่กำหนด"
    if rules["max"] is not None and product["priceMax"] > rules["max"]:
        return "max", "ราคาสูงกว่าที่กำหนด"
    return None


def _by_commission(product, rules):
    if product["rate"] is None:
        return "notAffiliate", "ไม่มีข้อมูลค่าคอม"
    if product["rate"] <= 0:
        return "notAffiliate", "ค่าคอม 0% ไม่ใช่สินค้า Affiliate"
    if rules["extra"] and not product["extra"]:
        return "extra", "ไม่ใช่สินค้าค่าคอมพิเศษ"
    if product["rate"] < rules["rate"]:
        return "rate", "ค่าคอม (%) ต่ำกว่าที่กำหนด"
    if product["payout"] < rules["payout"]:
        return "payout", "ค่าคอม (บาท) ต่ำกว่าที่กำหนด"
    return None


def _by_popularity(product, rules):
    sold, rating, categories = (setting(rules, k) for k in ("soldMin", "ratingMin", "categories"))
    if sold and (product.get("sold") or 0) < sold:
        return "sold", f"ขายแล้ว {product.get('sold') or 0:,} ชิ้น ต่ำกว่าที่กำหนด"
    if rating and not product.get("rating"):
        return "rating", "ยังไม่มีคะแนนรีวิว"
    if rating and product["rating"] < rating:
        return "rating", f"คะแนนรีวิว {product['rating']:g} ต่ำกว่าที่กำหนด"
    if categories and product.get("categoryId") not in categories:
        return "category", "อยู่นอกหมวดที่เลือก" if product.get("categoryId") else "Shopee ไม่บอกหมวดของสินค้านี้"
    if product["stock"] == 0:
        return "stock", "สินค้าหมด"
    if setting(rules, "inStock") and not (type(product["stock"]) in (int, float) and product["stock"] > 0):
        return "stock", "Shopee ไม่บอกจำนวนสต็อก"
    return None


def verdict(product, rules):
    """``(code, why)`` of the first rule that leaves this product out, or ``("", "")``."""
    return (_by_product(product, rules) or _by_commission(product, rules) or _by_popularity(product, rules)
            or ("", ""))


def reason(product, rules, seen=()):
    """Why the rules leave this product out; empty when it qualifies."""
    return "เคยใช้ในปลายทางนี้ภายในระยะห้ามซ้ำ" if product["url"] in seen else verdict(product, rules)[1]


def leave_out(item, code, why):
    item.update(rule=code, reason=why)


def removed(items):
    """How many products each rule left out, the most first. Every product is counted once, by its first reason."""
    counts = Counter(item["rule"] for item in items if item.get("reason") and item.get("rule") in LABELS)
    place = {code: n for n, code in enumerate(LABELS)}
    return [dict(code=code, label=LABELS[code], count=counts[code])
            for code in sorted(counts, key=lambda c: (-counts[c], place[c]))]


# ----- order ----------------------------------------------------------------------------------------

def _beaten(values):
    """For each value, the percent of the other values it beats; an equal one counts half."""
    others = len(values) - 1
    if not others:
        return [100]
    return [50 * (2 * sum(o < value for o in values) + values.count(value) - 1) / others for value in values]


def scores(products):
    """``{address: 0-100}`` for "balanced", rounded half up to one decimal like the screen does."""
    totals = [0.0] * len(products)
    for key, weight in BALANCED:
        for n, share in enumerate(_beaten([p.get(key) or 0 for p in products])):
            totals[n] += share * weight / 100
    return {p["url"]: math.floor(total * 10 + .5) / 10 for p, total in zip(products, totals)}


def rank(products, order):
    """Best first. Equal ones go by commission in baht, then by address, so the order never changes by itself."""
    if order == "balanced":
        points = scores(products)
        return sorted(products, key=lambda p: (-points[p["url"]], -(p["payout"] or 0), p["url"]))
    key = _RANK[order]
    return sorted(products, key=lambda p: (
        p[key] is None, (p[key] or 0) * (1 if order == "low" else -1), -(p["payout"] or 0), p["url"]))
