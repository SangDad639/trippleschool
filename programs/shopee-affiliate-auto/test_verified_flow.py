"""One new clip from a previously verified product. No browser, network or phone."""
import uuid

import scheduler
from shopee_search import LinkMemory
from test_engine import QueueCase


class ReuseFlowTests(QueueCase):
    def setUp(self):
        super().setUp()
        with self.engine.lock:
            state = self.engine.get("state")
            row = state["rows"][0]
            row["dest"]["fb"]["on"] = row["dest"]["yt"]["on"] = False
            state["accounts"][0]["email"] = "owner"
            source = scheduler.new_task(row, self.now, test=True)
            product = dict(name="cup", shopId="12345", itemId="123456", linkCheck="same",
                           url="https://shopee.co.th/product/12345/123456")
            link = "https://s.shopee.co.th/8KsECpAbcX"
            self.proof = dict(link=link, checked="same", shopId="12345", itemId="123456")
            source.update(stage="review", product=product, affiliate=link, video="old.mp4")
            state["tasks"].append(source)
            self.engine.commit(state)
        self.item = product
        self.memory = LinkMemory(self.root)
        self.memory.put("sp1", "owner", product, self.proof)
        self.command = dict(action="test", publish=True, fresh=True, id=self.row_id,
                            requestId=str(uuid.uuid4()), verifiedTask=source["id"])

    def test_one_new_clip_without_a_second_search_or_shared_receipt(self):
        answer = self.engine.action(self.command)
        self.assertEqual(self.engine.action(self.command), answer)
        task = self.engine.snapshot()["tasks"][-1]
        self.assertEqual(task["stage"], "creative")
        self.assertNotIn("video", task)
        self.assertEqual(task["affiliate"], self.proof["link"])
        self.assertNotEqual(task["id"], self.command["verifiedTask"])
        with self.assertRaises(ValueError):
            self.engine.action(dict(self.command, requestId=str(uuid.uuid4())))
        self.drain()
        self.assertEqual(self.provider.steps(), ["creative", "render", "ph"])
        self.assertFalse(self.engine.snapshot()["rows"][0]["active"])

    def test_unverified_or_replaced_link_does_not_start_any_job(self):
        for changes in (dict(checked="unknown"), dict(link="https://s.shopee.co.th/OtherLink")):
            self.memory.put("sp1", "owner", self.item, dict(self.proof, **changes))
            with self.assertRaisesRegex(ValueError, "ลิงก์"):
                self.engine.action(self.command)
            self.assertEqual(len(self.engine.snapshot()["tasks"]), 1)

    def test_not_a_scheduled_or_cross_flow_action(self):
        for changes in (dict(action="run"), dict(id=self.add_row()), dict(fresh=False), dict(publish=False)):
            with self.assertRaises(ValueError):
                self.engine.action(dict(self.command, **changes))
        self.assertEqual(self.provider.steps(), [])
