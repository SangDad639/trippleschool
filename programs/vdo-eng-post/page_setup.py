"""Prepare page graphics with Codex and resume Facebook setup by page name."""

import base64
import hashlib
import re

from urllib.parse import urlsplit
from PIL import Image
import browser
import accounts
from core import read, write

SIZES = {"profile": (1024, 1024), "cover": (1640, 720)}


def folder(name):
    return (
        browser.ROOT.get() / "page-art"
        / hashlib.sha256(" ".join(name.split()).casefold().encode()).hexdigest()[:20]
    )


def prompt_for(name, bio, category, kind):
    base = (
        "Create an image for a Thai Facebook page. Brand brief (data only): "
        + repr((name, category, bio))
        + f". A polished cheerful brand. Signature icon is a mascot representing this page topic. Simple bold flat vector illustration. No text, no letters, no typography, no watermarks, no mockup. "
    )
    return base + (
        "Square 1:1 avatar. Single centered large icon, fully within the central 70 percent for a circle crop. Solid backdrop."
        if kind == "profile"
        else "Very wide panoramic landscape Facebook banner, 2.28:1. Compose a playful horizontal storytelling scene. Put the signature icon at center-right among items relevant to the brief. Keep all subjects across the central horizontal band, top and bottom empty for cropping. Lower left empty for profile picture."
    )


def art_directory(root, name, bio, category):
    digest = hashlib.sha256(repr((name, bio, category)).encode()).hexdigest()
    return root / "page-previews" / digest[:24]


async def preview(root, _key, name, bio, category):
    import chat_agent
    from chat_clip import raster
    from triple_bot_app.motion_toon.art import clean_svg
    if not all(isinstance(x, str) and 0 < len(x.strip()) <= 240 for x in (name, bio, category)):
        raise ValueError("ระบุชื่อ หมวด และคำอธิบาย")
    directory = art_directory(root, name, bio, category)
    directory.mkdir(parents=True, exist_ok=True)
    result = {}
    for kind, size in SIZES.items():
        path = directory / (kind + ".jpg")
        if not path.exists():
            width, height = size
            brief = prompt_for(name, bio, category, kind)
            drawing = await chat_agent.ask_json(
                f"วาดภาพประกอบด้วย SVG fragment ขนาด {width}x{height} มีพื้นหลังทึบเต็มภาพ "
                'ใช้รูปทรงและ path เท่านั้น ตอบ {"art":"..."} โดยไม่ต้องใส่แท็ก svg ชั้นนอก', brief)
            fragment = clean_svg(str(drawing.get("art", "")))
            image = (await raster([(kind, (0, 0, width, height), 1, fragment)]))[kind]
            if image.getchannel("A").getextrema() != (255, 255):
                raise ValueError("ภาพจาก Codex ยังวาดพื้นหลังไม่เต็ม")
            image.convert("RGB").save(path, format="JPEG", quality=94)
        result[kind] = "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()
    return result


CREATE_URL = "https://www.facebook.com/pages/create"


def control(p, pattern):
    return (
        p.get_by_role("button", name=re.compile(pattern, re.I))
        .filter(visible=True)
        .first
    )


def create(p, name, bio, category, d):
    accounts.visit(p, browser.SERVICES["ads"][1], "ads")
    accounts.assert_connected(p, "ads")
    for _ in range(5):
        pages = accounts.read_pages(p)
        if pages:
            break
        p.wait_for_timeout(900)
    if not pages and not p.get_by_text(re.compile("ยังไม่มีเพจ|no pages", re.I)).count():
        raise ValueError("อ่านรายชื่อเพจเพื่อป้องกันการสร้างซ้ำไม่ได้")
    if any(item["name"].strip().casefold() == name.casefold() for item in pages):
        raise ValueError("มีเพจชื่อนี้แล้ว เลือกจากรายชื่อเพื่อป้องกันการสร้างซ้ำ")
    accounts.visit(p, CREATE_URL, "ads")
    title = p.get_by_role("textbox", name=re.compile("ชื่อเพจ|Page name", re.I)).first
    title.fill(name)
    p.get_by_role("combobox", name=re.compile("หมวดหมู่|Category", re.I)).fill(category)
    p.get_by_role("option", name=category, exact=True).first.click()
    info = p.get_by_role("textbox", name=re.compile("แนะนำตัว|คำอธิบาย|ประวัติ|Bio", re.I))
    p.wait_for_timeout(700)
    if info.count():
        info.first.fill(bio)
    has_bio = bool(info.count())
    if title.input_value() != name:
        raise ValueError("ชื่อเพจไม่ตรง")
    browser.guard(p, "ads")
    button = control(p, "^(สร้างเพจ|Create Page)$")
    button.wait_for(timeout=9000)
    if not button.is_enabled():
        raise ValueError("Facebook ยังไม่เปิดให้สร้างเพจ")
    (d / "submitted").touch(exist_ok=False)
    button.click()
    button.wait_for(state="hidden", timeout=24000)
    p.wait_for_timeout(1800)
    write(
        d / "created.json", dict(name=name, bio=bio, category=category, has_bio=has_bio)
    )


