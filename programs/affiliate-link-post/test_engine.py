import copy
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from engine import Engine, BKK, validate_schedule
from providers import ServiceError

class FakeProvider:
    def __init__(self):
        self.calls=[]
        self.resolved=[]
        self.fail=False
        self.kind="technical"
    def perform(self,t,state):
        self.calls.append((t["id"],t["stage"]))
        if self.fail:raise ServiceError(self.kind,"test incident")
        return {"stage":{"search":"creative","creative":"render","render":"review","publish":"comment","comment":"done"}[t["stage"]]}
    def incident(self,*args):
        pass
    def resolve_incident(self,t):
        self.resolved.append(t["id"])

class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.provider=FakeProvider()
        self.engine=Engine(self.temp.name,self.provider)
        self.engine.action({"action":"add"})
        self.row=self.engine.snapshot()["rows"][0]
        with self.engine.lock:
            s=self.engine.get("state")
            for k in ("tm","fb","ai"):
                s["accounts"].append(dict(id=k,service=k,name=k,connected=True,pages=[dict(id="123",name="Test Page")]))
            self.engine.commit(s)
        self.engine.action({"action":"row","id":self.row["id"],"value":dict(tm="tm",fb="fb",ai="ai",page="123",rule="test",designs=["template"],styles=["friend"])})
    def tearDown(self):
        self.engine.close()
        self.temp.cleanup()
    def test_video_uses_template_style_without_a_separate_style(self):
        self.provider.template_state=lambda: dict(ids=["template"],central=[],video=["template"],
                                                  album=[],synced=True,videoSynced=False)
        self.engine.action({"action":"row","id":self.row["id"],"value":{"formats":["video"],"styles":[]}})
        self.engine.action({"action":"test","id":self.row["id"],"publish":False})
        task=self.engine.snapshot()["tasks"][0]
        self.assertEqual((task["format"],task["design"],task["style"]),("video","template",None))

    def test_video_reports_only_missing_product_rules_when_template_is_selected(self):
        self.engine.action({"action":"row","id":self.row["id"],"value":{"formats":["video"],"styles":[],"rule":""}})
        with self.assertRaisesRegex(ValueError,r"^ตั้งค่าก่อนเริ่มงาน · กฎสินค้า$"):
            self.engine.action({"action":"test","id":self.row["id"],"publish":False})
        self.assertEqual(self.engine.snapshot()["tasks"],[])

    def wait(self):
        deadline=time.time()+3
        while self.engine.busy and time.time()<deadline:time.sleep(.01)
        self.assertFalse(self.engine.busy)
    def test_rule_miss_waits_for_edited_snapshot_and_cannot_be_replayed(self):
        e=self.engine
        row=self.row["id"]
        e.action(dict(action="row",id=row,value={"productRules":{"min":200,"rate":15}}))
        original=e.action(dict(action="test",id=row,publish=True))["taskId"]
        self.provider.fail=True
        self.provider.kind="rules"
        with patch.object(self.provider,"incident") as repair:
            e.tick()
            self.wait()
            e.tick()
            repair.assert_not_called()
        self.assertEqual(self.provider.calls,[(original,"search")])
        s=e.snapshot()
        self.assertEqual(s["tasks"][0]["retryAt"],0)
        self.assertEqual(s["rows"][0]["hold"],"rules")
        retry=dict(action="retryRules",id=row,ruleHold=s["rows"][0]["ruleHold"],productRules={"min":199,"rate":15})
        e.close()
        e=self.engine=Engine(self.temp.name,self.provider,wait_for_run=True)
        for action in ("resume","run","test"):
            with self.assertRaises(ValueError):e.action(dict(action=action,id=row))
        with self.assertRaises(ValueError):e.action(dict(retry,productRules={"min":-1}))
        e.action(retry)
        with self.assertRaises(ValueError):e.action(retry)
        s=e.snapshot()
        self.assertFalse(s["rows"][0]["active"])
        self.assertEqual(len(s["tasks"]),1)
        self.assertTrue(s["tasks"][0]["publish"])
        self.assertEqual(s["tasks"][0]["config"]["productRules"]["min"],199)
        self.assertEqual(s["rows"][0]["productRules"]["min"],199)
        e.tick()
        self.wait()
        with self.assertRaises(ValueError):e.action(retry)
        self.assertEqual(self.provider.calls,[(original,"search")]*2)
        e.action(dict(action="cancelTask",id=row,taskId=original))
        self.assertNotIn("hold",e.snapshot()["rows"][0])
    def test_previous_rule_miss_restored_only_with_saved_evidence(self):
        import json
        e=self.engine
        task=e.action(dict(action="test",id=self.row["id"]))["taskId"]
        s=e.snapshot()
        message="หน้ารายละเอียดสินค้าไม่ผ่านกฎ · ราคาต่ำกว่าที่กำหนด"
        s["tasks"][0].update(error=message,attempts=7,retryAt=1234)
        e.commit(s)
        folder=e.root/"tasks"/task
        folder.mkdir(parents=True)
        e.close()
        e=self.engine=Engine(self.temp.name,self.provider)
        self.assertNotIn("hold",e.snapshot()["rows"][0])
        e.close()
        (folder/"product-preview.json").write_text(json.dumps({"message":message,"items":[{"reason":message}]}))
        e=self.engine=Engine(self.temp.name,self.provider)
        self.assertEqual(e.snapshot()["rows"][0]["hold"],"rules")
        e.tick()
        self.assertFalse(self.provider.calls)
    def test_scheduled_rule_hold_stops_enqueue_and_preserves_receipts(self):
        e=self.engine
        row=self.row["id"]
        now=datetime.now(BKK).replace(second=0,microsecond=0)
        e.action(dict(action="row",id=row,value={"schedule":dict(times=[now.strftime("%H:%M")],lead=0,jitter=0)}))
        e.action(dict(action="run",id=row))
        self.provider.fail=True
        self.provider.kind="rules"
        e.tick(now)
        self.wait()
        s=e.snapshot()
        task=s["tasks"][0]
        self.assertEqual(s["rows"][0]["hold"],"rules")
        e.tick(now+timedelta(days=2))
        self.assertEqual(len(e.snapshot()["tasks"]),len(s["tasks"]))
        self.provider.fail=False
        e.action(dict(action="retryRules",id=row,ruleHold=s["rows"][0]["ruleHold"],productRules={"rate":9}))
        self.assertTrue(all(t["config"]["productRules"]["rate"]==9 for t in e.snapshot()["tasks"]))
        e.tick(now)
        self.wait()
        self.assertEqual(self.provider.calls,[(task["id"],"search")]*2)
        self.assertEqual(e.snapshot()["tasks"][0]["stage"],"creative")
    def test_lost_entitlement_retains_queued_step_until_verified(self):
        self.engine.action(dict(action="test",id=self.row["id"]))
        self.engine.allowed=lambda:False
        self.engine.tick()
        self.assertFalse(self.engine.busy)
        self.assertEqual(self.provider.calls,[])
        # Lose access while a step waits in the thread pool.
        with patch.object(self.engine.pool,"submit") as submit:
            self.engine.allowed=lambda:True
            self.engine.tick()
            run, task, keys=submit.call_args.args
            self.engine.allowed=lambda:False
            run(task,keys)
        self.assertFalse(self.engine.busy)
        self.assertEqual(self.provider.calls,[])
        self.engine.allowed=lambda:True
        self.engine.tick()
        self.wait()
        self.assertEqual(self.provider.calls,[(task["id"],"search")])

    def test_preset_copy_is_independent_and_persistent(self):
        preset=self.engine.snapshot()["presets"][0]
        self.engine.action({"action":"row","id":self.row["id"],"value":{"schedule":preset}})
        changed=copy.deepcopy(preset)
        changed["times"]=["00:15"]
        self.engine.action({"action":"preset","value":changed})
        self.assertNotEqual(self.engine.snapshot()["rows"][0]["schedule"]["times"],["00:15"])
        self.engine.close()
        self.engine=Engine(self.temp.name,self.provider)
        self.assertEqual(next(p for p in self.engine.snapshot()["presets"] if p["id"]==preset["id"])["times"],["00:15"])
    def test_delete_requires_challenge_preserves_done(self):
        with self.assertRaises(ValueError):self.engine.action(dict(action="delete",id=self.row["id"],code="0000"))
        with self.engine.lock:
            s=self.engine.get("state")
            for stage in ("done","publish"):
                s["tasks"].append(dict(id=stage,row=self.row["id"],stage=stage))
            self.engine.commit(s)
        code=self.engine.action(dict(action="challenge",id=self.row["id"]))["code"]
        self.engine.action(dict(action="delete",id=self.row["id"],code=code))
        self.assertEqual(self.engine.snapshot()["rows"],[])
        self.assertEqual([t["stage"] for t in self.engine.snapshot()["tasks"]],["done"])
    def test_preparation_before_midnight_and_no_duplicate(self):
        r=self.engine.snapshot()["rows"][0]
        r.update(active=True,schedule=dict(times=["00:15"],lead=60,jitter=0))
        with self.engine.lock:
            s=self.engine.get("state");s["rows"]=[r];self.engine.commit(s)
        before=datetime(2026,12,18,22,30,tzinfo=BKK)
        self.engine.tick(before);self.wait()
        first=self.engine.snapshot()["tasks"]
        self.assertEqual(len(first),1)
        self.assertEqual(first[0]["start"],"2026-12-18T23:15:00+07:00")
        self.assertEqual(self.provider.calls,[])
        self.engine.tick(before);self.wait()
        self.assertEqual(len(self.engine.snapshot()["tasks"]),1)
    def test_preview_stops_before_publication(self):
        self.engine.action(dict(action="test",id=self.row["id"]))
        for _ in range(4):
            self.engine.tick();self.wait()
        self.assertEqual(self.engine.snapshot()["tasks"][0]["stage"],"review")
        self.assertEqual([stage for _,stage in self.provider.calls],["search","creative","render"])
    def test_completed_task_notifies_provider_to_resolve_incident(self):
        self.engine.action(dict(action="test",id=self.row["id"],publish=True))
        with self.engine.lock:
            state=self.engine.get("state")
            task=state["tasks"][0]
            task.update(stage="comment",running=False,retryAt=0)
            self.engine.commit(state)
        self.engine.tick();self.wait()
        self.assertEqual(self.engine.snapshot()["tasks"][0]["stage"],"done")
        self.assertEqual(self.provider.resolved,[task["id"]])
    def test_each_task_randomizes_selected_templates_and_keeps_choice_on_retry(self):
        designs=["template-a","template-b"]
        styles=["friend","expert"]
        self.engine.action(dict(action="row",id=self.row["id"],value=dict(designs=designs,styles=styles)))
        with patch("engine.random.choice",side_effect=["template-b","expert","template-a","friend"]) as choose:
            self.engine.action(dict(action="test",id=self.row["id"]))
            for _ in range(3):
                self.engine.tick();self.wait()
            self.engine.action(dict(action="test",id=self.row["id"]))
        tasks=self.engine.snapshot()["tasks"]
        self.assertEqual([(t["design"],t["style"]) for t in tasks],[("template-b","expert"),("template-a","friend")])
        self.assertEqual([call.args[0] for call in choose.call_args_list],[designs,styles,designs,styles])
        self.provider.fail=True
        with patch("engine.random.choice",side_effect=AssertionError("A retry must retain its selected template")) as retry_choose:
            self.engine.tick();self.wait()
            with self.engine.lock:
                state=self.engine.get("state")
                state["tasks"][1]["retryAt"]=0
                self.engine.commit(state)
            self.engine.tick();self.wait()
        retry_choose.assert_not_called()
        retried=self.engine.snapshot()["tasks"]
        self.assertGreaterEqual(retried[1]["attempts"],2)
        self.assertEqual([(t["design"],t["style"]) for t in retried],[(t["design"],t["style"]) for t in tasks])
        self.engine.close()
        self.engine=Engine(self.temp.name,self.provider)
        self.assertEqual([(t["design"],t["style"]) for t in self.engine.snapshot()["tasks"]],[(t["design"],t["style"]) for t in tasks])
    def test_technical_error_retries_same_step_human_hold(self):
        self.provider.fail=True
        self.engine.action(dict(action="test",id=self.row["id"]))
        self.engine.tick();self.wait()
        t=self.engine.snapshot()["tasks"][0]
        self.assertEqual(t["stage"],"search")
        self.assertGreater(t["retryAt"],time.time())
        self.assertNotIn("hold",self.engine.snapshot()["rows"][0])
        self.provider.kind="captcha"
        with self.engine.lock:
            s=self.engine.get("state");s["tasks"][0]["retryAt"]=0;self.engine.commit(s)
        self.engine.tick();self.wait()
        self.assertEqual(self.engine.snapshot()["rows"][0]["hold"],"captcha")
    def test_resume_does_not_rewind_comment(self):
        self.engine.action(dict(action="test",id=self.row["id"]))
        with self.engine.lock:
            s=self.engine.get("state");s["tasks"][0].update(stage="comment",post_url="https://www.facebook.com/test/posts/123",retryAt=12345);s["rows"][0]["hold"]="login";self.engine.commit(s)
        self.engine.action(dict(action="resume",id=self.row["id"]))
        self.assertEqual(self.engine.snapshot()["tasks"][0]["stage"],"comment")
    def test_resuming_one_preview_never_starts_scheduled_posts(self):
        self.provider.fail=True
        self.provider.kind="credit"
        self.engine.action(dict(action="test",id=self.row["id"],publish=False))
        self.engine.tick();self.wait()
        state=self.engine.snapshot()
        self.assertEqual(state["rows"][0]["hold"],"credit")
        preview=state["tasks"][0]["id"]
        self.provider.fail=False
        self.engine.action(dict(action="resume",id=self.row["id"]))
        self.assertEqual(self.engine.snapshot()["rows"][0]["events"][0]["text"],"ทำงานเดิมต่อ")
        for _ in range(4):
            self.engine.tick();self.wait()
        state=self.engine.snapshot()
        self.assertFalse(state["rows"][0]["active"])
        self.assertEqual([(t["id"],t["stage"]) for t in state["tasks"]],[(preview,"review")])
        self.assertTrue(state["tasks"][0]["test"])
        self.assertFalse(state["tasks"][0]["publish"])
        self.assertEqual([stage for _,stage in self.provider.calls],["search","search","creative","render"])
    def test_resume_preserves_active_schedule_and_retries_same_task(self):
        at=datetime(2026,12,18,8,0,tzinfo=BKK)
        self.provider.fail=True
        self.provider.kind="captcha"
        self.engine.action(dict(action="run",id=self.row["id"]))
        self.engine.tick(at);self.wait()
        state=self.engine.snapshot()
        self.assertEqual(state["rows"][0]["hold"],"captcha")
        task=state["tasks"][0]["id"]
        self.provider.fail=False
        self.engine.action(dict(action="resume",id=self.row["id"]))
        self.engine.tick(at);self.wait()
        state=self.engine.snapshot()
        self.assertTrue(state["rows"][0]["active"])
        self.assertNotIn("hold",state["rows"][0])
        self.assertEqual(self.provider.calls,[(task,"search"),(task,"search")])
        self.assertEqual(state["tasks"][0]["stage"],"creative")
    def test_restart_recovers_running_stage(self):
        self.engine.action(dict(action="test",id=self.row["id"]))
        with self.engine.lock:
            s=self.engine.get("state");s["tasks"][0].update(stage="comment",running=True);self.engine.commit(s)
        self.engine.close()
        self.engine=Engine(self.temp.name,self.provider)
        t=self.engine.snapshot()["tasks"][0]
        self.assertFalse(t["running"])
        self.assertEqual(t["stage"],"comment")
    def restart_waiting_for_run(self):
        self.engine.close()
        self.engine=Engine(self.temp.name,self.provider,wait_for_run=True)

    def test_wait_for_run_preserves_pending_submission_and_receipts(self):
        result=self.engine.action(dict(action="test",id=self.row["id"],publish=True))
        with self.engine.lock:
            state=self.engine.get("state")
            state["tasks"][0].update(stage="publish",retryAt=0)
            state["rows"][0]["active"]=True
            self.engine.commit(state)
        folder=Path(self.temp.name)/"tasks"/result["taskId"]
        folder.mkdir(parents=True)
        receipt=folder/"publish-attempt.json"
        receipt.write_bytes(b'{"marker":"original","at":1}')
        before=self.engine.snapshot()
        self.restart_waiting_for_run()
        self.engine.tick(datetime(2026,12,18,8,0,tzinfo=BKK));self.wait()
        self.assertTrue(self.engine.waiting_for_run(self.row["id"]))
        self.assertEqual(self.provider.calls,[])
        self.assertEqual(self.engine.snapshot()["tasks"],before["tasks"])
        self.assertEqual(self.engine.snapshot()["rows"],before["rows"])
        self.assertEqual(receipt.read_bytes(),b'{"marker":"original","at":1}')

    def test_clicking_same_live_test_resumes_it_without_enabling_schedule(self):
        original=self.engine.action(dict(action="test",id=self.row["id"],publish=True))
        with self.engine.lock:
            state=self.engine.get("state")
            state["tasks"][0].update(stage="publish",retryAt=time.time()+3600)
            state["rows"][0]["active"]=True
            self.engine.commit(state)
        before=copy.deepcopy(self.engine.snapshot()["tasks"][0]["config"])
        self.restart_waiting_for_run()
        resumed=self.engine.action(dict(action="test",id=self.row["id"],publish=True))
        self.assertEqual(resumed,dict(ok=True,taskId=original["taskId"],reused=True))
        self.assertFalse(self.engine.waiting_for_run(self.row["id"]))
        self.engine.tick(datetime(2026,12,18,8,0,tzinfo=BKK));self.wait()
        self.assertEqual(self.provider.calls,[(original["taskId"],"publish")])
        tasks=self.engine.snapshot()["tasks"]
        self.assertEqual(len(tasks),1)
        self.assertEqual(tasks[0]["config"],before)
        self.assertEqual(tasks[0]["stage"],"comment")

    def test_mismatched_test_mode_cannot_release_saved_work(self):
        self.engine.action(dict(action="test",id=self.row["id"],publish=True))
        for saved_mode in (True,False):
            with self.engine.lock:
                state=self.engine.get("state")
                state["tasks"][0]["publish"]=saved_mode
                self.engine.commit(state)
            self.restart_waiting_for_run()
            before=self.engine.snapshot()
            with self.assertRaisesRegex(ValueError,"อีกโหมด"):
                self.engine.action(dict(action="test",id=self.row["id"],publish=not saved_mode))
            self.engine.tick();self.wait()
            self.assertEqual(self.engine.snapshot()["tasks"],before["tasks"])
            self.assertTrue(self.engine.waiting_for_run(self.row["id"]))
            self.assertFalse(self.provider.calls)

    def test_wait_for_run_new_preview_and_pause_control_only_selected_task(self):
        self.restart_waiting_for_run()
        chosen=self.engine.action(dict(action="test",id=self.row["id"],publish=False))
        self.assertFalse(chosen["reused"])
        self.engine.action(dict(action="pause",id=self.row["id"]))
        self.engine.tick();self.wait()
        self.assertFalse(self.provider.calls)
        resumed=self.engine.action(dict(action="test",id=self.row["id"],publish=False))
        self.assertTrue(resumed["reused"])
        for _ in range(4):
            self.engine.tick();self.wait()
        state=self.engine.snapshot()
        self.assertFalse(state["rows"][0]["active"])
        self.assertEqual([(t["id"],t["stage"],t["publish"]) for t in state["tasks"]],
                         [(chosen["taskId"],"review",False)])

    def test_wait_for_run_only_selected_row_is_released(self):
        self.engine.action(dict(action="test",id=self.row["id"]))
        self.engine.action(dict(action="add"))
        second=self.engine.snapshot()["rows"][1]
        self.engine.action(dict(action="row",id=second["id"],value={k:self.engine.snapshot()["rows"][0][k]
                           for k in ("tm","fb","ai","page","rule","designs","styles")}))
        self.engine.action(dict(action="test",id=second["id"]))
        first=self.engine.snapshot()["tasks"][0]["id"]
        self.restart_waiting_for_run()
        self.engine.action(dict(action="resume",id=self.row["id"]))
        self.engine.tick();self.wait()
        self.assertEqual(self.provider.calls,[(first,"search")])
        self.assertTrue(self.engine.waiting_for_run(second["id"]))

    def test_wait_for_run_allows_explicit_schedule_start(self):
        self.restart_waiting_for_run()
        at=datetime(2026,12,18,8,0,tzinfo=BKK)
        self.engine.tick(at);self.wait()
        self.assertFalse(self.engine.snapshot()["tasks"])
        self.engine.action(dict(action="run",id=self.row["id"]))
        self.engine.tick(at);self.wait()
        tasks=self.engine.snapshot()["tasks"]
        self.assertEqual(len(tasks),2)
        self.assertEqual(self.provider.calls,[(tasks[0]["id"],"search")])
        self.assertFalse(any(t["test"] for t in tasks))
        self.assertFalse(self.engine.waiting_for_run(self.row["id"]))
    def test_invalid_schedule_and_page_rejected(self):
        for times in ([],["09:00","09:00"],["25:00"]):
            with self.assertRaises(ValueError):validate_schedule(dict(times=times,lead=60,jitter=0))
        with self.assertRaises(ValueError):
            self.engine.action(dict(action="row",id=self.row["id"],value={"page":"999"}))
    def test_account_used_in_flow_cannot_be_removed(self):
        with self.assertRaisesRegex(ValueError,"Flow"):
            self.engine.action(dict(action="deleteAccount",id="tm"))
    def test_product_rules_and_link_position_survive_restart_and_keep_task_snapshot(self):
        rules=dict(terms="ชั้นวาง, กล่อง",avoid="อะไหล่",min=199,max=1490,
                   rate=10,payout=50,order="payout",pick="top",repeat=7)
        self.engine.action(dict(action="row",id=self.row["id"],value=dict(productRules=rules,linkPlacement="caption")))
        self.engine.action(dict(action="test",id=self.row["id"]))
        task=self.engine.snapshot()["tasks"][0]
        self.assertEqual(task["renderVersion"],2)
        self.assertEqual(task["config"]["productRules"],rules)
        self.assertEqual(task["config"]["linkPlacement"],"caption")
        self.engine.action(dict(action="row",id=self.row["id"],value=dict(linkPlacement="comment")))
        self.assertEqual(self.engine.snapshot()["tasks"][0]["config"]["linkPlacement"],"caption")
        self.engine.close()
        self.engine=Engine(self.temp.name,self.provider)
        row=self.engine.snapshot()["rows"][0]
        self.assertEqual(row["linkPlacement"],"comment")
        self.assertEqual(row["productRules"],rules)
        self.assertEqual((row["repeat"],row["commission"]),(7,10))
    def test_invalid_link_position_and_rules_cannot_be_saved(self):
        with self.assertRaises(ValueError):
            self.engine.action(dict(action="row",id=self.row["id"],value=dict(linkPlacement="both")))
        self.assertEqual(self.engine.snapshot()["rows"][0].get("linkPlacement"),"comment")
        with self.assertRaises(ValueError):
            self.engine.action(dict(action="row",id=self.row["id"],value=dict(productRules={"min":500,"max":100})))
    def test_own_account_serialization(self):
        self.engine.action(dict(action="test",id=self.row["id"]))
        self.engine.action(dict(action="add"))
        second=self.engine.snapshot()["rows"][1]
        self.engine.action(dict(action="row",id=second["id"],value={k:self.engine.snapshot()["rows"][0][k] for k in ("tm","fb","ai","page","rule","designs","styles")}))
        self.engine.action(dict(action="test",id=second["id"]))
        self.engine.tick();self.wait()
        self.assertEqual(len(self.provider.calls),1)

    def test_cancel_preserves_attempt_and_configuration_and_starts_new_search(self):
        original=self.engine.action(dict(action="test",id=self.row["id"],publish=True))
        with self.engine.lock:
            state=self.engine.get("state")
            state["tasks"][0].update(stage="publish",image="/media/original/image.png")
            self.engine.commit(state)
        folder=Path(self.temp.name)/"tasks"/original["taskId"]
        folder.mkdir(parents=True)
        evidence={"publish-attempt.json":b'{"marker":"original","at":1}',"image.png":b"original-image"}
        for name,data in evidence.items():(folder/name).write_bytes(data)
        before=self.engine.snapshot()["tasks"][0]
        self.engine.action(dict(action="cancelTask",id=self.row["id"],taskId=original["taskId"]))
        cancelled=self.engine.snapshot()["tasks"][0]
        self.assertEqual(cancelled["stage"],"cancelled")
        self.assertEqual(cancelled["cancelledFrom"],"publish")
        self.assertTrue(cancelled["cancelledAt"])
        self.assertEqual(cancelled["config"],before["config"])
        self.assertEqual(cancelled["image"],before["image"])
        self.assertFalse(self.engine.snapshot()["rows"][0]["active"])
        for name,data in evidence.items():self.assertEqual((folder/name).read_bytes(),data)
        fresh=self.engine.action(dict(action="test",id=self.row["id"],publish=True))
        self.assertFalse(fresh["reused"])
        self.assertNotEqual(fresh["taskId"],original["taskId"])
        tasks=self.engine.snapshot()["tasks"]
        self.assertEqual(tasks[1]["stage"],"search")
        self.assertNotIn("image",tasks[1])
        self.engine.tick();self.wait()
        self.assertEqual(self.provider.calls,[(fresh["taskId"],"search")])
        self.engine.close()
        self.engine=Engine(self.temp.name,self.provider)
        self.assertEqual(self.engine.snapshot()["tasks"][0]["stage"],"cancelled")

    def test_cancelled_inflight_result_cannot_restart_the_task(self):
        original=self.engine.action(dict(action="test",id=self.row["id"],publish=True))
        with self.engine.lock:
            state=self.engine.get("state")
            state["tasks"][0]["stage"]="publish"
            self.engine.commit(state)
        entered,release=threading.Event(),threading.Event()
        def completing(task,state):
            self.provider.calls.append((task["id"],task["stage"]))
            entered.set()
            self.assertTrue(release.wait(3))
            return dict(stage="comment",post_url="https://www.facebook.com/123/posts/456")
        with patch.object(self.provider,"perform",side_effect=completing):
            self.engine.tick()
            try:
                self.assertTrue(entered.wait(2))
                self.engine.action(dict(action="cancelTask",id=self.row["id"],taskId=original["taskId"]))
            finally:release.set()
            self.wait()
        task=self.engine.snapshot()["tasks"][0]
        self.assertEqual(task["stage"],"cancelled")
        self.assertFalse(task["running"])
        self.assertEqual(task["post_url"],"https://www.facebook.com/123/posts/456")
        self.assertEqual(task["cancellationResult"]["stage"],"comment")
        self.engine.action(dict(action="run",id=self.row["id"]))
        self.engine.tick(datetime(2026,12,18,22,0,tzinfo=BKK));self.wait()
        self.assertEqual(self.provider.calls,[(original["taskId"],"publish")])

    def test_cancel_disarms_saved_row_without_removing_other_tasks(self):
        original=self.engine.action(dict(action="test",id=self.row["id"],publish=True))
        self.restart_waiting_for_run()
        self.engine.action(dict(action="resume",id=self.row["id"]))
        self.engine.action(dict(action="cancelTask",id=self.row["id"],taskId=original["taskId"]))
        self.assertTrue(self.engine.waiting_for_run(self.row["id"]))
        self.engine.tick();self.wait()
        self.assertFalse(self.provider.calls)
        cancelled=self.engine.snapshot()["tasks"][0]
        again=self.engine.action(dict(action="cancelTask",id=self.row["id"],taskId=original["taskId"]))
        self.assertEqual(again["taskId"],original["taskId"])
        self.assertEqual(self.engine.snapshot()["tasks"][0],cancelled)
        with self.assertRaisesRegex(ValueError,"ไม่พบงาน"):
            self.engine.action(dict(action="cancelTask",id=self.row["id"],taskId="missing"))

    def test_cancelled_inflight_failure_never_holds_or_reports_new_incident(self):
        original=self.engine.action(dict(action="test",id=self.row["id"],publish=True))
        task=copy.deepcopy(self.engine.snapshot()["tasks"][0])
        def cancelled_failure(task,state):
            self.engine.action(dict(action="cancelTask",id=self.row["id"],taskId=original["taskId"]))
            raise ServiceError("login","session expired after cancellation")
        with patch.object(self.provider,"perform",side_effect=cancelled_failure),patch.object(self.provider,"incident") as incident:
            self.engine.execute(task,set())
            incident.assert_not_called()
        state=self.engine.snapshot()
        self.assertEqual(state["tasks"][0]["stage"],"cancelled")
        self.assertIn("session expired",state["tasks"][0]["cancellationError"])
        self.assertNotIn("hold",state["rows"][0])

    def test_fresh_test_replaces_pending_row_work_and_preserves_other_history(self):
        old=self.engine.action(dict(action="test",id=self.row["id"],publish=True))["taskId"]
        with self.engine.lock:
            state=self.engine.get("state")
            state["tasks"][0].update(stage="publish",image="/media/original/image.png",product={"name":"old product"})
            completed=copy.deepcopy(state["tasks"][0])
            completed.update(id="d"*32,key="finished",stage="done")
            state["tasks"].append(completed)
            self.engine.commit(state)
        folder=Path(self.temp.name)/"tasks"/old
        folder.mkdir(parents=True)
        attempt=folder/"publish-attempt.json"
        attempt.write_bytes(b'{"marker":"original","at":1}')
        self.engine.action(dict(action="add"))
        second=self.engine.snapshot()["rows"][1]
        self.engine.action(dict(action="row",id=second["id"],value={k:self.engine.snapshot()["rows"][0][k]
                           for k in ("tm","fb","ai","page","rule","designs","styles")}))
        other=self.engine.action(dict(action="test",id=second["id"],publish=True))["taskId"]
        before=self.engine.snapshot()
        result=self.engine.action(dict(action="test",id=self.row["id"],publish=False,fresh=True))
        state=self.engine.snapshot()
        tasks={task["id"]:task for task in state["tasks"]}
        self.assertEqual((result["fresh"],result["cancelledCount"],result["reused"]),(True,1,False))
        self.assertNotEqual(result["taskId"],old)
        self.assertEqual(tasks[old]["stage"],"cancelled")
        self.assertEqual(tasks[old]["config"],before["tasks"][0]["config"])
        self.assertEqual(tasks[old]["image"],before["tasks"][0]["image"])
        self.assertEqual(tasks["d"*32],completed)
        self.assertEqual(tasks[other],next(t for t in before["tasks"] if t["id"]==other))
        self.assertEqual(attempt.read_bytes(),b'{"marker":"original","at":1}')
        self.assertEqual(tasks[result["taskId"]]["stage"],"search")
        self.assertFalse(tasks[result["taskId"]]["publish"])
        self.assertNotIn("image",tasks[result["taskId"]])
        self.assertNotIn("product",tasks[result["taskId"]])
        self.assertFalse(state["rows"][0]["active"])

    def test_fresh_start_waits_for_old_inflight_step_before_new_search(self):
        original=self.engine.action(dict(action="test",id=self.row["id"],publish=True))
        with self.engine.lock:
            state=self.engine.get("state")
            state["tasks"][0]["stage"]="publish"
            state["tasks"][0]["config"].update(tm="old-tm",fb="old-fb",ai="old-ai")
            self.engine.commit(state)
        entered,release=threading.Event(),threading.Event()
        def completing(task,state):
            self.provider.calls.append((task["id"],task["stage"]))
            entered.set()
            self.assertTrue(release.wait(3))
            return dict(stage="comment",post_url="https://www.facebook.com/123/posts/456")
        with patch.object(self.provider,"perform",side_effect=completing):
            self.engine.tick()
            try:
                self.assertTrue(entered.wait(2))
                fresh=self.engine.action(dict(action="test",id=self.row["id"],publish=True,fresh=True))
                self.engine.tick()
                tasks={t["id"]:t for t in self.engine.snapshot()["tasks"]}
                self.assertEqual(tasks[original["taskId"]]["stage"],"cancelled")
                self.assertFalse(tasks[fresh["taskId"]]["running"])
                self.assertEqual(self.provider.calls,[(original["taskId"],"publish")])
            finally:release.set()
            self.wait()
        self.engine.tick();self.wait()
        tasks={t["id"]:t for t in self.engine.snapshot()["tasks"]}
        self.assertEqual(tasks[original["taskId"]]["stage"],"cancelled")
        self.assertEqual(tasks[original["taskId"]]["cancellationResult"]["stage"],"comment")
        self.assertEqual(self.provider.calls,[(original["taskId"],"publish"),(fresh["taskId"],"search")])

    def test_fresh_schedule_requeues_same_time_slots_with_new_generation(self):
        at=datetime(2026,12,18,8,0,tzinfo=BKK)
        self.engine.action(dict(action="run",id=self.row["id"]))
        self.engine.tick(at);self.wait()
        previous=self.engine.snapshot()["tasks"]
        result=self.engine.action(dict(action="run",id=self.row["id"],fresh=True))
        self.assertEqual(result["cancelledCount"],2)
        self.assertNotIn("taskId",result)
        self.engine.tick(at);self.wait()
        self.engine.tick(at);self.wait()
        tasks=self.engine.snapshot()["tasks"]
        self.assertEqual(len(tasks),4)
        self.assertTrue(all(t["stage"]=="cancelled" for t in tasks[:2]))
        self.assertEqual([t["config"] for t in tasks[:2]],[t["config"] for t in previous])
        self.assertEqual({t["at"] for t in tasks[:2]},{t["at"] for t in tasks[2:]})
        self.assertTrue({t["key"] for t in tasks[:2]}.isdisjoint(t["key"] for t in tasks[2:]))
        self.assertTrue(all(t["key"].endswith(result["flowGeneration"]) for t in tasks[2:]))
        self.assertTrue(all(t["config"]["flowGeneration"]==result["flowGeneration"] for t in tasks[2:]))

    def test_fresh_request_replay_is_persistent_and_never_cancels_accepted_task(self):
        request=dict(action="test",id=self.row["id"],publish=True,fresh=True,
                     requestId="00000000-0000-4000-8000-000000000001")
        first=self.engine.action(request)
        accepted=self.engine.snapshot()
        self.assertEqual(self.engine.action(request),first)
        self.assertEqual(self.engine.snapshot(),accepted)
        self.engine.close()
        self.engine=Engine(self.temp.name,self.provider,wait_for_run=True)
        self.assertTrue(self.engine.waiting_for_run(self.row["id"]))
        self.assertEqual(self.engine.action(request),first)
        self.assertFalse(self.engine.waiting_for_run(self.row["id"]))
        self.assertEqual(self.engine.snapshot(),accepted)
        self.assertEqual(self.engine.snapshot()["tasks"][0]["stage"],"search")
        with self.assertRaisesRegex(ValueError,"อีกแบบ"):
            self.engine.action({**request,"publish":False})
        self.assertEqual(self.engine.snapshot(),accepted)
        self.engine.tick();self.wait()
        self.assertEqual(self.provider.calls,[(first["taskId"],"search")])

    def test_replayed_start_does_not_override_pause_or_start_superseded_work(self):
        self.restart_waiting_for_run()
        request=dict(action="test",id=self.row["id"],publish=True,fresh=True,
                     requestId="00000000-0000-4000-8000-000000000001")
        first=self.engine.action(request)
        self.engine.action(dict(action="pause",id=self.row["id"]))
        self.assertEqual(self.engine.action(request),first)
        self.assertTrue(self.engine.waiting_for_run(self.row["id"]))
        self.engine.tick();self.wait()
        self.assertFalse(self.provider.calls)
        second=self.engine.action({**request,"requestId":"00000000-0000-4000-8000-000000000002"})
        self.restart_waiting_for_run()
        self.assertEqual(self.engine.action(request),first)
        self.assertTrue(self.engine.waiting_for_run(self.row["id"]))
        self.engine.tick();self.wait()
        self.assertFalse(self.provider.calls)
        tasks={t["id"]:t for t in self.engine.snapshot()["tasks"]}
        self.assertEqual(tasks[first["taskId"]]["stage"],"cancelled")
        self.assertEqual(tasks[second["taskId"]]["stage"],"search")

    def test_fresh_start_rejects_invalid_request_ids_and_bounds_saved_requests(self):
        for invalid in (None,1,"","not-a-uuid"):
            with self.assertRaisesRegex(ValueError,"รหัสคำสั่ง"):
                self.engine.action(dict(action="test",id=self.row["id"],fresh=True,requestId=invalid))
        self.assertFalse(self.engine.snapshot()["tasks"])
        for n in range(102):
            self.engine.action(dict(action="test",id=self.row["id"],fresh=True,
                                    requestId=f"00000000-0000-4000-8000-{n:012x}"))
        state=self.engine.snapshot()
        self.assertEqual(len(state["launchRequests"]),100)
        self.assertEqual(state["launchRequests"][0]["requestId"],"00000000-0000-4000-8000-000000000002")
        self.assertEqual(sum(t["stage"]=="search" for t in state["tasks"]),1)

if __name__=="__main__":unittest.main()

