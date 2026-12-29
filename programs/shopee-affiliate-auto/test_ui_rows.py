"""The Flow, results, queue and update screens in a real Chrome. Temporary data only: no server, no
Codex, no Meta AI, no account. Screenshots go to .test-data/screens for a person to look at."""
from datetime import datetime, timedelta, timezone
import json
import unittest

import capabilities
import style_gate
from test_capabilities import Counting
from test_template_flow import BUNDLED, NEW, OLD, central
from test_ui_phones import WAIT, BrowserCase, until

PAGES = [dict(id=str(5000 + n), name=f"เพจร้านที่ {n}") for n in range(1, 40)] + [dict(id="777", name="ครัวคุณแม่")]
CHANNELS = [dict(id="UC" + "a" * 22, name="ช่องรีวิว"), dict(id="UC" + "b" * 22, name="ช่องแม่บ้าน")]
TASK = "a" * 32
POST = "https://www.facebook.com/777/posts/12345"


class Styled(Counting):
    """The real connector with a clip-style catalog this test controls."""
    MODE = "simulation"

    def __init__(self, engine):
        super().__init__(engine)
        self.templates, self.synced, self.syncs = [BUNDLED, central(OLD)], True, 0

    def capabilities(self):
        return capabilities.simulation()

    def template_state(self):
        return dict(ids=[t["id"] for t in self.templates], templates=self.templates, synced=self.synced)

    def center_status(self):
        return dict(releaseId="r" + str(len(self.templates)), items=len(self.templates), usingFallback=not self.synced,
                    loggedIn=self.synced, lastError="", reason="", lastSuccessAt=1 if self.synced else 0)

    def catalog(self):
        base = super().catalog()
        cards = [dict(t, preview="", revision=1) for t in self.templates]
        return dict(base, templates=cards, center=self.center_status())


class RowCase(BrowserCase):
    provider = Styled

    def setUp(self):
        super().setUp()
        self.styles = self.engine.provider
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.addCleanup(lambda: self.assertEqual(self.errors, [], "no script error on the page"))
        with self.engine.lock:
            state = self.engine.get("state")
            state["accounts"] = [
                dict(id="sp1", service="sp", name="ร้านของฉัน", connected=True),
                dict(id="ai1", service="ai", name="Meta AI", connected=True),
                dict(id="fb1", service="fb", name="เฟซของฉัน", connected=True, pages=PAGES),
                dict(id="yt1", service="yt", name="ยูทูบของฉัน", connected=True, channels=CHANNELS,
                     channel=CHANNELS[0]),
            ]
            self.engine.commit(state)
        self.engine.action({"action": "add"})
        self.row_id = self.engine.snapshot()["rows"][0]["id"]
        self.set_row(name="ชุดครัว", sp="sp1", ai="ai1", designs=["authentic"], styles=["friend"],
                     productRules=dict(terms="แก้ว"),
                     dest=dict(fb=dict(on=True, account="fb1", page="777", link="comment"),
                               yt=dict(on=True, account="yt1", channel=CHANNELS[1]["id"], link="comment"),
                               ph=dict(on=False, account="")),
                     schedule=dict(times=["10:00"], lead=60, jitter=0))

    def set_row(self, **value):
        self.engine.action({"action": "row", "id": self.row_id, "value": value})

    def row(self):
        return self.engine.snapshot()["rows"][0]

    def add_task(self, **value):
        """A finished Flow clip, as the queue would have saved it."""
        config = {k: v for k, v in self.row().items() if k in ("id", "name", "sp", "ai", "dest", "schedule", "length")}
        task = dict(id=TASK, row=self.row_id, name="แก้วเก็บความเย็น", at="2026-12-25T10:00:00+07:00", auto=True,
                    test=False, stage="done", config=config, running=False, error="", video=True, legs=dict(
                        fb=dict(state="done", url=POST, receipt=dict(id="12345")),
                        yt=dict(state="done", url="", receipt=dict(id="x"))))
        task.update(value)
        with self.engine.lock:
            state = self.engine.get("state")
            state["tasks"] = [task]
            self.engine.commit(state)

    def cell(self, field, value):
        """A Flow cell is an icon; what it stands for is its tooltip and its name for a screen reader."""
        button = self.page.locator(f'td[data-field="{field}"] button[title*="{value}"]').first
        button.wait_for(timeout=WAIT)
        self.assertEqual(button.get_attribute("title"), button.get_attribute("aria-label"))

    def click(self, action):
        self.page.locator(f'[data-action="{action}"]').first.click(timeout=WAIT)

    def fits(self, name):
        """Nothing is wider than a phone's screen."""
        self.page.set_viewport_size(dict(width=375, height=800))
        self.page.wait_for_timeout(200)
        self.shot(name)
        wide = self.page.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth")
        self.assertLessEqual(wide, 1, name)
        inside = self.page.evaluate("(()=>{const d=document.querySelector('dialog[open]');"
                                    "return d?d.scrollWidth-d.clientWidth:0})()")
        self.assertLessEqual(inside, 1, name)


