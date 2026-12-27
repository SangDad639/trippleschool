"""Exercise the real wizard JavaScript with in-memory channels and no live APIs."""
import unittest
from pathlib import Path
from urllib.parse import urlsplit

import browser


ROOT = Path(__file__).resolve().parent
FIRST, SECOND = "a" * 12, "b" * 12


class ChannelNavigation(unittest.TestCase):
    def setUp(self):
        self.page = self.enterContext(browser.session())
        self.page.set_default_timeout(4000)
        self.errors = []
        self.page.on("pageerror", lambda err: self.errors.append(str(err)))
        self.items = [
            dict(id=key, state="draft", step=1, channel=True, modified=1,
                 name=f"ร้านเดียวกัน {n}", pageId="10", pageName="ร้านเดียวกัน")
            for n, key in enumerate([FIRST, SECOND], start=1)
        ]
        self.drafts = {
            row["id"]: dict(modified=1, state=dict(
                n=1, projectId=row["id"], mode="codex", page="10", account=str(n)))
            for n, row in enumerate(self.items, start=1)
        }
        self.page.route("**/*", self.serve)
        self.page.goto("https://studio.test/")

    def serve(self, route):
        req = route.request
        if not req.url.startswith("https://studio.test/"):
            self.errors.append("unexpected external request")
            return route.abort()
        path = urlsplit(req.url).path.strip("/") or "index.html"
        if path in {"index.html", "style.css", "app.js", "hero.svg"}:
            return route.fulfill(path=ROOT / path)
        if path == "jobs":
            return route.fulfill(json=dict(items=self.items, daily={}, discovery={},
                                           styles=[dict(id="style")], recipes=[]))
        if path == "connections":
            return route.fulfill(json=dict(
                shopee=dict(connected=True), meta=dict(connected=True),
                ads=dict(connected=True, accounts=["1", "2"],
                         pages=[dict(id="10", name="ร้านเดียวกัน")])))
        if path.startswith("draft/"):
            return route.fulfill(json=self.drafts[path.split("/")[1]])
        if path == "action":
            payload = req.post_data_json
            key = payload["id"]
            if payload["op"] == "channelResults" and key in self.drafts:
                return route.fulfill(json={"campaigns": []})
            if payload["op"] == "saveDraft" and key in self.drafts:
                state = payload["state"]
                if (key != state["projectId"] or state["n"] == 8 or
                        state["account"] != self.drafts[key]["state"]["account"]):
                    self.errors.append("wrong project, tab or account saved")
                self.drafts[key] = payload
                return route.fulfill(json={})
            self.errors.append(payload["op"])
        return route.abort()

    def click(self, action):
        self.page.locator(f'[data-do="{action}"]').first.click()
        self.page.wait_for_function("!loading && !resultLoading")

    def check_channel(self, key, number):
        self.page.locator(f'[data-channel="{key}"]').wait_for()
        self.assertEqual(self.page.locator("#projectName").input_value(), f"ร้านเดียวกัน {number}")
        self.assertEqual(self.page.locator("[data-field=account]").input_value(), str(number))

    def test_results_and_home_keep_the_selected_channel(self):
        self.click("open:" + FIRST)
        self.check_channel(FIRST, 1)
        self.click("go:8")
        self.page.locator("#resultChannel").select_option(SECOND)
        self.page.wait_for_function("!resultLoading")
        self.page.reload()
        self.assertEqual(self.page.locator("#resultChannel").input_value(), SECOND)
        self.click("go:1")
        self.check_channel(SECOND, 2)
        self.click("go:0")
        self.page.reload()
        self.click("go:1")
        self.check_channel(SECOND, 2)
        self.click("go:0")
        self.click("addChannel")
        self.assertEqual(self.page.locator("#projectName").input_value(), "")
        self.click("go:0")
        self.click("open:" + FIRST)
        self.check_channel(FIRST, 1)
        self.page.evaluate("flushDraft()")
        self.assertEqual(self.errors, [])

    def test_ad_status_is_independent_of_the_first_cpc_check(self):
        self.page.locator(".channels-head").wait_for()
        render = "(c) => cpcSetRow(c, {tag:'fan', name:'พัดลม'}, 0)"
        unknown = self.page.evaluate(render, {})
        self.assertIn("ยังไม่มีข้อมูลสถานะชุดจาก Meta", unknown)
        self.assertNotIn("รอตรวจ", unknown)
        manual = self.page.evaluate(render, {
            "rows": {"fan": {"state": "off"}},
            "manual": {"fan": {"active": False, "time": "2026-12-17T01:09:00Z"}},
        })
        self.assertIn("ปิดด้วยตนเอง", manual)
        self.assertIn("08:09", manual)
        self.assertIn("เปิดชุด", manual)
        by_rule = self.page.evaluate(render, {
            "stopped": {"fan": {"time": "2026-12-17T03:00:00Z", "spend": "7.13",
                                "clicks": 7, "result": "CPC เกินเกณฑ์"}},
        })
        self.assertIn("ปิดตามกฎ", by_rule)
        self.assertIn("CPC ฿1.02", by_rule)
        self.assertEqual(self.errors, [])
