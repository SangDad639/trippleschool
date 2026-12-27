"""No live Shopee calls, ads or generated media."""
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
import copy

import browser
import core
import discovery
import link_reserve as reserve
import offer_store
import product_queue
import routine
import daily_content
import post_review
from PIL import Image
import start
import studio
from core import read,write
from test_discovery import BRIEF, fake_agent, item
import test_post_review


class Reserve(TestCase):
    def setUp(self):
        root=Path(self.enterContext(TemporaryDirectory()))
        for module in (studio,core):
            self.enterContext(patch.object(module,"DATA",root/"projects"))
        self.enterContext(patch.object(studio,"ROOT",root))
        self.enterContext(patch.object(start,"ROOT",root))
        self.time=core.now().replace(microsecond=0)
        for module in (reserve,studio,start,routine,daily_content):
            self.enterContext(patch.object(module,"now",side_effect=lambda:self.time))
        self.d=studio.create(dict(mode="codex",wizard=True,keyword="ม็อบ"))
        self.job=read(self.d/"job.json")
        self.job.update(per_ad=True,formats=["square","carousel"],keys=["1-1"],review_required=True)
        write(self.d/"job.json",self.job)
        core.update(self.d,state="choosing")
        write(self.d/"candidates.json",[dict(key="1-1")])
        self.cfg=dict(query=dict(kind="keyword",keyword="ม็อบ",extra=False,flash=False,sort="rate"),
                      enabled=True,unattended=True,fallback=True,count=1,formats=self.job["formats"],
                      token="abc",page="เพจ",duplicates="never",at="00:00",unit=80,publish=False)
        self.plan=dict(sets=[dict(key="1-1",tag="tag",link="",ready=False,ads=[
            dict(name=k,tag="tag"+k,link="",caption="โปร",kind=k) for k in self.job["formats"]])])
        self.enterContext(patch.object(studio,"agent",side_effect=fake_agent))
        self.pull=self.enterContext(patch.object(studio,"triple",side_effect=self.feed))
        self.session=self.enterContext(patch.object(browser,"session"))
        self.make=self.enterContext(patch.object(browser,"custom_link",
                                    side_effect=lambda page,p,d:"https://s.shopee.co.th/"+p["tag"]))
        self.enterContext(patch.object(studio,"launch",side_effect=AssertionError("unexpected launch")))
        self.enterContext(patch.object(studio,"ACTIVE",set()))
        self.enterContext(patch.object(studio,"FILLING",set()))

    def feed(self,action,folder):
        self.assertEqual(action,"discover")
        write(folder/"feed.json",[item(i) for i in range(1,7)])

    def test_cross_channel_reuse_expires_and_never_refreshes_the_original_timestamp(self):
        for n in range(3):
            d=studio.create(self.job)
            studio.pull_term(d,d,self.job,"ม็อบ")
            if n==1:
                self.assertEqual(self.pull.call_count,1)
                self.assertEqual(offer_store.summary(d.parent,self.time)["latest"],(self.time-timedelta(minutes=16)).isoformat())
            self.time+=timedelta(minutes=16)
        self.assertEqual(self.pull.call_count,2)

    def test_idle_daily_fill_one_product_then_stop_at_three_rounds(self):
        write(self.d/"routine.json",self.cfg)
        for count in [1,2,3,3]:
            reserve.fill(self.d,self.cfg)
            self.assertEqual(reserve.summary(self.d,self.time)["ready"],count)
            self.time+=timedelta(minutes=5)
        self.assertEqual(self.make.call_count,6)
        self.assertEqual(self.pull.call_count,1)
        self.assertFalse((self.d/"campaign.json").exists())
        self.assertFalse(reserve.available(self.d,self.job,self.time+timedelta(days=4)))

    def test_daily_rules_respect_filters_and_exclusions(self):
        from test_discovery import PLAN
        cfg=dict(self.cfg,query=discovery.query(dict(kind="rules",text=BRIEF)))
        write(self.d/"routine.json",cfg)
        offer_store.record(self.d.parent,[item(1),item(2),item(3,rating=2)],self.time)
        def agent(d,j,name,req):
            if name=="discovery":
                return dict(PLAN,manual=[])
            return fake_agent(d,j,name,req)
        with patch.object(studio,"agent",side_effect=agent):
            reserve.fill(self.d,cfg)
            job=dict(self.job,series=self.d.name,token=cfg["token"],unattended=True,catalog_fallback=True,count=1,exclude_keys=["1-2"],
                     discovery_text=BRIEF,discovery_plan=dict(PLAN,manual=[]))
            _,pool=studio.wizard_candidates(self.d,job)
            self.assertEqual([p["key"] for p in pool],["1-1"])
        self.pull.assert_not_called()

    def test_idle_scheduler_respects_delay_pause_and_shared_limit(self):
        write(self.d/"routine.json",self.cfg)
        with patch.object(reserve.threading,"Thread") as thread:
            reserve.schedule(self.d.parent,self.time)
            thread.assert_not_called()
        self.cfg.update(queue=True)
        write(self.d/"routine.json",self.cfg)
        second=studio.create(self.job)
        write(second/"routine.json",self.cfg)
        with patch.object(reserve.threading,"Thread") as thread:
            studio.ACTIVE.add("busy")
            reserve.schedule(self.d.parent,self.time)
            thread.assert_not_called()
            studio.ACTIVE.clear()
            reserve.schedule(self.d.parent,self.time)
            thread.assert_called_once()
            reserve.worker(*thread.call_args.kwargs["args"])
            reserve.schedule(self.d.parent,self.time+timedelta(minutes=4))
            thread.assert_called_once()
            self.time+=timedelta(minutes=5)
            reserve.schedule(self.d.parent,self.time)
            self.assertEqual(thread.call_count,2)
            reserve.worker(*thread.call_args.kwargs["args"])
            self.assertEqual(self.pull.call_count,1)
            self.assertEqual(self.make.call_count,4)
            studio.pause_search(self.d,"verify_traffic")
            self.time+=timedelta(minutes=10)
            reserve.schedule(self.d.parent,self.time)
            self.assertEqual(thread.call_count,2)

    def test_partial_reserve_works_during_a_pause_and_respects_revised_rules(self):
        write(self.d/"routine.json",self.cfg)
        reserve.fill(self.d,self.cfg)
        job=dict(self.job,series=self.d.name,token=self.cfg["token"],unattended=True,catalog_fallback=True,count=4)
        studio.pause_search(self.d,"verify_traffic")
        _,pool=studio.wizard_candidates(self.d,job)
        self.assertEqual(len(pool),1)
        self.assertEqual(self.pull.call_count,1)
        self.assertEqual(reserve.available(self.d,dict(job,token="other"),self.time),{})
        self.assertFalse(studio.wizard_candidates(self.d,dict(job,min_rate=80))[1])

    def test_import_only_thai_product_links_and_strip_tracking(self):
        links=product_queue.inputs("https://shopee.co.th/ของขวัญ-i.12.32?tracking=bad\nhttps://shopee.co.th/product/12/32\nhttps://s.shopee.co.th/abcd?x=2")
        self.assertEqual([p["key"] for p in links],["12-32",""])
        self.assertEqual(links[0]["title"],"ของขวัญ")
        self.assertNotIn("?",str(links))
        for invalid in ("https://malicious.test/product/1/1","https://shopee.co.th@evil.com/product/1/1",
                        "https://shopee.co.th/shop/2","http://shopee.co.th/product/1/1","https://s.shopee.co.th/a/redirect"):
            with self.assertRaises(ValueError):
                product_queue.inputs(invalid)

    def test_one_time_link_import_checks_both_shop_and_item(self):
        links=product_queue.inputs("https://shopee.co.th/ม็อบ-i.123.1")
        studio.search(self.d,dict(self.job,product_links=links))
        self.assertFalse(read(self.d/"candidates.json"))
        offer_store.record(self.d.parent,[item(1,shopId=123),item(3,shopId=123)],self.time)
        studio.search(self.d,dict(self.job,product_links=links))
        self.assertEqual([p["key"] for p in read(self.d/"candidates.json")],["123-1"])
        self.assertEqual(self.pull.call_count,1)
        self.make.assert_not_called()

    def test_short_link_only_uses_exact_match_without_filler(self):
        cfg=dict(self.cfg,queue=True,links_only=True,links=product_queue.inputs("https://s.shopee.co.th/abcd"))
        write(self.d/"routine.json",cfg)
        with patch.object(product_queue,"inspect_product",return_value=("1-4","ม็อบ")) as inspect:
            reserve.fill(self.d,cfg)
            reserve.fill(self.d,cfg)
            inspect.assert_called_once()
        self.assertEqual(set(reserve.stock(self.d,self.time)["items"]),{"1-4"})
        self.assertEqual(reserve.summary(self.d,self.time)["imported"],1)
        self.assertEqual(self.pull.call_count,1)

    def test_top_rule_group_first_then_commission_and_drop_failed_links(self):
        from test_discovery import PLAN
        cfg=dict(self.cfg,queue=True,query=discovery.query(dict(kind="rules",text=BRIEF)),
                 links=product_queue.inputs("https://shopee.co.th/product/1/4"))
        write(self.d/"routine.json",cfg)
        offer_store.record(self.d.parent,[item(1,price=100),item(2,price=200),item(3,name="ทิชชู่",price=499),
                                        item(4,price=490,rating=1)],self.time)
        def agent(d,j,name,req):
            if name=="discovery":
                return dict(PLAN,manual=[])
            return fake_agent(d,j,name,req)
        with patch.object(studio,"agent",side_effect=agent):
            reserve.fill(self.d,cfg)
        self.assertEqual([p["key"] for p in reserve.stock(self.d,self.time)["queue"]],["1-2","1-1","1-3"])
        self.assertEqual(set(reserve.stock(self.d,self.time)["items"]),{"1-2"})
        self.pull.assert_not_called()

    def setup_channel(self,**options):
        from test_cpc import R
        key="d00000000001"
        d=core.project(key)
        write(d/"draft.json",dict(created=self.time.isoformat()))
        template=dict(keys=[],selection_count=10,budget=800,budget_per_item=80,page="เพจ",account="1234",
            formats=["square","carousel"],styles=dict(square="0",carousel="2"),captions=[0],
            rules=dict(R,scheduled=False),start_mode="immediate")
        body=dict(op="enableDaily",id=key,template=template,queue=True,product_links="",
            query=dict(kind="keyword",keyword="ม็อบ",count=10),at="00:00",start_today=True,fallback=True,
            publish=False,duplicates="days",days=30)
        start.action({**body,**options})
        return d,read(d/"routine.json")

    def prepare_one(self,d,cfg):
        def render(folder,p,page):
            for ad in p["ads"]:
                for name in ad["files"]:
                    Image.new("RGB",(1080,1080),"white").save(folder/Path(name).name)
        def creative(folder,job,name,request):
            return [studio.sample.sample_choice(p) for p in request["products"]]
        pair=daily_content.next_product(d,cfg,self.time)
        self.assertIsNotNone(pair)
        with patch.object(studio,"agent",side_effect=creative),patch.object(studio.media,"reference"), \
             patch.object(studio,"triple"),patch.object(studio.media,"render",side_effect=render):
            daily_content.build(d,cfg,*pair)

    def test_daily_single_batch_ranks_and_sends_only_available_items_once(self):
        d,cfg=self.setup_channel(queue=False,single_batch=True,publish=True,
            query=dict(kind="rules",text=discovery.RECOMMENDED,count=10))
        enqueue=Mock()
        self.assertFalse(reserve.config(d,self.time))
        self.assertFalse(cfg["start_now"])
        routine.tick(d,self.time,studio.create,enqueue,set())
        enqueue.assert_not_called()
        self.time=(self.time+timedelta(days=1)).replace(hour=0,minute=0,second=0)
        routine.tick(d,self.time,studio.create,enqueue,set())
        child=enqueue.call_args.args[0]
        def feed(action,folder):
            if action=="discover":
                self.assertEqual(len(read(folder/"keywords.json")),3)
                self.assertEqual(read(folder/"job.json")["pull_count"],36)
                write(folder/"feed.json",[item(1,price=99),item(2,price=300,discountPct=0),
                    item(2,price=300,discountPct=0),item(3,name="ทิชชู่",price=600),
                    item(4,price=99,rating=4.49),item(5,price=500),item(6,stockCount=0)])
            else:
                self.assertEqual(action,"render")
        def creative(folder,job,name,request):
            if "products" in request:
                return [studio.sample.sample_choice(p) for p in request["products"]]
            return fake_agent(folder,job,name,request)
        def render(folder,p,page):
            for ad in p["ads"]:
                for name in ad["files"]:
                    Image.new("RGB",(1080,1080),"white").save(folder/Path(name).name)
        self.pull.side_effect=feed
        with patch.object(studio,"agent",side_effect=creative),patch.object(studio.media,"reference"), \
             patch.object(studio.media,"render",side_effect=render),patch.object(studio,"launch") as publish, \
             patch.object(routine,"inventory",return_value=(10,{"1-5"},0)):
            studio.search(child,read(child/"job.json"))
            publish.assert_called_once()
            job=read(child/"job.json")
            self.assertEqual(job["keys"],["1-2","1-1","1-3"])
            self.assertEqual(job["budget"],240)
            self.assertEqual(post_review.snapshot(child)["images"],15)
            routine.guard(child,job)
            post_review.require_approval(child)
            _,approval=studio.authority(child,job,read(child/"campaign.json"))
            self.assertEqual(approval["initial"],240)
        self.assertEqual(self.make.call_count,6)
        self.assertEqual(sum(c.args[0]=="discover" for c in self.pull.call_args_list),1)
        routine.tick(d,self.time+timedelta(hours=23),studio.create,enqueue,set())
        enqueue.assert_called_once()

    def test_daily_limited_linking_keeps_completed_sets_and_stops_requests(self):
        job=dict(self.job,unattended=True,single_batch=True)
        plan=copy.deepcopy(self.plan)
        second=copy.deepcopy(plan["sets"][0])
        second.update(key="1-2",tag="second")
        plan["sets"].append(second)
        self.make.side_effect=["https://s.shopee.co.th/one","https://s.shopee.co.th/two",browser.ShopeeLimited()]
        self.assertTrue(studio.create_links(self.d,job,plan))
        self.assertEqual(self.make.call_count,3)
        self.assertTrue(studio.search_pause(self.d.parent))
        self.assertTrue(all(a["link"] for a in plan["sets"][0]["ads"]))
        self.assertFalse(any(a["link"] for a in second["ads"]))

    def test_daily_keyword_uses_only_free_slots_and_no_refill(self):
        d,cfg=self.setup_channel(queue=False,single_batch=True,publish=False)
        self.time+=timedelta(days=1)
        enqueue=Mock()
        routine.tick(d,self.time,studio.create,enqueue,set())
        child=enqueue.call_args.args[0]
        self.pull.side_effect=lambda action,folder:write(folder/"feed.json",[item(i,price=100*i) for i in range(1,6)])
        with patch.object(routine,"inventory",return_value=(1,{"1-5"},9)),patch.object(studio,"produce") as produce:
            studio.search(child,read(child/"job.json"))
            produce.assert_called_once()
        self.pull.assert_called_once()
        self.assertEqual(read(child/"keywords.json"),["ม็อบ"])
        self.assertEqual(read(child/"job.json")["keys"],["1-4"])
        self.assertEqual(read(child/"job.json")["budget"],80)
        self.assertFalse(reserve.config(d,self.time))

    def test_partial_queue_creates_only_prepared_products_and_respects_budget(self):
        d,cfg=self.setup_channel()
        queue=Mock()
        routine.tick(d,self.time,studio.create,queue,set())
        queue.assert_not_called()
        offer_store.record(d.parent,[item(i,price=i*100) for i in range(1,7)],self.time)
        for _ in range(3):
            reserve.fill(d,cfg)
            self.prepare_one(d,cfg)
        self.time=(self.time+timedelta(days=1)).replace(hour=0,minute=0)
        routine.tick(d,self.time,studio.create,queue,set())
        child=queue.call_args.args[0]
        with patch.object(routine,"inventory",return_value=(10,set(),0)):
            studio.search(child,read(child/"job.json"))
        self.assertTrue(post_review.snapshot(child)["can_publish"])
        self.assertEqual(post_review.snapshot(child)["images"],15)
        job=read(child/"job.json")
        self.assertEqual(job["keys"],["1-6","1-5","1-4"])
        self.assertEqual(job["budget"],240)
        self.pull.assert_not_called()
        routine.tick(d,self.time,studio.create,queue,set())
        queue.assert_called_once()

    def test_link_order_only_and_midnight_handoff_while_shopee_waits(self):
        links="\n".join(f"https://shopee.co.th/product/1/{i}" for i in [1,3,2])
        d,cfg=self.setup_channel(links_only=True,product_links=links,publish=True)
        offer_store.record(d.parent,[item(i,price=i*100) for i in range(1,6)],self.time)
        for _ in range(3):
            reserve.fill(d,cfg)
        self.assertEqual([row["key"] for row in reserve.stock(d,self.time)["queue"]],["1-1","1-3","1-2"])
        studio.pause_search(d,"verify_traffic")
        self.prepare_one(d,cfg)
        self.prepare_one(d,cfg)
        self.time=(self.time+timedelta(days=1)).replace(hour=0,minute=0,second=0)
        queue=Mock()
        routine.tick(d,self.time,studio.create,queue,set())
        child=queue.call_args.args[0]
        self.time+=timedelta(seconds=1)
        self.prepare_one(d,cfg)
        with patch.object(routine,"inventory",return_value=(1,set(),9)),patch.object(studio,"launch") as publish:
            studio.search(child,read(child/"job.json"))
            publish.assert_called_once()
            job=read(child/"job.json")
            routine.guard(child,job)
            _,approval=studio.authority(child,job,read(child/"campaign.json"))
            self.assertEqual(approval["initial"],80)
        self.assertEqual(read(child/"job.json")["keys"],["1-1"])
        self.assertEqual(read(child/"campaign.json")["initial"],80)
        post_review.require_approval(child)
        self.assertEqual(list(daily_content.due(d,cfg,self.time)),["1-3"])
        self.assertEqual(list(daily_content.due(d,cfg,self.time+timedelta(days=1))),["1-3","1-2"])
        self.pull.assert_not_called()
        self.assertEqual(self.make.call_count,6)

    def test_full_round_uses_ten_prepared_sets_without_reopening_shopee(self):
        d,cfg=self.setup_channel(publish=True)
        offer_store.record(d.parent,[item(i,price=i*10+100) for i in range(1,13)],self.time)
        for _ in range(10):
            reserve.fill(d,cfg)
            self.prepare_one(d,cfg)
        self.assertIsNone(daily_content.next_product(d,cfg,self.time))
        self.time=(self.time+timedelta(days=1)).replace(hour=0,minute=0,second=0)
        queue=Mock()
        routine.tick(d,self.time,studio.create,queue,set())
        child=queue.call_args.args[0]
        self.session.reset_mock()
        with patch.object(routine,"inventory",return_value=(10,set(),0)),patch.object(studio,"launch") as publish:
            studio.search(child,read(child/"job.json"))
            publish.assert_called_once()
            job=read(child/"job.json")
            routine.guard(child,job)
            _,approval=studio.authority(child,job,read(child/"campaign.json"))
        report=post_review.snapshot(child)
        self.assertEqual((report["images"],len(report["posts"]),approval["initial"]),(50,20,800))
        self.session.assert_not_called()
        self.assertEqual(self.make.call_count,20)
        self.pull.assert_not_called()

    def test_pause_and_time_edit_keep_prepared_media_but_revoke_old_approval(self):
        d,cfg=self.setup_channel()
        offer_store.record(d.parent,[item(1)],self.time)
        reserve.fill(d,cfg)
        self.prepare_one(d,cfg)
        original=daily_content.state(d,cfg)["items"]
        start.action(dict(op="saveRoutine",id=d.name,enabled=False))
        self.assertFalse(daily_content.same_plan(d,cfg))
        start.action(dict(op="saveRoutine",id=d.name,enabled=True,confirm=routine.spec(d),at="12:00",
                          kind="keyword",keyword="ม็อบ",publish=False,duplicates="days",days=30,queue=True))
        current=read(d/"routine.json")
        self.assertNotEqual(cfg["token"],current["token"])
        self.assertEqual(daily_content.state(d,current)["items"],original)
        self.assertEqual(reserve.summary(d,self.time)["content"]["done"],1)

    def test_only_refill_after_manual_queue_is_exhausted_and_opted_in(self):
        d,cfg=self.setup_channel(links_only=True,product_links="https://shopee.co.th/product/1/1")
        offer_store.record(d.parent,[item(1,stock=0,stockCount=0),item(2)],self.time)
        reserve.fill(d,cfg)
        self.assertFalse(reserve.stock(d,self.time)["queue"])
        self.make.assert_not_called()
        d,cfg=self.setup_channel(links_only=True,refill_ai=True,product_links="https://shopee.co.th/product/1/1")
        reserve.fill(d,cfg)
        self.assertEqual(list(reserve.stock(d,self.time)["items"]),["1-2"])

    def test_unavailable_link_does_not_hold_next_product_or_lose_partial_progress(self):
        d,cfg=self.setup_channel()
        offer_store.record(d.parent,[item(1,price=200),item(2)],self.time)
        self.make.side_effect=["https://s.shopee.co.th/single",browser.MissingAffiliateLink(),
                               "https://s.shopee.co.th/second","https://s.shopee.co.th/third",
                               "https://s.shopee.co.th/fourth"]
        reserve.fill(d,cfg)
        self.time+=timedelta(minutes=5)
        reserve.fill(d,cfg)
        self.assertEqual(daily_content.next_product(d,cfg,self.time)[0]["key"],"1-2")
        self.assertEqual(reserve.summary(d,self.time)["content"]["rows"][0]["status"],"รอลองใหม่")
        self.time+=timedelta(minutes=25)
        reserve.fill(d,cfg)
        self.assertEqual(reserve.summary(d,self.time)["ready"],2)
        self.assertEqual(self.make.call_count,5)

    def test_empty_at_midnight_waits_until_next_day(self):
        d,cfg=self.setup_channel()
        self.time+=timedelta(days=1)
        queue=Mock()
        routine.tick(d,self.time,studio.create,queue,set())
        cfg=read(d/"routine.json")
        reserve.fill(d,cfg)
        self.prepare_one(d,cfg)
        routine.tick(d,self.time,studio.create,queue,set())
        queue.assert_not_called()
        self.time+=timedelta(days=1)
        routine.tick(d,self.time,studio.create,queue,set())
        queue.assert_called_once()

    def test_resume_cannot_publish_or_reenter_cancelled_rounds(self):
        studio.wait_for_links(self.d,self.time)
        write(self.d/"published.json",dict(campaign="exists"))
        with patch.object(studio,"enqueue") as queue:
            studio.tick()
            queue.assert_not_called()
        self.assertEqual(read(self.d/"status.json")["state"],"error")

    def test_links_bound_once_to_product_format_and_owner(self):
        start.action(dict(op="reserveLinks",id=self.d.name,keys=["1-1"],formats=self.job["formats"]))
        reserve.fill(self.d,reserve.config(self.d,self.time))
        self.pull.assert_not_called()
        self.session.reset_mock()
        studio.pause_search(self.d,"verify_traffic")
        plan=copy.deepcopy(self.plan)
        self.assertTrue(studio.create_links(self.d,self.job,plan))
        self.session.assert_not_called()
        self.assertEqual(reserve.claim(self.d,self.job,self.plan,self.time),0)
        p=plan["sets"][0]
        self.assertEqual(p["link"],p["ads"][0]["link"])
        self.assertEqual(len({ad["tag"] for ad in p["ads"]}),2)
        for ad in p["ads"]:
            self.assertIn(ad["link"],ad["caption"])
            self.assertTrue(reserve.matches_claim(self.d,p,ad))
            self.assertFalse(reserve.matches_claim(self.d,dict(p,key="2-3"),ad))
            self.assertFalse(reserve.matches_claim(self.d,p,dict(ad,kind="video")))

    def test_do_not_use_stock_after_profile_change(self):
        write(self.d/"routine.json",self.cfg)
        reserve.fill(self.d,self.cfg)
        reserve.rotate(self.d.parent)
        self.assertEqual(reserve.claim(self.d,self.job,self.plan,self.time),0)

    def test_partial_link_progress_and_limited_retry_survive_restart(self):
        self.make.side_effect=["https://s.shopee.co.th/first",browser.ShopeeLimited(),"https://s.shopee.co.th/second"]
        self.assertFalse(studio.create_links(self.d,self.job,self.plan))
        saved=read(self.d/"campaign.json")
        self.assertTrue(saved["sets"][0]["ads"][0]["link"])
        studio.SEARCH_PAUSES.clear()
        with patch.object(studio,"enqueue") as queue:
            studio.tick()
            queue.assert_not_called()
            self.time+=timedelta(minutes=21)
            studio.tick()
            queue.assert_called_once_with(self.d,"create")
        self.assertTrue(studio.create_links(self.d,self.job,saved))
        self.assertEqual(self.make.call_count,3)
        self.assertEqual(self.make.call_args.args[1]["tag"],"tagcarousel")

    def test_no_more_attempts_after_three_retries_or_on_user_pause(self):
        self.make.side_effect=browser.ShopeeLimited()
        for minutes in (20,40,80):
            studio.create_links(self.d,self.job,self.plan)
            st=read(self.d/"status.json")
            self.assertEqual(st["link_retry_at"],(self.time+timedelta(minutes=minutes)).isoformat())
            self.time+=timedelta(minutes=minutes+1)
        studio.create_links(self.d,self.job,self.plan)
        self.assertEqual(read(self.d/"status.json")["error_code"],"shopee_traffic")
        studio.wait_for_links(self.d,self.time+timedelta(minutes=90))
        start.action(dict(op="pause",id=self.d.name))
        self.time+=timedelta(hours=3)
        with patch.object(studio,"enqueue") as queue:
            studio.tick()
            queue.assert_not_called()

    def test_foreground_request_targets_the_existing_background_tab(self):
        studio.FILLING.add(self.d.name)
        req=core.verification_request(self.d/"reserve","links")
        self.assertTrue(start.active_verification()["background"])
        start.action(dict(op="focusShopee",id=self.d.name,background=True,verification=req["id"]))
        self.assertEqual(read(self.d/"reserve"/"shopee-focus.json"),req["id"])
        with self.assertRaises(ValueError):
            start.action(dict(op="focusShopee",id=self.d.name,background=True,verification="stale"))

    def test_focus_returns_to_same_search_process_and_restores_provider(self):
        import asyncio
        import triple_bridge
        provider,proc=Mock(),Mock()
        proc.poll.return_value=None
        studio.FILLING.add(self.d.name)
        folder=self.d/"reserve"

        async def offer(conn,session,process,force):
            req=core.verification_request(folder,"search")
            start.action(dict(op="focusShopee",id=self.d.name,background=True,verification=req["id"]))
            for _ in range(30):
                await asyncio.sleep(0.05)
                if provider.show_in_taskbar.called:
                    return True
            self.fail("search window not recalled")

        async def fetch():
            return await provider.offer_wall_to_operator(None,None,proc,force=True)

        provider.offer_wall_to_operator=offer
        provider.fetch_offer_feeds=fetch
        self.assertTrue(asyncio.run(triple_bridge.search_with_focus(provider,folder)))
        provider.show_in_taskbar.assert_called_once_with(proc)
        self.assertIs(provider.offer_wall_to_operator,offer)
        self.assertFalse((folder/"shopee-focus.json").exists())

    def test_traffic_url_with_visible_captcha_is_a_human_prompt(self):
        page=Mock(url="https://shopee.co.th/verify/traffic")
        page.is_closed.return_value=False
        page.locator.return_value.count.return_value=1
        self.assertEqual(browser.shopee_screen(page),"captcha")
        page.locator.return_value.count.return_value=0
        with self.assertRaises(browser.ShopeeLimited):
            browser.shopee_screen(page)
        page.goto.assert_not_called()

    def test_matching_reserved_ids_pass_post_review_without_allowing_other_tags(self):
        import post_review
        case=test_post_review.PostReview()
        case.setUp()
        self.addCleanup(case.doCleanups)
        plan=case.plan
        p=plan["sets"][0]
        p["key"]="1-2"
        entries={ad["kind"]:dict(link=ad["link"],tag="rs"+str(i)*16) for i,ad in enumerate(p["ads"])}
        for ad in p["ads"]:
            ad["link"]=""
        p["link"]=""
        write(case.d/"reserve"/"stock.json",dict(profile="original",items={"1-2":dict(entries,created=self.time.isoformat())}))
        self.assertEqual(reserve.claim(case.d,case.job,plan,self.time),2)
        self.assertTrue(post_review.snapshot(case.d)["can_publish"])
        p["ads"][0]["tag"]="rs"+"a"*16
        write(case.d/"campaign.json",plan)
        self.assertFalse(post_review.snapshot(case.d)["can_publish"])
