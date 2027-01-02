"""Only temporary SQLite, fake listings, fake publication receipts and an adjustable clock."""
from contextlib import nullcontext
from datetime import timedelta
from io import BytesIO
import json
from unittest.mock import patch

from PIL import Image

import product_reserve as stock
from product_lists import Blacklist, entry_of, PRODUCT
from providers import Provider
import shopee_api as api
from shopee_search import LinkMemory
from test_engine import QueueCase
from test_shopee import FakePortal, offer


class SupplyPortal(FakePortal):
    def image(self, url):
        out = BytesIO()
        Image.new("RGB", (8, 8)).save(out, "PNG")
        return out.getvalue(), ".png"

    def resolve(self, url):
        return "777", url.split("/x")[-1]


class LocalProvider(Provider):
    MODE = "development"

    def __init__(self, engine, portal, posts):
        super().__init__(engine)
        self.portal, self.posts = portal, posts

    def capabilities(self):
        return None

    def template_state(self):
        return dict(ids=["authentic"], templates=[], synced=True, ownRead=True)

    def open_portal(self, account):
        return nullcontext(self.portal)

    def perform(self, task, state, step):
        if step == "search":
            return self._search(task, state)
        return self.posts.perform(task, state, step)

    def incident(self, task, kind):
        pass


