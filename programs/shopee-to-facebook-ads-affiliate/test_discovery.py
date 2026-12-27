"""Run the rules workflow locally without logging in, generating media or publishing."""
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import core
import discovery
import offer_store
import start
import studio


BRIEF = "ม็อบ ทิชชู่ 99–499 บาท คอม 10% หรือ 15 บาท ขายสะสม 1000 คะแนน 4.7"
PLAN = dict(groups=["ของใช้ในบ้าน", "ของสิ้นเปลือง"], terms=["ม็อบ", "ทิชชู่"],
            min_price=99, max_price=499, sold_total=1000, sold_month=0, rating=4.7,
            rate=10, baht=15, commission="or", extra=False, flash=False, manual=["ค่าส่ง"])


def item(i, **changes):
    return dict(dict(shopId=1, itemId=i, name="ม็อบ", price=99, stock=1, stockCount=8,
                     commissionRate="10%", discountPct=8, rating=4.7, monthlySold=2,
                     historicalSold=1000), **changes)


def fake_agent(d, job, name, request):
    if name == "discovery":
        return dict(PLAN)
    if not job.get("discovery_text"):
        return ["ม็อบ"] if name == "keywords" else []
    return {k: 0 if title == "ม็อบ" else 1 for k, title in request["items"].items()
            if title != "อื่น"}


def fake_feed(action, folder):
    assert action == "discover"
    core.write(folder/"feed.json", [item(1, isCommXtra=True, isFlashSale=True),
                                    item(2, name="ทิชชู่", price=300, commissionRate="5%"),
                                    item(3, name="อื่น"), item(4, rating=4.69)])


class DiscoveryTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        for module in (core, studio):
            self.enterContext(patch.object(module, "DATA", self.root/"projects"))
        for module in (studio, start):
            self.enterContext(patch.object(module, "ROOT", self.root))
        self.instant = datetime(2026, 12, 16, 7, 55, tzinfo=core.BKK)
        self.time = self.enterContext(patch.object(studio, "now", return_value=self.instant))
        self.enterContext(patch.object(start, "now", self.time))
        self.enqueue = self.enterContext(patch.object(studio, "enqueue"))
        self.enterContext(patch.object(studio, "agent", side_effect=fake_agent))
        self.pull = self.enterContext(patch.object(studio, "triple", side_effect=fake_feed))

    def save(self, **fields):
        return start.action(dict(dict(op="saveDiscovery", text=BRIEF, enabled=True, at="08:00",
                                      count=3), **fields))

    def test_independent_channel_schedules(self):
        for n in ("1","2"):
            key=n*12
            start.action(dict(op="saveDraft",id=key,modified=1,
                              channel=dict(name="ช่อง"+n,cover="page"),
                              state=dict(mode="codex",keyword="",n=1,page=n,account=n*3)))
            self.save(channelId=key,text="สินค้า"+n,at="08:0"+n)
        self.assertFalse(discovery.settings(self.root)["enabled"])
        self.time.return_value+=timedelta(minutes=6)
        studio.tick()
        self.enqueue.assert_called_once()
        d,stage=self.enqueue.call_args.args
        self.assertEqual(core.read(d/"job.json")["discovery_text"],"สินค้า1")
        self.assertEqual(core.read(d/"draft.json")["state"]["account"],"111")
        start.action(dict(op="stopDiscovery",channelId="1"*12))
        self.time.return_value+=timedelta(minutes=1)
        studio.tick()
        self.assertEqual(self.enqueue.call_count,2)
        d,stage=self.enqueue.call_args.args
        self.assertEqual(core.read(d/"draft.json")["state"]["page"],"2")
        self.assertEqual(core.read(d/"job.json")["discovery_text"],"สินค้า2")

    def test_daily_and_immediate_are_independent_search_only(self):
        self.save()
        studio.tick()
        self.enqueue.assert_not_called()
        manual = start.action(dict(op="discoverNow", id="", draftId="123456abcdef", text="ทิชชู่", count=1))
        self.assertEqual(manual["id"], "123456abcdef")
        self.time.return_value += timedelta(minutes=5)
        studio.tick()
        studio.tick()
        self.assertEqual(self.enqueue.call_count, 2)
        d, stage = self.enqueue.call_args.args
        self.assertNotEqual(manual["id"], d.name)
        self.assertEqual(stage, "search")
        studio.run(d, stage)
        result = start.view(d.name)
        self.assertEqual(result["status"]["state"], "choosing")
        self.assertEqual(result["keywords"], PLAN["terms"])
        self.assertEqual(result["job"]["discovery_text"], BRIEF)
        self.assertEqual(result["job"]["count"], 3)
        self.assertFalse(result["job"].get("autobuild") or result["job"].get("autopublish"))
        self.assertEqual([p["key"] for p in result["candidates"]], ["1-1", "1-2"])
        self.assertEqual(result["job"]["suggested_keys"], ["1-1", "1-2"])
        self.assertEqual(result["candidates"][1]["group"], "ของสิ้นเปลือง")
        self.assertEqual(result["candidates"][0]["sold_total"], 1000)
        self.save(at="08:30")
        self.time.return_value += timedelta(hours=1)
        studio.tick()
        self.assertEqual(self.enqueue.call_count, 2)
        self.time.return_value += timedelta(days=1)
        studio.tick()
        next_job, stage = self.enqueue.call_args.args
        self.assertNotEqual(next_job, d)
        studio.run(next_job, stage)
        self.assertEqual(self.pull.call_count, 2)
        for call in self.pull.call_args_list:
            folder = call.args[1]
            self.assertEqual(core.read(folder/"keywords.json"), PLAN["terms"])
            self.assertEqual(core.read(folder/"job.json")["pull_count"], 24)
        start.action(dict(op="stopDiscovery"))
        self.time.return_value += timedelta(days=1)
        studio.tick()
        self.assertEqual(self.enqueue.call_count, 3)
        self.assertEqual(discovery.settings(self.root)["text"], BRIEF)

    def test_keyword_loop_preserves_filters_and_fetches_fresh_results(self):
        spec = dict(kind="keyword", keyword="ม็อบ", count=2, min_rate=8.5,
                    sort="price_desc", extra=True, flash=True)
        self.save(**spec)
        start.action(dict(op="saveRule", id="", text="ของใช้ในบ้าน"))
        manual = start.action(dict(op="new", id="", draftId="abcdef123456", wizard=True, **spec))
        self.assertEqual(manual["id"], "abcdef123456")
        studio.run(self.enqueue.call_args.args[0], "search")
        self.assertEqual(self.pull.call_count, 1)
        self.time.return_value += timedelta(minutes=5)
        for index in (1, 2):
            studio.tick()
            studio.tick()
            self.assertEqual(self.enqueue.call_count, index+1)
            d, stage = self.enqueue.call_args.args
            studio.run(d, stage)
            self.assertEqual(self.pull.call_count, index+1)
            result = start.view(d.name)
            self.assertEqual([p["key"] for p in result["candidates"]], ["1-1"])
            self.assertTrue(result["job"]["scheduled_search"])
            self.assertFalse(result["job"].get("autobuild") or result["job"].get("autopublish"))
            for key in spec.keys() - {"kind"}:
                self.assertEqual(result["job"][key], spec[key])
            self.assertEqual(discovery.settings(self.root)["query"], spec)
            self.time.return_value += timedelta(days=1)

    def test_legacy_rule_schedule_and_replacement(self):
        core.write(self.root/"product-search.json", dict(text=BRIEF, enabled=True, at="08:00",
                                                         start="2026-12-16", count=2))
        saved = start.action(dict(op="saveRule", text="กฎใหม่"))
        self.assertEqual(saved["query"], dict(kind="rules", text=BRIEF, count=2))
        moved = start.action(dict(op="saveDiscovery", time_only=True, at="08:05", enabled=True))
        self.assertEqual(moved["text"], "กฎใหม่")
        self.assertEqual(moved["query"], saved["query"])
        self.assertEqual(moved["at"], "08:05")
        self.save(kind="keyword", keyword="ถุงขยะ")
        self.assertEqual(discovery.settings(self.root)["text"], "กฎใหม่")
        self.time.return_value += timedelta(minutes=10)
        studio.tick()
        self.enqueue.assert_called_once()
        self.assertEqual(core.read(self.enqueue.call_args.args[0]/"job.json")["keyword"], "ถุงขยะ")

    def test_midnight_overlaps_saved_pause_and_uses_only_catalog_after_restart(self):
        self.time.return_value = self.instant.replace(hour=23, minute=55)
        self.save(at="00:00")
        d = studio.create(discovery.search_data(BRIEF, 3, self.time()))
        offer_store.record(d.parent, [item(9), item(10, rating=1)], self.time())
        studio.pause_search(d, "antibot")
        studio.SEARCH_PAUSES.pop(d.parent)
        self.time.return_value += timedelta(minutes=5)
        studio.tick()
        child, stage = self.enqueue.call_args.args
        studio.run(child, stage)
        self.pull.assert_not_called()
        result = start.view(child.name)
        self.assertEqual(result["status"]["catalog_count"], 1)
        self.assertEqual(result["status"]["partial_reason"], "cooldown")
        self.assertIsNone(result["status"].get("retry_at"))
        self.assertEqual([p["key"] for p in result["candidates"]], ["1-9"])
        self.time.return_value += timedelta(minutes=40)
        studio.tick()
        self.enqueue.assert_called_once()
        self.pull.assert_not_called()
        self.assertEqual(len(start.view(child.name)["candidates"]), 1)

    def test_interrupted_search_skips_completed_term_across_midnight(self):
        self.time.return_value = self.instant.replace(hour=23, minute=55)
        d = studio.create(discovery.search_data(BRIEF, 3, self.time()))
        def limited(action, folder):
            core.write(folder/"feed.json", [item(1)])
            core.write(folder/"partial.json", "antibot")
        self.pull.side_effect = limited
        studio.run(d, "search")
        self.time.return_value += timedelta(minutes=45)
        studio.tick()
        self.enqueue.assert_called_once_with(d, "search")
        studio.run(d, "search")
        self.assertEqual([core.read(c.args[1]/"keywords.json") for c in self.pull.call_args_list],
                         [["ม็อบ"], ["ทิชชู่"]])
        self.assertIsNone(start.view(d.name)["status"]["retry_at"])
        self.assertEqual(len(start.view(d.name)["candidates"]), 1)

    def test_catalog_only_uses_recent_unique_offers_without_shopee(self):
        parent = self.root/"projects"
        offer_store.record(parent, [item(1), item(2)], self.instant-timedelta(days=8))
        offer_store.record(parent, [item(1, price=300, affiliateLink="private"), item(3, rating=4)], self.instant)
        offer_store.record(parent, [item(1, price=200)], self.instant-timedelta(hours=2))
        self.assertEqual(offer_store.summary(parent, self.instant)["count"], 2)
        self.assertNotIn("affiliateLink", offer_store.recent(parent, self.instant, set())["1-1"][1])
        for spec in (dict(op="discoverNow", text=BRIEF), dict(op="new", keyword="ม็อบ", wizard=True)):
            result = start.action(dict(spec, catalog_only=True))
            studio.run(*self.enqueue.call_args.args)
            rows = start.view(result["id"])["candidates"]
            self.assertEqual(len(rows), 1 if spec["op"] == "discoverNow" else 2)
            self.assertEqual(rows[0]["price"], 300)
            self.assertEqual(rows[0]["catalog_at"], self.instant.isoformat())
        self.pull.assert_not_called()

    def test_manual_rule_search_fills_empty_result_without_repeating_shopee(self):
        params=dict(op="discoverNow",text=discovery.RECOMMENDED,count=1)
        offer_store.record(core.DATA,[item(1,price=700),item(21,price=300),item(22,price=250),
                                      item(23,rating=2),item(24,name="อื่น")],self.instant-timedelta(hours=1))
        # One page, 14 below the minimum price, the other 6 below the sales threshold.
        rows=[item(i,price=28) for i in range(1,15)]+[item(i,historicalSold=40) for i in range(15,21)]
        self.pull.side_effect=lambda action,folder:core.write(folder/"feed.json",rows)
        for _ in range(2):
            run=start.action(params)
            studio.run(*self.enqueue.call_args.args)
            result=start.view(run["id"])
            self.assertEqual(result["status"]["state"],"choosing")
            self.assertEqual(result["status"]["found"],20)
            self.assertEqual(result["status"]["catalog_count"],2)
            self.assertEqual([p["key"] for p in result["candidates"]],["1-21","1-22"])
            self.assertIn("catalog_at",result["candidates"][0])
            self.assertNotIn("keys",result["job"])
        self.pull.assert_called_once()

    def test_updated_offer_competes_with_all_catalog_items_even_when_target_is_full(self):
        offer_store.record(core.DATA,[item(1,price=500),item(2,price=600),item(3,price=400)],
                           self.instant-timedelta(hours=1))
        self.pull.side_effect=lambda action,folder:core.write(folder/"feed.json",[item(1,price=100)])
        run=start.action(dict(op="discoverNow",text=discovery.RECOMMENDED,count=2))
        studio.run(*self.enqueue.call_args.args)
        result=start.view(run["id"])
        self.assertEqual(result["status"]["catalog_count"],2)
        products={p["key"]:p for p in result["candidates"]}
        self.assertEqual(list(products),["1-2","1-3","1-1"])
        self.assertEqual(products["1-1"]["price"],100)
        self.assertNotIn("catalog_at",products["1-1"])
        self.assertEqual(offer_store.recent(core.DATA,self.instant,set())["1-1"][1]["price"],100)
        self.assertIn("catalog_at",products["1-2"])

    def test_manual_rule_search_shows_ranked_catalog_independent_of_pick_limit(self):
        offer_store.record(core.DATA, [item(i, price=100+i) for i in range(1,126)],
                           self.instant-timedelta(hours=1))
        self.pull.side_effect=lambda action,folder:core.write(folder/"feed.json",[item(126,price=220)])
        for text in (discovery.RECOMMENDED, BRIEF):
            with self.subTest(text=text[:10]):
                run=start.action(dict(op="discoverNow",text=text,count=1,round_search=True))
                studio.run(*self.enqueue.call_args.args)
                result=start.view(run["id"])
                rows=result["candidates"]
                self.assertEqual(result["status"]["state"],"choosing")
                self.assertEqual(result["job"]["selection_count"],1)
                self.assertNotIn("keys",result["job"])
                self.assertNotIn("suggested_keys",result["job"])
                self.assertEqual(len(rows),100)
                self.assertEqual(len({row["key"] for row in rows}),100)
                self.assertEqual(rows[0]["key"],"1-125")
                self.assertIn("1-126",[row["key"] for row in rows])
                self.assertEqual(result["status"]["catalog_count"],99)
        self.assertLessEqual(self.pull.call_count,2)

    def test_relaxed_rule_enforces_boundaries_and_explicit_filters(self):
        plan=discovery.recommended_plan("2026-12-17")
        self.assertNotEqual(plan["terms"][:3],discovery.recommended_plan("2026-12-18")["terms"][:3])
        job=dict(discovery_plan=plan,flash=False,min=0)
        rows=[item(1,discountPct=0,rating=4.5,historicalSold=100,price=59,commissionRate="5%"),
              item(2,price=200,commissionRate="4%",isFlashSale=True),
              item(3,price=199,commissionRate="4%"),item(4,price=800),item(5,historicalSold=99),
              item(6,price=799,isCommXtra=True),item(7,stockCount=0),item(8,stock=0),item(9,rating=4.49)]
        def found(**filters):
            return {p["key"] for p in studio.qualifying_products(rows,dict(job,**filters))}
        self.assertEqual(found(),{"1-1","1-2","1-6"})
        self.assertEqual(found(extra=True),{"1-6"})
        self.assertEqual(found(flash=True),{"1-2"})
        self.assertEqual(found(min_rate=6),{"1-6"})

    def test_scheduled_offline_falls_back_without_building(self):
        d = studio.create(discovery.search_data(BRIEF, 3, self.instant, scheduled=True))
        offer_store.record(d.parent, [item(1), item(2, price=900)], self.instant)
        self.pull.side_effect = ValueError("Shopee offline")
        studio.run(d, "search")
        result = start.view(d.name)
        self.assertEqual(result["status"]["state"], "choosing")
        self.assertEqual(result["status"]["partial_reason"], "unavailable")
        self.assertEqual([p["key"] for p in result["candidates"]], ["1-1"])
        self.assertFalse((d/"campaign.json").exists())

    def test_daily_partial_results_kept_without_retry_after_traffic_limit(self):
        d = studio.create(discovery.search_data(BRIEF, 3, self.instant, scheduled=True))
        offer_store.record(d.parent, [item(1, price=400), item(5), item(6, rating=4)], self.instant)
        def limited(action, folder):
            core.write(folder/"feed.json", [item(1, price=115)])
            core.write(folder/"partial.json", "antibot")
        self.pull.side_effect = limited
        studio.run(d,"search")
        self.time.return_value += timedelta(minutes=21)
        studio.tick()
        self.enqueue.assert_not_called()
        self.pull.assert_called_once()
        self.assertEqual(core.read(self.pull.call_args.args[1]/"keywords.json"), PLAN["terms"])
        result = start.view(d.name)
        self.assertEqual(result["status"]["catalog_count"], 1)
        self.assertEqual([p["price"] for p in result["candidates"]], [115, 99])
        self.assertEqual(result["status"]["state"], "choosing")
        self.assertIsNone(result["status"].get("retry_at"))
        self.assertFalse((d/"campaign.json").exists())

    def test_server_restart_resumes_saved_daily_search_without_refetch(self):
        d = studio.create(discovery.search_data(BRIEF, 3, self.instant, scheduled=True))
        core.write(d/"daily-search"/"keywords.json", PLAN["terms"])
        core.write(d/"daily-search"/"feed.json", [item(1)])
        with patch.object(studio, "alive", return_value=False):
            studio.tick()
            self.enqueue.assert_called_once_with(d, "search")
        studio.run(d,"search")
        self.pull.assert_not_called()
        self.assertEqual(core.read(d/"keywords.json"), PLAN["terms"])
        self.assertEqual(start.view(d.name)["status"]["state"], "choosing")

    def test_filters_and_missing_metrics(self):
        rows = [item(1), item(2, price=499), item(3, price=500), item(4, price=98),
                item(5, rating=None), item(6, historicalSold=999, monthlySold=2000),
                item(7, stockCount=0), item(8, commissionRate="9%"),
                item(9, price=300, commissionRate="5%"), item(10, historicalSold=None)]
        job = core.read(studio.create(discovery.search_data(BRIEF, 3, self.instant))/"job.json")
        def found(**changes):
            job["discovery_plan"] = dict(PLAN, **changes)
            return {p["key"] for p in studio.qualifying_products(rows, job)}
        self.assertEqual(found(), {"1-1", "1-2", "1-9"})
        self.assertEqual(found(commission="and"), {"1-2"})
        self.assertEqual(found(baht=0), {"1-1", "1-2"})
        self.assertEqual(found(sold_month=3), set())

    def test_rule_filters_apply_to_immediate_and_daily_search_and_saved_brief(self):
        filters = dict(extra=True, flash=True, min_rate=8.5)
        self.save(filters=filters)
        before = discovery.settings(self.root)["query"]
        start.action(dict(op="saveRule", text=BRIEF, filters=dict(filters, min_rate=12)))
        saved = discovery.settings(self.root)
        self.assertEqual(saved["rule_filters"]["min_rate"], 12)
        self.assertEqual(saved["query"], before)
        manual = start.action(dict(op="discoverNow", text=BRIEF, filters=filters))
        studio.run(*self.enqueue.call_args.args)
        self.time.return_value += timedelta(minutes=5)
        studio.tick()
        daily = self.enqueue.call_args.args[0].name
        studio.run(*self.enqueue.call_args.args)
        for key in (manual["id"], daily):
            result = start.view(key)
            self.assertEqual([p["key"] for p in result["candidates"]], ["1-1"])
            self.assertEqual(result["job"]["discovery_filters"], filters)
            self.assertEqual(result["job"]["min_rate"], 8.5)
            self.assertTrue(result["job"]["flash"] and result["job"]["extra"])
        for bad in (dict(extra="yes"), dict(flash=1), dict(min_rate=101), dict(min_rate=float("nan"))):
            with self.assertRaises(ValueError):
                start.action(dict(op="discoverNow", text=BRIEF, filters=bad))

    def test_past_time_and_rejected_input(self):
        self.save(at="07:00")
        studio.tick()
        self.enqueue.assert_not_called()
        for changes in (dict(text="  "), dict(text="ก"*12001), dict(at="24:00"),
                        dict(enabled="false"), dict(count=11), dict(kind="unknown"),
                        dict(kind="keyword", keyword=" "), dict(kind="keyword", keyword="A", min_rate=101)):
            with self.assertRaises(ValueError):
                self.save(**changes)
        self.assertEqual(discovery.settings(self.root)["at"], "07:00")
        for values in (dict(rating=6), dict(terms=[]), dict(extra=1), dict(min_price=600)):
            with self.assertRaises(ValueError):
                discovery.validate(dict(PLAN, **values))

    def test_bad_reply_is_recoverable_and_does_not_pull(self):
        d = studio.create(discovery.search_data(BRIEF, 2, self.instant))
        with patch.object(studio, "agent", return_value={"terms": []}):
            studio.run(d, "search")
        self.pull.assert_not_called()
        self.assertEqual(start.view(d.name)["status"]["state"], "error")
        studio.run(d, "search")
        self.assertEqual(start.view(d.name)["status"]["state"], "choosing")
