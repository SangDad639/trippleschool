"""Show recoverable chat waits, completed previews, failures, and manual stops honestly."""

import subprocess
from tempfile import TemporaryDirectory
from copy import deepcopy
from pathlib import Path
from shutil import which
from time import time
from unittest import SkipTest, TestCase
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
PUBLIC_ACCOUNT = {'allowed': True, 'loggedIn': True, 'email': 'fixture@example.com', 'user': {'id': 42, 'email': 'fixture@example.com', 'edition': 'full'}, 'registerUrl': 'https://example.invalid/register', 'buyUrl': 'https://example.invalid/buy'}


HERE = Path(__file__).resolve().parent
ORIGIN = "http://preview-recovery.invalid"


class PreviewRecoveryUIBrowserTests(TestCase):
    @classmethod
    def setUpClass(cls):
        pw = cls.enterClassContext(sync_playwright())
        chrome = which("chrome") or "C:/Program Files/Google/Chrome/Application/chrome.exe"
        executable = chrome if Path(chrome).is_file() else pw.chromium.executable_path
        if not Path(executable).is_file():
            raise SkipTest("Local Chrome or Chromium is needed")
        cls.browser = pw.chromium.launch(executable_path=executable, headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        reference = "a" * 32
        config = dict(name="ช่องทดสอบ", profile="เพจทดสอบ", method="chrome", platforms=["facebook"],
                      facebook_page="53", facebook_person="Tester", days=[0, 2], times=["09:00"],
                      narration="เล่าผ่านคำถาม", theme="เรื่องน่ารู้", selectedDirections=["เรื่องน่ารู้"], voice="m", low=45, high=60,
                      template="[Reference] fixture", motionReference=reference, cutStyle="brisk")
        title, story = "คลิปที่กำลังซ่อม", "เรื่องทดสอบสำหรับตรวจสถานะ"
        self.channel = dict(
            id="fixture", active=False, revision=1, tasks=[], draftStep=3,
            hasKey=True, kieVerified=True, balance=300, config=config,
            pilot=dict(id="pilot", deck="fixture-deck", index=0, seconds=51,
                       title=title, story=story, pilotNotes="", state="queued", preview="waiting", previewError=False,
                       previewNote="ส่งงานเข้าแชทเพื่อแก้บทและแผนฉาก · รอผลแล้วทำต่ออัตโนมัติ",
                       renderRecovery=dict(status="waiting", stage="plan", attempts=1)),
            pilotLab=dict(id="fixture-deck", config=deepcopy(config),
                          items=[dict(title=title, story=story, direction="เรื่องน่ารู้", angle="")],
                          studio=dict(reference=reference, index=0, summary="ตัวอย่าง", shots=[])),
        )
        self.accounts = []
        self.unexpected = []
        self.issues = []
        self.page = self.browser.new_page(service_workers="block", viewport={"width": 390, "height": 844})
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(5000)
        self.page.route("**/*", self.serve)
        self.page.on("pageerror", lambda error: self.issues.append(str(error)))

    def tearDown(self):
        self.assertEqual(self.unexpected, [])
        self.assertEqual(self.issues, [])

    def serve(self, route):
        req = route.request
        url = urlsplit(req.url)
        path = url.path
        if url.hostname == "preview-recovery.invalid" and req.method == "POST" and path == "/page":
            return route.fulfill(json=dict(build="fixture"))  # app.js says the page is open
        if url.hostname == "preview-recovery.invalid" and req.method == "GET":
            data = {
                "/api/account": PUBLIC_ACCOUNT,
                "/state": [self.channel], "/facebook-accounts": self.accounts, "/social-accounts": [],
                "/concept-library": dict(voices=[], breakdowns=[], references=[]),
            }
            if path in data:
                return route.fulfill(json=data[path])
            if path.startswith("/outputs/"):
                return route.fulfill(json=dict(script=[], images=[], audio=[]))
            if path.startswith(("/estimate/", "/task-versions/")):
                return route.fulfill(json=[7, 9] if path.startswith("/estimate/") else {})
            if path.startswith(("/clip/", "/reference-video/")):
                return route.fulfill(status=204)
            source = HERE / (path.lstrip("/") or "index.html")
            if source.resolve().is_relative_to(HERE) and source.is_file():
                return route.fulfill(path=source)
        self.unexpected.append(req.url)
        route.abort()

    def open_channel(self):
        self.page.goto(ORIGIN)
        self.page.locator(".job-tile .job").click()

    def test_shared_facebook_restored_without_choosing_a_page(self):
        self.accounts.append(dict(id="existing", shared=True, person="Facebook",
                                  pages=[dict(id=str(n), name=f"Page {n}") for n in range(1,23)]))
        page=self.page
        page.goto(ORIGIN)
        page.locator('nav [data-do="go:1"]').click()
        expect(page.locator("#facebookAccount")).to_have_value("existing")
        expect(page.locator(".page-list")).to_contain_text("Page 22")
        self.assertFalse(page.evaluate("cfg.facebook_page"))
        page.reload()
        expect(page.locator("#facebookAccount")).to_have_value("existing")
        expect(page.locator(".page-list")).to_contain_text("Page 22")

    def test_partial_inventory_refreshes_once_and_reopens_complete(self):
        account=dict(id="existing", shared=True, person="Facebook", needsRefresh=True,
                     pages=[dict(id=str(n),name=f"Page {n}") for n in range(1,23)])
        self.accounts.append(account)
        page=self.page
        calls=[]
        def refresh(route):
            calls.append(route.request.post_data_json)
            account.update(needsRefresh=False,cached=True,
                           pages=[dict(id=str(n),name=f"Page {n}") for n in range(1,172)])
            route.fulfill(json=account)
        page.route("**/action/accountPages",refresh)
        page.goto(ORIGIN)
        page.locator('nav [data-do="go:1"]').click()
        expect(page.locator(".page-list button")).to_have_count(171)
        self.assertFalse(page.evaluate("cfg.facebook_page"))
        page.reload()
        expect(page.locator(".page-list button")).to_have_count(171)
        page.evaluate("refresh()")
        self.assertEqual(calls,[dict(account="existing")])

    def test_shared_facebook_arriving_late_keeps_form_and_multiple_accounts_require_choice(self):
        page=self.page
        page.goto(ORIGIN)
        page.locator('nav [data-do="go:1"]').click()
        page.locator("#kie").fill("fixture")
        self.accounts.extend([dict(id="existing",shared=True,person="Facebook",pages=[dict(id="22",name="Page")]),
                              dict(id="local:fixture",person="Other",pages=[])])
        page.evaluate("refresh()")
        expect(page.locator("#facebookAccount option")).to_have_count(3)
        expect(page.locator("#facebookAccount")).to_have_value("")
        expect(page.locator("#kie")).to_have_value("fixture")

    def test_builtins_without_reference_or_analysis(self):
        self.channel.pop("pilot")
        self.channel.pop("pilotLab")
        self.channel["config"].update(motionReference="", template="", theme="", selectedDirections=[], narration="")
        self.open_channel()
        page = self.page
        expect(page.locator(".cp-presets button")).to_have_count(5)
        page.locator(".cp-presets button", has_text="เจ้ากล่องจอมสงสัย").click()
        expect(page.locator('[data-pane="motion"]')).to_contain_text("เจ้ากล่องจอมสงสัย")
        page.locator('[data-pane="motion"]').click()
        expect(page.locator(".motion-card")).to_have_count(5)
        expect(page.locator(".motion-tabs button")).to_have_count(1)
        page.locator(".motion-card", has_text="สารคดีแผนที่").click()
        expect(page.locator(".cp-topic")).to_contain_text("เที่ยวไทย")
        expect(page.locator(".cp-start img")).to_have_attribute("src", "/previews/97.gif")
        expect(page.get_by_role("button", name="คิดบท", exact=True)).to_be_enabled()
        page.locator('[data-pane="motion"]').click()
        page.locator(".motion-card", has_text="การ์ตูนย้อนเวลา").click()
        expect(page.locator(".cp-topic")).to_contain_text("เรื่องน่ารู้ในอดีต")
        expect(page.locator(".cp-start img")).to_have_attribute("src", "/previews/98.gif")
        page.locator('[data-pane="motion"]').click()
        page.locator(".motion-card", has_text="เรื่องเล่าตำนานพระ").click()
        expect(page.locator(".cp-topic")).to_contain_text("พระพุทธรูป")
        expect(page.locator(".cp-start img")).to_have_attribute("src", "/previews/99.gif")
        expect(page.locator('[data-pane="style"]')).to_contain_text("เรื่องเล่าตำนานพระ")
        page.locator('[data-pane="motion"]').click()
        page.locator(".motion-card", has_text="เจ้ากล่องจอมสงสัย").click()
        expect(page.locator('[data-key="low"]')).to_have_value("45")
        expect(page.locator('[data-key="high"]')).to_have_value("60")
        expect(page.locator(".cp-start img")).to_have_attribute("src", "/previews/80.gif")

    def test_hidden_presets_preserve_existing_deck_and_custom_looks(self):
        self.channel.pop("pilot")
        lab=self.channel["pilotLab"]
        lab.pop("studio")
        lab["config"].update(template="[OpusPersonThinking] archived",motionName="ผู้ชายนักคิด",motionReference="")
        page=self.page
        page.goto(ORIGIN)
        expect(page.locator(".home-motion-preview figcaption")).to_have_text(
            ["เจ้ากล่องจอมสงสัย","สารคดีแผนที่","การ์ตูนย้อนเวลา"])
        self.assertTrue(page.evaluate("blank().template.startsWith('[OpusBoxBot]')"))
        self.assertTrue(page.evaluate("storyPreset('[constructor] custom')===undefined"))
        page.evaluate("""localStorage.setItem(libraryKey('template'),JSON.stringify([
          {name:'saved person',text:'[OpusPersonThinking] archived'},
          {name:'my template',text:'custom drawing'}
        ]))""")
        page.locator(".job-tile .job").click()
        page.locator('[data-act="advancedConcept"]').click()
        expect(page.locator('[data-pane="motion"]')).to_contain_text("ผู้ชายนักคิด")
        expect(page.locator("#pilot-card")).to_contain_text(lab["items"][0]["title"])
        page.locator('[data-pane="motion"]').click()
        expect(page.locator(".motion-card")).to_have_count(5)
        expect(page.locator(".motion-library")).not_to_contain_text("ผู้ชายนักคิด")
        page.locator('[data-look-filter="ของฉัน"]').click()
        expect(page.locator(".motion-card")).to_have_count(1)
        expect(page.locator(".motion-card")).to_contain_text("my template")
        self.assertEqual(page.evaluate("cfg.template"),lab["config"]["template"])

    def test_automatic_voice_repair_preserves_progress_without_buttons(self):
        pilot = self.channel["pilot"]
        pilot.update(renderRecovery=dict(stage="render", phase="กำลังสร้างเสียงพากย์ 6 ช่วง"))
        self.open_channel()
        self.page.locator('[data-pilot="monitor"]').click()
        expect(self.page.locator("#monitor-count")).to_contain_text("3 / 5")
        pilot.update(preview="working", previewNote="สร้างเสียงพากย์ · ได้แล้ว 4/6 ช่วง · กำลังลองช่วงที่ 5, 6 ใหม่อัตโนมัติ")
        self.page.evaluate("refresh()")
        expect(self.page.locator("#monitor-count")).to_contain_text("3 / 5")
        expect(self.page.locator("#monitor-view")).to_contain_text("4/6")
        expect(self.page.locator("#pilot-card .cp-media")).to_contain_text("อัตโนมัติ")
        expect(self.page.locator("[data-retry-voice], .cp-recovery")).to_have_count(0)

    def test_chat_repair_wait_resumes_then_displays_completed_preview(self):
        self.open_channel()
        page = self.page
        expect(page.locator("#pilot-card .cp-status")).to_have_text("รอแชทแก้ไข")
        expect(page.locator("#pilot-card .cp-media")).to_contain_text("รอผลแล้วทำต่ออัตโนมัติ")
        expect(page.locator("#pilot-card .cp-media .spinner")).to_have_count(0)
        page.locator('[data-pilot="monitor"]').click()
        expect(page.locator("#monitor-state")).to_have_text("รอแชทแก้ไข")
        expect(page.locator('#monitor-steps [data-output="1"]')).to_contain_text("รอแชทแก้ไข")
        expect(page.locator("#monitor-view .spinner")).to_have_count(0)

        self.channel["pilot"].update(preview="working", previewNote="กำลังแก้บทและแผนฉากอัตโนมัติ รอบ 2")
        self.channel["pilot"]["renderRecovery"]["status"] = "fixing"
        page.evaluate("refresh()")
        expect(page.locator("#monitor-state")).to_have_text("กำลังเขียนบทและวางฉาก")
        expect(page.locator("#monitor-view")).to_contain_text("รอบ 2")
        self.channel["pilot"].update(state="ready", preview="done", previewNote="เก็บต้นแบบในคลังแล้ว")
        self.channel["pilot"].pop("renderRecovery")
        page.evaluate("refresh()")
        expect(page.locator("#monitor-state")).to_have_text("✓ เก็บต้นแบบในคลังแล้ว")
        expect(page.locator("#monitor-view video")).to_be_visible()
        page.locator("[data-close-monitor]").click()
        expect(page.locator("#pilot-card .cp-status")).to_have_text("เก็บในคลังแล้ว · 51 วิ.")

    def test_preview_draws_first_frame_and_refreshes_after_seek(self):
        ffmpeg = which("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        sample = Path(self.enterContext(TemporaryDirectory())) / "sample.webm"
        subprocess.run([
            ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
            "color=red:s=90x160:r=10:d=1[a];color=blue:s=90x160:r=10:d=1[b];[a][b]concat=n=2:v=1:a=0",
            "-c:v", "libvpx", "-g", "5", str(sample),
        ], capture_output=True, check=True)
        clip = sample.read_bytes()
        def stream(route):
            start = int(route.request.headers.get("range", "bytes=0-")[6:].split("-")[0])
            route.fulfill(status=206, body=clip[start:], content_type="video/webm",
                          headers={"Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{len(clip)-1}/{len(clip)}"})
        self.page.route("**/clip/**", stream)
        pilot = self.channel["pilot"]
        pilot.update(state="ready", preview="done", clipVersion="first")
        pilot.pop("renderRecovery")
        self.open_channel()
        frame = self.page.locator("#pilot-card canvas.clip-frame")
        expect(frame).to_be_visible()
        pixel = """channel => {
          const canvas = document.querySelector('#pilot-card canvas.clip-frame')
          return canvas.getContext('2d').getImageData(45, 80, 1, 1).data[channel] > 200
        }"""
        self.page.wait_for_function(pixel, arg=0, timeout=4000)
        self.page.locator("#pilot-card video").evaluate("video => video.currentTime = 1.4")
        self.page.wait_for_function(pixel, arg=2, timeout=4000)
        expect(frame).to_have_count(1)
        expect(self.page.locator("#pilot-card a[download]")).to_have_attribute("href", "/clip/fixture/pilot?v=first")

    def test_completed_pilot_replacement_updates_player_and_download_without_new_task(self):
        pilot = self.channel["pilot"]
        pilot.update(state="ready", preview="done", clipVersion="one")
        pilot.pop("renderRecovery")
        self.open_channel()
        player = self.page.locator("#pilot-card video")
        expect(player).to_have_attribute("src", "/clip/fixture/pilot?v=one")
        pilot["clipVersion"] = "two"
        self.page.evaluate("refresh()")
        url = "/clip/fixture/pilot?v=two"
        expect(player).to_have_attribute("src", url)
        expect(self.page.locator("#pilot-card a[download]")).to_have_attribute("href", url)
        player.evaluate("el => el.dataset.seen = '1'")
        self.page.evaluate("refresh()")
        expect(player).to_have_attribute("data-seen", "1")

    def test_failed_pilot_and_manual_stop_have_distinct_statuses(self):
        pilot = self.channel["pilot"]
        pilot.pop("renderRecovery")
        pilot.update(preview="paused", previewError=True, previewNote="บทพากย์ยาวเกินสำหรับ 51 วินาที")
        self.open_channel()
        page = self.page
        expect(page.locator("#pilot-card .cp-status")).to_have_text("สร้างไม่สำเร็จ")
        expect(page.locator("#pilot-card .cp-media")).to_contain_text("บทพากย์ยาวเกิน")
        expect(page.locator("#pilot-card .spinner")).to_have_count(0)
        pilot.update(previewError=False, previewNote="หยุดสร้างแล้ว")
        page.evaluate("refresh()")
        expect(page.locator("#pilot-card .cp-status")).to_have_text("หยุดแล้ว")
        expect(page.locator("#pilot-card .cp-media")).to_contain_text("หยุดสร้างแล้ว")

    def test_task_picker_does_not_change_the_channel_or_clip_duration(self):
        self.channel.pop("draftStep")
        self.channel.pop("pilot")
        self.channel.pop("pilotLab")
        self.channel["tasks"] = [dict(id="fixture", at=time()+10800, state="queued", title="ทดสอบ", story="เรื่อง",
                                      seconds=51, hasClip=False, platforms=["facebook"], results={})]
        self.open_channel()
        page = self.page
        page.locator('[data-task-settings="fixture"]').click()
        for name in ["สารคดีแผนที่","การ์ตูนย้อนเวลา","เรื่องเล่าตำนานพระ","เรื่องเล่าธุรกิจทำเงิน","เจ้ากล่องจอมสงสัย"]:
            page.locator("#task-look").click()
            expect(page.locator(".task-look-grid .motion-card")).to_have_count(5)
            page.locator(".task-look-grid .motion-card", has_text=name).click()
            expect(page.locator("#task-look")).to_contain_text(name)
            expect(page.locator("#task-seconds")).to_have_value("51")
        self.assertEqual(page.evaluate("cfg.template"), "[Reference] fixture")

    def test_failed_task_monitor_shows_error_and_stage_instead_of_queued(self):
        self.channel.pop("draftStep")
        task = dict(id="failed-task", at=time() + 3600, seconds=51, title="คลิปที่สร้างไม่สำเร็จ", story="เรื่องทดสอบ",
                    state="queued", preview="paused", previewError=True, hasClip=False,
                    previewNote="บทพากย์ยาวเกินสำหรับ 51 วินาที", pausedAt="กำลังเขียนบทและวางฉาก",
                    platforms=["facebook"], results={})
        self.channel["tasks"] = [task]
        self.open_channel()
        page = self.page
        expect(page.locator(".task-body>.pair [role=status]")).to_have_text("สร้างไม่สำเร็จ")
        expect(page.locator(".task-body .spinner")).to_have_count(0)
        page.locator('[data-monitor="failed-task"]').click()
        expect(page.locator("#monitor-state")).to_have_text("สร้างไม่สำเร็จ")
        expect(page.locator("#monitor-view")).to_contain_text("บทพากย์ยาวเกิน")
        expect(page.locator('#monitor-steps [data-output="1"]')).to_contain_text("สร้างไม่สำเร็จ")
        expect(page.locator("#monitor-view .spinner")).to_have_count(0)

    def test_regular_chat_wait_keeps_general_label(self):
        self.channel["pilot"].pop("renderRecovery")
        self.channel["pilot"]["previewNote"] = "รอผลจากแชท"
        self.open_channel()
        expect(self.page.locator("#pilot-card .cp-status")).to_have_text("รอผลจากแชท")
        self.assertNotIn("หยุดแล้ว", self.page.locator("#pilot-card").inner_text())

    def test_waiting_task_dashboard_does_not_claim_active_rendering(self):
        self.channel.pop("draftStep")
        task = dict(self.channel["pilot"], id="waiting-task", at=time()+3600,
                    hasClip=False, platforms=["facebook"], results={})
        self.channel["tasks"] = [task]
        self.open_channel()
        expect(self.page.locator(".qb-info")).to_contain_text("รอแชทแก้ไข")
        expect(self.page.locator(".qb-info .spinner")).to_have_count(0)
        expect(self.page.locator(".qb-key").filter(has_text="กำลังสร้าง")).to_have_text("กำลังสร้าง0")
        expect(self.page.locator(".qb-key").filter(has_text="รอแชทแก้ไข")).to_have_text("รอแชทแก้ไข1")
