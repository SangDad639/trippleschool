"""Exercise support UI using a temporary account and mocked email delivery only."""
import sys
import threading
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import browser, start
import test_support

fixture=test_support.SupportReports()
fixture.setUp()
try:
    with patch.object(start,"listing",return_value=[]), \
            patch.object(start.support,"request",return_value=dict(id=901)) as delivery, \
            start.ThreadingHTTPServer(("127.0.0.1",0),start.Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with browser.session() as p:
                errors=[]
                p.on("pageerror",lambda e:errors.append(str(e)))
                p.route("https://**/*",lambda r:r.abort())
                p.route("**/connections",lambda r:r.fulfill(json={}))
                p.set_viewport_size(dict(width=1366,height=768))
                p.goto(f"http://127.0.0.1:{server.server_port}/")
                p.get_by_role("button",name="แจ้งปัญหา / เสนอความคิดเห็น",exact=True).click()
                p.get_by_text("ใช้ช่องทางทีมงานเดียวกับ MV Studio",exact=True).wait_for()
                p.get_by_label("หัวข้อ",exact=True).fill("ตัวอย่างรายงาน")
                p.get_by_label("รายละเอียด",exact=True).fill("กดสร้างภาพแล้วค้าง")
                p.locator(".support-send").wait_for()
                upload=fixture.root/"screen.png"
                from PIL import Image
                Image.new("RGB",(60,40),"green").save(upload)
                p.locator("#supportFiles").set_input_files(str(upload))
                p.locator(".support-attachments img").wait_for()
                assert p.locator(".support-attachments img").evaluate("i=>i.naturalWidth")>0
                p.screenshot(path="check/support-desktop.png")
                p.set_viewport_size(dict(width=390,height=844))
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                assert p.locator(".support-panel").evaluate("e=>e.getBoundingClientRect().right<=innerWidth")
                p.screenshot(path="check/support-mobile.png")
                p.get_by_role("button",name="ส่งให้ทีมงาน",exact=True).click()
                p.get_by_text("ส่งให้ทีมงานแล้ว ✓ เลขรายงาน #901",exact=True).wait_for()
                assert delivery.call_count==1
                payload=delivery.call_args.args[1]
                assert payload["title"]=="[Shopee to Facebook Ads Affiliate] ตัวอย่างรายงาน"
                assert len(payload["images"])==1
                assert payload["log"]==""
                p.reload()
                p.get_by_role("button",name="แจ้งปัญหา / เสนอความคิดเห็น",exact=True).click()
                p.locator(".support-history summary").click()
                p.get_by_text("ส่งแล้ว · #901",exact=False).wait_for()
                p.get_by_role("button",name="ปิดแจ้งปัญหา",exact=True).click()
                assert not p.locator(".support-panel").is_visible()
                assert not errors,errors
                print("Verified support panel at 1366x768 and mobile, attachments, app identity, saved receipt and mocked email delivery. No real email sent.")
        finally:
            server.shutdown()
finally:
    fixture.doCleanups()
