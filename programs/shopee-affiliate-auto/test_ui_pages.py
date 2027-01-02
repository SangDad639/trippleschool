"""Dashboard, history, library, setup and the answers a person gives about an unclear post, in a real Chrome.
Temporary data only: no account, no Codex, no Meta AI, nothing is sent."""
from datetime import datetime, timedelta, timezone

from pathlib import Path
import unittest


import legs
from test_media import mp4
from test_ui_phones import WAIT, until
from test_ui_rows import POST, TASK, RowCase

NOW = datetime.now(timezone(timedelta(hours=7)))


class PageCase(RowCase):
    def job(self, **value):
        at = value.pop("when", NOW - timedelta(minutes=5))
        self.add_task(**dict(dict(at=at.isoformat(), start=at.isoformat(), auto=False, intent="publish", publish=True, attempts=0,
                                  retryAt=0, product=dict(name="แก้วเก็บความเย็น"),
                                  creative=dict(captions=dict(fb="เดิม fb", yt="เดิม yt"))), **value))

    def leg(self, state, **value):
        return dict(dict(state=state, attempts=0, retryAt=0, note="", deadline=(NOW + timedelta(hours=2)).timestamp()), **value)

    def saved(self):
        return self.engine.snapshot()["tasks"][0]

    def until_js(self, expression):
        until(self.page, expression)


class UnclearPostTests(PageCase):
    def setUp(self):
        super().setUp()
        self.job(stage="check", legs=dict(
            fb=self.leg("check", submitted=True, checkOnly=True, note="ยังไม่พบโพสต์", review=dict(since=NOW.isoformat(), looks=0, auto=True)),
            yt=self.leg("done", receipt="yt", url="https://youtu.be/abcdefghijk")))

    def test_the_dashboard_and_the_menu_say_a_post_must_be_checked(self):
        self.open("dashboard")
        self.text("ยังไม่แน่ใจว่าโพสต์ขึ้นหรือยัง")
        self.assertEqual(self.page.locator(".rail-count").inner_text(), "1")
        self.shot("dashboard-check.png")
        self.fits("dashboard-check-375.png")

    def test_a_person_who_found_the_post_ends_it_without_sending_again(self):
        self.open("dashboard")
        self.click("task:" + TASK)
        self.shot("task-check.png")
        self.fits("task-check-375.png")
        self.click(f"legFound:{TASK}:fb")
        self.page.fill("#postUrl", POST)
        self.click(f"legFoundYes:{TASK}:fb")
        self.until_js(f"state.tasks.find(t=>t.id==='{TASK}').legs.fb.state==='done'")
        task = self.saved()
        self.assertEqual((task["stage"], task["legs"]["fb"]["url"], task["legs"]["fb"]["confirmedBy"]), ("done", POST, "person"))

    def test_only_a_person_who_says_there_is_no_post_lets_it_be_sent_again(self):
        self.open("dashboard")
        self.click("task:" + TASK)
        self.click(f"qNoPost:{TASK}:fb")
        self.assertEqual(self.saved()["legs"]["fb"]["state"], "check", "opening the question changes nothing")
        self.click(f"qNoPostYes:{TASK}:fb")
        self.until_js(f"state.tasks.find(t=>t.id==='{TASK}').legs.fb.state!=='check'")
        task = self.saved()
        self.assertNotIn("submitted", task["legs"]["fb"])
        self.assertEqual(task["legs"]["yt"]["state"], "done", "the one that succeeded is left alone")

    def test_looking_again_sends_nothing(self):
        self.open("queue")
        self.click(f"retryLeg:{TASK}:fb")
        self.page.locator("#toast", has_text="ไม่ส่งซ้ำ").wait_for(timeout=WAIT)
        self.assertTrue(self.saved()["legs"]["fb"]["submitted"])