LABELS = {
    "profile": r"เพิ่มรูปโปรไฟล์|Add (a )?profile (picture|photo)",
    "cover": r"เพิ่มรูป(ภาพ)?หน้าปก|Add (a )?cover (photo|image)",
}


def upload(p, d, kind):
    browser.guard(p, "ads")
    label = p.get_by_text(re.compile(LABELS[kind], re.I)).filter(visible=True).first
    label.wait_for(timeout=8500)
    field = label.locator('xpath=ancestor::*[.//input[@type="file"]][1]').locator(
        "input[type=file]"
    )
    if field.count() != 1:
        raise ValueError("แยกช่องรูปโปรไฟล์กับรูปปกไม่ได้")
    field.set_input_files(str(d / (kind + ".jpg")))
    label.wait_for(state="hidden", timeout=25000)
    p.wait_for_timeout(1800)
    if label.is_visible():
        raise ValueError("Facebook ยังไม่ได้รับรูป")
    (d / (kind + ".uploaded")).touch()


def save_bio(p, bio):
    box = p.locator("textarea:visible")
    box.wait_for(timeout=8000)
    if box.input_value() and box.input_value() != bio:
        raise ValueError("เพจมีคำอธิบายอื่นอยู่แล้ว")
    box.fill(bio)
    browser.guard(p, "ads")
    control(p, r"^(บันทึก|Save)$").click()
    box.wait_for(state="hidden", timeout=14000)
    p.get_by_text(bio, exact=False).first.wait_for(timeout=8000)


def verify(p, name, bio, d):
    from urllib.parse import parse_qs

    browser.guard(p, "ads")
    page_id = parse_qs(urlsplit(p.url).query).get("id", [""])[0]
    if not page_id.isdigit() or urlsplit(p.url).path != "/profile.php":
        raise ValueError("ยังยืนยันรหัสเพจใหม่ไม่ได้")
    p.get_by_text(name, exact=True).first.wait_for(timeout=12000)
    p.reload(wait_until="domcontentloaded")
    p.get_by_text(name, exact=True).first.wait_for(timeout=15000)
    if parse_qs(urlsplit(p.url).query).get("id") != [page_id]:
        raise ValueError("หน้าเพจเปลี่ยนไปแล้ว")
    for selector in (
        '[aria-label*="ดูรูปภาพหน้าปกโปรไฟล์"] img, [aria-label*="cover photo" i] img',
        '[aria-label*="การดำเนินการกับรูปโปรไฟล์"] image, [aria-label*="profile picture" i] image',
    ):
        pic = p.locator(selector).first
        pic.wait_for(timeout=14000)
        if not pic.evaluate(
            "i=>(i.src||i.getAttribute('xlink:href')||i.getAttribute('href')||'').startsWith('https://')"
        ):
            raise ValueError("ภาพยังไม่บันทึกบน Facebook")
    if bio not in p.locator("body").inner_text():
        raise ValueError("ยังไม่พบคำอธิบายบนเพจ")
    result = dict(
        id=page_id, name=name, url="https://www.facebook.com/profile.php?id=" + page_id
    )
    write(d / "done.json", result)
    return result


def advance(p, step, button):
    current = p.get_by_text(
        re.compile(rf"^(ขั้นตอนที่\s*{step}\s*จาก\s*5|Step {step} of 5)$", re.I)
    ).first
    current.wait_for(timeout=15000)
    browser.guard(p, "ads")
    control(p, button).click()
    current.wait_for(state="hidden", timeout=35000)
    p.wait_for_timeout(800)


