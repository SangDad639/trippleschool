"""Finding phones and reading what each one is ready for. No phone, no adb process, no registry."""
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

import simulate
from phones import adb as adb_mod
from phones import discovery, usb
from phones.discovery import Scanner
from tools import adb_bundle

# Commands a scan must never send. Each one changes the phone, the adb server or another program.
FORBIDDEN = ("install", "uninstall", "kill-server", "reconnect", "ime set", "ime enable", "settings put",
             "am start", "monkey", "input tap", "input swipe", "input text", "svc ", "reboot", "wm ")


def phone(model="Redmi Note 12", state="device", locked=False, denied=False, shopee=True, asleep=False,
          silent=False, helper=False, brand="Redmi", free=20 << 30, battery=80, awake="2"):
    return dict(model=model, state=state, locked=locked, denied=denied, shopee=shopee, asleep=asleep,
                silent=silent, helper=helper, brand=brand, free=free, battery=battery, awake=awake)


class FakeCli:
    """Answers argv the way adb does, for the phones in ``self.phones`` (serial -> phone())."""

    def __init__(self, **phones):
        self.phones = dict(phones)
        self.calls = []
        self.devices_timeout = False
        self.gate = None

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)
        assert argv[1:3] == ["-P", "15037"], argv
        args = argv[3:]
        serial = ""
        if args[:1] == ["-s"]:
            serial, args = args[1], args[2:]
        if args == ["start-server"]:
            return self.done()
        if args == ["devices", "-l"]:
            if self.gate:
                self.gate.wait(5)
            if self.devices_timeout:
                raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
            lines = ["List of devices attached"] + [
                f"{s}  {p['state']} usb:1-1 product:x model:{p['model'].replace(' ', '_')} transport_id:1"
                for s, p in self.phones.items()]
            return self.done("\n".join(lines) + "\n")
        found = self.phones.get(serial)
        if not found or found["state"] != "device":
            return self.done(err=f"error: device '{serial}' not found", rc=1)
        if args[:2] == ["exec-out", "screencap"]:
            return subprocess.CompletedProcess(argv, 0, simulate.png((40, 40, 40)), b"")
        command = args[1]
        if found["silent"]:
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
        if command == "input keyevent KEYCODE_UNKNOWN":
            if found["denied"]:
                return self.done(err="java.lang.SecurityException: Injecting to another application requires "
                                     "INJECT_EVENTS permission", rc=1)
            return self.done()
        if command == discovery.PROBE:
            return self.done(self.probe(found))
        raise AssertionError("unexpected shell command " + command)

    @staticmethod
    def probe(p):
        props = [f"ro.product.marketname={p['model']}", f"ro.product.brand={p['brand']}",
                 "ro.product.model=23021RAAEG", "ro.build.version.release=14"]
        return "\n".join(["@@props", *props, "@@lock", f"mDreamingLockscreen={str(p['locked']).lower()}",
                          "@@wake", "mWakefulness=" + ("Asleep" if p["asleep"] else "Awake"), "@@shopee",
                          *(["package:/data/app/com.shopee.th/base.apk", "    versionName=3.82.58"] if p["shopee"] else []),
                          "@@ime", "com.google.android.inputmethod.latin/.LatinIME", "@@helper",
                          *(["package:/data/app/net.triplegen.tbime/base.apk"] if p["helper"] else []),
                          "@@storage", FakeCli.df(p["free"]), "@@battery", "  AC powered: false", "  USB powered: true",
                          "  status: 2", f"  level: {p['battery']}", "@@awake", p["awake"], "@@end"])

    @staticmethod
    def df(free):
        return ("Filesystem     1K-blocks     Used Available Use% Mounted on\n"
                f"/dev/fuse      112000000 55000000 {free // 1024} 50% /storage/emulated")

    @staticmethod
    def done(out="", err="", rc=0):
        return subprocess.CompletedProcess([], rc, out.encode(), err.encode())

    def sent(self):
        return [" ".join(c[3:]) for c in self.calls]


def scanner(cli, usb_phones=()):
    return Scanner(adb_mod.Adb(exe="adb.exe", runner=cli), usb_lister=lambda: list(usb_phones))


