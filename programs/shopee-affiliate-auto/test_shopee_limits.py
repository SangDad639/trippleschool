"""Real queue and HTTP handlers against local fake products, no external services."""
from datetime import timedelta
from types import SimpleNamespace
import threading
from unittest.mock import patch

import account_checks
from providers import Provider
import shopee_api as api
import shopee_limits as limits
import start
from test_engine import QueueCase
from test_products import PageCase


class SharedWindows(QueueCase):
    def setUp(self):
        super().setUp()
        self.p = self.engine.provider = Provider(self.engine)
        self.engine.set_account("sp1", connected=True, email="TestShop")
        self.sp = self.engine.snapshot()["accounts"][0]
        self.alias = self.add_shop("testshop")
        self.other = self.add_shop("OtherShop")
        self.server = SimpleNamespace(engine=self.engine, ui_only=False, login_status={}, login_cancel={},
                                      shown_captchas=set(), shopee_followups=set())

    def add_shop(self, email):
        key = self.engine.action(dict(action="account", service="sp", name=email))["id"]
        self.engine.set_account(key, connected=True, email=email)
        return next(a for a in self.engine.snapshot()["accounts"] if a["id"] == key)

    def status(self, account):
        state = self.engine.snapshot()
        limits.describe(self.p, state)
        return next(a for a in state["accounts"] if a["id"] == account["id"])["spStatus"]

    def test_restart_skips_recent_accounts_and_visits_only_one_card_per_owner(self):
        server = SimpleNamespace(engine=self.engine, account=SimpleNamespace(allowed=lambda: True))
        with patch("shared_logins.add_to"), patch("shared_logins.discover"), \
                patch.object(account_checks, "_recheck") as check:
            account_checks._launch_round(server)
            self.assertFalse([c for c in check.call_args_list if c.args[1]["service"] == "sp"])
            self.now += timedelta(hours=2)
            check.reset_mock()
            account_checks._launch_round(server)
            ids = [c.args[1]["id"] for c in check.call_args_list if c.args[1]["service"] == "sp"]
            self.assertCountEqual(ids, ["sp1", self.other["id"]])

    def test_prompt_once_per_challenge_even_when_dashboard_closed_and_never_during_cooldown(self):
        server = self.server
        self.engine.prompt_shopee = lambda state: start.prompt_shopee(server, state)
        self.p.cooldown.start("sp1", 300)
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"].update(sp1="captcha", ai1="captcha")
            self.engine.commit(state)
        with patch.object(start, "open_connection") as launch:
            self.engine.tick()
            launch.assert_not_called()
            self.now += timedelta(minutes=5)
            self.engine.busy.add("sp1")
            self.engine.tick()
            launch.assert_not_called()
            self.engine.busy.discard("sp1")
            self.engine.tick()
            self.engine.tick()
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[1]["id"], "sp1")
            self.assertTrue(launch.call_args.kwargs["verification"])
            self.assertEqual(self.engine.snapshot()["holds"]["sp1"], "captcha")
            self.engine.clear_hold("sp1")
            self.engine.tick()
            with self.engine.lock:
                state = self.engine.get("state")
                state["holds"]["sp1"] = "captcha"
                self.engine.commit(state)
            self.engine.tick()
            self.assertEqual(launch.call_count, 2)

    def test_two_aliases_prefer_the_profile_used_for_stock_without_clearing_either_hold(self):
        server = self.server
        state = self.engine.snapshot()
        chosen = self.alias["id"]
        state["rows"][0].update(sp=chosen, primeReserve=True)
        state["holds"].update({chosen: "captcha", "sp1": "captcha"})
        with patch.object(start, "open_connection") as launch:
            start.prompt_shopee(server, state)
            start.prompt_shopee(server, state)
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[1]["id"], chosen)
            self.assertEqual(state["holds"], {chosen: "captcha", "sp1": "captcha"})

    def test_auto_window_closes_without_creating_posts_and_only_verified_owner_unblocks(self):
        server = self.server
        self.engine.prompt_shopee = lambda state: start.prompt_shopee(server, state)
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["sp1"] = "captcha"
            self.engine.commit(state)
        started, release = threading.Event(), threading.Event()

        def human(account, progress, cancellation):
            progress("login")
            started.set()
            release.wait(5)
            account_checks.record(self.engine, account, dict(name="TestShop", owner="TestShop",
                                  email="TestShop", _spProbe="passed"))

        self.engine.wake.clear()
        with patch.object(self.p, "connect", side_effect=human) as login:
            self.engine.tick()
            self.assertTrue(started.wait(3))
            self.engine.tick()
            self.assertEqual(server.login_status["sp1"], "verification")
            self.assertEqual(self.engine.snapshot()["holds"]["sp1"], "captcha")
            release.set()
            self.assertTrue(self.engine.wake.wait(5))
            self.assertNotIn("sp1", self.engine.snapshot()["holds"])
            login.assert_called_once()
        self.assertFalse(self.engine.snapshot()["tasks"])

    def test_login_reopens_once_only_for_work_with_known_identity(self):
        state = self.engine.snapshot()
        state["holds"]["sp1"] = "login"
        card = next(a for a in state["accounts"] if a["id"] == "sp1")
        with patch.object(start, "open_connection") as launch:
            start.prompt_shopee(self.server, state)
            state["rows"][0]["primeReserve"] = True
            for change in (dict(checkedAt=""), dict(connected=False), dict(owner="OtherShop"), dict(standIn=True)):
                card.update(change)
                start.prompt_shopee(self.server, state)
                card.clear()
                card.update(self.sp)
            self.engine.busy.add(self.alias["id"])
            start.prompt_shopee(self.server, state)
            self.engine.busy.remove(self.alias["id"])
            launch.assert_not_called()
            start.prompt_shopee(self.server, state)
            start.prompt_shopee(self.server, state)
            launch.assert_called_once_with(self.server, card, verification=True)
            self.assertEqual(state["holds"]["sp1"], "login")

    def test_existing_session_can_recover_listing_access_without_click_or_post(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["sp1"] = "login"
            state["rows"][0].update(primeReserve=True, reserveTarget=100)
            state["accounts"][0].update(connected=False, owner="TestShop", error=api.LIST_DENIED)
            self.engine.commit(state)
        self.engine.wake.clear()
        with patch.object(self.p, "profile", return_value=self.engine.root / "sp1"), \
                patch("shopee_portal.sign_in", return_value=("TestShop", "")) as opened:
            start.prompt_shopee(self.server, self.engine.snapshot())
            self.assertTrue(self.engine.wake.wait(5))
            opened.assert_called_once()
            self.assertTrue(opened.call_args.kwargs["check_access"])
        state = self.engine.snapshot()
        self.assertNotIn("sp1", state["holds"])
        self.assertTrue(state["accounts"][0]["connected"])
        self.assertTrue(state["rows"][0]["primeReserve"])
        self.assertIn("ตรวจผ่านโดยไม่พบหน้าล็อกอินหรือ CAPTCHA", state["rows"][0]["events"][0]["text"])
        self.assertFalse(state["rows"][0]["active"])
        self.assertFalse(state["tasks"])

    def test_interrupted_auto_check_reopens_once_after_timer_without_retry_loop(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["sp1"] = "captcha"
            self.engine.commit(state)
        def attempt():
            self.engine.wake.clear()
            start.prompt_shopee(self.server, self.engine.snapshot())
            self.assertTrue(self.engine.wake.wait(5))
        with patch.object(self.p, "profile", return_value=self.engine.root / "sp1"), \
                patch("shopee_portal.sign_in", return_value=("TestShop", "antibot")) as opened:
            attempt()
            self.assertEqual(self.status(self.sp)["remaining"], 1200)
            self.now += timedelta(seconds=1199)
            start.prompt_shopee(self.server, self.engine.snapshot())
            opened.assert_called_once()
            self.now += timedelta(seconds=1)
            attempt()
            self.assertEqual(self.status(self.sp)["remaining"], 3600)
            self.now += timedelta(hours=1)
            start.prompt_shopee(self.server, self.engine.snapshot())
            self.assertEqual(opened.call_count, 2)
            self.assertEqual(self.engine.snapshot()["holds"]["sp1"], "captcha")
            self.assertIn("พักตามเวลา", self.engine.snapshot()["rows"][0]["events"][0]["text"])

    def test_history_distinguishes_real_login_and_visible_challenge_from_redirect(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["sp1"] = "captcha"
            limits.log_check(self.engine, state, "sp1", {"loginRequired", "challenge"}, False)
            message = self.engine.snapshot()["rows"][0]["events"][0]["text"]
            self.assertIn("พบหน้าเข้าสู่ระบบ", message)
            self.assertIn("พบ CAPTCHA", message)
            self.assertIn("ยังตรวจไม่ผ่าน", message)
            self.assertNotIn("TestShop", message)

    def test_legacy_wait_survives_restart_and_disables_both_cards_only(self):
        self.p.cooldown.start("sp1", 3600)
        self.p.cooldown.start(self.alias["id"], 21600)
        self.p = self.engine.provider = Provider(self.engine)
        expected = (self.now + timedelta(hours=6)).isoformat(timespec="seconds")
        for a in (self.alias, self.sp):
            view = self.status(a)
            self.assertTrue(view["shared"])
            self.assertEqual((view["remaining"], view["until"]), (21600, expected))
            self.assertIn("ไม่พบสาเหตุเดิม", view["reason"])
            self.assertFalse(account_checks._look_at_launch(self.p, a))
        self.assertFalse(self.status(self.other)["remaining"])
        self.assertFalse(self.status(self.other)["shared"])
        self.assertNotIn("spStatus", self.engine.snapshot()["accounts"][0])

    def test_recheck_cannot_extend_5_minutes_back_to_20(self):
        limits.wall(self.p, self.alias, "verify_traffic", 1200)
        self.now += timedelta(minutes=15)
        with patch("account_checks.connect") as call:
            for a in (self.sp, self.alias):
                self.p.connect(a, None)
                self.p.connect(a, None, recheck=True)
            call.assert_not_called()
        self.assertEqual(limits.wall(self.p, self.sp, "antibot", 1200), 300)
        self.assertEqual(self.status(self.sp)["remaining"], 300)
        self.now += timedelta(minutes=5)
        self.assertEqual(limits.blocker(self.p, self.alias), "")
        self.assertEqual(limits.wall(self.p, self.alias, "verify_traffic", 1200), 3600)

    def test_rate_limit_only_and_end_of_wait(self):
        limits.note(self.p, self.sp, "link", "ok", "verified")
        for _ in range(3):
            limits.wall(self.p, self.sp, "http_429", 300, step="link")
            self.assertIn("429", self.status(self.alias)["link"]["text"])
            self.assertEqual(self.status(self.alias)["remaining"], 300)
            self.now += timedelta(seconds=299.8)
            self.assertEqual(self.status(self.alias)["remaining"], 1)
            self.now += timedelta(seconds=.2)
            self.assertFalse(self.status(self.alias)["reason"])
            self.assertEqual(self.status(self.sp)["link"]["state"], "unknown")

    def test_aliases_share_lock_and_gap_but_never_share_success(self):
        self.assertIs(limits.owner_lock(self.p, self.sp), limits.owner_lock(self.p, self.alias))
        self.assertIsNot(limits.owner_lock(self.p, self.sp), limits.owner_lock(self.p, self.other))
        limits.record_probe(self.p, self.sp)
        self.assertEqual(limits.probe_wait(self.p, self.alias), 120)
        self.assertEqual(limits.probe_wait(self.p, self.other), 0)
        limits.note(self.p, self.sp, "link", "ok", "verified")
        self.assertEqual(self.status(self.alias)["link"]["state"], "unknown")
        self.assertEqual(self.status(self.sp)["link"]["state"], "ok")

    def test_new_card_resolves_owner_before_recording_a_link_form_wall(self):
        card = self.engine.action(dict(action="account", service="sp", name="new"))
        refusal = api.ShopeeBusy("verify_traffic", 1200)
        refusal.checked_owner, refusal.step = "TestShop", "link"
        with patch("shopee_portal.sign_in", side_effect=refusal):
            self.p.connect(card, lambda _: None)
        self.assertEqual(self.status(self.sp)["remaining"], 1200)
        self.assertIn("ตรวจสอบการใช้งาน", self.status(self.alias)["link"]["text"])
        self.assertFalse(self.status(self.other)["remaining"])

    def test_search_step_honours_wait_on_sibling_before_opening_chrome(self):
        self.p.cooldown.start(self.alias["id"], 900)
        with patch.object(self.p, "capabilities", return_value=None), patch.object(self.p, "open_portal") as opened:
            self.run_row()
            self.drain()
            opened.assert_not_called()
        self.assertEqual(self.task()["retryAt"], self.now.timestamp() + 900)
        self.assertEqual(self.task()["stage"], "search")

    def test_timed_list_refusal_after_sign_in_supersedes_login_only(self):
        for reason in ("antibot", "link/http_429", "verify_traffic"):
            for hold in ("login", "captcha"):
                with self.engine.lock:
                    state = self.engine.get("state")
                    state["holds"]["sp1"] = hold
                    self.engine.commit(state)
                account_checks.record(self.engine, self.sp, dict(
                    name="TestShop", owner="TestShop", email="TestShop", _spProbe=reason))
                status = self.status(self.sp)
                self.assertEqual(status["hold"], "" if hold == "login" else hold)
                self.assertGreater(status["remaining"], 0)
                self.now += timedelta(seconds=status["remaining"] + 1)

    def test_restart_recovers_only_the_login_proven_by_the_same_timed_probe(self):
        limits.wall(self.p, self.sp, "antibot", 1200)
        self.now += timedelta(seconds=1300)
        account_checks.record(self.engine, self.sp, dict(
            name="TestShop", owner="TestShop", email="TestShop", _spProbe="antibot"))
        self.assertEqual(self.status(self.sp)["remaining"], 3600)
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["sp1"] = "login"
            state["holds"][self.alias["id"]] = "login"
            self.engine.commit(state)
        self.now += timedelta(minutes=8)
        account_checks._recover_timed_logins(self.engine)
        self.assertEqual(self.status(self.sp)["hold"], "")
        self.assertEqual(self.status(self.sp)["remaining"], 3120)
        self.assertEqual(self.status(self.alias)["hold"], "login")
        self.now += timedelta(hours=1)
        limits.wall(self.p, self.sp, "antibot", 1200)
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["sp1"] = "login"
            self.engine.commit(state)
        account_checks._recover_timed_logins(self.engine)
        self.assertEqual(self.status(self.sp)["hold"], "login")

    def test_play_cannot_dismiss_verification(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["sp1"] = "captcha"
            self.engine.commit(state)
        for action in ("run", "resume", "test"):
            with self.assertRaisesRegex(ValueError, "ยืนยันตัวตน"):
                self.engine.action(dict(action=action, id=self.row_id))
        self.assertEqual(self.engine.snapshot()["holds"]["sp1"], "captcha")
        self.assertFalse(limits.blocker(self.p, self.sp))
        self.assertTrue(limits.blocker(self.p, self.sp, recheck=True))

    def test_play_cannot_clear_a_login_hold_on_a_previously_connected_account(self):
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["sp1"] = "login"
            self.engine.commit(state)
        with self.assertRaisesRegex(ValueError, "เข้าสู่ระบบ"):
            self.run_row()
        self.assertEqual(self.engine.snapshot()["holds"]["sp1"], "login")


class RequestTests(PageCase):
    def test_manual_release_requires_expired_base_wait_and_retains_human_hold(self):
        p = self.engine.provider
        p.MODE = "development"
        state = self.engine.snapshot()
        account = next(a for a in state["accounts"] if a["id"] == self.sp)
        other = self.add_shopee("other", "another")
        alias = self.add_shopee("alsoA", "shopA")
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"][self.sp] = "captcha"
            self.engine.commit(state)
        p.cooldown.clock = lambda: 10000
        p.cooldown.start(other, 30000)
        self.assertEqual(limits.wall(p, account, "antibot", 1200), 1200)
        self.assertFalse(self.status().get("canVerifyNow"))
        p.cooldown.clock = lambda: 11200
        self.assertEqual(limits.wall(p, account, "antibot", 1200), 3600)
        p.cooldown.clock = lambda: 14800
        self.assertEqual(limits.wall(p, account, "antibot", 1200), 21600)
        payload = dict(action="connect", id=self.sp, verifyNow=True, until=self.status()["until"])
        with patch.object(start, "open_connection") as connect:
            self.assertEqual(self.post(payload)[0], 400)
            p.cooldown.clock = lambda: 16001
            self.assertTrue(self.status()["canVerifyNow"])
            self.assertEqual(self.post(dict(payload, until="stale"))[0], 400)
            self.assertEqual(self.post(payload)[0], 200)
            self.assertEqual(self.post(payload)[0], 400)
            connect.assert_called_once()
            self.assertTrue(connect.call_args.kwargs["verification"])
            self.assertFalse(self.status()["remaining"])
            self.assertEqual(self.status()["hold"], "captcha")
            self.assertEqual(p.cooldown.remaining(alias), 0)
            self.assertEqual(p.cooldown.remaining(other), 23999)
            limits.wall(p, account, "antibot", 1200)
            p.cooldown.clock = lambda: 18001
            self.assertFalse(self.status().get("canVerifyNow"))

    def test_no_release_for_rate_limit(self):
        p = self.engine.provider
        p.MODE = "development"
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"][self.sp] = "captcha"
            self.engine.commit(state)
        account = next(a for a in state["accounts"] if a["id"] == self.sp)
        limits.wall(p, account, "http_429", 300)
        self.assertFalse(self.status().get("canVerifyNow"))
        with patch.object(start, "open_connection") as connect:
            self.assertEqual(self.post(dict(action="connect", id=self.sp, verifyNow=True,
                                            until=self.status()["until"]))[0], 400)
            connect.assert_not_called()

    def status(self):
        return next(a for a in self.get("/api/state")["state"]["accounts"] if a["id"] == self.sp)["spStatus"]

    def test_all_controls_obey_the_same_wait(self):
        other = self.add_shopee("Alias", "shopA")
        self.engine.provider.cooldown.start(self.sp, 900)
        with patch.object(self.engine.provider, "connect") as connect:
            for card in (self.sp, other):
                for command in ("connect", "accountRecheck"):
                    code, result = self.post(dict(action=command, id=card))
                    self.assertEqual(code, 400, result)
                    self.assertIn("จำกัดการใช้งาน", result["error"])
                self.assertEqual(self.look(account=card)[0], 400)
            connect.assert_not_called()
        self.assertEqual(self.opened(), 0)
        self.assertTrue(self.status()["remaining"])

    def test_distinct_search_and_link_results_and_cached_link_during_wait(self):
        self.look()
        self.assertEqual(self.status()["search"]["state"], "ok")
        self.assertEqual(self.status()["link"]["state"], "unknown")
        first = dict(action="createLink", resultId=self.result_id("1"))
        second = dict(action="createLink", resultId=self.result_id("2"))
        self.assertEqual(self.post(first)[0], 200)
        self.assertEqual(self.status()["link"]["state"], "ok")
        self.engine.provider.cooldown.start(self.sp, 900)
        self.assertIn("link", self.post(first)[1])
        self.assertEqual(self.post(second)[0], 400)
        self.assertEqual(self.portal.linked, ["1"])

    def test_wrong_link_is_not_shown_as_verified(self):
        self.look()
        self.portal.elsewhere = ("7", "800")
        self.post(dict(action="createLink", resultId=self.result_id("1")))
        self.assertEqual(self.status()["link"]["state"], "error")

    def test_two_cards_with_same_owner_defer_second_walk(self):
        other = self.add_shopee("Alias", "shopA")
        self.look()
        self.look(account=other)
        self.assertEqual(self.job(other)["status"], "wait")
        self.assertEqual(len(self.portal.fetched), 1)

    def test_refused_link_shows_actual_cause(self):
        self.look()
        with patch.object(self.portal, "link", side_effect=api.ShopeeBusy("antibot", 1200)):
            self.post(dict(action="createLink", resultId=self.result_id("1")))
        view = self.status()
        self.assertIn("90309999", view["link"]["text"])
        self.assertEqual(view["search"]["state"], "wait")
        self.assertGreater(view["remaining"], 1100)

    def test_cache_hit_does_not_reset_refusal_count(self):
        self.look()
        p = self.engine.provider
        account = next(a for a in self.engine.snapshot()["accounts"] if a["id"] == self.sp)
        limits.wall(p, account, "verify_traffic", 1200)
        old = p.cooldown.clock()
        with patch.object(p.cooldown, "clock", return_value=old + 1201):
            self.look()
            self.assertEqual(len(self.portal.fetched), 1)
            self.assertEqual(limits.wall(p, account, "verify_traffic", 1200), 3600)
