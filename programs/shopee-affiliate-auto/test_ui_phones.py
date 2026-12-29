"""The phone page and the honest buttons, in a real Chrome. Temporary data, pretend phones (FakeCli),
no adb process, no internet. Screenshots go to .test-data/screens for a person to look at."""
from pathlib import Path
import tempfile
import threading
import time
import unittest

import shopee_chrome
import simulate
from phones import adb as adb_mod
from phones.discovery import Scanner
from start import build_server
from test_capabilities import Counting
from test_phone_discovery import FakeCli, phone

SHOTS = Path(__file__).resolve().parent / ".test-data" / "screens"
WAIT = 8000
STAY_HERE = "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"      # nothing in a test can reach a real site


def until(page, expression, timeout=WAIT):
    """Wait until ``expression`` is true. Playwright's own wait builds code from text, which the page's policy refuses."""
    stop = time.monotonic() + timeout / 1000
    while not page.evaluate(expression):
        if time.monotonic() > stop:
            raise AssertionError(f"still not true after {timeout} ms: {expression}")
        page.wait_for_timeout(50)


class BrowserCase(unittest.TestCase):
    provider, simulated = Counting, False

    @classmethod
    def setUpClass(cls):
        try:
            path = shopee_chrome.chrome_path()
            from playwright.sync_api import sync_playwright
        except (RuntimeError, ImportError) as exc:
            raise unittest.SkipTest(str(exc))
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(executable_path=path, headless=True, args=[STAY_HERE])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cli = FakeCli()
        scanner = simulate.SimScanner if self.simulated else (
            lambda: Scanner(adb_mod.Adb(exe="adb.exe", runner=self.cli), usb_lister=lambda: []))
        self.server = build_server(0, temp.name, account_factory=simulate.LocalAccount,
                                   provider_factory=self.provider, scanner_factory=scanner)
        self.engine = self.server.engine
        if self.simulated:
            simulate.seed(self.engine)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.page = self.browser.new_page(viewport=dict(width=1280, height=900), locale="th-TH")
        self.addCleanup(self.page.close)
        self.base = f"http://127.0.0.1:{self.server.server_port}/"

    def stop(self, thread):
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.server.phones.close()
        self.engine.close()

    def open(self, hash_=""):
        self.page.goto(self.base + ("#" + hash_ if hash_ else ""))
        self.page.wait_for_selector("nav button", timeout=WAIT)

    def text(self, value, within="main"):
        self.page.locator(within).get_by_text(value).first.wait_for(timeout=WAIT)

    def scan(self):
        self.page.locator('[data-action="phoneScan"]').click()

    def shot(self, name):
        SHOTS.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(SHOTS / name), full_page=True)

    def play(self, seconds):
        """The page's own timers run through this many seconds at once, and what they asked for is answered."""
        self.page.clock.run_for(seconds * 1000)
        self.page.evaluate("fetch('/api/state').then(r => r.json())")
        # request_scan assigns and starts the thread under this guard. Wait for
        # that pair to finish, then release the guard before joining the worker.
        with self.server.phones.guard:
            thread = self.server.phones.thread
        if thread:
            thread.join(5)

    def until(self, true, what):
        """The page's clock goes on, a little at a time, until it happened."""
        for _ in range(40):
            if true():
                return
            self.play(1)
        self.fail(what)

    def cards(self):
        return self.page.locator(".phone-card")

    def button(self, label):
        return self.page.locator("dialog button", has_text=label)


