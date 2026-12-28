"""กฎบทพูดและข้อความกราฟิกของคลิปเดี่ยว Meta AI 10 วินาที (pure functions, ไม่มี I/O)

ตัวนับและคำต้องห้ามย้ายมาจาก Triple Bot 15.0 (speech_length.py, tiktok_basket_words.py) — ใช้เฉพาะคลิปเดี่ยว
หน่วยที่นับคือ "ตัวอักษรไทยตามที่เขียน" (รวมสระและวรรณยุกต์ ไม่นับเว้นวรรค) อักษรละตินนับ 1 ตัวเลขนับ 4
% และ + นับ 8 เพราะถูกอ่านออกเสียงยาวกว่าที่เขียน
"""
from __future__ import annotations

import re

SECONDS = 10
FINISH_BY = 9
TARGET_MIN, TARGET_MAX = 82, 96          # round(96 * 0.85) .. round((10 - 0.5) * 10.15)
SLACK = 3                                # เกินขอบ 1-3 หน่วยคือ 0.1-0.3 วินาที ยังสร้างได้ (เตือน)
ACCEPT_MIN, ACCEPT_MAX = TARGET_MIN - SLACK, TARGET_MAX + SLACK

_THAI = re.compile(r"[฀-๿]")
_LATIN = re.compile(r"[A-Za-z]")
_DIGIT = re.compile(r"[0-9]")
_SIGN = re.compile(r"[%+]")

CHANNELS = ("comment", "caption", "basket", "ads", "none")
CHANNEL_NAMES = {"comment": "ลิงก์ในคอมเมนต์", "caption": "ลิงก์ในโพสต์", "basket": "ตะกร้า",
                 "ads": "โฆษณา (ปุ่มลิงก์)", "none": "ยังไม่รู้ปลายทาง"}
# แถบแดงล่างของคลิป: ขึ้นเฉพาะเมื่อรู้ปลายทางจริง
CTA_BY_CHANNEL = {"comment": "ดูลิงก์ในคอมเมนต์", "caption": "ดูลิงก์ในโพสต์", "basket": "ดูในตะกร้าได้เลย",
                  "ads": "กดดูรายละเอียด", "none": ""}

LIMITS = {"headline": 16, "subline": 32, "ribbon": 24, "badge": 12, "cta": 30}
LABELS = {"script": "บทพูด", "headline": "พาดหัวหลัก", "subline": "พาดหัวรอง", "ribbon": "ริบบิ้นจุดขาย",
          "badge": "ป้ายวงกลม", "cta": "แถบชวน"}

_CLAIMS = (
    ("อ้างของแท้", ("ของแท้",)),
    ("ราคา/ส่วนลด/โปร", ("ราคาพิเศษ", "ลดราคา", "ส่วนลด", "ลดเหลือ", "โปรโมชั่น", "โปรโมชัน", "ของแถม", "แถมฟรี",
                         "1 แถม 1", "ซื้อ 1 แถม", "แฟลชเซล", "flash sale")),
    ("ส่งฟรี", ("ส่งฟรี", "ฟรีค่าส่ง", "ฟรีค่าจัดส่ง")),
    ("รับประกัน", ("รับประกัน", "การันตี", "ไม่ผิดหวังแน่นอน")),
    ("เร่งด้วยจำนวนจำกัด", ("จำนวนจำกัด", "มีจำกัด", "หมดแล้วหมดเลย", "ก่อนของหมด")),
    ("เร่งให้ซื้อ", ("สั่งเลย", "สั่งได้เลย", "ซื้อได้เลย", "รีบสั่ง", "สั่งโลด", "ซื้อเลย", "ซื้อโลด", "รีบซื้อ",
                    "สั่งด่วน", "ซื้อด่วน", "กดด่วน", "รีบกด", "รีบจัด", "รีบเลย", "จัดเลย", "อย่ารอช้า", "รีบดู",
                    "รีบลอง", "รีบไปดู", "รีบไปกด", "รีบไปสั่ง", "รีบไปซื้อ", "รีบไปหา", "รีบไปลอง", "รีบมาดู",
                    "รีบมาลอง", "ซื้อเถอะ", "สั่งเถอะ", "จัดไป", "สั่งตอนนี้", "ซื้อตอนนี้")),
    ("ขอให้ช่วยกด/อุดหนุน", ("ช่วยกด", "ฝากกด", "อุดหนุน", "ช่วยซื้อ", "ช่วยแชร์")),
    ("อ้างเป็นที่สุด", ("ดีที่สุด", "ที่สุดในไทย", "ที่สุดในโลก", "อันดับ 1", "อันดับหนึ่ง", "ถูกที่สุด", "No.1",
                      "นัมเบอร์วัน")),
    ("ชักจูงไม่ให้คิด", ("ไม่ต้องคิดมาก", "ไม่ต้องคิดเยอะ", "คุ้มแน่นอน", "คุ้มชัวร์", "คุ้มสุด", "ไม่ต้องลังเล",
                       "ห้ามพลาด", "ของมันต้องมี")),
    ("พาออกนอกช่องทาง", ("ติดต่อได้ที่", "ติดต่อสอบถาม", "แอดไลน์", "ทักไลน์", "ทางไลน์", "ไลน์ไอดี", "ไอดีไลน์",
                        "ทักแชท", "ทักแชต", "ทักมา", "อินบ็อกซ์", "อินบอกซ์", "inbox")),
    ("อ้างว่าใช้เองแล้ว", ("ใช้มานาน", "ใช้มาแล้ว", "ใช้เองแล้ว", "ลองใช้แล้ว", "ใช้แล้วชอบ", "ฉันใช้อยู่",
                          "ผมใช้อยู่", "หนูใช้อยู่", "เราใช้อยู่", "จากที่ใช้", "ใช้ประจำ")),
    ("อ้างสรรพคุณทางการแพทย์", ("รักษาโรค", "รักษาสิว", "หายขาด", "หายเป็นปลิดทิ้ง", "ลดน้ำหนัก", "ต้านมะเร็ง",
                              "แก้โรค", "ลดความดัน", "ลดน้ำตาล", "ฆ่าเชื้อ 100", "ปลอดภัย 100")),
)

