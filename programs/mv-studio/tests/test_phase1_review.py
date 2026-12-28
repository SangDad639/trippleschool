"""Faults found when phase 1 was reviewed: each test failed before its fix."""
import io
import json
import os
import runpy
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import harness
import build
import cloud
import entitlement
import flow
import install
import kie
import watch


class InstallFinished(unittest.TestCase):
    """New files on disk are not enough: their Python packages must be installed too."""

    def setUp(self):
        self.box = harness.Sandbox(self)
        self.box.sign_in(pack=False)
        self.box.school.publish("pro", "2.0.0", harness.pack_bytes(extra={"VERSION": "2.0.0\n"}))

    def sync(self):
        return cloud.sync(include_app=False, log=lambda message: None)

    def test_a_failed_installer_is_not_ready_and_runs_again_next_time(self):
        broken = cloud.CloudError("ติดตั้งไม่สำเร็จ", "INSTALL_FAILED")
        with patch.object(cloud, "run_installer", side_effect=broken), self.assertRaises(cloud.CloudError):
            self.sync()
        self.assertEqual(cloud.pack_problem(), "")
        self.assertEqual(entitlement.evaluate()["state"], "needs_install")

        with patch.object(cloud, "run_installer", side_effect=harness.finish_install) as installer:
            self.sync()
        installer.assert_called_once()
        self.assertEqual(entitlement.evaluate()["state"], "ready")
        self.assertEqual(self.box.school.count("/files/"), 1, "the pack itself is not downloaded twice")

    def test_nothing_is_reinstalled_when_everything_is_in_place(self):
        with patch.object(cloud, "run_installer", side_effect=harness.finish_install) as installer:
            self.sync()
            self.sync()
        installer.assert_called_once()

    def test_the_page_stays_locked_until_the_installer_is_done(self):
        seen = []

        def installer():
            seen.append(entitlement.evaluate()["state"])
            harness.finish_install()
        with patch.object(cloud, "run_installer", side_effect=installer):
            self.sync()
        self.assertEqual(seen, ["needs_install"])

    def test_the_installer_itself_leaves_the_mark(self):
        """An update started by 1.1.x runs the new install.py with the old cloud.py still in memory."""
        harness.write_pack(self.box.pro, finished=False)
        (self.box.pro / "VERSION").write_text("2.0.0\n", encoding="utf-8")
        with patch.object(install, "ROOT", self.box.root), patch.object(install, "HAS_PACK", True), \
                patch.object(install, "UPDATE", True), patch.object(install, "say", lambda message: None), \
                patch.object(install, "install_packages"), patch.object(install, "install_skills"):
            install.main()
        self.assertTrue(cloud.install_finished())

    def test_the_mark_of_an_older_pack_does_not_count(self):
        harness.write_pack(self.box.pro)
        (self.box.pro / "VERSION").write_text("2.0.1\n", encoding="utf-8")
        self.assertFalse(cloud.install_finished())

    def test_two_installs_at_once_take_turns(self):
        running, most = [], []

        def slow(path):
            running.append(1)
            most.append(len(running))
            time.sleep(0.15)
            running.pop()
        with patch.object(cloud, "apply_pro", side_effect=slow), \
                patch.object(cloud, "run_installer", side_effect=lambda: None):
            threads = [threading.Thread(target=self.sync) for _ in range(2)]
            [t.start() for t in threads]
            [t.join() for t in threads]
        self.assertEqual(max(most), 1)


class Release(unittest.TestCase):
    def test_this_source_is_version_two(self):
        self.assertGreaterEqual(cloud.version_tuple(cloud.read_version(harness.ROOT / "VERSION")), (2, 0, 0))

    def test_a_paid_only_build_cannot_carry_a_1x_or_odd_version(self):
        for bad in ("1.1.27", "v2.0.0", "2.0", "2.0.0-beta", ""):
            with self.subTest(bad), self.assertRaises(SystemExit):
                build.check_version(bad)
        build.check_version("2.0.0")

    def test_leftovers_of_an_install_are_never_packed(self):
        self.assertTrue({"pro.new", "pro.old"} <= build.SKIP_DIRS)
        self.assertIn(cloud.INSTALLED_MARK, build.SKIP_FILES)


class StrangeAnswers(unittest.TestCase):
    """Hotel wifi and proxies answer 200 with a web page."""

    def ask(self, payload):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(payload)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with patch.object(cloud, "API", f"http://127.0.0.1:{server.server_address[1]}"):
            return entitlement.evaluate()["state"]

    def test_a_web_page_or_a_bare_list_counts_as_unreachable(self):
        box = harness.Sandbox(self)
        box.sign_in()
        for payload in (b"<html>please sign in to the wifi</html>", b"[1, 2]", b"null"):
            with self.subTest(payload):
                entitlement.forget()
                self.assertEqual(self.ask(payload), "unreachable")
        self.assertTrue(box.account.exists())


