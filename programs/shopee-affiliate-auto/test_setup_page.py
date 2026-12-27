"""The setup page and the check before a set starts: what is missing, and a button that solves it. No Codex, no browser."""
from subprocess import CompletedProcess, TimeoutExpired
import re
from pathlib import Path
import unittest
from unittest import mock

import codex_cli
import readiness
from test_engine import QueueCase

APP = Path(__file__).resolve().parent
GOOD = [readiness.item(k, k, True) for k in ("chrome", "ffmpeg", "codex", "disk")]


class CodexTests(unittest.TestCase):
    def ask(self, code=0, out=b"", err=b"", error=None, limiter=lambda cli: ()):
        def runner(command, **options):
            self.assertEqual(command[1:], ["login", "status"], "only asks whether it is signed in")
            if error:
                raise error
            return CompletedProcess(command, code, out, err)
        with mock.patch.object(codex_cli, "find", return_value="codex"):
            return codex_cli.status(runner, limiter=limiter)

    def test_signed_in_and_signed_out(self):
        self.assertIs(self.ask(err=b"Logged in using ChatGPT")["signedIn"], True)
        self.assertIs(self.ask(code=1, err=b"Not logged in")["signedIn"], False)
        self.assertIs(self.ask(code=0, out=b"Not logged in")["signedIn"], False)

    def test_no_answer_is_unknown_and_never_ready(self):
        for error in (OSError("x"), TimeoutExpired("codex", 20)):
            found = self.ask(error=error)
            self.assertIsNone(found["signedIn"])
            self.assertTrue(found["note"])

    def test_not_installed(self):
        with mock.patch.object(codex_cli, "find", return_value=None):
            self.assertEqual(codex_cli.status(), dict(installed=False, signedIn=False, note=codex_cli.MISSING))
            with self.assertRaises(ValueError):
                codex_cli.open_login()


class PreflightTests(QueueCase):
    def check(self):
        state = self.engine.snapshot()
        return readiness.flow(state, state["rows"][0], GOOD)

    def bad(self):
        return {i["key"]: i for i in self.check()["items"] if i["ok"] is False}

    def edit(self, change):
        with self.engine.lock:
            state = self.engine.get("state")
            change(state)
            self.engine.commit(state)

    def test_a_complete_set_has_nothing_that_stops_it(self):
        found = self.check()
        self.assertTrue(found["ready"], [i for i in found["items"] if i["ok"] is False])

    def test_each_missing_part_is_named_with_a_way_to_solve_it(self):
        def strip(state):
            row = state["rows"][0]
            row.update(sp="", designs=[], styles=[], custom="", productRules=None)
            row["dest"]["fb"]["page"] = "gone"
        self.edit(strip)
        bad = self.bad()
        self.assertFalse(self.check()["ready"])
        self.assertLessEqual({"sp", "rules", "templates", "styles", "fb"}, set(bad))
        for key in ("sp", "rules", "templates", "styles", "fb"):
            self.assertTrue(bad[key]["fix"]["action"] and bad[key]["fix"]["label"], key)

    def test_a_held_account_and_a_held_codex_stop_it(self):
        self.edit(lambda s: s["holds"].update({s["rows"][0]["ai"]: "login", "codex": "credit"}))
        bad = self.bad()
        self.assertIn("เข้าสู่ระบบใหม่", bad["ai"]["text"])
        self.assertIn("โควตา", bad["codex"]["text"])

    def test_no_destination_at_all(self):
        self.edit(lambda s: [d.update(on=False) for d in s["rows"][0]["dest"].values()])
        self.assertIn("dest", self.bad())

    def test_a_phone_that_is_away_only_warns(self):
        self.edit(lambda s: (s["rows"][0]["dest"]["ph"].update(on=True, account="ph1"),
                             [a.update(serial="R58") for a in s["accounts"] if a["id"] == "ph1"]))
        state = self.engine.snapshot()
        state["phones"] = dict(devices=[dict(id="ph1", state="unplugged")])
        found = readiness.flow(state, state["rows"][0], GOOD)
        phone = next(i for i in found["items"] if i["key"] == "ph")
        self.assertIs(phone["ok"], False)
        self.assertFalse(phone["must"])
        self.assertTrue(found["ready"])

    def test_a_phone_never_set_up_stops_only_a_set_that_posts_nowhere_else(self):
        self.assertTrue(self.check()["ready"])
        self.assertFalse(self.bad()["ph"]["must"])
        self.edit(lambda s: [s["rows"][0]["dest"][k].update(on=False) for k in ("fb", "yt")])
        self.assertTrue(self.bad()["ph"]["must"])
        self.assertFalse(self.check()["ready"])

    def test_posts_too_close_together_are_said_before_they_move(self):
        self.edit(lambda s: s["rows"][0]["schedule"].update(times=["09:00", "09:05"], auto=False))
        self.assertIn("5 นาที", self.bad()["times"]["text"])

    def test_every_fix_is_a_button_the_page_has(self):
        """A button without an action behind it would do nothing when pressed."""
        source = "".join((APP / f).read_text("utf-8") for f in ("app.js", "assets/shell.js", "assets/setup.js"))
        actions = set(re.findall(r"fix\(f?\"(\w+)", (APP / "readiness.py").read_text("utf-8")))
        actions |= set(re.findall(r"f\"(\w+):\{row", (APP / "readiness.py").read_text("utf-8")))
        self.assertGreater(len(actions), 8)
        for action in actions:
            self.assertIn(f"action==='{action}'", source, action)

    def test_the_setup_page_counts_sets_that_are_ready(self):
        state = self.engine.snapshot()
        found = readiness.overview(state, GOOD)
        self.assertIs(found["flow"][0]["ok"], True)
        state["rows"] = []
        self.assertIs(readiness.overview(state, GOOD)["flow"][0]["ok"], False)
        state["accounts"] = []
        found = readiness.overview(state, GOOD)
        self.assertTrue(all(i["ok"] is False for i in found["accounts"] + found["targets"]))


if __name__ == "__main__":
    unittest.main()
