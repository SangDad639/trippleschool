"""start.py's /api/update routes behind ⟳ อัปเดต. updater.py itself is faked (test_updater.py covers it)."""
import json
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import start
import updater

NEWER = {"latest": "9.9.9", "url": "https://x", "sha256": "a" * 64, "notes": "แก้ปุ่ม"}


class UpdateCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.server = start.build_server(0, temp.name, account_factory=lambda data, port: Mock(device="d" * 64))
        self.server.account.allowed.return_value = True
        self.server.account.token.return_value = "desktop-token"
        self.server.start_args = ["--port", "8876"]
        self.engine = self.server.engine
        enabled = patch.object(updater, "updates_enabled", return_value=True)
        enabled.start()
        self.addCleanup(enabled.stop)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def stop(self, thread):
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.engine.close()

    def ask(self, path, body=None, token=True):
        headers = {"X-App-Token": self.server.token} if token else {}
        try:
            with urlopen(Request(self.base + path, data=body, headers=headers)) as res:
                return res.status, json.load(res)
        except HTTPError as err:
            return err.code, json.load(err)

    def post(self, path, token=True):
        return self.ask(path, b"{}", token)


class UpdateApiTests(UpdateCase):
    def test_status_and_check_ask_triple_school_with_the_desktop_token(self):
        with patch.object(updater, "read_result", return_value=None):
            code, status = self.ask("/api/update")
        self.assertEqual(code, 200)
        self.assertIsNone(status["latest"])
        self.assertEqual(status["current"], updater.current_version())
        with patch.object(updater, "check", return_value=NEWER) as check:
            code, body = self.post("/api/update/check")
        self.assertEqual(code, 200)
        self.assertEqual((body["latest"], body["notes"], body["busy"]), ("9.9.9", "แก้ปุ่ม", False))
        self.assertEqual(check.call_args.args[:2], ("desktop-token", "d" * 64))
        with patch.object(updater, "check", return_value=dict(NEWER, latest="0.0.1")):
            self.assertIsNone(self.post("/api/update/check")[1]["latest"])

    def test_the_last_result_is_told_once(self):
        with tempfile.TemporaryDirectory() as folder:
            result = start.Path(folder) / "update-result.json"
            updater.write_result(True, "0.2.0", result=result)
            real = updater.read_result
            with patch.object(updater, "read_result", lambda: real(result)):
                self.assertTrue(self.ask("/api/update")[1]["result"]["ok"])
                self.assertIsNone(self.ask("/api/update")[1]["result"])

    def test_update_routes_need_the_page_token_and_a_paid_account(self):
        self.assertEqual(self.post("/api/update/apply", token=False)[0], 403)
        self.server.account.allowed.return_value = False
        self.assertEqual(self.post("/api/update/check")[0], 401)
        self.assertEqual(self.ask("/api/update")[0], 401)

    def test_apply_is_refused_without_a_release_or_while_something_runs(self):
        with patch.object(updater, "prepare") as prepare, patch.object(updater, "hand_over") as hand:
            self.assertEqual(self.post("/api/update/apply")[0], 409)
            self.server.update_info = NEWER
            self.engine.busy.add("fb-account")
            code, body = self.post("/api/update/apply")
            self.assertEqual(code, 409)
            self.assertIn("รอขั้นตอน", body["error"])
            self.engine.busy.clear()
            self.server.phones.installs["phone"] = dict(running=True, note="")
            self.assertEqual(self.post("/api/update/apply")[0], 409)
        prepare.assert_not_called()
        hand.assert_not_called()
        self.assertFalse(self.engine.paused)

    def test_a_step_that_starts_during_the_download_keeps_the_program_open(self):
        self.server.update_info = NEWER
        with patch.object(updater, "prepare", side_effect=lambda info: self.engine.busy.add("row")), \
                patch.object(updater, "hand_over") as hand:
            self.assertEqual(self.post("/api/update/apply")[0], 409)
        hand.assert_not_called()
        self.assertFalse(self.engine.paused)

    def test_apply_stages_hands_over_with_the_same_arguments_then_closes(self):
        self.server.update_info = NEWER
        closed = threading.Event()
        with patch.object(updater, "prepare") as prepare, patch.object(updater, "hand_over") as hand, \
                patch.object(self.server, "shutdown", side_effect=closed.set):
            code, body = self.post("/api/update/apply")
            self.assertTrue(closed.wait(5))
        self.assertEqual((code, body), (200, {"ok": True, "version": "9.9.9"}))
        prepare.assert_called_once_with(NEWER)
        hand.assert_called_once_with("9.9.9", ["--port", "8876"])
        self.assertTrue(self.engine.paused)
        self.assertEqual(self.post("/api/update/apply")[0], 409)        # no second hand-over

    def test_the_program_still_closes_when_the_page_went_away(self):
        self.server.update_info = NEWER
        closed = threading.Event()
        with patch.object(updater, "prepare"), patch.object(updater, "hand_over"), \
                patch.object(self.server, "shutdown", side_effect=closed.set), \
                patch.object(start.Handler, "reply", autospec=True, side_effect=[ConnectionAbortedError()]):
            try:
                urlopen(Request(self.base + "/api/update/apply", data=b"{}",
                                headers={"X-App-Token": self.server.token}), timeout=5)
            except Exception:
                pass
            self.assertTrue(closed.wait(5))

    def test_a_failed_download_or_hand_over_keeps_the_program_running(self):
        self.server.update_info = NEWER
        with patch.object(updater, "prepare", side_effect=updater.UpdateError("ไฟล์เสีย")), \
                patch.object(updater, "hand_over") as hand:
            code, body = self.post("/api/update/apply")
        self.assertEqual((code, body["error"]), (409, "ไฟล์เสีย"))
        hand.assert_not_called()
        self.assertFalse(self.engine.paused)
        with patch.object(updater, "prepare"), patch.object(updater, "hand_over", side_effect=OSError("blocked")):
            self.assertEqual(self.post("/api/update/apply")[0], 409)
        self.assertFalse(self.engine.paused)


class DevelopmentTests(UpdateCase):
    def test_a_development_run_never_asks_and_says_so(self):
        self.server.account = Mock(spec=["allowed", "public", "check", "action"])       # no sign-in, no token
        self.server.account.allowed.return_value = True
        with patch.object(updater, "updates_enabled", return_value=False), \
                patch.object(updater, "check", side_effect=AssertionError("must not ask")):
            code, body = self.post("/api/update/check")
            self.assertEqual((code, body["enabled"], body["latest"]), (200, False, None))
            self.assertEqual(self.post("/api/update/apply")[0], 409)


class WatchTests(UpdateCase):
    def test_a_newer_release_is_found_without_being_asked_and_offline_is_quiet(self):
        with patch.object(start, "UPDATE_FIRST_CHECK", 0), patch.object(start, "UPDATE_CHECK_EVERY", 0), \
                patch.object(updater, "check", side_effect=[updater.UpdateError("offline"), NEWER, NEWER]) as check:
            closed = Mock()
            closed.wait.side_effect = [False, None, None]
            closed.is_set.side_effect = [False, False, True]
            with patch.object(self.engine, "closed", closed):
                start.watch_updates(self.server)
        self.assertEqual(check.call_count, 2)
        self.assertEqual(self.server.update_info["latest"], "9.9.9")


if __name__ == "__main__":
    unittest.main()
