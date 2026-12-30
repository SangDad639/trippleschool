"""Connecting and checking accounts in this program's own Chrome profiles. Fakes only: no Chrome, no
internet, no real profile. The Chrome layer (account_checks.sign_in / look) and the page are patched."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import account_checks
import capabilities
import dev
import facebook_account
import meta_account
import shared_logins
import youtube_account
from engine import Engine
from errors import ServiceError
from providers import Provider
from start import build_server

P1, P2 = dict(id="1000001", name="เพจหนึ่ง"), dict(id="1000002", name="เพจสอง")
CH1, CH2 = dict(id="UC" + "a" * 22, name="ช่องหลัก", handle="@main"), dict(id="UC" + "b" * 22, name="ช่องสอง", handle="@two")


class AnyProvider(Provider):
    """The real connector, in a build that may connect every service."""
    def capabilities(self):
        return capabilities.simulation()


def fb_found(pages=(P1, P2), owner="555", name="สมชาย", complete=True):
    return dict(name=name, owner=owner, pages=[dict(p) for p in pages], pagesScanComplete=complete,
                pagesUnresolved=0, checks=dict(signedIn=dict(ok=True, reason="")))


def yt_found(channels=(CH1,), selected=CH1["id"], owner="me@gmail.com", studio=""):
    listed = [dict(c, selected=c["id"] == selected) for c in channels]
    return dict(name=selected and next(c["name"] for c in channels if c["id"] == selected), owner=owner,
                channels=listed, studio=studio, checks=dict(signedIn=dict(ok=True, reason="")))


def ai_found(name="สมชาย", make=True):
    return dict(name=name, checks=dict(signedIn=dict(ok=True, reason=""),
                                                   make=dict(ok=True, reason="") if make else
                                                   dict(ok=False, reason=meta_account.LIMIT, kind="credit")))


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.engine = Engine(temp.name)
        self.addCleanup(self.engine.close)
        self.provider = AnyProvider(self.engine)
        self.engine.provider = self.provider

    def add(self, service, name="บัญชี"):
        return self.engine.action(dict(action="account", service=service, name=name))

    def live(self, account):
        return next((a for a in self.engine.snapshot()["accounts"] if a["id"] == account["id"]), None)

    def connect(self, account, found=None, error=None, recheck=False, cancel=None):
        """One connect where the Chrome window answers ``found`` (or raises ``error``)."""
        fake = Mock(side_effect=error) if error else Mock(return_value=found)
        target = "look" if recheck else "sign_in"
        with patch.object(account_checks, target, fake):
            self.provider.connect(account, lambda status: None, cancel, recheck=recheck)
        return fake


class ConnectTests(Case):
    def test_a_sign_in_records_each_part_and_the_real_name(self):
        account = self.add("fb", "ร้านของฉัน")
        sign_in = self.connect(account, fb_found())
        folder, module = sign_in.call_args.args[:2]
        self.assertEqual(folder, self.engine.root / "profiles" / account["id"])
        self.assertIs(module, facebook_account)
        saved = self.live(account)
        self.assertTrue(saved["connected"] and saved["fresh"])
        self.assertEqual((saved["name"], saved["accountName"], saved["owner"]), ("ร้านของฉัน", "สมชาย", "555"))
        self.assertEqual([p["id"] for p in saved["pages"]], [P1["id"], P2["id"]])
        self.assertTrue(saved["checks"]["signedIn"]["ok"] and saved["checks"]["post"]["ok"])
        self.assertTrue(saved["checks"]["post"]["at"] and saved["checkedAt"])

    def test_meta_ai_keeps_signed_in_apart_from_can_make_clips(self):
        account = self.add("ai")
        self.connect(account, ai_found(make=False))
        saved = self.live(account)
        self.assertTrue(saved["connected"])
        self.assertFalse(saved["checks"]["make"]["ok"])
        self.assertEqual(account_checks.readiness(saved, "make"), (meta_account.LIMIT, "credit"))
        self.assertEqual(account_checks.readiness(saved, "signedIn"), ("", ""))

    def test_signing_out_holds_that_account_and_keeps_the_last_good_time(self):
        account = self.add("ai")
        self.connect(account, ai_found())
        good = self.live(account)["checkedAt"]
        self.connect(account, error=ServiceError("login", meta_account.SIGNED_OUT), recheck=True)
        saved = self.live(account)
        self.assertFalse(saved["connected"])
        self.assertEqual(saved["error"], meta_account.SIGNED_OUT)
        self.assertEqual(saved["checkedAt"], good, "the last successful check is kept for the card")
        self.assertTrue(saved["failedAt"])
        self.assertEqual(set(saved["checks"]), {"signedIn"}, "nothing it could do before is still claimed")
        self.assertEqual(self.engine.snapshot()["holds"], {account["id"]: "login"})
        self.connect(account, ai_found())
        self.assertTrue(self.live(account)["connected"])
        self.assertEqual(self.engine.snapshot()["holds"], {}, "signing in again releases it")

    def test_chrome_failing_says_why_without_dropping_a_working_account(self):
        account = self.add("fb")
        self.connect(account, fb_found())
        self.connect(account, error=RuntimeError("timeout"), recheck=True)
        saved = self.live(account)
        self.assertTrue(saved["connected"])
        self.assertIn("timeout", saved["error"])
        self.assertTrue(account_checks.stale(saved, self.engine.boot, self.engine.clock()),
                        "a failed check is never good enough for work")

    def test_a_check_cut_off_by_removing_the_account_writes_nothing(self):
        account = self.add("yt")
        cancel = threading.Event()
        cancel.set()
        self.connect(account, yt_found(), cancel=cancel)
        self.assertFalse(self.live(account)["connected"])
        self.connect(account, error=InterruptedError(), cancel=cancel)
        self.assertFalse(self.live(account).get("error"))

    def test_a_check_finishing_after_the_account_was_deleted_reaches_no_one(self):
        old = self.add("fb", "เก่า")
        self.engine.action(dict(action="deleteAccount", id=old["id"]))
        new = self.add("fb", "ใหม่")
        self.assertFalse(account_checks.record(self.engine, old, fb_found()))
        self.assertFalse(self.live(new)["connected"])
        self.assertNotEqual(account_checks.profile_folder(self.provider, old),
                            account_checks.profile_folder(self.provider, new))

    def test_another_person_in_the_same_profile_does_not_inherit_the_work(self):
        account = self.add("fb")
        self.connect(account, fb_found(owner="555", name="สมชาย"))
        self.connect(account, fb_found(pages=(dict(id="9000009", name="เพจคนอื่น"),), owner="777", name="สมหญิง"))
        saved = self.live(account)
        self.assertFalse(saved["connected"])
        self.assertIn("สมหญิง", saved["error"])
        self.assertEqual([p["id"] for p in saved["pages"]], [P1["id"], P2["id"]], "the other person's Pages are not taken")
        self.assertEqual(self.engine.snapshot()["holds"][account["id"]], "login")

    def test_shopee_keeps_using_the_portal_sign_in(self):
        account = self.add("sp")
        with patch.object(account_checks.shopee_portal, "sign_in", return_value=("ร้าน", "http_429")) as sign_in:
            self.provider.connect(account, lambda status: None)
        self.assertEqual(sign_in.call_args.args[0], self.engine.root / "profiles" / account["id"])
        saved = self.live(account)
        self.assertTrue(saved["connected"])
        self.assertEqual((saved["email"], saved["owner"]), ("ร้าน", "ร้าน"))
        self.assertFalse(saved["checks"]["links"]["ok"])
        self.assertTrue(self.provider.cooldown.remaining(account["id"]))

    def test_shopee_only_checks_access_on_first_login_and_recovery(self):
        account = self.add("sp")
        with patch.object(account_checks.shopee_portal, "sign_in", return_value=("ร้าน", "")) as sign_in:
            self.provider.connect(account, lambda _: None)
            self.assertTrue(sign_in.call_args.kwargs["check_access"])
            saved = self.live(account)
            self.assertTrue(saved["checks"]["signedIn"]["ok"])
            self.assertIsNone(saved["checks"]["links"]["ok"])
            self.provider.connect(saved, lambda _: None)
            self.assertFalse(sign_in.call_args.kwargs["check_access"])
        with patch.object(account_checks, "_shopee_look", return_value="ร้าน"):
            self.provider.connect(saved, lambda _: None, recheck=True)
        self.assertIsNone(self.live(account)["checks"]["links"]["ok"])

    def test_captcha_is_a_user_hold_and_not_a_timed_refusal(self):
        account = self.add("sp")
        with patch.object(account_checks.shopee_portal, "sign_in", return_value=("ร้าน", "captcha")):
            self.provider.connect(account, lambda _: None)
        saved = self.live(account)
        self.assertTrue(saved["connected"])
        self.assertEqual(self.engine.snapshot()["holds"][account["id"]], "captcha")
        self.assertEqual(self.provider.cooldown.remaining(account["id"]), 0)
        self.assertFalse(account_checks._look_at_launch(self.provider, saved))
        with patch.object(account_checks, "_shopee_look") as look:
            account_checks.connect(self.provider, saved, lambda _: None, recheck=True)
        look.assert_not_called()
        for reason in ("network", "unreadable", "api_error"):
            with patch.object(account_checks.shopee_portal, "sign_in", return_value=("ร้าน", reason)):
                self.provider.connect(saved, lambda _: None)
            self.assertEqual(self.engine.snapshot()["holds"][account["id"]], "captcha")
            self.assertEqual(self.provider.cooldown.remaining(account["id"]), 0)
            self.assertIsNone(self.live(account)["checks"]["links"]["ok"])
        with patch.object(account_checks.shopee_portal, "sign_in", return_value=("ร้าน", "")) as sign_in:
            self.provider.connect(saved, lambda _: None)
            self.assertTrue(sign_in.call_args.kwargs["check_access"])
        self.assertNotIn(account["id"], self.engine.snapshot()["holds"])

    def test_background_captcha_does_not_sign_out_or_erase_the_hold(self):
        account = self.add("sp")
        self.engine.set_account(account["id"], connected=True, email="ร้าน")
        with patch.object(account_checks, "_shopee_look", side_effect=ServiceError("captcha", "ยืนยัน")):
            self.provider.connect(self.live(account), lambda _: None, recheck=True)
        self.assertTrue(self.live(account)["connected"])
        self.assertEqual(self.engine.snapshot()["holds"][account["id"]], "captcha")
        self.assertEqual(self.provider.cooldown.remaining(account["id"]), 0)

    def test_active_pause_skips_visible_and_background_shopee_checks(self):
        account = self.add("sp")
        self.engine.set_account(account["id"], connected=True, email="ร้าน")
        saved = self.live(account)
        self.provider.cooldown.start(account["id"], 300)
        self.assertFalse(account_checks._look_at_launch(self.provider, saved))
        with patch.object(account_checks, "_check") as check:
            for recheck in (False, True):
                account_checks.connect(self.provider, saved, lambda _: None, recheck=recheck)
        check.assert_not_called()
        self.assertEqual(self.live(account)["checkedAt"], saved["checkedAt"])

    def test_a_new_card_checks_owner_limits_before_asking_for_products(self):
        first, second = self.add("sp", "หนึ่ง"), self.add("sp", "สอง")
        self.engine.set_account(first["id"], connected=True, email="ร้าน")
        self.provider.cooldown.start(first["id"], 300)

        def login(*args, probe_allowed, **kwargs):
            self.assertFalse(probe_allowed("ร้าน"))
            self.assertTrue(probe_allowed("ร้านอื่น"))
            return "ร้าน", "profile"

        with patch.object(account_checks.shopee_portal, "sign_in", side_effect=login):
            self.provider.connect(second, lambda _: None)
        saved = self.live(second)
        self.assertTrue(saved["connected"])
        self.assertTrue(account_checks.shopee_limits.blocker(self.provider, saved))
        self.assertIsNone(saved["checks"]["links"]["ok"])

    def test_a_shopee_card_saved_before_still_refuses_another_shop(self):
        account = self.add("sp")
        self.engine.set_account(account["id"], connected=True, email="ร้านเดิม")
        with patch.object(account_checks.shopee_portal, "sign_in", return_value=("ร้านใหม่", "")):
            self.provider.connect(account, lambda status: None)
        self.assertFalse(self.live(account)["connected"])


class RefusalTests(Case):
    def test_what_this_build_cannot_connect_never_opens_chrome(self):
        production = Provider(self.engine)
        account = self.add("yt")
        with patch.object(account_checks, "sign_in") as sign_in:
            production.connect(account, lambda status: None)
        sign_in.assert_not_called()
        self.assertFalse(self.live(account)["connected"])
        self.assertTrue(self.live(account)["error"])

    def test_another_programs_profile_follows_the_same_rule_as_an_own_one(self):
        shared = dict(id="d" * 32, service="fb", name="แชร์", sharedProfile=str(self.engine.root / "x"))
        own = dict(id="e" * 32, service="fb", name="ของโปรแกรม")
        for provider in (Provider(self.engine), dev.DevProvider(self.engine)):
            self.assertEqual(account_checks.refusal(provider, shared), account_checks.refusal(provider, own))
        self.assertEqual(account_checks.refusal(dev.DevProvider(self.engine), shared), "")
        self.assertEqual(account_checks.refusal(self.provider, dict(service="ph")), capabilities.PHONE_CONNECT)


class ProfileLockTests(Case):
    def test_one_profile_is_driven_by_one_job_at_a_time(self):
        first, second = self.add("fb", "หนึ่ง"), self.add("fb", "สอง")
        with account_checks.holding(self.provider, first) as folder:
            self.assertIn(account_checks.profile_key(folder), self.engine.busy)
            with self.assertRaises(ServiceError) as caught:
                with account_checks.holding(self.provider, first):
                    pass
            self.assertTrue(caught.exception.nothing_sent)
            with account_checks.holding(self.provider, second) as other:
                self.assertNotEqual(folder, other, "two accounts, two profiles")
        self.assertFalse(any(k.startswith("profile:") for k in self.engine.busy))

    def test_a_shared_folder_is_one_profile_for_both_services(self):
        folder = str(self.engine.root / "shared")
        ai = dict(id="a" * 32, service="ai", sharedProfile=folder)
        fb = dict(id="f" * 32, service="fb", sharedProfile=folder)
        with account_checks.holding(self.provider, ai):
            with self.assertRaises(ServiceError):
                with account_checks.holding(self.provider, fb):
                    pass

    def test_the_lock_is_also_held_against_this_process_alone(self):
        account = self.add("ai")
        lock = self.provider.account_lock(account["id"])
        lock.acquire()
        try:
            with self.assertRaises(ServiceError):
                with account_checks.holding(self.provider, account, wait=0.05):
                    pass
        finally:
            lock.release()

    def test_connecting_a_busy_profile_says_so_on_the_card(self):
        account = self.add("ai")
        with account_checks.holding(self.provider, account):
            fake = self.connect(account, ai_found())
        fake.assert_not_called()
        self.assertEqual(self.live(account)["error"], account_checks.BUSY)


class ReadyForWorkTests(Case):
    def use(self, account, need, target=None, found=None, error=None):
        fake = Mock(side_effect=error) if error else Mock(return_value=found)
        with patch.object(account_checks, "look", fake):
            with account_checks.ready_profile(self.provider, account["id"], need, target) as (live, folder):
                return live, folder, fake

    def test_a_fresh_check_is_used_without_opening_chrome_again(self):
        account = self.add("ai")
        self.connect(account, ai_found())
        live, folder, fake = self.use(account, "make")
        fake.assert_not_called()
        self.assertEqual(folder, self.engine.root / "profiles" / account["id"])

    def test_a_result_from_an_earlier_launch_is_checked_again_first(self):
        account = self.add("ai")
        self.connect(account, ai_found())
        self.engine.boot = "a later launch"
        live, folder, fake = self.use(account, "make", found=ai_found())
        fake.assert_called_once()
        self.assertTrue(live["checkedBoot"] == self.engine.boot)

    def test_an_expired_session_holds_the_account_and_sends_nothing(self):
        account = self.add("ai")
        self.connect(account, ai_found())
        self.engine.boot = "a later launch"
        with self.assertRaises(ServiceError) as caught:
            self.use(account, "make", error=ServiceError("login", meta_account.SIGNED_OUT))
        self.assertEqual(caught.exception.kind, "login")
        self.assertTrue(caught.exception.nothing_sent)
        self.assertFalse(self.live(account)["connected"])

    def test_a_check_that_fails_on_the_way_is_never_replaced_by_the_old_result(self):
        account = self.add("ai")
        self.connect(account, ai_found())
        self.engine.boot = "a later launch"
        with self.assertRaises(ServiceError) as caught:
            self.use(account, "make", error=RuntimeError("network"))
        self.assertEqual(caught.exception.kind, "technical")
        self.assertTrue(self.live(account)["connected"], "one failed look does not sign the account out")

    def test_a_page_that_disappeared_holds_only_the_rows_using_it(self):
        account = self.add("fb")
        self.connect(account, fb_found(pages=(P1, P2)))
        self.connect(account, fb_found(pages=(P1,)), recheck=True)
        saved = self.live(account)
        self.assertTrue(saved["connected"])
        self.assertEqual(saved["pagesGone"], [P2])
        self.use(account, "post", P1["id"])
        with self.assertRaises(ServiceError) as caught:
            self.use(account, "post", P2["id"])
        self.assertEqual(caught.exception.kind, "target", "not a sign-in hold: the account's other Pages still post")
        self.assertIn(P2["name"], str(caught.exception))
        self.assertEqual(self.engine.snapshot()["holds"], {})

    def test_a_channel_that_disappeared_holds_only_posting(self):
        account = self.add("yt")
        self.connect(account, yt_found(channels=(CH1, CH2), selected=CH1["id"]))
        self.assertEqual(self.live(account)["channel"], dict(id=CH1["id"], name=CH1["name"]))
        self.connect(account, yt_found(channels=(CH2,), selected=CH2["id"]), recheck=True)
        saved = self.live(account)
        self.assertTrue(saved["connected"] and saved["checks"]["signedIn"]["ok"])
        self.assertFalse(saved["checks"]["post"]["ok"])
        self.assertIn(CH1["name"], saved["checks"]["post"]["reason"])
        self.assertEqual(saved["channel"]["id"], CH1["id"], "never moved to another channel by itself")
        with self.assertRaises(ServiceError):
            self.use(account, "post")
        self.use(account, "signedIn")

    def test_a_deleted_account_cannot_be_used(self):
        account = self.add("fb")
        self.engine.action(dict(action="deleteAccount", id=account["id"]))
        with self.assertRaises(ServiceError) as caught:
            self.use(account, "post", P1["id"])
        self.assertTrue(caught.exception.nothing_sent)

    def test_two_accounts_of_one_service_are_checked_and_used_apart(self):
        first, second = self.add("ai", "หนึ่ง"), self.add("ai", "สอง")
        self.connect(first, ai_found(name="ก"))
        self.connect(second, ai_found(name="ข"))
        self.connect(second, error=ServiceError("login", "หลุด"), recheck=True)
        self.use(first, "make")
        with self.assertRaises(ServiceError):
            self.use(second, "make", error=ServiceError("login", "หลุด"))
        self.assertEqual(self.engine.snapshot()["holds"], {second["id"]: "login"})


class SignInWaitTests(unittest.TestCase):
    module = youtube_account

    def wait(self, tabs, look=lambda *a: None, cancel=None, seconds=5):
        return account_checks.wait_signed_in("http://127.0.0.1:1", self.module, lambda status: None, cancel,
                                             seconds=seconds, tabs=tabs, look=look, pause=0)

    def test_google_sign_in_is_never_watched(self):
        look = Mock(return_value={"name": "x"})
        answers = iter([["https://accounts.google.com/signin"]] * 3 + [["https://www.youtube.com/"]])
        self.assertEqual(self.wait(lambda address: next(answers), look), {"name": "x"})
        look.assert_called_once()

    def test_a_closed_window_ends_the_wait(self):
        with self.assertRaises(ServiceError) as caught:
            self.wait(lambda address: [])
        self.assertIn("ถูกปิด", str(caught.exception))

    def test_nobody_signing_in_ends_with_a_reason(self):
        with self.assertRaises(ServiceError) as caught:
            self.wait(lambda address: ["https://www.youtube.com/"], seconds=0.05)
        self.assertEqual(caught.exception.kind, "login")

    def test_removing_the_account_stops_the_wait(self):
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            self.wait(lambda address: ["https://www.youtube.com/"], cancel=cancel)


class FakePage:
    """Answers each script the module runs, by the script's own constant."""
    def __init__(self, url, cookies=(), answers=None, redirects=None):
        self.url, self.cookies, self.answers, self.redirects = url, list(cookies), answers or {}, redirects or {}
        self.visits = []
        self.context = Mock()
        self.context.cookies.side_effect = lambda urls=None: self.cookies

    def goto(self, url, **options):
        self.visits.append(url)
        self.url = self.redirects.get(url, url)

    def wait_for_timeout(self, ms):
        pass

    def evaluate(self, script, arg=None):
        for key, value in self.answers.items():
            if script == key:
                return value() if callable(value) else value
        raise AssertionError("unexpected script: " + script[:60])

    def locator(self, selector):
        return Mock(count=Mock(return_value=0))


