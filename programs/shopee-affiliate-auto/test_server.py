"""HTTP rules, login rules and problem reporting. Local only."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import desktop_auth
import incidents
import simulate
from start import DesktopAccount, build_server


class ServerCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.server = build_server(0, temp.name, account_factory=lambda data, port: Mock())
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

    def status(self, path, body=None, headers=None):
        try:
            with urlopen(Request(self.base + path, data=body, headers=headers or {})) as response:
                return response.status
        except HTTPError as error:
            return error.code

    def post(self, value):
        return self.status("/api/action", json.dumps(value).encode(), {"X-App-Token": self.server.token})


class AccessTests(ServerCase):
    def test_screen_files_load_and_private_files_do_not(self):
        for path in ("/", "/app.js", "/style.css", "/shopee.css", "/assets/account.js", "/api/catalog"):
            self.assertEqual(self.status(path), 200, path)
        for path in ("/engine.py", "/data/state.sqlite", "/design/index.html", "/assets/../engine.py"):
            self.assertEqual(self.status(path), 404, path)

    def test_locked_account_blocks_reads_and_actions(self):
        self.server.account.allowed.return_value = False
        for path in ("/api/state", "/api/catalog", "/media/" + "a" * 32 + "/image.png"):
            self.assertEqual(self.status(path), 401, path)
        self.assertEqual(self.post({"action": "add"}), 401)
        self.assertEqual(self.server.engine.snapshot()["rows"], [])

    def test_foreign_host_and_missing_token_are_refused(self):
        self.assertEqual(self.status("/api/state", headers={"Host": "evil.example"}), 403)
        self.assertEqual(self.status("/api/action", b'{"action":"add"}'), 403)

    def test_entitlement_is_rechecked_before_starting_work(self):
        self.server.account.check.return_value = {"allowed": False}
        for action in ("run", "test", "resume", "retryLeg"):
            self.assertEqual(self.post({"action": action, "id": "x"}), 401, action)

    def test_settings_mode_cannot_start_work(self):
        self.server.ui_only = True
        for action in ("run", "test", "resume", "retryLeg", "connect"):
            self.assertEqual(self.post({"action": action, "id": "x"}), 400, action)

    def test_a_command_from_the_screen_is_applied(self):
        self.assertEqual(self.post({"action": "add"}), 200)
        self.assertEqual(len(self.server.engine.snapshot()["rows"]), 1)

    def test_a_second_program_cannot_take_the_same_port(self):
        with tempfile.TemporaryDirectory() as other:
            try:
                second = build_server(self.server.server_port, other, account_factory=lambda data, port: Mock())
            except OSError:
                return
            second.server_close()
            second.engine.close()
            self.fail("a second program took the same port")

    def test_the_screen_cannot_be_framed_by_another_site(self):
        with urlopen(self.base + "/") as response:
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")

    def test_bad_requests_are_answered_not_crashed(self):
        self.assertEqual(self.post({"action": "nope"}), 400)
        self.assertEqual(self.post({"action": "row", "id": "missing", "value": {}}), 400)
        self.assertEqual(self.post(["not", "an", "object"]), 400)


class LoginClientTests(unittest.TestCase):
    def test_uses_this_programs_entitlement(self):
        self.assertTrue(desktop_auth.API.endswith("/programs/shopee-affiliate-auto/auth"))

    def test_only_a_full_edition_unlocks(self):
        with tempfile.TemporaryDirectory() as folder:
            account = DesktopAccount(folder, 18025)
            data = {"user": {"id": 1, "email": "preview@example.com", "edition": "free"}, "token": "offline-test"}
            with patch.object(account, "remote", return_value=data):
                self.assertFalse(account.action("login", dict(email="preview@example.com", password="x"))["allowed"])
            self.assertNotIn("offline-test", account.file.read_text())

    def test_missing_server_route_says_not_open_yet(self):
        with tempfile.TemporaryDirectory() as folder:
            account = DesktopAccount(folder, 18025)
            missing = Mock(is_success=False, status_code=404)
            missing.json.return_value = {}
            with patch.object(desktop_auth.httpx, "post", return_value=missing):
                with self.assertRaisesRegex(ValueError, "Shopee Affiliate Auto ยังไม่เปิด"):
                    account.remote("/refresh", token="offline-test")


class IncidentTests(unittest.TestCase):
    TASK = {"id": "a" * 32, "stage": "publish"}

    def test_one_report_for_the_same_problem(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(incidents.shutil, "which", return_value="codex"), \
                patch.object(incidents, "latest_thread", return_value="0" * 32), \
                patch.object(incidents.subprocess, "run", return_value=Mock(returncode=0)) as run:
            incidents.report(folder, self.TASK, "RuntimeError", "")
            incidents.report(folder, self.TASK, "RuntimeError", "")
            self.assertEqual(run.call_count, 1)
            self.assertIn("programs/shopee-affiliate-auto", run.call_args.args[0][5])

    def test_unsent_report_stays_pending_and_is_tried_again(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(incidents.shutil, "which", return_value=None), \
                patch.object(incidents, "latest_thread", return_value=""):
            incidents.report(folder, self.TASK, "RuntimeError", "")
            saved = json.loads((Path(folder) / "tasks" / self.TASK["id"] / "repair.json").read_text())
            self.assertEqual(saved["delivery"], "pending")


class SimulationTests(unittest.TestCase):
    def test_full_round_then_the_locked_phone_waits_and_recovers(self):
        with tempfile.TemporaryDirectory() as folder:
            server = build_server(0, folder, account_factory=simulate.LocalAccount,
                                  provider_factory=simulate.SimProvider)
            engine = server.engine
            engine.provider.delay = 0
            try:
                self.check_round(engine)
            finally:
                server.server_close()
                engine.close()

    def drain(self, engine):
        for _ in range(12):
            engine.tick()
            for _ in range(600):
                if not engine.busy:
                    break
                threading.Event().wait(.005)

    def check_round(self, engine):
        simulate.seed(engine)
        ids = {a["service"]: a["id"] for a in engine.snapshot()["accounts"]}
        engine.action({"action": "add"})
        row = engine.snapshot()["rows"][0]["id"]
        dest = {k: dict(on=True, account=ids[k], page="100001", link="comment") for k in ("fb", "yt", "ph")}
        engine.action({"action": "row", "id": row, "value": dict(
            sp=ids["sp"], ai=ids["ai"], dest=dest, designs=["authentic"], styles=["x"],
            productRules=dict(terms="แก้ว"))})
        engine.action({"action": "test", "id": row, "publish": True})
        self.drain(engine)
        task = engine.snapshot()["tasks"][0]
        self.assertEqual({k: v["state"] for k, v in task["legs"].items()}, {"fb": "done", "yt": "done", "ph": "hold"})
        self.assertTrue((engine.root / "tasks" / task["id"] / "image.png").read_bytes().startswith(b"\x89PNG"))
        engine.provider.connect(next(a for a in engine.snapshot()["accounts"] if a["id"] == ids["ph"]), lambda s: None)
        self.drain(engine)
        self.assertEqual(engine.snapshot()["tasks"][0]["stage"], "done")


if __name__ == "__main__":
    unittest.main()