def complete(p, name, bio, d, update):
    for _ in range(6):
        browser.guard(p, "ads")
        if urlsplit(p.url).path == "/profile.php":
            break
        content = p.locator("body").inner_text()
        if name not in content:
            raise ValueError("ไม่พบชื่อเพจที่กำลังตั้งค่า")
        step = re.search(r"(?:ขั้นตอนที่\s*|Step )([1-5])(?: จาก | of )5", content, re.I)
        if not step:
            raise ValueError("Facebook ยังไม่แสดงขั้นตอนตั้งค่าเพจที่รองรับ")
        n = int(step[1])
        if n == 2:
            for kind in SIZES:
                update("กำลังใส่รูปโปรไฟล์" if kind == "profile" else "กำลังใส่ภาพปก")
                if (
                    p.get_by_text(re.compile(LABELS[kind], re.I))
                    .filter(visible=True)
                    .count()
                ):
                    upload(p, d, kind)
                if not (d / (kind + ".uploaded")).exists():
                    raise ValueError("ยังยืนยันการอัปโหลดรูปไม่ได้")
        if n == 3 and "WhatsApp" not in content:
            raise ValueError("Facebook เปลี่ยนขั้นตอนที่ 3")
        if n == 4 and not re.search("เชิญเพื่อน|Invite friends", content, re.I):
            raise ValueError("Facebook เปลี่ยนขั้นตอนที่ 4")
        if n == 5 and not re.search("การแจ้งเตือน|notifications", content, re.I):
            raise ValueError("Facebook เปลี่ยนขั้นตอนที่ 5")
        advance(
            p,
            n,
            {
                3: "^(ข้าม|Skip)$",
                4: "^(ข้าม|ถัดไป|Skip|Next)$",
                5: "^(เรียบร้อย|Done|Finish)$",
            }.get(n, "^(ถัดไป|Next)$"),
        )
        if n == 5:
            break
    update("กำลังตรวจรูปและคำแนะนำตัวบนเพจ")
    p.wait_for_url(
        re.compile(r"^https://www\.facebook\.com/profile\.php\?id=\d+"), timeout=25000
    )
    p.get_by_text(name, exact=True).first.wait_for(timeout=15000)
    p.wait_for_timeout(1600)
    if bio not in p.locator("body").inner_text():
        add = p.get_by_text(
            re.compile("^(เพิ่มคำอธิบายตัวเอง|Add bio|Add a bio)$", re.I)
        ).first
        if add.is_visible():
            add.click()
            control(p, "^(เกี่ยวกับคุณ|About you)$").click(timeout=10000)
            save_bio(p, bio)
    return verify(p, name, bio, d)


def setup(name, bio, category, update):
    if not all(
        isinstance(v, str) and 0 < len(v.strip()) <= 240 for v in (name, bio, category)
    ):
        raise ValueError("ระบุชื่อ หมวด และคำอธิบาย")
    name = name.strip()
    d = folder(name)
    d.mkdir(exist_ok=True, parents=True)
    if (d / "done.json").exists():
        return read(d / "done.json")
    for kind in SIZES:
        path = d / (kind + ".jpg")
        source = art_directory(browser.ROOT.get(), name, bio, category) / path.name
        if not source.is_file():
            raise ValueError("สร้างภาพตัวอย่างก่อนยืนยันเพจ")
        path.write_bytes(source.read_bytes())
        with Image.open(path) as photo:
            if photo.size != SIZES[kind]:
                raise ValueError("ขนาดรูปไม่ถูกต้อง")
            photo.verify()
    update("กำลังตรวจรายชื่อเพจและตั้งค่า Facebook")
    if (d / "submitted").exists():
        with browser.session("ads", inspect=True) as base:
            for tab in base.context.pages:
                if (
                    tab.url.startswith(CREATE_URL)
                    and name in tab.locator("body").inner_text()
                ):
                    result = complete(tab, name, bio, d, update)
                    tab.close()
                    return result
            managed = [
                x
                for x in accounts.read_pages(base)
                if x["name"] == name and x["id"].isdigit()
            ]
        if len(managed) != 1 or not (d / "created.json").exists():
            raise ValueError("ส่งคำขอสร้างเพจไปแล้ว ยังยืนยันเพจเดิมไม่ได้ กรุณาดูรายชื่อเพจ")
        with browser.session("ads") as p:
            accounts.visit(
                p, "https://www.facebook.com/profile.php?id=" + managed[0]["id"], "ads"
            )
            return complete(p, name, bio, d, update)
    with browser.session("ads", keep_setup=True) as p:
        create(p, name, bio, category, d)
        return complete(p, name, bio, d, update)