_LINK = re.compile(r"https?:|www\.|\.(?:com|co\.th|shop|link|me|ly)\b", re.I)
_PRICE = re.compile(r"฿|\bTHB\b|\d[\d,.]*\s*(?:บาท|\.-)|ราคา\s*\d", re.I)
_PERCENT_OFF = re.compile(r"ลด[^0-9%]{0,10}\d+\s*%")
_BUY_GET = re.compile(r"\d\s*แถม\s*\d|ซื้อ\s*\d+\s*(?:[^\s\d]{0,8}\s*)?แถม|แถม\s*(?:อีก\s*)?\d")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF️✀-➿]")

# หน่วยนับ: ตัวเลขต่างกันในกลุ่มเดียวกันถือว่าข้อมูลขัดกัน (เช่น "50 แผ่น" กับ "100 ชิ้น")
_UNITS = {
    "count": ("ชิ้น", "แผ่น", "ซอง", "เม็ด", "อัน", "ใบ", "ถ้วย", "ม้วน", "คู่", "แคปซูล", "ก้อน", "แท่ง", "pcs", "pc"),
    "pack": ("ขวด", "กล่อง", "แพ็คเกจ", "แพ็ค", "แพ็ก", "แพค", "ถุง", "หลอด", "กระปุก"),
    "weight": ("กิโลกรัม", "กก.", "kg", "กรัม", "g"),
    "volume": ("มิลลิลิตร", "มล.", "ml", "ลิตร", "l"),
}
_UNIT_GROUP = {unit: group for group, units in _UNITS.items() for unit in units}
_NUMBER_WORDS = dict(zip(("ศูนย์", "หนึ่ง", "สอง", "สาม", "สี่", "ห้า", "หก", "เจ็ด", "แปด", "เก้า"), range(10)))
_NUMBER_WORDS.update({"เอ็ด": 1, "ยี่": 2})
_PLACES = {"สิบ": 10, "ร้อย": 100, "พัน": 1000, "หมื่น": 10000, "แสน": 100000, "ล้าน": 1000000}
_NUMBER_TOKEN = "|".join([*_NUMBER_WORDS, *_PLACES])
_THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")
_QUANTITY = re.compile(
    rf"(?<![\d.,])(\d[\d,]*(?:\.\d+)?|(?:{_NUMBER_TOKEN})(?:\s*(?:{_NUMBER_TOKEN})){{0,15}})\s*(" +
    "|".join(re.escape(unit) for unit in sorted(_UNIT_GROUP, key=len, reverse=True)) +
    r")(?![A-Za-z])", re.I)


def spoken_chars(text: str | None) -> int:
    t = text or ""
    return round(len(_THAI.findall(t)) + len(_LATIN.findall(t)) + 4 * len(_DIGIT.findall(t)) + 8 * len(_SIGN.findall(t)))