class ParsingTests(unittest.TestCase):
    def test_device_list_skips_banners_and_unsafe_serials(self):
        out = ("* daemon not running; starting now at tcp:15037\n* daemon started successfully\n"
               "List of devices attached\nc41d0b66  unauthorized transport_id:1\n"
               "R58M  device usb:1 product:a model:SM_A536E device:a transport_id:2\n"
               "bad;rm  device\nemulator-5554  no permissions (user in plugdev); see [http://x]\n")
        self.assertEqual(adb_mod.parse_devices(out), [("c41d0b66", "unauthorized", ""),
                                                      ("R58M", "device", "SM A536E"),
                                                      ("emulator-5554", "no permissions", "")])

    def test_the_name_a_person_reads(self):
        self.assertEqual(adb_mod.pick_name({"ro.product.marketname": "Redmi Note 12"}, "23021RAAEG"), "Redmi Note 12")
        self.assertEqual(adb_mod.pick_name({"ro.product.brand": "samsung", "ro.product.model": "SM-A536E"}),
                         "Samsung SM-A536E")
        self.assertEqual(adb_mod.pick_name({}, "Pixel 8"), "Pixel 8")

    def test_lock_markers_across_android_versions(self):
        self.assertTrue(discovery.lock_state("mDreamingLockscreen=false mShowingLockscreen=true"))
        self.assertFalse(discovery.lock_state("isStatusBarKeyguard=false"))
        self.assertIsNone(discovery.lock_state("nothing about the lock"))

    def test_a_phone_that_does_not_say_its_lock_state_is_not_called_unlocked(self):
        facts, checks, locked = discovery.read_probe("@@props\n@@lock\n@@wake\n@@shopee\n@@end")
        screen = next(c for c in checks if c["key"] == "screen")
        self.assertEqual(screen["status"], "unknown")
        self.assertFalse(locked)

    def test_the_shopee_login_is_never_guessed_from_the_app(self):
        _, checks, _ = discovery.read_probe(FakeCli.probe(phone()))
        login = next(c for c in checks if c["key"] == "shopeeLogin")
        self.assertEqual(login["status"], "unknown")
        self.assertIn("ยังไม่ได้ตรวจ", login["text"])


class UsbTests(unittest.TestCase):
    def test_what_counts_as_a_phone(self):
        mtp = usb.classify("ABC", {"CompatibleIDs": ["USB\\MS_COMP_MTP"], "FriendlyName": "@oem.inf;Redmi Note 12"})
        self.assertEqual(mtp, usb.UsbPhone("Redmi Note 12", "ABC", False))
        adb_only = usb.classify("DEF", {"CompatibleIDs": ["USB\\Class_FF&SubClass_42&Prot_01"], "Service": "WINUSB"})
        self.assertTrue(adb_only.has_adb_interface)
        self.assertIsNone(usb.classify("K", {"CompatibleIDs": ["USB\\Class_03"], "FriendlyName": "Keyboard"}))

    def test_a_phone_adb_already_lists_is_not_shown_twice(self):
        phones = [usb.UsbPhone("A", "c41d0b66", True), usb.UsbPhone("B", "7&2f&0&1", False)]
        self.assertEqual(usb.unseen_by_adb(phones, ["C41D0B66"]), [phones[1]])
        self.assertEqual(usb.usb_key("7&2f&0&1"), "usb:7-2f-0-1")


class BinaryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        adb_mod._verified.clear()

    def test_no_adb_says_what_to_install(self):
        result = Scanner(adb_mod.Adb(folder=self.folder)).scan()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "adb_missing")
        self.assertIn("ไฟล์ติดตั้ง", result["fix"])
        self.assertEqual(result["devices"], [])

    def test_an_adb_of_another_build_is_never_run(self):
        (self.folder / "adb.exe").write_bytes(b"some other adb")
        (self.folder / "bundle.json").write_text(json.dumps({"files": adb_bundle.pinned_files()}), "utf-8")
        with self.assertRaises(adb_mod.AdbMissing) as caught:
            adb_mod.find_adb(self.folder)
        self.assertIn("ไม่ตรงรุ่น", str(caught.exception))

    def test_the_installer_refuses_files_that_do_not_match_the_pin(self):
        (self.folder / "src").mkdir()
        for name in adb_bundle.FILES:
            (self.folder / "src" / name).write_bytes(b"x")
        with self.assertRaises(adb_bundle.BundleError):
            adb_bundle.from_folder(self.folder / "src", self.folder / "dest")
        self.assertFalse((self.folder / "dest").exists())

    def test_the_installer_refuses_an_unreviewed_download(self):
        with self.assertRaises(adb_bundle.BundleError):
            adb_bundle.download(self.folder / "dest", fetch=lambda url: b"not the pinned zip")


