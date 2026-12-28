"""The storyboard page's requests: what it is shown, what it may change, and what each button really does."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import fixtures_jobs as jobs
import harness  # noqa: F401  (paths)
import clips
import flow
import statusio
import timeline
from test_server import App


class Editor(App):
    mode = "clips"
    job_state = "done"

    def setUp(self):
        super().setUp()
        self.d = jobs.legacy_job(self.projects, self.mode, media=False, state=self.job_state)
        for c in statusio.read(self.d / "clips/clips.json")["clips"]:
            if self.job_state == "done":
                (self.d / f"clips/{c['id']}.mp4").write_bytes(b"film " + c["id"].encode())
        for folder, name in (("cast", "mina"), ("cast", "pete"), ("locations", "street")):
            path = self.d / "design" / folder / f"{name}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")
        statusio.write(self.d / "song/lines.json", [{"start": 0.4, "end": 2.2, "text": "คืนนี้"}])
        (self.d / "work").mkdir(exist_ok=True)
        statusio.write(self.d / "work/beatmap.json", {"tempo": 120, "beats": [0.0, 0.5], "downbeats": [0.0],
                                                      "sections": [[0, "intro", 4], [5.0, "chorus1", 2]]})
        self.path = f"/api/jobs/{self.d.name}"
        self.clicks = 0

    def look(self):
        code, doc = self.call("GET", self.path + "/timeline")
        self.assertEqual(code, 200, doc)
        return doc

    def edit(self, op, rev=None, request=None):
        self.clicks += 1
        rev = self.look()["rev"] if rev is None else rev
        return self.call("POST", self.path + "/timeline", {"rev": rev, "request": request or f"click{self.clicks}", "op": op})

    def ids(self):
        return [s["id"] for s in self.look()["shots"]]

    def commands(self):
        log = self.d / "commands.jsonl"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


class Looking(Editor):
    def test_the_board_has_everything_the_page_draws(self):
        before = jobs.tree(self.d)
        doc = self.look()
        first = doc["shots"][0]
        self.assertEqual((first["start"], first["end"], first["clip"], first["state"]), (0, 60, "c01", "done"))
        self.assertIn("/clips/c01.mp4", first["url"])
        self.assertEqual((first["camera"], first["action"]), ("CU, eye-level, 85mm, static", "Mina looks up"))
        self.assertEqual((first["chars"], first["location"]), (["mina"], "street"))
        self.assertTrue(first["sync"])
        self.assertEqual(doc["song"]["url"].split("?")[0], f"/projects/{self.d.name}/song/song.mp3")
        self.assertEqual(doc["lines"], [{"start": 0.4, "end": 2.2, "text": "คืนนี้"}])
        self.assertEqual([s["name"] for s in doc["sections"]], ["intro", "chorus1"])
        self.assertEqual(sorted(doc["known"]["chars"]), ["mina", "pete"])
        self.assertIn("/design/cast/mina.jpg", doc["known"]["chars"]["mina"])
        self.assertEqual((doc["budget"]["used"], doc["budget"]["cap"], doc["budget"]["held"]), (500, 5000, 0))
        self.assertEqual((doc["canUndo"], doc["canRedo"], doc["edited"]), (False, False, False))
        self.assertEqual(jobs.tree(self.d), before)
        self.assertFalse((self.d / "edit").exists())

    def test_files_named_on_the_board_can_be_fetched(self):
        shot = self.look()["shots"][1]
        self.assertEqual(self.call("GET", shot["url"]), (200, b"film c02"))

    def test_a_project_without_a_clip_plan_says_so(self):
        code, reply = self.call("GET", f"/api/jobs/{self.old.name}/timeline")
        self.assertEqual(code, 409)
        self.assertIn("ยังไม่มีเพลง", reply["error"])


class Changing(Editor):
    def test_reorder_lock_undo_redo_and_reopen(self):
        a, b, c, *_ = self.ids()
        code, doc = self.edit({"type": "move", "id": a, "to": 1})
        self.assertEqual(code, 200, doc)
        self.assertEqual([s["id"] for s in doc["shots"]][:3], [b, a, c])
        self.assertEqual((doc["canUndo"], doc["edited"]), (True, True))
        self.assertFalse(doc["shots"][0]["sync"])
        self.assertTrue(doc["shots"][0]["review"])
        code, doc = self.edit({"type": "lock", "ids": [c], "locked": True})
        self.assertTrue(doc["shots"][2]["locked"])
        code, reply = self.edit({"type": "move", "id": c, "to": 0})
        self.assertEqual(code, 409)
        self.assertIn("ล็อก", reply["error"])
        self.edit({"type": "undo"})
        code, doc = self.edit({"type": "undo"})
        self.assertEqual([s["id"] for s in doc["shots"]][:3], [a, b, c])
        code, doc = self.edit({"type": "redo"})
        self.assertEqual([s["id"] for s in self.look()["shots"]][:3], [b, a, c])

    def test_the_other_edits(self):
        a, b, *_ = self.ids()
        self.assertEqual(self.edit({"type": "roll", "id": b, "frame": 58})[1]["shots"][1]["start"], 58)
        doc = self.edit({"type": "split", "id": a, "frame": 30})[1]
        self.assertEqual(len(doc["shots"]), 6)
        self.assertEqual(len(self.edit({"type": "join", "id": doc["shots"][1]["id"]})[1]["shots"]), 5)
        doc = self.edit({"type": "describe", "id": a, "text": "(MS): Mina runs"})[1]
        self.assertEqual((doc["shots"][0]["camera"], doc["shots"][0]["action"]), ("MS", "Mina runs"))

    def test_an_old_page_gets_a_clear_answer_and_changes_nothing(self):
        a, b, *_ = self.ids()
        self.edit({"type": "lock", "ids": [a], "locked": True})
        code, reply = self.edit({"type": "lock", "ids": [b], "locked": True}, rev=0)
        self.assertEqual((code, reply["state"]), (409, "stale"))
        self.assertFalse(self.look()["shots"][1]["locked"])

    def test_the_same_click_twice_is_one_edit(self):
        a, *_ = self.ids()
        self.edit({"type": "move", "id": a, "to": 1}, rev=0, request="same")
        code, doc = self.edit({"type": "move", "id": a, "to": 1}, rev=0, request="same")
        self.assertEqual((code, doc["rev"]), (200, 1))

    def test_nonsense_is_refused(self):
        a, *_ = self.ids()
        for op in (None, [], {}, {"type": "drop"}, {"type": "move", "id": a}, {"type": "move", "id": 5, "to": 1},
                   {"type": "move", "id": a, "to": 1, "keep": "x"}, {"type": "lock", "ids": "all", "locked": True},
                   {"type": "split", "id": a, "frame": "30"}, {"type": "roll", "id": a, "frame": True},
                   {"type": "describe", "id": a, "text": 5}, {"type": "cast", "id": a, "chars": "mina"},
                   {"type": "patch", "unit": "../x"}, {"type": "__class__"}):
            with self.subTest(op=op):
                code, reply = self.edit(op, rev=0)
                self.assertIn(code, (400, 409))
                self.assertIn("error", reply)
        self.assertFalse((self.d / "edit/timeline.json").exists())


class BoardBeforeFilming(Editor):
    job_state = "todo"

    def setUp(self):
        super().setUp()
        statusio.update(self.d / "status.json", lambda st: st.update(state="running", creditsUsed=0))

    def test_cast_and_place_can_change_and_the_price_follows(self):
        a, *_ = self.ids()
        doc = self.edit({"type": "cast", "id": a, "chars": ["pete"]})[1]
        self.assertEqual(doc["shots"][0]["chars"], ["pete"])
        self.assertTrue(doc["shots"][0]["plan"])
        rows = statusio.read(self.d / "clips/clips.json")["clips"]
        self.assertEqual(rows[0]["chars"], ["pete"])
        self.assertEqual(doc["budget"]["todo"], sum(clips.cost_of(c, "480P") for c in rows))

    def test_an_unknown_actor_is_refused(self):
        a, *_ = self.ids()
        self.assertEqual(self.edit({"type": "cast", "id": a, "chars": ["nobody"]})[0], 409)


class Assembling(Editor):
    def press(self, request="go", rev=None):
        return self.call("POST", self.path + "/assemble", {"rev": self.look()["rev"] if rev is None else rev, "request": request})

    def test_the_button_approves_this_cut_and_tells_the_ai_once(self):
        a, *_ = self.ids()
        statusio.update(self.d / "status.json", lambda st: st.update(reviewSteps=["assemble"], approvals={"assemble": {"at": "x"}}))
        self.edit({"type": "move", "id": a, "to": 1})
        self.assertNotIn("assemble", statusio.read(self.d / "status.json")["approvals"])
        self.assertTrue(self.look()["needsAssemble"])
        for _ in range(2):
            code, doc = self.press()
            self.assertEqual(code, 200, doc)
        self.assertIn("assemble", statusio.read(self.d / "status.json")["approvals"])
        self.assertEqual([c["action"] for c in self.commands()], ["assemble"])
        self.assertFalse(any(s["review"] for s in self.look()["shots"]))

    def test_it_refuses_what_cannot_be_assembled(self):
        self.ids()
        (self.d / "clips/c03.mp4").unlink()
        code, reply = self.press()
        self.assertEqual(code, 409)
        self.assertIn("c03", reply["error"])
        self.assertEqual(self.commands(), [])

    def test_an_open_question_is_answered_first(self):
        statusio.update(self.d / "status.json", lambda st: st.update(state="waiting", gate={
            "key": "story", "title": "ตรวจเรื่องราว", "token": "t", "pick": False}))
        code, reply = self.press()
        self.assertEqual(code, 409)
        self.assertIn("ตรวจเรื่องราว", reply["error"])


class Reshooting(Editor):
    def test_price_order_and_cancel_from_the_page(self):
        code, offers = self.call("GET", self.path + "/reshoot?start=70&end=110")
        self.assertEqual(code, 200, offers)
        price = offers["options"][0]["credits"]
        order = {"start": 70, "end": 110, "note": "ให้ยิ้ม", "credits": price, "rev": 0, "request": "r"}
        code, doc = self.call("POST", self.path + "/reshoot", order)
        self.assertEqual(code, 200, doc)
        self.assertEqual([(u["id"], u["state"], u["credits"]) for u in doc["units"]], [("r01", "todo", price)])
        self.assertEqual(doc["budget"]["held"], price)
        code, doc = self.call("POST", self.path + "/reshoot/cancel", {"id": "r01"})
        self.assertEqual((code, doc["units"][0]["state"], doc["budget"]["held"]), (200, "cancelled", 0))

    def test_the_finished_reshoot_is_offered_and_used_on_click(self):
        price = self.call("GET", self.path + "/reshoot?start=70&end=110")[1]["options"][0]["credits"]
        self.call("POST", self.path + "/reshoot", {"start": 70, "end": 110, "note": "", "credits": price, "rev": 0, "request": "r"})
        (self.d / "clips/r01.mp4").write_bytes(b"new")
        clips.set_clip(self.d, "r01", state="done", version=1, credits=price, head=0.3)
        doc = self.look()
        self.assertEqual(doc["units"][0]["take"], "r01v1")
        self.assertIn("/clips/r01.mp4", doc["takes"]["r01v1"]["url"])
        code, doc = self.edit({"type": "patch", "unit": "r01"})
        self.assertEqual(code, 200, doc)
        self.assertEqual([(s["start"], s["end"]) for s in doc["shots"] if s["take"] == "r01v1"], [(70, 110)])
        self.assertTrue(doc["units"][0]["used"])

    def test_bad_ranges_are_refused(self):
        for query in ("", "?start=a&end=b", "?start=5", "?start=50&end=10", "?start=0&end=99999"):
            with self.subTest(query=query):
                self.assertIn(self.call("GET", self.path + "/reshoot" + query)[0], (400, 409))


class PriceAgain(Editor):
    job_state = "todo"

    def setUp(self):
        super().setUp()
        patcher = patch.object(flow.status, "PROJECTS", self.projects)
        patcher.start()
        self.addCleanup(patcher.stop)
        statusio.update(self.d / "status.json", lambda st: st.update(
            state="running", flowEnabled=True, creditsUsed=0, reviewSteps=[], approvals={}, chat=[],
            tasks=[{"key": "video", "label": "วิดีโอ", "state": "todo", "detail": "", "credits": 0}]))
        statusio.write(self.d / ".cmd_cursor", 0)
        flow.review(self.d, "สรุปของ AI")

    def reprice(self):
        return self.call("POST", self.path + "/reprice", {})

    def test_a_changed_plan_is_priced_again_and_can_then_be_confirmed(self):
        old = statusio.read(self.d / "status.json")["gate"]
        a, *_ = self.ids()
        self.assertEqual(self.edit({"type": "split", "id": a, "frame": 30})[0], 200)
        self.assertTrue(statusio.read(self.d / "status.json")["gate"]["stale"])
        self.assertTrue(self.look()["gate"]["stale"])
        code, reply = self.reprice()
        self.assertEqual(code, 200, reply)
        gate = statusio.read(self.d / "status.json")["gate"]
        self.assertNotEqual((gate["token"], gate["digest"]), (old["token"], old["digest"]))
        self.assertNotIn("stale", gate)
        self.assertIn("สรุปของ AI", gate["text"])
        self.assertEqual(self.commands(), [])

    def test_when_it_cannot_be_priced_the_old_question_stays(self):
        a, *_ = self.ids()
        self.edit({"type": "split", "id": a, "frame": 30})
        job = statusio.read(self.d / "job.json")
        statusio.write(self.d / "job.json", {**job, "budget": {"capCredits": 10}})
        code, reply = self.reprice()
        self.assertEqual(code, 409)
        st = statusio.read(self.d / "status.json")
        self.assertEqual((st["state"], st["gate"]["stale"]), ("waiting", True))

    def test_a_price_that_is_still_right_is_left_alone(self):
        before = statusio.read(self.d / "status.json")
        self.assertEqual(self.reprice()[0], 409)
        self.assertEqual(statusio.read(self.d / "status.json")["gate"], before["gate"])


class LookingOnly(Editor):
    edition = "free"

    def test_the_board_opens_but_every_change_is_refused(self):
        doc = self.look()
        self.assertEqual(len(doc["shots"]), 5)
        body = {"rev": 0, "request": "x", "op": {"type": "undo"}}
        for tail in ("timeline", "assemble", "reshoot", "reshoot/cancel", "reprice"):
            with self.subTest(tail=tail):
                code, reply = self.call("POST", f"{self.path}/{tail}", body)
                self.assertEqual((code, reply.get("state")), (403, "not_entitled"))
        self.assertFalse((self.d / "edit").exists())


class SignedOut(Editor):
    signed_in = False

    def test_nothing_is_shown(self):
        self.assertEqual(self.call("GET", self.path + "/timeline")[0], 401)
        self.assertEqual(self.call("GET", self.path + "/reshoot?start=0&end=60")[0], 401)


class Interrupted(Editor):
    job_state = "todo"

    def test_a_half_saved_plan_is_finished_before_clips_are_sent(self):
        self.ids()
        with patch.object(timeline, "_finish_pending"):
            a = timeline.view(self.d)["shots"][0]["id"]
            timeline.change(self.d, lambda tl: timeline.split(tl, a, 30), rev=0, request="cut")
        self.assertTrue((self.d / "edit/pending.json").exists())
        seen = []
        with patch.object(clips, "budget_check", lambda d, chosen, res, a: seen.append((d / "clips/c01.txt").read_text(encoding="utf-8"))):
            clips.run(SimpleNamespace(project=self.d, ids=["c01"], res=None, dry=True, redo=False, force=True, parallel=0, over_cap=False))
        self.assertIn("Shot 2", seen[0])
        self.assertFalse((self.d / "edit/pending.json").exists())


if __name__ == "__main__":
    unittest.main()
