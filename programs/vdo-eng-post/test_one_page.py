"""One copy of the app on screen: no second page in the customer's browser while one is open."""
import sys
import time
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

import desktop_auth
import launch
import launch_guard
import start


class OnePage(TestCase):
    def setUp(self):
        self.addCleanup(setattr, start, "page_seen", start.page_seen)
        start.page_seen = None

    def client(self):
        client = TestClient(start.app, base_url=start.URL, headers={"origin": start.URL})
        self.addCleanup(client.close)
        return client

    def test_a_page_pings_before_sign_in_and_learns_the_build(self):
        with patch.object(desktop_auth, "session", dict(allowed=False, checked=0, user=None, error="fixture")):
            client = self.client()
            self.assertEqual(client.get("/page").json(), {"open": False})
            reply = client.post("/page")
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(reply.json(), {"build": start.LOADED_BUILD["build"]})
            self.assertEqual(client.get("/page").json(), {"open": True})

    def test_a_silent_page_counts_as_closed(self):
        start.page_seen = time.monotonic() - start.PAGE_ALIVE_S - 1
        self.assertFalse(start.page_open())

    def test_the_browser_opens_only_without_a_page(self):
        with patch.object(launch_guard.webbrowser, "open") as browser:
            start.page_seen = time.monotonic()
            start.open_unless_page()
            browser.assert_not_called()
            start.page_seen = None
            start.open_unless_page()
            browser.assert_called_once_with(start.URL)

    def test_the_launcher_treats_an_older_app_as_no_page(self):
        with patch.object(launch_guard, "get_bytes", side_effect=OSError("404")):
            self.assertFalse(launch_guard.page_open())
        with patch.object(launch_guard, "get_bytes", return_value=b'{"open": true}'):
            self.assertTrue(launch_guard.page_open())

    def test_no_browser_wins_over_open(self):
        for args, wants in [(["launch.py", "--open"], True), (["launch.py", "--open", "--no-browser"], False)]:
            with self.subTest(args=args), patch.object(sys, "argv", args), \
                    patch.object(launch, "update"), patch.object(launch, "fix_shortcuts"), \
                    patch.object(launch_guard, "main", return_value=0) as guarded:
                launch.main()
                guarded.assert_called_once_with(open_browser=wants)


class OutsideTheAi(TestCase):
    """Started from an AI app (a Windows job that dies with it), the app must outlive the AI."""

    def test_started_from_an_ai_the_app_runs_on_its_own_and_the_launcher_returns(self):
        listening = {"pid": 7, "parent": 6, "name": "pythonw.exe", "command": "x"}
        with patch.object(launch_guard, "launch_lock"), patch.object(launch_guard, "prepare", return_value=False), \
                patch.object(launch_guard.Path, "write_bytes"), patch.object(launch_guard.Path, "mkdir"), \
                patch.object(launch_guard.outside_job, "start") as started, \
                patch.object(launch_guard, "listener", return_value=listening), \
                patch.object(launch_guard, "trusted_process", return_value=True), \
                patch.object(launch_guard.subprocess, "Popen") as popen:
            self.assertEqual(launch_guard.main(open_browser=False), 0)
        popen.assert_not_called()
        args = started.call_args.args[0]
        self.assertEqual(args[-2:], [str(launch_guard.Path(launch_guard.__file__).resolve().parent / "start.py"),
                                     "--require-current"])
        self.assertTrue(started.call_args.kwargs["log"].name == "server.log")

    def test_inside_codex_sandbox_the_server_starts_as_a_child_never_through_wmi(self):
        import outside_job
        sandbox = {"LOCALAPPDATA": r"C:\Users\rinwa\AppData\Local\Packages\openai.codex_2p2nqsd0c76g0"
                                   r"\AC\#!sandbox{d46b89c0}"}
        self.assertTrue(outside_job.in_sandbox(sandbox))
        self.assertFalse(outside_job.in_sandbox({"LOCALAPPDATA": r"C:\Users\a\AppData\Local"}))
        with patch.object(outside_job.subprocess, "Popen") as popen, \
                patch.object(outside_job, "_start_by_wmi") as wmi:
            popen.return_value.pid = 44
            self.assertEqual(outside_job.start(["x"], cwd=".", env=sandbox), 44)
        wmi.assert_not_called()
        self.assertEqual(popen.call_args.kwargs["env"]["LOCALAPPDATA"], sandbox["LOCALAPPDATA"])

    def test_windows_starts_the_server(self):
        import outside_job
        with patch.object(outside_job.subprocess, "Popen") as popen, \
                patch.object(outside_job, "in_sandbox", return_value=False), \
                patch.object(outside_job, "_start_by_wmi", return_value=43):
            self.assertEqual(outside_job.start(["x"], cwd="."), 43)
        popen.assert_not_called()

    def test_without_wmi_the_server_starts_as_before(self):
        import outside_job
        with patch.object(outside_job.subprocess, "Popen") as popen, \
                patch.object(outside_job, "_start_by_wmi", side_effect=OSError("no WMI")):
            popen.return_value.pid = 42
            self.assertEqual(outside_job.start(["x"], cwd="."), 42)
