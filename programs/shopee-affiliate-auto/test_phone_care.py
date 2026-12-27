"""What a run leaves on a phone, room for the clip, and settling an unclear press. FakeShopee plays the phone."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from phones import adb as adb_mod
from phones import care, discovery, ime, journal, media, publish
from phones.discovery import MB
from phones.input import Device, PhoneGone, gone_reason
from phones.publish import confirm_press, forget_press
from test_phone_publish import SERIAL, STATE, TASK, URL, FakeShopee, PublishCase, task

CLIP = media.clip_name(TASK)
OTHER, MINE = media.clip_name("c" * 32), "sa_holiday.mp4"      # ours from long ago, and a person's odd name
DAY = 86400


class CareCase(PublishCase):
    def setUp(self):
        super().setUp()
        self.wall = 1_800_000_000.0
        self.publisher.wall = lambda: self.wall
        self.adb = adb_mod.Adb(exe="adb.exe", runner=self.fake)
        self.book = care.Book(self.root, SERIAL, lambda: self.wall)

    def put(self, name):
        self.fake.rows.insert(0, dict(name=name, data="/storage/emulated/0/DCIM/Camera/" + name, duration=1000,
                                      added=1, modified=1, taken=None))

    def look_after(self):
        return care.look_after(self.root, self.adb, self.locks, SERIAL, lambda: self.wall)

    def refused(self, t=None):
        with self.assertRaises(publish.Refused) as caught:
            self.run_task(t)
        self.assert_nothing_sent()
        return caught.exception


class LeftoverTests(CareCase):
    def test_a_draft_keeps_its_clip_a_week_and_a_post_half_an_hour(self):
        for intent, keep in (("draft", 7 * DAY), ("publish", 1800)):
            with self.subTest(intent):
                self.run_task(task(intent))
                start = self.wall
                self.wall = start + keep - 1
                self.look_after()
                self.assertIn(CLIP, self.fake.files())
                self.wall = start + keep
                self.assertEqual(self.look_after(), [CLIP])
                self.assertNotIn(CLIP, self.fake.files())
                self.assertEqual(self.book.read()["clips"], {})

    def test_a_run_that_stops_takes_its_clip_back_off_the_phone(self):
        self.fake.drop_card = True
        self.refused()
        self.assertNotIn(CLIP, self.fake.files())
        self.assertEqual(self.book.read()["clips"], {})

    def test_an_unplugged_phone_is_cleaned_when_it_is_back(self):
        self.fake.settings["window_animation_scale"] = "0.5"
        self.fake.unplug_when = lambda c: c.startswith("input text ")
        self.refused()
        self.assertIn(CLIP, self.fake.files())
        self.fake.plugged, self.fake.unplug_when = True, None
        self.assertEqual(self.look_after(), [CLIP])
        self.assertEqual(self.fake.settings["window_animation_scale"], "0.5")
        self.assertEqual(self.book.read()["settings"], [])
        self.fake.calls.clear()
        self.assertEqual(self.look_after(), [])
        self.assertEqual(self.fake.calls, [], "nothing left to do: the phone is not asked")

    def test_a_setting_that_cannot_be_read_is_not_touched(self):
        answer = self.fake.answer
        self.fake.answer = lambda argv: self.fake.done(err="denied", rc=1) \
            if "settings get global window_animation_scale" in " ".join(argv) else answer(argv)
        self.run_task()
        self.assertFalse([c for c in self.fake.calls if "window_animation_scale" in c and "get" not in c])
        self.assertTrue([c for c in self.fake.calls if "settings put global animator_duration_scale" in c])

    def test_an_unclear_send_keeps_the_clip_for_a_person_to_look_into(self):
        self.fake.stay_after_send = True
        with self.assertRaises(publish.Unsure):
            self.run_task()
        self.wall += 6 * DAY
        self.look_after()
        self.assertIn(CLIP, self.fake.files())
        self.wall += DAY
        self.assertEqual(self.look_after(), [CLIP])

    def test_only_old_files_with_our_exact_name_are_ever_removed(self):
        for name in (OTHER, MINE, "VID_trip.mp4"):
            self.put(name)
        self.fake.old = [OTHER, MINE, "VID_trip.mp4", "../sa_" + "c" * 32 + ".mp4"]
        self.assertEqual(self.look_after(), [OTHER])
        self.assertEqual(sorted(self.fake.files()), sorted([MINE, "VID_trip.mp4", "VID_old.mp4"]))
        with self.assertRaises(ValueError):
            media.remove(Device(self.adb, SERIAL), MINE)

    def test_a_phone_in_use_is_left_alone(self):
        self.put(OTHER)
        self.fake.old = [OTHER]
        with self.locks.take(SERIAL):
            self.assertIsNone(self.look_after(), "not looked at, which is not the same as nothing to do")
        self.assertEqual(self.fake.calls, [])

    def test_a_damaged_book_is_an_empty_one(self):
        self.book.path.parent.mkdir(parents=True)
        self.book.path.write_text('{"clips": {"VID_trip.mp4": {"at": 0}, "' + OTHER + '": {"at": "x"}}, '
                                  '"settings": [["a"]], "keyboard": "a; rm -rf /"}', "utf-8")
        self.assertEqual(self.book.read(), dict(clips={}, settings=[], keyboard="", looked=0))
        self.book.path.write_text("{trunc", "utf-8")
        self.assertEqual(self.book.expired(), [])


    def test_a_clip_a_draft_still_needs_outlives_a_later_run_of_the_same_task(self):
        self.run_task()
        drafted = self.wall
        self.wall += DAY
        self.fake.drop_card = True
        with self.assertRaises(publish.Refused):
            self.run_task(task("publish"))
        self.assertIn(CLIP, self.fake.files(), "this run sent nothing, but the draft may still need the clip")
        self.fake.drop_card = False
        self.run_task(task("publish"))
        self.wall += DAY
        self.assertEqual(self.look_after(), [])
        self.wall = drafted + 7 * DAY
        self.assertEqual(self.look_after(), [CLIP])


class RestoreTests(CareCase):
    MINE = "com.touchtype.swiftkey/com.touchtype.KeyboardService"

    def setUp(self):
        super().setUp()
        self.fake.ime = self.MINE
        self.answer = self.fake.answer

    def refuse(self, words, err="", rc=255):
        self.fake.answer = lambda argv: self.fake.done(err=err, rc=rc) if words in " ".join(argv) else self.answer(argv)

    def test_a_cable_pulled_while_typing_thai_still_gives_the_persons_own_keyboard_back(self):
        self.fake.unplug_when = lambda c: c.startswith("am broadcast -a net.triplegen")
        self.refused()
        self.assertNotEqual(self.fake.ime, self.MINE)
        self.assertEqual(self.book.read()["keyboard"], self.MINE)
        self.fake.plugged, self.fake.unplug_when = True, None
        self.look_after()
        self.assertEqual(self.fake.ime, self.MINE)
        self.assertEqual(self.book.read()["keyboard"], "")

    def test_the_next_run_gives_it_back_too(self):
        self.fake.unplug_when = lambda c: c.startswith("am broadcast -a net.triplegen")
        self.refused()
        self.fake.plugged, self.fake.unplug_when = True, None
        self.run_task()
        self.assertEqual((self.fake.sent, self.fake.ime, self.book.read()["keyboard"]), (["draft"], self.MINE, ""))

    def test_a_keyboard_the_person_chose_since_is_left_alone(self):
        self.book.save(keyboard=self.MINE)
        self.fake.ime = "com.another/.Keyboard"
        self.look_after()
        self.assertEqual((self.fake.ime, self.book.read()["keyboard"]), ("com.another/.Keyboard", ""))

    def test_a_restore_the_phone_did_not_take_is_tried_again_and_never_ticked_off(self):
        self.fake.settings["window_animation_scale"] = "0.5"
        for intent, err in (("draft", ""), ("publish", "closed")):
            with self.subTest(err=err):
                self.refuse("settings put global window_animation_scale 0.5", err)
                self.run_task(task(intent))
                self.assertIn(["global", "window_animation_scale", "0.5"], self.book.read()["settings"])
                self.fake.answer = self.answer
                self.look_after()
                self.assertEqual((self.fake.settings["window_animation_scale"], self.book.read()["settings"]), ("0.5", []))

    def test_a_keyboard_the_phone_would_not_switch_is_tried_again(self):
        self.book.save(keyboard=self.MINE)
        self.fake.ime = ime.IME_ID
        self.refuse("ime ")
        self.look_after()
        self.assertEqual(self.book.read()["keyboard"], self.MINE)
        self.fake.answer = self.answer
        self.look_after()
        self.assertEqual((self.fake.ime, self.book.read()["keyboard"]), (self.MINE, ""))

    def test_everything_is_put_back_even_when_the_note_could_not_be_saved(self):
        self.fake.settings["window_animation_scale"] = "0.5"
        with patch.object(care.Book, "save", lambda *a, **k: None):
            self.run_task()
        self.assertEqual((self.fake.settings["window_animation_scale"], self.fake.ime), ("0.5", self.MINE))


class RoomTests(CareCase):
    def test_a_full_phone_is_refused_before_a_byte_is_sent_with_the_size_needed(self):
        self.fake.p["free"] = 120 * MB
        found = self.refused()
        self.assertEqual((found.kind, found.wait), ("phone", False))
        self.assertIn("ต้องใช้ 300 MB แต่เหลือ 120 MB", str(found))
        self.assertFalse(any(c.startswith("push") for c in self.fake.calls))

    def test_the_size_of_the_clip_counts(self):
        self.assertEqual(media.space_problem(1000 * MB, 100 * MB), "")
        self.assertIn("1.3 GB", media.space_problem(1000 * MB, 500 * MB))
        self.assertEqual(media.space_problem(None, 100 * MB), "", "a phone that does not say is not refused")

    def test_room_that_runs_out_while_sending(self):
        self.fake.full = True
        found = self.refused()
        self.assertEqual(found.kind, "phone")
        self.assertIn("เต็มระหว่างส่งคลิป", str(found))


class PhoneStateTests(CareCase):
    def test_adb_that_does_not_answer_is_waited_for_and_not_a_failed_try(self):
        self.fake.answer = lambda argv: self.fake.done(err="error: protocol fault", rc=1)
        found = self.refused()
        self.assertEqual((found.kind, found.wait), ("technical", True))

    def test_no_adb_waits_with_what_to_install(self):
        self.publisher.adb = adb_mod.Adb(folder=self.root / "none")
        found = self.refused()
        self.assertEqual((found.kind, found.wait), ("phone", True))
        self.assertIn("ไฟล์ติดตั้ง", str(found))

    def test_two_phones_with_one_serial_are_never_guessed_between(self):
        listed = self.fake.listed
        self.fake.listed = lambda: listed() + "\n" + listed()
        found = self.refused()
        self.assertEqual((found.state, found.wait), ("same_serial", True))
        self.assertEqual(self.fake.device_calls(), [])

    def test_locked_and_asleep_are_told_apart(self):
        for state, words in (("locked", "ล็อกอยู่"), ("asleep", "จอมือถือดับอยู่")):
            self.fake.p.update(locked=False, asleep=False)
            self.fake.p[state] = True
            found = self.refused()
            self.assertEqual(found.state, state)
            self.assertIn(words, str(found))


class SettleTests(CareCase):
    def unclear(self, intent="publish"):
        self.fake.stay_after_send = True
        with self.assertRaises(publish.Unsure):
            self.run_task(task(intent))
        self.fake.stay_after_send = False

    def folder(self):
        return self.root / "tasks" / TASK / "phone"

    def aside(self, stem):
        return sorted(self.folder().glob(f"{stem}.set-aside-*.json"))

    def test_no_post_allows_one_fresh_send_and_keeps_the_old_record(self):
        self.unclear()
        old = self.journal()["post"]
        shots = {p.name: p.read_bytes() for p in (self.root / "tasks" / TASK).glob("phone-*.png")}
        for name in shots:
            (self.root / "tasks" / TASK / name).write_bytes(b"first " + name.encode())
        self.assertTrue(forget_press(self.root, TASK, "publish"))
        self.assertEqual(self.journal(), {})
        self.assertEqual(json.loads(self.aside("journal")[0].read_text("utf-8"))["post"], old)
        self.assertIn("กดปุ่มแล้ว 1 ครั้ง", self.aside("run")[0].read_text("utf-8"))
        self.assertEqual(self.run_task(task("publish"))["state"], "done")
        self.assertEqual(self.fake.sent, ["post", "post"])
        for name in shots:
            self.assertEqual((self.root / "tasks" / TASK / name).read_bytes(), b"first " + name.encode(),
                             "the pictures of the first press are still there")
        self.run_task(task("publish"))
        self.assertEqual(self.fake.sent, ["post", "post"], "one fresh send, not more")

    def test_only_the_kind_that_was_asked_about_is_forgotten(self):
        self.run_task()
        self.unclear()
        forget_press(self.root, TASK, "publish")
        self.assertEqual(self.journal()["draft"]["phase"], "sent")
        self.assertNotIn("post", self.journal())

    def test_nothing_pressed_is_nothing_to_forget(self):
        self.assertFalse(forget_press(self.root, TASK, "publish"))
        self.assertFalse((self.folder() / "journal.json").exists())

    def test_a_send_the_program_saw_is_never_opened_again(self):
        self.run_task(task("publish"))
        with self.assertRaisesRegex(ValueError, "กันโพสต์ซ้ำ"):
            forget_press(self.root, TASK, "publish")
        self.assertEqual(self.journal()["post"]["phase"], "sent")

    def test_a_journal_nobody_can_read_is_set_aside_as_it_is(self):
        self.folder().mkdir(parents=True)
        (self.folder() / "journal.json").write_text("{trunc", "utf-8")
        self.assertTrue(forget_press(self.root, TASK, "draft"))
        self.assertEqual(self.aside("journal")[0].read_text("utf-8"), "{trunc")
        self.assertEqual(self.run_task()["state"], "draft")

    def test_posted_gives_a_receipt_marked_as_a_persons_word_and_nothing_is_sent_again(self):
        self.unclear()
        receipt = confirm_press(self.root, TASK, "publish")
        self.assertEqual((receipt["kind"], receipt["confirmedBy"], receipt["phone"], receipt["clip"]),
                         ("post", "person", SERIAL[-4:], CLIP))
        self.assertTrue(receipt["confirmedAt"] and receipt["at"] and receipt["evidence"])
        self.assertEqual(confirm_press(self.root, TASK, "publish"), receipt, "asked twice, answered the same")
        self.fake.calls.clear()
        self.assertEqual(self.run_task(task("publish")), dict(state="done", receipt=receipt, url=""))
        self.assertEqual(self.fake.calls, [])

    def test_what_the_program_saw_itself_stays_its_own_receipt(self):
        seen = self.run_task(task("publish"))["receipt"]
        self.assertEqual(confirm_press(self.root, TASK, "publish"), seen)
        self.assertNotIn("confirmedBy", seen)

    def test_posted_is_refused_for_something_never_pressed(self):
        with self.assertRaisesRegex(ValueError, "ไม่เคยกดส่ง"):
            confirm_press(self.root, TASK, "publish")
        self.unclear("draft")
        with self.assertRaises(ValueError):
            confirm_press(self.root, TASK, "publish")

    def test_neither_answer_is_taken_while_the_phone_is_at_it(self):
        half, go = threading.Event(), threading.Event()
        self.fake.on_push = lambda: (half.set(), go.wait(10))
        thread = threading.Thread(target=self.publisher.run, args=(task(), STATE, {}))
        thread.start()
        self.assertTrue(half.wait(10))
        for settle in (forget_press, confirm_press):
            with self.assertRaisesRegex(ValueError, "กำลังทำงานนี้อยู่"):
                settle(self.root, TASK, "draft")
        go.set()
        thread.join(10)
        self.assertEqual(self.fake.sent, ["draft"])
        self.assertEqual(confirm_press(self.root, TASK, "draft")["kind"], "draft")

    def test_a_made_up_task_id_reaches_no_file(self):
        for settle in (forget_press, confirm_press):
            with self.assertRaises(ValueError):
                settle(self.root, "../../x", "draft")
        self.assertEqual(journal.kept_shots(Path(self.root) / "none"), set())


class ReadingTests(unittest.TestCase):
    def test_adbs_words_for_a_phone_that_left(self):
        for err in ("error: device '…CT10' not found", "adb: error: failed to get feature set: device '…CT10' not found",
                    "adb: error: failed to copy 'a' to 'b': couldn't read from device", "error: closed"):
            self.assertTrue(gone_reason(1, err), err)
            self.assertEqual(gone_reason(0, err), "")
        for err in ("adb: error: failed to copy: No space left on device", "/system/bin/sh: foo: not found", ""):
            self.assertEqual(gone_reason(1, err), "")

    def test_what_adb_says_never_carries_a_whole_serial(self):
        adb = adb_mod.Adb(exe="adb.exe", runner=lambda argv, **k: FakeShopee.done(err=f"error: device '{argv[4]}' not found", rc=1))
        with self.assertRaises(PhoneGone) as caught:
            Device(adb, "R5CT10ABCDE").shell("true")
        self.assertNotIn("R5CT10ABCDE", str(caught.exception))
        self.assertIn("…BCDE", str(caught.exception))
        with self.assertRaises(adb_mod.AdbError) as caught:
            adb.screencap("R5CT10ABCDE")
        self.assertNotIn("R5CT10ABCDE", str(caught.exception))

    def test_free_space_new_old_and_silent(self):
        self.assertEqual(discovery.parse_free("Filesystem 1K-blocks Used Available Use% Mounted on\n"
                                              "/dev/fuse 112000000 55000000 57000000 50% /storage/emulated"), 57000000 * 1024)
        self.assertEqual(discovery.parse_free("Filesystem  Size  Used  Free  Blksize\n/sdcard  12.1G  8.0G  4.5G  4096"),
                         int(4.5 * (1 << 30)))
        self.assertIsNone(discovery.parse_free("df: /sdcard: Permission denied"))

    def test_battery_and_awake(self):
        self.assertEqual(discovery.parse_battery("  USB powered: true\n  status: 2\n  level: 9"), (9, True))
        self.assertEqual(discovery.parse_battery("  USB powered: false\n  status: 3\n  level: 60"), (60, False))
        self.assertEqual(discovery.parse_battery(""), (None, False))
        self.assertEqual([discovery.awake_check(v)["status"] for v in ("2", "3", "15", "0", "1", "null", None)],
                         ["pass", "pass", "pass", "warn", "warn", "unknown", "unknown"])

    def test_every_check_that_fails_or_warns_says_what_to_do(self):
        out = "@@props\n@@lock\nmShowingLockscreen=true\n@@wake\n@@shopee\n@@ime\n@@helper\n@@storage\n" \
              "/dev/fuse 100 50 50 50% /\n@@battery\nlevel: 3\n@@awake\n0\n@@end"
        _, checks, away = discovery.read_probe(out)
        self.assertEqual(away, "locked")
        self.assertEqual({c["key"]: c["status"] for c in checks},
                         dict(screen="fail", shopeeApp="fail", shopeeLogin="unknown", thai="fail", storage="fail",
                              battery="warn", awake="warn"))
        for item in checks:
            self.assertTrue(item["status"] == "unknown" or item["fix"], item)


class PureTests(unittest.TestCase):
    def test_product_url_needs_both_ids(self):
        self.assertEqual(publish.product_url(dict(shopId="123456", itemId="987654321")), URL)
        self.assertEqual(publish.product_url(dict(shopId="", itemId="987654321")), "")
        self.assertEqual(publish.product_url(dict(shopId="12a", itemId="987")), "")

    def test_a_clip_outside_the_task_folder_is_not_used(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "secret.mp4").write_bytes(b"x")
            t = task(video=dict(file="../../secret.mp4"))
            with self.assertRaises(publish.Refused):
                publish.job_from(t, STATE, root)

    def test_the_gate(self):
        name = media.clip_name(TASK)
        mine = dict(name=name, data="/storage/emulated/0/DCIM/Camera/" + name, duration=15000,
                    date_added=20, date_modified=20, datetaken=None)
        cam = dict(name="VID.mp4", data="/storage/emulated/0/DCIM/Camera/VID.mp4", duration=1000,
                   date_added=10, date_modified=10, datetaken=99999)
        self.assertTrue(media.clip_gate([cam, mine], name)["ok"])
        self.assertTrue(media.clip_gate([cam, dict(mine, duration=None)], name)["wait"])
        newer = dict(cam, date_modified=30)
        self.assertFalse(media.clip_gate([newer, mine], name)["ok"])
        self.assertFalse(media.clip_gate([dict(name=None), mine], name)["ok"])

    def test_tile_lengths(self):
        self.assertTrue(publish.tile_is_the_clip("00:16", 15.0))
        self.assertFalse(publish.tile_is_the_clip("00:00", 0.0))
        self.assertFalse(publish.tile_is_the_clip("", 15.0))

    def test_the_keyboard_install_needs_a_person_and_the_pinned_file(self):
        device = type("D", (), {"serial": SERIAL, "run": lambda *a, **k: (0, "Success", "")})()
        with self.assertRaises(ime.ImeError):
            ime.install(device, approved=None)
        with tempfile.TemporaryDirectory() as temp:
            fake_apk = Path(temp) / "tb-ime.apk"
            fake_apk.write_bytes(b"not the reviewed build")
            with self.assertRaises(ime.ImeError):
                ime.install(device, ime.Approval(SERIAL, "person"), path=fake_apk)


if __name__ == "__main__":
    unittest.main()