class StoppedJobTests(PageCase):
    def test_a_stopped_job_goes_on_from_the_step_that_stopped(self):
        self.job(stage="review", error="x", stopped=dict(stage="render", why="Meta AI ปฏิเสธคำสั่ง", at=NOW.isoformat()),
                 legs=dict(fb=self.leg("wait")), video=False)
        self.open("dashboard")
        self.text("งานหยุดที่ขั้น สร้างคลิป")
        self.click("task:" + TASK)
        self.text("Meta AI ปฏิเสธคำสั่ง", "dialog")
        self.click("retryTask:" + TASK)
        self.until_js(f"!state.tasks.find(t=>t.id==='{TASK}').stopped")
        self.assertEqual(self.saved()["stage"], "render")


class SeenTests(PageCase):
    def test_a_read_failure_leaves_the_list_and_comes_back_only_if_it_fails_again(self):
        self.job(stage="partial", legs=dict(fb=self.leg("failed", note="เพจปฏิเสธ"), yt=self.leg("done", receipt="yt")))
        self.open("dashboard")
        self.text("Facebook Reels โพสต์ไม่สำเร็จ")
        self.click("taskSeen:" + TASK)
        self.until_js("!attention().length")
        leg = self.saved()["legs"]["fb"]
        self.assertEqual((leg["state"], leg["seen"]), ("failed", True), "nothing is retried or removed")
        with self.engine.lock:
            state = self.engine.get("state")
            legs.reopen(state["tasks"][0]["legs"]["fb"], NOW)
            self.engine.commit(state)
        self.assertNotIn("seen", self.saved()["legs"]["fb"])


class OfflineTests(PageCase):
    def test_an_outage_is_said_on_every_page_and_goes_away(self):
        self.engine.offline = dict(since=NOW.isoformat(), next=NOW.timestamp() + 9999)
        for page in ("dashboard", "queue"):
            self.open(page)
            self.text("ต่ออินเทอร์เน็ตไม่ได้")
        self.engine.offline = None
        self.until_js("!document.querySelector('main').innerText.includes('ต่ออินเทอร์เน็ตไม่ได้')")


