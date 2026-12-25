"""Offline tests for the Windows login client."""
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from start import DesktopAccount
import desktop_auth
import desktop_google


class DesktopAuthTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.account = DesktopAccount(temp.name, 18024)
        self.full = {"user": {"id": 42, "email": "preview@example.com", "edition": "full"},
                     "token": "offline-test-token"}

    def test_restart_and_refresh_require_server_entitlement(self):
        with patch.object(self.account, "remote", return_value=self.full):
            result = self.account.action("login", dict(email="preview@example.com", password="example"))
        self.assertTrue(result["allowed"])
        self.assertNotIn("token", result)
        self.assertNotIn("offline-test-token", self.account.file.read_text())
        fresh = DesktopAccount(self.account.file.parent.parent, 18024)
        self.assertFalse(fresh.allowed())
        with patch.object(fresh, "remote", return_value=self.full) as remote:
            self.assertTrue(fresh.check()["allowed"])
            remote.assert_called_once_with("/refresh", token="offline-test-token")
        fresh.checked -= desktop_auth.MAX_AGE + 1
        self.assertFalse(fresh.allowed())
        with patch.object(fresh, "remote", side_effect=ValueError("offline")):
            self.assertFalse(fresh.check()["allowed"])
            fresh.action("logout", {})
        self.assertFalse(fresh.file.exists())

    def test_google_callback_bound_to_port_and_single_use(self):
        with (patch.object(desktop_google, "google_client", return_value=("sample", "test")),
              patch.object(desktop_google, "open_chrome") as browser,
              patch.object(desktop_auth.httpx, "post") as exchange,
              patch.object(self.account, "remote", return_value=self.full) as remote):
            self.account.action("google", {})
            params = parse_qs(urlsplit(browser.call_args.args[0]).query)
            self.assertEqual(params["redirect_uri"], ["http://127.0.0.1:18024/oauth/google/callback"])
            self.assertEqual(params["code_challenge_method"], ["S256"])
            with self.assertRaises(ValueError):
                self.account.finish_google({"state":["invalid"], "code":["test"]})
            exchange.assert_not_called()
            exchange.return_value = Mock(is_success=True)
            exchange.return_value.json.return_value = {"id_token":"test-id"}
            callback = {"state":params["state"], "code":["test"]}
            self.assertTrue(self.account.finish_google(callback)["allowed"])
            remote.assert_called_once_with("/google", dict(credential="test-id", device_id=self.account.device))
            with self.assertRaises(ValueError):
                self.account.finish_google(callback)
            exchange.assert_called_once()

    def test_malformed_account_or_expired_attempt_cannot_unlock(self):
        with self.assertRaises(ValueError):
            self.account.accept({"user":self.full["user"], "token":""})
        self.account.pending = ("old", "verifier", -1000)
        with self.assertRaises(ValueError):
            self.account.finish_google({"state":["old"],"code":["test"]})
        self.assertFalse(self.account.allowed())
