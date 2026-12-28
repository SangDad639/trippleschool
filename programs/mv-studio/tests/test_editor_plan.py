"""The page's money and hook panel: suggestions, still pictures and the budget, all without sending anything."""
import json
import unittest
from unittest.mock import patch

import fixtures_jobs as jobs
import harness  # noqa: F401  (paths)
import clips
import statusio
from test_hook import BOUNDS, script
from test_server import App


class Plan(App):
    def setUp(self):
        super().setUp()
        texts = {f"c{i + 1:02d}": script(a, b) for i, (a, b) in enumerate(zip(BOUNDS, BOUNDS[1:]))}
        self.d = jobs.legacy_job(self.projects, "parts45", state="todo", media=False, bounds=BOUNDS, texts=texts)
        for folder, name in (("cast", "mina"), ("locations", "street")):
            path = self.d / "design" / folder / f"{name}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")
        job = statusio.read(self.d / "job.json")
        job["models"]["imageId"] = "nano-banana-3"
        statusio.write(self.d / "job.json", job)
        statusio.update(self.d / "status.json", lambda st: st.update(creditsUsed=0))
        self.path = f"/api/jobs/{self.d.name}"
        sent = patch.object(clips.kie, "request", side_effect=AssertionError("sent to KIE"))
        sent.start()
        self.addCleanup(sent.stop)

    def look(self):
        return self.call("GET", self.path + "/timeline")[1]

    def edit(self, op, request="r"):
        return self.call("POST", self.path + "/timeline", {"rev": self.look()["rev"], "request": request, "op": op})

    def test_hooks_are_offered_chosen_and_dropped(self):
        code, found = self.call("GET", self.path + "/hooks")
        self.assertEqual(code, 200, found)
        first = found["hooks"][0]
        code, doc = self.edit({"type": "hook", "start": first["start"], "end": first["end"]})
        self.assertEqual(code, 200, doc)
        self.assertEqual(doc["hook"], [first["start"], first["end"]])
        self.assertEqual(doc["hookCredits"], first["credits"])
        self.assertIsNone(self.edit({"type": "unhook"}, "r2")[1]["hook"])

    def test_a_still_picture_is_shown_as_one_and_lowers_the_price(self):
        before = self.look()
        code, after = self.edit({"type": "still", "id": before["shots"][2]["id"], "on": True})
        self.assertEqual(code, 200, after)
        self.assertEqual([s["still"] for s in after["shots"][:4]], [False, False, True, False])
        self.assertLess(after["budget"]["todo"], before["budget"]["todo"])
        self.assertEqual(after["budget"]["images"], 6)

    def test_the_budget_proposal_and_its_button(self):
        full = self.look()["budget"]["todo"]
        code, found = self.call("GET", f"{self.path}/budget?credits={round(full * .8)}&reserve=0")
        self.assertEqual(code, 200, found)
        choice = next(o for o in found["options"] if o["res"] == found["best"])
        body = {"rev": found["rev"], "request": "b", "res": choice["res"], "stills": choice["stills"],
                "credits": int(found["credits"]), "reserve": 0, "quote": found["quote"]}
        code, doc = self.call("POST", self.path + "/budget", body)
        self.assertEqual(code, 200, doc)
        self.assertEqual((doc["budget"]["cap"], doc["budget"]["reserve"], doc["budget"]["res"]), (found["credits"], 0, choice["res"]))
        self.assertEqual(doc["budget"]["todo"] + doc["budget"]["images"], choice["credits"])
        undone = self.edit({"type": "undo"}, "undo-budget")[1]
        self.assertEqual((undone["budget"]["todo"], undone["budget"]["images"]), (full, 0))

    def test_the_ai_is_asked_once_for_the_missing_pictures(self):
        doc = self.edit({"type": "still", "id": self.look()["shots"][2]["id"], "on": True})[1]
        missing = doc["stillsMissing"]
        self.assertEqual(len(missing), 1)
        for _ in range(2):
            code, doc = self.call("POST", self.path + "/stills", {"rev": doc["rev"], "request": "ask"})
            self.assertEqual(code, 200, doc)
        sent = [json.loads(line) for line in (self.d / "commands.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(c["action"], c["note"]) for c in sent], [("stills", missing[0])])
        (self.d / f"clips/{missing[0]}_still.jpg").write_bytes(b"picture")
        self.assertEqual(self.look()["stillsMissing"], [])
        self.assertEqual(self.call("POST", self.path + "/stills", {"rev": doc["rev"], "request": "again"})[0], 409)

    def test_nonsense_is_refused(self):
        for op in ({"type": "hook", "start": 0}, {"type": "hook", "start": 0, "end": 48}, {"type": "still", "id": "nope", "on": True},
                   {"type": "still", "id": self.look()["shots"][0]["id"], "on": "yes"}):
            with self.subTest(op=op):
                self.assertIn(self.edit(op)[0], (400, 409))
        self.assertIn(self.call("GET", self.path + "/budget?credits=abc")[0], (400, 409))
        self.assertIn(self.call("GET", self.path + "/budget?credits=nan&reserve=0")[0], (400, 409))
        body = {"rev": 0, "request": "b", "res": "480P", "stills": "all", "credits": 100, "reserve": 0}
        self.assertEqual(self.call("POST", self.path + "/budget", body)[0], 400)
        self.assertEqual((self.look()["rev"], self.look()["edited"]), (0, False))


if __name__ == "__main__":
    unittest.main()