class DashboardTests(PageCase):
    def test_numbers_are_counted_from_real_posts(self):
        self.job(stage="partial", legs=dict(fb=self.leg("done", receipt="1", url=POST), yt=self.leg("failed", note="เน็ตหลุด")))
        self.open("dashboard")
        self.assertEqual(self.page.locator(".dash-metrics strong").all_inner_texts(), ["1", "1", "0", "1", "0 / 1"])
        self.text("YouTube Shorts โพสต์ไม่สำเร็จ")
        self.assertEqual(self.page.locator(".week>div").count(), 7)

    def test_an_empty_program_leads_to_the_setup(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["rows"] = []
            self.engine.commit(state)
        self.open("dashboard")
        self.text("ยังไม่มีงาน")
        self.page.locator('main [data-action="tab:setup"]').click()
        self.text("เตรียมคอมพิวเตอร์")

    def test_a_page_that_did_not_change_is_left_alone(self):
        """The four-second look at the program must not rebuild what a person has open."""
        self.open("help")
        self.page.locator(".help-topic summary").nth(3).click()
        self.page.evaluate("document.querySelector('main').firstElementChild.dataset.mark='1'")
        self.page.evaluate("refresh(false).then(()=>draw(true))")
        self.page.wait_for_timeout(300)
        self.assertEqual(self.page.locator("main [data-mark]").count(), 1)
        self.page.evaluate("draw()")
        self.assertTrue(self.page.locator(".help-topic").nth(3).evaluate("d=>d.open"), "what was opened stays open")


class HistoryLibraryTests(PageCase):
    def test_cancelled_wait_and_retry_do_not_look_queued(self):
        self.job(stage="cancelled", legs=dict(fb=self.leg("wait"), yt=self.leg("retry"),
                                              ph=self.leg("done", receipt=dict(kind="post", aiLabel=True))))
        self.open("history")
        self.text("ตรวจแล้วว่าเปิดป้ายเนื้อหาจาก AI ก่อนโพสต์")
        self.assertEqual(self.page.locator(".history-legs b").all_inner_texts(),
                         ["หยุดงานแล้ว", "หยุดงานแล้ว", "สำเร็จ"])
        self.click("historyOpen:" + TASK)
        self.text("หยุดงานแล้ว", "dialog")
        self.assertNotIn("กำลังลองใหม่", self.page.locator("dialog").inner_text())

    def test_history_finds_a_post_and_opens_it(self):
        self.job(stage="done", legs=dict(fb=self.leg("done", receipt="1", url=POST, postedAt=NOW.isoformat())))
        self.open("history")
        self.assertEqual(self.page.locator(".history-legs a").first.get_attribute("href"), POST)
        self.text("ครัวคุณแม่")
        self.page.locator("#historyQ").type("ไม่มีชื่อนี้")
        self.text("ไม่พบงานตามตัวกรองนี้")
        self.assertEqual(self.page.evaluate("document.activeElement.id"), "historyQ", "typing goes on after the list changed")
        self.click("historyClear")
        self.page.select_option("#historyState", "posted")
        self.click("historyOpen:" + TASK)
        self.text("เปิดโพสต์จริง", "dialog")
        self.page.locator('dialog [data-action="close"]').first.click()
        self.fits("history-375.png")

    def test_a_post_without_its_product_link_is_not_shown_as_simply_done(self):
        self.job(stage="done", legs=dict(
            fb=self.leg("done", receipt="1", url=POST, postedAt=NOW.isoformat(), note="ยังไม่เห็นลิงก์ในแคปชัน เปิดโพสต์แล้วตรวจ",
                        link=dict(placement="caption", state="unconfirmed")),
            yt=self.leg("done", receipt="2", url="https://youtu.be/abcdefghijk", link=dict(placement="comment", state="done"))))
        self.open("history")
        self.text("โพสต์แล้ว · ยังไม่เห็นลิงก์สินค้า")
        self.text("ยังไม่เห็นลิงก์ในแคปชัน เปิดโพสต์แล้วตรวจ")
        self.assertEqual(self.page.locator(".history-legs b.orange").count(), 1)
        self.assertEqual(self.page.locator(".history-legs b.green").inner_text(), "สำเร็จ")

    def test_a_clip_is_removed_only_after_asking_and_its_history_stays(self):
        folder = Path(self.engine.root) / "tasks" / TASK
        folder.mkdir(parents=True)
        (folder / "clip.mp4").write_bytes(mp4(12))
        self.job(stage="done", video=dict(status="ready", seconds=12), legs=dict(fb=self.leg("done", receipt="1", url=POST)))
        self.open("library")
        self.text("1 คลิป")
        self.shot("library.png")
        self.click("libraryAsk:" + TASK)
        self.assertTrue((folder / "clip.mp4").exists())
        self.click("libraryDelete:" + TASK)
        self.text("ยังไม่มีคลิป")
        self.assertFalse((folder / "clip.mp4").exists())
        self.assertEqual(self.saved()["legs"]["fb"]["receipt"], "1")
        self.fits("library-375.png")


class ScheduleTests(PageCase):
    def test_default_auto_refill_can_be_switched_off_even_with_hourly_schedule(self):
        self.open("flow")
        self.click("schedule:" + self.row_id)
        target = self.page.locator("#reserveTarget")
        self.assertEqual(target.input_value(), "auto")
        self.text("เป้าอัตโนมัติ 100 รายการ", "dialog")
        self.text("รวมถึงวันที่ไม่มีโพสต์", "dialog")
        self.assertTrue(self.page.locator("#reserveFallback").is_checked())
        self.page.locator("#reserveFallback").uncheck()
        target.select_option("0")
        self.click("hourlySlots")
        self.assertEqual(target.input_value(), "0")
        self.click("saveSchedule")
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        self.assertFalse(self.row()["reserveAuto"])
        self.assertFalse(self.row()["reserveFallback"])
        self.assertEqual(self.row()["reserveTarget"], 0)

    def test_auto_reserve_quick_intervals_and_low_inventory_warning(self):
        self.set_row(schedule=dict(times=["00:00","03:00","06:00"], lead=60, jitter=0, days=[2]),
                     reserveTarget=50, primeReserve=True)
        self.open("flow")
        self.click("schedule:" + self.row_id)
        self.page.select_option("#reserveTarget", "auto")
        self.text("เป้าอัตโนมัติ 100 รายการ", "dialog")
        self.text("คลังรวมทุกชุดสูงสุด 1,000 รายการ", "dialog")
        self.assertEqual(self.page.locator("#times [data-time]").count(), 3)
        for minutes, expected in ((45, 100), (30, 100), (20, 100), (15, 120)):
            self.click(f"everySlots:{minutes}")
            self.text(f"เป้าอัตโนมัติ {expected} รายการ", "dialog")
            self.assertEqual(self.page.locator("#times [data-time]").count(), 1440//minutes)
        self.fits("auto-reserve-375.png")
        self.click("saveSchedule")
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        row = self.row()
        self.assertEqual(row["reserveTarget"], 120)
        self.assertTrue(row["reserveAuto"])
        self.assertTrue(row["primeReserve"])
        self.assertFalse(row["active"])
        self.assertEqual(row["schedule"]["times"][-1], "23:45")
        self.assertEqual(row["schedule"]["days"], [2])
        with self.engine.lock:
            state = self.engine.get("state")
            state["rows"][0]["active"] = True
            state["rows"][0]["schedule"]["days"] = list(range(7))
            state["rows"][0].pop("primeReserve", None)
            self.engine.commit(state)
        self.open("dashboard")
        self.text("สินค้าสำรองพร้อมใช้ 0 / 120 รายการ")
        self.text("ขั้นต่ำ 100 รายการต่อชุด")
        self.text("คลังรวมทุกชุด ใช้พื้นที่ 0 / 1,000 รายการ")
        self.text("เก็บ 7 วันนับจากเวลาที่แต่ละรายการเข้าคลัง")
        self.text("ค้นพบล่าสุด")
        self.text("ผ่านกฎรอบล่าสุด")
        self.text("รอสร้างลิงก์หรือตรวจลิงก์")
        self.text("เติมรอบละไม่เกิน 5 รายการ")
        self.assertEqual(self.page.locator(".reserve-counts dd").all_text_contents(),
                         ["ยังไม่มีข้อมูล", "ยังไม่มีข้อมูล", "0 รายการ"])
        self.text("คลังเหลือใช้ไม่ถึง 6 ชั่วโมง")
        self.text("คาดว่าจะพอใช้อีก")
        self.shot("auto-reserve-dashboard.png")

    def test_prime_30_only_keeps_the_actual_times(self):
        self.set_row(schedule=dict(times=["00:00","03:00","06:00"], lead=60, jitter=0, days=[2]))
        initial = self.row()["schedule"]
        self.open("flow")
        self.click("schedule:" + self.row_id)
        self.page.select_option("#reserveTarget", "30")
        self.page.locator("#primeReserve").check()
        self.click("saveSchedule")
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        self.assertTrue(self.row()["primeReserve"])
        self.assertEqual(self.row()["reserveTarget"], 30)
        self.assertEqual(self.row()["schedule"], initial)
        self.assertFalse(self.row()["active"])

    def test_expand_50_to_100_preserves_prime_and_schedule(self):
        self.set_row(schedule=dict(times=["00:00","03:00","06:00"], lead=60, jitter=0, days=[2]),
                     reserveTarget=50, primeReserve=True)
        initial = self.row()["schedule"]
        self.open("flow")
        self.click("schedule:" + self.row_id)
        self.page.select_option("#reserveTarget", "100")
        self.assertTrue(self.page.locator("#primeReserve").is_checked())
        self.click("saveSchedule")
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        row = self.row()
        self.assertEqual(row["reserveTarget"], 100)
        self.assertEqual(row["schedule"], initial)
        self.assertTrue(row["primeReserve"])
        self.assertFalse(row["active"])
        self.click("schedule:" + self.row_id)
        self.click("hourlySlots")
        self.assertEqual(self.page.locator("#reserveTarget").input_value(), "100")

    def test_hourly_reserve_is_editable_and_does_not_start_the_flow(self):
        self.set_row(schedule=dict(times=["04:15"], lead=45, jitter=5, auto=True, days=[2]))
        self.open("flow")
        self.click("schedule:" + self.row_id)
        self.page.select_option("#reserveTarget", "24")
        self.assertEqual(self.page.locator("#times [data-time]").count(), 1)
        self.click("hourlySlots")
        self.assertEqual(self.page.locator("#reserveTarget").input_value(), "100")
        self.assertEqual(self.page.locator("#times [data-time]").count(), 24)
        self.assertEqual(self.row()["schedule"]["times"], ["04:15"])
        self.shot("hourly-reserve.png")
        self.fits("hourly-reserve-375.png")
        self.click("saveSchedule")
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        row = self.row()
        self.assertFalse(row["active"])
        self.assertEqual(row["reserveTarget"], 100)
        self.assertEqual(row["schedule"], dict(times=[f"{h:02}:15" for h in range(24)],
                                               lead=45, jitter=0, days=[2], auto=False))
        self.open("dashboard")
        self.text("สินค้าสำรองพร้อมใช้ 0 / 100 รายการ")

    def test_days_and_priority_are_saved_and_a_preset_keeps_the_agent_on(self):
        self.engine.action({"action": "preset", "value": dict(name="เช้าเย็น", times=["08:00", "18:00"], lead=30, jitter=5)})
        self.set_row(schedule=dict(times=["10:00"], lead=60, jitter=0, auto=True))
        self.open("flow")
        self.click("schedule:" + self.row_id)
        self.page.locator('.days label[title="อาทิตย์"]').click()
        self.page.select_option("#preset", label="เช้าเย็น · 2 คลิป")
        self.page.select_option("#priority", "1")
        self.shot("schedule.png")
        self.fits("schedule-375.png")
        self.click("saveSchedule")
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        row = self.row()
        self.assertEqual(row["schedule"]["times"], ["08:00", "18:00"])
        self.assertTrue(row["schedule"]["auto"], "choosing a preset does not switch the Auto Agent off")
        self.assertEqual(row["priority"], 1)

    def test_no_day_at_all_is_refused_with_a_reason(self):
        self.open("flow")
        self.click("schedule:" + self.row_id)
        for label in self.page.locator(".days label").all():
            label.click()
        self.click("saveSchedule")
        self.text("อย่างน้อย 1 วัน", "dialog")


class QueueChangeTests(PageCase):
    def waiting(self, **value):
        self.job(when=NOW + timedelta(hours=5), stage="publish", kind="manual", legs=dict(fb=self.leg("wait"), yt=self.leg("wait")), **value)

    def test_captions_of_waiting_work_can_be_changed_without_a_new_clip(self):
        self.waiting()
        self.open("queue")
        self.click("qEdit:" + TASK)
        self.page.locator('[data-edit-caption="fb"]').fill("ใหม่ fb")
        self.shot("queue-edit.png")
        self.click("qEditYes:" + TASK)
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        task = self.saved()
        self.assertEqual({k: v for k, v in task["creative"]["captions"].items() if v}, dict(fb="ใหม่ fb", yt="เดิม yt"))
        self.assertIs(task["video"], True)

    def test_waiting_work_can_be_moved(self):
        self.waiting()
        self.open("queue")
        self.click("qMove:" + TASK)
        day = (NOW + timedelta(days=2)).strftime("%Y-%m-%d")
        self.page.fill("#moveAt", day + "T09:30")
        self.click("qMoveYes:" + TASK)
        self.page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
        self.assertTrue(self.saved()["at"].startswith(day + "T09:30"), self.saved()["at"])
        self.fits("queue-375.png")


class SetupTests(PageCase):
    def test_the_setup_page_names_what_is_missing_with_a_button(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["accounts"] = [a for a in state["accounts"] if a["service"] != "sp"]
            self.engine.commit(state)
        self.open("setup")
        self.text("ใช้หาสินค้า สร้างลิงก์ และสร้างคลิป")
        self.page.wait_for_selector(".setup-step", timeout=WAIT)
        step = self.page.locator(".setup-step").nth(1)
        if not step.evaluate("d=>d.open"):
            step.locator("summary").click()
        step.locator('[data-action="tab:input"]').first.click()
        self.text("เชื่อมต่อบัญชี")

    def test_the_start_window_says_what_is_missing(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["fb1"] = "login"
            self.engine.commit(state)
        self.open("flow")
        self.click("play:" + self.row_id)
        self.text("ต้องเข้าสู่ระบบใหม่", "#preflight")
        self.fits("start-375.png")

    def test_a_robot_check_names_the_service_that_asks_for_it(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["fb1"] = state["rows"][0]["hold"] = "captcha"
            self.engine.commit(state)
        self.open("flow")
        self.text("ยืนยันตัวตน Facebook")

    def test_a_held_codex_is_not_shown_as_another_account(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["codex"] = "login"
            self.engine.commit(state)
        self.open("flow")
        self.text("เข้าสู่ระบบ Codex")
        self.click("activity:" + self.row_id)
        self.click("reconnectHold")
        self.assertEqual(self.page.locator('dialog [data-action="codexLogin"]').count(), 1)
        self.assertEqual(self.page.locator('dialog [data-action^="connect:"]').count(), 0)


class HelpTests(PageCase):
    def test_the_codex_command_can_be_copied(self):
        self.open("help")
        self.page.locator(".help-topic summary", has_text="ติดตั้ง Codex").click()
        self.assertIn("codex/install.ps1", self.page.locator(".help-command code").inner_text())
        self.page.evaluate("Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>{window.copied=t}}})")
        self.click("helpCopy")
        self.until_js("window.copied===document.querySelector('.help-command code').textContent")


class EveryPageTests(PageCase):
    def test_every_page_opens_and_every_button_has_a_name(self):
        self.job(stage="done")
        self.open()
        sections = {"home": ["setup"], "input": [], "phones": [],
                    "flow": ["products", "clips", "library", "templates"],
                    "dashboard": ["queue", "history"], "settings": ["help"]}
        for parent, children in sections.items():
            for key in [parent, *children]:
                if parent == "settings":
                    self.page.locator('.school-tools [data-action="settings"]').click()
                else:
                    self.page.locator(f'nav [data-action="tab:{parent}"]').click()
                if key != parent:
                    if parent == "flow":
                        self.page.locator('[data-action="flowTools"]').click()
                        self.page.locator(f'dialog [data-action="tab:{key}"]').click()
                    else:
                        self.page.locator(f'main [data-action="tab:{key}"]').first.click()
                self.page.wait_for_url(f"**/#{key}", timeout=WAIT)
                self.page.wait_for_timeout(150)
                if parent == "settings":
                    self.assertEqual(self.page.locator(".school-tools .active").count(), 1, key)
                else:
                    active = self.page.locator("nav .active")
                    self.assertEqual(active.get_attribute("data-action"), "tab:" + parent, key)
                    self.assertEqual(active.get_attribute("aria-current"), "page" if key == parent else "true", key)
                self.check_page(key)

    def check_page(self, key):
        self.assertTrue(self.page.locator("main h1").count(), key)
        nameless = self.page.locator("main button, main select, main input:not([hidden])").evaluate_all(
            "list=>list.filter(b=>b.offsetParent&&!(b.textContent||'').trim()&&!b.getAttribute('aria-label')&&!b.labels?.length"
            "&&!b.title).map(b=>b.outerHTML.slice(0,120))")
        self.assertEqual(nameless, [], key)


if __name__ == "__main__":
    unittest.main()
