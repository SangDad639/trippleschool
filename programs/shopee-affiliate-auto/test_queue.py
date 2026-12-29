"""Intent, drafts, the post queue and phone waits. A fake connector and a fake scan; nothing leaves this process."""
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
import unittest
import uuid

import capabilities
import legs
from errors import ServiceError
from features import media, queue
from test_engine import NOW, QueueCase
from test_media import mp4
from test_safety import Recording

SERIAL = "R58N123ABC"


class Phones:
    """What PhoneService.live looks like after a scan."""
    def __init__(self):
        self.live = None

    def scan(self, *devices):
        self.live = dict(ok=True, devices=[dict(serial=s, state=state) for s, state in devices])


class Case(QueueCase):
    def setUp(self):
        super().setUp()
        self.engine.provider = self.provider = Recording()
        with self.engine.lock:
            s = self.engine.get("state")
            next(a for a in s["accounts"] if a["id"] == "ph1")["serial"] = SERIAL
            self.engine.commit(s)
        self.phones = self.engine.phones = Phones()
        self.server = SimpleNamespace(engine=self.engine, phones=self.phones)

    def find(self, task_id):
        return next(t for t in self.engine.snapshot()["tasks"] if t["id"] == task_id)

    def clip(self, seconds=12):
        clip_id = uuid.uuid4().hex
        folder = Path(self.root) / "tasks" / clip_id
        folder.mkdir(parents=True)
        (folder / "clip.mp4").write_bytes(mp4(seconds))
        media.adopt(self.root, clip_id, folder / "clip.mp4", "upload")
        return clip_id

    def product_task(self):
        """A Flow task that already found a product and its link."""
        self.engine.action({"action": "test", "id": self.row_id})
        self.provider.results["search"] = dict(product=dict(name="แก้วน้ำ", shopId="123", itemId="456", url="u"),
                                               affiliate="https://s.shopee.co.th/abc")
        self.drain()
        del self.provider.results["search"]
        return self.task()["id"]

    def add(self, intent="hold", dests=("fb", "yt", "ph"), **extra):
        source = extra.pop("product_from", None) or self.product_task()
        payload = dict(requestId=str(uuid.uuid4()), clip=extra.pop("clip", None) or self.clip(), intent=intent,
                       product=dict(source="x", **{"from": "task", "id": source}),
                       captions=dict(fb="ดูเลย", yt="ดูเลย", ph="ดูเลย"),
                       dest=dict(fb=dict(on="fb" in dests, account="fb1", page="123"),
                                 yt=dict(on="yt" in dests, account="yt1"), ph=dict(on="ph" in dests, account="ph1")))
        payload.update(extra)
        self.provider.calls.clear()
        return queue.add(self.server, payload)

    def act(self, name, **payload):
        return queue.ACTIONS[name](self.server, payload)


class IntentTests(Case):
    def test_a_kept_clip_is_never_sent_and_never_expires(self):
        task_id = self.add()["taskId"]
        self.drain()
        self.now += timedelta(hours=5)
        self.drain()
        task = self.find(task_id)
        self.assertEqual(self.provider.calls, [])
        self.assertEqual((task["stage"], task["intent"]), ("publish", "hold"))
        self.assertEqual({l["state"] for l in task["legs"].values()}, {"wait"})

    def test_choosing_to_post_sends_each_channel_once(self):
        task_id = self.add()["taskId"]
        self.now += timedelta(hours=5)       # kept for hours: the 2-hour clock starts when the person chooses
        self.act("queueIntent", taskId=task_id, intent="publish")
        self.drain()
        self.assertEqual(sorted(self.provider.steps()), ["fb", "ph", "yt"])
        self.assertEqual(self.find(task_id)["stage"], "done")
        self.act("queueIntent", taskId=task_id, intent="publish")
        self.drain()
        self.assertEqual(len(self.provider.steps()), 3, "a channel that succeeded is never sent again")

    def test_the_same_request_makes_one_task(self):
        request = str(uuid.uuid4())
        first = self.add(requestId=request)
        second = self.add(requestId=request)
        self.assertEqual(first["taskId"], second["taskId"])
        self.assertTrue(second["reused"])

    def test_the_intent_is_written_down_before_sending(self):
        task_id = self.add(intent="publish", dests=("ph",))
        self.provider.gate.clear()
        self.engine.tick()
        leg = self.find(task_id["taskId"])["legs"]["ph"]
        self.assertTrue(leg["running"])
        self.assertEqual((leg["sent"]["kind"], leg["sent"]["intent"]), ("publish", "publish"))
        self.provider.gate.set()
        self.drain()
        self.assertNotIn("sent", self.find(task_id["taskId"])["legs"]["ph"], "resolved once the proof came back")


