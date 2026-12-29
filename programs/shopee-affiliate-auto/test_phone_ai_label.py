"""Offline Shopee Video disclosure checks. All UI dumps, taps and PNGs come from FakeShopee."""
from functools import lru_cache
from io import BytesIO
import json
import subprocess
import unittest

from PIL import Image, ImageDraw

from phones import ai_label, publish, screen_reader, ui
from phones.adb import Adb
from test_phone_publish import CAPTION, STATE, TASK, FakeShopee, PublishCase, node, task


# The switch is a custom View, not marked clickable or checked. Its plugin number changes.
PLUGIN = "com.shopee.th.dfpluginshopee22:id/"
BOX = (909, 1288, 1036, 1360)
TITLE = node("ครีเอเตอร์เพิ่มป้ายกำกับ AI ไปยังเนื้อหานี้", rid=PLUGIN + "tv_ai_generated_title",
             box=(45, 1190, 864, 1250))
POST = node("โพสต์", box=(560, 2200, 1040, 2300))
DRAFT = node("แบบร่าง", box=(40, 2200, 500, 2300))
OFF, ON = "#bfbfbf", "#13b779"


def toggle(box=BOX, **kw):
    xml = node(cls="android.view.View", rid=PLUGIN + "ai_generated_toggle", box=box, **kw)
    return xml.replace('clickable="true"', 'clickable="false"')


@lru_cache(maxsize=8)
def screen(colour):
    image = Image.new("RGB", (1080, 2400), "white")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(BOX, radius=36, fill=colour)
    x = BOX[2] - 36 if colour == ON else BOX[0] + 36
    draw.ellipse((x - 30, 1294, x + 30, 1354), fill="white")
    buf = BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


class SwitchTests(unittest.TestCase):
    def test_measures_only_the_switch(self):
        self.assertIs(ai_label.state(screen(OFF), BOX), False)
        self.assertIs(ai_label.state(screen(ON), BOX), True)
        for colour in ("#9aabb2", "#ff3300"):
            with self.subTest(colour=colour):
                self.assertIsNone(ai_label.state(screen(colour), BOX))

    def test_invalid_images_and_clipped_or_implausible_bounds_are_unknown(self):
        self.assertIsNone(ai_label.state(b"not an image", BOX))
        blocked = BytesIO()
        Image.new("RGB", (1080, 2400), "black").save(blocked, "PNG")
        self.assertIsNone(ai_label.state(blocked.getvalue(), BOX))
        for bounds in ((-4, 0, 12, 10), (1030, 0, 1150, 60), (0, 0, 1080, 100),
                       (20, 20, 22, 21), (20, 20, 30, 40)):
            with self.subTest(bounds=bounds):
                self.assertIsNone(ai_label.state(screen(ON), bounds))

    def test_disabled_and_wrapper_nodes_do_not_displace_the_real_switch(self):
        dead = toggle((40, 400, 70, 420)).replace('enabled="true"', 'enabled="false"')
        wrapper = toggle((860, 1200, 1080, 1430))
        nodes = ui.parse_nodes(POST + TITLE + dead + wrapper + toggle())
        self.assertEqual(ai_label.switch_on_page(nodes).bounds, BOX)

    def test_wrong_or_ambiguous_switch_and_obscured_screen_are_rejected(self):
        for xml in (POST + toggle(), TITLE + toggle(), POST + TITLE + toggle(pkg="com.android.systemui"),
                    POST + TITLE + toggle().replace("ai_generated_toggle", "not_ai_generated_toggle"),
                    POST + TITLE + toggle() + toggle((900, 1600, 1030, 1670)),
                    POST + TITLE + toggle() + node("ตกลง"), POST + TITLE + toggle() + node("Done"),
                    POST + TITLE + toggle() + node("ยืนยัน")):
            with self.subTest(xml=xml):
                self.assertIsNone(ai_label.switch_on_page(ui.parse_nodes(xml)))

    def test_never_press_inside_or_just_above_either_send_button(self):
        for button, x in ((POST, 860), (DRAFT, 120)):
            for y in (2210, 2100):
                with self.subTest(button=button, y=y):
                    nodes = ui.parse_nodes(button + TITLE + toggle((x, y, x + 130, y + 72)))
                    self.assertIsNone(ai_label.switch_on_page(nodes))


class DisclosureShopee(FakeShopee):
    colour = OFF
    stuck = False
    missing = False
    full_only = False
    full_tree = False
    focus_lost_at = None
    after_picture = None
    pictures = presses = 0

    def nodes(self):
        rows = super().nodes()
        if self.screen == "publish":
            rows.append((TITLE, None))
            if not self.missing and (not self.full_only or self.full_tree):
                rows.append((toggle(), "switch"))
        return rows

    def on_switch(self):
        assert self.attached and self.caption == CAPTION and self.mode != "caption"
        self.presses += 1
        if not self.stuck:
            self.colour = ON if self.colour == OFF else OFF

    def shell(self, cmd):
        if cmd.startswith("sha256sum " + screen_reader.REMOTE_JAR):
            return self.done(screen_reader.SHA256 + "  " + screen_reader.REMOTE_JAR + "\nTBUIA=1")
        if "app_process /system/bin " + screen_reader.MAIN in cmd:
            self.full_tree = "--compressed false" in cmd
            return self.done("TBTYPE OK dumped=" + publish.REMOTE_DUMP + " via=windows")
        if cmd.startswith("uiautomator dump"):
            self.full_tree = False
        if (cmd.startswith("dumpsys window |") and self.screen == "publish" and self.attached
                and self.pictures == self.focus_lost_at):
            return self.done("mCurrentFocus=Window{1a2b u0 NotificationShade}")
        return super().shell(cmd)

    def answer(self, argv):
        if argv[-3:] == ["exec-out", "screencap", "-p"] and self.screen == "publish":
            self.pictures += 1
            png = screen(self.colour)
            if self.after_picture:
                self.after_picture(self.pictures)
            return subprocess.CompletedProcess(argv, 0, png, b"")
        return super().answer(argv)