class ServicePageTests(unittest.TestCase):
    def test_meta_ai_reads_the_name_and_the_composer(self):
        state = dict(url="https://www.meta.ai/", composer=True, loginish=False, name=" สมชาย ", banner="")
        page = FakePage("https://www.meta.ai/", [dict(name="ecto_1_sess", value="x")], {meta_account._STATE_JS: state})
        self.assertTrue(meta_account.signed_in(page))
        found = meta_account.inspect(page, lambda status: None)
        self.assertEqual((found["name"], found["checks"]["make"]["ok"]), ("สมชาย", True))
        page.cookies = []
        self.assertFalse(meta_account.signed_in(page))
        with self.assertRaises(ServiceError):
            meta_account.verdict(dict(state, loginish=True), True)
        self.assertEqual(meta_account.verdict(dict(state, banner="You are out of credits"), True)
                         ["checks"]["make"]["kind"], "credit")

    def test_facebook_lists_the_pages_it_manages(self):
        rows = [dict(kind="page", id=P1["id"], name=P1["name"]), dict(kind="page", id="555", name="ตัวเอง"),
                dict(kind="group", id="777777", name="กลุ่ม"), dict(kind="page", id="", vanity="shop", name="ร้าน")]
        scroll = dict(moved=False, loading=False, more=False)
        page = FakePage("https://www.facebook.com/", [dict(name="c_user", value="555")], {
            facebook_account.ACCOUNT_JS: "สมชาย", facebook_account.PICTURES_JS: {},
            facebook_account.DISCOVER_JS: lambda: json.dumps(rows), facebook_account.SCROLL_JS: scroll})
        self.assertTrue(facebook_account.signed_in(page))
        with patch.object(facebook_account, "_resolve", return_value=""):
            found = facebook_account.inspect(page, lambda status: None)
        self.assertEqual(found["owner"], "555")
        self.assertEqual(found["pages"], [P1], "not the person, not a group, not an unresolved username")
        self.assertTrue(found["pagesScanComplete"])
        self.assertEqual(found["pagesUnresolved"], 1)
        self.assertIn(facebook_account.PAGES_URL, page.visits)

    def test_facebook_bounced_to_login_is_signed_out(self):
        page = FakePage("https://www.facebook.com/", [dict(name="c_user", value="555")],
                        {facebook_account.ACCOUNT_JS: ""},
                        redirects={facebook_account.PAGES_URL: "https://www.facebook.com/login/?next=x"})
        with self.assertRaises(ServiceError) as caught:
            facebook_account.inspect(page, lambda status: None)
        self.assertEqual(caught.exception.kind, "login")

    def test_facebook_pages_that_could_not_be_read_are_not_called_gone(self):
        account = dict(pages=[P1, P2])
        self.assertEqual(facebook_account.merge(account, fb_found(pages=()))["checks"]["post"]["reason"],
                         facebook_account.UNREAD)
        self.assertNotIn("pages", facebook_account.merge(account, fb_found(pages=())))
        partial = facebook_account.merge(account, fb_found(pages=(P1,), complete=False))
        self.assertEqual({p["id"] for p in partial["pages"]}, {P1["id"], P2["id"]})
        self.assertNotIn("pagesGone", partial)
        unread = facebook_account.merge(account, dict(fb_found(pages=(P1,)), pagesUnresolved=1))
        self.assertNotIn("pagesGone", unread, "the Page whose id could not be read may be the missing one")
        back = facebook_account.merge(dict(pages=[P1], pagesGone=[P2]), fb_found(pages=(P1, P2)))
        self.assertEqual(back["pagesGone"], [], "a Page that came back is no longer gone")

    def test_a_username_page_gets_its_id_only_when_certain(self):
        evidence = dict(href="https://www.facebook.com/shop/", meta=["100000000001"], route=[["100000000001", "Shop"]])
        self.assertEqual(facebook_account.pick_page_profile_id(evidence, "shop"), "100000000001")
        evidence["route"].append(["100000000002", "shop"])
        self.assertEqual(facebook_account.pick_page_profile_id(evidence, "shop"), "")
        self.assertEqual(facebook_account.pick_page_profile_id(dict(meta=["5"]), "shop", viewer="5"), "")

    def test_youtube_reads_channels_and_checks_studio(self):
        data = dict(loggedIn=True, email="me@gmail.com", channels=[
            dict(CH1, selected=True), dict(CH1, selected=False), dict(CH2, selected=False), dict(id="", name="")])
        page = FakePage("https://www.youtube.com/", [dict(name="LOGIN_INFO", value="x")],
                        {youtube_account.CHANNELS_JS: data, "() => !!(window.ytcfg && ytcfg.get && ytcfg.get('LOGGED_IN'))": True})
        self.assertTrue(youtube_account.signed_in(page))
        found = youtube_account.inspect(page, lambda status: None)
        self.assertEqual([c["id"] for c in found["channels"]], [CH1["id"], CH2["id"]])
        self.assertEqual((found["name"], found["owner"], found["studio"]), (CH1["name"], "me@gmail.com", ""))
        self.assertIn(youtube_account.STUDIO_URL, page.visits)

    def test_a_youtube_channel_is_known_by_its_id_even_when_the_menu_hides_it(self):
        seen_twice = [dict(CH1, id="", selected=False), dict(CH1, selected=True), dict(CH2, selected=False)]
        found = youtube_account.channels_from(dict(channels=seen_twice))
        self.assertEqual([(c["id"], c["selected"]) for c in found], [(CH1["id"], True), (CH2["id"], False)])
        page = FakePage("https://www.youtube.com/", [], {youtube_account.CHANNELS_JS: dict(
            loggedIn=True, channels=[dict(CH1, id="", selected=True)])},
            redirects={youtube_account.STUDIO_URL: "https://studio.youtube.com/channel/" + CH1["id"]})
        self.assertEqual(youtube_account.inspect(page, lambda status: None)["channels"][0]["id"], CH1["id"])

    def test_youtube_studio_that_will_not_open_holds_posting(self):
        self.assertEqual(youtube_account.studio_reason("https://www.youtube.com/create_channel"), youtube_account.NO_CHANNEL)
        self.assertEqual(youtube_account.studio_reason("https://accounts.google.com/x"), youtube_account.SIGNED_OUT)
        merged = youtube_account.merge({}, yt_found(studio=youtube_account.NO_STUDIO))
        self.assertEqual(merged["checks"]["post"], dict(ok=False, reason=youtube_account.NO_STUDIO))

    def test_youtube_with_another_channel_open_does_not_post_there(self):
        saved = dict(channel=dict(id=CH1["id"], name=CH1["name"]))
        merged = youtube_account.merge(saved, yt_found(channels=(CH1, CH2), selected=CH2["id"]))
        self.assertFalse(merged["checks"]["post"]["ok"])
        self.assertNotIn("channel", merged)

    def test_a_signed_out_youtube_says_so(self):
        page = FakePage("https://www.youtube.com/", [], {youtube_account.CHANNELS_JS: dict(loggedIn=False)})
        with self.assertRaises(ServiceError) as caught:
            youtube_account.inspect(page, lambda status: None)
        self.assertEqual(caught.exception.kind, "login")