class StylePickerTests(RowCase):
    def test_choosing_to_take_new_styles_is_saved_with_what_was_seen(self):
        self.styles.templates.append(dict(central(NEW), video=None))
        self.set_row(designs=[OLD])
        self.open("flow")
        self.click("templates:" + self.row_id)
        self.assertEqual(self.page.locator("dialog .tile").count(), 1)
        self.assertEqual(self.page.locator("dialog .template-play").count(), 1)
        self.page.locator("#autoTemplates").check(timeout=WAIT)
        self.shot("styles-picker.png")
        self.page.locator('dialog [data-action="saveTemplates"], dialog footer .hot').first.click()
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        row = self.row()
        self.assertTrue(row["autoTemplates"])
        self.assertEqual(row["seenTemplates"], [OLD])
        self.assertEqual(row["designs"], [OLD])
        self.cell("templates", "ใช้แนวใหม่เอง")

    def test_styles_not_loaded_yet_stay_chosen_when_the_window_is_saved(self):
        self.set_row(designs=[OLD, NEW])
        self.styles.synced = False
        self.open("flow")
        self.cell("templates", "กำลังโหลดแนวคลิป")
        self.click("templates:" + self.row_id)
        self.assertEqual(self.page.locator("dialog .tile").count(), 1)
        self.assertEqual(self.page.locator("#autoTemplates").count(), 0)
        self.shot("styles-waiting.png")
        self.page.locator('dialog [data-action="saveTemplates"], dialog footer .hot').first.click()
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        self.assertEqual(sorted(self.row()["designs"]), sorted([OLD, NEW]))

    def test_auto_video_is_still_enabled_after_reopening_and_saving(self):
        self.set_row(designs=[OLD], seenTemplates=[OLD], autoTemplates=True)
        self.styles.templates = [central(OLD), central(NEW)]
        self.open("flow")
        self.click("templates:" + self.row_id)
        self.text("เลือกแล้ว 2 จาก 2 แบบ", "dialog")
        self.assertEqual(self.page.locator("dialog .template-play").count(), 2)
        self.assertEqual(self.page.locator('[data-action="syncCatalog"], .mode-banner, dialog .picker-waiting').count(), 0)
        self.assertNotIn("คลังกลาง", self.page.locator("dialog[open]").inner_text())
        self.click("savePicker:templates")
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        self.assertEqual(self.row()["designs"], [OLD, NEW])

    def test_unsynced_picker_never_offers_local_cards(self):
        self.styles.templates = [BUNDLED, dict(central(OLD), video=None)]
        self.styles.synced = False
        self.open("flow")
        self.click("templates:" + self.row_id)
        self.text("กำลังโหลดเทมเพลตวิดีโอ", "dialog")
        self.assertEqual(self.page.locator("dialog .tile").count(), 0)
        self.assertTrue(self.page.locator('dialog [data-action="savePicker:templates"]').is_disabled())
        self.assertEqual(self.row()["designs"], ["authentic"])

    def test_a_style_that_arrives_while_the_page_is_open_is_offered(self):
        self.open("flow")
        self.styles.templates = [BUNDLED, central(OLD), central(NEW)]
        self.click("templates:" + self.row_id)
        self.text(NEW, "dialog")
        self.fits("styles-picker-375.png")

    def test_duration_is_read_only_and_template_selection_replaces_an_old_length(self):
        self.styles.templates = [dict(central(OLD), video=dict(seconds=30), lengths=[30])]
        self.set_row(designs=[OLD], length=10)
        self.open("flow")
        self.cell("format", "30 วินาที")
        self.click("format:" + self.row_id)
        self.text("ล็อกไว้ที่ 30 วินาที", "dialog")
        self.shot("flow-template-time.png")
        self.assertEqual(self.page.locator('dialog [data-action^="length:"]').count(), 0)
        self.click("linkPlacement:fb:caption")
        self.click("saveFormat")
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        self.assertEqual(self.row()["dest"]["fb"]["link"], "caption")
        self.assertEqual(self.row()["length"], "auto")
        self.click("templates:" + self.row_id)
        self.text("เลือกเทมเพลต · วิดีโอ", "dialog")
        self.assertEqual(self.page.locator("dialog img").count(), 0)
        self.assertTrue(self.page.locator(".template-play").is_visible())

    def test_no_destination_does_not_preview_facebook(self):
        self.set_row(dest={})
        self.open("flow")
        self.click("format:" + self.row_id)
        self.text("เลือกปลายทางของชุดนี้ก่อน", "dialog")
        self.assertEqual(self.page.locator(".format-side").count(), 0)

    def test_all_styles_withdrawn_says_what_to_choose(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["rows"][0]["designs"] = [NEW]
            state["holds"][style_gate.hold_key(self.row_id)] = style_gate.HOLD
            self.engine.commit(state)
        self.open("flow")
        self.text("เลือกแนวคลิปใหม่")


class DestinationTests(RowCase):
    def test_a_page_is_found_by_typing_its_name(self):
        self.open("flow")
        self.click("dest:" + self.row_id)
        self.page.locator("[data-page-search]").fill("คุณแม่")
        options = self.page.locator("[data-dest-page] option")
        self.assertEqual(options.count(), 2, "the match and the empty choice")
        self.page.locator("[data-page-search]").fill("ร้านที่ 12")
        self.assertIn("เพจร้านที่ 12", self.page.locator("[data-dest-page]").inner_text())
        self.page.select_option("[data-dest-page]", "5012")
        self.shot("destinations.png")
        self.fits("destinations-375.png")
        self.page.locator("dialog footer .hot").first.click()
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        self.assertEqual(self.row()["dest"]["fb"]["page"], "5012")

    def test_an_account_with_two_channels_needs_one_chosen(self):
        self.open("flow")
        self.cell("dest", "ช่องแม่บ้าน")
        self.click("dest:" + self.row_id)
        self.page.select_option("[data-dest-channel]", "")
        self.page.locator("dialog footer .hot").first.click()
        self.text("เลือกบัญชีและช่องของ YouTube", "dialog")
        self.page.select_option("[data-dest-channel]", CHANNELS[0]["id"])
        self.page.locator("dialog footer .hot").first.click()
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        self.assertEqual(self.row()["dest"]["yt"]["channel"], CHANNELS[0]["id"])


class ResultTests(RowCase):
    def test_a_finished_clip_shows_its_real_post(self):
        self.add_task()
        self.open("flow")
        self.click("results:" + self.row_id)
        self.text("25 ธ.ค. 2569 · 10:00 น.", "dialog")
        self.shot("results.png")
        self.click("task:" + TASK)
        link = self.page.locator("dialog a", has_text="เปิดโพสต์จริง")
        link.wait_for(timeout=WAIT)
        self.assertEqual(link.get_attribute("href"), POST)
        self.text("บริการไม่ได้ให้ลิงก์กลับมา", "dialog")
        self.assertEqual(self.page.locator("dialog video").get_attribute("src"),
                         "/api/clip-file?kind=clip&task=" + TASK)
        self.assertIn(CHANNELS[1]["id"], self.page.locator("dialog a", has_text="เปิดช่อง YouTube").get_attribute("href"))
        self.shot("task.png")
        self.fits("task-375.png")
        self.page.locator("dialog .task-back").click()
        self.text("ผลลัพธ์ · ชุดครัว", "dialog")

    def test_a_link_to_anywhere_else_is_never_offered(self):
        self.add_task(legs=dict(fb=dict(state="done", url="https://evil.example/post", receipt=dict(id="1"))))
        self.open("flow")
        self.click("results:" + self.row_id)
        self.click("task:" + TASK)
        self.text("บริการไม่ได้ให้ลิงก์กลับมา", "dialog")
        self.assertEqual(self.page.locator('dialog a[href*="evil"]').count(), 0)

    def test_what_went_wrong_is_at_the_top(self):
        self.add_task(stage="review", error="Facebook ไม่ตอบ ตรวจที่เพจก่อนทำต่อ", video=False)
        self.open("flow")
        self.click("results:" + self.row_id)
        self.click("task:" + TASK)
        alert = self.page.locator('dialog [role="alert"]', has_text="Facebook ไม่ตอบ")
        alert.wait_for(timeout=WAIT)
        self.assertLess(alert.bounding_box()["y"], self.page.locator("dialog .task-layout").bounding_box()["y"])


class StartWindowTests(RowCase):
    def test_a_clip_can_be_tried_without_posting(self):
        self.open("flow")
        self.click("play:" + self.row_id)
        self.text("ดูสินค้าและลิงก์ 1 ครั้ง", "dialog")
        self.shot("start.png")
        sent = []
        self.page.on("request", lambda r: sent.append(json.loads(r.post_data)) if r.method == "POST" else None)
        self.click("testClip")
        self.page.wait_for_timeout(600)
        command = next(c for c in sent if c["action"] == "test")
        self.assertIs(command["clip"], True)
        self.assertFalse(command.get("publish"))


class SettingsTests(RowCase):
    def test_settings_can_be_saved(self):
        self.open()
        self.click("settings")
        self.page.locator('[data-limit="fb:gap"]').fill("25", timeout=WAIT)
        self.shot("settings.png")
        self.click("saveLimits")
        self.page.wait_for_selector("#toast:not([hidden])", timeout=WAIT)
        self.assertNotIn("null", self.page.locator("#toast").inner_text())
        self.page.locator('input[name="late"][value="keep"]').check()
        self.click("saveLate")
        until(self.page, "state.settings.late==='keep'")
        saved = self.engine.snapshot()["settings"]
        self.assertEqual(saved["limits"]["fb"], dict(gap=25, perDay=0))
        self.assertEqual(saved["limits"]["yt"], dict(gap=10, perDay=0), "the others stay as they were")
        self.assertEqual(saved["late"], "keep")

    def test_removing_old_clips_by_itself_asks_first(self):
        self.open("settings")
        self.page.select_option("#keepClips", "30")
        self.click("saveKeep")
        self.text("กู้คืนไม่ได้", "dialog")
        self.assertFalse(self.engine.snapshot()["settings"].get("keepClips"))
        self.page.locator('dialog [data-action="keepYes:30"]').click()
        until(self.page, "state.settings.keepClips===30")

    def test_one_account_can_have_its_own_room_between_posts(self):
        self.open("settings")
        self.click("limitEdit:fb1")
        self.page.locator('dialog [data-limit="own:perDay"]').fill("5")
        self.click("limitSave:fb1")
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        account = next(a for a in self.engine.snapshot()["accounts"] if a["id"] == "fb1")
        self.assertEqual(account["limits"], dict(gap=10, perDay=5))
        self.click("limitClear:fb1")
        until(self.page, "!state.accounts.find(a=>a.id==='fb1').limits")


class UpdateTests(RowCase):
    def test_the_update_button_offers_a_newer_program_and_waits_for_the_running_step(self):
        busy = dict(value=True)

        def answer(route):
            route.fulfill(json=dict(enabled=True, current="0.2.0", latest="0.3.0", notes="แก้ปัญหา <b>เดิม</b>",
                                    busy=busy["value"], result=None))
        self.page.route("**/api/update", answer)
        self.page.route("**/api/update/check", answer)
        self.open()
        self.page.locator(".has-update", has_text="มีรุ่นใหม่").wait_for(timeout=WAIT)
        self.shot("header.png")
        self.click("updateAll")
        self.text("มีโปรแกรมรุ่นใหม่ v0.3.0", "dialog")
        self.text("แก้ปัญหา <b>เดิม</b>", "dialog")
        install = self.page.locator('[data-action="installUpdate"]')
        self.assertTrue(install.is_disabled())
        self.fits("update-375.png")
        busy["value"] = False
        until(self.page, "!document.querySelector('[data-action=installUpdate]').disabled")

    def test_development_code_never_updates_itself(self):
        self.page.route("**/api/update", lambda r: r.fulfill(json=dict(enabled=False, latest="", busy=False)))
        self.page.route("**/api/update/check", lambda r: r.fulfill(json=dict(enabled=False, latest="", busy=False)))
        self.open()
        self.click("updateAll")
        self.page.locator("#toast", has_text="ไม่อัปเดตตัวเอง").wait_for(timeout=WAIT)


class LongStepTests(RowCase):
    def test_a_step_that_runs_far_too_long_says_so(self):
        since = (datetime.now(timezone.utc) - timedelta(minutes=50)).isoformat()
        self.add_task(stage="render", running=True, runningSince=since, legs=dict(fb=dict(state="wait")), video=False)
        self.open("flow")
        self.text("ใช้เวลานานผิดปกติ")


if __name__ == "__main__":
    unittest.main()
