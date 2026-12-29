"""New server templates in the queue: waiting, withdrawn, taken by themselves, the clip test, and
opening with saved work idle. No server, no Codex, no Meta AI."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from datetime import timedelta

import capabilities
import creative_plan
import style_gate
from test_engine import NOW, FakeProvider, QueueCase

OLD, NEW, NEWER = "tpl_111111111111", "tpl_222222222222", "tpl_333333333333"


def central(tid):
    return dict(id=tid, name=tid, scene="ครัว", presenter="มือสาธิต", source="template-center", centralId=tid,
                video=dict(seconds=30), lengths=[30])


BUNDLED = dict(id="authentic", name="ใช้งานจริง", scene="บ้าน", presenter="คนไทย", source="bundled")


class Styled(FakeProvider):
    """A provider whose server catalog can be changed, or be unreadable."""
    def __init__(self):
        super().__init__()
        self.templates, self.synced, self.reads = [BUNDLED], True, 0

    def template_state(self):
        self.reads += 1
        return dict(ids=[t["id"] for t in self.templates], templates=self.templates, synced=self.synced)

    def capabilities(self):
        return self.caps if hasattr(self, "caps") else None


class StyleCase(QueueCase):
    def setUp(self):
        super().setUp()
        self.engine.provider = self.provider = Styled()

    def choose(self, designs, **more):
        self.engine.action({"action": "row", "id": self.row_id, "value": dict(designs=designs, **more)})

    def row(self):
        return self.engine.snapshot()["rows"][0]

    def events(self):
        return [e["text"] for e in self.row()["events"]]


class WaitingTests(StyleCase):
    def test_a_style_that_has_not_arrived_waits_before_the_search_spends_anything(self):
        self.provider.synced = False
        self.choose([NEW])
        self.run_row()
        self.drain(3)
        self.assertEqual(self.provider.steps(), [])
        self.assertIsNone(self.row()["hold"])
        self.now = self.now + timedelta(seconds=style_gate.WAIT_SECONDS + 1)
        self.drain(3)
        self.assertEqual(self.events().count(style_gate.WAITING), 1, "one line however long the wait")
        self.provider.templates, self.provider.synced = [BUNDLED, central(NEW)], True
        self.now = self.now + timedelta(seconds=style_gate.WAIT_SECONDS + 1)
        self.drain()
        self.assertEqual(self.provider.steps(), ["search", "creative", "render"], "it goes on by itself")

    def test_a_clip_whose_time_passed_while_waiting_is_skipped(self):
        self.provider.synced = False
        self.choose([NEW])
        self.run_row()
        self.drain(2)
        first = self.task()["id"]
        self.now = NOW + timedelta(days=1)
        self.provider.templates, self.provider.synced = [central(NEW)], True
        self.drain(1)
        late = next(t for t in self.engine.snapshot()["tasks"] if t["id"] == first)
        self.assertEqual(late["stage"], "missed")

    def test_bundled_styles_never_wait_for_the_server(self):
        self.provider.synced = False
        self.run_row()
        self.drain()
        self.assertEqual(self.provider.steps()[:1], ["search"])


class WithdrawnTests(StyleCase):
    def test_every_style_withdrawn_pauses_the_set_until_one_is_chosen(self):
        self.provider.templates = [BUNDLED, central(NEW)]
        self.choose([NEW])
        self.run_row()
        self.provider.templates = [BUNDLED]
        self.drain(3)
        self.assertEqual(self.provider.steps(), [])
        self.assertEqual((self.row()["hold"], self.row()["active"]), ("template", False))
        with self.assertRaisesRegex(ValueError, "ถูกถอน"):
            self.run_row()
        self.choose(["authentic"])
        self.assertIsNone(self.row()["hold"])
        self.run_row()
        self.drain()
        self.assertEqual(self.provider.steps(), ["search", "creative", "render"])

    def test_one_withdrawn_style_does_not_stop_the_others(self):
        self.provider.templates = [BUNDLED, central(NEW)]
        self.choose(["authentic", NEW])
        self.run_row()
        self.provider.templates = [BUNDLED]
        self.drain()
        self.assertEqual(self.provider.steps(), ["search", "creative", "render"])

    def test_another_set_goes_on(self):
        self.provider.templates = [BUNDLED, central(NEW)]
        self.choose([NEW])
        other = self.add_row()
        self.engine.action({"action": "run", "id": self.row_id})
        self.engine.action({"action": "run", "id": other})
        self.provider.templates = [BUNDLED]
        self.drain()
        self.assertEqual(self.task(other)["stage"], "publish")


class NewStylesTests(StyleCase):
    def styles(self, **config):
        task = dict(config=dict(designs=["authentic"], **config))
        catalog = dict(templates=[BUNDLED, central(OLD), central(NEW)], center={})
        return [s["id"] for s in creative_plan.ensure_style_set(task, catalog, None)["styles"]]

    def test_only_a_set_that_asked_takes_styles_added_later(self):
        self.assertEqual(self.styles(), ["authentic"])
        self.assertEqual(self.styles(autoTemplates=True, seenTemplates=["authentic", OLD]), ["authentic", NEW],
                         "a style shown before and left out is not new")

    def test_auto_templates_skips_central_styles_without_video(self):
        styles = [BUNDLED, dict(central(OLD), video=None), central(NEW)]
        self.assertEqual(creative_plan.new_styles(dict(autoTemplates=True), styles), [NEW])

    def test_new_video_can_be_selected_at_freeze_and_stays_pinned(self):
        task = dict(design=OLD, config=dict(designs=[OLD], autoTemplates=True, seenTemplates=[OLD]))
        with patch("style_gate.random.choice", side_effect=lambda items: items[-1]) as pick:
            style_gate.freeze(task, dict(templates=[central(OLD), central(NEW)]))
            self.assertEqual(task["design"], NEW)
            style_gate.freeze(task, dict(templates=[central(NEWER)]))
            pick.assert_called_once()
            self.assertEqual(task["design"], NEW)

    def test_a_set_whose_styles_are_gone_goes_on_with_new_ones(self):
        self.provider.templates = [central(OLD)]
        self.choose([OLD], autoTemplates=True, seenTemplates=[OLD])
        self.run_row()
        self.provider.templates = [central(NEW)]
        self.drain()
        self.assertEqual(self.provider.steps(), ["search", "creative", "render"])

    def test_queued_work_follows_the_choice(self):
        self.run_row()
        self.engine.tick()
        self.engine.action({"action": "pause", "id": self.row_id})
        self.drain(2)
        self.choose(["authentic"], autoTemplates=True, seenTemplates=[OLD])
        self.assertTrue(self.task()["config"]["autoTemplates"])

    def test_bad_settings_are_refused(self):
        for value in (dict(autoTemplates="yes"), dict(seenTemplates="tpl"), dict(seenTemplates=["x"] * 1001)):
            with self.assertRaises(ValueError):
                self.engine.action({"action": "row", "id": self.row_id, "value": value})


class ClipTestTests(StyleCase):
    def start(self, **more):
        return self.engine.action(dict(action="test", id=self.row_id, publish=False, **more))

    def test_a_clip_test_makes_the_clip_and_posts_nothing(self):
        self.start(clip=True)
        self.drain()
        self.assertEqual(self.provider.steps(), ["search", "creative", "render"])
        self.assertEqual((self.task()["stage"], self.task()["intent"]), ("review", "preview"))

    def test_the_two_tests_do_not_take_each_others_place(self):
        self.provider.results["search"] = {"wait": 600}
        self.start()
        with self.assertRaisesRegex(ValueError, "อีกโหมด"):
            self.start(clip=True)

    def test_a_clip_test_needs_no_destination(self):
        off = {k: dict(on=False, account="") for k in ("fb", "yt", "ph")}
        self.choose(["authentic"], dest=off)
        self.start(clip=True)
        self.drain()
        self.assertEqual(self.provider.steps(), ["search", "creative", "render"])

    def test_the_real_step_writes_a_script_only_for_a_clip_test(self):
        from steps import creative
        self.start()
        look = self.task()
        self.assertEqual(creative.perform(self.provider, look, {}, "creative"), dict(stop=True, asked=True, note=creative.LOOK_ONLY))

    def test_a_build_that_makes_no_clips_refuses_it(self):
        state, caps = self.engine.snapshot(), capabilities.production()
        ask = dict(action="test", id=self.row_id, publish=False)
        self.assertEqual(capabilities.refusal(caps, ask, state), "")
        self.assertTrue(capabilities.refusal(caps, dict(ask, clip=True), state))


class OpenIdleTests(StyleCase):
    def reopen_idle(self):
        self.engine.close()
        self.provider.calls.clear()
        self.engine = self.open_engine()
        self.engine.provider = self.provider
        self.engine.wait_for_run = True

    def test_saved_work_waits_until_it_is_started_by_hand(self):
        self.provider.results["search"] = {"wait": 1}
        self.run_row()
        self.drain(1)
        self.provider.results.clear()
        self.reopen_idle()
        self.now = self.now + timedelta(seconds=30)
        before = json.dumps(self.engine.get("state")["tasks"], sort_keys=True)
        self.drain(3)
        self.assertEqual(self.provider.steps(), [])
        self.assertTrue(self.row()["waitingForRun"])
        self.assertEqual(json.dumps(self.engine.get("state")["tasks"], sort_keys=True), before, "nothing saved changes")
        self.engine.action({"action": "resume", "id": self.row_id})
        self.drain()
        self.assertEqual(self.provider.steps(), ["search", "creative", "render"])
        self.assertFalse(self.row()["waitingForRun"])

    def test_new_work_started_after_opening_runs(self):
        self.reopen_idle()
        self.engine.action(dict(action="test", id=self.row_id, publish=False))
        self.drain()
        self.assertIn("search", self.provider.steps())

    def test_an_update_starts_nothing_new(self):
        self.run_row()
        self.engine.paused = True
        self.drain(2)
        self.assertEqual(self.provider.steps(), [])


class VendoredClientTests(unittest.TestCase):
    def test_the_client_is_the_shared_one_unchanged(self):
        import hashlib
        folder = Path(__file__).resolve().parent / "template_catalog"
        source = json.loads((folder / "SOURCE.json").read_text("utf-8"))
        self.assertEqual(source["version"], "1.1.0")
        for name, digest in source["files"].items():
            self.assertEqual(hashlib.sha256((folder / name).read_bytes()).hexdigest(), digest, name)


if __name__ == "__main__":
    unittest.main()
