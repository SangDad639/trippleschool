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
        with patch.object(start.webbrowser, "open") as browser:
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