class SharedProfileTests(unittest.TestCase):
    def test_a_shared_profile_is_checked_with_the_same_page_checks(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / "persist-meta_ai-studio"
            account = dict(id="a" * 32, service="ai", sharedProfile=str(folder))
            state = dict(url="https://www.meta.ai/", composer=True, loginish=False, name="สมชาย", banner="")
            page = FakePage("about:blank", [dict(name="ecto_1_sess", value="x")], {meta_account._STATE_JS: state})
            tab = Mock()
            tab.return_value.__enter__ = Mock(return_value=page)
            tab.return_value.__exit__ = Mock(return_value=False)
            with patch.object(shared_logins, "discover", return_value=[account]), \
                    patch.object(account_checks.chrome_session, "tab", tab):
                found = shared_logins.check(account, lambda status: None)
            self.assertEqual(found["checks"]["make"]["ok"], True)
            page.cookies = []
            with patch.object(shared_logins, "discover", return_value=[account]), \
                    patch.object(account_checks.chrome_session, "tab", tab), self.assertRaises(ServiceError):
                shared_logins.check(account, lambda status: None)


class Recording(AnyProvider):
    def __init__(self, engine):
        super().__init__(engine)
        self.calls = []
        self.done = threading.Event()

    def connect(self, account, progress, cancel=None, *, recheck=False):
        self.calls.append((account["service"], recheck))
        self.done.set()


class RecheckApiTests(unittest.TestCase):
    provider = Recording

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.server = build_server(0, temp.name, account_factory=lambda data, port: Mock(),
                                   provider_factory=self.provider, scanner_factory=lambda: Mock())
        self.server.account.allowed.return_value = True
        self.server.account.check.return_value = {"allowed": True}
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.engine = self.server.engine

    def stop(self, thread):
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.engine.close()

    def post(self, value):
        request = Request(self.base + "/api/action", data=json.dumps(value).encode(),
                          headers={"X-App-Token": self.server.token})
        try:
            with urlopen(request) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_a_recheck_looks_in_the_background(self):
        account = self.engine.action(dict(action="account", service="yt", name="ช่อง"))
        for action in ("accountRecheck", "reloadPages"):
            self.engine.provider.done.clear()
            status, answer = self.post(dict(action=action, id=account["id"]))
            self.assertEqual(status, 200, answer)
            self.assertTrue(self.engine.provider.done.wait(5))
        self.assertEqual(self.engine.provider.calls, [("yt", True), ("yt", True)])

    def test_reloading_a_list_is_only_for_pages_and_channels(self):
        account = self.engine.action(dict(action="account", service="ai", name="เมต้า"))
        status, answer = self.post(dict(action="reloadPages", id=account["id"]))
        self.assertEqual(status, 400, answer)
        self.assertEqual(self.engine.provider.calls, [])


class ProductionRecheckApiTests(RecheckApiTests):
    class provider(Recording):
        def capabilities(self):
            return capabilities.production()

    def test_a_recheck_looks_in_the_background(self):
        account = self.engine.action(dict(action="account", service="yt", name="ช่อง"))
        status, answer = self.post(dict(action="accountRecheck", id=account["id"]))
        self.assertEqual(status, 409, answer)
        self.assertEqual(answer["code"], "NOT_AVAILABLE")
        self.assertEqual(self.engine.provider.calls, [])

    def test_reloading_a_list_is_only_for_pages_and_channels(self):
        pass


if __name__ == "__main__":
    unittest.main()
