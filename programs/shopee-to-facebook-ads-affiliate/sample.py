"""A small offline catalog and illustrative ad templates, never used in live runs."""

import html

CATEGORIES = {
    "เครื่องใช้ไฟฟ้า": [
        "เครื่องชงกาแฟมินิ",
        "หูฟังไร้สาย",
        "เครื่องฟอกอากาศ",
        "ลำโพงบลูทูธ",
        "โคมไฟตั้งโต๊ะ",
        "พัดลมตั้งโต๊ะ",
        "กาต้มน้ำไฟฟ้า",
        "เครื่องปั่นพกพา",
        "หม้อทอดลมร้อน",
        "กล้องดิจิทัล",
        "หูฟังครอบหู",
        "โคมไฟหัวเตียง",
    ],
    "ของใช้ในบ้าน": [
        "กาแฟดริปพร้อมเหยือก",
        "ที่แขวนของ",
        "กล่องเก็บของ",
        "ตะกร้าผ้า",
        "โคมไฟอ่านหนังสือ",
        "พัดลมเล็ก",
        "กาน้ำชา",
        "กระบอกน้ำ",
        "หม้ออเนกประสงค์",
        "กล่องใส่กล้อง",
        "ที่แขวนหูฟัง",
        "โคมไฟห้องนอน",
    ],
    "อุปกรณ์ไอที": [
        "เครื่องพิมพ์ฉลาก",
        "หูฟังเกมมิ่ง",
        "คอมพิวเตอร์ตั้งโต๊ะ",
        "ลำโพงพกพา",
        "ไฟสตรีมมิง",
        "พัดลม USB",
        "เครื่องอุ่นแก้ว USB",
        "ไมโครโฟนไร้สาย",
        "โปรเจกเตอร์มินิ",
        "กล้องเว็บแคม",
        "หูฟังไร้สาย",
        "ไฟโต๊ะคอม",
    ],
}
PALETTES = [
    ("#ffd2a8", "#f86a36"),
    ("#c5ddff", "#4464bd"),
    ("#cbead9", "#2c8c78"),
    ("#f3c7dc", "#cc4467"),
    ("#ffe398", "#e5a127"),
    ("#d9d1ff", "#8061cc"),
]
ART = [
    '<rect x="80" y="45" width="190" height="245" rx="28"/><rect x="110" y="110" width="165" height="150" rx="8" fill="#293042"/><rect x="92" y="48" width="193" height="79" rx="19" fill="url(#shine)"/><circle cx="238" cy="87" r="16" fill="#293042"/><path d="M145 130h66v12h-66z"/><circle cx="219" cy="216" r="20" fill="none" stroke="white" stroke-width="10"/><path d="M132 185h80v45q0 23-23 23h-34q-23 0-23-23z" fill="white"/>',
    '<path d="M57 207v-50a118 118 0 1 1 236 0v50" stroke="#273344" stroke-width="30" fill="none"/><path d="M60 144a116 116 0 0 1 230 0" stroke="currentColor" stroke-width="37" fill="none"/><g transform="rotate(-13 80 213)"><rect x="33" y="154" width="97" height="133" rx="43" fill="#273344"/><rect x="26" y="160" width="72" height="120" rx="36"/></g><g transform="rotate(13 269 213)"><rect x="220" y="154" width="97" height="133" rx="43" fill="#273344"/><rect x="252" y="160" width="72" height="120" rx="36"/></g>',
    '<rect x="83" y="35" width="184" height="260" rx="35" fill="url(#shine)"/><rect x="102" y="50" width="146" height="24" rx="12" fill="#33434c"/><circle cx="175" cy="126" r="24"/><circle cx="175" cy="126" r="17" fill="#233343"/><path d="M107 199h135m-135 18h135m-135 18h135m-135 18h135" stroke="#9badb9" stroke-width="6"/>',
    '<rect x="63" y="48" width="224" height="238" rx="37" fill="#243141"/><rect x="63" y="40" width="213" height="243" rx="37"/><circle cx="168" cy="182" r="84" fill="#303342"/><circle cx="168" cy="182" r="62" fill="#151c28"/><circle cx="168" cy="182" r="35" fill="url(#shine)"/><circle cx="172" cy="73" r="11" fill="#263143"/>',
    '<path d="M174 275V110" stroke="#263143" stroke-width="18"/><ellipse cx="174" cy="277" rx="100" ry="17"/><path d="M42 160a133 130 0 0 1 266 0Z"/><ellipse cx="175" cy="160" rx="133" ry="20" fill="#fff8de"/>',
    '<rect x="161" y="171" width="28" height="108" rx="12"/><ellipse cx="175" cy="283" rx="89" ry="15"/><circle cx="175" cy="136" r="116"/><circle cx="175" cy="136" r="104" fill="white"/>'
    + "".join(
        f'<ellipse cx="175" cy="84" rx="28" ry="49" transform="rotate({a} 175 136)"/>'
        for a in range(0, 360, 72)
    )
    + '<circle cx="175" cy="136" r="24" fill="#283043"/>',
    '<path d="M228 94q138-1 1 154" fill="none" stroke="#2b3444" stroke-width="24"/><path d="M80 137 27 81l91 20q3-42 95-26l42 178q7 33-39 33H110q-51 0-40-49z"/><rect x="102" y="58" width="119" height="24" rx="10" fill="#273243"/><rect x="131" y="126" width="20" height="107" rx="10" fill="white"/>',
    '<rect x="110" y="55" width="130" height="230" rx="46" fill="url(#shine)"/><rect x="103" y="40" width="144" height="55" rx="20"/><rect x="103" y="203" width="144" height="88" rx="23"/><circle cx="175" cy="245" r="19" fill="white"/>',
    '<rect x="60" y="55" width="230" height="230" rx="59"/><rect x="77" y="75" width="196" height="88" rx="39" fill="#273243"/><circle cx="175" cy="119" r="30" fill="url(#shine)"/><rect x="150" y="171" width="50" height="96" rx="19" fill="#273243"/>',
    '<rect x="36" y="87" width="278" height="172" rx="27"/><path d="M122 90l19-34h76l20 34" fill="#293242"/><circle cx="175" cy="173" r="87" fill="url(#shine)"/><circle cx="175" cy="173" r="74" fill="#203344"/><circle cx="175" cy="173" r="49" fill="#131925"/><circle cx="195" cy="149" r="15" fill="white"/><rect x="57" y="104" width="37" height="15" rx="5" fill="white"/>',
]