class AiLabelTests(Case):
    def listed(self, clip):
        clips = queue.public(self.server, self.engine.snapshot())["postQueue"]["clips"]
        return next(c for c in clips if c["id"] == clip)

    def test_uploads_are_opt_in_and_invalid_flags_are_refused(self):
        product = self.product_task()
        clip = self.clip()
        self.assertIs(self.listed(clip)["aiLabel"], False)
        with self.assertRaisesRegex(ValueError, "AI"):
            self.add(clip=clip, product_from=product, aiLabel="false")
        ordinary = self.add(clip=clip, product_from=product)
        self.assertIs(self.find(ordinary["taskId"])["aiLabel"], False)
        selected = self.add(product_from=product, aiLabel=True)
        self.assertIs(self.find(selected["taskId"])["aiLabel"], True)

    def test_render_media_without_a_live_task_still_requires_the_label(self):
        clip = self.clip()
        media.adopt(self.root, clip, media.folder(self.root, clip) / media.CLIP)
        self.assertIs(self.listed(clip)["aiLabel"], True)
        task = self.find(self.add(clip=clip, aiLabel=False)["taskId"])
        self.assertEqual(task["video"]["source"], "queue")
        self.assertIs(task["aiLabel"], True)

    def test_older_manual_copies_are_traced_back_to_the_rendered_source(self):
        clip = self.clip()
        media.adopt(self.root, clip, media.folder(self.root, clip) / media.CLIP)
        first = dict(id=uuid.uuid4().hex, kind="manual", video=dict(source="queue"), clip=clip)
        second = dict(id=uuid.uuid4().hex, kind="manual", video=dict(source="queue"), clip=first["id"])
        self.assertIs(queue.requires_ai_label(self.root, {"tasks": [first]}, second), True)
        first["clip"] = second["id"]
        self.assertIs(queue.requires_ai_label(self.root, {"tasks": [first, second]}, second), False)

    def test_manual_declaration_survives_reusing_an_uploaded_clip(self):
        clip = self.clip()
        first = self.add(clip=clip, aiLabel=True)["taskId"]
        self.assertEqual(clip, first)
        self.assertIs(self.listed(clip)["aiLabel"], True)
        second = self.add(clip=clip, aiLabel=False)["taskId"]
        self.assertIs(self.find(second)["aiLabel"], True)

    def test_meta_task_is_checked_even_when_media_info_is_found_first(self):
        clip = self.product_task()
        base = media.folder(self.root, clip)
        base.mkdir(parents=True, exist_ok=True)
        (base / media.CLIP).write_bytes(mp4())
        media.adopt(self.root, clip, base / media.CLIP, "upload")
        with self.engine.lock:
            state = self.engine.get("state")
            next(t for t in state["tasks"] if t["id"] == clip)["video"] = dict(file=media.CLIP, source="meta")
            self.engine.commit(state)
        self.assertIs(self.listed(clip)["aiLabel"], True)
        self.assertIs(self.find(self.add(clip=clip, product_from=clip)["taskId"])["aiLabel"], True)

    def test_legacy_flow_and_requeue_keep_the_label_even_when_disabled_by_client(self):
        clip = self.product_task()
        base = media.folder(self.root, clip)
        base.mkdir(parents=True, exist_ok=True)
        (base / media.CLIP).write_bytes(mp4())
        with self.engine.lock:
            state = self.engine.get("state")
            next(t for t in state["tasks"] if t["id"] == clip)["video"] = media.CLIP
            self.engine.commit(state)
        self.assertIs(self.listed(clip)["aiLabel"], True)
        first = self.add(clip=clip, product_from=clip, aiLabel=False)["taskId"]
        self.assertIs(self.find(first)["aiLabel"], True)
        second = self.add(clip=first, product_from=clip, aiLabel=False)["taskId"]
        self.assertIs(self.find(second)["aiLabel"], True)
        self.assertEqual(self.provider.calls, [])