class DisclosurePublishTests(PublishCase):
    def setUp(self):
        super().setUp()
        self.fake = DisclosureShopee()
        self.publisher.adb = Adb(exe="adb.exe", runner=self.fake)
        self.generated = task("publish", video=dict(file="clip.mp4", source="meta"), aiLabel=False)

    def refused(self, reason="AI"):
        with self.assertRaisesRegex(publish.Refused, reason):
            self.run_task(self.generated)
        self.assert_nothing_sent()

    def test_meta_turns_on_once_and_keeps_the_verified_screenshot_and_receipt(self):
        result = self.run_task(self.generated)
        self.assertEqual(result["state"], "done")
        self.assertIs(result["receipt"]["aiLabel"], True)
        self.assertEqual(self.fake.presses, 1)
        self.assertIn("shell input swipe 972 1324 972 1324 150", self.fake.calls)
        folder = self.root / "tasks" / TASK
        evidence = next(name for name in result["evidence"] if name.endswith("before-send.png"))
        self.assertEqual((folder / evidence).read_bytes(), screen(ON))
        steps = json.loads((folder / "phone" / "run.json").read_text("utf-8"))["steps"]
        self.assertTrue(any("AI" in step["step"] and step["ok"] for step in steps))
        self.assertEqual(self.run_task(self.generated)["receipt"], result["receipt"])
        self.assertEqual(self.fake.sent, ["post"])
        self.assertEqual(self.fake.presses, 1)

    def test_manual_copy_of_a_generated_clip_does_not_lose_the_label(self):
        original = dict(id="b" * 32, video=dict(file="clip.mp4", source="meta"))
        queued = task("publish", kind="manual", clip=original["id"], video=dict(file="clip.mp4", source="queue"))
        result = self.publisher.run(queued, dict(STATE, tasks=[original, queued]))
        self.assertIs(result["receipt"]["aiLabel"], True)
        self.assertEqual(self.fake.presses, 1)

    def test_manual_upload_can_request_the_label_on_a_draft(self):
        result = self.run_task(task(kind="manual", video=dict(file="clip.mp4", source="upload"), aiLabel=True))
        self.assertEqual(self.fake.sent, ["draft"])
        self.assertIs(result["receipt"]["aiLabel"], True)
        self.assertEqual(self.fake.presses, 1)

    def test_unmarked_upload_is_left_alone(self):
        self.fake.missing = True
        result = self.run_task(task("publish", kind="manual", video=dict(file="clip.mp4", source="upload")))
        self.assertFalse(result["receipt"].get("aiLabel"))
        self.assertEqual(self.fake.sent, ["post"])
        self.assertEqual(self.fake.presses, 0)

    def test_already_on_never_toggles_off(self):
        self.fake.colour = ON
        self.run_task(self.generated)
        self.assertEqual(self.fake.sent, ["post"])
        self.assertEqual(self.fake.presses, 0)

    def test_a_compressed_tree_missing_the_view_uses_the_full_window_reader(self):
        self.fake.full_only = True
        self.run_task(self.generated)
        self.assertTrue(any("--compressed false" in cmd for cmd in self.fake.calls))
        self.assertEqual(self.fake.sent, ["post"])
        self.assertEqual(self.fake.presses, 1)

    def test_missing_switch_never_guesses_coordinates(self):
        self.fake.missing = True
        self.refused()
        self.assertEqual(self.fake.presses, 0)

    def test_focus_changes_during_the_screenshot(self):
        self.fake.focus_lost_at = 1
        self.refused()
        self.assertEqual(self.fake.presses, 0)

    def test_notification_shade_blocks_the_switch(self):
        self.fake.focus_lost_at = 0
        self.refused()
        self.assertEqual(self.fake.presses, 0)

    def test_unclear_pixels_neither_toggle_nor_post(self):
        self.fake.colour = "#9aabb2"
        self.refused()
        self.assertEqual(self.fake.presses, 0)

    def test_switch_never_lights(self):
        self.fake.stuck = True
        self.refused()
        self.assertEqual(self.fake.presses, 2)

    def test_switch_resets_after_verification(self):
        def reset(n):
            if n == 2:
                self.fake.colour = OFF
        self.fake.after_picture = reset
        self.refused()
        self.assertEqual(self.fake.presses, 1)

    def test_caption_changes_after_verification(self):
        def change(n):
            if n == 2:
                self.fake.caption = "คนละแคปชัน"
        self.fake.after_picture = change
        self.refused("แคปชัน")

    def test_product_disappears_after_verification(self):
        def remove(n):
            if n == 2:
                self.fake.attached.clear()
        self.fake.after_picture = remove
        self.refused("สินค้า")

    def test_cancel_during_verification_does_not_press_the_switch(self):
        with self.assertRaises(publish.Refused) as caught:
            self.publisher.run(self.generated, STATE, still_wanted=lambda: not self.fake.pictures)
        self.assertTrue(caught.exception.withdrawn)
        self.assertEqual(self.fake.presses, 0)
        self.assert_nothing_sent()


if __name__ == "__main__":
    unittest.main()
