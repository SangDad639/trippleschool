"""Daily catalogue-first ranking, scheduled search boundaries and isolated preview."""
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, Mock, patch

import core
import discovery
import offer_store
import start
import studio
import triple_bridge
from test_discovery import fake_agent, item


class CatalogRound(TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(TemporaryDirectory())) / "projects"
        self.time = datetime(2026, 12, 17, tzinfo=core.BKK)
        for module in (core, studio):
            self.enterContext(patch.object(module, "DATA", self.parent))
        self.enterContext(patch.object(studio, "now", side_effect=lambda: self.time))
        self.agent = self.enterContext(patch.object(studio, "agent", side_effect=fake_agent))
        self.triple = self.enterContext(patch.object(studio, "triple", side_effect=self.pull))
        self.enterContext(patch.object(studio, "produce", side_effect=AssertionError("search only")))
        self.rows = []
        self.wall = None

    def pull(self, action, folder):
        self.assertEqual(action, "discover")
        core.write(folder / "feed.json", self.rows)
        if self.wall:
            core.write(folder / "partial.json", self.wall)

    def run_search(self, count=2, keyword="", **settings):
        if keyword:
            params = dict(keyword=keyword, count=count, wizard=True, scheduled_search=True, mode="codex")
        else:
            params = discovery.search_data(discovery.RECOMMENDED, count, self.time, True)
        d = studio.create(dict(params, **settings))
        studio.search(d, core.read(d / "job.json"))
        return start.view(d.name)

    def store(self, rows):
        offer_store.record(self.parent, rows, self.time - timedelta(hours=1))

    def test_higher_commission_beats_fresh_results_new_stock_supersedes_old(self):
        self.store([item(1,price=799), item(2,price=500), item(3,price=600)])
        self.rows = [item(1,stockCount=0), item(2,price=100), item(4,price=200), item(5,price=300)]
        result = self.run_search()
        self.assertEqual(result["job"]["suggested_keys"], ["1-3","1-5"])
        self.assertEqual(result["status"]["catalog_size"], 5)
        self.assertFalse(result["status"]["partial"])
        self.assertEqual(result["status"]["catalog_count"], 1)
        self.assertEqual(result["status"]["numeric_count"], 4)
        self.triple.assert_called_once()

    def test_priority_winner_beyond_old_180_row_limit_and_cache_does_not_freeze_metrics(self):
        self.store([item(i,name="ทิชชู่",price=400) for i in range(1,202)] + [item(202)])
        self.assertEqual(self.run_search(1)["job"]["suggested_keys"], ["1-202"])
        self.assertEqual(self.agent.call_count, 4)
        self.assertEqual(self.run_search(1)["job"]["suggested_keys"], ["1-202"])
        self.assertEqual(self.agent.call_count, 4)
        offer_store.record(self.parent, [item(202, rating=4.49),item(1,name="อื่น")], self.time)
        keys = self.run_search(1)["job"]["suggested_keys"]
        self.assertNotIn("1-1", keys)
        self.assertNotIn("1-202", keys)
        self.assertEqual(self.agent.call_count, 5)
        self.triple.assert_called_once()

    def test_shared_terms_once_per_day_and_per_shopee_filter(self):
        self.rows = [item(1,isCommXtra=True),item(2,name="ทิชชู่")]
        def keyword_agent(folder, job, name, request):
            return [k for k,title in request["items"].items() if title not in job["keyword"]]
        self.agent.side_effect = keyword_agent
        self.run_search(10,"ม็อบ,ทิชชู่,ไม้กวาด,ขยะ")
        self.run_search(10,"ทิชชู่,ไม้กวาด,ถุงขยะ")
        shared = self.run_search(2,"ม็อบ,ไม้กวาด")
        self.assertEqual(shared["status"]["shared_terms"], 2)
        self.assertEqual(shared["job"]["suggested_keys"], ["1-1"])
        self.run_search(1,"ม็อบ",extra=True)
        self.time += timedelta(days=1)
        self.run_search(1,"ม็อบ")
        calls = [core.read(c.args[1]/"keywords.json") for c in self.triple.call_args_list]
        self.assertEqual(calls, [["ม็อบ","ทิชชู่","ไม้กวาด"],["ถุงขยะ"],["ม็อบ"],["ม็อบ"]])
        for call in self.triple.call_args_list:
            folder=call.args[1]
            self.assertEqual(core.read(folder/"job.json")["pull_count"],12*len(core.read(folder/"keywords.json")))

    def test_repeat_keyword_retains_semantically_related_shopee_matches(self):
        self.rows = [item(1,name="อุปกรณ์ถูพื้น")]
        for _ in range(2):
            self.assertEqual(self.run_search(1,"ม็อบ")["job"]["suggested_keys"],["1-1"])
        self.triple.assert_called_once()

    def test_preview_respects_page_history_without_contacting_ads_manager(self):
        self.store([item(1,price=200),item(2)])
        folder = self.parent / "111111111111"
        core.write(folder/"job.json",dict(page="เพจแรก",keys=["1-1"]))
        core.write(folder/"published.json",dict(time=self.time.isoformat()))
        payload = dict(op="previewCatalog", channelId="111111111111", duplicates="never",
                       query=dict(kind="keyword",keyword="ม็อบ",count=1))
        for page, expected in [("เพจแรก","1-2"),("เพจสอง","1-1")]:
            result=start.action(dict(payload,page=page))
            self.assertEqual(result["products"][0]["key"],expected)
            result=start.action(dict(payload,page=page,query=dict(kind="rules", text=discovery.RECOMMENDED, count=1)))
            self.assertEqual(result["products"][0]["key"],expected)
        self.triple.assert_not_called()

    def test_captcha_uses_local_catalog_without_wait_retry_or_ad_permission(self):
        self.store([item(1),item(2,rating=0),item(3,historicalSold=99)])
        self.wall = "captcha"
        result = self.run_search(10)
        self.assertEqual(result["job"]["suggested_keys"], ["1-1"])
        self.assertFalse(result["job"].get("autopublish"))
        self.assertEqual(result["status"]["partial_reason"], "captcha")
        self.assertIn("CAPTCHA",result["status"]["selection_summary"])
        self.assertFalse(result["status"].get("retry_at"))
        self.assertEqual(result["status"]["state"], "choosing")
        self.assertIsNone(core.pending_verification(self.parent/result["job"]["id"]))
        self.triple.assert_called_once()

    def test_traffic_limit_keeps_valid_offers_and_blocks_another_query(self):
        self.store([item(1),item(2,rating=0),item(3,historicalSold=99)])
        self.wall="verify_traffic"
        result=self.run_search(10)
        self.assertEqual(result["job"]["suggested_keys"],["1-1"])
        self.assertIsNotNone(studio.search_pause(self.parent))
        second=self.run_search(10)
        self.assertEqual(second["job"]["suggested_keys"],["1-1"])
        self.assertIsNone(core.pending_verification(self.parent/second["job"]["id"]))
        self.triple.assert_called_once()

    def test_interrupted_attempt_uses_catalog_and_never_repeats_request(self):
        self.store([item(55)])
        d = studio.create(discovery.search_data(discovery.RECOMMENDED, 3, self.time, True))
        core.write(d/"daily-search"/"attempted.json", self.time.isoformat())
        studio.search(d,core.read(d/"job.json"))
        self.triple.assert_not_called()
        self.assertEqual(core.read(d/"job.json")["suggested_keys"], ["1-55"])

    def test_automatic_bridge_declines_interactive_search_and_restores_callback(self):
        provider = Mock()
        original = provider.offer_wall_to_operator = AsyncMock(return_value=True)
        async def fetch():
            self.assertFalse(await provider.offer_wall_to_operator(None,None,None,force=True))
            return {"wall":"captcha"}
        provider.fetch_offer_feeds = fetch
        result = asyncio.run(triple_bridge.search_with_focus(provider,self.parent,scheduled=True))
        self.assertEqual(result, {"wall":"captcha"})
        original.assert_not_called()
        self.assertIs(provider.offer_wall_to_operator, original)

    def test_preview_does_not_search_or_create_a_project_and_keeps_sort_filters(self):
        self.store([item(1,price=200),item(2,price=100,commissionRate="15%"),
                    item(3,price=200,commissionRate="30%",name="อื่น")])
        for query in [dict(kind="keyword",keyword="ม็อบ",sort="rate"),
                      dict(kind="rules",text=discovery.RECOMMENDED,filters=dict(min_rate=12))]:
            preview=start.action(dict(op="previewCatalog",query=dict(query,count=1)))
            self.assertEqual(preview["products"][0]["key"], "1-2")
        self.triple.assert_not_called()
        self.assertEqual(list(self.parent.glob("*/job.json")), [])
        self.assertEqual(list(self.parent.glob("*/routine.json")), [])

    def test_seven_day_expiry_and_hard_cap_do_not_touch_campaigns(self):
        d = self.parent/"aaaaaaaaaaaa"
        core.write(d/"campaign.json",{"sets":["1-1"]})
        self.store([item(i) for i in range(1,10001)])
        offer_store.record(self.parent,[item(10001)],self.time)
        self.assertEqual(offer_store.summary(self.parent,self.time)["count"],10000)
        self.assertIn("1-10001",offer_store.recent(self.parent,self.time,set()))
        offer_store.maintain(self.parent,self.time+timedelta(days=8))
        with offer_store.database(self.parent,self.time+timedelta(days=8)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM offers").fetchone()[0], 0)
        self.assertEqual(core.read(d/"campaign.json"),{"sets":["1-1"]})