def catalog(keyword):
    prices = [2390, 1590, 2190, 1290, 749, 890, 990, 690, 1890, 2690, 490, 329]
    rates = [18, 24, 15, 22, 26, 20, 16, 21, 7, 4, 19, 25]
    out = []
    seen = set()
    for g, (cat, names) in enumerate(CATEGORIES.items(), 1):
        for i, name in enumerate(names):
            if keyword.lower() not in cat.lower() and not name.lower().startswith(
                keyword.lower()
            ):
                continue
            if name in seen:
                continue
            seen.add(name)
            out.append(
                dict(
                    shopId=g,
                    itemId=i + 10,
                    name=name,
                    stock=1,
                    price=prices[i],
                    commissionRate=rates[i],
                    isCommXtra=i % 6 != 4,
                    isFlashSale=i % 3 == 0,
                    discountPct=[35, 20, 28, 14, 40][i % 5],
                    monthlySold=(15 - i) * 93,
                )
            )
    return out


def sample_choice(p):
    title = p["name"]
    return dict(
        key=p["key"],
        reason=f"ลด {p['discount']}% · ค่าคอมประมาณ {p['estimate']:,.2f} บาทต่อชิ้น",
        caption=f"{title} กำลังจัดโปร เช็กราคาและตัวเลือกที่ร้านก่อนสั่งซื้อ",
        prompts=[
            title + " " + x
            for x in ["เปิดตัวสินค้า", "มุมด้านหน้า", "รายละเอียด", "มุมใช้งาน", "สรุปโปร"]
        ],
    )


def art(p, i):
    n = int(p["key"].split("-")[1]) - 10
    bg, ink = PALETTES[n % 6]
    if p.get("theme"):
        theme = p["theme"]["square" if i == 0 else "carousel"]
        bg, ink = theme["palette"][:2]
    a = [0, -12, 10, -5, 6][i]
    if p.get("theme"):
        a += theme["angle"]
    label = ["ดีลวันนี้", "01 / 04", "02 / 04", "03 / 04", "04 / 04"][i]
    line = [
        f"฿{p['price']:,.0f}",
        "เจอแล้ว ดีลน่าสนใจ",
        f"ลด {p['discount']}%",
        f"฿{p['price']:,.0f}",
        "ดูโปรที่หน้าร้าน",
    ][i]
    size = [1, 0.86, 1.25, 0.92, 1.04][i]
    return f'''<!doctype html><meta charset="utf-8"><style>
    body{{margin:0;background:{bg};color:#17243a;font: bold 59px Tahoma;text-align:center}}
    header{{display:flex;justify-content:space-between;margin:58px 65px 0;font-size:32px;align-items:center}}
    b{{background:#19283b;color:white;padding:12px 32px;border-radius:50px}}
    svg{{width:715px;height:650px;overflow:visible}}footer{{font-size:93px;line-height:1.3}}</style>
    <header><b>{label}</b><span>ตัวอย่าง • AFFILIATE STUDIO</span></header>
    <svg viewBox="0 0 350 330" color="{ink}" fill="currentColor">
    <defs><linearGradient id="shine"><stop stop-color="#dadeeb"/><stop offset=".33" stop-color="#fff"/><stop offset="1" stop-color="#ccd1de"/></linearGradient></defs>
    <circle cx="175" cy="171" r="154" fill="#ffffff61"/>
    <ellipse cx="175" cy="299" rx="121" ry="12" fill="#1e31451c"/>
    <g transform="translate(175 165) rotate({a}) scale({size}) translate(-175 -165)">{ART[n % 10]}</g></svg>
    <div>{html.escape(p["name"])}</div><footer>{line}</footer>'''
