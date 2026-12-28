"""Who may use MV Studio: paid accounts only, decided by the server each time."""
import io
import json
from contextlib import redirect_stdout
import unittest

import harness
import cloud
import entitlement
import reviews


class States(unittest.TestCase):
    def setUp(self):
        self.box = harness.Sandbox(self)

    def test_nobody_logged_in(self):
        self.assertEqual(entitlement.evaluate()["state"], "signed_out")

    def test_entitled_and_installed_is_ready(self):
        self.box.sign_in()
        result = entitlement.evaluate()
        self.assertEqual((result["state"], result["email"]), ("ready", "buyer@example.com"))

    def test_free_account_is_not_entitled(self):
        self.box.sign_in(edition="free")
        self.assertEqual(entitlement.evaluate()["state"], "not_entitled")

    def test_an_installed_pack_never_proves_purchase(self):
        self.box.sign_in(edition="free", pack=True)
        with self.assertRaises(entitlement.Denied):
            entitlement.require("create")

    def test_slip_waiting_or_rejected_is_reported(self):
        self.box.sign_in(edition="free", enrollment={"status": "pending"})
        self.assertEqual(entitlement.evaluate()["state"], "slip_pending")
        self.box.school.users["buyer@example.com"]["enrollment"] = {"status": "rejected",
                                                                     "rejection_reason": "ยอดไม่ตรง"}
        self.assertEqual(entitlement.evaluate()["state"], "slip_rejected")
        self.assertIn("ยอดไม่ตรง", entitlement.evaluate()["message"])

    def test_entitled_without_the_pack_needs_install(self):
        self.box.sign_in(pack=False)
        self.assertEqual(entitlement.evaluate()["state"], "needs_install")

    def test_half_installed_pack_needs_install(self):
        self.box.sign_in(pack=False)
        harness.write_pack(self.box.pro, ["PRO.md"])
        self.assertEqual(entitlement.evaluate()["state"], "needs_install")

    def test_a_pack_with_a_file_list_must_have_every_listed_file(self):
        self.box.sign_in()
        (self.box.pro / "FILES.json").write_text(json.dumps(["PRO.md", "craft/extra.py"]), encoding="utf-8")
        self.assertEqual(entitlement.evaluate()["state"], "needs_install")
        (self.box.pro / "craft/extra.py").write_text("x", encoding="utf-8")
        self.assertEqual(entitlement.evaluate()["state"], "ready")

    def test_an_expired_yearly_member_is_refused_at_the_next_paid_step(self):
        self.box.sign_in()
        entitlement.require("create")
        self.box.school.users["buyer@example.com"]["edition"] = "free"  # the membership ran out
        with self.assertRaises(entitlement.Denied) as caught:
            entitlement.require("create")
        self.assertEqual(caught.exception.state, "not_entitled")

    def test_denied_is_a_blocked_step_so_existing_callers_handle_it(self):
        self.assertTrue(issubclass(entitlement.Denied, reviews.Blocked))

    def test_offline_keeps_the_account_but_starts_nothing(self):
        box = harness.Sandbox(self, online=False)
        box.sign_in()
        self.assertEqual(entitlement.evaluate()["state"], "unreachable")
        with self.assertRaises(entitlement.Denied) as caught:
            entitlement.require("create")
        self.assertEqual(caught.exception.state, "unreachable")
        self.assertTrue(box.account.exists())

    def test_server_outage_is_unreachable_not_signed_out(self):
        self.box.sign_in()
        self.box.school.down = True
        self.assertEqual(entitlement.evaluate()["state"], "unreachable")
        self.assertTrue(self.box.account.exists())

    def test_login_on_another_machine_signs_this_one_out(self):
        self.box.sign_in()
        self.box.school.users["buyer@example.com"]["device_changed"] = True
        self.assertEqual(entitlement.evaluate()["state"], "signed_out")
        self.assertFalse(self.box.account.exists())

    def test_a_dead_session_never_removes_a_newer_login(self):
        old = self.box.sign_in()
        other = self.box.school.add_user("second@example.com", "full")
        self.box.account.write_text(json.dumps({"token": other, "email": "second@example.com"}), encoding="utf-8")
        cloud.forget_account(old)  # the old session's "you are signed out" answer arrives late
        self.assertTrue(self.box.account.exists())

    def test_switching_account_during_a_check_is_not_overwritten(self):
        self.box.sign_in()
        other = self.box.school.add_user("second@example.com", "full")

        def switch():
            self.box.school.on_me = None
            self.box.account.write_text(json.dumps({"token": other, "email": "second@example.com"}),
                                        encoding="utf-8")
        self.box.school.on_me = switch
        entitlement.evaluate()
        self.assertEqual(json.loads(self.box.account.read_text(encoding="utf-8"))["email"], "second@example.com")


class Caching(unittest.TestCase):
    def setUp(self):
        self.box = harness.Sandbox(self)
        self.box.sign_in()

    def test_page_polls_reuse_a_recent_answer(self):
        entitlement.evaluate(max_age=60)
        entitlement.evaluate(max_age=60)
        self.assertEqual(self.box.school.count("/auth/me"), 1)

    def test_every_paid_step_asks_the_server_again(self):
        entitlement.require("create")
        entitlement.require("create")
        self.assertEqual(self.box.school.count("/auth/me"), 2)

    def test_forget_drops_the_cached_answer(self):
        entitlement.evaluate(max_age=60)
        entitlement.forget()
        entitlement.evaluate(max_age=60)
        self.assertEqual(self.box.school.count("/auth/me"), 2)

    def test_an_older_session_is_renewed(self):
        box = harness.Sandbox(self)
        old = box.sign_in(lifetime_s=3 * 86400)
        entitlement.evaluate()
        self.assertEqual(box.school.count("/auth/refresh"), 1)
        self.assertNotEqual(json.loads(box.account.read_text(encoding="utf-8"))["token"], old)

    def test_a_fresh_session_is_not_renewed(self):
        entitlement.evaluate()
        self.assertEqual(self.box.school.count("/auth/refresh"), 0)


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.box = harness.Sandbox(self)

    def run_check(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = entitlement.main(["check"])
        return code, out.getvalue()

    def test_check_prints_ready_and_exits_zero(self):
        self.box.sign_in()
        code, out = self.run_check()
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("READY"))

    def test_check_prints_blocked_and_fails(self):
        self.box.sign_in(edition="free")
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("BLOCKED not_entitled"))


if __name__ == "__main__":
    unittest.main()
