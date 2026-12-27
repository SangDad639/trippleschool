"""Read only the approved Ads Manager rows, toggle their own switches and verify."""
from contextlib import ExitStack
from decimal import Decimal
import re
from urllib.parse import urlencode, parse_qs, urlsplit

import ad_naming
import browser
import cpc
import facebook_ads
from core import now


def parse_metrics(lines):
    spend, clicks = lines[-2:]
    if not re.fullmatch(r"฿(?:\d+|\d{1,3}(?:,\d{3})+)\.\d{2}",spend):
        raise ValueError("อ่านยอดใช้จ่ายไม่ได้")
    if clicks == "—":
        clicks = "0"
    if not re.fullmatch(r"\d+|\d{1,3}(?:,\d{3})+",clicks):
        raise ValueError("อ่านคลิกลิงก์ไม่ได้")
    return Decimal(spend[1:].replace(",","")), int(clicks.replace(",",""))


class Table(ExitStack):
    def __init__(self, plan, record, job, instant, period=None):
        super().__init__()
        self.labels = ad_naming.names(plan,job)
        self.tags = list(self.labels["sets"])
        self.record = record
        self.rules = job["rules"]
        self.instant = instant
        self.period = period or (instant.date(), instant.date())
        self.level = None

    def __enter__(self):
        try:
            self.enter_context(facebook_ads.exclusive())
            pw = self.enter_context(browser.sync_playwright())
            client = pw.chromium.connect_over_cdp(browser.managed("ads"),timeout=15000)
            self.page = client.contexts[0].new_page()
            self.callback(self.page.close)
            self.page.set_viewport_size(dict(width=1700,height=1300))
            self.page.set_default_timeout(8000)
            return self
        except Exception:
            self.close()
            raise

    def load(self, level):
        field = "campaign_group_id" if level=="campaigns" else "adset_id"
        query = dict(act=self.record["account"],selected_campaign_ids=self.record["campaign"],
                     date="_".join(day.isoformat() for day in self.period),
                     columns=("name,ad_id,delivery,adset_id,campaign_group_id" if level == "ads"
                              else f"name,{field},spend,inline_link_clicks"))
        path = "/adsmanager/manage/"+level
        if self.level != level:
            self.page.goto("https://adsmanager.facebook.com"+path+"?"+urlencode(query,safe=","),
                           wait_until="domcontentloaded",timeout=45000)
            self.page.get_by_role("switch").first.wait_for(timeout=25000)
            self.page.wait_for_timeout(1800)
            self.level = level
        url = urlsplit(self.page.url)
        params = parse_qs(url.query)
        if (url.scheme!="https" or url.hostname!="adsmanager.facebook.com" or url.path.rstrip("/")!=path
                or any(params.get(k)!=[v] for k,v in query.items())):
            raise ValueError("บัญชี แคมเปญ วันที่ หรือคอลัมน์ไม่ตรง")

    def row_locator(self, tag=None):
        self.load("campaigns" if tag is None else "adsets")
        name = self.labels["campaign"] if tag is None else self.labels["sets"][tag]
        ident = self.record["campaign"] if tag is None else self.record["sets"][tag]["id"]
        anchor = self.page.get_by_role("link",name=name,exact=True)
        row = anchor.locator("xpath=ancestor::*[.//*[@role='switch'] and .//*[normalize-space(text())='"+ident+"']][1]")
        if anchor.count()!=1 or row.count()!=1 or row.get_by_role("switch").count()!=1:
            raise ValueError("ไม่พบแถวชื่อและรหัสที่ตรงกันเพียงแถวเดียว")
        return row

    def row(self, tag=None):
        row = self.row_locator(tag)
        switch = row.get_by_role("switch")
        value = switch.get_attribute("aria-checked")
        if value not in ("true","false") or switch.is_checked() != (value=="true"):
            raise ValueError("สถานะสวิตช์ไม่ชัดเจน")
        return switch, value=="true", row.inner_text().splitlines()

    def delivery(self):
        """Read all the reviewed ad identities. A switch alone can belong to a draft."""
        self.load("ads")
        result = {}
        for item in self.record["sets"].values():
            for name, ad in item["ads"].items():
                ident = ad["id"]
                anchor = self.page.get_by_text(ident,exact=True)
                row = anchor.locator("xpath=ancestor::*[.//*[@role='switch']][1]")
                if row.count()!=1 or row.get_by_role("switch").count()!=1:
                    raise ValueError("ยังไม่พบแถวโฆษณาที่ตรงเพียงแถวเดียว")
                switch = row.get_by_role("switch")
                lines = row.inner_text().splitlines()
                if (len(lines)!=5 or lines[:2]!=[self.labels["ads"][name],ident]
                        or lines[3:]!=[item["id"],self.record["campaign"]]
                        or switch.get_attribute("aria-checked")!="true" or not switch.is_checked()):
                    raise ValueError("ชื่อหรือสถานะโฆษณาไม่ตรงกับงาน")
                result[ident] = lines[2]
        self.load("ads")  # Recheck account, campaign, date and columns after the last read.
        return result

    def campaign_on(self):
        return self.row()[1]

    def metrics(self, tag, *, include_inactive=False):
        _, active, lines = self.row(tag)
        if not active and not include_inactive:
            return False
        body = self.page.locator("body").inner_text().splitlines()
        # Meta can abbreviate the first date in a range. Its URL is checked by load().
        last = self.period[-1]
        end_label = f"{last.day} {ad_naming.MONTHS[last.month-1]} {last.year}"
        date_visible = end_label in body if self.period[0]==last else any(end_label in line for line in body)
        if (not date_visible or "จำนวนเงินที่ใช้จ่ายไป" not in body
                or "การคลิกลิงก์แบบอินไลน์ในโฆษณา" not in body
                or len(lines)<4 or lines[-3]!=self.record["sets"][tag]["id"]):
            raise ValueError("รอข้อมูลคลิกลิงก์และยอดใช้ของวันนี้")
        return parse_metrics(lines)

    def remove_set(self, tag, before_submit):
        """Select one verified row and require a confirmation scoped to an ad set."""
        row = self.row_locator(tag)
        box = row.get_by_role("checkbox")
        if box.count()!=1:
            raise ValueError("ไม่พบช่องเลือกของชุดโฆษณานี้")
        box.check()
        selected = self.page.locator('[role="checkbox"][aria-checked="true"],input[type="checkbox"]:checked')
        if selected.count()!=1 or not box.is_checked():
            raise ValueError("ต้องเลือกชุดโฆษณานี้เพียงชุดเดียว")
        button = self.page.get_by_role("button",name=re.compile(r"^(ลบ|Delete)$",re.I))
        if button.count()!=1 or not button.is_enabled():
            raise ValueError("ไม่พบคำสั่งลบชุดใน Ads Manager")
        button.click()
        dialog = self.page.get_by_role("dialog")
        dialog.wait_for()
        heading = dialog.get_by_role("heading")
        if dialog.count()!=1 or heading.count()!=1 or not re.search(
                r"ชุดโฆษณา|ad sets?",heading.inner_text(),re.I):
            raise ValueError("Meta ไม่ได้แสดงหน้าต่างยืนยันลบชุดโฆษณา")
        confirm = dialog.get_by_role("button",name=re.compile(r"^(ลบ|Delete)$",re.I))
        if confirm.count()!=1 or not confirm.is_enabled():
            raise ValueError("ไม่พบปุ่มยืนยันลบชุดโฆษณา")
        before_submit()
        confirm.click()
        receipt = self.page.get_by_text(re.compile(
            r"^(?:ลบชุดโฆษณาแล้ว|ลบชุดโฆษณาสำเร็จ|Ad sets? (?:was |were )?deleted)[.!]?$",re.I))
        receipt.first.wait_for(timeout=20000)
        return receipt.first.inner_text()

    def change(self, tag, target):
        switch, active, lines = self.row(tag)
        t = now()
        if t.date()!=self.instant.date() or cpc.within(self.rules,t)!=cpc.within(self.rules,self.instant):
            raise ValueError("ข้ามช่วงเวลาแล้ว รอตรวจใหม่")
        if target==active:
            raise ValueError("สถานะเปลี่ยนระหว่างตรวจ")
        if tag is not None:
            if target or not cpc.within(self.rules,t) or t < cpc.at(t,self.rules["start_time"]):
                raise ValueError("ไม่อยู่ในช่วงตรวจ")
            metrics = self.metrics(tag)
            if not metrics or cpc.reason(self.rules,*metrics) not in ("ไม่มีคลิกลิงก์","CPC เกินเกณฑ์"):
                raise ValueError("ข้อมูลเปลี่ยนระหว่างตรวจ")
        elif not self.rules["scheduled"] or target != cpc.within(self.rules,t):
            raise ValueError("ไม่ตรงกับเวลาแคมเปญ")
        self.set_switch(tag, switch, target)

    def set_switch(self, tag, switch, target):
        switch.click()
        browser.expect(switch).to_have_attribute("aria-checked",str(target).lower(),timeout=12000)
        self.page.wait_for_timeout(1800)
        self.level = None
        if self.row(tag)[1] != target:
            raise ValueError("ยังไม่ยืนยันผลจาก Meta")

    def campaign(self, target):
        self.change(None,target)

    def pause(self, tag):
        self.change(tag,False)
