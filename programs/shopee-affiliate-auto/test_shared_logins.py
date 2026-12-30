"""Reusing the sign-ins of Shopee to Facebook Ads. No Chrome, no internet."""
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import account_checks
import chrome_session
import dev
import shared_logins
from engine import Engine
from errors import ServiceError
from storage import read


class SharedLoginTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(shared_logins, "_motion_root", return_value=self.root / "motion"))
        self.program, self.data = self.root / "program", self.root / "ads-data"
        self.program.mkdir()
        (self.program / "data-root.local.txt").write_text(str(self.data), "utf-8")
        (self.data / "profiles/persist-meta_ai-studio/Default").mkdir(parents=True)
        self.engine = Engine(self.root / "data")
        self.engine.provider = dev.DevProvider(self.engine)
        self.addCleanup(self.engine.close)
        self.found = shared_logins.discover(self.program)

    def account(self, service):
        return next(a for a in self.engine.snapshot()["accounts"] if a["service"] == service)

    def connect(self, service, **check):
        with patch.object(shared_logins, "check", **check):
            account_checks.connect(self.engine.provider, self.account(service), lambda status: None)
        return self.account(service)

    def test_both_services_come_from_the_moved_data_folder(self):
        self.assertEqual({a["service"] for a in self.found}, {"fb", "ai"})
        self.assertTrue(all(Path(a["sharedProfile"]).parent.parent == self.data.resolve() for a in self.found))
        self.assertFalse(any(a["connected"] for a in self.found))

    def test_a_separate_facebook_profile_wins(self):
        (self.data / "profiles/ads/Default").mkdir(parents=True)
        facebook = next(a for a in shared_logins.discover(self.program) if a["service"] == "fb")
        self.assertEqual(Path(facebook["sharedProfile"]).name, "ads")

    def test_nothing_is_offered_without_the_other_program(self):
        self.assertEqual(shared_logins.discover(self.root / "missing"), [])

    def test_accounts_are_added_once_and_a_removed_one_stays_removed(self):
        self.assertEqual(len(shared_logins.add_to(self.engine, self.found)), 2)
        self.engine.action(dict(action="deleteAccount", id=self.account("fb")["id"]))
        self.assertEqual(shared_logins.add_to(self.engine, self.found), [])
        self.assertEqual([a["service"] for a in self.engine.snapshot()["accounts"]], ["ai"])

    def test_connecting_keeps_the_pages_that_were_found(self):
        shared_logins.add_to(self.engine, self.found)
        account = self.connect("fb", return_value=dict(pages=[dict(id="1", name="Page")], pagesScanComplete=True))
        self.assertTrue(account["connected"])
        self.assertEqual(account["pages"], [dict(id="1", name="Page")])

    def test_a_signed_out_account_says_so(self):
        shared_logins.add_to(self.engine, self.found)
        account = self.connect("ai", side_effect=ServiceError("login", "signed out"))
        self.assertFalse(account["connected"])
        self.assertEqual(account["error"], "signed out")

    def test_a_failed_check_keeps_a_working_account_connected(self):
        shared_logins.add_to(self.engine, self.found)
        self.connect("ai", return_value={})
        account = self.connect("ai", side_effect=RuntimeError("timeout"))
        self.assertTrue(account["connected"])
        self.assertIn("timeout", account["error"])

    def test_a_leftover_port_file_never_leads_to_another_chrome(self):
        folder = Path(self.found[0]["sharedProfile"])
        (folder / "DevToolsActivePort").write_text("9333\n/devtools/browser/mine\n", "utf-8")
        with patch.object(chrome_session.shopee_chrome, "_probe", return_value=None) as probe:
            self.assertIsNone(chrome_session.endpoint(folder))
        probe.assert_called_once_with(9333, "ws://127.0.0.1:9333/devtools/browser/mine")

    def test_a_chrome_we_open_is_recorded_for_the_other_program(self):
        folder = Path(self.found[0]["sharedProfile"])
        saved = dict(port=9333, browser="ws://x", hidden=False)
        with patch.object(chrome_session.shopee_chrome, "launch", return_value="address") as launch, \
                patch.object(chrome_session.shopee_chrome, "_saved", return_value=saved):
            self.assertEqual(chrome_session._start(folder), "address")
        self.assertTrue(launch.call_args.kwargs["hidden"], "unattended work never opens a window over the person's")
        self.assertEqual(read(folder / "studio-browser.json"), dict(port=9333, browser="ws://x"))

    def test_a_cancelled_check_changes_nothing(self):
        shared_logins.add_to(self.engine, self.found)
        cancel = threading.Event()
        cancel.set()
        with patch.object(shared_logins, "check", return_value={}):
            account_checks.connect(self.engine.provider, self.account("ai"), lambda status: None, cancel)
        self.assertFalse(self.account("ai")["connected"])

    def test_a_folder_outside_the_known_profiles_is_never_opened(self):
        with patch.object(chrome_session, "tab") as tab, self.assertRaises(ServiceError):
            shared_logins.check(dict(id="a" * 32, service="fb", sharedProfile=str(self.root)), lambda status: None)
        tab.assert_not_called()

    def test_a_first_run_offers_only_the_sign_ins_this_computer_has(self):
        with patch.object(shared_logins, "discover", return_value=self.found):
            dev.seed(self.engine)
        accounts = self.engine.snapshot()["accounts"]
        self.assertEqual({a["service"] for a in accounts}, {"ai", "fb"})
        self.assertFalse(any(a["connected"] for a in accounts), "found is not checked")


if __name__ == "__main__":
    unittest.main()
