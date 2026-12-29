"""Regression cases ported from Triple Bot's non-idle camera reports. No real device."""
from unittest.mock import patch
import unittest

from phones import publish, screen_reader, ui
from phones.adb import Adb
from test_phone_publish import FakeShopee, PublishCase, node, task


class PlayingShopee(FakeShopee):
    failure = "idle"
    popup = 0
    helper_calls = 0

    def shell(self, cmd):
        if cmd.startswith("sha256sum " + screen_reader.REMOTE_JAR):
            return self.done(screen_reader.SHA256 + "  " + screen_reader.REMOTE_JAR + "\nTBUIA=1")
        if "app_process /system/bin " + screen_reader.MAIN in cmd:
            self.helper_calls += 1
            return self.done("TBTYPE OK dumped=/sdcard/sa_ui.xml via=windows")
        if cmd.startswith("uiautomator dump") and self.screen in ("feed", "camera"):
            return self.done(err="ERROR: could not get idle state" if self.failure == "idle" else "",
                             rc=1 if self.failure == "idle" else 137)
        if cmd == "input keyevent 4" and self.popup:
            self.popup -= 1
            return self.done()
        return super().shell(cmd)

    def nodes(self):
        if self.screen == "feed" and self.popup:
            return [(node("ดูละครสั้น สุดฟิน" if self.popup == 1 else "สั่งซื้อสินค้าเพื่อรับ",
                          box=(100, 500, 980, 1300)), None)]
        return super().nodes()


class ScreenFallbackTests(PublishCase):
    def setUp(self):
        super().setUp()
        self.fake = PlayingShopee()
        self.publisher.adb = Adb(exe="adb.exe", runner=self.fake)

    def test_non_idle_feed_and_camera_reach_post_once(self):
        result = self.run_task(task(intent="publish"))
        self.assertEqual(result["state"], "done")
        self.assertEqual(self.fake.sent, ["post"])
        self.assertGreaterEqual(self.fake.helper_calls, 2)

    def test_silent_camera_exit_137_uses_window_list(self):
        self.fake.failure = "killed"
        self.assertEqual(self.run_task()["state"], "draft")
        self.assertGreaterEqual(self.fake.helper_calls, 2)

    def test_layered_promos_close_before_create(self):
        self.fake.popup = 2
        self.assertEqual(self.run_task()["state"], "draft")
        self.assertEqual(self.fake.popup, 0)
        self.assertEqual(self.fake.calls.count("shell input keyevent 4"), 2)

    def test_wrong_helper_hash_is_not_run(self):
        with patch.object(screen_reader, "SHA256", "0" * 64):
            self.assertFalse(screen_reader.Reader(None).prepare())

    def test_cancelled_screen_wait_exits_before_reading_phone(self):
        run = publish.Run(None, None, publish.Timings(), lambda _: None, lambda: False)
        with self.assertRaises(publish.Refused) as caught:
            run.wait_for("gallery")
        self.assertTrue(caught.exception.withdrawn)

    def test_gallery_wait_has_a_deadline_even_if_reads_remain(self):
        run = publish.Run(None, None, publish.Timings(), lambda _: None, lambda: True)
        with patch.object(publish.Run, "dump", return_value=[]) as dump, \
                patch.object(publish.time, "monotonic", side_effect=[0, 0, 31]):
            self.assertEqual(run.wait_for("gallery", reads=6, timeout=30), (None, []))
        self.assertEqual(dump.call_count, 1)

    def test_camera_and_post_confirmation_are_not_dismissed_as_promos(self):
        promo = ui.parse_nodes(node("รับรางวัล"))
        for key in ("gallery", "caption_input"):
            selector = ui.SELECTORS[key]
            screen = ui.parse_nodes(node(rid=selector.ids[0]))
            self.assertFalse(ui.promo_on_feed(promo + screen))

    def test_home_checkin_shortcut_is_not_a_popup(self):
        self.assertFalse(ui.promo_on_feed(ui.parse_nodes(node("Check-in"))))
        self.assertTrue(ui.promo_on_feed(ui.parse_nodes(
            node("Check-in", cls="android.app.Dialog"))))


if __name__ == "__main__":
    unittest.main()
