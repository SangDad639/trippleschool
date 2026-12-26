"""start.py's /api/update routes behind ⟳ อัปเดต. updater.py itself is faked (test_updater.py covers it)."""
import json
import secrets
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import updater
from engine import Engine
from providers import Provider
from start import Handler, Server

NEWER = {"latest": "9.9.9", "url": "https://x", "sha256": "a" * 64, "notes": "แก้ปุ่ม"}


class UpdateApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = Engine(self.temp.name)
        self.engine.provider = Provider(self.engine)
        self.server = Server(("127.0.0.1", 0), Handler)
        self.server.engine = self.engine
        self.server.account = Mock(device="d" * 64)
        self.server.account.allowed.return_value = True
        self.server.account.token.return_value = "desktop-token"
        self.server.token = secrets.token_urlsafe(32)
        self.server.start_args = ["--port", "8876"]
        self.enabled = patch.object(updater, "updates_enabled", return_value=True)
        self.enabled.start()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:" + str(self.server.server_port)

    def tearDown(self):
        self.enabled.stop()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.engine.close()
        self.temp.cleanup()

    def post(self, path, token=True):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-App-Token"] = self.server.token
        try:
            with urlopen(Request(self.base + path, data=b"{}", headers=headers)) as res:
                return res.status, json.load(res)
        except HTTPError as err:
            return err.code, json.load(err)

    def test_status_and_check_ask_triple_school_with_the_desktop_token(self):
        with patch.object(updater, "read_result", return_value=None), urlopen(self.base + "/api/update") as res:
            status = json.load(res)
        self.assertIsNone(status["latest"])
        self.assertEqual(status["current"], updater.current_version())
        with patch.object(updater, "check", return_value=NEWER) as check:
            code, body = self.post("/api/update/check")
        self.assertEqual(code, 200)
        self.assertEqual((body["latest"], body["notes"], body["busy"]), ("9.9.9", "แก้ปุ่ม", False))
        self.assertEqual(check.call_args.args[:2], ("desktop-token", "d" * 64))
        older = dict(NEWER, latest="0.0.1")
        with patch.object(updater, "check", return_value=older):
            self.assertIsNone(self.post("/api/update/check")[1]["latest"])

    def test_update_routes_need_the_page_token_and_a_paid_account(self):
        self.assertEqual(self.post("/api/update/apply", token=False)[0], 403)
        self.server.account.allowed.return_value = False
        self.assertEqual(self.post("/api/update/check")[0], 401)
        with self.assertRaises(HTTPError) as err:
            urlopen(self.base + "/api/update")
        self.assertEqual(err.exception.code, 401)

    def test_apply_is_refused_without_a_release_or_while_a_step_runs(self):
        with patch.object(updater, "prepare") as prepare, patch.object(updater, "hand_over") as hand:
            code, body = self.post("/api/update/apply")
            self.assertEqual(code, 409)
            self.server.update_info = NEWER
            self.engine.busy.add("fb-account")
            code, body = self.post("/api/update/apply")
            self.assertEqual(code, 409)
            self.assertIn("รอขั้นตอน", body["error"])
        prepare.assert_not_called()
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
        self.assertEqual(self.post("/api/update/apply")[0], 409)  # no second hand-over

    def test_the_program_still_closes_when_the_page_went_away(self):
        self.server.update_info = NEWER
        closed = threading.Event()
        with patch.object(updater, "prepare"), patch.object(updater, "hand_over"), \
                patch.object(self.server, "shutdown", side_effect=closed.set), \
                patch.object(Handler, "reply", autospec=True, side_effect=[ConnectionAbortedError()]):
            try:
                urlopen(Request(self.base + "/api/update/apply", data=b"{}",
                                headers={"X-App-Token": self.server.token}), timeout=5)
            except Exception:
                pass
            self.assertTrue(closed.wait(5))

    def test_a_failed_download_keeps_the_program_running(self):
        self.server.update_info = NEWER
        with patch.object(updater, "prepare", side_effect=updater.UpdateError("ไฟล์เสีย")), \
                patch.object(updater, "hand_over") as hand:
            code, body = self.post("/api/update/apply")
        self.assertEqual((code, body["error"]), (409, "ไฟล์เสีย"))
        hand.assert_not_called()
        self.assertFalse(self.engine.paused)

    def test_a_paused_engine_starts_no_new_step(self):
        self.engine.paused = True
        with patch.object(self.engine, "commit") as commit:
            self.engine.tick()
        commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