class AccountSwitch(unittest.TestCase):
    def setUp(self):
        self.box = harness.Sandbox(self)
        self.box.sign_in()

    def switch(self, email, edition):
        token = self.box.school.add_user(email, edition)
        self.box.account.write_text(json.dumps({"token": token, "email": email, "edition": edition}), encoding="utf-8")

    def test_a_yes_for_the_previous_account_does_not_count_for_the_next(self):
        def once():
            self.box.school.on_me = None
            self.switch("other@example.com", "free")
        self.box.school.on_me = once
        with self.assertRaises(entitlement.Denied) as caught:
            entitlement.require("create")
        self.assertEqual(caught.exception.state, "not_entitled")

    def test_logging_out_during_the_check_refuses(self):
        def once():
            self.box.school.on_me = None
            self.box.account.unlink()
        self.box.school.on_me = once
        with self.assertRaises(entitlement.Denied) as caught:
            entitlement.require("create")
        self.assertEqual(caught.exception.state, "signed_out")

    def test_renewing_the_same_session_still_counts(self):
        self.box.sign_in(lifetime_s=5 * 86400)
        self.assertEqual(entitlement.require("create")["state"], "ready")

    def test_a_late_edition_never_lands_on_another_login(self):
        old = json.loads(self.box.account.read_text(encoding="utf-8"))["token"]
        real = cloud.load_account
        calls = []

        def switch_after_reading():
            answer = real()
            if not calls:
                calls.append(1)
                threading.Thread(target=self.switch_locked).start()
                time.sleep(0.15)
            return answer
        with patch.object(cloud, "load_account", switch_after_reading):
            cloud.note_edition(old, "free")
        time.sleep(0.3)
        self.assertEqual(json.loads(self.box.account.read_text(encoding="utf-8"))["email"], "other@example.com")

    def switch_locked(self):
        token = self.box.school.add_user("other@example.com", "free")
        cloud.remember(token, {"email": "other@example.com", "edition": "free"})


class Waiting(unittest.TestCase):
    """The user can solve these in the page while the AI keeps listening."""

    def setUp(self):
        self.box = harness.Sandbox(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name) / "20270101-120000-new"
        self.d.mkdir()
        (self.d / "job.json").write_text(json.dumps({"id": self.d.name}), encoding="utf-8")
        (self.d / "status.json").write_text(json.dumps({"state": "queued", "tasks": []}), encoding="utf-8")

    def listen(self, wait):
        out = io.StringIO()
        with patch.object(watch, "PROJECTS", self.d.parent), patch.object(watch, "detect_agent", lambda: "claude"), \
                patch.object(watch, "print_feedback", lambda: False), patch.object(watch, "ACCESS_RETRY_S", 0.1), \
                redirect_stdout(out):
            watch.next_job(wait)
        return out.getvalue().splitlines()

    def test_a_login_during_the_wait_is_picked_up(self):
        threading.Timer(0.4, self.box.sign_in).start()
        self.assertEqual(self.listen(8)[-1], f"JOB {self.d.name}")

    def test_still_signed_out_at_the_end_says_why_and_asks_to_keep_waiting(self):
        lines = self.listen(0)
        self.assertTrue(lines[0].startswith("NOTE signed_out: "), lines)
        self.assertEqual(lines[-1], "WAIT")

    def test_no_purchase_stops_the_ai_at_once(self):
        self.box.sign_in(edition="free")
        started = time.monotonic()
        lines = self.listen(30)
        self.assertLess(time.monotonic() - started, 10)
        self.assertTrue(lines[0].startswith("BLOCKED not_entitled: "), lines)


class Wording(unittest.TestCase):
    def test_command_line_refusals_name_the_state(self):
        self.assertEqual(entitlement.cli_text(entitlement.Denied("slip_pending", "รอ")), "BLOCKED slip_pending: รอ")
        self.assertEqual(entitlement.cli_text(ValueError("อื่น")), "อื่น")

    def test_files_are_not_made_from_the_command_line_without_rights(self):
        harness.Sandbox(self).sign_in(edition="free")
        with tempfile.TemporaryDirectory() as tmp:
            for name, *args in (("lyric_files", "export", tmp), ("quality", "check", tmp), ("quality", "sheet", tmp), ("quality", "add", tmp, "x.json"),
                                ("release_pack", "texts", tmp, "x.json")):
                with self.subTest(name=name, args=args):
                    with patch.object(sys, "argv", [name, *args]), self.assertRaises(SystemExit) as stop:
                        runpy.run_path(str(harness.ROOT / "tools" / f"{name}.py"), run_name="__main__")
                    self.assertTrue(str(stop.exception).startswith("BLOCKED not_entitled: "), stop.exception)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_every_tool_prints_refusals_that_way(self):
        for name in ("tools/clips.py", "tools/flow.py", "tools/kie.py", "tools/suno.py", "tools/status.py",
                     "tools/watch.py", "pro/craft/finalize.py", "tools/lyric_files.py", "tools/quality.py", "tools/release_pack.py"):
            with self.subTest(name):
                self.assertIn("cli_text(", (harness.ROOT / name).read_text(encoding="utf-8"))


class Outage(unittest.TestCase):
    def test_a_short_outage_after_the_approval_does_not_stop_the_work(self):
        box = harness.Sandbox(self)
        box.sign_in()
        box.school.down = True
        threading.Timer(0.3, lambda: setattr(box.school, "down", False)).start()
        with patch.object(flow, "OUTAGE_RETRY_S", 0.1):
            flow.require_through_outage("work", limit=10)

    def test_a_long_outage_or_a_real_refusal_still_stops(self):
        box = harness.Sandbox(self)
        box.sign_in()
        box.school.down = True
        with patch.object(flow, "OUTAGE_RETRY_S", 0.05), self.assertRaises(entitlement.Denied):
            flow.require_through_outage("work", limit=0.2)
        box.school.down = False
        box.school.users["buyer@example.com"]["edition"] = "free"
        with self.assertRaises(entitlement.Denied) as caught:
            flow.require_through_outage("work", limit=60)
        self.assertEqual(caught.exception.state, "not_entitled")


if __name__ == "__main__":
    unittest.main()