class DraftTests(Case):
    def test_a_draft_is_kept_apart_from_a_post(self):
        self.provider.results["ph"] = {"state": "draft", "receipt": "draft-1"}
        task_id = self.add(intent="draft", dests=("ph",))["taskId"]
        self.drain()
        task = self.find(task_id)
        self.assertEqual((task["stage"], task["legs"]["ph"]["state"]), ("drafted", "draft"))
        self.assertNotIn("receipt", task["legs"]["ph"], "a receipt means public; a draft is not")
        self.assertEqual(task["legs"]["ph"]["draftReceipt"], "draft-1")
        told = [t for step, t in self.provider.told if step == "ph"][0]
        self.assertEqual(told["sent"]["kind"], "draft")
        self.now += timedelta(hours=6)
        self.drain()
        self.assertEqual(self.find(task_id)["stage"], "drafted", "drafts never expire")

    def test_a_draft_can_be_posted_later_without_a_new_draft(self):
        self.provider.results["ph"] = {"state": "draft", "receipt": "draft-1"}
        task_id = self.add(intent="draft", dests=("ph",))["taskId"]
        self.drain()
        self.provider.results["ph"] = {"state": "done", "receipt": "post-1"}
        self.provider.told.clear()
        self.act("queueIntent", taskId=task_id, intent="publish")
        self.drain()
        task = self.find(task_id)
        self.assertEqual((task["stage"], task["legs"]["ph"]["receipt"]), ("done", "post-1"))
        told = self.provider.told[0][1]
        self.assertEqual((told["sent"]["kind"], told["draftReceipt"]), ("publish", "draft-1"))

    def test_draft_is_only_for_the_phone(self):
        with self.assertRaises(ValueError):
            self.add(intent="draft", dests=("fb", "ph"))

    def test_a_cut_off_draft_is_looked_for_not_made_again(self):
        task_id = self.add(intent="draft", dests=("ph",))["taskId"]
        self.provider.gate.clear()
        self.engine.tick()
        self.engine.pool.shutdown(wait=False, cancel_futures=True)
        with self.engine.lock:          # the program stops while the phone is pressing
            saved = self.engine.get("state")
        self.provider.gate.set()
        self.engine.close()
        self.engine = self.open_engine()
        with self.engine.lock:
            self.engine.put("state", saved)
            self.engine._recover()
        self.engine.phones = self.phones
        self.engine.provider = self.provider
        self.server.engine = self.engine
        leg = self.find(task_id)["legs"]["ph"]
        self.assertTrue(leg["submitted"])
        self.assertEqual(leg["sent"]["kind"], "draft", "the record says what may have been sent")
        self.provider.told.clear()
        self.provider.results["ph"] = {"state": "draft", "receipt": "found-it"}
        self.drain()
        told = self.provider.told[0][1]
        self.assertTrue(told["submitted"])


