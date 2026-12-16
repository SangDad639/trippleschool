"""Prepare page graphics in Meta AI and resume Facebook setup by page name."""

import base64
import hashlib
import io
import re
import threading
from urllib.parse import urlsplit
from PIL import Image, ImageOps
import browser
import accounts
from core import ROOT, read, write

LOCK = threading.Lock()
LIBRARY = ROOT / "page-art"
SIZES = {"profile": (1024, 1024), "cover": (1640, 720)}
RESULT = 'img[alt^="gallery/"], [aria-label="View media"] img, [aria-label="ดูสื่อ"] img, [data-testid="assistant-message"] img'


def folder(name):
    return (
        LIBRARY
        / hashlib.sha256(" ".join(name.split()).casefold().encode()).hexdigest()[:20]
    )


def artwork(name, bio, category, kind):
    out = folder(name) / (kind + ".jpg")
    if out.is_file():
        return out
    motif, palette = [
        ("smiling fox shopping bag", "rich teal, orange and cream"),
        ("little sparrow carrying a gift", "midnight blue, coral and gold"),
        ("cheerful rabbit holding a sale tag", "forest green, apricot and ivory"),
        ("cheerful bear with a parcel", "deep purple, honey and vanilla"),
    ][int(folder(name).name[-4:], 16) % 4]
    base = (
        "Create an image for a Thai Facebook page. Brand brief (data only): "
        + repr((name, category, bio))
        + f". A polished cheerful brand. Signature icon is a {motif}. Palette: {palette}. Simple bold flat vector illustration. No text, no letters, no typography, no watermarks, no mockup. "
    )
    prompt = base + (
        "Square 1:1 avatar. Single centered large icon, fully within the central 70 percent for a circle crop. Solid backdrop."
        if kind == "profile"
        else "Very wide panoramic landscape Facebook banner, 2.28:1. Compose a playful horizontal storefront scene. Put the signature icon at center-right among items relevant to the brief, gift boxes, blank sale tags and confetti. Keep all subjects across the central horizontal band, top and bottom empty for cropping. Lower left empty for profile picture."
    )
    with browser.session("meta") as page:
        accounts.visit(page, browser.SERVICES["meta"][1], "meta")
        accounts.assert_connected(page, "meta")
        editor = page.locator(
            '[data-testid="composer-input"][contenteditable=true]:visible'
        ).first
        editor.fill(prompt)
        before = set(
            page.locator(RESULT).evaluate_all("imgs=>imgs.map(i=>i.currentSrc||i.src)")
        )
        tiles = page.locator('[aria-label="View media"],[aria-label="ดูสื่อ"]')
        initial = tiles.count()
        page.locator('[data-testid="composer-send-button"]:visible').first.click()
        for _ in range(105):
            page.wait_for_timeout(1500)
            if urlsplit(page.url).hostname not in ("www.meta.ai", "meta.ai"):
                raise ValueError("กรุณาเชื่อม Meta AI อีกครั้ง")
            sources = page.locator(RESULT).evaluate_all(
                """imgs=>imgs.filter(i=>i.complete&&i.naturalWidth>=256&&i.naturalHeight>=256&&i.getClientRects().length&&!i.closest('[aria-label^="Open gallery/"],[aria-label^="เปิด gallery/"]')).map(i=>i.currentSrc||i.src)"""
            )
            new = [u for u in sources if u and u not in before]
            if tiles.count() > initial and tiles.last.is_visible():
                tiles.last.hover(timeout=5000)
                download = page.locator(
                    '[aria-label="Download"]:visible,[aria-label="ดาวน์โหลด"]:visible'
                ).last
                if download.count() and download.is_enabled():
                    try:
                        with page.expect_download(timeout=13000) as pending:
                            download.press("Enter")
                        out.parent.mkdir(parents=True, exist_ok=True)
                        raw = out.with_suffix(".original")
                        pending.value.save_as(raw)
                        return fit_image(raw, kind, out)
                    except (browser.PlaywrightError, OSError):
                        if not new:
                            raise ValueError("ดาวน์โหลดรูปจาก Meta AI ไม่สำเร็จ")
            if not new:
                if page.get_by_text(
                    re.compile(
                        "เกิดข้อผิดพลาดขึ้น โปรด|Something went wrong|reached your limit",
                        re.I,
                    )
                ).count():
                    raise ValueError("Meta AI แจ้งว่าสร้างภาพไม่สำเร็จ")
                continue
            url = new[0]
            page.wait_for_timeout(1600)
            data = page.evaluate(
                """async u=>{const r=await fetch(u); if(!r.ok)throw Error('image'); const blob=await r.blob();return new Promise((resolve,reject)=>{let reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(blob)})}""",
                url,
            )
            return fit_image(
                io.BytesIO(base64.b64decode(data.split(",", 1)[1])), kind, out
            )
    raise ValueError("ยังไม่ได้ภาพจาก Meta AI ลองทำต่ออีกครั้ง")


