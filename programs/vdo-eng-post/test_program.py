import asyncio
import base64
import io
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch, AsyncMock

from fastapi.testclient import TestClient
from PIL import Image

import engine as db
import providers as api
from start import app, config, URL

CFG = dict(name="Test", profile="test", platforms=["facebook", "youtube"],
           theme="cats", template="story", voice="m", low=40, high=60,
           days=[0, 2], times=["00:30", "19:00"])
TOPICS = [dict(title=str(i), story="story") for i in range(3)]


class Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = patch.object(db, "ROOT", Path(temp.name))
        root.start()
        self.addCleanup(root.stop)
        desk = patch.object(db, "STORY_DESK", db.ROOT / "desk")
        desk.start()
        self.addCleanup(desk.stop)
        queue = patch.object(api.chat_agent, "queue_edit", return_value="sent")
        reports = patch.object(api.chat_agent, "report")
        reports.start()
        self.addCleanup(reports.stop)
        self.queue_edit = queue.start()
        self.addCleanup(queue.stop)
        db.channels.clear()
        db.trash.clear()
        self.client = TestClient(app, base_url=URL, headers={"origin": URL})

    def test_delete_task_preserves_movie_and_skips_slot_on_refill(self):
        cfg = config(CFG)
        tasks = db.new_tasks(cfg, TOPICS, db.time.time()+db.LEAD)
        c = dict(id=db.uid(), active=False, revision=7, config=cfg, tasks=tasks, ideas=TOPICS.copy())
        db.channels[c["id"]] = c
        target = tasks[-1]
        movie = db.ROOT/c["id"]/"chat-motion"/(target["id"]+"-v1")/"clip.mp4"
        movie.parent.mkdir(parents=True)
        movie.write_bytes(b"clip")
        target.update(state="ready", file=str(movie))
        db.request_story(target, "discuss")
        db.sync_stories()
        payload = dict(id=c["id"],revision=7,task=target["id"])
        response = self.client.post("/action/deleteTask",json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([t["id"] for t in response.json()["tasks"]], [t["id"] for t in tasks[:2]])
        self.assertNotIn(target["id"], (db.STORY_DESK/"inbox.json").read_text("utf8"))
        self.assertEqual(movie.read_bytes(), b"clip")
        self.assertTrue(self.client.get("/videos").json())
        self.assertEqual(self.client.post("/action/deleteTask",json=payload).status_code, 400)
        db.channels.clear()
        db.load()
        c = db.channels[c["id"]]
        self.assertEqual(len(db.public(c)["tasks"]), 2)
        c["active"] = True
        db.append_ideas(c)
        self.assertEqual(db.missing_tasks(c), 0)
        self.assertNotIn(target["at"], [t["at"] for t in db.public(c)["tasks"]])

    def test_delete_task_during_flow_checks_target_and_revision(self):
        cfg = config(CFG)
        tasks = db.new_tasks(cfg, TOPICS, db.time.time()+db.LEAD)
        c = dict(id=db.uid(), active=True, revision=2, config=cfg, tasks=tasks)
        db.channels[c["id"]] = c
        payload = dict(id=c["id"], revision=2, task=tasks[0]["id"])
        for state in ("making", "sending", "pending", "posted", "cancelled"):
            tasks[0]["state"] = state
            self.assertEqual(self.client.post("/action/deleteTask", json=payload).status_code, 400)
        tasks[0].update(state="queued", preview="working")
        self.assertEqual(self.client.post("/action/deleteTask", json=payload).status_code, 400)
        payload["task"] = tasks[1]["id"]
        self.assertEqual(self.client.post("/action/deleteTask", json=dict(payload,revision=1)).status_code, 400)
        with patch.dict(db.workers, {(c["id"],tasks[1]["id"]):object()}):
            self.assertEqual(self.client.post("/action/deleteTask", json=payload).status_code, 400)
        self.assertEqual(self.client.post("/action/deleteTask", json=payload).status_code, 200)
        self.assertTrue(c["active"])
        self.assertEqual(tasks[0]["preview"], "working")
        self.assertEqual(tasks[1]["state"], "cancelled")

    def test_delete_channel_removes_queue_but_keeps_shared_media_and_restores_after_restart(self):
        cfg = config(CFG)
        tasks = db.new_tasks(cfg, TOPICS, db.time.time()+db.LEAD)
        c = dict(id=db.uid(), active=False, revision=7, config=cfg, tasks=tasks, kie="private")
        other = dict(id=db.uid(), active=False, revision=2, config=cfg, tasks=[])
        db.channels.update({c["id"]:c, other["id"]:other})
        db.save(other)
        movie = db.ROOT/c["id"]/"chat-motion"/(tasks[0]["id"]+"-old")/"clip.mp4"
        movie.parent.mkdir(parents=True)
        movie.write_bytes(b"original clip")
        tasks[0].update(state="ready", file=str(movie))
        db.request_story(tasks[1], "discuss")
        db.save(c)
        db.sync_stories()
        inbox = db.STORY_DESK / "inbox.json"
        self.assertIn(tasks[1]["id"], inbox.read_text("utf8"))
        payload = dict(id=c["id"],revision=7)
        deleted = self.client.post("/action/deleteChannel",json=payload)
        self.assertEqual(deleted.status_code,200,deleted.text)
        self.assertNotIn(tasks[1]["id"], inbox.read_text("utf8"))
        self.assertNotEqual(self.client.post("/action/run",json=payload).status_code,200)
        self.assertNotEqual(self.client.post("/action/plan",json={**payload,"config":cfg}).status_code,200)
        db.channels.clear()
        db.trash.clear()
        db.load()
        self.assertEqual([row["id"] for row in self.client.get("/state").json()], [other["id"]])
        trash = self.client.get("/deleted-channels").json()
        self.assertEqual(len(trash),1)
        self.assertEqual(set(trash[0]), {"id","name","deletedAt","revision"})
        video = self.client.get("/videos").json()[0]
        self.assertEqual(self.client.get("/videos/"+video["id"]).content,b"original clip")
        restored = self.client.post("/action/restoreChannel", json=trash[0])
        self.assertEqual(restored.status_code,200,restored.text)
        self.assertNotIn("private", restored.text)
        self.assertEqual(self.client.get("/deleted-channels").json(), [])
        self.assertIn(tasks[1]["id"], inbox.read_text("utf8"))
        self.assertEqual(db.channels[c["id"]]["tasks"][0]["file"],str(movie))
        self.assertFalse(db.channels[c["id"]]["active"])
        self.assertNotEqual(self.client.post("/action/deleteChannel",json=payload).status_code,200)

    def test_delete_refuses_active_or_busy_channel(self):
        task = db.new_tasks(CFG,TOPICS,db.time.time())[0]
        c = dict(id=db.uid(),active=True,revision=1,config=CFG,tasks=[task])
        db.channels[c["id"]] = c
        def attempt():
            result = self.client.post("/action/deleteChannel",json=dict(id=c["id"],revision=1))
            self.assertEqual(result.status_code,400)
            self.assertIn(c["id"],db.channels)
            self.assertNotIn(c["id"],db.trash)
        attempt()
        c["active"] = False
        task["preview"] = "working"
        attempt()
        task.update(state="sending",preview="done")
        attempt()

    def test_existing_account_pages_survive_reopen_and_refresh(self):
        import shared_facebook
        profile = db.ROOT / "managed-profile"
        result = dict(shared=True, person="Existing account", owner="123",
                      pages=[dict(id="456",name="Page")])
        with patch.object(shared_facebook,"snapshot",return_value=dict(shared=True,pages=[])), patch.object(
                shared_facebook,"profile",return_value=profile), patch("accounts.connect",return_value=result):
            response = self.client.post("/action/accountPages",json={"account":"existing"})
            self.assertEqual(response.status_code,200,response.text)
            rows=self.client.get("/facebook-accounts").json()
            self.assertEqual(rows[0]["pages"],result["pages"])
            self.assertTrue(rows[0]["cached"])
            with patch.object(shared_facebook,"profile",return_value=db.ROOT/"other-profile"):
                rows=self.client.get("/facebook-accounts").json()
                self.assertEqual(rows[0]["pages"],[])
        self.assertNotEqual(self.client.post("/action/accountPages",json={"account":"missing"}).status_code,200)

    def test_library_assign_and_task_settings_preserve_previous_clip(self):
        import json
        tasks = db.new_tasks(CFG, TOPICS, db.time.time()+db.LEAD)
        c = dict(id=db.uid(), revision=1,active=False,config=config(CFG),tasks=tasks)
        db.channels[c["id"]] = c
        task = tasks[0]
        run = db.ROOT/c["id"]/"chat-motion"/(task["id"]+"-old")
        run.mkdir(parents=True)
        movie=run/"clip.mp4"
        movie.write_bytes(b"local-movie")
        (run/"plan.json").write_text(json.dumps({"caption":"source caption"}))
        rows=self.client.get("/videos").json()
        self.assertEqual(len(rows),1)
        self.assertNotIn("path",rows[0])
        self.assertEqual(self.client.get("/videos/"+rows[0]["id"]).content,b"local-movie")
        payload=dict(id=c["id"],revision=1,task=task["id"],video=rows[0]["id"])
        self.assertEqual(self.client.post("/action/useVideo",json=payload).status_code,200)
        self.assertEqual(task["state"],"ready")
        self.assertTrue(movie.exists())
        self.assertEqual(task["caption"], "source caption")
        self.assertEqual(len(self.client.get("/videos").json()),1)
        at = task["at"] + 600
        change = dict(id=c["id"],revision=c["revision"],task=task["id"],settings={},at=at)
        self.assertEqual(self.client.post("/action/taskSettings",json=change).status_code,200)
        self.assertEqual((task["state"],task["at"]),("ready",at))
        response=self.client.post("/action/taskSettings",json=dict(id=c["id"],revision=c["revision"],
             task=task["id"],settings=dict(cutStyle="rapid"),seconds=90,at=task["at"]))
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(task["state"],"queued")
        self.assertTrue(Path(task["previousPath"]).exists())
        self.assertEqual(db.task_config(c,task)["cutStyle"],"rapid")
        self.assertNotEqual(c["config"]["cutStyle"],"rapid")

    def test_task_versions_only_own_finished_renders_and_current_copy(self):
        import os
        tasks = db.new_tasks(CFG, TOPICS, db.time.time()+db.LEAD)
        c = dict(id=db.uid(), revision=1, active=False, config=config(CFG), tasks=tasks)
        db.channels[c["id"]] = c
        url = "/task-versions/" + c["id"]
        self.assertEqual(self.client.get("/task-versions/missing").status_code, 404)
        folder = db.ROOT / c["id"]
        def render(task, suffix, content, ts):
            movie = folder / "chat-motion" / (task["id"]+"-"+suffix) / "clip.mp4"
            movie.parent.mkdir(parents=True)
            movie.write_bytes(content)
            os.utime(movie, (ts, ts))
            return str(movie)
        t = tasks[0]
        old = render(t, "old", b"first", 100)
        render(t, "partial", b"", 200)
        render(tasks[1], "other", b"unrelated", 300)
        outside = db.ROOT / "outside.mp4"
        outside.write_bytes(b"outside")
        t.update(file=old, previewPath=old, previousPath=str(outside), state="ready")
        self.assertEqual(self.client.get(url).json(), {})
        render(t, "new", b"second", 400)
        data = self.client.get(url).json()
        self.assertEqual(list(data), [t["id"]])
        clips = data[t["id"]]
        self.assertEqual([r["current"] for r in clips], [False, True])
        self.assertEqual(set(clips[0]), {"id", "modified", "current"})
        self.assertEqual([self.client.get("/videos/"+r["id"]).content for r in clips], [b"second", b"first"])
        payload = dict(id=c["id"], revision=1, task=t["id"], video=clips[0]["id"])
        self.assertEqual(self.client.post("/action/useVideo", json=payload).status_code, 200)
        updated = self.client.get(url).json()[t["id"]]
        self.assertEqual([r["current"] for r in updated], [True, False])
        self.assertEqual([r["id"] for r in updated], [r["id"] for r in clips])

    def test_plan_appends_and_preserves_existing_tasks_and_their_concepts(self):
        import copy
        native = dict(CFG, method="chrome", profile="Page", platforms=["facebook"],
                      facebook_person="Owner", facebook_page="1234")
        old_cfg = config(native)
        tasks = db.new_tasks(old_cfg, TOPICS, db.time.time()+db.LEAD)
        c = dict(id=db.uid(), revision=1, active=False, config=old_cfg, tasks=tasks, kie=api.secret("private"))
        db.channels[c["id"]] = c
        folder = db.ROOT/c["id"]
        folder.mkdir(parents=True)
        movie = folder/"approved.mp4"
        movie.write_bytes(b"approved")
        tasks[0].update(state="ready", file=str(movie), previewPath=str(movie), previousPath=str(movie),
                        caption="Keep caption", postText="Keep hashtags #approved",
                        settings=dict(cutStyle="rapid"), stepNotes={"ภาพตัวละครและฉาก":"Keep edit"})
        # Existing installations have no per-task concept snapshot yet.
        for t in tasks:
            t.pop("config")
        db.request_story(tasks[1], "discuss")
        tasks[1]["editor"]["seen"] = False
        saved = copy.deepcopy(tasks)
        last = max(t["at"] for t in tasks)
        cfg = dict(native, template="new style", narration="new narration", theme="new topic", times=["11:00"])
        response = self.client.post("/action/plan", json=dict(
            id=c["id"], revision=1, config=cfg, previewPlan=True))
        self.assertEqual(response.status_code, 200, response.text)
        for before, after in zip(saved, c["tasks"]):
            snapshot = after["config"]
            self.assertEqual({k:v for k,v in after.items() if k != "config"}, before)
            self.assertEqual(snapshot, old_cfg)
        added = c["tasks"][len(saved):]
        self.assertTrue(added)
        self.assertTrue(all(t["at"] > last for t in added))
        self.assertEqual(len({t["at"] for t in c["tasks"]}), len(c["tasks"]))
        self.assertEqual(db.task_config(c,tasks[0])["template"], old_cfg["template"])
        self.assertEqual(db.task_config(c,tasks[0])["cutStyle"], "rapid")
        self.assertEqual(db.task_config(c,added[0])["template"], "new style")
        self.assertEqual(movie.read_bytes(), b"approved")
        # Settings may be edited later without replacing the concept snapshot.
        updated = self.client.post("/action/taskSettings",json=dict(id=c["id"],revision=c["revision"],
            task=tasks[0]["id"], settings=dict(narration="custom narration")))
        self.assertEqual(updated.status_code,200,updated.text)
        self.assertEqual(db.task_config(c,tasks[0])["template"], old_cfg["template"])
        db.channels.clear()
        db.load()
        loaded = db.channels[c["id"]]
        self.assertEqual(loaded["tasks"][0]["state"], "queued")
        self.assertEqual(loaded["tasks"][0]["previousPath"], str(movie))
        self.assertEqual(db.task_config(loaded,loaded["tasks"][0])["template"], old_cfg["template"])
        self.assertEqual(loaded["tasks"][1]["editor"], saved[1]["editor"])
        before=copy.deepcopy(loaded)
        stale=self.client.post("/action/plan",json=dict(id=c["id"],revision=1,config=cfg,previewPlan=True))
        self.assertNotEqual(stale.status_code,200)
        self.assertEqual(loaded,before)

    def test_duration_change_adapts_script_automatically_without_posting(self):
        import copy, json
        tasks=db.new_tasks(config(CFG),TOPICS[:1],db.time.time()+db.LEAD)
        c=dict(id=db.uid(),revision=1,active=False,config=config(CFG),tasks=tasks)
        db.channels[c["id"]]=c
        t=tasks[0]
        t["seconds"]=50
        folder=db.ROOT/c["id"]
        folder.mkdir(parents=True)
        movie=folder/"old.mp4"
        movie.write_bytes(b"old movie")
        t.update(state="ready",file=str(movie),previewPath=str(movie),postText="Keep my caption #tag")
        with patch.object(db,"schedule_drafts") as schedule, patch.object(api,"publish") as publish:
            # Moving the post time must keep the finished clip and avoid AI work.
            result=self.client.post("/action/taskSettings",json=dict(id=c["id"],revision=1,task=t["id"],at=t["at"]+600))
            self.assertEqual(result.status_code,200,result.text)
            self.assertNotIn("editor",t)
            self.assertEqual(t["file"],str(movie))
            result=self.client.post("/action/taskSettings",json=dict(id=c["id"],revision=c["revision"],task=t["id"],seconds=30))
            self.assertEqual(result.status_code,200,result.text)
            schedule.assert_called()
            publish.assert_not_awaited()
        job=t["editor"]["job"]
        self.assertEqual(t["editor"]["mode"],"resize")
        self.assertEqual(t["editor"]["originalSeconds"],50)
        self.assertEqual(t["state"],"queued")
        self.assertEqual(t["previousPath"],str(movie))
        self.assertEqual(t["storyVersions"][0]["seconds"],50)
        # Restarting or retrying retains the job and original work.
        db.channels.clear()
        db.load()
        c=db.channels[c["id"]]
        t=c["tasks"][0]
        self.assertEqual(t["editor"]["job"],job)
        before=copy.deepcopy(t["storyVersions"])
        response=dict(stories=[dict(job=job,title="Different title",story="Same story, shortened",
                      script="บทพากย์เดิมที่ย่อให้กระชับและเข้าใจได้ในเวลาสามสิบวินาที",caption="AI caption")])
        with patch.object(api.chat_agent,"ask_json",return_value=response) as ask, patch.object(api,"render") as render:
            async def flow():
                db.schedule_drafts(c)
                await db.draft_jobs[c["id"]]
            asyncio.run(flow())
            prompt, brief=ask.await_args.args
            data=json.loads(brief)["tasks"][0]
            self.assertTrue(data["resize"])
            self.assertEqual(data["originalSeconds"],50)
            self.assertEqual(data["seconds"],30)
            self.assertEqual(data["originalStory"],TOPICS[0]["story"])
            render.assert_not_awaited()
        self.assertNotIn("editor",t)
        self.assertEqual(t["title"],TOPICS[0]["title"])
        self.assertEqual(t["adaptedScript"]["seconds"],30)
        self.assertEqual(t["postText"],"Keep my caption #tag")
        self.assertEqual(t["storyVersions"],before)
        self.assertEqual(movie.read_bytes(),b"old movie")
        self.assertFalse(c["active"])

    def test_resize_publishes_only_after_explicit_immediate_selection(self):
        async def flow():
            for immediate in (False, True):
                tasks=db.new_tasks(config(CFG),TOPICS[:1],db.time.time()+db.LEAD)
                c=dict(id=db.uid(),revision=1,active=False,config=config(CFG),tasks=tasks)
                t=tasks[0]
                db.request_story(t,"resize")
                t["editor"].update(originalSeconds=90,originalStory=t["story"],postAfterResize=immediate)
                reply=dict(stories=[dict(job=t["editor"]["job"],title=t["title"],story="Adapted original",
                                        script="บทที่ปรับแล้วเพื่อใช้สร้างคลิปตามความยาวใหม่")])
                with patch.object(api.chat_agent,"ask_json",return_value=reply), patch.object(db,"create_and_post") as produce:
                    await db.draft_stories(c,[t])
                    await asyncio.sleep(0)
                    if immediate:
                        produce.assert_awaited_once_with(c,t)
                        self.assertTrue(t["postAfterRender"])
                    else:
                        produce.assert_not_awaited()
                        self.assertNotIn("postAfterRender",t)
        asyncio.run(flow())

    def test_resize_reply_cannot_overwrite_a_later_edit(self):
        tasks=db.new_tasks(config(CFG),TOPICS[:1],db.time.time()+db.LEAD)
        c=dict(id=db.uid(),revision=1,active=False,config=config(CFG),tasks=tasks)
        t=tasks[0]
        db.request_story(t,"resize")
        t["editor"].update(originalSeconds=60,originalStory=t["story"])
        old_job=t["editor"]["job"]
        async def answer(*args):
            db.request_story(t,"discuss")
            return dict(stories=[dict(job=old_job,title="stale",story="stale",script="stale spoken script")])
        with patch.object(api.chat_agent,"ask_json",side_effect=answer):
            asyncio.run(db.draft_stories(c,[t]))
        self.assertEqual(t["story"],TOPICS[0]["story"])
        self.assertNotIn("adaptedScript",t)
        self.assertEqual(t["editor"]["mode"],"discuss")

    def test_post_now_reserves_one_task(self):
        import httpx
        async def flow():
            tasks = db.new_tasks(CFG, TOPICS, db.time.time()+db.LEAD)
            c = dict(id=db.uid(),revision=1,active=False,config=dict(CFG,method="chrome"),tasks=tasks)
            db.channels[c["id"]] = c
            path = db.ROOT / "ready.mp4"
            path.write_bytes(b"movie")
            tasks[0].update(state="ready",file=str(path))
            payload = dict(id=c["id"],revision=1,task=tasks[0]["id"])
            entered, release = asyncio.Event(), asyncio.Event()
            async def verify(*args):
                entered.set()
                await release.wait()
            result = {"results":{p:{"success":True} for p in CFG["platforms"]}}
            with patch("start.verify_page",verify), patch.object(api,"facebook_publish",return_value=result) as publish:
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url=URL,headers={"origin":URL}) as client:
                    first = asyncio.create_task(client.post("/action/postNow",json=payload))
                    await asyncio.wait_for(entered.wait(),3)
                    second = await client.post("/action/postNow",json=payload)
                    release.set()
                    self.assertEqual((await first).status_code,200)
                    self.assertNotEqual(second.status_code,200)
                    await asyncio.gather(*list(db.workers.values()))
                    publish.assert_awaited_once()
                    self.assertFalse(c["active"])
                    self.assertEqual([t["state"] for t in tasks],["posted","queued","queued"])
        asyncio.run(flow())

    def test_create_and_publish_one_with_custom_caption(self):
        async def flow():
            tasks = db.new_tasks(CFG,TOPICS,db.time.time()+db.LEAD)
            c = dict(id=db.uid(),active=False,tasks=tasks,config=dict(CFG,method="chrome"),kie=api.secret("test"))
            task=tasks[0]
            self.assertIn("#",task["postText"])
            task.update(postText="Custom #garden",postAfterRender=True)
            movie=db.ROOT/"clip.mp4"
            movie.write_bytes(b"movie")
            result={"results":{p:{"success":True} for p in CFG["platforms"]}}
            with patch.object(api,"render",return_value=str(movie)), patch.object(api,"balance",return_value=500), patch.object(api,"facebook_publish",return_value=result) as send:
                await db.create_and_post(c,task)
                send.assert_awaited_once()
                self.assertEqual(task["caption"],"Custom #garden")
                self.assertEqual([t["state"] for t in tasks],["posted","queued","queued"])
                self.assertFalse(c["active"])
        asyncio.run(flow())

    def test_report_time_for_early_post_and_confirmation(self):
        task = db.new_tasks(CFG, TOPICS[:1], db.time.time()+db.WEEK)[0]
        with patch.object(db.time,"time",return_value=1750000000):
            db.results(task,{"request_id":"waiting","results":{}})
            self.assertNotIn("resultAt", task)
        with patch.object(db.time,"time",return_value=1750000100):
            db.results(task,{"results":{p:{"success":True} for p in CFG["platforms"]}})
        self.assertEqual(task["resultAt"],1750000100)
        self.assertNotEqual(task["resultAt"],task["at"])

    def test_cut_styles(self):
        from cut_renderer import edits
        from studio_steps import run_folder
        from types import SimpleNamespace
        shot = SimpleNamespace(length=10, phrase_t=[0, 1.8, 2.9, 4.6, 6.5, 8.2])
        self.assertEqual(edits(shot, "classic"), [])
        self.assertEqual(edits(shot, "brisk")[0], 2.9)
        counts = [len(edits(shot, style)) for style in ("calm", "brisk", "rapid")]
        self.assertTrue(counts[0] < counts[1] < counts[2])
        task = dict(id="first", seconds=45, **TOPICS[0])
        def folder(style):
            return run_folder(db.ROOT, config(dict(CFG,cutStyle=style)), task)
        old = config(CFG)
        old.pop("cutStyle")
        self.assertEqual(run_folder(db.ROOT, old, task), folder("classic"))
        self.assertNotEqual(folder("rapid"), folder("brisk"))
        with self.assertRaises(ValueError):
            config(dict(CFG,cutStyle="invalid"))

    def test_studio_covers(self):
        for name in ("toon-room", "toon-stage"):
            r = self.client.get("/" + name + ".jpg")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(Image.open(io.BytesIO(r.content)).size, (180, 320))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_reference_styles(self):
        clip = db.ROOT / "example.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=320x240:duration=1", str(clip)], check=True)
        prompt = "visual rules " * 400
        with patch.object(api.chat_agent, "ask_json", return_value={"system_prompt": prompt, "topic":"ชีวิตแมว", "summary":"แมวแอบซ่อนในกล่อง"}) as ask:
            def analyze(field):
                response = self.client.post("/action/analyze", data={"field": field},
                                            files={"video": ("example.mp4", clip.read_bytes())})
                self.assertEqual(response.status_code, 200, response.text[:100])
                return response.json()
            motion = analyze("template")
            self.assertEqual(motion["text"], prompt.strip())
            self.assertIn("Motion Graphic", ask.call_args.args[0])
            self.assertTrue(ask.call_args.args[2])
            with Image.open(io.BytesIO(base64.b64decode(motion["cover"].split(",")[1]))) as image:
                self.assertEqual(image.size, (180, 320))
            theme = analyze("theme")
            self.assertTrue(theme["text"].startswith("หัวข้อช่อง · ชีวิตแมว"))
            self.assertIn("แมวแอบซ่อนในกล่อง", theme["text"])
            self.assertNotIn("cover", theme)
            self.assertIn("notice", theme)
            self.assertIn("บทพากย์", ask.call_args.args[0])

    def test_active_chat_handoff(self):
        style = api.reference_style
        with patch.object(style, "JOBS", db.ROOT / "jobs"):
            job = style.queue_job("template", "timing", [], "cover", False)["job"]
            def poll(key):
                return self.client.post("/action/referenceResult", json={"job": key})
            self.assertEqual(poll(job).json(), {"pending": True})
            self.assertEqual(poll("../").status_code, 400)
            (style.JOBS / job / "reply.json").write_text('{"system_prompt":"motion"}', encoding="utf8")
            self.assertEqual(poll(job).json(), {"text": "motion", "cover": "cover"})

    @staticmethod
    def concepts():
        return [dict(name=f"มุมคู่รัก {i}", scope="ชวนคนดูสวมบทตัดสินใจในสถานการณ์ที่พูดลำบาก",
                     angles=[f"ความมั่นใจ {i}", "พื้นที่ส่วนตัว", "คำพูด", "ความต่าง"]) for i in range(10)]

    def test_idea_only_handoff(self):
        style = api.reference_style
        with patch.object(style, "JOBS", db.ROOT / "jobs"), patch.object(
                api.chat_agent, "ask_json", side_effect=api.chat_agent.ThreadInUse):
            result = self.client.post("/action/directions", json={
                "idea": "แมวบ้าน", "references": ["old-clip"]}).json()
            self.assertNotIn("sheet-", result["message"])
            folder = style.JOBS / result["job"]
            self.assertIn("แมวบ้าน", (folder / "request.txt").read_text(encoding="utf8"))
            rows = self.concepts()
            (folder / "reply.json").write_text(style.json.dumps({"concepts": rows}), encoding="utf8")
            self.assertEqual(style.read_job(result["job"])["directions"], style.direction_batch({"concepts": rows}))

    def test_idea_request_excludes_old_topics_and_retries(self):
        idea = "เรื่องชวนเขิน ถ้าเป็นคุณจะพูดอะไร เช่น แฟนตดตรงหน้า หรือ เรียกชื่อแฟนผิด"
        rows = self.concepts()
        old = "เรื่องบนเตียง ฉบับวิทยาศาสตร์"
        stale = [dict(rows[0], name=old), *rows[1:]]
        with patch.object(api.chat_agent, "ask_json", side_effect=[{"directions": stale}, {"concepts": rows}]) as ask:
            response = self.client.post("/action/directions", json=dict(idea=idea, previous=[old],
                context=old, tone="เพื่อนเมาท์", references=["old"]))
        self.assertEqual(response.json()["directions"][0]["angles"], "|".join(rows[0]["angles"]))
        self.assertNotIn("example", response.json()["directions"][0])
        self.assertEqual(ask.await_count, 2)
        prompt, brief = ask.await_args_list[0].args
        self.assertIn("คอนเซปต์", prompt)
        self.assertNotIn(old, brief)
        self.assertIn("เพื่อนเมาท์", brief)
        self.assertIn(idea, brief)
        for invalid in [rows[:-1], stale, rows[:-1]+[rows[0]], [dict(r, angles=["เหตุเดียว"]*4) for r in rows]]:
            with self.assertRaises(ValueError):
                api.reference_style.direction_batch({"concepts": invalid}, [old])
        for source in ("manual", "clip"):
            self.assertEqual(api.chat_agent.idea_brief(dict(directionSource=source, channelIdea=idea)), "")

    def test_channel_concepts_rotate_and_episodes_stay_separate(self):
        from start import preview_topics
        cards = api.reference_style.direction_batch({"concepts": self.concepts()})[:2]
        choices = [row["name"] + " · " + row["scope"] for row in cards]
        cfg = config(dict(CFG, directionSource="idea", theme="\n".join(choices), selectedDirections=choices,
                          channelIdea="เรื่องชวนเขิน ให้คนดูตอบแทน เช่น เรียกชื่อแฟนผิด",
                          directions=cards, ideaCardsVersion=3))
        first = preview_topics(cfg, [], 7)
        self.assertEqual([r["direction"] for r in first], (choices*4)[:7])
        self.assertEqual([r["angle"] for r in first[::2]], cards[0]["angles"].split("|"))
        self.assertFalse(any(r["story"] for r in first))
        self.assertNotIn("เรียกชื่อแฟนผิด", api.chat_agent.idea_brief(cfg))
        old = dict(title="เผลอเรียกชื่อผิด", story="แฟนเรียกชื่อใครบางคนที่ไม่ใช่คุณ")
        new = dict(title="ขอกอดตอนนี้ได้ไหม", story="คุณเพิ่งทะเลาะกัน แฟนเดินมาขอกอด")
        with patch.object(api.chat_agent, "ask_json", return_value={"ideas": [new]}) as ask:
            refill = asyncio.run(api.topics(None, dict(cfg, directionOffset=7, history=[old]), [], 1))
        self.assertIn(old["story"], ask.await_args.args[1])
        self.assertEqual(refill[0]["angle"], "ความต่าง")
        self.assertEqual(refill[0]["direction"], choices[1])
        self.assertEqual(refill[0]["title"], new["title"])
        history = api.EpisodeHistory([old])
        self.assertTrue(history.repeated("เผลอเรียกชื่อผิด?", "อื่น"))
        self.assertTrue(history.repeated("เปลี่ยนแต่ชื่อ", old["story"]))
        self.assertFalse(history.repeated(new["title"], new["story"]))

    def test_thinking_requires_real_inserts_and_backgrounds(self):
        from types import SimpleNamespace as Obj
        from visual_story import THINKING, blocking_issues
        speaker = Obj(set="home", chars=[Obj(who="man")], props=[], cues=[], card=None)
        insert = Obj(set="street", chars=[], props=[Obj(id="bag")], cues=[], card=None)
        plan = Obj(sets=[Obj(id="home"), Obj(id="street")], cast=[Obj(id="man")], props=[Obj(id="bag")], beats=[speaker])
        self.assertTrue(blocking_issues(plan, THINKING))
        plan.beats.append(insert)
        self.assertFalse(blocking_issues(plan, THINKING))
        insert.props[0].id = "missing"
        self.assertTrue(blocking_issues(plan, THINKING))

    def test_direction_rotation_across_batches(self):
        selected = [f"topic {i}" for i in range(10)]
        cfg = dict(CFG, selectedDirections=selected, theme="\n".join(selected), directionOffset=8, tone="กวนหน้าตาย", directionSource="idea", channelIdea="ลองตอบแทนแฟน")
        ideas = [{"title": str(i), "story": "example"} for i in range(4)]
        with patch.object(api.chat_agent, "ask_json", return_value={"ideas": ideas}) as ask:
            result = asyncio.run(api.topics(None, cfg, [], 4))
        self.assertIn(api.chat_agent.STORY_GUIDE, ask.await_args.args[0])
        self.assertIn("กวนหน้าตาย", ask.await_args.args[1])
        self.assertIn("ลองตอบแทนแฟน", ask.await_args.args[1])
        tasks = db.new_tasks(cfg, result, db.time.time())
        self.assertEqual([t["direction"] for t in tasks], selected[8:] + selected[:2])

    def test_midnight(self):
        start = datetime(2026, 12, 13, 22, 30, tzinfo=db.BKK).timestamp()
        slots = list(db.slots(CFG, start + db.LEAD, 5))
        self.assertEqual(slots[0], start + 7200)
        self.assertEqual(len(slots), 4)
        self.assertEqual(slots[2] - slots[0], 172800)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            config(dict(CFG, times=["09:00"] * 2))
        self.assertEqual(self.client.post("/action/run", headers={"origin": "https://example.org"}).status_code, 403)
        self.assertEqual(self.client.get("/start.py").status_code, 404)

    def test_api(self):
        with patch.object(api, "balance", return_value=1000), patch.object(
                api, "accounts", return_value={"facebook": "abc", "youtube": "def"}), patch.object(
                api, "topics", return_value=TOPICS):
            for i in range(2):
                body = dict(config=dict(CFG, name=str(i)), kie="secret-value", social="secret-value")
                res = self.client.post("/action/plan", json=body)
                self.assertEqual(res.status_code, 200, res.text)
                self.assertNotIn("secret-value", res.text)
        plan = res.json()
        plan["tasks"][0]["title"] = "edited"
        self.assertTrue(self.client.post("/action/run", json=plan).json()["active"])
        db.channels.clear()
        db.load()
        self.assertEqual(len(db.channels), 2)
        self.assertEqual(sum(c["active"] for c in db.channels.values()), 1)
        c = db.channels[plan["id"]]
        self.assertEqual(c["tasks"][0]["title"], "edited")
        self.assertEqual(api.secret(c["kie"], True), "secret-value")
        self.assertFalse(self.client.post("/action/stop", json=plan).json()["active"])

    @patch("engine.time.time", return_value=datetime(2026, 12, 16, 10, tzinfo=db.BKK).timestamp())
    def test_run(self, _clock):
        async def flow():
            now = db.time.time()
            tasks = db.new_tasks(CFG, TOPICS, now)
            t = tasks[0]
            t["at"] = now + 7200
            c = dict(id=db.uid(), active=True, config=CFG, tasks=tasks,
                     ideas=[dict(title="another", story="story")], kie=api.secret("test"),
                     social=api.secret("test"))
            with patch.object(api, "topics", return_value=TOPICS), patch.object(api, "balance", return_value=5000), patch.object(
                    api, "render", return_value="mock.mp4") as render, patch.object(
                    api, "publish", return_value={"request_id": "r"}) as post, patch.object(
                    api, "status", return_value={"results": {"facebook": {"success": True},
                                                             "youtube": {"success": False}}}):
                async def advance(offset):
                    db.tick(c, now + offset)
                    db.tick(c, now + offset)
                    await asyncio.gather(*db.workers.values())
                await advance(-1)
                render.assert_not_called()
                await advance(0)
                render.assert_awaited_once()
                self.assertEqual(t["state"], "ready")
                post.assert_not_called()
                await advance(7200)
                self.assertEqual(t["state"], "pending")
                await advance(7201)
                self.assertEqual(t["state"], "partial")
                self.assertEqual(len(tasks), 4)
                post.assert_awaited_once()
                tasks[1]["at"] = now - 1
                db.tick(c, now)
                self.assertEqual(tasks[1]["state"], "missed")
                c["active"] = False
                await asyncio.gather(*db.workers.values())
                await advance(86400)
                render.assert_awaited_once()
        asyncio.run(flow())

    def test_rolling_queue_after_confirmed_post(self):
        async def flow(times, confirm_later):
            cfg = dict(CFG, days=list(range(7)), times=times)
            target = 7 * len(times)
            now = next(db.slots(cfg, db.time.time() + db.LEAD))
            tasks = db.new_tasks(cfg, TOPICS * 5, now)[:target]
            first = tasks[0]
            first["state"] = "ready"
            c = dict(id=db.uid(), config=cfg, tasks=tasks, active=True, ideas=TOPICS.copy(), social=api.secret("test"))
            confirmed = {"results": {"facebook": {"success": True}, "youtube": {"success": True}}}
            with patch.object(api, "publish", return_value={"request_id":"r"} if confirm_later else confirmed), patch.object(api, "status", return_value=confirmed):
                await db.perform(c, "publish", first)
                if confirm_later:
                    self.assertEqual(first["state"], "pending")
                    self.assertFalse(db.missing_tasks(c))
                    self.assertFalse(db.workers)
                    await db.perform(c, "poll", first)
                await asyncio.gather(*db.workers.values())
                await db.refill(c)
                self.assertEqual(first["state"], "posted")
                self.assertEqual(len(tasks), target + 1)
                self.assertEqual(tasks[-1]["at"], now + db.WEEK)
                self.assertEqual(len(c["ideas"]), 2)
                self.assertEqual(db.missing_tasks(c), 0)
        asyncio.run(flow(["09:00"], False))
        asyncio.run(flow(["09:00", "18:00"], True))

    def test_credit(self):
        task = dict(state="queued", seconds=60, at=db.time.time()+600)
        c = dict(id=db.uid(), kie=api.secret("test"), active=True, tasks=[task])
        with patch.object(api, "balance", return_value=0), patch.object(api, "render", AsyncMock()) as render:
            asyncio.run(db.perform(c, "produce", task))
            render.assert_not_called()
            self.assertFalse(c["active"])
            self.assertIn("KIE", c["warning"])

    def test_restart(self):
        c = dict(id=db.uid(), active=True, tasks=[dict(state="sending"), dict(state="making")])
        db.save(c)
        db.load()
        loaded = db.channels[c["id"]]
        self.assertFalse(loaded["active"])
        self.assertEqual([t["state"] for t in loaded["tasks"]], ["unknown", "queued"])

    def test_draft_and_status_shape(self):
        draft = self.client.post("/action/draft", json={"config": CFG, "step": 2, "kie": "private"})
        self.assertEqual(draft.status_code, 200)
        self.assertNotIn("private", draft.text)
        db.channels.clear()
        db.load()
        self.assertEqual(db.channels[draft.json()["id"]]["draftStep"], 2)
        task = {"platforms": ["facebook", "youtube"], "results": {}}
        db.results(task, {"request_id": "r", "status": "in_progress", "results": [
            {"platform": "facebook", "success": True, "message": "Queued"}]})
        self.assertEqual(task["state"], "pending")
        self.assertEqual(task["results"], {})
        db.results(task, {"request_id": "r", "status": "completed", "results": [
            {"platform": "facebook", "success": True, "post_url": "https://example.com/post"},
            {"platform": "youtube", "success": False, "error": "rejected"}]})
        self.assertEqual(task["state"], "partial")
        self.assertEqual(task["results"]["facebook"]["url"], "https://example.com/post")

    def test_retry_keeps_confirmed_posts(self):
        task = dict(id=db.uid(), at=1, request="original", state="partial", profile=CFG["profile"],
                    platforms=CFG["platforms"], results={"facebook": {"ok": True}, "youtube": {"ok": False}})
        channel = dict(id=db.uid(), config=CFG, social=api.secret("test"), active=False, tasks=[task])
        db.channels[channel["id"]] = channel
        with patch.object(api, "retry", return_value={"request_id": "retry"}) as retry:
            response = self.client.post("/action/retry", json={"id": channel["id"], "task": task["id"]})
        self.assertEqual(response.status_code, 200)
        retry.assert_awaited_once_with("test", "original")
        self.assertEqual(task["state"], "pending")
        self.assertEqual(task["results"], {"facebook": {"ok": True}})

    def test_quick_review_no_network_and_check_credit_on_run(self):
        native = dict(CFG, method="chrome", profile="", platforms=["facebook"],
                      facebook_person="Owner", facebook_page="1234")
        draft = self.client.post("/action/draft", json={"config": native, "step": 1, "kie": "private"})
        with patch.object(api, "facebook_pages") as pages, patch.object(api, "balance", return_value=0) as balance, patch.object(api, "topics", side_effect=AssertionError) as ideas:
            res = self.client.post("/action/plan", json={"id": draft.json()["id"], "config": native, "previewPlan": True})
            self.assertEqual(res.status_code, 200, res.text)
            balance.assert_not_awaited()
            ideas.assert_not_awaited()
            plan = res.json()
            self.assertTrue(plan["tasks"])
            self.assertTrue(plan["verifyBeforeRun"])
            folder = db.ROOT / "desk"
            db.story_queue(folder)
            self.assertEqual(len(plan["tasks"]), 4)
            for i, task in enumerate(plan["tasks"]):
                reply = folder / (task["editor"]["job"] + ".json")
                reply.write_text(db.json.dumps(dict(title=f"cats {i}", story="A story about cats")))
            db.story_queue(folder)
            plan = db.public(db.channels[plan["id"]])
            self.assertEqual(plan["tasks"][0]["story"], "A story about cats")
            run = self.client.post("/action/run", json={k: plan[k] for k in ("id", "revision", "tasks")})
            self.assertNotEqual(run.status_code, 200)
            balance.assert_awaited_once()
            pages.assert_not_awaited()
            self.assertFalse(db.channels[plan["id"]]["active"])

    def test_story_discussion_is_staged_and_cancellable(self):
        t = db.new_tasks(CFG, TOPICS, db.time.time())[0]
        c = dict(id=db.uid(), revision=1, active=False, config=CFG, tasks=[t])
        db.channels[c["id"]] = c
        folder = db.ROOT / "desk"
        def edit(op):
            return self.client.post("/action/storyEdit", json=dict(id=c["id"], task=t["id"],
                revision=c["revision"], op=op, job=t.get("editor", {}).get("job")))
        self.assertEqual(edit("discuss").status_code, 200)
        inbox = folder / "inbox.json"
        self.assertIn(t["editor"]["job"], inbox.read_text(encoding="utf8"))
        self.assertFalse(t["editor"]["seen"])
        old = folder / (t["editor"]["job"] + ".json")
        old.with_suffix(".seen").touch()
        db.story_queue(folder)
        self.assertTrue(db.public(c)["tasks"][0]["editor"]["seen"])
        self.assertEqual(edit("cancel").status_code, 200)
        self.assertEqual(inbox.read_text(encoding="utf8"), "[]")
        old.write_text('{"title":"late","story":"obsolete"}')
        edit("discuss")
        db.story_queue(folder)
        self.assertNotIn("proposal", t["editor"])
        self.assertFalse(t["editor"]["seen"])
        reply = folder / (t["editor"]["job"] + ".json")
        reply.write_text('{"title":"new","story":"revised"}')
        db.story_queue(folder)
        self.assertEqual(t["story"], "story")
        self.assertEqual(t["editor"]["proposal"]["story"], "revised")
        self.assertEqual(edit("accept").status_code, 200)
        self.assertEqual(t["story"], "revised")
        self.assertNotIn("editor", t)
        c["active"] = True
        self.assertEqual(edit("discuss").status_code, 400)

    def test_manual_clip_ready_without_publishing(self):
        import start
        import httpx
        async def flow():
            t = db.new_tasks(CFG, TOPICS, db.time.time())[0]
            stamp = t["at"]
            c = dict(id=db.uid(), revision=1, active=False, config=CFG, tasks=[t], kie=api.secret("test"))
            db.channels[c["id"]] = c
            movie = db.ROOT / c["id"] / "sample.mp4"
            movie.parent.mkdir()
            movie.write_bytes(b"sample")
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                    base_url=URL, headers={"origin": URL}) as client:
                payload = dict(id=c["id"], task=t["id"], revision=1)
                with patch.object(api, "balance", return_value=100), patch.object(
                        api, "render", return_value=str(movie)) as render, patch.object(
                        start, "verify_page") as pages, patch.object(api, "facebook_publish") as publish:
                    result = await client.post("/action/previewClip", json=payload)
                    self.assertEqual(result.status_code, 200, result.text)
                    await asyncio.gather(*list(db.workers.values()))
                    self.assertEqual(t["preview"], "done")
                    self.assertNotIn("previewPath", db.public(c)["tasks"][0])
                    self.assertFalse(c["active"])
                    self.assertEqual((t["state"], t["at"]), ("ready", stamp))
                    url = "/clip/" + c["id"] + "/" + t["id"]
                    self.assertEqual((await client.get(url)).content, b"sample")
                    self.assertEqual((await client.get(url + "?preview=true")).content, b"sample")
                    payload["revision"] = c["revision"]
                    self.assertEqual((await client.post("/action/previewClip", json=payload)).status_code, 400)
                    render.assert_awaited_once()
                    pages.assert_not_awaited()
                    publish.assert_not_awaited()
                    db.clear_preview(t)
                    self.assertEqual((await client.get(url + "?previous=true")).content, b"sample")
                    self.assertEqual((await client.get(url)).status_code, 404)
                    self.assertNotIn("previousPath", db.public(c)["tasks"][0])
                    self.assertEqual(t["state"], "queued")
                    self.assertEqual((await client.get(url + "?preview=true")).status_code, 404)
        asyncio.run(flow())

    def test_manual_queue_can_submit_two_tasks_and_reject_duplicates(self):
        async def flow():
            tasks = db.new_tasks(CFG, TOPICS, db.time.time() + db.LEAD)
            c = dict(id=db.uid(), revision=1, active=False, config=CFG, tasks=tasks, kie=api.secret("test"))
            movie = db.ROOT / "test.mp4"
            movie.write_bytes(b"sample")
            with patch.object(db,"render_lock",asyncio.Lock()), patch.object(api,"balance",return_value=500), patch.object(
                    api,"render",return_value=str(movie)) as render, patch.object(api,"publish") as publish:
                db.start_preview(c,tasks[0])
                db.start_preview(c,tasks[1])
                with self.assertRaises(ValueError):
                    db.start_preview(c,tasks[0])
                await asyncio.gather(*list(db.workers.values()))
                self.assertEqual([t["state"] for t in tasks], ["ready","ready","queued"])
                self.assertEqual(render.await_count, 2)
                c["active"] = True
                db.tick(c,tasks[0]["at"] - 30)
                self.assertEqual(render.await_count, 2)
                publish.assert_not_awaited()
                db.clear_preview(tasks[0])
                self.assertEqual(tasks[0]["state"], "queued")
                self.assertNotIn("file",tasks[0])
        asyncio.run(flow())

    def test_flow_starts_during_manual_render_and_posts_each_clip_once(self):
        import httpx
        import start

        async def flow():
            now = int(db.time.time())
            cfg = dict(CFG, days=[0], times=["10:00"], method="chrome",
                       facebook_person="Owner", facebook_page="123", platforms=["facebook"],
                       accounts={"facebook": "Page"})
            tasks = db.new_tasks(cfg, TOPICS, now)
            manual, ready, later = tasks
            manual["at"] = now + 900
            ready.update(state="ready", file="previous.mp4", at=now+60)
            later["at"] = now + 1200
            c = dict(id=db.uid(), revision=1, active=False, config=cfg, tasks=tasks,
                     kie=api.secret("test"), verifyBeforeRun=True, ideas=[])
            db.channels[c["id"]] = c
            movie = db.ROOT/"finished.mp4"
            movie.write_bytes(b"sample")
            entered, release = asyncio.Event(), asyncio.Event()

            async def render(*args):
                entered.set()
                await release.wait()
                return str(movie)

            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                    base_url=URL, headers={"origin": URL}) as client:
                with patch.object(db,"render_lock",asyncio.Lock()), patch.object(api,"balance",return_value=100), patch.object(
                        api,"render",side_effect=render) as make, patch.object(start,"verify_page",return_value=[{"id":"123"}]), patch.object(
                        api,"facebook_publish",return_value={"results":{"facebook":{"success":True}}}) as post:
                    payload = dict(id=c["id"], revision=1, task=manual["id"])
                    res = await client.post("/action/previewClip", json=payload)
                    self.assertEqual(res.status_code, 200, res.text)
                    await asyncio.wait_for(entered.wait(), 2)
                    worker = db.workers[(c["id"], manual["id"])]
                    res = await client.post("/action/run", json=dict(id=c["id"], revision=1, tasks=[later]))
                    self.assertEqual(res.status_code, 200, res.text)
                    self.assertTrue(c["active"])
                    self.assertEqual(manual["at"], now + 900)
                    self.assertGreaterEqual(later["at"], now + db.LEAD)
                    db.tick(c, now + 60)
                    await db.workers[(c["id"], ready["id"])]
                    self.assertEqual(ready["state"], "posted")
                    self.assertIs(db.workers[(c["id"], manual["id"])], worker)
                    db.tick(c, now + 901)
                    self.assertEqual(manual["preview"], "working")
                    self.assertEqual(manual["state"], "queued")
                    release.set()
                    await worker
                    self.assertEqual(manual["state"], "ready")
                    db.tick(c, now + 902)
                    db.tick(c, now + 902)
                    await db.workers[(c["id"], manual["id"])]
                    self.assertEqual(manual["state"], "posted")
                    make.assert_awaited_once()
                    self.assertEqual([call.args[2]["file"] for call in post.await_args_list],
                                     ["previous.mp4", str(movie)])
        asyncio.run(flow())

    def test_flow_does_not_abandon_pending_manual_clip_or_restart_it_on_edit(self):
        async def flow():
            t = db.new_tasks(CFG, TOPICS[:1], db.time.time())[0]
            c = dict(id=db.uid(), revision=1, active=False, config=CFG, tasks=[t], kie=api.secret("test"))
            entered = asyncio.Event()
            async def render(*args):
                entered.set()
                await asyncio.Event().wait()
            with patch.object(db,"render_lock",asyncio.Lock()), patch.object(api,"balance",return_value=100), patch.object(
                    api,"render",side_effect=render) as make:
                db.start_preview(c,t)
                self.assertFalse(db.flow_blocked(c))
                c["active"] = True
                await asyncio.wait_for(entered.wait(), 2)
                await db.pause_clip(c,t)
                self.assertFalse(c["active"])
                self.assertEqual(t["preview"], "paused")
                db.tick(c,t["at"]-10)
                make.assert_awaited_once()
                self.assertNotIn((c["id"], t["id"]), db.workers)
        asyncio.run(flow())

    def test_run_keeps_finished_clip_and_near_slot(self):
        now = db.time.time()
        t = db.new_tasks(CFG, TOPICS[:1], now)[0]
        t.update(state="ready",file="approved.mp4",caption="approved")
        t["at"] += 600  # Per-task time outside channel slots
        stamp = t["at"]
        c = dict(id=db.uid(), revision=1, active=False, config=CFG, tasks=[t])
        db.channels[c["id"]] = c
        with patch.object(db.time, "time", return_value=stamp-60), patch.object(api, "render") as render, patch.object(
                api, "publish") as publish:
            response = self.client.post("/action/run", json=dict(id=c["id"],revision=1,tasks=[]))
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(c["active"])
            self.assertEqual((t["state"], t["file"], t["at"]), ("ready","approved.mp4",stamp))
            render.assert_not_awaited()
            publish.assert_not_awaited()

    def test_local_draft_jobs(self):
        task = db.new_tasks(dict(CFG, channelIdea="ลองตอบแทนเพื่อน", directionSource="idea"), TOPICS[:1], db.time.time())[0]
        db.request_story(task,"draft")
        c = dict(id=db.uid(), active=False, config=CFG, tasks=[task])
        db.channels[c["id"]] = c
        data = dict(stories=[dict(job=task["editor"]["job"],title="New",story="An original story")])
        task["settings"] = {"narration": "เล่าเป็นบันทึก", "tone": "เมาท์เหมือนเพื่อน"}
        with patch.object(api.chat_agent, "ask_json", return_value=data) as ask:
            asyncio.run(db.draft_stories(c, [task]))
        prompt, brief = ask.await_args.args
        self.assertIn(api.chat_agent.STORY_GUIDE, prompt)
        self.assertIn("เล่าเป็นบันทึก", brief)
        self.assertIn("เมาท์เหมือนเพื่อน", brief)
        self.assertIn("ลองตอบแทนเพื่อน", brief)
        self.assertIn(CFG["theme"], brief)
        self.assertNotIn("editor",task)
        self.assertEqual(task["story"],"An original story")

    def test_stop_running_clip_and_queue_specific_edit_once(self):
        import httpx
        async def flow():
            t = db.new_tasks(CFG, TOPICS, db.time.time())[0]
            c = dict(id=db.uid(),revision=1,active=False,config=CFG,tasks=[t],kie=api.secret("test"))
            db.channels[c["id"]] = c
            started = asyncio.Event()
            async def render(key, config, draft, folder, checkpoint):
                draft["note"] = "Codex กำลังวาดตัวละครและฉาก"
                checkpoint()
                started.set()
                await asyncio.Event().wait()
            with patch.object(db, "render_lock", asyncio.Lock()), patch.object(
                    api,"balance",return_value=100), patch.object(api,"render",side_effect=render):
                db.start_preview(c,t)
                await asyncio.wait_for(started.wait(), 2)
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url=URL,
                                            headers={"origin":URL}) as client:
                    body = dict(id=c["id"],revision=1,task=t["id"],editStep="บทและฉาก")
                    res = await client.post("/action/stopPreview",json=body)
                    self.assertEqual(res.status_code,200,res.text)
                    self.assertEqual(t["preview"],"paused")
                    self.assertEqual(t["editor"]["step"],"บทและฉาก")
                    self.assertIn(t["editor"]["job"],(db.STORY_DESK/"inbox.json").read_text(encoding="utf8"))
                    self.assertEqual((await client.post("/action/stopPreview",json=body)).status_code,400)
                    self.queue_edit.assert_awaited_once_with(t["editor"]["job"],"บทและฉาก")
                    self.assertFalse(c["active"])
        asyncio.run(flow())

    def test_pause_during_voice_waits_for_checkpoint(self):
        async def flow():
            t = db.new_tasks(CFG, TOPICS, db.time.time())[0]
            c = dict(id=db.uid(), active=False,config=CFG,tasks=[t],kie=api.secret("test"))
            started, finish = asyncio.Event(), asyncio.Event()
            async def render(key, config, draft, folder, checkpoint):
                draft["note"] = "กำลังสร้างเสียงพากย์ ผ่าน KIE"
                checkpoint()
                started.set()
                await finish.wait()
                draft["note"] = "กำลังเรนเดอร์"
                checkpoint()
                self.fail("must stop before render")
            with patch.object(db,"render_lock",asyncio.Lock()), patch.object(
                    api,"balance",return_value=100), patch.object(api,"render",side_effect=render):
                db.start_preview(c,t)
                await asyncio.wait_for(started.wait(),2)
                await db.pause_clip(c,t)
                self.assertTrue(t["stopRequested"])
                finish.set()
                await asyncio.gather(*list(db.workers.values()),return_exceptions=True)
                self.assertEqual(t["preview"],"paused")
                self.assertNotIn("file",t)
                self.assertNotIn("stopRequested",t)
        asyncio.run(flow())

    def test_step_outputs_limited_to_matching_task(self):
        import json
        import studio_steps
        t = db.new_tasks(CFG, TOPICS, db.time.time())[0]
        c = dict(id=db.uid(),active=False,config=CFG,tasks=[t])
        db.channels[c["id"]] = c
        folder = studio_steps.run_folder(db.ROOT/c["id"],CFG,t)
        (folder/"assets").mkdir(parents=True)
        (folder/"voice").mkdir()
        (folder/"voice/b00.mp3").write_bytes(b"sound")
        (folder/"assets/set_room.png").write_bytes(b"image")
        (folder/"private.txt").write_text("private")
        (folder/"plan.json").write_text(json.dumps(dict(plan=dict(beats=[dict(
            phrases=[dict(say="test",sub="caption")])]))))
        url = f"/outputs/{c['id']}/{t['id']}"
        data = self.client.get(url).json()
        self.assertEqual(data["script"][0]["text"],"test")
        self.assertEqual(self.client.get(url+"/"+data["images"][0]).content,b"image")
        self.assertEqual(self.client.get(url+"/"+data["audio"][0]).content,b"sound")
        self.assertEqual(self.client.get(url+"/private.txt").status_code,404)
        t["story"] = "changed"
        self.assertFalse(self.client.get(url).json()["script"])

    def test_story_guide_isolation_and_spoken_checks(self):
        import chat_clip
        example = db.ROOT / "example.md"
        example.write_text("ตัวอย่างเฉพาะช่อง", encoding="utf8")
        with patch.object(api.chat_agent, "LOCAL_EXAMPLE", example):
            self.assertIn("ตัวอย่างเฉพาะช่อง", api.chat_agent.story_guide("เรื่องบนเตียง"))
            self.assertNotIn("ตัวอย่างเฉพาะช่อง", api.chat_agent.story_guide("แมว"))
        lines = ["แฟนตอบว่า", "ทำไม? เมื่อไร? เคยถามเขาไหม", "เคยถามเขาไหม?", "ติดตาม"]
        self.assertEqual(len(chat_clip.narration_issues(lines, 550)), 3)
        self.assertFalse(chat_clip.narration_issues(
            ["แฟนตอบว่าอยากกินพร้อมกัน", "คุณเลยตักข้าวอีกจาน", "วันนี้คุณกินข้าวกับใคร?", "ติดตาม"], 550))

    def test_visual_cut_follows_mentioned_object_and_not_every_prop(self):
        from types import SimpleNamespace
        from chat_clip import plan_schema
        from visual_story import insert_for, prepare_visuals, visual_issues
        beat = plan_schema.Beat(set="room", chars=[dict(who="man", x=.32)],
            props=[dict(id="phone", x=.5, y=.65, size=.2)],
            phrases=[dict(say=s, sub=s) for s in ("คุณหยิบมือถือ", "ผ่านไปครึ่งชั่วโมง", "คุณวางมือถือ", "แฟนถาม")])
        shot = SimpleNamespace(beat=beat, length=12, phrase_t=[0,3,6,9])
        self.assertEqual(insert_for(shot, 2)[0], "phone")
        self.assertEqual(insert_for(shot, 5)[0], "@clock")
        self.assertIsNone(insert_for(shot, 7))
        self.assertIsNone(insert_for(shot, 10))
        plan = SimpleNamespace(beats=[beat])
        self.assertTrue(visual_issues(plan, "Story"))
        self.assertFalse(visual_issues(plan, "TypePop"))
        prepare_visuals(plan, "Doc")
        self.assertFalse(beat.chars)
        self.assertIsNone(insert_for(shot, 2))

    def test_storyboard_targets_and_static_speaker_repair(self):
        from types import SimpleNamespace
        from chat_clip import plan_schema
        from visual_story import prepare_visuals, storyboard_targets, visual_issues
        self.assertEqual(storyboard_targets(50, "brisk"), (15, 4, 6, 4))
        self.assertLess(storyboard_targets(50, "calm")[0], storyboard_targets(50, "rapid")[0])
        beat = plan_schema.Beat(set="room", chars=[dict(who="man", x=.3), dict(who="partner", x=.7)],
            phrases=[dict(say="จริงเหรอ?",sub="จริงเหรอ?")], cues=[dict(t="close", at=0, who="partner")])
        plan = SimpleNamespace(beats=[beat.model_copy(deep=True) for _ in range(8)])
        warnings = visual_issues(plan, "Story")
        self.assertTrue(any("ผังภาพซ้ำ" in issue for issue in warnings))
        self.assertTrue(any("ภาพแทรก" in issue for issue in warnings))
        self.assertTrue(any("ตัวละครนิ่ง" in issue for issue in warnings))
        prepare_visuals(plan, "Story")
        prepare_visuals(plan, "Story")
        self.assertEqual([(q.who,q.pose) for q in plan.beats[0].cues if q.t == "pose"], [("partner","think")])
        self.assertFalse(any("ตัวละครนิ่ง" in issue for issue in visual_issues(plan,"Story")))
        self.assertEqual(plan.beats[0].phrases, beat.phrases)

    def test_animated_presets_are_local_gifs(self):
        for path in (Path(__file__).parent / "previews").glob("*.gif"):
            res = self.client.get("/previews/" + path.name)
            self.assertEqual(res.status_code, 200)
            with Image.open(io.BytesIO(res.content)) as gif:
                self.assertEqual(gif.size, (216,384))
                self.assertEqual(gif.info["loop"], 0)
                self.assertGreater(gif.n_frames, 1)
        self.assertEqual(self.client.get("/previews/private.gif").status_code, 404)

    def test_gallery_only_offers_recorded_presets(self):
        from motion_style import catalogue
        import runpy
        bundled = runpy.run_path(str(api.HERE / "build.py"))["FILES"]
        samples = [r["sampleGif"] for r in catalogue().values() if r.get("sampleGif")]
        self.assertCountEqual(samples, [65,66,71,72,75,*range(76,97)])
        for number in samples:
            path = f"previews/{number}.gif"
            self.assertIn(path, bundled)
            with Image.open(io.BytesIO(self.client.get("/"+path).content)) as gif:
                self.assertEqual(gif.size, (216,384))
                self.assertGreater(gif.n_frames, 12)
                gif.seek(gif.n_frames-1)
                gif.load()

    def test_opus_motion_loop_pack(self):
        import runpy
        from motion_style import catalogue
        from opus_stages import OpusStage, SCENES
        from visual_story import visual_mode, TEXT_MODES
        files = runpy.run_path(str(api.HERE / "build.py"))["FILES"]
        modes = [visual_mode(text) for text in catalogue() if text.startswith("[Opus")]
        self.assertEqual(len(modes), 21)
        self.assertIn("OpusMascotThinking", modes)
        self.assertIn("OpusPersonThinking", modes)
        self.assertNotIn("OpusPersonThinking", TEXT_MODES)
        modes.remove("OpusPersonThinking")
        self.assertCountEqual(modes, SCENES)
        self.assertTrue(set(modes) <= TEXT_MODES)
        self.assertIn("opus/LICENSE", files)
        self.assertIn("opus/THIRD_PARTY_NOTICES.md", files)
        self.assertIn("opus/SOURCES.md", files)
        self.assertIn("opus_stages.py", files)
        self.assertEqual(visual_mode("[OpusUnknown]"), "Story")
        for mode in modes:
            with self.subTest(mode=mode):
                self.assertIn("opus/" + SCENES[mode][0] + ".webp", files)
                scene = OpusStage(mode)
                self.assertGreater(scene.clip.n_frames, 12)
                first = scene.at(0)
                self.assertEqual(first.size, (1080, 1920))
                self.assertNotEqual(first, scene.at(2.5))
                scene.at(5.999)
                self.assertEqual(first, scene.at(6.0))
                scene.clip.close()

    def test_offline_gallery_matches_current_build(self):
        import runpy
        from zipfile import ZipFile
        from motion_style import catalogue
        builder = runpy.run_path(str(api.HERE / "build.py"))
        html = builder["offline_demo"]()
        count = sum(bool(row.get("sampleGif")) for row in catalogue().values())
        self.assertEqual(html.count("data:image/gif;base64,"), count)
        self.assertNotIn("ชุดเดิม 20 แบบ", html)
        demo = api.HERE / "build" / "VDO ENG Post Demo.html"
        if demo.is_file():
            self.assertTrue(demo.read_text(encoding="utf8") == html, "Rebuild the stale demo with build.py")
        version = (api.HERE / "VERSION").read_text(encoding="utf-8-sig").strip()
        package = demo.parent / f"vdo-eng-post-{version}.zip"
        if package.is_file():
            with ZipFile(package) as archive:
                packed = archive.read("vdo-eng-post/" + demo.name).decode("utf8")
                self.assertTrue(packed.replace("\r\n", "\n") == html, "Rebuild the stale ZIP with build.py")

    def test_motion_sample_requires_same_render(self):
        import studio_steps
        cfg = config(CFG)
        channel = dict(id=db.uid(), config=cfg, tasks=db.new_tasks(cfg, TOPICS, db.time.time()+db.LEAD))
        task = channel["tasks"][0]
        folder = db.ROOT / channel["id"]
        render = studio_steps.run_folder(folder, cfg, task) / "clip.mp4"
        render.parent.mkdir(parents=True)
        render.write_bytes(b"sample")
        task["file"] = str(render)
        self.assertTrue(db.public(channel)["tasks"][0]["hasMotionSample"])
        task["settings"] = {"template": "other"}
        self.assertFalse(db.has_motion_sample(channel, task))
        task["settings"] = {}
        task["file"] = str(folder / "library" / "copy.mp4")
        self.assertFalse(db.has_motion_sample(channel, task))

    def test_motion_references_follow_gallery(self):
        from motion_style import catalogue, reference_images
        import hashlib
        gallery = catalogue()
        self.assertEqual(len(gallery), 63)
        images = set()
        for template, row in gallery.items():
            path, = reference_images(template, db.ROOT)
            with Image.open(path) as image:
                self.assertIn(image.format, ("PNG", "JPEG"))
                images.add(hashlib.sha256(image.tobytes()).digest())
                if row.get("panel") == 4:
                    self.assertTrue(row["name"].startswith("05"))
                    self.assertLess(image.width, image.height)
                    with Image.open(api.HERE / "previews/picks1.png") as board:
                        expected = board.crop((round(4*board.width/5), 0, board.width, round(board.height/2)))
                        self.assertEqual(image.tobytes(), expected.tobytes())
        self.assertEqual(len(images), len(gallery))
        self.assertEqual(reference_images("../../secret.png", db.ROOT), [])

    def test_narration_before_voice(self):
        import chat_clip
        from cut_renderer import playback_speed

        def sample(sentence, ending, caption):
            lines = [sentence] * 6 + [ending]
            return dict(caption=caption, plan=dict(
                title="เรื่องเดียว", cta="เคยถามแฟนตรง ๆ ไหมว่าเขาชอบอะไร?",
                cast=[dict(id="me", look="adult in casual clothes", name="เรา", gender="m", age=32)],
                sets=[dict(id="room", look="a bright living room")],
                beats=[dict(set="room", phrases=[dict(say=t, sub=t)]) for t in lines]))

        long = sample("ยาว" * 40, "เล่าต่อ", "old")
        short = sample("ประโยคสั้น", "แล้วคุณล่ะ เคยถามแฟนตรง ๆ ไหม ว่าเขาชอบอะไร?", "new")
        with patch.object(chat_clip.chat_agent, "ask_json", new_callable=AsyncMock) as ask:
            ask.side_effect = [long, short]
            refs = [db.ROOT / "style-reference.png"]
            saved = asyncio.run(chat_clip.narration_plan("request", "brief", 50, lambda: None, refs=refs))
            self.assertEqual(ask.await_count, 2)
            self.assertTrue(all(call.kwargs["images"] == refs for call in ask.await_args_list))
            self.assertIn(api.chat_agent.STORY_GUIDE, ask.await_args.args[0])
            self.assertIn("550", ask.await_args.args[0])
            self.assertEqual(saved["caption"], "new")
            self.assertEqual(len(saved["plan"]["beats"]), 6)
            self.assertEqual(saved["plan"]["cta"], short["plan"]["cta"])
            ask.reset_mock()
            ask.side_effect = [sample("คำสั้น", "เขาจึงได้คำตอบที่ต้องการ", "ok")]
            saved = asyncio.run(chat_clip.narration_plan("request", "brief", 50, lambda: None))
            self.assertEqual(len(saved["plan"]["beats"]), 7)
            ask.assert_awaited_once()
            ask.reset_mock()
            ask.side_effect = [sample("คำสั้น", "แฟนตอบว่า", "bad"), sample("คำสั้น", "แฟนตอบว่าอยากให้รอ", "fixed")]
            saved = asyncio.run(chat_clip.narration_plan("request", "brief", 50, lambda: None))
            self.assertEqual(saved["caption"], "fixed")
            self.assertIn("ช่วงที่ 7", ask.await_args.args[0])
        self.assertEqual(playback_speed(64.43, 50), 1.08)
        self.assertEqual(playback_speed(49, 50), 1.0)
        self.assertEqual(playback_speed(52, 50), 1.04)

    def test_busy_chat_uses_temporary_context(self):
        class Process:
            def __init__(self, code):
                self.returncode = code
            async def communicate(self, payload):
                return b"", b"already has an active writer" if self.returncode else b""
        async def spawn(*cmd, **kwargs):
            if "resume" in cmd:
                return Process(1)
            self.assertEqual(cmd[6:8], ("fork", "--ephemeral"))
            self.assertEqual(cmd[-2], "test-thread")
            Path(cmd[cmd.index("-o")+1]).write_text("ok")
            return Process(0)
        with patch.object(api.chat_agent,"session",return_value=("codex","test-thread")), patch.object(
                asyncio,"create_subprocess_exec",side_effect=spawn):
            self.assertEqual(asyncio.run(api.chat_agent.ask("title","brief")), "ok")

    def test_verify_facebook_retries_read_only_timeout(self):
        import start
        cfg = dict(facebook_account="existing", facebook_page="123", facebook_person="Person")
        result = dict(person="Person", owner="888", pages=[dict(id="123", name="Page")])
        with patch.object(start, "account_settings", return_value=(db.ROOT, dict(shared=True))), patch.object(
                start.accounts, "connect", side_effect=[start.BrowserTimeout("timeout"), result]) as connect, patch.object(
                start.asyncio, "sleep", new_callable=AsyncMock):
            self.assertEqual(asyncio.run(start.verify_page(cfg, dict(id="test"))), result["pages"])
            self.assertEqual(connect.call_count, 2)
            self.assertEqual(connect.call_args.args[2]["verify_target"], "123")
            self.assertEqual(cfg["facebook_owner"], "888")

    def test_scheduled_chat_reply(self):
        with patch.object(api.chat_agent, "INBOX", db.ROOT):
            with self.assertRaises(api.chat_agent.WaitingForChat):
                api.chat_agent.pending_reply("test", True)
            request = next(db.ROOT.glob("*/request.txt"))
            request.with_name("reply.txt").write_text("result", encoding="utf8")
            self.assertEqual(api.chat_agent.pending_reply("test"), "result")

    def test_chrome_channel_plans_and_posts_without_social_key(self):
        native = dict(CFG, method="chrome", profile="", platforms=["facebook"],
                      facebook_person="Owner", facebook_page="1234")
        draft = self.client.post("/action/draft", json={"config": native, "step": 1, "kie": "private"})
        with patch.object(api, "facebook_pages", return_value=[{"id": "1234", "name": "Page"}]), patch.object(
                api, "balance", return_value=1000), patch.object(api, "topics", return_value=TOPICS):
            res = self.client.post("/action/plan", json={"id": draft.json()["id"], "config": native})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertFalse(res.json()["hasSocial"])
        c = db.channels[res.json()["id"]]
        self.assertEqual(c["config"]["accounts"], {"facebook": "Page"})
        c["active"] = True
        task = c["tasks"][0]
        with patch.object(api, "facebook_publish", return_value={
                "results": {"facebook": {"success": True, "url": "https://example.com/reel"}}}) as publish:
            with patch.object(db, "launch") as launch:
                asyncio.run(db.perform(c, "publish", task))
                launch.assert_called_once_with(c, "refill")
        publish.assert_awaited_once_with(db.ROOT / c["id"], c["config"], task)
        self.assertEqual(task["state"], "posted")


if __name__ == "__main__":
    unittest.main()
