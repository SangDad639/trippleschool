"""Resumable Ads Manager automation through its visible Thai editor, without Ads API."""

import hashlib
import json
import re
import shutil
import os
from contextlib import contextmanager
from datetime import datetime
from urllib.parse import parse_qs, urlencode, urlsplit

import browser
import ad_naming
import cpc
from core import BKK, now, read, write, money, update

NAMES = {"campaigns": "แคมเปญ", "adsets": "ชุดโฆษณา", "ads": "โฆษณา"}
BUDGET = "งบประมาณตลอดอายุการใช้งาน daily"
MONTHS = "มกราคม กุมภาพันธ์ มีนาคม เมษายน พฤษภาคม มิถุนายน กรกฎาคม สิงหาคม กันยายน ตุลาคม พฤศจิกายน ธันวาคม".split()


@contextmanager
def exclusive():
    """Release the OS lock even if a worker crashes; never share one live editor."""
    path = browser.ROOT / "profiles" / "ads-operation.lock"
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("a+b") as handle:
        if not path.stat().st_size:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError("Ads Manager มีงานกำลังใช้หน้าต่างอยู่ กรุณารอให้งานนั้นจบ") from error
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(handle.fileno(),fcntl.LOCK_UN)


def calendar_date(value):
    value = value.strip()
    for pattern in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            pass
    match = re.fullmatch(r"(\d{1,2})\s+(\S+)\s+(\d{4})", value)
    if not match or match[2] not in MONTHS:
        raise ValueError("อ่านวันเริ่ม Ads Manager ไม่สำเร็จ")
    year = int(match[3])
    return datetime(year - 543 if year > 2400 else year, MONTHS.index(match[2])+1, int(match[1])).date()


