"""What the program says it can do must match what it really does. No Chrome, no phone, no internet."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import capabilities
import dev
import shared_logins
import simulate
from engine import Engine
from providers import Provider
from start import build_server
from test_engine import FakeProvider


class Counting(Provider):
    """The real production connector, with every outside call counted instead of made."""
    def __init__(self, engine):
        super().__init__(engine)
        self.performed, self.connected = [], []

    def perform(self, task, state, step):
        self.performed.append(step)
        return {}

    def connect(self, account, progress, cancel=None):
        self.connected.append(account["service"])


class DevSeedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.engine = Engine(temp.name)
        self.addCleanup(self.engine.close)

    def test_a_first_development_run_makes_nothing_look_ready(self):
        with patch.object(shared_logins, "discover", return_value=[]):
            dev.seed(self.engine)
        accounts = self.engine.snapshot()["accounts"]
        self.assertFalse([a for a in accounts if a.get("connected")], "nothing was checked, so nothing is ready")
        self.assertFalse([a for a in accounts if a["service"] == "ph"], "a phone appears only once it is found")

    def test_a_check_that_finds_no_sign_in_does_not_pretend(self):
        import account_checks
        from errors import ServiceError
        account = self.engine.action(dict(action="account", service="yt", name="ช่องของฉัน"))
        with patch.object(account_checks, "_check", side_effect=ServiceError("login", "ยังไม่ได้ล็อกอิน")):
            dev.DevProvider(self.engine).connect(account, lambda status: None)
        saved = next(a for a in self.engine.snapshot()["accounts"] if a["id"] == account["id"])
        self.assertFalse(saved["connected"])
        self.assertTrue(saved["error"])

    def test_old_stand_ins_keep_their_ids_but_are_no_longer_ready(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["accounts"] += [
                dict(id="a" * 32, service="ai", name="Meta AI (จำลอง)", connected=True, pages=[]),
                dict(id="b" * 32, service="ph", name="มือถือ (จำลอง)", connected=True, pages=[],
                     usb=True, unlocked=True, shopee=True),
                dict(id="c" * 32, service="sp", name="Shopee ของฉัน", connected=True, pages=[], email="ร้าน"),
            ]
            self.engine.commit(state)
        capabilities.retire_unverified(self.engine)
        capabilities.retire_unverified(self.engine)     # running it again changes nothing more
        accounts = {a["id"]: a for a in self.engine.snapshot()["accounts"]}
        self.assertEqual(set(accounts), {"a" * 32, "b" * 32, "c" * 32})
        self.assertFalse(accounts["a" * 32]["connected"])
        self.assertTrue(accounts["a" * 32]["standIn"])
        self.assertFalse(accounts["b" * 32]["connected"])
        self.assertNotIn("unlocked", accounts["b" * 32])
        self.assertTrue(accounts["c" * 32]["connected"], "a real Shopee sign-in is kept, to be checked again")

    def test_a_sign_in_from_an_earlier_launch_reads_as_not_checked_yet(self):
        account = self.engine.action(dict(action="account", service="sp", name="ร้าน"))
        self.engine.set_account(account["id"], connected=True)
        self.assertTrue(self.account(account)["fresh"])
        self.engine.boot = "a later launch"
        later = self.account(account)
        self.assertTrue(later["connected"])
        self.assertFalse(later["fresh"])
        self.assertTrue(later["checkedAt"])

    def account(self, account):
        return next(a for a in self.engine.snapshot()["accounts"] if a["id"] == account["id"])


class DeclarationTests(unittest.TestCase):
    def test_each_mode_says_what_it_can_do_and_why_not(self):
        production, development = capabilities.production(), capabilities.development()
        for caps in (production, development):
            self.assertTrue(caps["search"]["on"])
            self.assertTrue(caps["phoneScan"]["on"])
        # คลัง Template กลาง: ทดสอบกับระบบจำลองแล้ว รอทดสอบกับ Server จริงก่อนเปิดในตัวที่ขาย
        self.assertFalse(production["syncCatalog"]["on"])
        self.assertTrue(production["syncCatalog"]["reason"])
        self.assertTrue(development["syncCatalog"]["on"])
        for key in capabilities.UNPROVEN:
            self.assertFalse(production[key]["on"], "the sold build waits for a real test: " + key)
            self.assertTrue(production[key]["reason"], key)
            self.assertTrue(development[key]["on"], key)
            self.assertIn("ยังไม่เคยทดสอบ", development[key]["note"], "said on the screen, every time")
        self.assertTrue(all(c["on"] for c in capabilities.simulation().values()))

    def test_the_connectors_declare_their_own_mode(self):
        self.assertEqual(Provider.MODE, "production")
        self.assertEqual(dev.DevProvider.MODE, "development")
        self.assertEqual(simulate.SimProvider.MODE, "simulation")


class ServerCase(unittest.TestCase):
    provider = Counting

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.server = build_server(0, temp.name, account_factory=lambda data, port: Mock(),
                                   provider_factory=self.provider, scanner_factory=lambda: Mock())
        self.server.account.allowed.return_value = True
        self.server.account.check.return_value = {"allowed": True}
        self.engine = self.server.engine
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def stop(self, thread):
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.engine.close()

    def post(self, value):
        body = json.dumps(value).encode()
        request = Request(self.base + "/api/action", data=body, headers={"X-App-Token": self.server.token})
        try:
            with urlopen(request) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def state(self):
        with urlopen(self.base + "/api/state") as response:
            return json.loads(response.read())["state"]

    def ready_row(self):
        """A row with everything set, as old development data has it."""
        with self.engine.lock:
            s = self.engine.get("state")
            for key in ("sp", "ai", "fb", "yt", "ph"):
                s["accounts"].append(dict(id=key * 16, service=key, name=key, connected=True,
                                          pages=[dict(id="p1", name="Page")] if key == "fb" else []))
            self.engine.commit(s)
        self.engine.action({"action": "add"})
        row = self.engine.snapshot()["rows"][0]["id"]
        dest = {k: dict(on=True, account=k * 16, page="p1", link="comment") for k in ("fb", "yt", "ph")}
        self.engine.action({"action": "row", "id": row, "value": dict(
            sp="sp" * 16, ai="ai" * 16, dest=dest, designs=["authentic"], styles=["x"],
            productRules=dict(terms="แก้ว"))})
        return row

    def saved_task(self, row_id, **extra):
        import scheduler
        row = next(r for r in self.engine.snapshot()["rows"] if r["id"] == row_id)
        task = scheduler.new_task(row, self.engine.clock(), test=True, publish=extra.pop("publish", False))
        task.update(extra)
        with self.engine.lock:
            s = self.engine.get("state")
            s["tasks"].append(task)
            self.engine.commit(s)
        return task

    def save(self, task):
        with self.engine.lock:
            s = self.engine.get("state")
            s["tasks"] = [task if t["id"] == task["id"] else t for t in s["tasks"]]
            self.engine.commit(s)


class ApiGateTests(ServerCase):
    def test_the_screen_is_told_the_mode_and_every_capability(self):
        state = self.state()
        self.assertEqual(state["mode"], "production")
        self.assertFalse(state["capabilities"]["publishFb"]["on"])
        self.assertTrue(state["capabilities"]["publishFb"]["reason"])

    def test_commands_this_build_cannot_do_are_refused_before_anything_happens(self):
        row = self.ready_row()
        for command in (dict(action="run", id=row), dict(action="test", id=row, publish=True),
                        dict(action="syncCatalog"), dict(action="connect", id="yt" * 16),
                        dict(action="connect", id="ph" * 16)):
            status, answer = self.post(command)
            self.assertEqual(status, 409, command)
            self.assertEqual(answer["code"], "NOT_AVAILABLE")
            self.assertTrue(answer["error"])
        state = self.engine.snapshot()
        self.assertEqual(state["tasks"], [])
        self.assertFalse(state["rows"][0]["active"])
        self.assertEqual(self.engine.provider.connected, [])

    def test_a_look_only_test_still_starts(self):
        row = self.ready_row()
        status, answer = self.post(dict(action="test", id=row, publish=False))
        self.assertEqual(status, 200, answer)
        self.assertEqual(len(self.engine.snapshot()["tasks"]), 1)

    def test_retrying_a_destination_that_cannot_post_is_refused(self):
        row = self.ready_row()
        task = self.saved_task(row, stage="publish", publish=True)
        task["legs"]["fb"]["state"] = "failed"
        self.save(task)
        status, _ = self.post(dict(action="retryLeg", taskId=task["id"], dest="fb"))
        self.assertEqual(status, 409)
        self.assertEqual(self.engine.snapshot()["tasks"][0]["legs"]["fb"]["state"], "failed")

    def test_resuming_old_publishing_work_is_refused(self):
        row = self.ready_row()
        self.saved_task(row, stage="render", publish=True)
        status, _ = self.post(dict(action="resume", id=row))
        self.assertEqual(status, 409)



class WorkerGateTests(ServerCase):
    def drain(self):
        for _ in range(6):
            self.engine.tick()
            for _ in range(400):
                if not self.engine.busy:
                    break
                threading.Event().wait(.005)

    def test_work_recovered_from_the_database_never_reaches_a_disabled_service(self):
        row = self.ready_row()
        task = self.saved_task(row, stage="render", publish=True, go=True)
        published = self.saved_task(row, stage="publish", publish=True, go=True)
        self.drain()
        self.assertEqual(self.engine.provider.performed, [])
        tasks = {t["id"]: t for t in self.engine.snapshot()["tasks"]}
        self.assertTrue(tasks[task["id"]]["parked"])
        self.assertTrue(tasks[published["id"]]["parked"])
        self.assertEqual({leg["state"] for leg in tasks[published["id"]]["legs"].values()}, {"wait"})

    def test_an_active_row_from_old_data_does_not_queue_scheduled_work(self):
        row = self.ready_row()
        with self.engine.lock:
            s = self.engine.get("state")
            s["rows"][0]["active"] = True
            self.engine.commit(s)
        self.drain()
        self.assertEqual(self.engine.snapshot()["tasks"], [])
        self.assertEqual(self.engine.provider.performed, [])
        self.assertTrue(row)

    def test_a_look_only_test_ends_where_this_build_ends(self):
        row = self.ready_row()
        self.post(dict(action="test", id=row, publish=False))
        self.drain()
        task = self.engine.snapshot()["tasks"][0]
        self.assertEqual(self.engine.provider.performed, ["search"])
        self.assertEqual(task["stage"], "review")


class ReleaseTests(unittest.TestCase):
    """What a sold build may do: only what was seen working for real, with a record of it."""
    GOOD = dict(at="2026-12-20T10:00:00+07:00", version="1.0.0", what="โพสต์ Reels จริง 1 คลิป เปิดดูที่เพจแล้ว")

    def folder(self, build=None, evidence=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for name, value in ((capabilities.BUILD, build), (capabilities.EVIDENCE, evidence)):
            if value is not None:
                (Path(temp.name) / name).write_text(value if isinstance(value, str) else json.dumps(value), "utf-8")
        return Path(temp.name)

    def test_a_build_without_evidence_keeps_unproven_steps_closed(self):
        for folder in (self.folder(), self.folder(build="{broken"), self.folder(build=dict(channel="final"))):
            caps = capabilities.production(folder)
            self.assertEqual(capabilities.channel(folder), "final")
            self.assertFalse([k for k in capabilities.UNPROVEN if caps[k]["on"]])
        self.assertEqual(set(capabilities.unproven_for_release(folder)), set(capabilities.KEYS),
                         "nothing is for sale before somebody wrote down having seen it work")

    def test_a_release_candidate_opens_everything_and_says_what_is_unproven(self):
        caps = capabilities.production(self.folder(build=dict(channel="rc"), evidence=dict(publishFb=self.GOOD)))
        self.assertTrue(all(c["on"] for c in caps.values()))
        self.assertEqual(caps["publishYt"]["note"], capabilities.RC_NOTE)
        self.assertEqual(caps["publishFb"]["note"], "")

    def test_only_a_complete_record_opens_a_step(self):
        for bad in (True, {}, dict(self.GOOD, at="เมื่อวาน"), dict(self.GOOD, what="ok"), dict(self.GOOD, version=" ")):
            folder = self.folder(evidence=dict(publishFb=bad))
            self.assertFalse(capabilities.production(folder)["publishFb"]["on"], bad)
        folder = self.folder(evidence=dict(publishFb=self.GOOD, madeUp=self.GOOD))
        self.assertTrue(capabilities.production(folder)["publishFb"]["on"])
        self.assertNotIn("publishFb", capabilities.unproven_for_release(folder))
        self.assertNotIn("madeUp", capabilities.production(folder))


class SimulationStillWorksTests(unittest.TestCase):
    def test_a_simulated_round_needs_no_real_device(self):
        with tempfile.TemporaryDirectory() as folder:
            server = build_server(0, folder, account_factory=simulate.LocalAccount,
                                  provider_factory=simulate.SimProvider, scanner_factory=simulate.SimScanner)
            try:
                simulate.seed(server.engine)
                self.assertEqual(server.engine.provider.capabilities(), capabilities.simulation())
                phones = [a for a in server.engine.snapshot()["accounts"] if a["service"] == "ph"]
                self.assertTrue(phones and all(a["serial"].startswith("sim-") for a in phones))
            finally:
                server.server_close()
                server.engine.close()


class FakeProviderDefaultTests(unittest.TestCase):
    def test_a_connector_that_declares_nothing_keeps_every_step(self):
        with tempfile.TemporaryDirectory() as folder:
            engine = Engine(Path(folder), FakeProvider())
            try:
                self.assertIsNone(engine.capabilities())
            finally:
                engine.close()


if __name__ == "__main__":
    unittest.main()