def length_report(text: str | None) -> dict:
    n = spoken_chars(text)
    if n < ACCEPT_MIN:
        status, label = "blocked_short", "สั้นไป"
    elif n < TARGET_MIN:
        status, label = "short", "สั้นเล็กน้อย"
    elif n <= TARGET_MAX:
        status, label = "ok", "พอดี"
    elif n <= ACCEPT_MAX:
        status, label = "long", "ยาวเล็กน้อย"
    else:
        status, label = "blocked_long", "ยาวไป"
    return {"count": n, "min": TARGET_MIN, "max": TARGET_MAX, "status": status, "label": label,
            "blocked": status.startswith("blocked")}


def clean_line(text: str | None) -> str:
    """บรรทัดเดียว ไม่มี « » หรือเครื่องหมายคำพูดครอบ — พรอมต์ต้องมีบรรทัดพูดบรรทัดเดียว"""
    t = re.sub(r"[«»“”\"]", " ", str(text or ""))
    return re.sub(r"\s+", " ", t).strip()


def _quantity_value(number: str) -> str:
    if number[0].isdecimal():
        return number.translate(_THAI_DIGITS).replace(",", "")
    total, part, digit = 0, 0, None
    for word in re.findall(_NUMBER_TOKEN, number):
        if word == "ล้าน":
            total = (total + part + (digit or 0) or 1) * _PLACES[word]
            part, digit = 0, None
        elif word in _PLACES:
            part += (1 if digit is None else digit) * _PLACES[word]
            digit = None
        else:
            digit = _NUMBER_WORDS[word]
    return str(total + part + (digit or 0))


def quantities(*texts: str | None) -> dict:
    """กลุ่มหน่วย -> ชุดของ (ตัวเลข, หน่วย) ที่พบในข้อความ"""
    found: dict[str, set] = {}
    for text in texts:
        for number, unit in _QUANTITY.findall(str(text or "")):
            unit = unit.lower()
            found.setdefault(_UNIT_GROUP[unit], set()).add((_quantity_value(number), unit))
    return found


def quantity_conflicts(*texts: str | None) -> list[str]:
    """["50 แผ่น / 100 ชิ้น"] เมื่อแหล่งข้อมูลบอกตัวเลขต่างกันในกลุ่มเดียวกัน"""
    out = []
    for group, items in quantities(*texts).items():
        if len({number for number, _unit in items}) > 1:
            out.append(" / ".join(sorted(f"{n} {u}" for n, u in items)))
    return out


def product_texts(product: dict) -> tuple[str, ...]:
    return tuple(str(product.get(k) or "") for k in ("name", "brand", "category", "facts", "labelText", "verifiedBadge"))


def claim_problems(text: str, product: dict) -> list[str]:
    """เหตุผล (ไทย) ว่าข้อความนี้อ้างเกินข้อมูลอย่างไร ([] = ผ่าน) ชื่อสินค้า/แบรนด์ยังคงเป็นชื่อ ไม่ถูกจับ"""
    checked = str(text or "")
    for keep in (str(product.get("name") or ""), str(product.get("brand") or "")):
        if keep.strip():
            checked = checked.replace(keep.strip(), " ")
    low = checked.casefold()
    problems = []
    for why, words in _CLAIMS:
        hit = next((w for w in words if w.casefold() in low), None)
        if hit:
            problems.append(f"{why}: “{hit}”")
    if _LINK.search(checked):
        problems.append("มีลิงก์หรือชื่อเว็บ")
    if _PRICE.search(checked) or _PERCENT_OFF.search(checked):
        problems.append("มีราคาหรือส่วนลด (ไม่ใส่ราคาในคลิป)")
    if _BUY_GET.search(checked):
        problems.append("มีโปรแถม (ไม่ใส่โปรในคลิป)")
    # A listing name may itself contain one of two conflicting quantities.
    said = quantities(text)
    if said:
        known = quantities(*product_texts(product))
        for group, items in said.items():
            known_numbers = {number for number, _ in known.get(group, set())}
            if len(known_numbers) > 1:
                problems.append("จำนวนของสินค้านี้ขัดกันในข้อมูล จึงไม่พูดหรือเขียนตัวเลขจำนวน")
                break
            if any(number not in known_numbers for number, _ in items):
                problems.append("ตัวเลขจำนวนไม่มีในข้อมูลสินค้าที่ยืนยันแล้ว")
                break
    return problems


_DESTINATION_WORDS = {
    "comment": ("คอมเมนต์", "คอมเม้น", "ใต้โพสต์", "ใต้คลิป"),
    "caption": ("แคปชัน", "แคปชั่น", "ลิงก์ในโพสต์", "ลิงค์ในโพสต์"),
    "basket": ("ตะกร้า",),
}