def fingerprint(plan):
    return hashlib.sha256(json.dumps(plan, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def editor_url(account, campaign, adset=None, ads=None, level="ads"):
    ids = [str(x) for x in (account, campaign, adset) if x is not None]
    if level not in NAMES or any(not re.fullmatch(r"[0-9]+", x) for x in ids):
        raise ValueError("รหัสบัญชีหรือแบบร่าง Ads Manager ไม่ถูกต้อง")
    query = dict(act=account, selected_campaign_ids=campaign, treenav="true")
    if adset:
        query["selected_adset_ids"] = adset
    if ads:
        if any(not re.fullmatch(r"[0-9]+", str(x)) for x in ads):
            raise ValueError("รหัสโฆษณาไม่ถูกต้อง")
        query["selected_ad_ids"] = ",".join(ads)
    return "https://adsmanager.facebook.com/adsmanager/manage/" + level + "/edit/standalone?" + urlencode(query)


def selected_ids(url, account):
    parsed = urlsplit(url)
    q = parse_qs(parsed.query)
    if parsed.scheme != "https" or parsed.hostname != "adsmanager.facebook.com" or q.get("act") != [account]:
        raise ValueError("Ads Manager เปิดบัญชีไม่ตรงกับงาน")
    result = {}
    for key in ("campaign", "adset", "ad"):
        values = q.get("selected_" + key + "_ids", [""])[0].split(",")
        if any(not re.fullmatch(r"[0-9]+", x) for x in values):
            raise ValueError("ยังอ่านรหัสแบบร่าง Ads Manager ไม่ครบ")
        result[key] = values
    if len(result["campaign"]) != 1 or len(result["adset"]) != 1:
        raise ValueError("ต้องเปิดแบบร่างของงานนี้เพียงแคมเปญเดียว")
    return result


def tree_children(grid, set_id):
    """Meta virtualizes rows; DOM order changes while visual top positions stay ordered."""
    rows=grid.evaluate("""node=>[...node.querySelectorAll('[role=row]')]
        .sort((a,b)=>parseFloat(a.style.top)-parseFloat(b.style.top))
        .map(row=>{const h=row.querySelector('[role=rowheader]');
            return h?{type:h.getAttribute('data-objecttype'),id:h.getAttribute('data-id')}:null})
        .filter(Boolean)""")
    collecting=False
    children=[]
    for row in rows:
        if row["type"]=="CAMPAIGN":
            if collecting:
                break
            collecting=row["id"]==set_id
        elif collecting and row["type"]=="ADGROUP":
            children.append(row["id"])
    return children


class Editor:
    def __init__(self, page, folder, plan):
        self.page, self.d, self.plan = page, folder, plan
        self.labels=ad_naming.names(plan,read(folder/"job.json") if (folder/"job.json").exists() else {})
        self.file = folder / "ads-draft.json"
        self.record = read(self.file) if self.file.exists() else dict(
            account=plan["account"], fingerprint=fingerprint(plan), sets={})
        if self.record["account"] != plan["account"] or self.record["fingerprint"] != fingerprint(plan):
            raise ValueError("แผนเปลี่ยนจากแบบร่างที่บันทึกไว้ ต้องตรวจแบบร่างเดิมก่อน")

    def save(self):
        write(self.file, self.record)

    def button(self, name, scope=None):
        return (scope or self.page).get_by_role("button", name=name, exact=True)

    def saved(self):
        self.page.wait_for_timeout(1000)
        for attempt in range(60):
            text = self.page.locator("body").inner_text()
            if "กำลังบันทึก" not in text:
                return
            self.page.wait_for_timeout(500)
        raise ValueError("Ads Manager ยังบันทึกแบบร่างไม่เสร็จ")

    def field(self, node, value):
        if node.input_value() == str(value):
            return
        node.fill(str(value))
        browser.expect(node).to_have_value(str(value))
        node.press("Tab")

    def checked(self, node, value):
        node.wait_for(state="attached")
        if node.is_checked() != value:
            node.click(no_wait_after=True)
            browser.expect(node).to_be_checked(checked=value, timeout=15000)

    def name(self, level, value):
        placeholder = "ป้อนชื่อ" + NAMES[level] + "ของคุณที่นี่..."
        field = self.page.get_by_placeholder(placeholder, exact=True)
        self.field(field, value)
        self.saved()

    def go(self, level, item=None, ad=None):
        campaign = self.record["campaign"]
        previous = self.page
        self.page = previous.context.new_page()
        self.page.set_default_timeout(20000)
        self.record["target"] = browser.target_id(self.page.context,self.page)
        self.save()
        # Release the old renderer instead of accumulating Ads Manager's editor state.
        previous.close()
        self.page.goto(editor_url(self.plan["account"], campaign,
            item["id"] if item else None, [ad] if ad else None, level), wait_until="domcontentloaded",timeout=60000)
        self.page.get_by_role("heading", name="ชื่อ" + NAMES[level], exact=True).first.wait_for(timeout=40000)
        q = parse_qs(urlsplit(self.page.url).query)
        if q.get("act") != [self.plan["account"]] or q.get("selected_campaign_ids") != [campaign]:
            raise ValueError("เปิดแบบร่างผิดบัญชีหรือแคมเปญ")

    def reveal(self, heading, delta=650):
        self.page.get_by_role("heading", name=heading, exact=True).hover()
        self.page.mouse.wheel(0, delta)
        self.page.wait_for_timeout(700)

    def create(self):
        # An uncertain remote create is reconciled, never automatically repeated.
        if self.record.get("creating"):
            raise ValueError("Ads Manager สร้างแบบร่างค้างไว้ ต้องตรวจแบบร่างก่อนทำต่อ")
        self.page.goto("https://adsmanager.facebook.com/adsmanager/manage/campaigns?act=" +
                       self.plan["account"], wait_until="domcontentloaded")
        self.button("สร้าง").first.wait_for(timeout=40000)
        self.record["creating"] = True
        self.save()
        self.button("สร้าง").first.click()
        self.page.get_by_role("radio", name="จำนวนผู้เข้าชม", exact=True).check()
        self.button("ดำเนินการต่อ").click()
        self.page.get_by_role("button", name=re.compile("^แคมเปญจำนวนผู้เข้าชมแบบสร้างเอง")).click()
        self.button("ดำเนินการต่อ").click()
        self.page.get_by_role("heading", name="ชื่อแคมเปญ", exact=True).first.wait_for(timeout=40000)
        self.name("campaigns", self.labels["campaign"])
        self.page.get_by_role("button", name=re.compile("^งบประมาณของชุดโฆษณา")).click()
        self.page.wait_for_timeout(500)
        dialog = self.page.get_by_role("dialog")
        if dialog.count():
            self.button("ปิดการแชร์งบประมาณ", dialog).click()
        self.button("ถัดไป").click()
        self.page.get_by_role("heading", name="ชื่อชุดโฆษณา", exact=True).first.wait_for(timeout=40000)
        ids = selected_ids(self.page.url, self.plan["account"])
        self.record.update(campaign=ids["campaign"][0], creating=False)
        self.record["sets"][self.plan["sets"][0]["tag"]] = dict(
            id=ids["adset"][0], ads={}, new_ads=ids["ad"])
        self.save()

    def set_budget(self, product):
        self.checked(self.page.get_by_role("radio", name="เว็บไซต์", exact=True), True)
        self.reveal("คอนเวอร์ชั่น", 1000)
        field = self.page.get_by_role("textbox", name=BUDGET, exact=True)
        number = self.page.get_by_role("spinbutton", name=BUDGET, exact=True)
        field.or_(number).wait_for(timeout=40000)
        if field.count():
            field.click()
            self.page.wait_for_timeout(500)
            if not number.count() and field.count():
                field.click()
        number.wait_for()
        self.field(number, product["budget"])
        self.saved()
        displayed = self.page.get_by_role("textbox", name=BUDGET, exact=True)
        value = displayed.input_value() if displayed.count() else number.input_value()
        if money(value) != money(product["budget"]):
            raise ValueError("งบใน Ads Manager ไม่ตรงกับสูตร")
        text = self.page.locator("body").inner_text()
        if "GMT+7" not in text or "THB" not in text:
            raise ValueError("Ads Manager ต้องใช้เงินบาทและเวลาไทย")
        if self.plan.get("start_mode") == "scheduled":
            at = datetime.fromisoformat(self.plan["start_at"]).astimezone(BKK)
            if at <= now():
                raise ValueError("พ้นเวลาเริ่มยิงแอด กรุณาเลือกเวลาใหม่")
        else:
            at = now()
        date = self.page.get_by_role("textbox", name="เลือกวันที่และเวลา ตัวเลือกวันที่", exact=True)
        date.fill(at.strftime("%d/%m/%Y"))
        date.press("Tab")
        if self.plan.get("start_mode") == "scheduled":
            for label, value in (("ชั่วโมง", at.hour), ("นาที", at.minute)):
                field = self.page.get_by_role("spinbutton", name=label, exact=True)
                current = int(field.get_attribute("aria-valuenow"))
                for _ in range(abs(value-current)):
                    field.press("ArrowUp" if value > current else "ArrowDown")
                browser.expect(field).to_have_attribute("aria-valuenow", str(value))
                field.press("Tab")
        else:
            hour = int(self.page.get_by_role("spinbutton", name="ชั่วโมง", exact=True).get_attribute("aria-valuenow"))
            minute = int(self.page.get_by_role("spinbutton", name="นาที", exact=True).get_attribute("aria-valuenow"))
            if (hour, minute) > (at.hour, at.minute):
                raise ValueError("เวลาเริ่มแบบร่างอยู่ในอนาคต ต้องตรวจเวลาเริ่มทันที")
        self.saved()

    def identity(self):
        picker = self.page.get_by_role("combobox", name=re.compile("^เลือกเพจ "))
        picker.wait_for(timeout=40000)
        if picker.inner_text().strip() != self.plan["page"]:
            picker.click()
            self.page.get_by_role("combobox", name="เลือกเพจ", exact=True).fill(self.plan["page"])
            self.page.get_by_role("option", name=self.plan["page"], exact=True).click()
            self.saved()
        browser.expect(picker).to_contain_text(self.plan["page"])

    def upload(self, ad, carousel=False):
        if not re.fullmatch(r"as[a-f0-9]{12}\d{3}-(square|carousel)",ad.get("name","")):
            raise ValueError("ชื่อชิ้นงานอัปโหลดไม่ตรงกับรหัสโปรเจกต์")
        paths = []
        for index, source in enumerate(ad["files"], 1):
            source_path = (self.d / source).resolve()
            if not source_path.is_relative_to(self.d.resolve()) or source_path.suffix != ".jpg":
                raise ValueError("ไฟล์อัปโหลดต้องเป็นภาพภายในโปรเจกต์นี้")
            revision=hashlib.sha256(source_path.read_bytes()).hexdigest()[:12]
            target = self.d / "ads-upload" / f'{ad["name"]}-{revision}-{index}.jpg'
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(source_path, target)
            paths.append(target)
        box = self.page.get_by_role("dialog").last
        with self.page.expect_file_chooser() as chooser:
            self.button("อัพโหลด", box).click()
        chooser.value.set_files([str(p) for p in paths])
        for path in paths:
            box.get_by_role("button", name=re.compile(r"(?:^|\s)" + re.escape(path.name) + r" 1080 ⨯ 1080$")).wait_for(timeout=60000)
        if carousel:
            for path in paths:
                box.get_by_role("button", name=re.compile(r"(?:^|\s)" + re.escape(path.name) + r" 1080 ⨯ 1080$")).click()
            self.button("ดำเนินการต่อ", box).click()
        else:
            self.button("ถัดไป", box).last.click()
        return paths

    def square(self, ad):
        if not self.page.get_by_role("dialog").count():
            self.reveal("ชิ้นงานโฆษณา")
            remove = self.button("ลบสื่อออก")
            if remove.count():
                remove.click()
                self.saved()
            setup = self.button("ตั้งค่าชิ้นงานโฆษณา")
            if setup.count():
                setup.click()
                self.page.get_by_role("menuitem", name="โฆษณาแบบรูปภาพ", exact=True).click()
            else:
                self.button("เพิ่มสื่อ").click()
                self.page.get_by_role("menuitem", name="เพิ่มรูปภาพ", exact=True).click()
        self.upload(ad)
        box = self.page.get_by_role("dialog").first
        box.get_by_role("heading", name="การตั้งค่าชิ้นงานโฆษณา", exact=True).wait_for()
        self.button("ถัดไป", box).last.click()
        self.finish_square(ad)

    def finish_square(self, ad):
        if self.page.get_by_role("dialog").count() > 1:
            self.button("ยกเลิก", self.page.get_by_role("dialog").last).click()
        box = self.page.get_by_role("dialog").first
        box.get_by_role("heading", name="ข้อความ", exact=True).wait_for()
        box.get_by_text("คำอธิบาย", exact=True).wait_for(timeout=40000)
        caption = box.get_by_role("combobox", name="ข้อความหลัก", exact=True)
        if caption.count():
            caption.fill(ad["caption"])
            box.get_by_role("textbox", name="ข้อความพาดหัว", exact=True).fill(ad["headline"])
        else:
            fields = box.get_by_role("textbox")
            if fields.count() != 3:
                raise ValueError("ช่องข้อความ Ads Manager เปลี่ยน ต้องตรวจแบบร่างก่อน")
            fields.nth(0).fill(ad["caption"])
            fields.nth(1).fill(ad["headline"])
        for _ in range(50):
            choices = box.get_by_role("checkbox", checked=True)
            before = choices.count()
            if not before:
                break
            choices.first.click(no_wait_after=True)
            self.page.wait_for_timeout(400)
            if self.page.get_by_role("dialog").count() > 1:
                self.button("ยกเลิก", self.page.get_by_role("dialog").last).click()
            for attempt in range(30):
                if choices.count() < before:
                    break
                self.page.wait_for_timeout(100)
            else:
                raise ValueError("ยังปิดข้อความแนะนำของ Ads Manager ไม่สำเร็จ")
        self.button("ถัดไป", box).last.click()
        for heading in ("การสร้างรูปภาพสำหรับชิ้นงานโฆษณา Advantage+", "การสร้างวิดีโอสำหรับชิ้นงานโฆษณา Advantage+"):
            box.get_by_role("heading", name=heading, exact=True).wait_for()
            self.button("ถัดไป", box).last.click()
        box.get_by_role("heading", name="การเพิ่มประสิทธิภาพชิ้นงานโฆษณา Advantage+", exact=True).wait_for()
        self.disable_enhancements(box)
        self.button("เรียบร้อย", box).click()
        self.saved()

    def disable_enhancements(self, box):
        for name in ("การปรับปรุงข้อความ", "เพิ่มแท็กสินค้า", "การตกแต่งรูป", "เพิ่มเพลง", "เพิ่มภาพเคลื่อนไหว", "เพิ่มโอเวอร์เลย์"):
            switch = box.get_by_role("switch", name=name, exact=True)
            if switch.count() and switch.is_checked():
                switch.click(no_wait_after=True)
                self.page.wait_for_timeout(400)
                dialogs = self.page.get_by_role("dialog")
                if dialogs.count() > 1:
                    self.button("ปิด", dialogs.last).click()
                browser.expect(switch).not_to_be_checked(timeout=15000)

    def carousel(self, ad):
        self.reveal("ชิ้นงานโฆษณา")
        container = self.page.locator('[data-surface="/am/editor_drawer/editor:ad/ad_creative_section/carousel_cards_field"]')
        self.button("เพิ่มการ์ด", container).wait_for(timeout=40000)
        cards = container.get_by_role("list").locator(':scope > div > [role="listitem"]')
        for _ in range(10):
            count = cards.count()
            if not count:
                break
            card = cards.first
            header = card.locator(':scope > [role="button"]')
            if header.get_attribute("aria-expanded") != "true":
                header.click(no_wait_after=True)
                browser.expect(header).to_have_attribute("aria-expanded", "true")
            self.button("ลบออก", card.get_by_role("region")).click()
            browser.expect(cards).to_have_count(count-1)
        browser.expect(cards).to_have_count(0)
        self.button("เพิ่มการ์ด", container).click()
        self.page.get_by_role("menuitem", name="เพิ่มการ์ดรูปภาพ", exact=True).click()
        self.upload(ad, carousel=True)
        browser.expect(cards).to_have_count(4)
        self.fill_carousel(ad)

    def square_fields(self):
        self.reveal("ชิ้นงานโฆษณา",500)
        fields=self.page.get_by_role("textbox",name="",exact=True)
        for _ in range(8):
            if fields.count()==3:
                # Recommendations load above this block and can move/unmount it.
                self.page.wait_for_timeout(1200)
                if fields.count()==3:
                    fields.first.scroll_into_view_if_needed(timeout=3000)
                    self.page.wait_for_timeout(300)
                    if fields.count()==3:
                        return fields
            self.page.mouse.wheel(0,400)
            self.page.wait_for_timeout(600)
        browser.expect(fields).to_have_count(3,timeout=5000)
        return fields

    def square_text(self,ad):
        fields=self.square_fields()
        self.field(fields.nth(0),ad["caption"])
        self.field(fields.nth(1),ad["headline"])
        self.saved()

    def fill_carousel(self, ad):
        container = self.page.locator('[data-surface="/am/editor_drawer/editor:ad/ad_creative_section/carousel_cards_field"]')
        cards = container.get_by_role("list").locator(':scope > div > [role="listitem"]')
        browser.expect(cards).to_have_count(4)
        for index in range(4):
            card = cards.nth(index)
            header = card.locator(':scope > [role="button"]')
            if header.get_attribute("aria-expanded") != "true":
                header.click(no_wait_after=True)
                browser.expect(header).to_have_attribute("aria-expanded", "true")
            region = card.get_by_role("region")
            self.field(region.get_by_role("textbox", name="ข้อความพาดหัว", exact=True), ad["headline"])
            self.saved()
            self.field(region.get_by_role("textbox", name="", exact=True), ad["link"])
            self.saved()
        # Main caption is the textarea outside the four card regions.
        self.field(self.page.get_by_role("textbox", name="", exact=True).last, ad["caption"])
        self.saved()

    def reconcile_duplicate(self):
        pending=self.record.get("pending_duplicate")
        if pending and pending["level"] == "ads":
            return self.reconcile_ad_duplicate(pending)
        if not pending or pending["level"] != "adsets":
            raise ValueError("ต้องตรวจผลสำเนาเดิมก่อนสร้างรายการถัดไป")
        source_tag=next((tag for tag,item in self.record["sets"].items()
                         if item["id"]==pending["source"]),None)
        if source_tag is None:
            raise ValueError("รหัสต้นแบบสำเนาไม่อยู่ในงานนี้")
        self.go("adsets",self.record["sets"][source_tag])
        source_name=self.page.get_by_placeholder("ป้อนชื่อชุดโฆษณาของคุณที่นี่...",exact=True).input_value()
        if source_name not in (source_tag,self.labels["sets"][source_tag]):
            raise ValueError("ชื่อชุดต้นแบบไม่ตรงกับงานนี้")
        grid=self.page.get_by_role("grid",name="grid",exact=True)
        copy_name=source_name+" - สำเนา"
        header=grid.get_by_role("rowheader",name="ชุดโฆษณา",exact=True).filter(
            has=self.page.get_by_text(copy_name,exact=True))
        browser.expect(header).to_have_count(1,timeout=30000)
        header.get_by_text(copy_name,exact=True).click(no_wait_after=True)
        field=self.page.get_by_placeholder("ป้อนชื่อชุดโฆษณาของคุณที่นี่...",exact=True)
        browser.expect(field).to_have_value(copy_name,timeout=20000)
        known_sets={item["id"] for item in self.record["sets"].values()}
        q=parse_qs(urlsplit(self.page.url).query)
        new_ids=q.get("selected_adset_ids",[""])[0].split(",")
        if (urlsplit(self.page.url).hostname!="adsmanager.facebook.com"
                or q.get("act")!=[self.plan["account"]]
                or q.get("selected_campaign_ids")!=[self.record["campaign"]]
                or len(new_ids)!=1 or not re.fullmatch(r"\d+",new_ids[0])
                or new_ids[0] in known_sets):
            raise ValueError("ยังยืนยันชุดสำเนาที่สร้างไว้ไม่ได้ จะไม่สร้างซ้ำ")
        self.go("adsets",dict(id=new_ids[0]))
        browser.expect(self.page.get_by_placeholder("ป้อนชื่อชุดโฆษณาของคุณที่นี่...",exact=True)).to_have_value(copy_name)
        grid=self.page.get_by_role("grid",name="grid",exact=True)
        grid.get_by_role("rowheader",name="โฆษณา",exact=True).first.wait_for(state="attached",timeout=30000)
        # Read IDs from the two child rows of this exact set, never from other drafts.
        children=tree_children(grid,new_ids[0])
        known_ads={a["id"] for item in self.record["sets"].values() for a in item["ads"].values()}
        if (len(set(children))!=len(children) or any(
                not child or not re.fullmatch(r"\d+",child) or child in known_ads for child in children)):
            raise ValueError("รหัสโฆษณาของสำเนาไม่ตรงกับงานนี้")
        expected=len(self.record["sets"][source_tag]["ads"])
        if len(children)!=expected or not children:
            raise ValueError("ยังอ่านโฆษณาของชุดสำเนาไม่ครบ")
        result=dict(id=new_ids[0],ads={},new_ads=children)
        self.record["sets"][pending["destination"]]=result
        self.record.setdefault("reconciled",[]).append(dict(source=pending["source"],
            destination=pending["destination"],id=new_ids[0],time=now().isoformat()))
        self.record.pop("pending_duplicate")
        self.save()
        return result

    def reconcile_ad_duplicate(self, pending):
        matches=[(item,name) for item in self.record["sets"].values()
                 for name,ad in item["ads"].items() if ad["id"]==pending["source"]]
        if len(matches)!=1:
            raise ValueError("โฆษณาต้นแบบไม่อยู่ในงานนี้")
        item,source_name=matches[0]
        self.go("ads",item,pending["source"])
        actual_name=self.page.get_by_placeholder("ป้อนชื่อโฆษณาของคุณที่นี่...",exact=True).input_value()
        if actual_name not in (source_name,self.labels["ads"][source_name]):
            raise ValueError("ชื่อโฆษณาต้นแบบไม่ตรงกับงานนี้")
        copy_name=actual_name+" - สำเนา"
        grid=self.page.get_by_role("grid",name="grid",exact=True)
        header=grid.get_by_role("rowheader",name="โฆษณา",exact=True).filter(
            has=self.page.get_by_text(copy_name,exact=True))
        browser.expect(header).to_have_count(1,timeout=30000)
        header.get_by_text(copy_name,exact=True).click(no_wait_after=True)
        browser.expect(self.page.get_by_placeholder("ป้อนชื่อโฆษณาของคุณที่นี่...",exact=True)).to_have_value(copy_name)
        ids=selected_ids(self.page.url,self.plan["account"])
        known={a["id"] for s in self.record["sets"].values() for a in s["ads"].values()}
        if (ids["campaign"]!=[self.record["campaign"]] or ids["adset"]!=[item["id"]]
                or len(ids["ad"])!=1 or ids["ad"][0] in known):
            raise ValueError("ยังยืนยันโฆษณาสำเนาไม่ได้ จะไม่สร้างซ้ำ")
        result=dict(id=ids["ad"][0],prepared=False)
        item["ads"][pending["destination"]]=result
        self.record.pop("pending_duplicate")
        self.save()
        return result

    def duplicate(self, level, item, destination, ad=None):
        if self.record.get("pending_duplicate"):
            raise ValueError("มีการทำสำเนาแบบร่างที่ยังไม่ยืนยันผล ต้องตรวจแบบร่างก่อน")
        self.go(level, item, ad)
        source_name=self.page.get_by_placeholder("ป้อนชื่อ"+NAMES[level]+"ของคุณที่นี่...",exact=True).input_value()
        expected_id = ad if ad else item["id"]
        self.button("เมนูการดำเนินการ").last.click()
        menu = self.page.get_by_role("menu")
        browser.expect(menu.get_by_text("ID: " + expected_id, exact=True)).to_be_visible()
        self.record["pending_duplicate"] = dict(level=level, source=expected_id, destination=destination)
        self.save()
        menu.get_by_role("menuitem", name="สร้างซ้ำด่วน", exact=True).click()
        dialog = self.page.get_by_role("dialog")
        dialog.get_by_role("heading", name="สร้าง" + NAMES[level] + "ของคุณซ้ำ", exact=True).wait_for()
        master = dialog.get_by_role("checkbox", name="ใช้คำแนะนำ", exact=True)
        if master.count():
            self.checked(master, False)
        else:
            for box in dialog.get_by_role("checkbox").all():
                self.checked(box, False)
        self.button("สร้างซ้ำ", dialog).click()
        if level == "adsets":
            self.page.get_by_role("grid",name="grid",exact=True).get_by_text(
                source_name+" - สำเนา",
                exact=True).wait_for(timeout=30000)
            return self.reconcile_duplicate()
        return self.reconcile_duplicate()

    def configure_ad(self, product, ad, item, remote):
        self.go("ads", item, remote["id"])
        self.name("ads", self.labels["ads"][ad["name"]])
        self.identity()
        self.reveal("การตั้งค่าโฆษณา", 500)
        radio = self.page.get_by_role("radio", name="ภาพสไลด์" if ad["kind"] == "carousel" else "รูปภาพหรือวิดีโอเดียว", exact=True)
        self.checked(radio, True)
        self.reveal("ปลายทาง", 350)
        link = self.page.get_by_role("textbox", name="ดู URL เพิ่มเติม" if ad["kind"] == "carousel" else "URL เว็บไซต์", exact=True)
        self.field(link, ad["link"])
        self.saved()
        if remote.get("text_only"):
            if ad["kind"]=="square":
                self.square_text(ad)
            else:
                self.reveal("ชิ้นงานโฆษณา")
                self.fill_carousel(ad)
            remote.update(prepared=True,files=ad["files"],link=ad["link"])
            remote.pop("text_only",None)
            self.save()
            return
        if ad["kind"] == "square":
            self.square(ad)
            self.square_text(ad)
        else:
            self.carousel(ad)
        remote.update(prepared=True, files=ad["files"], link=ad["link"])
        remote.pop("text_only",None)
        self.save()

    def map_ads(self, product, item):
        expected = {ad["kind"]: ad for ad in product["ads"]}
        for ad_id in item.get("new_ads", [])[:]:
            self.go("ads", item, ad_id)
            field = self.page.get_by_placeholder("ป้อนชื่อโฆษณาของคุณที่นี่...", exact=True)
            name = field.input_value()
            kind = next((key for key in expected if "-" + key in name), None)
            if kind is None:
                kind=next((key for key in expected if name.endswith(" · "+ad_naming.FORMATS[key])),None)
            if kind is None and name == "โฆษณาจำนวนผู้เข้าชมใหม่" and not item["ads"]:
                kind = next(iter(expected))
            if kind is None and len(expected) == 1:
                kind = next(iter(expected))
            if kind is None:
                raise ValueError("ไม่ทราบรูปแบบโฆษณาในแบบร่าง")
            target = expected[kind]["name"]
            if target in item["ads"] and item["ads"][target]["id"] != ad_id:
                raise ValueError("มีโฆษณารูปแบบเดิมซ้ำในชุด")
            item["ads"][target] = dict(id=ad_id, prepared=False)
            item["new_ads"].remove(ad_id)
            self.save()

    def sync_names(self):
        version=fingerprint(self.labels)
        if self.record.get("names_version")==version:
            return
        self.go("campaigns")
        self.name("campaigns",self.labels["campaign"])
        for product in self.plan["sets"]:
            item=self.record["sets"].get(product["tag"])
            if not item:
                continue
            self.go("adsets",item)
            self.name("adsets",self.labels["sets"][product["tag"]])
            for ad in product["ads"]:
                remote=item["ads"].get(ad["name"])
                if remote:
                    self.go("ads",item,remote["id"])
                    self.name("ads",self.labels["ads"][ad["name"]])
        self.record["names_version"]=version
        self.save()

    def prepare(self):
        if self.record.get("pending_duplicate"):
            self.reconcile_duplicate()
        if not self.record.get("campaign"):
            self.create()
        else:
            self.sync_names()
        first = self.plan["sets"][0]
        for index, product in enumerate(self.plan["sets"], 1):
            from core import update
            update(self.d, message=f"เตรียมแบบร่าง Ads Manager ชุด {index} / {len(self.plan['sets'])}")
            item = self.record["sets"].get(product["tag"])
            if (item and item.get("prepared") and not item.get("new_ads")
                    and set(item["ads"])=={ad["name"] for ad in product["ads"]}
                    and all(ad.get("prepared") for ad in item["ads"].values())):
                # The read-back review below still checks every saved remote object.
                continue
            if item is None:
                item = self.duplicate("adsets", self.record["sets"][first["tag"]], product["tag"])
            self.go("adsets", item)
            self.name("adsets", self.labels["sets"][product["tag"]])
            self.set_budget(product)
            self.facebook_only()
            self.map_ads(product, item)
            for ad in product["ads"]:
                remote = item["ads"].get(ad["name"])
                if remote is None:
                    source = next(iter(item["ads"].values()))
                    remote = self.duplicate("ads", item, ad["name"], source["id"])
                if not remote.get("prepared"):
                    self.configure_ad(product, ad, item, remote)
            item["prepared"] = True
            self.save()

    def campaign_budget(self):
        self.go("campaigns")
        self.reveal("รายละเอียดแคมเปญ", 850)
        self.page.get_by_role("button", name=re.compile("^งบประมาณของชุดโฆษณา")).click()
        self.page.wait_for_timeout(700)
        dialogs = self.page.get_by_role("dialog")
        if dialogs.count():
            self.button("ปิดการแชร์งบประมาณ", dialogs.last).click()
        self.saved()

    def facebook_only(self):
        self.reveal("กลุ่มเป้าหมาย",1200)
        platform = self.page.get_by_role("button", name=re.compile("^แพลตฟอร์ม(?: |$)"))
        if not platform.count():
            self.page.get_by_role("link",name="แสดงการตั้งค่าเพิ่มเติม",exact=True).last.click()
        platform.wait_for(timeout=40000)
        if platform.get_attribute("aria-expanded") != "true":
            platform.click()
        self.checked(self.page.get_by_role("checkbox",name="Facebook",exact=True),True)
        for name in ("Instagram","Audience Network","WhatsApp","Threads"):
            node = self.page.get_by_role("checkbox",name=name,exact=True)
            if node.count():
                self.checked(node,False)
        self.saved()

    def review(self):
        validate_record(self.record, self.plan)
        evidence = []
        for index,product in enumerate(self.plan["sets"],1):
            update(self.d, phase="audit", audited=index-1,
                   message=f"ตรวจแบบร่าง Ads Manager ชุด {index} / {len(self.plan['sets'])}")
            item = self.record["sets"][product["tag"]]
            self.go("adsets", item)
            browser.expect(self.page.get_by_placeholder("ป้อนชื่อชุดโฆษณาของคุณที่นี่...", exact=True)).to_have_value(self.labels["sets"][product["tag"]])
            self.page.get_by_role("radio", name="เว็บไซต์", exact=True).wait_for(state="attached",timeout=40000)
            browser.expect(self.page.get_by_role("radio", name="เว็บไซต์", exact=True)).to_be_checked()
            self.reveal("คอนเวอร์ชั่น",1000)
            budget = self.page.get_by_role("textbox", name=BUDGET, exact=True)
            budget.wait_for(timeout=40000)
            if money(budget.input_value()) != money(product["budget"]):
                raise ValueError("งบหลังบันทึกไม่ตรงกับแผน")
            date=self.page.get_by_role("textbox",name="เลือกวันที่และเวลา ตัวเลือกวันที่",exact=True)
            date.wait_for(timeout=40000)
            browser.expect(self.page.locator("body")).to_contain_text("GMT+7",timeout=20000)
            body = self.page.locator("body").inner_text()
            if "คุณกำลังใช้การแชร์งบประมาณ" in body or "GMT+7" not in body or "THB" not in body:
                raise ValueError("กลยุทธ์งบ สกุลเงิน หรือเขตเวลาไม่ตรงกับแผน")
            day = calendar_date(date.input_value())
            hour = int(self.page.get_by_role("spinbutton", name="ชั่วโมง", exact=True).get_attribute("aria-valuenow"))
            minute = int(self.page.get_by_role("spinbutton", name="นาที", exact=True).get_attribute("aria-valuenow"))
            start = datetime(day.year,day.month,day.day,hour,minute,tzinfo=BKK)
            if self.plan["start_mode"] == "scheduled":
                if start != datetime.fromisoformat(self.plan["start_at"]).astimezone(BKK):
                    raise ValueError("เวลาเริ่มในแบบร่างไม่ตรงกับเวลาที่เลือก")
            elif day != now().date() or start > now():
                raise ValueError("แบบร่างยังไม่ใช่เวลาเริ่มทันทีของวันนี้")
            for ad in product["ads"]:
                self.go("ads", item, item["ads"][ad["name"]]["id"])
                browser.expect(self.page.get_by_placeholder("ป้อนชื่อโฆษณาของคุณที่นี่...", exact=True)).to_have_value(self.labels["ads"][ad["name"]])
                picker = self.page.get_by_role("combobox", name="เลือกเพจ " + self.plan["page"], exact=True)
                picker.wait_for(timeout=40000)
                self.reveal("การตั้งค่าโฆษณา",500)
                browser.expect(self.page.get_by_role("radio", name="ภาพสไลด์" if ad["kind"]=="carousel" else "รูปภาพหรือวิดีโอเดียว", exact=True)).to_be_checked()
                self.reveal("ปลายทาง",350)
                link = self.page.get_by_role("textbox", name="ดู URL เพิ่มเติม" if ad["kind"]=="carousel" else "URL เว็บไซต์", exact=True)
                browser.expect(link).to_have_value(ad["link"])
                self.reveal("ชิ้นงานโฆษณา",500)
                if ad["kind"] == "carousel":
                    container = self.page.locator('[data-surface="/am/editor_drawer/editor:ad/ad_creative_section/carousel_cards_field"]')
                    cards = container.get_by_role("list").locator(':scope > div > [role="listitem"]')
                    browser.expect(cards).to_have_count(4)
                    for index in range(4):
                        card = cards.nth(index)
                        header = card.locator(':scope > [role="button"]')
                        if header.get_attribute("aria-expanded") != "true":
                            header.click(no_wait_after=True)
                            browser.expect(header).to_have_attribute("aria-expanded","true")
                        region = card.get_by_role("region")
                        browser.expect(region.get_by_role("textbox",name="ข้อความพาดหัว",exact=True)).to_have_value(ad["headline"])
                        browser.expect(region.get_by_role("textbox",name="",exact=True)).to_have_value(ad["link"])
                    caption = self.page.get_by_role("textbox",name="",exact=True).last
                else:
                    self.page.get_by_role("button",name=re.compile("^สื่อที่อัพโหลด เลือกแล้ว 1 รายการ")).wait_for()
                    fields=self.square_fields()
                    caption = fields.first
                    browser.expect(fields.nth(1)).to_have_value(ad["headline"])
                browser.expect(caption).to_have_value(ad["caption"])
                self.saved()
                errors = re.findall(r"[^\n]*\(#\d+\)[^\n]*", self.page.locator("body").inner_text())
                if errors:
                    raise ValueError(errors[0][:260])
                evidence.append(dict(id=item["ads"][ad["name"]]["id"], name=ad["name"], page=self.plan["page"],
                                     budget=product["budget"], link=ad["link"], files=ad["files"]))
        update(self.d, audited=len(self.plan["sets"]), message="ตรวจจำนวนชุด โฆษณา และวัตถุประสงค์ของแคมเปญ")
        self.go("campaigns")
        self.page.get_by_role("link",name=str(len(self.plan["sets"]))+" ชุดโฆษณา",exact=True).wait_for()
        self.page.get_by_role("link",name=str(len(evidence))+" โฆษณา",exact=True).wait_for()
        self.page.get_by_text("จำนวนผู้เข้าชม",exact=True).first.wait_for(timeout=40000)
        write(self.d/"ads-review.json",dict(time=now().isoformat(),fingerprint=fingerprint(self.plan),
            campaign=self.record["campaign"],initial=self.plan["initial"],ads=evidence))
        self.record["reviewed"] = fingerprint(self.plan)
        self.record.pop("error",None)
        self.record.pop("capture_error",None)
        self.save()

    def commit(self):
        if (self.d/"published.json").exists() or (self.d/"publishing.lock").exists():
            raise ValueError("มีคำขอเผยแพร่แล้ว ต้องตรวจผลจาก Ads Manager ก่อนทำซ้ำ")
        validate_record(self.record, self.plan)
        if self.record.get("reviewed") != fingerprint(self.plan):
            raise ValueError("ยังตรวจแบบร่างก่อนเผยแพร่ไม่ครบ")
        if read(self.d/"job.json").get("review_required"):
            import post_review
            post_review.require_approval(self.d)
            if fingerprint(read(self.d/"campaign.json")) != self.record["reviewed"]:
                raise ValueError("แผนเปลี่ยนระหว่างตรวจแบบร่าง กรุณาตรวจโพสต์อีกครั้ง")
        if self.plan.get("start_mode") == "scheduled" and datetime.fromisoformat(self.plan["start_at"]) <= now():
            raise ValueError("พ้นเวลาเริ่มยิงแอด ต้องเลือกเวลาใหม่ก่อนเผยแพร่")
        location=urlsplit(self.page.url)
        q=parse_qs(location.query)
        if (location.scheme != "https" or location.hostname != "adsmanager.facebook.com"
                or not location.path.startswith("/adsmanager/manage/campaigns/edit/")
                or q.get("act") != [self.plan["account"]]
                or q.get("selected_campaign_ids") != [self.record["campaign"]]):
            raise ValueError("หน้าเผยแพร่ไม่ตรงกับแคมเปญของงานนี้")
        button=self.button("เผยแพร่")
        browser.expect(button).to_be_enabled()
        current=read(self.d/"job.json")
        cpc.before_publish(current,now())
        if current.get("series"):
            import routine
            routine.policy(current)
        update(self.d, phase="submit", message="กำลังส่งแคมเปญและรอคำยืนยันจาก Meta")
        with (self.d/"publishing.lock").open("x",encoding="utf8") as handle:
            handle.write(now().isoformat())
        button.click()
        # Never manufacture a receipt from a click, timeout, or an old local journal.
        receipt=self.page.get_by_text(re.compile(r"^(?:เผยแพร่สำเร็จ|เผยแพร่แล้ว|การเปลี่ยนแปลงของคุณได้รับการเผยแพร่แล้ว)"))
        receipt.first.wait_for(timeout=60000)
        write(self.d/"published.json",dict(campaign=self.plan["name"],id=self.record["campaign"],
            account=self.plan["account"],driver="meta-ui",time=now().isoformat(),receipt=receipt.first.inner_text()))

    def diagnostic(self, error):
        self.record["error"] = str(error)[:600]
        self.record["url"] = self.page.url
        try:
            if self.page.is_closed():
                self.record["capture_error"] = "หน้าต่าง Ads Manager ถูกปิด"
            else:
                self.d.joinpath("ads-screen.txt").write_text(self.page.locator("body").aria_snapshot(), encoding="utf8")
                self.page.screenshot(path=str(self.d / "ads-screen.png"))
        except browser.PlaywrightError as capture_error:
            self.record["capture_error"] = str(capture_error)[:200]
        finally:
            self.save()


def validate_record(record, plan):
    if record.get("fingerprint") != fingerprint(plan) or record.get("account") != plan["account"]:
        raise ValueError("แบบร่างไม่ตรงกับแผนที่อนุมัติ")
    if record.get("creating") or record.get("pending_duplicate"):
        raise ValueError("ยังยืนยันผลการสร้างแบบร่างไม่ครบ")
    if set(record.get("sets", {})) != {p["tag"] for p in plan["sets"]}:
        raise ValueError("จำนวนชุดในแบบร่างไม่ตรงกับแผน")
    identifiers = [record.get("campaign")]
    for product in plan["sets"]:
        item = record["sets"][product["tag"]]
        if not item.get("prepared") or item.get("new_ads"):
            raise ValueError("ยังเตรียมแบบร่างไม่ครบ")
        expected = {a["name"] for a in product["ads"]}
        if set(item["ads"]) != expected or not all(a.get("prepared") for a in item["ads"].values()):
            raise ValueError("จำนวนโฆษณาในแบบร่างไม่ตรงกับแผน")
        identifiers.extend([item["id"], *(a["id"] for a in item["ads"].values())])
    if len(set(identifiers)) != len(identifiers) or any(
            not isinstance(x, str) or not re.fullmatch(r"[0-9]+", x) for x in identifiers):
        raise ValueError("รหัสแบบร่างซ้ำหรือไม่ถูกต้อง")


def publish(folder, plan, *, prepare_only=False):
    """Resume one owned draft; commit once only after the complete UI review."""
    if (folder/"published.json").exists() or (folder/"publishing.lock").exists():
        raise ValueError("มีคำขอเผยแพร่แล้ว ต้องตรวจผลจาก Ads Manager ก่อนทำซ้ำ")
    if len(ad_naming.hierarchy(plan,read(folder/"job.json")))!=1:
        raise ValueError("ตัวขับ Meta ปัจจุบันรองรับหนึ่งแคมเปญต่อรอบ ต้องเพิ่มตัวขับตามสูตรก่อนเผยแพร่หลายแคมเปญ")
    with exclusive(), browser.sync_playwright() as pw:
        browser.managed("ads")
        client=pw.chromium.connect_over_cdp(browser.remote("ads"))
        context=client.contexts[0]
        record=read(folder/"ads-draft.json") if (folder/"ads-draft.json").exists() else {}
        page=next((p for p in context.pages
            if urlsplit(p.url).hostname=="adsmanager.facebook.com"
            and browser.target_id(context,p)==record.get("target")
            and parse_qs(urlsplit(p.url).query).get("act")==[plan["account"]]
            and parse_qs(urlsplit(p.url).query).get("selected_campaign_ids")==[record.get("campaign")]),None)
        if page is None:
            page=context.new_page()
        page.set_default_timeout(20000)
        editor=Editor(page,folder,plan)
        editor.record["target"]=browser.target_id(context,page)
        editor.save()
        try:
            if editor.record.get("campaign"):
                editor.campaign_budget()
            editor.prepare()
            editor.campaign_budget()
            editor.review()
            if prepare_only:
                return editor.record
            editor.commit()
        except cpc.WaitForOpen:
            editor.page.close()
            raise
        except Exception as error:
            page=editor.page
            editor.diagnostic(error)
            body=""
            if not page.is_closed():
                browser.foreground(page)
                marker=browser.PROFILES/browser.SERVICES["ads"][0]/"studio-setup-ads.json"
                write(marker,dict(target=browser.target_id(context,page),endpoint=browser.remote("ads"),keep_open=True))
                body=page.locator("body").inner_text()
            errors=re.findall(r"[^\n]*\(#\d+\)[^\n]*",body)
            detail=errors[0][:220] if errors else (str(error)[:180] if isinstance(error,ValueError) else type(error).__name__)
            raise ValueError("Ads Manager ยังทำงานไม่สำเร็จ • "+detail) from error
        finally:
            page=editor.page
            if (folder/"published.json").exists() and not page.is_closed():
                page.close()


def open_repair(folder):
    record=read(folder/"ads-draft.json")
    plan=read(folder/"campaign.json")
    if record.get("account") != plan["account"] or not record.get("campaign"):
        raise ValueError("ยังไม่มีแบบร่าง Ads Manager ของงานนี้")
    with exclusive(), browser.sync_playwright() as pw:
        browser.managed("ads")
        client=pw.chromium.connect_over_cdp(browser.remote("ads"))
        context=client.contexts[0]
        page=next((p for p in context.pages if browser.target_id(context,p)==record.get("target")),None)
        if page is None:
            page=context.new_page()
        browser.foreground(page)
        parsed=urlsplit(page.url)
        authenticating=(parsed.hostname in ("facebook.com","www.facebook.com","business.facebook.com")
                        and any(part in parsed.path for part in ("/login","/checkpoint","/two_step_verification")))
        if not authenticating and (parsed.hostname != "adsmanager.facebook.com"
                or parse_qs(parsed.query).get("act") != [plan["account"]]
                or parse_qs(parsed.query).get("selected_campaign_ids") != [record["campaign"]]):
            page.goto(editor_url(plan["account"],record["campaign"],level="campaigns"),wait_until="domcontentloaded")
        browser.foreground(page)
        record["target"]=browser.target_id(context,page)
        write(folder/"ads-draft.json",record)
        marker=browser.PROFILES/browser.SERVICES["ads"][0]/"studio-setup-ads.json"
        write(marker,dict(target=browser.target_id(context,page),endpoint=browser.remote("ads"),keep_open=True))
