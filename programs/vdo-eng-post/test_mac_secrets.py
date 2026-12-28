"""Saved keys and logins on a Mac: sealed with a key that only the Keychain holds."""
import json
import shlex
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

import providers
import social_accounts

try:
    import mac_secrets
except ImportError:  # cryptography is a Mac-only package of the app
    mac_secrets = None

SECRET = "คีย์ลับ kie-0123456789"


class Keychain:
    """macOS's `security` program, as far as this app uses it."""

    def __init__(self):
        self.items, self.calls, self.locked, self.before_add = {}, [], False, None

    def run(self, args, input=None, **options):
        self.calls.append((list(args), input))
        assert args[0] == "/usr/bin/security" and not options.get("shell")
        if self.locked:
            return SimpleNamespace(returncode=36, stdout="", stderr="User interaction is not allowed.")
        if args[1] == "find-generic-password":
            name = (args[args.index("-a") + 1], args[args.index("-s") + 1])
            if name not in self.items:
                return SimpleNamespace(returncode=44, stdout="", stderr="could not be found in the keychain")
            return SimpleNamespace(returncode=0, stdout=self.items[name] + "\n", stderr="")
        assert args[1:] == ["-i"]
        if self.before_add:
            self.before_add()
        words = shlex.split(input)
        assert words[0] == "add-generic-password" and "-U" not in words and "-A" not in words
        name = (words[words.index("-a") + 1], words[words.index("-s") + 1])
        if name in self.items:
            return SimpleNamespace(returncode=45, stdout="", stderr="already exists")
        self.items[name] = words[words.index("-w") + 1]
        return SimpleNamespace(returncode=0, stdout="", stderr="")


@skipUnless(mac_secrets, "cryptography is installed on Macs only")
class MacSecrets(TestCase):
    def setUp(self):
        self.keychain = Keychain()
        self.enterContext(patch.object(mac_secrets.subprocess, "run", side_effect=self.keychain.run))
        self.reopen()
        self.addCleanup(self.reopen)

    def reopen(self):
        """What a new start of the app sees: nothing remembered."""
        mac_secrets.forget()

    def test_what_is_saved_opens_again_after_a_restart(self):
        sealed = mac_secrets.encrypt(SECRET)
        self.reopen()
        self.assertEqual(mac_secrets.decrypt(sealed), SECRET)
        self.assertEqual(len(self.keychain.items), 1)

    def test_the_saved_text_shows_nothing_and_never_repeats(self):
        first, second = mac_secrets.encrypt(SECRET), mac_secrets.encrypt(SECRET)
        self.assertNotEqual(first, second)
        self.assertTrue(first.isascii() and first.startswith("mac1:"))
        self.assertNotIn("kie-0123456789", first)

    def test_the_key_never_appears_on_a_command_line(self):
        mac_secrets.encrypt(SECRET)
        key, = self.keychain.items.values()
        self.assertRegex(key, "^[0-9a-f]{64}$")
        for args, _ in self.keychain.calls:
            self.assertNotIn(key, " ".join(args))

    def test_the_key_is_read_once_per_start(self):
        for _ in range(5):
            mac_secrets.decrypt(mac_secrets.encrypt(SECRET))
        self.assertEqual(len([c for c in self.keychain.calls if c[0][1] == "-i"]), 1)
        self.assertLessEqual(len(self.keychain.calls), 3)

    def test_two_copies_starting_together_end_up_with_one_key(self):
        name = (mac_secrets.ACCOUNT, mac_secrets.SERVICE)
        other = "ab" * 32
        self.keychain.before_add = lambda: self.keychain.items.setdefault(name, other)
        sealed = mac_secrets.encrypt(SECRET)
        self.assertEqual(self.keychain.items, {name: other})
        self.reopen()
        self.assertEqual(mac_secrets.decrypt(sealed), SECRET)

    def test_a_locked_keychain_saves_nothing_in_the_clear(self):
        self.keychain.locked = True
        with self.assertRaisesRegex(mac_secrets.SecretError, "Keychain"):
            mac_secrets.encrypt(SECRET)
        self.assertEqual(self.keychain.items, {})

    def test_a_lost_key_asks_again_and_does_not_make_a_new_one_while_reading(self):
        sealed = mac_secrets.encrypt(SECRET)
        self.keychain.items.clear()
        self.reopen()
        with self.assertRaises(mac_secrets.SecretError):
            mac_secrets.decrypt(sealed)
        self.assertEqual(self.keychain.items, {})

    def test_changed_foreign_or_empty_text_is_refused(self):
        sealed = mac_secrets.encrypt(SECRET)
        windows = "AQAAANCMnd8BFdERjHoAwE/Cl+sBAAAA"
        for bad in (sealed[:-4] + "AAAA", windows, "", "mac1:", "mac1:ข้อความ", None, 7):
            with self.subTest(bad=bad), self.assertRaises(mac_secrets.SecretError):
                mac_secrets.decrypt(bad)

    def test_a_damaged_keychain_entry_is_not_used(self):
        self.keychain.items[(mac_secrets.ACCOUNT, mac_secrets.SERVICE)] = "short"
        for action in (lambda: mac_secrets.encrypt(SECRET), lambda: mac_secrets.decrypt("mac1:AAAA")):
            with self.assertRaises(mac_secrets.SecretError):
                action()

    def test_no_security_program_or_no_answer_is_an_error_message(self):
        for problem in (FileNotFoundError("security"), mac_secrets.subprocess.TimeoutExpired("security", 1)):
            with self.subTest(problem=problem), patch.object(mac_secrets.subprocess, "run", side_effect=problem):
                with self.assertRaises(mac_secrets.SecretError):
                    mac_secrets.encrypt(SECRET)


class WhereItIsUsed(MacSecrets):
    """The three places that hold secrets on Windows with DPAPI."""

    def test_keys_and_the_school_login(self):
        with patch.object(sys, "platform", "darwin"):
            sealed = providers.secret(SECRET)
            self.assertEqual(providers.secret(sealed, True), SECRET)
            self.keychain.items.clear()
            self.reopen()
            with self.assertRaises(ValueError):
                providers.secret(sealed, True)

    def test_a_tiktok_or_youtube_session_is_never_on_disk_in_the_clear(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        account = dict(id="a" * 32, platform="tiktok", name="ช่อง", status="active")
        with patch.object(sys, "platform", "darwin"):
            social_accounts._save(root, account, "sessionid=SECRETCOOKIE")
            saved = (root / "social-accounts" / account["id"] / "account.json").read_text("utf8")
            self.assertNotIn("SECRETCOOKIE", saved)
            self.assertTrue(json.loads(saved)["session"].startswith("mac1:"))
            self.assertEqual(social_accounts.get(root, account["id"])["cookie"], "sessionid=SECRETCOOKIE")

    def test_a_session_that_cannot_be_opened_asks_to_connect_again_without_naming_windows(self):
        with patch.object(sys, "platform", "darwin"), self.assertRaises(social_accounts.NeedsLogin) as raised:
            social_accounts.protect("mac1:broken", True)
        self.assertNotIn("Windows", str(raised.exception))
