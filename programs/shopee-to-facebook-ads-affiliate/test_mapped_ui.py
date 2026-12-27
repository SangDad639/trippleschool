"""Exercise the page driver with intercepted HTML fixtures only."""

import unittest
from contextlib import nullcontext
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import browser
import core
import meta_media


class LocalPages(unittest.TestCase):
    def test_meta_broken_preview_still_returns_the_generated_image_url(self):
        with browser.session() as page:
            page.route("https://**/*", lambda r:r.abort())
            page.set_content("""
                <nav><img alt="gallery/sidebar.webp" src="https://example.test/sidebar"></nav>
                <div aria-label="Your message"><img alt="gallery/reference.webp" src="https://example.test/reference"></div>
                <button aria-label="Open gallery/draft.webp"><img alt="gallery/draft.webp" src="https://example.test/draft"></button>
                <div aria-label="Meta AI response">
                  <button aria-label="View media"><img alt="gallery/image_final.webp" src="https://example.test/result"></button>
                  <img src="https://example.test/logo">
                </div>""")
            self.assertEqual(page.locator('img[alt="gallery/image_final.webp"]').evaluate("i=>i.naturalWidth"), 0)
            self.assertEqual(page.evaluate(meta_media.RESULT_IMAGES_JS), ["https://example.test/result"])

    def test_manual_shopee_verification(self):
        with browser.session() as page, TemporaryDirectory() as tmp:
            folder = Path(tmp)
            visits = []
            form = """<textarea></textarea><label for="customLink_sub_id1">Sub_id 1</label>
                <input id="customLink_sub_id1" placeholder="ตัวอย่าง: SportShoes">
                <button onclick="document.querySelector('div').textContent='https://s.shopee.co.th/result'">เอา ลิงก์</button>
                <div></div>"""

            def route(req):
                req.fulfill(content_type="text/html; charset=utf-8", body=form if req.request.url == browser.LINK_FORM else "hold")

            # Intercept both navigations. A real 302 can send its second request
            # outside Playwright's route handler and contact the live site.
            navigate = page.goto
            def visit(url, **kwargs):
                visits.append(url)
                if len(visits) == 1:
                    self.assertEqual(url, browser.LINK_FORM)
                    url = "https://shopee.co.th/verify/captcha"
                return navigate(url, **kwargs)

            def operator(_):
                self.assertEqual(core.pending_verification(folder)["source"], "links")
                self.assertEqual(page.url, "https://shopee.co.th/verify/captcha")
                page.goto(browser.LINK_FORM)

            page.route("**/*", route)
            with patch.object(page, "goto", side_effect=visit), patch.object(page, "wait_for_timeout", side_effect=operator):
                link = browser.custom_link(page, dict(key="12-34", tag="abc123"), folder)
            self.assertEqual(link, "https://s.shopee.co.th/result")
            self.assertEqual(page.locator("input").input_value(), "abc123")
            self.assertIsNone(core.pending_verification(folder))
            page.goto("https://shopee.co.th/verify/traffic")
            with self.assertRaisesRegex(ValueError, "จำกัด"):
                browser.wait_for_shopee(page, folder)
            self.assertIsNone(core.pending_verification(folder))

    def test_forms(self):
        cfg = core.read(core.ROOT / "account.example.json")["ads"]
        cfg["account_daily_limit"] = 160
        page_html = f"""<main><span>REPLACE_AD_ACCOUNT</span><b id=report-date>{core.now().date()}</b>
        <b id=all-rows-loaded>ok</b><button id=create-campaign>create</button>
        <input id=campaign-name><b id=currency>THB</b><button id=new-set>add</button>
        <input id=set-name><input id=daily-budget><input id=ad-name><input id=upload type=file multiple>
        <button id=choose-start-date>schedule</button><input id=start-date type=date onchange="document.querySelector('#review-start-date').textContent=this.value">
        <input id=start-time type=time onchange="document.querySelector('#review-start-time').textContent=this.value">
        <button id=start-now onclick="document.querySelector('#review-timing').textContent='เริ่มทันที'">now</button>
        <b id=review-page>Test</b><b id=review-objective>Traffic</b><b id=review-start-date></b><b id=review-start-time></b><b id=review-timing></b>
        <textarea id=caption></textarea><input id=link>
        <button id=new-square>single</button><button id=new-video>movie</button><button id=new-carousel>four</button>
        <button id=add-ad onclick="document.querySelector('#counter').textContent+=document.querySelector('#upload').files.length">add</button>
        <b id=counter></b><b id=total>80</b><b id=review-name>Demo</b><b id=published-name></b>
        <button id=publish onclick="document.querySelector('#published-name').textContent='Demo'">done</button>
        <div class=adset><span class=name>abc</span><span class=currency>THB</span><span class=budget>80</span>
        <span class=status>เปิด</span><span class=spent>2</span><button class=toggle onclick="const el=document.querySelector('.status');el.textContent=el.textContent==='เปิด'?'ปิด':'เปิด'">toggle</button>
        <button class=edit>edit</button></div><button id=save-budget onclick="document.querySelector('.budget').textContent=document.querySelector('#daily-budget').value">save</button>
        </main>"""
        with browser.session() as page, TemporaryDirectory() as tmp:

            def route(req):
                if req.request.url == cfg["url"]:
                    req.fulfill(content_type="text/html; charset=utf-8", body=page_html)
                elif (
                    req.request.url
                    == "https://affiliate.shopee.co.th/offer/custom_link"
                ):
                    req.fulfill(
                        content_type="text/html; charset=utf-8",
                        body="""<textarea></textarea><input placeholder="Sub ID 1">
                        <button onclick="document.querySelector('div').textContent='https://s.shopee.co.th/demo'">Get link</button><div></div>""",
                    )
                else:
                    req.abort()

            page.route("**/*", route)
            row = dict(key="123-789", tag="abc")
            self.assertEqual(
                browser.custom_link(page, row), "https://s.shopee.co.th/demo"
            )
            self.assertEqual(page.locator("input").input_value(), "abc")
            plan = core.campaign(Path(tmp), [dict(caption="sample")], core.IMAGE_FORMATS)
            plan["name"] = "Demo"
            for ad in plan["sets"][0]["ads"]:
                for name in ad["files"]:
                    f = Path(tmp) / name
                    f.parent.mkdir(exist_ok=True)
                    f.write_bytes(b"test")
            with patch.object(browser, "session", lambda service: nullcontext(page)):
                browser.publish(Path(tmp), plan, cfg)
                self.assertEqual(page.locator("#counter").inner_text(), "14")
                with self.assertRaises(ValueError):
                    browser.change(
                        page, cfg, "abc", dict(action="scale", budget=80, target=161)
                    )
                self.assertEqual(page.locator(".budget").inner_text(), "80")
                browser.change(
                    page, cfg, "abc", dict(action="scale", budget=80, target=100)
                )
                browser.change(page, cfg, "abc", dict(action="pause", budget=100))
                self.assertEqual(page.locator(".status").inner_text(), "ปิด")
                browser.change(page, cfg, "abc", dict(action="reset", budget=100, target=80, resume=True))
                self.assertEqual(page.locator(".budget").inner_text(), "80")
                self.assertEqual(page.locator(".status").inner_text(), "เปิด")
                with self.assertRaises(FileExistsError):
                    browser.publish(Path(tmp), plan, cfg)
                for mode, at in (("scheduled", "2099-05-04T15:43:00+07:00"), ("immediate", None)):
                    with self.subTest(mode=mode):
                        folder = Path(tmp) / mode
                        folder.mkdir()
                        for ad in plan["sets"][0]["ads"]:
                            for name in ad["files"]:
                                (folder / name).parent.mkdir(exist_ok=True)
                                (folder / name).write_bytes(b"test")
                        timed = dict(plan, start_mode=mode, start_at=at, account=cfg["account"], page="Test", objective="Traffic")
                        browser.publish(folder, timed, cfg)
                        self.assertTrue((folder / "published.json").exists())
                        self.assertEqual(page.locator("#start-time").input_value(), "15:43" if at else "")
                        self.assertEqual(page.locator("#review-timing").inner_text(), "" if at else "เริ่มทันที")


if __name__ == "__main__":
    unittest.main()