class MigrationTests(Case):
    def old_tasks(self):
        """Tasks as an earlier build saved them: no intent at all."""
        self.run_row()
        self.drain()
        self.engine.action({"action": "pause", "id": self.row_id})
        self.engine.action({"action": "test", "id": self.row_id})
        self.drain()
        with self.engine.lock:
            s = self.engine.get("state")
            for task in s["tasks"]:
                task.pop("intent")
            s["tasks"].append(dict(s["tasks"][0], id="d" * 32, key="old-done", stage="done",
                                   legs={"fb": dict(state="done", receipt="old-proof", attempts=0, retryAt=0,
                                                    note="", deadline=0)}))
            s["rows"][0]["events"].append(dict(at=NOW.isoformat(), text="old event"))
            self.engine.commit(s)

    def reopen(self):
        self.engine.close()
        self.engine = self.open_engine()
        self.engine.provider = self.provider

    def test_old_work_is_held_for_review_and_never_becomes_a_post(self):
        self.old_tasks()
        self.reopen()
        self.reopen()                    # running it again changes nothing more
        tasks = self.engine.snapshot()["tasks"]
        scheduled = tasks[0]
        look = next(t for t in tasks if t["test"])
        done = next(t for t in tasks if t["id"] == "d" * 32)
        self.assertEqual((scheduled["intent"], scheduled["parked"]), ("hold", legs.UNCLEAR))
        self.assertEqual((look["intent"], look["stage"]), ("preview", "review"))
        self.assertEqual((done["intent"], done["stage"], done["legs"]["fb"]["receipt"]), ("hold", "done", "old-proof"))
        self.assertIn("old event", [e["text"] for e in self.engine.snapshot()["rows"][0]["events"]])
        self.provider.calls.clear()
        self.run_row()
        self.now = NOW + timedelta(hours=1)
        self.drain()
        self.assertNotIn("fb", self.provider.steps())
        self.assertEqual(self.engine.snapshot()["tasks"][0]["stage"], "publish")


class PhoneWaitTests(Case):
    def test_an_unplugged_phone_holds_only_its_own_channel(self):
        self.phones.scan()
        task_id = self.add(intent="publish")["taskId"]
        self.drain()
        task = self.find(task_id)
        self.assertEqual(sorted(self.provider.steps()), ["fb", "yt"])
        self.assertIn("รอมือถือ", task["legs"]["ph"]["phoneWait"])
        self.phones.scan((SERIAL, "ready"))
        self.drain()
        self.assertEqual(self.find(task_id)["stage"], "done")
        self.assertEqual(self.provider.steps().count("ph"), 1)

    def test_a_kept_clip_is_not_sent_because_the_cable_came_back(self):
        self.phones.scan()
        task_id = self.add(intent="hold")["taskId"]
        self.drain()
        self.phones.scan((SERIAL, "ready"))
        self.drain()
        self.assertEqual(self.provider.calls, [])
        self.assertEqual(self.find(task_id)["legs"]["ph"]["state"], "wait")

    def test_a_phone_hold_clears_itself_only_after_the_phone_came_back(self):
        self.phones.scan((SERIAL, "ready"))
        self.provider.errors["ph"] = ServiceError("phone", "หน้าจอล็อก", nothing_sent=True)
        task_id = self.add(intent="publish", dests=("ph",))["taskId"]
        self.drain()
        self.drain()
        self.assertEqual(self.provider.steps(), ["ph"], "still ready on the cable: a person must look")
        del self.provider.errors["ph"]
        self.phones.scan((SERIAL, "locked"))
        self.drain()
        self.phones.scan((SERIAL, "ready"))
        self.drain()
        self.assertEqual(self.provider.steps(), ["ph", "ph"])
        self.assertEqual(self.find(task_id)["stage"], "done")

    def test_another_phone_is_never_used(self):
        self.phones.scan((SERIAL, "ready"))
        self.provider.errors["ph"] = ServiceError("technical", "busy", nothing_sent=True)
        task_id = self.add(intent="publish", dests=("ph",))["taskId"]
        self.drain()
        with self.engine.lock:          # the name now points at a different handset
            s = self.engine.get("state")
            next(a for a in s["accounts"] if a["id"] == "ph1")["serial"] = "OTHER999"
            self.engine.commit(s)
        self.phones.scan(("OTHER999", "ready"))
        del self.provider.errors["ph"]
        self.now += timedelta(minutes=5)
        self.drain()
        leg = self.find(task_id)["legs"]["ph"]
        self.assertEqual((leg["state"], leg["holdKind"]), ("hold", "target"))
        self.assertEqual(self.provider.steps(), ["ph"])

    def test_a_phone_never_chosen_keeps_the_clip_and_posts_the_rest(self):
        row_id = self.add_row(dest=dict(fb=dict(on=True, account="fb1", page="123", link="comment"),
                                        yt=dict(on=False, account="", link="comment"), ph=dict(on=True, account="")))
        self.engine.action({"action": "run", "id": row_id})
        self.now = NOW + timedelta(hours=1)
        self.drain()
        task = self.task(row_id)
        self.assertEqual(task["legs"]["fb"]["state"], "done")
        self.assertEqual((task["legs"]["ph"]["state"], task["legs"]["ph"]["holdKind"]), ("hold", "noPhone"))
        self.assertNotIn("ph", self.provider.steps())
        with self.assertRaises(ValueError):
            self.engine.action({"action": "retryLeg", "taskId": task["id"], "dest": "ph"})