class PhonePageTests(BrowserCase):
    def test_five_main_tabs_fit_without_scrolling(self):
        self.open()
        nav = self.page.locator("nav")
        self.assertEqual(nav.locator("button").all_inner_texts(), ["หน้าแรก", "บัญชี", "มือถือ", "Flow", "Dashboard"])
        self.text("รุ่นนี้ทำอะไรได้แล้ว")
        for width in (1366, 800, 390):
            self.page.set_viewport_size({"width": width, "height": 800})
            self.assertTrue(nav.evaluate("n=>n.scrollWidth<=n.clientWidth"), width)

    def test_no_phone_says_what_to_do_and_shows_nothing_ready(self):
        self.open("phones")
        self.text("ยังไม่พบมือถือ")
        self.assertEqual(self.cards().count(), 0)
        self.assertGreater(self.page.locator("#phoneBrand option").count(), 10)
        self.page.select_option("#phoneBrand", "xiaomi")
        self.text("Additional settings")
        self.shot("phones-empty.png")

    def test_waiting_for_allow_then_name_unplug_and_plug_back_in(self):
        self.cli.phones["c41d0b66"] = phone(state="unauthorized")
        self.open("phones")
        self.text("รออนุญาตบนมือถือ")
        self.assertEqual(self.page.get_by_text("ตั้งชื่อและใช้เครื่องนี้").count(), 0)
        self.cli.phones["c41d0b66"] = phone()
        self.scan()
        self.page.get_by_text("ตั้งชื่อและใช้เครื่องนี้").click(timeout=WAIT)
        self.page.fill("#phoneNameInput", "เครื่องโปรโมท 1")
        self.page.locator('[data-action^="phoneNameSave:"]').click()
        self.text("เครื่องโปรโมท 1", ".phone-card h3")
        self.text("เชื่อมต่อแล้ว", ".phone-card")
        self.text("ยังไม่ได้ตรวจ · การสแกนไม่เปิดแอป Shopee", ".phone-card")
        self.shot("phones-named.png")
        del self.cli.phones["c41d0b66"]
        self.scan()
        self.text("ไม่ได้เสียบสาย", ".phone-card")
        self.assertEqual(self.page.locator(".phone-card h3").inner_text(), "เครื่องโปรโมท 1")
        self.cli.phones["c41d0b66"] = phone()
        self.scan()
        self.text("เชื่อมต่อแล้ว", ".phone-card")
        self.assertEqual(self.cards().count(), 1)

    def test_the_screen_is_only_looked_at_while_it_is_open(self):
        self.page.clock.install()
        self.cli.phones["a"] = phone()
        self.server.phones.scan_now()
        self.server.phones.bind(self.server.phones.token("a"), "ซ้าย")
        self.open("phones")
        self.page.locator('.phone-card [data-action^="phoneScreen:"]').click(timeout=WAIT)
        until(self.page, "document.querySelector('#phoneScreen')?.naturalWidth>0")
        self.text("ดูอย่างเดียว", "dialog")
        def looks():
            return sum("screencap" in c for c in self.cli.sent())
        first = looks()
        self.until(lambda: looks() > first, "it goes on looking while the window is open")
        self.page.locator('dialog [data-action="close"]').first.click()
        self.play(0)            # a picture already asked for
        taken = looks()
        self.play(10)
        self.assertEqual(looks(), taken, "stops when the window closes")

    def test_scanning_stops_when_the_page_is_left(self):
        def scans():
            return self.cli.sent().count("devices -l")
        self.page.clock.install()
        self.open("phones")
        self.until(lambda: scans() >= 2, "it goes on scanning while the page is open")
        self.page.locator('nav [data-action="tab:dashboard"]').click()
        self.play(0)
        before = scans()
        self.play(20)
        self.assertEqual(scans(), before)

    def test_each_card_says_what_is_wrong_and_what_to_do_and_the_computer_is_checked_too(self):
        self.cli.phones["AAA1"] = phone(shopee=False, free=200 << 20, battery=9, awake="0", helper=True)
        self.cli.phones["BBB2"] = phone(asleep=True)
        self.open("phones")
        self.text("ยังส่งคลิปไม่ได้ · ต้องแก้ 2 ข้อด้านล่าง", ".phone-card")
        for words in ("ติดตั้งแอป Shopee จาก Play Store", "เหลือ 200 MB", "อย่างน้อย 2 GB", "9% · กำลังชาร์จ · แบตต่ำมาก",
                      "Stay awake", "กดปุ่มเปิดจอแล้วปลดล็อก", "มีรุ่นเดียวกันมากกว่า 1 เครื่อง ดูเลขท้าย …AAA1"):
            self.text(words, ".phone-card")
        self.assertEqual(self.page.locator(".phone-card .connection-state", has_text="จอดับอยู่").count(), 1)
        lines = self.page.locator("#phoneSelfCheck")
        for words in ("เครื่องมือ ADB ของโปรแกรม", "ตอบปกติ", "พบ 2 เครื่อง ใช้ได้ 1 เครื่อง", "ไฟล์ติดตั้งตัวช่วยพิมพ์ไทย"):
            lines.get_by_text(words).first.wait_for(timeout=WAIT)
        self.shot("phones-checks.png")
        self.cli.devices_timeout = True
        self.scan()
        lines.get_by_text("ถอดสายมือถือแล้วเสียบใหม่").first.wait_for(timeout=WAIT)

    def test_a_phone_whose_serial_changed_can_take_the_place_of_the_old_one(self):
        self.cli.phones["OLD1"] = phone()
        self.server.phones.scan_now()
        account = self.server.phones.bind(self.server.phones.token("OLD1"), "เครื่องโปรโมท")["id"]
        self.cli.phones.clear()
        self.cli.phones["NEW2"] = phone()
        self.open("phones")
        self.page.get_by_text("ตั้งชื่อและใช้เครื่องนี้").click(timeout=WAIT)
        self.page.fill("#phoneNameInput", "เครื่องโปรโมท")
        self.page.select_option("#phoneReplace", account)
        self.page.locator('[data-action^="phoneNameSave:"]').click()
        until(self.page, "document.querySelectorAll('.phone-card').length === 1")
        self.text("เชื่อมต่อแล้ว", ".phone-card")
        saved = [a for a in self.engine.snapshot()["accounts"] if a["service"] == "ph"]
        self.assertEqual([(a["id"], a["serial"]) for a in saved], [(account, "NEW2")])

    def test_narrow_screen_has_no_sideways_scroll(self):
        self.cli.phones["a"] = phone(locked=True)
        self.page.set_viewport_size(dict(width=375, height=800))
        self.open("phones")
        self.text("จอล็อก", ".phone-card")
        width = self.page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
        self.assertLessEqual(width[0], width[1])
        self.shot("phones-375.png")