class ScanTests(unittest.TestCase):
    def state_of(self, result, serial):
        return next(d for d in result["devices"] if d["serial"] == serial)

    def test_no_phone_anywhere_says_what_to_do(self):
        result = scanner(FakeCli()).scan()
        self.assertTrue(result["ok"])
        self.assertEqual(result["devices"], [])
        self.assertIn("ยังไม่พบมือถือ", result["reason"])
        self.assertTrue(result["fix"])

    def test_windows_sees_the_phone_but_adb_does_not(self):
        result = scanner(FakeCli(), [usb.UsbPhone("Redmi Note 12", "c41d0b66", False)]).scan()
        device = result["devices"][0]
        self.assertEqual(device["state"], "no_debug")
        self.assertIn("USB debugging", device["reason"])
        self.assertTrue(device["serial"].startswith("usb:"))
        with_adb = scanner(FakeCli(), [usb.UsbPhone("Redmi", "c41d", True)]).scan()["devices"][0]
        self.assertIn("ADB ยังไม่เห็น", with_adb["reason"])

    def test_waiting_for_allow_on_the_phone(self):
        cli = FakeCli(c41d0b66=phone(state="unauthorized"))
        device = scanner(cli).scan()["devices"][0]
        self.assertEqual(device["state"], "unauthorized")
        self.assertIn("อนุญาต", device["fix"])
        self.assertFalse([c for c in cli.sent() if c.startswith("-s")], "an unauthorized phone is not asked anything")

    def test_offline_and_a_timeout_both_end_with_a_reason(self):
        self.assertEqual(scanner(FakeCli(a=phone(state="offline"))).scan()["devices"][0]["state"], "offline")
        cli = FakeCli(a=phone())
        cli.devices_timeout = True
        result = scanner(cli).scan()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "timeout")
        self.assertTrue(result["reason"] and result["fix"])

    def test_a_ready_phone_and_each_check(self):
        device = scanner(FakeCli(R58M=phone())).scan()["devices"][0]
        self.assertEqual(device["state"], "ready")
        self.assertEqual(device["model"], "Redmi Note 12")
        self.assertEqual(device["brand"], "redmi")
        checks = {c["key"]: c["status"] for c in device["checks"]}
        self.assertEqual(checks, dict(usb="pass", adb="pass", screen="pass", input="pass", shopeeApp="pass",
                                      shopeeLogin="unknown", thai="fail", storage="pass", battery="pass", awake="pass"))

    def test_locked_asleep_untappable_and_no_shopee(self):
        result = scanner(FakeCli(a=phone(locked=True), b=phone(asleep=True), c=phone(denied=True),
                                 d=phone(shopee=False))).scan()
        self.assertEqual([self.state_of(result, s)["state"] for s in "abcd"], ["locked", "locked", "no_input", "ready"])
        app = next(c for c in self.state_of(result, "d")["checks"] if c["key"] == "shopeeApp")
        self.assertEqual(app["status"], "fail")

    def test_one_silent_phone_costs_only_its_own_row(self):
        result = scanner(FakeCli(a=phone(silent=True), b=phone())).scan()
        self.assertEqual(self.state_of(result, "a")["state"], "silent")
        self.assertEqual(self.state_of(result, "b")["state"], "ready")

    def test_two_phones_of_one_model_stay_two_rows(self):
        result = scanner(FakeCli(AAA1=phone(), BBB2=phone())).scan()
        self.assertEqual(sorted(d["serial"] for d in result["devices"]), ["AAA1", "BBB2"])

    def test_a_scan_only_looks(self):
        cli = FakeCli(a=phone(), b=phone(locked=True), c=phone(state="unauthorized"))
        scan = scanner(cli)
        scan.scan()
        scan.scan()
        sent = " | ".join(cli.sent())
        for word in FORBIDDEN:
            self.assertNotIn(word, sent)
        self.assertEqual(sum(c == "start-server" for c in cli.sent()), 1, "the server is started once, never restarted")

    def test_two_scans_asked_at_once_share_one(self):
        cli = FakeCli(a=phone())
        cli.gate = threading.Event()
        scan = scanner(cli)
        answers = []
        threads = [threading.Thread(target=lambda: answers.append(scan.scan())) for _ in range(3)]
        for thread in threads:
            thread.start()
        threading.Event().wait(.2)
        cli.gate.set()
        for thread in threads:
            thread.join(5)
        self.assertEqual(len(answers), 3)
        self.assertEqual(sum(c == "devices -l" for c in cli.sent()), 1)

    def test_locked_and_asleep_say_different_things(self):
        result = scanner(FakeCli(a=phone(locked=True), b=phone(asleep=True))).scan()
        a, b = self.state_of(result, "a"), self.state_of(result, "b")
        self.assertEqual((a["asleep"], b["asleep"]), (False, True))
        self.assertNotEqual(a["reason"], b["reason"])
        self.assertTrue(a["fix"] and b["fix"])

    def test_a_phone_a_post_is_driving_is_asked_nothing(self):
        cli = FakeCli(a=phone(battery=9), b=phone())
        scan = scanner(cli)
        scan.scan()
        cli.calls.clear()
        scan.in_use = lambda serial: serial == "a"
        a = self.state_of(scan.scan(), "a")
        self.assertEqual((a["state"], a["inUse"], a["model"]), ("ready", True, "Redmi Note 12"))
        self.assertEqual({c["key"]: c["status"] for c in a["checks"]}["battery"], "warn", "what was known stays")
        self.assertEqual({c[4] for c in cli.calls if c[3] == "-s"}, {"b"})

    def test_two_phones_with_one_serial_become_one_row_nobody_can_use(self):
        cli = FakeCli(a=phone())
        listed = "List of devices attached\n" + "0123456789ABCDEF  device model:X\n" * 2
        answer = Scanner(adb_mod.Adb(exe="adb.exe", runner=lambda argv, **kw: cli.done(listed)), usb_lister=list).scan()
        self.assertEqual([(d["serial"], d["state"]) for d in answer["devices"]], [("0123456789ABCDEF", "same_serial")])
        self.assertTrue(answer["devices"][0]["reason"] and answer["devices"][0]["fix"])

    def test_a_background_look_does_not_repeat_the_tap_test_until_it_is_needed(self):
        cli = FakeCli(a=phone())
        scan = scanner(cli)

        def taps(look):
            cli.calls.clear()
            look()
            return sum("KEYCODE_UNKNOWN" in c for c in cli.sent())
        self.assertEqual([taps(scan.glance), taps(scan.glance), taps(scan.scan)], [1, 0, 1])
        del cli.phones["a"]
        scan.glance()
        cli.phones["a"] = phone(denied=True)
        self.assertEqual([taps(scan.glance), taps(scan.glance)], [1, 1], "a phone that came back, or cannot, is asked")

    def test_little_room_a_weak_battery_and_a_screen_that_sleeps_do_not_hide_the_phone(self):
        device = scanner(FakeCli(a=phone(free=300 << 20, battery=8, awake="0"))).scan()["devices"][0]
        checks = {c["key"]: c for c in device["checks"]}
        self.assertEqual(device["state"], "ready")
        self.assertEqual([checks[k]["status"] for k in ("storage", "battery", "awake")], ["fail", "warn", "warn"])
        self.assertIn("300 MB", checks["storage"]["text"])

    def test_no_scan_after_close(self):
        cli = FakeCli(a=phone())
        scan = scanner(cli)
        first = scan.scan()
        scan.close()
        cli.calls.clear()
        self.assertIs(scan.scan(), first)
        self.assertEqual(cli.calls, [])

    def test_every_device_command_names_its_phone(self):
        cli = FakeCli(a=phone())
        scanner(cli).scan()
        for argv in cli.calls:
            if argv[3] not in ("start-server", "devices"):
                self.assertEqual(argv[3:5], ["-s", "a"])


if __name__ == "__main__":
    unittest.main()
