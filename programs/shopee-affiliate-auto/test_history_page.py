"""Post history: the live state and the table read as one list, page by page, with filters. Temporary data only."""
from datetime import timedelta
from types import SimpleNamespace
import unittest
import uuid

from features import posts
from test_engine import NOW, QueueCase


class HistoryPageTests(QueueCase):
    def setUp(self):
        super().setUp()
        self.server = SimpleNamespace(engine=self.engine)

    def job(self, hours, stage="done", name="แก้วน้ำ", stored=False, **task):
        made = dict(dict(id=uuid.uuid4().hex, row=self.row_id, name="ชุด", at=(NOW - timedelta(hours=hours)).isoformat(),
                         stage=stage, test=False, intent="publish", running=False, error="", product=dict(name=name, shop="ร้าน"),
                         config=dict(dest=dict(fb=dict(account="fb1", page="123", on=True))),
                         legs=dict(fb=dict(state="done", receipt="r", url="https://www.facebook.com/1/posts/2", attempts=0))), **task)
        with self.engine.lock:
            if stored:
                self.engine.history.keep(made, "finished", NOW)
            else:
                state = self.engine.get("state")
                state["tasks"].append(made)
                self.engine.commit(state)
        return made["id"]

    def pages(self, limit, **filters):
        found, cursor = [], None
        for _ in range(50):
            got = posts.listing(self.server, cursor=cursor, limit=limit, **filters)
            found += [t["id"] for t in got["items"]]
            if not got["cursor"]:
                return found
            cursor = posts._cursor(got["cursor"])
        self.fail("the pages never end")

    def test_live_and_stored_work_is_one_list_without_a_gap_or_a_repeat(self):
        ids = [self.job(n, stored=n % 2 == 0) for n in range(1, 12)]
        same_minute = [self.job(20, stored=True) for _ in range(4)]
        for limit in (1, 3, 40):
            found = self.pages(limit)
            self.assertEqual(found[:11], ids, limit)
            self.assertEqual(sorted(found[11:]), sorted(same_minute), "work of the same time is not lost between pages")

    def test_filters(self):
        posted = self.job(1)
        failed = self.job(2, stage="partial", name="หม้อ", legs=dict(yt=dict(state="failed", attempts=5, note="x")))
        unsure = self.job(3, stage="check", legs=dict(fb=dict(state="check", submitted=True, attempts=0)))
        stopped = self.job(4, stage="review", stopped=dict(stage="render", why="x", at=NOW.isoformat()),
                           legs=dict(fb=dict(state="wait", attempts=0)))
        self.assertEqual(self.pages(10, wanted="posted"), [posted])
        self.assertEqual(self.pages(10, wanted="failed"), [failed])
        self.assertEqual(self.pages(10, wanted="check"), [unsure])
        self.assertEqual(self.pages(10, wanted="stopped"), [stopped])
        self.assertEqual(self.pages(10, dest="yt"), [failed])
        self.assertEqual(self.pages(10, text="หม้อ"), [failed])
        self.assertEqual(len(self.pages(10)), 4)

    def test_work_still_on_its_way_is_not_history(self):
        self.job(1, stage="render", legs=dict(fb=dict(state="wait", attempts=0)))
        self.assertEqual(self.pages(10), [])

    def test_a_broken_cursor_starts_at_the_top(self):
        self.job(1)
        for raw in ("", "|", "x", None):
            self.assertEqual(len(posts.listing(self.server, cursor=posts._cursor(raw))["items"]), 1)

    def test_nothing_private_is_listed(self):
        self.job(1, creative=dict(prompt="p"), styleSet=["x"], config=dict(sp="sp1", dest=dict(fb=dict(account="fb1", page="1"))))
        item = posts.listing(self.server)["items"][0]
        self.assertNotIn("config", item)
        self.assertNotIn("creative", item)
        self.assertEqual(item["targets"]["fb"], dict(account="fb1", page="1", channel=""))


if __name__ == "__main__":
    unittest.main()