def channel_problems(text: str, channel: str, product: dict) -> list[str]:
    """ข้อความชวนต้องตรงช่องทางจริง — ไม่รู้ปลายทางหรือเป็นโฆษณา = ไม่พูดถึงคอมเมนต์/ตะกร้า"""
    checked = str(text or "")
    for keep in (str(product.get("name") or ""), str(product.get("brand") or ""), str(product.get("category") or "")):
        if keep.strip():
            checked = checked.replace(keep.strip(), " ")
    problems = []
    for owner, words in _DESTINATION_WORDS.items():
        if owner == channel:
            continue
        hit = next((w for w in words if w in checked), None)
        if hit:
            problems.append(f"พูดถึง “{hit}” แต่คลิปนี้ใช้ช่องทาง {CHANNEL_NAMES.get(channel, channel)}")
    if channel == "none" and re.search(r"ลิง[กค]์", checked):
        problems.append("ยังไม่รู้ปลายทางจริง จึงไม่ชวนกดลิงก์")
    return problems


def check_script(script: str, channel: str, product: dict, *, voice: str) -> list[str]:
    line = clean_line(script)
    if not line:
        return ["ยังไม่มีบทพูด"]
    report = length_report(line)
    problems = []
    if report["status"] == "blocked_short":
        problems.append(f"บทสั้นไป {report['count']} หน่วย (ตั้งเป้า {TARGET_MIN}–{TARGET_MAX}) จะเหลือช่วงเงียบยาว")
    if report["status"] == "blocked_long":
        problems.append(f"บทยาวไป {report['count']} หน่วย (ตั้งเป้า {TARGET_MIN}–{TARGET_MAX}) พูดไม่จบภายในวินาทีที่ {FINISH_BY}")
    if _EMOJI.search(line):
        problems.append("บทพูดมีอีโมจิ")
    if voice == "female" and "ครับ" in line:
        problems.append("เลือกเสียงผู้หญิง กรุณาใช้ ค่ะ/คะ แทน ครับ")
    if voice == "male" and re.search(r"ค่ะ|นะคะ|คะ(?![\u0e00-\u0e7f])", line):
        problems.append("เลือกเสียงผู้ชาย กรุณาใช้ ครับ แทน ค่ะ/คะ")
    return problems + claim_problems(line, product) + channel_problems(line, channel, product)


def cta_for(channel: str) -> str:
    return CTA_BY_CHANNEL.get(channel, "")


def check_graphics(graphics: dict, channel: str, product: dict) -> dict[str, list[str]]:
    """ปัญหาต่อช่อง (ว่าง = ผ่านทุกช่อง)"""
    out: dict[str, list[str]] = {}
    for key, limit in LIMITS.items():
        text = str(graphics.get(key) or "").strip()
        issues = []
        if not text:
            if key == "headline":
                issues.append("ต้องมีพาดหัวหลัก")
        else:
            if len(text) > limit:
                issues.append(f"ยาว {len(text)} ตัวอักษร ได้ไม่เกิน {limit}")
            if _EMOJI.search(text):
                issues.append("ใช้อีโมจิไม่ได้")
            issues += claim_problems(text, product)
            if key in ("cta", "headline", "subline", "ribbon"):
                issues += channel_problems(text, channel, product)
            if key == "cta" and channel == "none":
                issues.append("ยังไม่รู้ปลายทางจริง จึงไม่ขึ้นแถบชวน")
            if key == "badge":
                verified = str(product.get("verifiedBadge") or "").strip()
                if text != verified:
                    issues.append("ป้ายวงกลมขึ้นได้เฉพาะข้อความที่ติ๊กว่าตรวจกับฉลากจริงแล้ว")
                if quantities(text) and quantity_conflicts(*product_texts(product)):
                    issues.append("ข้อมูลจำนวนขัดกัน จึงไม่ขึ้นป้ายจำนวน")
        if issues:
            out[key] = list(dict.fromkeys(issues))
    return out


def product_warnings(product: dict) -> list[str]:
    warnings = [f"ข้อมูลจำนวนขัดกัน ({c}) จึงไม่ขึ้นตัวเลขจำนวน ตรวจสลากและรูปก่อนเผยแพร่"
                for c in quantity_conflicts(*product_texts(product))]
    if not str(product.get("brand") or "").strip():
        warnings.append("ไม่ได้ระบุแบรนด์ บทและกราฟิกจะไม่เดาชื่อแบรนด์")
    return warnings
