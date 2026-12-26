"""Saved phones across unplugging, rescans and restarts, and the phone commands over HTTP.
No phone and no adb process: the phones are FakeCli's."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import capabilities
from engine import Engine
from phones import adb as adb_mod
from phones.discovery import Scanner
from phones.service import PhoneError, PhoneService
from start import build_server
from test_capabilities import Counting
from test_phone_discovery import FakeCli, phone


class PhoneCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cli = FakeCli()
        self.open()

    def open(self):
        self.engine = Engine(self.root)
        self.service = PhoneService(self.engine, Scanner(adb_mod.Adb(exe="adb.exe", runner=self.cli),
                                                         usb_lister=lambda: []))

    def restart(self):
        self.engine.close()
        self.open()

    def tearDown(self):
        self.engine.close()

    def rows(self):
        return self.service.public(self.engine.snapshot())["devices"]

    def row(self, **match):
        return next(r for r in self.rows() if all(r[k] == v for k, v in match.items()))

    def found(self):
        return next(r for r in self.rows() if not r["saved"])

    def plug(self, serial, **kind):
        self.cli.phones[serial] = phone(**kind)
        self.service.scan_now()

    def unplug(self, serial):
        del self.cli.phones[serial]
        self.service.scan_now()

    def name_it(self, serial, name):
        self.plug(serial)
        return self.service.bind(self.found()["id"], name)["id"]


class NamingTests(PhoneCase):
    def test_a_found_phone_is_named_and_bound_by_the_server(self):
        account = self.name_it("c41d0b66", "เครื่องโปรโมท 1")
        saved = next(a for a in self.engine.snapshot()["accounts"] if a["id"] == account)
        self.assertEqual((saved["service"], saved["serial"], saved["name"]), ("ph", "c41d0b66", "เครื่องโปรโมท 1"))
        self.assertTrue(saved["connected"] and saved["fresh"])
        row = self.row(id=account)
        self.assertEqual((row["state"], row["model"], row["tail"]), ("ready", "Redmi Note 12", "0b66"))
        self.assertNotIn("c41d0b66", json.dumps(self.rows()), "the screen gets ids, never serials")

    def test_a_phone_still_waiting_for_allow_cannot_be_named_yet(self):
        self.plug("c41d0b66", state="unauthorized")
        with self.assertRaisesRegex(PhoneError, "อนุญาต"):
            self.service.bind(self.found()["id"], "เครื่อง 1")
        self.assertEqual([a for a in self.engine.snapshot()["accounts"] if a["service"] == "ph"], [])

    def test_a_made_up_id_or_a_bad_name_is_refused(self):
        self.plug("a")
        with self.assertRaises(PhoneError):
            self.service.bind("d" + "0" * 24, "x")
        for name in ("", " ", "x" * 41):
            with self.assertRaises(PhoneError):
                self.service.bind(self.found()["id"], name)

    def test_one_phone_gets_one_name(self):
        self.name_it("a", "หนึ่ง")
        with self.assertRaisesRegex(PhoneError, "มีชื่ออยู่แล้ว"):
            self.service.bind(self.service.token("a"), "สอง")

    def test_rename_keeps_the_same_phone(self):
        account = self.name_it("a", "เดิม")
        self.service.rename(account, "ใหม่")
        self.assertEqual(self.row(id=account)["name"], "ใหม่")


class CableTests(PhoneCase):
    def test_unplug_then_plug_back_in(self):
        account = self.name_it("a", "เครื่อง 1")
        self.unplug("a")
        self.assertEqual(self.row(id=account)["state"], "unplugged")
        self.assertEqual(self.row(id=account)["name"], "เครื่อง 1")
        self.plug("a")
        self.assertEqual(self.row(id=account)["state"], "ready")
        self.assertEqual(len(self.rows()), 1, "no second row for the same phone")

    def test_two_of_one_model_and_one_is_unplugged(self):
        first, second = self.name_it("AAA1", "ซ้าย"), self.name_it("BBB2", "ขวา")
        self.engine.action({"action": "add"})
        row_id = self.engine.snapshot()["rows"][0]["id"]
        self.engine.action({"action": "row", "id": row_id, "value": {"dest": {"ph": {"on": True, "account": first}}}})
        self.unplug("AAA1")
        self.assertEqual(self.row(id=first)["state"], "unplugged")
        self.assertEqual(self.row(id=second)["state"], "ready")
        self.assertEqual(self.engine.snapshot()["rows"][0]["dest"]["ph"]["account"], first, "never moved to the other")

    def test_a_locked_phone_says_so_and_recovers_on_the_next_scan(self):
        account = self.name_it("a", "เครื่อง 1")
        self.plug("a", locked=True)
        self.assertEqual(self.row(id=account)["state"], "locked")
        self.plug("a")
        self.assertEqual(self.row(id=account)["state"], "ready")

    def test_turning_debugging_off_keeps_the_name_on_the_windows_view(self):
        account = self.name_it("c41d0b66", "เครื่อง 1")
        del self.cli.phones["c41d0b66"]
        from phones import usb
        self.service.scanner.usb_lister = lambda: [usb.UsbPhone("Redmi Note 12", "c41d0b66", False)]
        self.service.scan_now()
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual((self.row(id=account)["state"], self.row(id=account)["name"]), ("no_debug", "เครื่อง 1"))

    def test_a_restart_keeps_names_and_checks_again(self):
        account = self.name_it("a", "เครื่อง 1")
        self.restart()
        row = self.row(id=account)
        self.assertEqual((row["state"], row["name"]), ("unknown", "เครื่อง 1"))
        self.assertIn("ยังไม่ได้ตรวจ", row["reason"])
        self.assertFalse(next(a for a in self.engine.snapshot()["accounts"] if a["id"] == account)["fresh"])
        self.service.scan_now()
        self.assertEqual(self.row(id=account)["state"], "ready")

    def test_a_failed_scan_does_not_call_saved_phones_unplugged(self):
        account = self.name_it("a", "เครื่อง 1")
        self.cli.devices_timeout = True
        self.service.scan_now()
        self.assertEqual(self.row(id=account)["state"], "unknown")


class SameModelTests(PhoneCase):
    def test_two_of_one_model_on_the_cable_are_marked_and_told_apart_by_the_tail(self):
        first = self.name_it("AAA1", "ซ้าย")
        self.assertFalse(self.row(id=first)["twin"])
        second = self.name_it("BBB2", "ขวา")
        self.assertEqual({r["tail"]: r["twin"] for r in self.rows()}, {"AAA1": True, "BBB2": True})
        self.unplug("BBB2")
        self.assertFalse(self.row(id=first)["twin"] or self.row(id=second)["twin"])

    def test_a_phone_with_a_new_serial_is_offered_and_takes_the_old_place_only_when_a_person_says_so(self):
        account = self.name_it("AAA1", "เครื่องโปรโมท")
        self.unplug("AAA1")
        self.plug("NEW9")
        self.assertEqual(self.found()["couldBe"], [dict(id=account, name="เครื่องโปรโมท")])
        self.assertEqual(self.row(id=account)["state"], "unplugged", "not moved by itself")
        self.assertEqual(self.service.bind(self.found()["id"], "เครื่องโปรโมท", account)["id"], account)
        self.assertEqual([(r["id"], r["tail"], r["state"]) for r in self.rows()], [(account, "NEW9", "ready")])

    def test_a_phone_that_is_still_here_or_another_model_is_never_replaced(self):
        account = self.name_it("AAA1", "เครื่อง 1")
        self.plug("NEW9")
        self.assertEqual(self.found()["couldBe"], [])
        with self.assertRaisesRegex(PhoneError, "ยังเสียบอยู่"):
            self.service.bind(self.found()["id"], "x", account)
        self.unplug("AAA1")
        del self.cli.phones["NEW9"]
        self.plug("OTHER", model="Galaxy A53")
        self.assertEqual(self.found()["couldBe"], [])
        with self.assertRaisesRegex(PhoneError, "คนละรุ่น"):
            self.service.bind(self.found()["id"], "x", account)
        saved = next(a for a in self.engine.snapshot()["accounts"] if a["id"] == account)
        self.assertEqual(saved["serial"], "AAA1")

    def test_a_phone_not_looked_at_yet_is_not_replaced(self):
        account = self.name_it("AAA1", "เครื่อง 1")
        self.plug("NEW9")
        found = self.found()["id"]
        self.cli.devices_timeout = True
        self.service.scan_now()
        with self.assertRaises(PhoneError):
            self.service.bind(found, "x", account)

    def test_two_phones_with_one_serial_cannot_be_named(self):
        self.service.scanner.adb.devices = lambda: [("X1", "device", "A"), ("X1", "device", "A")]
        self.service.scan_now()
        with self.assertRaises(PhoneError):
            self.service.bind(self.found()["id"], "เครื่อง 1")


class OldDataTests(PhoneCase):
    def test_a_phone_saved_by_name_only_takes_a_real_device_and_keeps_its_id(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["accounts"].append(dict(id="b" * 32, service="ph", name="มือถือ (จำลอง)", connected=True,
                                          pages=[], usb=True, unlocked=True, shopee=True))
            self.engine.commit(state)
        capabilities.retire_unverified(self.engine)
        legacy = self.service.public(self.engine.snapshot())["legacy"]
        self.assertEqual([a["id"] for a in legacy], ["b" * 32])
        self.plug("a")
        self.service.bind(self.found()["id"], "เครื่องจริง", "b" * 32)
        account = next(a for a in self.engine.snapshot()["accounts"] if a["id"] == "b" * 32)
        self.assertEqual((account["serial"], account["connected"]), ("a", True))
        self.assertNotIn("standIn", account)

    def test_a_pretend_phone_opened_by_a_real_build_is_not_connected(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["accounts"].append(dict(id="c" * 32, service="ph", name="มือถือทดลอง", connected=True,
                                          pages=[], serial="sim-0001", simulated=True))
            self.engine.commit(state)
        capabilities.retire_unverified(self.engine)
        account = next(a for a in self.engine.snapshot()["accounts"] if a["id"] == "c" * 32)
        self.assertFalse(account["connected"])
        self.assertTrue(account["standIn"])


class ApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cli = FakeCli()
        self.server = build_server(
            0, temp.name, account_factory=lambda data, port: Mock(), provider_factory=Counting,
            scanner_factory=lambda: Scanner(adb_mod.Adb(exe="adb.exe", runner=self.cli), usb_lister=lambda: []))
        self.server.account.allowed.return_value = True
        self.server.account.check.return_value = {"allowed": True}
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def stop(self, thread):
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.server.engine.close()

    def call(self, path, value=None):
        data = json.dumps(value).encode() if value is not None else None
        request = Request(self.base + path, data=data, headers={"X-App-Token": self.server.token})
        try:
            with urlopen(request) as response:
                body = response.read()
                kind = response.headers["Content-Type"]
                return response.status, json.loads(body) if "json" in kind else body
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def phones(self):
        return self.call("/api/state")[1]["state"]["phones"]

    def scan(self):
        self.assertEqual(self.call("/api/action", {"action": "phoneScan"})[0], 200)
        self.server.phones.thread.join(5)

    def test_scan_name_and_look_at_the_screen(self):
        self.cli.phones["a"] = phone()
        self.scan()
        found = self.phones()["devices"][0]
        status, answer = self.call("/api/action", {"action": "phoneBind", "device": found["id"], "name": "ซ้าย"})
        self.assertEqual(status, 200, answer)
        status, picture = self.call("/api/phone-screen?id=" + answer["id"])
        self.assertEqual(status, 200)
        self.assertTrue(picture.startswith(b"\x89PNG"))
        self.assertEqual(self.call("/api/action", {"action": "phoneAlias", "id": answer["id"], "name": "ขวา"})[0], 200)
        self.assertEqual(self.phones()["devices"][0]["name"], "ขวา")

    def test_no_screen_for_a_phone_that_is_not_there(self):
        self.assertEqual(self.call("/api/phone-screen?id=" + "a" * 32)[0], 409)
        self.cli.phones["a"] = phone(state="unauthorized")
        self.scan()
        self.assertEqual(self.call("/api/phone-screen?id=" + self.phones()["devices"][0]["id"])[0], 409)

    def test_adding_a_phone_by_name_alone_is_gone(self):
        status, answer = self.call("/api/action", {"action": "account", "service": "ph", "name": "มือถือ"})
        self.assertEqual(status, 400)
        self.assertIn("เชื่อมต่อมือถือ", answer["error"])

    def test_the_state_says_how_the_last_scan_went(self):
        self.scan()
        scan = self.phones()["scan"]
        self.assertTrue(scan["ok"])
        self.assertIn("ยังไม่พบมือถือ", scan["reason"])
        self.assertFalse(scan["simulated"])


if __name__ == "__main__":
    unittest.main()
