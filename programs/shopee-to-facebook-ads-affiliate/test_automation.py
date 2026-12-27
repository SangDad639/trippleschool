"""Local campaign lifecycle. All remote writes use explicit test doubles."""
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from PIL import Image
import core
import cpc
import facebook_ads
import meta_media
import routine
import studio
import test_routine
from core import read, write
from test_cpc import R, when


class Automation(TestCase):
    def setUp(self):
        fx = test_routine.DailyProject()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.fx = fx
        fx.t = when("11:00")
        for module in (core,studio,routine,cpc):
            self.enterContext(patch.object(module,"now",return_value=fx.t))
        self.enterContext(patch("studio.browser.session"))
        self.search = self.enterContext(patch("studio.wizard_candidates",return_value=([],fx.pool)))
        self.enterContext(patch("studio.agent",side_effect=lambda d,j,*args: [
            dict(key=k,reason="demo",caption="เลือกดูของขวัญ",prompts=["scene "+str(i) for i in range(5)])
            for k in j["keys"]]))
        self.links = self.enterContext(patch("studio.browser.custom_link",
            side_effect=lambda tab,item,d:"https://s.shopee.co.th/"+item["tag"]))
        self.enterContext(patch("studio.media.reference"))
        self.enterContext(patch("studio.triple"))
        self.enterContext(patch("studio.media.render",side_effect=self.render))
        self.capacity = self.enterContext(patch("routine.inventory",return_value=(3,set(),0)))
        self.remote = self.enterContext(patch("studio.browser.publish",side_effect=self.publish))
        self.fail = set()
        self.sent = []
        fx.enable(unattended=True,single_batch=True,finish_pending=True)
        self.d=fx.tick()

    def render(self,folder,item,page):
        if item["key"] in self.fail:
            raise OSError("media unavailable")
        for filename in ("square.jpg","1.jpg","2.jpg","3.jpg","4.jpg"):
            Image.new("RGB",(1080,1080),"green").save(folder/filename)

    def publish(self,d,plan,ads):
        self.sent.extend(p["key"] for p in plan["sets"])
        write(d/"published.json",dict(id="123",driver="meta-ui",account="1234",
              time=core.now().isoformat(),campaign=plan["name"]))
        write(d/"ads-draft.json",dict(campaign="123"))
        (d/"publishing.lock").touch()

    def test_ambiguous_page_or_switched_id_must_stop(self):
        import connections
        plan = dict(page="Store", page_id="42")
        picker = Mock()
        picker.get_attribute.return_value="42"
        pages=[dict(id="42", name="Store")]
        with patch.dict(connections.STATES, ads=dict(pages=pages)):
            facebook_ads.check_page(plan, picker)
            picker.get_attribute.return_value="43"
            with self.assertRaises(ValueError):
                facebook_ads.check_page(plan, picker)
            pages.append(dict(id="43", name="Store"))
            with self.assertRaises(ValueError):
                facebook_ads.check_page(plan)

    def test_first_and_middle_missing_recover_once(self):
        self.fail={"1-0","1-1"}
        studio.search(self.d,read(self.d/"job.json"))
        self.assertEqual(self.sent,["1-2"])
        self.assertEqual(read(self.d/"campaign.json")["initial"],80)
        self.assertTrue(read(self.d/"campaign.json")["sets"][0]["tag"].endswith("003"))
        self.fail.clear()
        later=self.fx.t+timedelta(minutes=16)
        self.capacity.return_value=(2,{"1-2"},1)
        queue=Mock()
        routine.tick(self.fx.d,later,studio.create,queue,set())
        second,stage=queue.call_args.args
        self.assertEqual(stage,"create")
        studio.produce(second,read(second/"job.json"))
        routine.tick(self.fx.d,later+timedelta(hours=1),studio.create,queue,set())
        queue.assert_called_once()
        self.assertEqual(self.sent,["1-2","1-0","1-1"])
        self.assertEqual(self.links.call_count,6)
        self.assertEqual(self.search.call_count,1)
        self.assertEqual(read(second/"campaign.json")["initial"],160)

    def test_partial_rejects_changed_tag_and_subid(self):
        self.fail={"1-1"}
        self.remote.side_effect=None
        studio.search(self.d,read(self.d/"job.json"))
        self.remote.assert_called_once()
        job=read(self.d/"job.json")
        plan=read(self.d/"campaign.json")
        item=plan["sets"][-1]
        item["ads"][0]["tag"]=item["ads"][1]["tag"]
        with self.assertRaises(ValueError):
            studio.authority(self.d,job,plan)
        item["tag"]=plan["sets"][0]["tag"]
        with self.assertRaises(ValueError):
            studio.authority(self.d,job,plan)
        with patch("routine.now",return_value=self.fx.t+timedelta(hours=14)):
            with self.assertRaises(ValueError):
                routine.policy(job)

    def test_draft_resume_never_repeats_unknown_submit(self):
        def timeout(d,plan,ads):
            write(d/"ads-draft.json",dict(campaign="123",account=plan["account"],
                sets={plan["sets"][0]["tag"]:dict(id="456")},fingerprint=facebook_ads.fingerprint(plan)))
            raise TimeoutError()
        self.remote.side_effect=timeout
        studio.run(self.d,"search")
        status=read(self.d/"status.json")
        job=read(self.d/"job.json")
        self.assertTrue(status.get("daily_retry"),status)
        self.assertTrue(routine.resumable(self.d,job,status))
        self.assertFalse(routine.resumable(self.d,dict(job,budget=1),status))
        record=read(self.d/"ads-draft.json")
        write(self.d/"ads-draft.json",dict(record,campaign="999"))
        self.assertFalse(routine.resumable(self.d,job,status))
        write(self.d/"ads-draft.json",record)
        (self.d/"publishing.lock").touch()
        self.assertFalse(routine.resumable(self.d,job,status))
        with self.assertRaises(ValueError):
            studio.launch(self.d,job)
        self.remote.assert_called_once()

    def test_three_transient_draft_timeouts_keep_one_review_and_one_submission(self):
        def fail_before_click(d,plan,ads):
            if self.remote.call_count == 1:
                write(d/"ads-draft.json",dict(campaign="123",account=plan["account"],
                    sets={plan["sets"][0]["tag"]:dict(id="456")},fingerprint=facebook_ads.fingerprint(plan)))
            self.assertEqual(read(d/"ads-draft.json")["campaign"],"123")
            if self.remote.call_count < 4:
                raise TimeoutError()
            self.publish(d,plan,ads)
        self.remote.side_effect=fail_before_click
        studio.run(self.d,"search")
        digest=read(self.d/"post-approval.json")["digest"]
        for index in range(1,4):
            status=read(self.d/"status.json")
            self.assertEqual(status["daily_attempts"]["publish"],index)
            self.assertTrue(status["daily_retry"])
            self.assertTrue(routine.resumable(self.d,read(self.d/"job.json"),status))
            studio.run(self.d,"publish")
            self.assertEqual(read(self.d/"post-approval.json")["digest"],digest)
        self.assertEqual(self.remote.call_count,4)
        self.assertEqual(self.sent,["1-0","1-1","1-2"])
        self.search.assert_called_once()
        self.assertEqual(self.links.call_count,6)

    def test_recover_only_current_unsubmitted_work(self):
        job=read(self.d/"job.json")
        check=lambda stage: routine.recoverable_round(self.d,job,dict(state="running",stage=stage))
        self.assertTrue(check("search"))
        self.assertFalse(check("publish"))
        self.assertFalse(check("create"))
        self.assertFalse(routine.recoverable_round(self.d,job,dict(state="running",stage="search",recovered=True)))
        write(self.d/"campaign.json",dict(sets=[dict(ads=[dict(link="")])]))
        self.assertFalse(check("create"))
        write(self.d/"campaign.json",dict(sets=[dict(ads=[dict(link="https://s.shopee.co.th/example")])]))
        self.assertTrue(check("create"))
        core.verification_request(self.d,"links")
        self.assertFalse(check("create"))
        core.clear_verification(self.d)
        core.update(self.d,state="error",message="กรุณาเข้าสู่ระบบ Shopee")
        self.assertFalse(routine.retry(self.d,"create",set()))
        with patch("routine.now",return_value=self.fx.t+timedelta(days=1)):
            self.assertFalse(check("create"))
        (self.d/"publishing.lock").touch()
        self.assertFalse(check("create"))

    def test_cpc_partial_reports_and_recovery(self):
        studio.search(self.d,read(self.d/"job.json"))
        job=read(self.d/"job.json")
        with patch("facebook_ads.validate_record"),patch("cpc_table.Table") as table:
            ui=table.return_value.__enter__.return_value
            ui.tags=["a","b","c"]
            for i in range(2):
                ui.metrics.side_effect=[(30,10),(18,0),ValueError("no data")]
                cpc.monitor(self.d,job)
                state=read(self.d/"cpc.json")
                self.assertEqual((state["read_count"],state["expected_count"]),(2,3))
                self.assertEqual("alert_since" in state,i==1)
            ui.pause.assert_not_called()
            ui.metrics.side_effect=[(30,10),(20,0),(31,10)]
            cpc.monitor(self.d,job)
            state=read(self.d/"cpc.json")
            self.assertNotIn("alert_since",state)
            self.assertIn("last_success",state)
            self.assertEqual(set(state["stopped"]),{"b","c"})

    def test_minimum_and_night_window(self):
        morning=dict(R,open="06:00",close="09:00")
        self.assertEqual(cpc.coverage(morning),0)
        with self.assertRaises(ValueError):
            cpc.require_coverage(morning)
        for start,end,reads in (("06:00","09:00",12),("21:00","06:00",36)):
            rule=dict(R,open=start,close=end,start_time="00:00")
            self.assertEqual(cpc.coverage(rule),reads)
            ui=Mock(tags=["x"])
            ui.metrics.return_value=(18,0)
            for step in range(96):
                cpc.apply(rule,when("00:00")+timedelta(minutes=15*step),{},ui,Mock())
            self.assertEqual(ui.metrics.call_count,reads)
            ui.pause.assert_not_called()

    def test_rerender_corrupt_final_photo_from_existing_raw(self):
        import media
        with TemporaryDirectory() as tmp:
            d=Path(tmp)
            Image.new("RGB",(512,512),"green").save(d/"raw0.png")
            (d/"square.jpg").write_bytes(b"truncated")
            media._render_photos(d,dict(ads=[],frames=[0]),None,None)
            with Image.open(d/"square.jpg") as out:
                self.assertEqual(out.size,(1080,1080))
                out.load()

    def test_render_reuses_only_matching_complete_frames(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            data=BytesIO()
            Image.new("RGB",(512,512),"blue").save(data,format="PNG")
            (folder/"reference.jpg").write_bytes(data.getvalue())
            file=folder/"raw0.png"
            def identity(prompt):
                return meta_media.frame_identity(folder,{"key":"1-1"},0,prompt)
            key=identity("a"*120+"x")
            meta_media.save_frame(file,key,data.getvalue())
            self.assertTrue(meta_media.cached_frame(file,key))
            self.assertFalse(meta_media.cached_frame(file,identity("a"*120+"y")))
            file.write_bytes(b"broken")
            self.assertFalse(meta_media.cached_frame(file,key))