class HonestButtonTests(BrowserCase):
    def ready_row(self):
        with self.engine.lock:
            s = self.engine.get("state")
            for key in ("sp", "ai", "fb", "yt"):
                s["accounts"].append(dict(id=key * 16, service=key, name=key + " account", connected=True,
                                          pages=[dict(id="p1", name="Page")] if key == "fb" else []))
            s["accounts"].append(dict(id="ph" * 16, service="ph", name="มือถือ (จำลอง)", connected=True, pages=[]))
            self.engine.commit(s)
        import capabilities
        capabilities.retire_unverified(self.engine)
        self.engine.action({"action": "add"})
        row = self.engine.snapshot()["rows"][0]["id"]
        dest = {k: dict(on=True, account=k * 16, page="p1", link="comment") for k in ("fb", "yt")}
        self.engine.action({"action": "row", "id": row, "value": dict(
            sp="sp" * 16, ai="ai" * 16, dest=dest, designs=["authentic"], styles=["x"], productRules=dict(terms="แก้ว"))})
        return row

    def test_the_play_window_offers_only_what_this_build_can_start(self):
        self.ready_row()
        self.open("flow")
        self.page.locator('[data-action^="play:"]').click()
        self.assertTrue(self.button("เริ่ม Flow ใหม่ · ตามตาราง").is_disabled())
        self.assertTrue(self.button("โพสต์และแปะลิงก์จริง").is_disabled())
        self.assertTrue(self.button("ดูสินค้าและลิงก์ 1 ครั้ง").is_enabled())
        self.text("รุ่นนี้ยังสร้างคลิปและโพสต์ไม่ได้", "dialog")
        self.shot("play-window.png")

    def test_the_account_page_tells_signed_in_from_ready(self):
        self.ready_row()
        self.open("input")
        self.assertEqual(self.page.get_by_text("เพิ่มมือถือ").count(), 0)
        self.text("ไปหน้าเชื่อมต่อมือถือ")
        youtube = self.page.locator('[aria-label="บัญชี YouTube"]')
        self.assertTrue(youtube.get_by_text("เพิ่มบัญชี").is_disabled())
        youtube.get_by_text("รุ่นนี้ยังไม่โพสต์ YouTube Shorts").wait_for(timeout=WAIT)
        self.assertEqual(self.page.locator(".connection-state", has_text="เชื่อมแล้ว").count(), 0)
        self.shot("accounts.png")

    def test_a_phone_with_no_real_device_never_shows_in_the_flow_picker(self):
        self.ready_row()
        self.open("flow")
        self.page.locator('[data-action^="dest:"]').click()
        self.page.locator('[data-action="destToggle:ph"]').click()
        options = self.page.locator('[data-dest-account="ph"] option').all_inner_texts()
        self.assertEqual(options, ["เลือกมือถือ"])
        self.text("ยังไม่มีมือถือที่ตั้งชื่อ", "dialog")


class SimulationPageTests(BrowserCase):
    provider, simulated = simulate.SimProvider, True

    def test_simulation_says_so_everywhere(self):
        self.open("phones")
        self.text("โหมดจำลอง · บัญชี มือถือ")
        self.text("ไม่ได้ตรวจอุปกรณ์จริง")
        self.assertEqual(self.page.locator(".mode-banner, .phone-sim").count(), 1)
        self.text("มือถือจำลอง A", ".phone-card")
        passed = self.cards().first.locator(".phone-passed")
        self.assertFalse(passed.locator("ul").is_visible())
        passed.locator("summary").click()
        self.play(6)
        self.assertTrue(passed.locator("ul").is_visible())
        self.assertEqual(self.cli.calls, [], "no adb call at all")


if __name__ == "__main__":
    unittest.main()
