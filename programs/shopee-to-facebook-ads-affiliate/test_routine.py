from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch,Mock
from PIL import Image
import core,studio,start,routine,workflow,facebook_ads
from core import read,write,now
from test_cpc import R


class DailyProject(TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root=Path(folder.name)
        for module,key,path in [(core,"DATA",root/"jobs"),(studio,"DATA",root/"jobs"),(studio,"ROOT",root)]:
            self.enterContext(patch.object(module,key,path))
        self.d=studio.create(dict(mode="codex",wizard=True,keyword="ของขวัญ"))
        core.update(self.d,state="choosing")
        self.pool=[dict(key=f"1-{i}",name="ของขวัญ",price=100,rate=10,sold=100,estimate=10) for i in range(10)]
        write(self.d/"candidates.json",self.pool)
        self.template=dict(keys=["1-0"],budget=800,page="เพจทดสอบ",account="1234",formats=["square","carousel"],
              styles=dict(square="0",carousel="2"),captions=[0],rules=dict(R,scheduled=False),start_mode="immediate")
        self.t=now()
        self.params=dict(op="saveRoutine",id=self.d.name,template=self.template,enabled=True,
                         publish=True,at="00:00",kind="keyword",keyword="ของขวัญ",duplicates="days",days=30)
        result=start.action(dict(op="planRoutine",id=self.d.name,template=self.template))
        self.params["confirm"]=result["confirm"]

    def enable(self,**kwargs):
        with patch.object(start,"now",return_value=self.t-timedelta(days=1)):
            start.action(dict(self.params,**kwargs))

    def tick(self):
        queue=Mock()
        routine.tick(self.d,self.t,studio.create,queue,set())
        queue.assert_called_once()
        return queue.call_args.args[0]

    def test_preview_cancel_and_wrong_scope(self):
        self.assertNotIn("formats",read(self.d/"job.json"))
        with self.assertRaises(ValueError):
            self.enable(confirm={})
        self.assertFalse((self.d/"routine.json").exists())

    def test_setup_and_first_round_do_not_need_manual_search(self):
        key = "a00000000001"
        d = core.project(key)
        write(d/"draft.json", dict(created=self.t.isoformat()))
        result = start.action(dict(
            op="enableDaily", id=key, template={**self.template, "keys":[]},
            query=dict(kind="keyword", keyword="ของใช้ในบ้าน", count=10),
            at="00:00", start_today=True, fallback=True,
            publish=True, duplicates="days", days=30,
        ))
        self.assertTrue(result["ok"])
        self.assertFalse((d/"candidates.json").exists())
        self.assertEqual(read(d/"job.json")["keys"], [])
        enqueue = Mock()
        routine.tick(d, now(), studio.create, enqueue, set())
        child, stage = enqueue.call_args.args
        self.assertEqual(stage, "search")
        self.assertEqual(read(child/"job.json")["keyword"], "ของใช้ในบ้าน")
        self.assertTrue(read(child/"job.json")["catalog_fallback"])
        self.assertTrue(routine.retry(child, "search", set()))

    def test_one_per_day_and_pause(self):
        self.enable(kind="rules",text="ราคา 99-499 บาท")
        child=self.tick()
        self.assertEqual(read(child/"job.json")["discovery_text"],"ราคา 99-499 บาท")
        queue=Mock()
        routine.tick(self.d,self.t,studio.create,queue,set())
        queue.assert_not_called()
        start.action(dict(op="saveRoutine",id=self.d.name,enabled=False))
        with self.assertRaises(ValueError):
            routine.policy(read(child/"job.json"))
        self.assertEqual(start.view(child.name)["seriesInfo"]["id"],self.d.name)
        self.assertEqual(len([r for r in start.listing() if not r.get("series")]),1)

    def test_unattended_prunes_only_the_incomplete_set(self):
        self.enable(unattended=True)
        child=self.tick()
        job=read(child/"job.json")
        job.update(keys=["one","two"],budget=800)
        write(child/"job.json",job)
        write(child/"campaign.json",dict(sets=[
            dict(tag="a",key="one",budget=80,ready=True),
            dict(tag="b",key="two",budget=80,ready=False)],initial=160))
        with patch("post_review.snapshot",side_effect=[
            dict(can_publish=False,posts=[dict(set_tag="b",issues=["missing image"])]),
            dict(can_publish=True,digest="fixture")]), patch("post_review.approve"), patch(
                "workflow.authorize_publish",return_value=dict(autopublish=True)):
            self.assertTrue(routine.authorize(child,job))
        self.assertEqual(read(child/"job.json")["keys"],["one"])
        self.assertEqual(read(child/"campaign.json")["initial"],80)

    def test_capacity_and_duplicates(self):
        self.enable()
        src=read(self.d/"job.json")
        plan=dict(name="AS-"+self.d.name,account="1234",sets=[dict(key=p["key"],budget=80,tag=p["key"],ads=[]) for p in self.pool])
        fp=facebook_ads.fingerprint(plan)
        record=dict(account="1234",campaign="123",fingerprint=fp,sets={
            p["key"]:dict(id=str(i+200),prepared=True,ads={}) for i,p in enumerate(self.pool)})
        write(self.d/"job.json",dict(src,keys=[p["key"] for p in self.pool]))
        core.update(self.d,watch=True)
        write(self.d/"campaign.json",plan)
        write(self.d/"ads-draft.json",record)
        write(self.d/"published.json",dict(id="123",account="1234",time=self.t.isoformat()))
        cfg=routine.settings(self.d)
        with patch("cpc_table.Table") as table:
            table.return_value.__enter__.return_value.row.side_effect=lambda tag:(None,int(tag[2:])<7,[])
            self.assertEqual(routine.inventory(self.d,cfg,None),(3,set(src["keys"]+[p["key"] for p in self.pool]),7))
            self.assertEqual(len(routine.inventory(self.d,dict(cfg,duplicates="allow"),None)[1]),7)
            table.return_value.__enter__.return_value.metrics.return_value=(0,0)
            with self.assertRaisesRegex(ValueError,"เกินแผน"):
                routine.inventory(self.d,dict(cfg,count=7),None,reopen=(self.d.name,"1-9"))
            with self.assertRaisesRegex(ValueError,"เกินแผน"):
                routine.inventory(self.d,dict(cfg,budget=600),None,reopen=(self.d.name,"1-9"))
            self.assertEqual(routine.inventory(self.d,cfg,None,reopen=(self.d.name,"1-9"))[2],8)
            table.return_value.__enter__.return_value.row.side_effect=ValueError("unavailable")
            with self.assertRaises(ValueError):
                routine.inventory(self.d,cfg,None)

    def test_refill(self):
        self.enable()
        child=self.tick()
        def render(folder,p,page):
            for f in ["square.jpg","1.jpg","2.jpg","3.jpg","4.jpg"]:
                Image.new("RGB",(1080,1080),"orange").save(folder/f)
        def agent(d,job,name,req):
            return [dict(key=k,reason="เหมาะกับเทศกาล",caption="ลองดูโปร",prompts=["scene "+str(i) for i in range(5)]) for k in job["keys"]]
        with patch.object(routine,"inventory",return_value=(3,{"1-0"},7)),patch.object(studio,"wizard_candidates",return_value=([],self.pool)),patch.object(studio,"agent",agent),patch.object(studio.browser,"session"),patch.object(studio.browser,"custom_link",side_effect=lambda tab,item,d:"https://s.shopee.co.th/"+item["tag"]),patch.object(studio.media,"reference"),patch.object(studio,"triple"),patch.object(studio.media,"render",render),patch.object(studio.browser,"publish") as publish:
            studio.search(child,read(child/"job.json"))
            publish.assert_called_once()
        self.assertEqual(read(child/"job.json")["keys"],["1-1","1-2","1-3"])
        self.assertEqual(read(child/"campaign.json")["initial"],240)
        self.assertEqual(read(child/"post-approval.json")["posts"],6)
        self.assertEqual(len(list(child.glob("as*/*.jpg"))),15)

    def test_history(self):
        self.enable()
        child=self.tick()
        for d in (child,self.d):
            write(d/"cpc-days"/"2026-12-15.json",dict(a=dict(spend="20.12",clicks=4)))
        self.assertEqual(routine.history(self.d)["days"][0]["spend"],40.24)

    def test_no_reuse_pause_and_skip(self):
        self.enable(publish=False)
        child=self.tick()
        with patch.object(routine,"inventory",return_value=(10,{p["key"] for p in self.pool},0)),patch.object(studio,"wizard_candidates",return_value=([],self.pool)),patch.object(studio,"produce") as produce:
            studio.search(child,read(child/"job.json"))
            produce.assert_not_called()
        self.assertEqual(read(child/"status.json")["state"],"empty")

    def test_channel_page_name_survives_disconnect_and_keeps_numbering(self):
        page = dict(id="p1", name="บอกโปร - โปรดีบอกต่อ")
        keys = ["a00000000001", "a00000000002"]
        profile = dict(name=page["name"], cover="page", usePageName=True)
        def titles():
            return {r["id"]:r["name"] for r in start.listing() if r["id"] in keys}
        with patch.dict(start.connections.STATES, ads=dict(pages=[page])):
            for key in keys:
                start.action(dict(op="saveDraft", id=key, modified=1, channel=profile,
                                  state=dict(mode="codex", n=1, keyword="", page=page["id"])))
            expected = {keys[0]:page["name"], keys[1]:page["name"]+" 1"}
            self.assertEqual(titles(), expected)
            with patch.dict(start.connections.STATES, ads=dict(pages=[])):
                self.assertEqual(titles(), expected)
            start.action(dict(op="renameProject", id=keys[1], name="ชื่อที่ตั้งเอง", cover="page"))
            self.assertEqual(titles()[keys[1]], "ชื่อที่ตั้งเอง")
            start.action(dict(op="renameProject", id=keys[1], **profile))
            self.assertEqual(titles(), expected)
            # The already-open 0.2.2 form used an empty name to request the page default.
            start.action(dict(op="renameProject", id=keys[1], name="", cover="page"))
            self.assertEqual(titles(), expected)

    def test_page_titles_and_group_delete(self):
        self.enable()
        other=studio.create(dict(mode="codex",wizard=True,keyword="อื่น"))
        write(other/"job.json",dict(read(other/"job.json"),page="เพจทดสอบ"))
        with patch.dict(start.connections.STATES,ads=dict(pages=[dict(id="1",name="เพจทดสอบ",picture="image")])):
            rows=start.listing()
            self.assertEqual({r["name"] for r in rows},{"เพจทดสอบ","เพจทดสอบ 1"})
            self.assertTrue(all(r["picture"]=="image" for r in rows))
        child=self.tick()
        core.update(child,state="empty")
        start.action(dict(op="deleteProject",id=self.d.name,confirmation="ลบ #"+self.d.name[-4:]))
        self.assertTrue(other.exists())
        self.assertFalse(child.exists())
        self.assertFalse(self.d.exists())

    def test_user_review_and_unknown_criteria(self):
        self.enable()
        child=self.tick()
        job=read(child/"job.json")
        job["discovery_plan"]=dict(manual=["ดูค่าส่ง"])
        self.assertFalse(routine.authorize(child,job))
        self.assertFalse((child/"post-approval.json").exists())
        self.assertIn("ดูค่าส่ง",read(child/"status.json")["message"])

    def manual_round(self):
        self.enable(auto_pick=False, single_batch=True, unattended=True, publish=False)
        child=self.tick()
        with patch.object(routine,"inventory",return_value=(2,{"1-0"},8)), \
             patch.object(studio,"wizard_candidates",return_value=([],self.pool)), \
             patch.object(studio,"produce") as produce:
            studio.search(child,read(child/"job.json"))
            produce.assert_not_called()
        self.assertEqual(read(child/"status.json")["state"],"choosing")
        self.assertEqual(len(read(child/"candidates.json")),9)
        return child

    def test_manual_daily_selection_waits_and_keeps_saved_plan(self):
        child=self.manual_round()
        with patch.object(studio,"enqueue") as enqueue:
            def confirm(keys):
                start.action(dict(op="confirmSelection", id=child.name, keys=keys))
            for bad in ([],["1-0"],["1-1","1-1"],["1-2","1-3","1-4"],["other"]):
                with self.assertRaises(ValueError):
                    confirm(bad)
            enqueue.assert_not_called()
            confirm(["1-7","1-2"])
            with self.assertRaises(ValueError):
                confirm(["1-7"])
            enqueue.assert_called_once_with(child,"create")
        job=read(child/"job.json")
        self.assertEqual(job["keys"],["1-7","1-2"])
        self.assertEqual(job["unit"],80)
        self.assertEqual(job["formats"],self.template["formats"])
        self.assertFalse(routine.authorize(child,job))
        self.assertEqual(read(child/"status.json")["stage"],"review")
        self.assertFalse((child/"post-approval.json").exists())

    def test_stopped_schedule_rejects_old_manual_picks(self):
        child=self.manual_round()
        routine.configure(self.d,dict(enabled=False),self.t)
        with self.assertRaises(ValueError):
            routine.confirm_selection(child,["1-2"],set())

    def test_auto_selection_can_stop_for_review(self):
        self.enable(auto_pick=True, single_batch=True, publish=False)
        child=self.tick()
        job=read(child/"job.json")
        with patch.object(routine,"inventory",return_value=(2,{"1-0"},8)), \
             patch.object(studio,"wizard_candidates",return_value=([],self.pool)), \
             patch.object(studio,"produce") as produce:
            studio.search(child,job)
            produce.assert_called_once()
        self.assertEqual(job["keys"],["1-1","1-2"])
        self.assertFalse(routine.authorize(child,job))
        self.assertEqual(read(child/"status.json")["state"],"ready")

    def test_one_off_review_default_and_explicit_permission(self):
        with patch.object(studio,"enqueue"):
            start.action(dict(self.template,op="create",id=self.d.name,autopublish=True))
            self.assertNotIn("publish_when_ready",read(self.d/"job.json"))
            with self.assertRaises(ValueError):
                start.action(dict(self.template,op="createAndPublish",id=self.d.name))
            start.action(dict(self.template,op="createAndPublish",id=self.d.name,confirm_publish=True))
        job=read(self.d/"job.json")
        self.assertFalse(job["autopublish"])
        with patch("post_review.snapshot",return_value=dict(can_publish=True,digest="demo",posts=[{}])):
            self.assertTrue(studio.authorize_new_posts(self.d,job))
        self.assertEqual(job["publish_request"],workflow.publish_scope(job))
        self.assertNotIn("publish_when_ready",read(self.d/"job.json"))

    def test_preapproved_budget_change_or_invalid_post_requires_review(self):
        for change in (True,False):
            with patch.object(studio,"enqueue"):
                start.action(dict(self.template,op="createAndPublish",id=self.d.name,confirm_publish=True))
            job=read(self.d/"job.json")
            if change:
                job["budget"]+=1
            with patch("post_review.snapshot",return_value=dict(can_publish=change,issues=["missing"])), \
                 patch("post_review.approve") as approve:
                self.assertFalse(studio.authorize_new_posts(self.d,job))
                approve.assert_not_called()
            self.assertNotIn("publish_request",read(self.d/"job.json"))
            core.update(self.d,state="choosing")

    def test_budget_guard_after_change(self):
        self.enable()
        child=self.tick()
        job=read(child/"job.json")
        job.update(keys=["1-2"])
        write(child/"campaign.json",dict(sets=[dict(budget=80)]))
        with patch.object(routine,"inventory",return_value=(0,set(),10)),self.assertRaises(ValueError):
            routine.guard(child,job)
        with patch.object(routine,"inventory",return_value=(1,{"1-2"},9)),self.assertRaises(ValueError):
            routine.guard(child,job)