class GenerationTests(Case):
    def test_a_clip_request_cut_off_is_looked_for_first(self):
        self.run_row()
        self.provider.results["render"] = {}
        self.provider.gate.set()
        self.drain(2)                    # search, creative
        self.provider.gate.clear()
        self.engine.tick()
        task = self.task()
        self.assertTrue(task["generation"])
        with self.engine.lock:
            saved = self.engine.get("state")
        self.provider.gate.set()
        self.drain()
        self.engine.close()
        self.engine = self.open_engine()
        with self.engine.lock:
            self.engine.put("state", saved)
            self.engine._recover()
        self.assertTrue(self.task()["renderSubmitted"])


class QueueEditTests(Case):
    def test_pause_resume_and_cancel_one_task(self):
        task_id = self.add(intent="publish", dests=("fb",))["taskId"]
        self.act("queuePause", taskId=task_id)
        self.drain()
        self.assertEqual(self.provider.calls, [])
        self.act("queueResume", taskId=task_id)
        self.drain()
        self.assertEqual(self.find(task_id)["stage"], "done")
        other = self.add(intent="hold", dests=("fb",))["taskId"]
        self.act("queueCancel", taskId=other)
        self.assertEqual(self.find(other)["stage"], "cancelled")
        with self.assertRaises(ValueError):
            self.act("queueIntent", taskId=other, intent="publish")

    def test_captions_change_only_where_nothing_was_sent(self):
        task_id = self.add(intent="hold")["taskId"]
        self.act("queueEdit", taskId=task_id, captions=dict(fb="ใหม่"))
        self.assertEqual(self.find(task_id)["creative"]["captions"]["fb"], "ใหม่")
        with self.assertRaises(ValueError):
            self.act("queueEdit", taskId=task_id, captions=dict(ph="บรรทัด\nสอง"))

    def test_a_later_time_waits_for_it(self):
        task_id = self.add(intent="publish", dests=("fb",), at=(NOW + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M"))
        self.drain()
        self.assertEqual(self.provider.calls, [])
        self.now = NOW + timedelta(hours=3, minutes=1)
        self.drain()
        self.assertEqual(self.find(task_id["taskId"])["stage"], "done")

    def test_the_task_owns_its_clip_and_the_product_comes_from_this_side(self):
        task = self.find(self.add()["taskId"])
        self.assertTrue((Path(self.root) / "tasks" / task["id"] / "clip.mp4").is_file())
        self.assertEqual((task["video"]["file"], task["product"]["name"]), ("clip.mp4", "แก้วน้ำ"))
        self.assertEqual((task["video"]["jobId"], task["video"]["status"]), (task["id"], "ready"))
        self.assertEqual(len(task["video"]["hash"]), 64)
        with self.assertRaises(ValueError):
            self.add(clip="0" * 32)


class StyleEditTests(Case):
    def test_a_new_style_keeps_the_product_and_makes_the_script_again(self):
        self.provider.results["search"] = dict(product=dict(name="โคม"), affiliate="https://s.shopee.co.th/x")
        self.run_row()
        self.drain()
        self.engine.action({"action": "pause", "id": self.row_id})
        old = self.task()
        self.engine.action({"action": "row", "id": self.row_id, "value": dict(styles=["other"])})
        task = self.task()
        self.assertEqual((task["id"], task["stage"]), (old["id"], "creative"))
        self.assertEqual(task["product"]["name"], "โคม")
        self.assertEqual(task["history"][-1]["stage"], "publish")


class RefusalTests(Case):
    def test_this_build_refuses_to_post_from_the_queue_but_keeps_clips(self):
        caps = capabilities.production()
        dest = dict(fb=dict(on=True), yt=dict(on=False), ph=dict(on=True))
        self.assertTrue(queue.REFUSALS["queueAdd"](caps, dict(action="queueAdd", intent="publish", dest=dest), {}))
        self.assertTrue(queue.REFUSALS["queueAdd"](caps, dict(action="queueAdd", intent="draft", dest=dest), {}))
        self.assertEqual(queue.REFUSALS["queueAdd"](caps, dict(action="queueAdd", intent="hold", dest=dest), {}), "")
        self.assertEqual(capabilities.needs(dict(intent="hold", stage="publish", test=False, publish=False,
                                                 legs={"ph": dict(state="wait")})), [])


class LeadRequestTests(Case):
    def at_post_time(self):
        self.run_row()
        self.drain()
        self.now = NOW + timedelta(hours=1)

    def test_a_person_can_say_an_unclear_post_never_happened(self):
        self.provider.errors["fb"] = ServiceError("login", "signed out after pressing publish")
        self.at_post_time()
        self.drain()
        task = self.task()
        folder = Path(self.root) / "tasks" / task["id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "fb-post-intent.json").write_text("{}", encoding="utf8")
        self.assertTrue(task["legs"]["fb"]["submitted"])
        del self.provider.errors["fb"]
        self.provider.told.clear()
        self.engine.action({"action": "legNoPost", "taskId": task["id"], "dest": "fb"})
        self.assertFalse((folder / "fb-post-intent.json").exists())
        self.assertEqual(len(list(folder.glob("fb-post-intent.set-aside-*.json"))), 1, "set aside, never deleted")
        self.drain()
        told = [t for step, t in self.provider.told if step == "fb"][0]
        self.assertFalse(told.get("submitted") or told.get("checkOnly"))
        self.assertEqual(self.task()["legs"]["fb"]["state"], "done")
        with self.assertRaises(ValueError):          # a destination with proof is never reopened
            self.engine.action({"action": "legNoPost", "taskId": task["id"], "dest": "fb"})

    def test_a_hold_falls_on_the_account_the_error_names(self):
        error = ServiceError("target", "page gone", nothing_sent=True)
        error.account = "page-123"
        self.provider.errors["fb"] = error
        self.at_post_time()
        self.drain()
        state = self.engine.snapshot()
        self.assertEqual(state["holds"], {"page-123": "target"})
        self.assertEqual(self.task()["legs"]["fb"]["state"], "hold")
        self.assertEqual(self.legs()["yt"], "done")
        del self.provider.errors["fb"]
        self.engine.clear_hold("page-123")
        self.drain()
        self.assertEqual(self.legs()["fb"], "done")

    def test_the_post_note_and_the_link_result_are_kept_apart(self):
        self.provider.results["yt"] = {"state": "done", "receipt": "v1", "note": "ลงเป็น Shorts แล้ว",
                                       "link": {"state": "failed", "note": "คอมเมนต์ถูกปิด"}}
        self.at_post_time()
        self.drain()
        leg = self.task()["legs"]["yt"]
        self.assertEqual((leg["note"], leg["link"]["state"]), ("ลงเป็น Shorts แล้ว", "failed"))

    def test_a_youtube_channel_must_belong_to_the_account(self):
        with self.engine.lock:
            s = self.engine.get("state")
            next(a for a in s["accounts"] if a["id"] == "yt1")["channels"] = [dict(id="UC1", name="ช่อง")]
            self.engine.commit(s)
        row = self.engine.snapshot()["rows"][0]
        dest = row["dest"]
        dest["yt"]["channel"] = "UC1"
        self.engine.action({"action": "row", "id": self.row_id, "value": dict(dest=dest)})
        self.assertEqual(self.engine.snapshot()["rows"][0]["dest"]["yt"]["channel"], "UC1")
        dest["yt"]["channel"] = "UC-other"
        with self.assertRaises(ValueError):
            self.engine.action({"action": "row", "id": self.row_id, "value": dict(dest=dest)})


if __name__ == "__main__":
    unittest.main()