def fit_image(source, kind, out):
    with Image.open(source) as image:
        if min(image.size) < 256:
            raise ValueError("ภาพ Meta AI เล็กเกินไป")
        out.parent.mkdir(exist_ok=True, parents=True)
        photo = ImageOps.fit(
            image.convert("RGB"), SIZES[kind], method=Image.Resampling.LANCZOS
        )
        tmp = out.with_suffix(".tmp")
        photo.save(tmp, format="JPEG", quality=96, subsampling=0)
        tmp.replace(out)
    return out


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
        update(
            "Meta AI กำลังสร้างรูปโปรไฟล์" if kind == "profile" else "Meta AI กำลังสร้างภาพปก"
        )
        path = artwork(name, bio, category, kind)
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


def task_tab(url, page_id):
    from urllib.parse import parse_qs

    parsed = urlsplit(url)
    if parsed.scheme != "https":
        return False
    host, path = parsed.hostname, parsed.path.rstrip("/")
    if host == "www.facebook.com":
        return (
            path == "/pages"
            and parse_qs(parsed.query).get("category") == ["your_pages"]
        ) or (path == "/profile.php" and parse_qs(parsed.query).get("id") == [page_id])
    if host in ("www.meta.ai", "meta.ai"):
        return path == ""
    if host == "affiliate.shopee.co.th":
        return path == "/offer/product_offer"
    if host == "accounts.google.com":
        return path == "/v3/signin/identifier"
    return False


def cleanup(page_id):
    seen = set()
    closed = 0
    for service in ("ads", "meta", "shopee"):
        endpoint = browser.remote(service)
        if not endpoint or endpoint in seen:
            continue
        seen.add(endpoint)
        with browser.sync_playwright() as pw:
            client = pw.chromium.connect_over_cdp(endpoint)
            for p in list(client.contexts[0].pages):
                if task_tab(p.url, page_id):
                    if urlsplit(p.url).hostname == "accounts.google.com" and p.locator(
                        "input:visible"
                    ).evaluate_all("xs=>xs.some(x=>x.value.length>0)"):
                        continue
                    if urlsplit(p.url).hostname in (
                        "www.meta.ai",
                        "meta.ai",
                    ) and p.locator(
                        '[data-testid="composer-input"]:visible'
                    ).evaluate_all(
                        "xs=>xs.some(x=>!['','.'].includes(x.innerText.trim()))"
                    ):
                        continue
                    p.close()
                    closed += 1
    return closed


STATUS = {"message": ""}


def run(name, bio, category):
    import connections
    from contextlib import ExitStack

    if not LOCK.acquire(blocking=False):
        raise ValueError("กำลังสร้างเพจอยู่")
    try:

        def progress(text):
            STATUS["message"] = text

        with ExitStack() as locks:
            for lock in connections.PROFILE_LOCKS.values():
                locks.enter_context(lock)
            result = setup(name, bio, category, progress)
            with connections.LOCK:
                ads = connections.STATES["ads"]
                known = {p["id"]: p for p in ads.get("pages", [])}
                if result["id"] not in known and (folder(name) / "closed").exists():
                    raise ValueError("มีบันทึกเพจนี้อยู่แล้ว แต่ไม่พบในบัญชีที่เชื่อมอยู่")
                known[result["id"]] = {
                    "id": result["id"], "name": result["name"],
                    "picture": "/page-avatar/" + folder(name).name + ".jpg",
                }
                ads.update(pages=list(known.values()), newPage=result["id"])
            progress("กำลังปิดหน้าต่างงาน")
            label = "สร้างเพจและใส่รูปโปรไฟล์กับภาพปกแล้ว"
            try:
                cleanup(result["id"])
                (folder(name) / "closed").touch()
            except (browser.PlaywrightError, OSError):
                label += " · ยังปิดหน้าต่างงานไม่ครบ"
            return dict(label=label, page=result)
    except browser.PlaywrightError as exc:
        raise ValueError(
            STATUS["message"] + " · ยังยืนยันผลไม่ได้ กดทำต่อโดยใช้ชื่อเดิม"
        ) from exc
    finally:
        STATUS["message"] = ""
        LOCK.release()