class StockTests(QueueCase):
    def setUp(self):
        super().setUp()
        self.shop = SupplyPortal([offer(n, shop=777) for n in range(1000, 1060)])
        self.install()
        self.engine.set_account("sp1", email="shopA", connected=True)
        self.edit(productRules=dict(terms="", repeat=7), reserveTarget=24,
                  schedule=dict(times=["21:00"], lead=60, jitter=0))

    def install(self):
        self.real = self.engine.provider = LocalProvider(self.engine, self.shop, self.provider)

    def edit(self, **value):
        self.engine.action(dict(action="row", id=self.row_id, value=value))

    def ready(self):
        state = self.engine.snapshot()
        stock.describe(self.engine, state)
        return state["rows"][0]["reserveStatus"]["ready"]

    def counts(self):
        state = self.engine.snapshot()
        stock.describe(self.engine, state)
        status = state["rows"][0]["reserveStatus"]
        return tuple(status[k] for k in ("discovered", "passed", "pending", "ready"))

    def test_new_flow_refills_on_non_posting_days_and_resumes_after_restart(self):
        day = (self.now.weekday() + 3) % 7
        self.row_id = self.add_row(productRules=dict(terms="", repeat=7),
                                   schedule=dict(times=["09:00"], lead=0, jitter=0, days=[day]))
        row = self.engine.snapshot()["rows"][-1]
        self.assertTrue(row["reserveAuto"])
        self.assertEqual(row["reserveTarget"], 100)
        self.drain(2)
        self.assertFalse(self.shop.fetched)
        self.run_row()
        self.drain(2)
        self.assertEqual(len(self.shop.linked), 5)
        self.engine.close()
        self.engine = self.open_engine()
        self.install()
        self.now += timedelta(seconds=stock.INTERVAL - 1)
        self.drain(2)
        self.assertEqual(len(self.shop.linked), 5)
        self.now += timedelta(seconds=1)
        self.drain(2)
        self.assertEqual(len(self.shop.linked), 10)
        self.assertFalse(self.engine.snapshot()["tasks"])
        self.assertFalse(self.provider.calls)
        self.engine.action(dict(action="pause", id=self.row_id))
        self.now += timedelta(seconds=stock.INTERVAL)
        self.drain(2)
        self.assertEqual(len(self.shop.linked), 10)

    def test_legacy_rows_and_queued_search_inherit_only_missing_settings(self):
        self.run_row()
        with patch.object(stock, "claim", return_value=None):
            self.drain(1)
        self.add_row(reserveTarget=0)
        self.add_row(reserveTarget=30)
        self.add_row()
        with self.engine.lock:
            state = self.engine.get("state")
            task = next(t for t in state["tasks"] if t["row"] == self.row_id)
            self.assertEqual(task["stage"], "search")
            for config in (state["rows"][0], state["rows"][-1], task["config"]):
                config.pop("reserveAuto", None)
                config.pop("reserveTarget", None)
            self.engine.commit(state)
        self.engine.close()
        self.engine = self.open_engine()
        self.install()
        rows = self.engine.snapshot()["rows"]
        self.assertEqual([r["reserveTarget"] for r in rows], [100, 0, 30, 100])
        self.assertEqual([r["reserveAuto"] for r in rows], [True, False, False, True])
        self.assertEqual([r["active"] for r in rows], [True, False, False, False])
        self.assertEqual(self.task()["id"], task["id"])
        self.assertEqual(self.task()["config"]["reserveTarget"], 100)
        self.assertTrue(self.task()["config"]["reserveAuto"])

    def test_resume_uses_stock_for_existing_queue_and_refills_when_cooldown_ends(self):
        self.edit(reserveAuto=True, schedule=dict(times=["13:30", "19:00", "21:30", "23:30"],
                                                  lead=40, jitter=0, days=[self.now.weekday()]))
        self.fill(19)
        self.engine.action(dict(action="pause", id=self.row_id))
        self.edit(primeReserve=True)
        self.now = self.now.replace(hour=12, minute=44)
        end = self.now.replace(hour=18, minute=28)
        self.real.cooldown.start("sp1", int((end - self.now).total_seconds()))
        keys = [t["key"] for t in self.engine.snapshot()["tasks"]]
        self.assertEqual(len(keys), 4)
        self.run_row()
        with patch.object(self.real, "open_portal", side_effect=AssertionError("cooldown")) as opened:
            self.now = self.now.replace(minute=50)
            self.drain(6)
            self.assertEqual(self.ready(), 18)
            self.assertEqual(self.task()["stage"], "publish")
            self.now = self.now.replace(hour=13, minute=30)
            self.drain(5)
            self.assertEqual(self.legs(), dict(fb="done", yt="done", ph="done"))
            self.now = end - timedelta(minutes=8)
            self.drain(6)
            self.assertEqual(self.ready(), 17)
            opened.assert_not_called()
        self.now = end
        self.drain(3)
        self.assertEqual(self.ready(), 22)
        state = self.engine.snapshot()
        self.assertTrue(state["rows"][0]["active"])
        self.assertEqual([t["key"] for t in state["tasks"]], keys)

    def test_batch_filters_counts_and_saves_before_first_link_and_after_each_success(self):
        self.shop.rows = self.shop.rows[:9] + [self.shop.rows[0]]
        Blacklist(self.root).add([entry_of(api.product(self.shop.rows[0], extra=False), PRODUCT)], self.now.isoformat())
        self.edit(reserveTarget=6, primeReserve=True)
        attempted, make = [], self.shop.link

        def check(shop, item):
            attempted.append(self.counts())
            return make(shop, item)

        with patch.object(self.shop, "link", side_effect=check):
            self.drain(2)
            self.assertEqual(attempted, [(9, 8, 8-i, i) for i in range(5)])
            self.assertEqual(self.counts(), (9, 8, 3, 5))
            self.now += timedelta(seconds=stock.INTERVAL-1)
            self.drain(2)
            self.assertEqual(len(attempted), 5)
            self.now += timedelta(seconds=1)
            self.drain(2)
            self.assertEqual(self.counts(), (9, 8, 2, 6))
            self.assertEqual(len(attempted), 6)
        self.assertEqual(len(self.shop.fetched), 1)
        self.assertFalse(self.engine.snapshot()["rows"][0].get("primeReserve"))
        self.assertFalse(self.provider.calls)

    def test_busy_on_third_link_keeps_two_and_resumes_from_queue_after_restart(self):
        self.edit(reserveAuto=True, primeReserve=True)
        make = self.shop.link

        def interrupt(shop, item):
            if len(self.shop.linked) == 2:
                raise api.ShopeeBusy("antibot", 1200)
            return make(shop, item)

        with patch.object(self.shop, "link", side_effect=interrupt) as request:
            self.drain(2)
            self.assertEqual(request.call_count, 3)
        self.assertEqual(self.counts(), (60, 60, 58, 2))
        self.engine.close()
        self.engine = self.open_engine()
        self.install()
        self.now += timedelta(minutes=15)
        with patch.object(self.real, "open_portal", side_effect=AssertionError("cooldown")) as opened:
            self.drain(2)
            opened.assert_not_called()
        self.assertEqual(self.real.cooldown.remaining("sp1"), 300)
        self.now += timedelta(minutes=5)
        with patch.object(self.real, "classify", side_effect=AssertionError("already classified")):
            self.drain(2)
        self.assertEqual(self.counts(), (60, 60, 53, 7))
        self.assertEqual(len(set(self.shop.linked)), 7)
        self.assertEqual(len(self.shop.fetched), 1)

    def test_throttled_link_check_stops_without_requesting_the_rest(self):
        self.edit(reserveAuto=True, primeReserve=True)
        with patch.object(self.shop, "resolve", side_effect=api.ShopeeBusy("http_429", 300)) as resolve:
            self.drain(2)
            self.assertEqual(resolve.call_count, 1)
        self.assertEqual(len(self.shop.linked), 1)
        self.assertEqual(self.counts(), (60, 60, 60, 0))
        self.assertEqual(self.real.cooldown.remaining("sp1"), 300)

    def test_image_throttle_before_first_link_keeps_queue_and_sets_pause(self):
        self.edit(reserveAuto=True, primeReserve=True)
        with patch.object(self.shop, "image", side_effect=api.ShopeeBusy("http_429", 300)) as image:
            self.drain(2)
            self.assertEqual(image.call_count, 1)
        self.assertEqual(self.shop.linked, [])
        self.assertEqual(self.counts(), (60, 60, 60, 0))
        self.assertEqual(self.real.cooldown.remaining("sp1"), 300)

    def test_captcha_during_batch_stops_immediately_and_leaves_unused_products_pending(self):
        from errors import ServiceError
        self.edit(reserveAuto=True, primeReserve=True)
        with patch.object(self.shop, "link", side_effect=["https://s.shopee.co.th/x1000",
                                                         ServiceError("captcha", "ยืนยัน")]) as request:
            self.drain(2)
            self.now += timedelta(minutes=15)
            self.drain(2)
            self.assertEqual(request.call_count, 2)
        self.assertEqual(self.engine.snapshot()["holds"]["sp1"], "captcha")
        self.assertEqual(self.counts(), (60, 60, 59, 1))
        self.assertEqual(self.real.cooldown.remaining("sp1"), 0)

    def test_flow_search_keeps_the_rest_and_merges_new_results_without_extending_old_entries(self):
        self.shop.rows = self.shop.rows[:8]
        self.engine.action(dict(action="test", id=self.row_id, fresh=True, publish=True))
        self.drain(6)
        self.assertEqual(self.counts(), (8, 8, 7, 0))
        state = self.engine.snapshot()
        row = state["rows"][0]
        job = dict(id=row["id"], scope=stock.scope(state, row))
        items = stock._batch(self.engine, job, self.now)["items"]
        self.now += timedelta(hours=1)
        stock.remember(self.engine, job, self.now, dict(items=items[2:5], candidates=items[2:4]))
        self.assertEqual(self.counts(), (3, 2, 6, 0))
        self.now += timedelta(hours=5)
        self.assertEqual(self.counts(), (3, 2, 2, 0))
        self.now += timedelta(hours=1)
        self.assertEqual(self.counts(), (None, None, 0, 0))

    def test_old_queue_only_counts_waiting_entries_without_guessing_last_search_total(self):
        self.edit(reserveAuto=True, primeReserve=True)
        self.drain(2)
        state = self.engine.snapshot()
        row = state["rows"][0]
        job = dict(id=row["id"], scope=stock.scope(state, row))
        pending = stock._batch(self.engine, job, self.now)["items"]
        stored = [json.loads(record[0]) for record in self.engine.sql.execute("SELECT product FROM product_reserve")]
        with self.engine.sql:
            self.engine.sql.execute("UPDATE reserve_candidates SET candidates=?", (json.dumps(stored + pending),))
        self.assertEqual(self.counts(), (None, None, 55, 5))
        self.now += timedelta(seconds=stock.INTERVAL)
        self.drain(2)
        self.assertEqual(self.counts(), (None, None, 50, 10))
        self.assertEqual(len(set(self.shop.linked)), 10)

    def fill(self, n):
        self.run_row()
        # Seed partial inventories for hold tests without making extra link attempts.
        for offset in range(0, n, stock.BATCH_SIZE):
            with patch.object(stock, "BATCH_SIZE", min(stock.BATCH_SIZE, n - offset)):
                self.drain(2)
            self.now += timedelta(seconds=stock.INTERVAL)
        self.assertEqual(self.ready(), n, self.engine.snapshot()["rows"][0].get("reserveCheck"))
        self.assertFalse(self.provider.calls)

    def paused_with_stock(self):
        self.fill(3)
        self.engine.action(dict(action="pause", id=self.row_id))
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["sp1"] = "captcha"
            self.engine.commit(state)
        self.real.cooldown.start("sp1", 1200)

    def test_play_with_stock_during_hold_survives_start_and_spends_one_per_post(self):
        self.paused_with_stock()
        self.edit(schedule=dict(times=[self.now.strftime("%H:%M")], lead=0, jitter=0))
        with patch.object(self.real, "open_portal", side_effect=AssertionError("no live access")) as opened:
            self.engine.action(dict(action="run", id=self.row_id, fresh=True))
            self.drain()
            self.assertEqual(self.task()["stage"], "done")
            self.assertEqual(self.ready(), 2)
            self.assertTrue(self.task()["fromReserve"])
            self.assertEqual(self.engine.snapshot()["holds"]["sp1"], "captcha")
            self.assertEqual(self.real.cooldown.remaining("sp1"), 1200)
            opened.assert_not_called()

    def test_preview_borrows_and_publish_once_uses_one_during_pause(self):
        self.paused_with_stock()
        with patch.object(self.real, "open_portal", side_effect=AssertionError("no live access")) as opened:
            for publish in (False, True):
                self.engine.action(dict(action="test", id=self.row_id, fresh=True, publish=publish))
                self.drain()
                self.assertEqual(self.ready(), 2 if publish else 3)
                self.assertEqual(self.engine.snapshot()["holds"]["sp1"], "captcha")
            self.assertEqual(self.provider.steps().count("ph"), 1)
            opened.assert_not_called()

    def test_ready_local_item_does_not_wait_for_open_verification_window(self):
        self.paused_with_stock()
        self.engine.action(dict(action="test", id=self.row_id, fresh=True, publish=True))
        with patch.object(self.real, "open_portal", side_effect=AssertionError("no access")) as opened:
            with self.engine.lock:
                self.engine.busy.add("sp1")
                state = self.engine.get("state")
                jobs = self.engine._claim(state, self.now)
                self.engine.commit(state)
                self.assertEqual(len(jobs), 1)
                task, step, keys = jobs[0]
                self.assertTrue(task["reserveOnly"])
                self.assertNotIn("sp1", keys)
            self.engine.execute(task, step, keys)
            self.assertIn("sp1", self.engine.busy)
            self.engine.busy.discard("sp1")
            self.assertEqual(self.ready(), 2)
            opened.assert_not_called()

    def test_preflight_uses_the_verified_count_and_preserves_the_hold(self):
        import readiness
        import shopee_limits
        self.paused_with_stock()
        state = self.engine.snapshot()
        stock.describe(self.engine, state)
        shopee_limits.describe(self.real, state)
        item = readiness._account_item(state, state["rows"][0], "sp")
        self.assertFalse(item["must"])
        self.assertIn("3 รายการ", item["text"])
        self.assertIn("พักค้นหา", item["text"])
        self.assertNotIn("ยืนยันตัวตน", item["text"])
        self.assertEqual(state["holds"]["sp1"], "captcha")

    def test_empty_stock_does_not_dismiss_challenge_or_start_test(self):
        self.paused_with_stock()
        self.now += timedelta(hours=49)
        self.assertEqual(self.ready(), 0)
        before = self.engine.snapshot()["tasks"]
        with self.assertRaisesRegex(ValueError, "ยืนยันตัวตน"):
            self.engine.action(dict(action="test", id=self.row_id, fresh=True, publish=True))
        self.assertEqual(self.engine.snapshot()["holds"]["sp1"], "captcha")
        self.assertEqual(self.engine.snapshot()["tasks"], before)

    def test_known_owner_list_denied_can_use_only_local_stock_without_changing_login(self):
        import account_checks
        import readiness
        import shopee_limits
        from errors import ServiceError
        self.paused_with_stock()
        self.now += timedelta(minutes=21)
        self.engine.set_account("sp1", connected=True, email="shopA", owner="shopA")
        account = next(a for a in self.engine.snapshot()["accounts"] if a["id"] == "sp1")
        account_checks.record_failure(self.engine, account, ServiceError("login", api.LIST_DENIED))
        self.assertEqual(self.ready(), 3)
        state = self.engine.snapshot()
        shopee_limits.describe(self.real, state)
        stock.describe(self.engine, state)
        item = readiness._account_item(state, state["rows"][0], "sp")
        self.assertFalse(item["must"])
        self.assertIn("3 รายการ", item["text"])
        with patch.object(self.real, "open_portal", side_effect=AssertionError("no live access")) as opened:
            self.engine.action(dict(action="test", id=self.row_id, publish=True, fresh=True))
            self.drain()
            self.assertEqual(self.ready(), 2)
            self.assertEqual(self.provider.steps().count("ph"), 1)
            self.assertEqual(self.engine.snapshot()["holds"]["sp1"], "login")
            account_checks.record_failure(self.engine, account, ServiceError("login", "signed out"))
            self.assertEqual(self.ready(), 0)
            with self.assertRaises(ValueError):
                self.run_row()
            opened.assert_not_called()

    def test_24_distinct_hourly_jobs_72_receipts_after_restart_during_challenge(self):
        self.fill(24)
        self.drain()
        self.assertEqual(len(self.shop.linked), 24)
        self.assertLess(len(self.shop.fetched), 24)
        self.engine.action(dict(action="pause", id=self.row_id))
        self.edit(schedule=dict(times=[f"{n:02}:00" for n in range(24)], lead=0, jitter=0))
        self.engine.close()
        self.engine = self.open_engine()
        self.install()
        self.assertEqual(self.ready(), 24)
        # Five refill rounds finish at 09:50. Begin the simulation on the next hour.
        self.now += timedelta(minutes=(-self.now.minute) % 60)
        self.engine.action(dict(action="run", id=self.row_id, fresh=True))
        with self.engine.lock:
            s = self.engine.get("state")
            s["holds"]["sp1"] = "captcha"
            self.engine.commit(s)
        with patch.object(self.real, "open_portal", side_effect=AssertionError("no live access")) as opened:
            for n in range(24):
                self.drain(5)
                self.assertEqual(self.ready(), 23-n)
                self.now += timedelta(hours=1)
            self.drain(5)
            opened.assert_not_called()
        state = self.engine.snapshot()
        self.assertEqual(state["holds"]["sp1"], "captcha")
        done = [t for t in state["tasks"] if t["stage"] == "done"]
        self.assertEqual(len(done), 24)
        self.assertEqual(len({t["product"]["url"] for t in done}), 24)
        for t in done:
            self.assertTrue(t["fromReserve"])
            self.assertEqual(t["affiliate"], "https://s.shopee.co.th/x" + t["product"]["itemId"])
            with Image.open(self.engine.root / "tasks" / t["id"] / "reference.jpg") as image:
                self.assertEqual(image.format, "JPEG")
        for dest in ("fb", "yt", "ph"):
            self.assertEqual(self.provider.steps().count(dest), 24)

    def test_30_target_stops_when_full_and_replaces_one_used_item(self):
        self.edit(reserveTarget=30)
        self.fill(30)
        self.drain(2)
        self.assertEqual(len(self.shop.linked), 30)
        self.assertEqual(len(set(self.shop.linked)), 30)
        self.now = self.now.replace(hour=20, minute=0)
        self.drain(6)
        self.assertEqual(self.task()["stage"], "publish")
        self.assertEqual(self.ready(), 30)
        self.assertEqual(len(self.shop.linked), 31)
        self.assertEqual(len(set(self.shop.linked)), 31)
        self.assertNotIn("fb", self.provider.steps())

    def test_raise_to_50_keeps_items_and_pacing_and_stops_without_posting(self):
        self.edit(reserveTarget=30, primeReserve=True)
        self.drain(2)
        self.assertEqual(self.ready(), 5)
        before = self.engine.snapshot()["rows"][0]
        self.edit(reserveTarget=50)
        self.drain(2)
        self.assertEqual(self.ready(), 5)
        self.assertEqual(len(self.shop.linked), 5)
        for _ in range(9):
            self.now += timedelta(seconds=stock.INTERVAL)
            self.drain(2)
        self.assertEqual(self.ready(), 50)
        self.assertEqual(len(self.shop.linked), 50)
        self.assertEqual(len(set(self.shop.linked)), 50)
        state = self.engine.snapshot()
        row = state["rows"][0]
        self.assertEqual(row["schedule"], before["schedule"])
        self.assertFalse(row["active"])
        self.assertFalse(row.get("primeReserve"))
        self.assertFalse(state["tasks"])
        self.assertFalse(self.provider.calls)

    def test_prime_without_activating_flow_obeys_wait_then_stops_at_target(self):
        initial = self.engine.snapshot()["rows"][0]["schedule"]
        self.edit(reserveTarget=30, primeReserve=True)
        self.real.cooldown.start("sp1", 1200)
        self.drain(2)
        self.assertFalse(self.shop.fetched)
        self.now += timedelta(minutes=20)
        for _ in range(6):
            self.drain(2)
            self.now += timedelta(seconds=stock.INTERVAL)
        self.assertEqual(self.ready(), 30)
        self.now += timedelta(days=3)
        self.drain(2)
        self.assertEqual(self.ready(), 0)
        self.assertEqual(stock._stored(self.engine, self.now), {self.row_id: 30})
        self.now += timedelta(days=4)
        self.assertEqual(stock._stored(self.engine, self.now), {})
        state = self.engine.snapshot()
        row = state["rows"][0]
        self.assertEqual(row["schedule"], initial)
        self.assertFalse(row.get("primeReserve"))
        self.assertFalse(row["active"])
        self.assertFalse(state["tasks"])
        self.assertFalse(self.provider.calls)
        self.assertEqual(len(self.shop.linked), 30)

    def test_paused_prime_survives_restart_and_requires_login_even_after_cooldown(self):
        self.edit(reserveTarget=30, primeReserve=True)
        with self.engine.lock:
            state = self.engine.get("state")
            state["holds"]["sp1"] = "captcha"
            self.engine.commit(state)
        self.real.cooldown.start("sp1", 21600)
        self.engine.close()
        self.engine = self.open_engine()
        self.install()
        with patch.object(self.real, "open_portal") as opened:
            self.drain(2)
            self.now += timedelta(hours=7)
            self.drain(2)
            opened.assert_not_called()
        self.engine.clear_hold("sp1")
        self.drain(2)
        self.assertEqual(self.ready(), 5)
        state = self.engine.snapshot()
        self.assertFalse(state["rows"][0]["active"])
        self.assertFalse(state["tasks"])
        self.assertFalse(self.provider.calls)

    def test_no_further_requests_after_challenge_but_existing_reserve_works(self):
        from errors import ServiceError
        self.fill(1)
        with patch.object(self.shop, "link", side_effect=ServiceError("captcha", "ยืนยันตัวตน")) as link:
            self.drain(2)
            self.now += timedelta(hours=2)
            self.drain(2)
            self.assertEqual(link.call_count, 1)
        self.assertEqual(self.engine.snapshot()["holds"].get("sp1"), "captcha")
        self.now = self.now.replace(hour=20, minute=0)
        with patch.object(self.real, "open_portal") as opened:
            self.drain(4)
            opened.assert_not_called()
        self.assertEqual(self.task()["stage"], "publish")
        self.assertEqual(self.ready(), 0)

    def test_blocked_and_replaced_links_cannot_be_used_during_cooldown(self):
        self.fill(3)
        items = [api.product(row, extra=False) for row in self.shop.rows[:3]]
        self.assertEqual(self.shop.linked, [p["itemId"] for p in items])
        Blacklist(self.root).add([entry_of(items[0], PRODUCT)], self.now.isoformat())
        LinkMemory(self.root).forget("sp1", "shopA", items[1])
        self.assertEqual(self.ready(), 1)
        self.now = self.now.replace(hour=20, minute=0)
        self.real.cooldown.start("sp1", 21600)
        with patch.object(self.real, "open_portal") as opened:
            self.drain()
            opened.assert_not_called()
        self.assertEqual(self.task()["product"]["itemId"], items[2]["itemId"])
        self.assertEqual(self.task()["stage"], "publish")
        self.assertEqual(self.ready(), 0)
        self.assertEqual(self.real.cooldown.remaining("sp1"), 21600)

    def test_no_refill_while_paused_and_no_stale_or_cross_owner_use(self):
        self.fill(2)
        self.engine.action(dict(action="pause", id=self.row_id))
        self.drain(2)
        self.assertEqual(len(self.shop.linked), 2)
        self.engine.set_account("sp1", email="shopB")
        self.assertEqual(self.ready(), 0)
        self.engine.set_account("sp1", email="shopA")
        self.assertEqual(self.ready(), 2)
        self.now += timedelta(hours=48)
        self.assertEqual(self.ready(), 0)

    def test_unverified_and_misdirected_links_do_not_count(self):
        self.run_row()
        for target in (None, ("777", "wrong")):
            with patch.object(self.shop, "resolve", return_value=target):
                self.drain(2)
            self.assertEqual(self.ready(), 0)
            self.now += timedelta(seconds=stock.INTERVAL)
        self.drain(2)
        self.assertEqual(self.ready(), 5)
        self.assertEqual(len(self.shop.linked), 15)
        self.assertEqual(self.counts(), (60, 60, 50, 5))

    def test_rejection_stops_fill_and_does_not_create_jobs_or_move_pause(self):
        self.run_row()
        with patch.object(self.shop, "fetch", side_effect=api.ShopeeBusy("antibot", 1200)) as pull:
            self.drain(2)
            self.now += timedelta(minutes=11)
            self.drain(2)
            self.assertEqual(pull.call_count, 1)
        self.assertEqual(self.real.cooldown.remaining("sp1"), 540)
        self.assertEqual(self.ready(), 0)
        self.assertEqual(len(self.engine.snapshot()["tasks"]), 2)
        self.assertFalse(self.provider.calls)

    def test_auto_120_in_96_slots_uses_only_one_item_per_clip_and_batches_survive_restart(self):
        self.shop.rows = [offer(n, shop=777) for n in range(1000, 1140)]
        times = [f"{i//4:02}:{i%4*15:02}" for i in range(96)]
        self.edit(schedule=dict(times=times, lead=60, jitter=0), reserveAuto=True, primeReserve=True)
        self.drain(2)
        self.assertEqual(len(self.shop.fetched), 1)
        self.engine.close()
        self.engine = self.open_engine()
        self.install()
        with patch.object(self.real, "classify", side_effect=AssertionError("reuse previous results")):
            self.now += timedelta(seconds=stock.INTERVAL)
            self.drain(2)
            self.assertEqual(self.ready(), 10)
        for _ in range(22):
            self.now += timedelta(seconds=stock.INTERVAL)
            self.drain(2)
        state = self.engine.snapshot()
        row = state["rows"][0]
        self.assertEqual(row["reserveTarget"], 120)
        self.assertFalse(row.get("primeReserve"))
        self.assertFalse(row["active"])
        self.assertEqual(self.ready(), 120)
        self.assertEqual(len(set(self.shop.linked)), 120)
        self.assertEqual(len(self.shop.linked), 120)
        self.assertLessEqual(len(self.shop.fetched), 4)
        self.assertFalse(state["tasks"])
        self.assertFalse(self.provider.calls)
        with self.assertRaises(ValueError):
            self.edit(schedule=dict(times=times+["23:59"], lead=60, jitter=0))

    def test_restart_raises_old_auto_target_without_touching_stock_schedule_or_pause(self):
        schedule = dict(times=["07:00", "10:00", "13:00", "16:00", "19:00"], lead=60, jitter=0, days=[3])
        self.edit(schedule=schedule, reserveAuto=True, primeReserve=True)
        with patch.object(stock, "BATCH_SIZE", 3):
            self.drain(2)
            self.now += timedelta(seconds=stock.INTERVAL)
        self.assertEqual(self.ready(), 3)
        self.add_row(reserveTarget=6)
        self.add_row(reserveTarget=0)
        self.add_row(reserveAuto=True)
        self.real.cooldown.start("sp1", 3600)
        with self.engine.lock:
            state = self.engine.get("state")
            row = state["rows"][0]
            row["reserveTarget"] = 50
            state["rows"][3].update(reserveTarget=2, reserveCheck=dict(full=True, next=123))
            self.engine.commit(state)
        self.engine.close()
        self.engine = self.open_engine()
        self.install()
        rows = self.engine.get("state")["rows"]
        self.assertEqual([r["reserveTarget"] for r in rows], [100, 6, 0, 100])
        self.assertEqual(rows[0], dict(row, reserveTarget=100))
        self.assertTrue(rows[0]["primeReserve"])
        self.assertFalse(rows[0]["active"])
        self.assertFalse(rows[3].get("primeReserve"))
        self.assertEqual(rows[3]["reserveCheck"], dict(next=123))
        with patch.object(self.real, "open_portal", side_effect=AssertionError("timed pause")) as portal:
            self.drain(2)
            portal.assert_not_called()
        self.assertEqual(self.ready(), 3)
        self.assertEqual(self.real.cooldown.remaining("sp1"), 3600)
        self.now += timedelta(hours=1)
        self.drain(2)
        self.assertEqual(self.ready(), 8)
        self.assertFalse(self.engine.snapshot()["tasks"])
        self.assertFalse(self.provider.calls)

    def test_auto_recalculates_after_edits_and_manual_is_independent(self):
        self.edit(reserveAuto=True)
        for step, expected in ((120, 100), (60, 100), (45, 100), (30, 100), (20, 100), (18, 100), (17, 107), (15, 120)):
            times = [f"{i//60:02}:{i%60:02}" for i in range(0, 1440, step)]
            self.edit(schedule=dict(times=times, lead=60, jitter=0))
            self.assertEqual(self.engine.snapshot()["rows"][0]["reserveTarget"], expected)
        self.edit(reserveAuto=False, reserveTarget=120)
        self.edit(schedule=dict(times=["01:00"], lead=10, jitter=0))
        self.assertEqual(self.engine.snapshot()["rows"][0]["reserveTarget"], 120)
        self.edit(reserveAuto=True, reserveTarget=1000)
        self.assertEqual(self.engine.snapshot()["rows"][0]["reserveTarget"], 100)
        with self.assertRaises(ValueError):
            self.edit(reserveAuto=False, reserveTarget=121)

    def test_shared_limit_counts_paused_flows_and_recovers_space_after_expiry(self):
        self.edit(reserveAuto=True, primeReserve=True)
        self.assertEqual(stock.RESERVE_POOL_LIMIT, 1000)
        peers = [self.add_row(reserveAuto=True) for _ in range(10)]
        # 999 occupied slots in paused sets. The oldest one expires after 15 minutes.
        with self.engine.lock, self.engine.sql:
            self.engine.sql.executemany("INSERT INTO product_reserve VALUES (?,?,?,?,?,?,?)", [
                (peers[i//100], "fixture", str(i), self.now.timestamp() - (stock.LIFETIME-900 if i == 0 else 0),
                 "{}", "test", b"photo") for i in range(999)])
        self.drain(2)
        self.assertEqual(self.ready(), 1)
        self.now += timedelta(minutes=10)
        with patch.object(self.real, "open_portal", side_effect=AssertionError("full pool")) as opened:
            self.drain(2)
            opened.assert_not_called()
        state = self.engine.snapshot()
        stock.describe(self.engine, state)
        self.assertEqual(state["reservePool"], dict(used=1000, limit=1000))
        self.assertTrue(state["rows"][0]["primeReserve"])
        self.assertTrue(state["rows"][0]["reserveStatus"]["poolFull"])
        self.now += timedelta(minutes=5)
        self.drain(2)
        self.assertEqual(self.ready(), 2)
        self.assertEqual(sum(stock._stored(self.engine, self.now).values()), 1000)
        self.assertEqual(self.engine.sql.execute("SELECT COUNT(*) FROM product_reserve").fetchone()[0], 1000)
        self.assertEqual(len(self.shop.linked), 2)
        self.assertFalse(self.engine.snapshot()["tasks"])

    def test_fill_each_flow_to_100_before_allocating_extra_space(self):
        self.edit(reserveTarget=120, primeReserve=True)
        second = self.add_row(reserveAuto=True)
        self.engine.action(dict(action="row", id=second, value=dict(primeReserve=True)))
        with self.engine.lock, patch.object(stock, "_inventory", side_effect=[(100, 0, 900), (99, 0, 86400)]):
            claim = stock.claim(self.engine, self.engine.get("state"), self.now)
        self.assertEqual(claim[0]["id"], second)

    def test_100_per_flow_is_shared_across_three_destinations(self):
        self.shop.rows = [offer(n, shop=777) for n in range(1000, 1110)]
        self.edit(reserveAuto=True, primeReserve=True,
                  schedule=dict(times=["07:00","10:00","13:00","16:00","19:00"], lead=60, jitter=0))
        for _ in range(21):
            self.drain(2)
            self.now += timedelta(seconds=stock.INTERVAL)
        state = self.engine.snapshot()
        stock.describe(self.engine, state)
        self.assertEqual(state["reservePool"], dict(used=100, limit=1000))
        self.assertEqual(self.ready(), 100)
        self.assertFalse(state["rows"][0].get("primeReserve"))
        self.assertEqual(len(self.shop.linked), 100)
        self.assertFalse(state["tasks"])
        self.engine.action(dict(action="test", id=self.row_id, fresh=True, publish=True))
        self.drain(8)
        self.assertEqual(self.ready(), 99)
        self.assertEqual(self.legs(), dict(fb="done", yt="done", ph="done"))

    def test_fewest_hours_first_shared_account_respects_pacing_and_warns_at_six(self):
        self.edit(schedule=dict(times=["21:00"], lead=0, jitter=0))
        second = self.add_row(schedule=dict(times=["14:00","14:10","14:20","14:30","14:40","15:00"], lead=60, jitter=0),
                              productRules=dict(terms=""), reserveAuto=True)
        self.run_row()
        self.engine.action(dict(action="run", id=second))
        self.drain(2)
        state = self.engine.snapshot()
        stock.describe(self.engine, state)
        first, other = [row["reserveStatus"] for row in state["rows"]]
        self.assertEqual((first["ready"],other["ready"]), (0,5))
        self.assertFalse(first["low"])
        self.assertTrue(other["low"])
        self.assertEqual(other["minutes"], 300)
        self.assertEqual(len(self.shop.linked), 5)
        self.now += timedelta(minutes=10)
        self.drain(2)
        state = self.engine.snapshot()
        stock.describe(self.engine, state)
        self.assertEqual(state["rows"][1]["reserveStatus"]["ready"], 10)
        self.assertFalse(state["rows"][1]["reserveStatus"]["low"])

    def test_shared_account_capacity_counts_only_overlapping_days(self):
        times = [f"{h:02}:{m:02}" for h in range(24) for m in (0,30)]
        schedule = dict(times=times, lead=0, jitter=0, days=[1])
        self.edit(schedule=schedule, reserveAuto=True)
        for _ in range(14):
            self.add_row(schedule=schedule, reserveAuto=True)
        state = self.engine.snapshot()
        for row in state["rows"]:
            row["active"] = True
        self.assertIn("720", stock._capacity(state, state["rows"][0]))
        state["rows"][2]["schedule"]["days"] = [2]
        self.assertFalse(stock._capacity(state, state["rows"][0]))

    def test_scheduled_search_waits_when_only_stale_stock_during_cooldown(self):
        self.edit(reserveTarget=6, primeReserve=True)
        self.drain(2)
        self.edit(primeReserve=False, schedule=dict(times=["10:00"], lead=60, jitter=0))
        self.now += timedelta(hours=49)
        self.real.cooldown.start("sp1", 3600)
        state = self.engine.snapshot()
        stock.describe(self.engine, state)
        self.assertEqual(state["rows"][0]["reserveStatus"]["fallback"], 0)
        self.assertEqual(self.ready(), 0)
        self.run_row()
        with patch.object(self.real, "open_portal", side_effect=AssertionError("no network")) as opened:
            self.drain(8)
            opened.assert_not_called()
        self.assertEqual(self.task()["stage"], "search")
        self.assertFalse(self.provider.calls)
        self.assertEqual(self.real.cooldown.remaining("sp1"), 3600)
        self.assertEqual(len(self.shop.linked), 5)
        state = self.engine.snapshot()
        stock.describe(self.engine, state)
        self.assertEqual(state["rows"][0]["reserveStatus"]["stale"], 5)

    def test_resume_returns_unpublished_old_choice_unchanged_and_waits(self):
        self.edit(primeReserve=True)
        self.drain(2)
        self.edit(primeReserve=False, schedule=dict(times=["10:00"], lead=60, jitter=0))
        self.real.cooldown.start("sp1", 7 * 86400)
        self.run_row()
        self.drain(2)
        with self.engine.lock:
            state = self.engine.get("state")
            task = state["tasks"][0]
            task["product"]["fallbackSource"] = "reserve"
            task["stage"] = "render"
            self.engine.commit(state)
        self.assertEqual(self.ready(), 4)
        self.now += timedelta(hours=48)
        self.engine.close()
        self.engine = self.open_engine()
        self.install()
        self.assertEqual(self.task()["stage"], "search")
        self.assertNotIn("product", self.task())
        self.assertEqual(self.ready(), 0)
        state = self.engine.snapshot()
        stock.describe(self.engine, state)
        self.assertEqual(state["rows"][0]["reserveStatus"]["stale"], 5)
        self.assertEqual(state["rows"][0]["reserveStatus"]["fallback"], 0)

    def test_reuse_history_only_after_repeat_and_never_after_original_seven_days(self):
        self.edit(productRules=dict(terms="", repeat=1, repeatDest=1),
                  schedule=dict(times=["10:00"], lead=60, jitter=0))
        self.edit(primeReserve=True)
        self.shop.rows = self.shop.rows[:1]
        self.drain(2)
        self.edit(primeReserve=False)
        self.real.cooldown.start("sp1", 9 * 86400)
        self.run_row()
        self.drain(6)
        source = self.task()
        self.assertTrue(source["fromReserve"])
        self.now += timedelta(hours=1)
        self.drain(6)
        self.assertEqual(self.task()["stage"], "done")
        def fallback_count():
            state = self.engine.snapshot()
            stock.describe(self.engine, state)
            return state["rows"][0]["reserveStatus"]["fallback"]
        self.assertEqual(fallback_count(), 0)
        self.now += timedelta(days=1)
        self.assertEqual(fallback_count(), 1)
        with patch.object(self.real, "open_portal", side_effect=AssertionError("no network")) as opened:
            self.drain(9)
            opened.assert_not_called()
        other = next(t for t in self.engine.snapshot()["tasks"] if t.get("product", {}).get("fallbackSource"))
        self.assertEqual(other["stage"], "done")
        self.assertEqual(other["product"]["fallbackSource"], "history")
        self.assertEqual(other["product"]["reserveOriginAt"], source["fromReserve"])
        self.assertEqual(other["affiliate"], source["affiliate"])
        self.assertEqual(self.provider.steps().count("creative"), 2)
        self.assertEqual(self.provider.steps().count("render"), 2)
        self.now += timedelta(hours=23)
        self.assertEqual(fallback_count(), 0)

    def test_stale_fallback_respects_opt_out_blacklist_proof_and_expiry(self):
        self.edit(productRules=dict(terms="", repeat=0, repeatDest=0))
        self.edit(reserveTarget=6, primeReserve=True)
        self.shop.rows = self.shop.rows[:2]
        self.drain(2)
        self.edit(primeReserve=False, reserveFallback=False)
        for _ in range(2):
            self.engine.action(dict(action="test", id=self.row_id, fresh=True, publish=True))
            self.drain(8)
        self.now += timedelta(hours=24)
        self.real.cooldown.start("sp1", 9 * 86400)
        def count():
            state = self.engine.snapshot()
            stock.describe(self.engine, state)
            return state["rows"][0]["reserveStatus"]["fallback"]
        self.assertEqual(count(), 0)
        self.edit(reserveFallback=True)
        self.assertEqual(count(), 1)
        item = next(t["product"] for t in self.engine.snapshot()["tasks"] if t.get("product"))
        with patch.object(stock.Blacklist, "checker", return_value=lambda p: True):
            self.assertEqual(count(), 0)
        LinkMemory(self.root).forget("sp1", "shopA", item)
        self.assertEqual(count(), 0)
        self.now += timedelta(days=5)
        self.assertEqual(count(), 0)

    def test_full_active_flow_refreshes_three_at_a_time_before_48h_without_new_links(self):
        self.edit(reserveTarget=6, schedule=dict(times=["21:00"], lead=0, jitter=0, days=[0]))
        self.fill(6)
        with self.engine.lock:
            initial = self.engine.sql.execute("SELECT url, saved FROM product_reserve ORDER BY url").fetchall()
        self.now += timedelta(hours=36)
        self.shop.rows = [offer(n, shop=777, price=155, stock=8) for n in range(1000, 1060)]
        self.drain(2)
        state = self.engine.snapshot()
        stock.describe(self.engine, state)
        self.assertEqual(state["rows"][0]["reserveStatus"]["early"], 3)
        self.assertEqual(self.ready(), 6)
        calls = len(self.shop.fetched)
        self.now += timedelta(seconds=stock.INTERVAL-1)
        self.drain(2)
        self.assertEqual(len(self.shop.fetched), calls)
        self.now += timedelta(seconds=1)
        self.drain(2)
        self.assertEqual(len(self.shop.fetched), calls + 1)
        self.assertEqual(len(self.shop.linked), 6)
        self.assertFalse(self.provider.calls)
        with self.engine.lock:
            self.assertEqual(self.engine.sql.execute("SELECT url, saved FROM product_reserve ORDER BY url").fetchall(),
                             initial)
        self.now += timedelta(hours=13)
        self.assertEqual(self.ready(), 6)

    def test_early_checks_observe_pause_and_cooldown_and_remove_sold_out_items(self):
        self.edit(schedule=dict(times=["21:00"], lead=0, jitter=0, days=[0]))
        self.fill(3)
        self.now += timedelta(hours=37)
        self.shop.rows = [offer(n, shop=777, stock=0) for n in range(1000, 1060)]
        self.real.cooldown.start("sp1", 601)
        with patch.object(self.real, "open_portal") as opened:
            self.drain(1)
            self.engine.action(dict(action="pause", id=self.row_id))
            self.now += timedelta(seconds=602)
            self.drain(1)
            opened.assert_not_called()
        self.assertEqual(self.ready(), 3)
        self.run_row()
        self.drain(2)
        self.assertEqual(self.ready(), 0)

    def test_aged_items_require_stock_and_fresh_price_without_extending_lifetime(self):
        self.edit(reserveTarget=6, primeReserve=True)
        self.shop.rows = self.shop.rows[:3]
        self.drain(2)
        self.now += timedelta(seconds=stock.INTERVAL)
        self.edit(primeReserve=False)
        self.now += timedelta(hours=48)
        state = self.engine.snapshot()
        row = state["rows"][0]
        stock.describe(self.engine, state)
        self.assertEqual(row["reserveStatus"]["stale"], 3)
        self.assertEqual(self.ready(), 0)
        self.shop.rows = [offer(1000, shop=777, stock=0), offer(1001, shop=777, stock=None),
                          offer(1002, shop=777, price=145, stock=8)]
        self.real.cooldown.start("sp1", 1200)
        self.edit(primeReserve=True)
        with patch.object(self.real, "open_portal") as opened:
            self.drain(2)
            opened.assert_not_called()
        self.now += timedelta(minutes=20)
        self.drain(2)
        self.assertEqual(self.ready(), 1)
        self.assertEqual(len(self.shop.linked), 3)
        self.edit(primeReserve=False)
        self.now += timedelta(hours=23)
        self.assertEqual(self.ready(), 1)
        self.now += timedelta(hours=1)
        self.assertEqual(self.ready(), 1)

    def test_seven_day_expiry_is_per_item_even_across_rechecks_and_restart(self):
        self.edit(reserveTarget=100, primeReserve=True)
        first = self.now
        self.drain(2)
        self.now += timedelta(minutes=10)
        self.drain(2)
        self.edit(primeReserve=False)
        self.assertEqual(self.ready(), 10)
        self.engine.close()
        self.engine = self.open_engine()
        self.install()
        self.now = first + timedelta(days=6, hours=22)
        self.edit(primeReserve=True)
        for _ in range(4):
            self.drain(2)
            self.now += timedelta(minutes=10)
        self.edit(primeReserve=False)
        self.assertEqual(len(self.shop.linked), 10)

        deadline = first + timedelta(days=7)
        for offset, count, expiry in ((-1, 10, deadline), (0, 5, deadline + timedelta(minutes=10)), (600, 0, None)):
            self.now = deadline + timedelta(seconds=offset)
            state = self.engine.snapshot()
            stock.describe(self.engine, state)
            status = state["rows"][0]["reserveStatus"]
            self.assertEqual(status["ready"], count)
            self.assertEqual(state["reservePool"]["used"], count)
            self.assertEqual(status["firstExpiry"], expiry.isoformat() if expiry else None)

    def test_seven_day_horizon_includes_later_production_with_lead(self):
        self.edit(schedule=dict(times=["10:00"], days=[(self.now.weekday()+6) % 7], lead=60, jitter=0))
        state = self.engine.snapshot()
        self.assertEqual(stock._requirements(state, state["rows"][0], self.now), [self.now + timedelta(days=6)])

    def test_expired_assessment_is_refreshed_before_scheduled_use(self):
        self.edit(reserveTarget=6, primeReserve=True)
        self.drain(2)
        self.edit(primeReserve=False)
        self.now += timedelta(hours=48, minutes=1)
        self.shop.rows = [offer(1000, shop=777, price=145, stock=8)]
        self.edit(schedule=dict(times=["10:00"], lead=60, jitter=0))
        self.run_row()
        self.drain(4)
        self.assertEqual(self.task()["product"]["price"], 145)
        self.assertEqual(self.task()["product"]["stock"], 8)
        self.assertTrue(self.task()["fromReserve"])

    def test_off_does_not_prepare_and_invalid_values_are_refused(self):
        for n in (-1, 23, 51, 1000, True, "24"):
            with self.assertRaises(ValueError):
                self.edit(reserveTarget=n)
        self.edit(reserveTarget=0)
        self.run_row()
        self.drain(2)
        self.assertFalse(self.shop.fetched)
