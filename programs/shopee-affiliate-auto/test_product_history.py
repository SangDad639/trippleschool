"""What was used where: repeats per set and per Page, channel or phone, two searches at once, and the history the
page shows. Nothing leaves here."""
from contextlib import nullcontext
from datetime import timedelta
import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import quote

import product_history as history
from providers import Provider
import shopee_search as search
from product_rules import validate_product_rules
from test_engine import NOW, QueueCase
from test_products import CheckingPortal, PageCase
from test_shopee import FakePortal, SearchCase, offer, relevant_if_cup

URL = "https://shopee.co.th/product/7/{}"
ACCOUNTS = [dict(id="fb1", service="fb", name="เฟซหลัก", pages=[dict(id="p1", name="เพจหนึ่ง"), dict(id="p2", name="เพจสอง")]),
            dict(id="fb2", service="fb", name="เฟซสำรอง", pages=[dict(id="p1", name="เพจหนึ่ง")]),
            dict(id="yt1", service="yt", name="ช่องรวม", channels=[dict(id="c1", name="ช่อง A"), dict(id="c2", name="ช่อง B")]),
            dict(id="yt2", service="yt", name="ช่องเดียว", channels=[dict(id="c9", name="ช่อง C")]),
            dict(id="ph1", service="ph", name="มือถือ 1"), dict(id="ph2", service="ph", name="มือถือ 2")]


def dests(fb=None, yt=None, ph=None):
    fb, yt = fb or ("", ""), yt or ("", "")
    return dict(fb=dict(on=bool(fb[0]), account=fb[0], page=fb[1]), yt=dict(on=bool(yt[0]), account=yt[0], channel=yt[1]),
                ph=dict(on=bool(ph), account=ph or ""))


def task(name, item=None, *, days=1.0, row="r1", stage="done", intent="publish", legs=None, dest=None, **more):
    dest = dest or dests(fb=("fb1", "p1"))
    if legs is None:
        legs = {k: dict(state="done", receipt="ok") if stage == "done" else dict(state="wait")
                for k, d in dest.items() if d["on"]}
    made = dict(id=name, row=row, name="ชุด " + row, at=(NOW - timedelta(days=days)).isoformat(), test=False, publish=True,
                stage=stage, intent=intent, legs=legs, config=dict(sp="sp1", dest=dest))
    if item:
        made["product"] = dict(url=URL.format(item), shopId="7", itemId=str(item), name=f"แก้ว {item}", shop="ร้านทดสอบ")
    return {**made, **more}


class PlaceTests(unittest.TestCase):
    def used(self, other_dest, my_dest, **more):
        mine = task("me", row="r1", dest=my_dest)
        found = history.recent(dict(accounts=ACCOUNTS, tasks=[mine, task("a", 1, row="r2", dest=other_dest, **more)]), mine, NOW)
        return URL.format(1) in found

    def test_a_youtube_channel_is_its_own_place(self):
        self.assertTrue(self.used(dests(yt=("yt1", "c1")), dests(yt=("yt1", "c1"))))
        self.assertFalse(self.used(dests(yt=("yt1", "c1")), dests(yt=("yt1", "c2"))), "another channel of the same account")
        self.assertTrue(self.used(dests(yt=("yt2", "")), dests(yt=("yt2", "c9"))), "the account's only channel")
        self.assertTrue(self.used(dests(yt=("yt1", "")), dests(yt=("yt1", "c2"))), "old data that does not say which")

    def test_a_page_is_the_same_page_through_any_account(self):
        self.assertTrue(self.used(dests(fb=("fb2", "p1")), dests(fb=("fb1", "p1"))))
        self.assertFalse(self.used(dests(fb=("fb1", "p2")), dests(fb=("fb1", "p1"))))

    def test_phones_and_kinds_are_kept_apart(self):
        self.assertTrue(self.used(dests(ph="ph1"), dests(ph="ph1")))
        self.assertFalse(self.used(dests(ph="ph2"), dests(ph="ph1")))
        self.assertFalse(self.used(dests(ph="ph1"), dests(fb=("fb1", "p1"))))

    def test_a_destination_that_got_nothing_does_not_count(self):
        both = dests(fb=("fb1", "p1"), ph="ph1")
        legs = dict(fb=dict(state="failed"), ph=dict(state="done", receipt="ok"))
        self.assertFalse(self.used(both, dests(fb=("fb1", "p1")), stage="partial", legs=legs))
        self.assertTrue(self.used(both, dests(ph="ph1"), stage="partial", legs=legs))
        legs["fb"]["submitted"] = True
        self.assertTrue(self.used(both, dests(fb=("fb1", "p1")), stage="partial", legs=legs), "it may be public")

    def test_two_sets_without_a_phone_chosen_share_nothing(self):
        def with_no_phone(page):
            return {**dests(fb=("fb1", page)), "ph": dict(on=True, account="")}
        self.assertFalse(self.used(with_no_phone("p2"), with_no_phone("p1")))
        self.assertTrue(self.used(with_no_phone("p1"), with_no_phone("p1")))

    def test_the_real_post_time_counts_when_it_came_later(self):
        mine = task("me")
        late = task("a", 1, days=20, legs=dict(fb=dict(state="done", receipt="ok", postedAt=(NOW - timedelta(days=2)).isoformat())))
        self.assertEqual(history.recent(dict(tasks=[late]), mine, NOW), {URL.format(1): dict(set=2, there=2)})

    def test_kept_drafted_and_looked_at_products(self):
        def counted(**more):
            return history.counts(task("a", 1, **more))
        self.assertFalse(counted(stage="review", intent="preview", legs={}))
        self.assertFalse(counted(stage="review", legs={}))
        self.assertTrue(counted(stage="publish", intent="hold"), "kept to be posted later")
        self.assertTrue(counted(stage="review", intent="preview", legs=dict(ph=dict(state="draft"))))
        stopped = dict(stage="review", legs={}, stopped=dict(stage="render", why="x"))
        self.assertTrue(counted(**stopped), "it can go on with this very product")
        self.assertFalse(counted(**stopped, slim=True), "too old to go on")
        self.assertFalse(counted(**{**stopped, "stage": "cancelled"}))


class RepeatRuleTests(SearchCase):
    """The rules inside the queue's own search."""
    def go(self, others, **rules):
        mine = dict(self.task(**rules), row="r1", intent="publish", publish=True)
        mine["config"]["dest"] = dests(fb=("fb1", "p1"))
        portal = FakePortal([offer(1, price=300), offer(2, price=200), offer(3, price=100)])
        result = self.run_search(portal, mine, dict(accounts=ACCOUNTS, tasks=[mine, *others]))
        return result["product"]["itemId"], {r["code"]: r["count"] for r in self.preview()["removed"]}

    def test_a_set_waits_its_days_and_a_destination_its_own(self):
        in_set = task("a", 1, days=3, dest=dests(ph="ph1"))
        there = task("b", 2, days=3, row="r2")
        self.assertEqual(self.go([in_set, there], repeat=7), ("3", dict(repeatSet=1, repeatDest=1)))

    def test_the_two_limits_are_independent(self):
        in_set = task("a", 1, days=3, dest=dests(ph="ph1"))
        there = task("b", 2, days=3, row="r2")
        self.assertEqual(self.go([in_set, there], repeat=0, repeatDest=7)[0], "1")

    def test_a_destination_may_be_left_without_a_limit(self):
        in_set = task("a", 1, days=3, dest=dests(ph="ph1"))
        there = task("b", 2, days=3, row="r2")
        self.assertEqual(self.go([in_set, there], repeat=7, repeatDest=0)[0], "2")

    def test_after_the_days_the_product_may_be_used_again(self):
        self.assertEqual(self.go([task("a", 1, days=7)], repeat=7)[0], "1")

    def test_the_screen_gets_both_ages(self):
        self.go([task("a", 1, days=3), task("b", 1, days=1, row="r2")], repeat=1, repeatDest=1)
        first = next(i for i in self.preview()["items"] if i["itemId"] == "1")
        self.assertEqual((first["daysInSet"], first["daysThere"], first["daysSinceLastUse"]), (3, 1, 1))


class ClaimTests(SearchCase):
    def setUp(self):
        super().setUp()
        self.claims = history.Claims(self.root)

    def two(self, second_dest=None, **changes):
        first, second = task("t1", row="r1", stage="search"), task("t2", row="r2", stage="search", dest=second_dest)
        for one in (first, second):
            one["config"]["productRules"] = validate_product_rules(dict(terms="แก้ว", **changes))
        return first, second, dict(accounts=ACCOUNTS, tasks=[first, second])

    def go(self, one, state):
        return self.run_search(FakePortal([offer(1), offer(2, price=300)]), one, state, claims=self.claims)

    def test_two_sets_started_together_never_take_one_product_to_one_page(self):
        first, second, state = self.two()       # both searches saw the queue before either had chosen
        picked = [self.go(first, state)["product"]["itemId"], self.go(second, state)["product"]["itemId"]]
        self.assertEqual(picked, ["2", "1"])
        self.assertEqual(self.preview("t2")["removed"][0]["code"], "claimed")

    def test_many_threads_at_once_still_give_one_winner(self):
        tasks = [task(f"t{n}", row=f"r{n}", stage="search") for n in range(8)]
        state, start, won = dict(accounts=ACCOUNTS, tasks=tasks), threading.Barrier(8), []

        def ask(one):
            start.wait()
            if history.Claims(self.root).take(one, URL.format(1), state, NOW, (7, 7)):
                won.append(one["id"])
        threads = [threading.Thread(target=ask, args=(one,)) for one in tasks]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(won), 1)

    def test_other_places_or_no_limit_do_not_get_in_each_others_way(self):
        first, second, state = self.two(dests(fb=("fb1", "p2")))
        self.assertEqual([self.go(t, state)["product"]["itemId"] for t in (first, second)], ["2", "2"])

    def test_with_repeats_allowed_both_may_have_it(self):
        first, second, state = self.two(repeat=0)
        self.assertEqual([self.go(t, state)["product"]["itemId"] for t in (first, second)], ["2", "2"])

    def test_when_the_other_set_holds_everything_this_one_waits(self):
        first, second, state = self.two()
        portal = FakePortal([offer(1)])
        self.run_search(portal, first, state, claims=self.claims)
        result = self.run_search(portal, second, state, claims=self.claims)
        self.assertEqual((result["wait"], result["empty"]), (search.NOTHING_FOUND_WAIT, True))
        self.assertEqual(portal.linked, ["1"])

    def test_a_claim_ends_with_its_time_its_task_or_a_refused_link(self):
        first, second, state = self.two()

        def free(now=NOW, state=state):
            return self.claims.take(second, URL.format(1), state, now, (7, 7), hold=False)
        self.claims.take(first, URL.format(1), state, NOW, (7, 7))
        self.assertFalse(free())
        self.assertTrue(free(now=NOW + timedelta(seconds=history.Claims.LIFE + 1)))
        self.assertTrue(free(state=dict(state, tasks=[dict(first, stage="cancelled"), second])))
        self.claims.release("t1")
        self.assertTrue(free())
        self.run_search(FakePortal([offer(1), offer(2)], broken=["1"]), first, state, claims=self.claims)
        self.assertTrue(free(), "Shopee gave no link, so the product is free again")

    def test_a_job_that_waited_long_looks_again_at_what_others_used(self):
        for proven in (False, True):
            with self.subTest(proven=proven):
                first, second, state = self.two()
                portal = CheckingPortal([offer(1), offer(2, price=300)], offline=not proven)
                began = self.run_search(portal, first, state, claims=self.claims)
                self.assertEqual("product" in began, proven)
                # Its claim ran out while the program was closed, and the other set posted the product meanwhile.
                self.claims.release("t1")
                posted = dict(task("t2", 2, row="r2", days=0.1))
                portal.offline = False
                again = self.run_search(portal, first, dict(state, tasks=[first, posted]), claims=self.claims)
                self.assertEqual(again["product"]["itemId"], "1")
                self.claims.release("t1")
                (self.root / "tasks" / "t1" / "selection.json").unlink()

    def test_looking_only_takes_nothing(self):
        first, second, state = self.two()
        self.go(dict(first, test=True, publish=False, intent="preview"), state)
        self.assertEqual(self.claims.load(), {})
        self.assertEqual(self.go(second, state)["product"]["itemId"], "2")


class OldWorkTests(QueueCase):
    """The live queue drops finished work after 90 days; a longer rule still sees it."""
    def test_a_rule_longer_than_the_live_queue_reads_the_kept_history(self):
        now = self.engine.clock()
        with self.engine.lock:
            for n in range(1, 206):         # more than one page, many at the same minute
                self.engine.history.keep(task(f"old{n}", n, days=100 + n // 100), "finished", now)
            self.engine.history.keep(task("ancient", 900, days=400), "finished", now)
            self.engine.sql.commit()
        state = dict(self.engine.snapshot(), tasks=[])
        self.assertIs(history.with_older(self.engine, state, now, 30), state)
        found = history.with_older(self.engine, state, now, 365)["tasks"]
        self.assertEqual({t["id"] for t in found}, {f"old{n}" for n in range(1, 206)})
        self.assertIn(URL.format(205), history.recent(dict(tasks=found), task("me"), now))

    def test_the_queues_search_uses_it(self):
        portal = CheckingPortal([offer(1, price=900), offer(2)])

        class Pretend(Provider):
            def capabilities(self):
                return None

            def open_portal(self, account):
                return nullcontext(portal)

            def classify(self, folder):
                return relevant_if_cup
        self.engine.provider = Pretend(self.engine)
        self.engine.action({"action": "row", "id": self.row_id, "value": {"productRules": {"terms": "แก้ว", "repeat": 365}}})
        with self.engine.lock:
            self.engine.history.keep(task("old", 1, days=200, row=self.row_id), "finished", self.engine.clock())
            self.engine.sql.commit()
        self.engine.action({"action": "test", "id": self.row_id, "publish": False})
        self.drain()
        self.assertEqual(self.task()["product"]["itemId"], "2")


class OutcomeTests(unittest.TestCase):
    def result(self, leg, **more):
        one = task("a", 1, legs=dict(fb=leg), **more)
        return history.entry(one, dict(accounts=ACCOUNTS, rows=[], tasks=[one]))["places"][0]

    def test_only_a_receipt_is_a_post(self):
        self.assertEqual(self.result(dict(state="done", receipt="x", url="https://fb/1"))["result"], "posted")
        bare = self.result(dict(state="done", url="https://fb/1"))
        self.assertEqual((bare["result"], bare["url"]), ("unclear", ""))
        self.assertEqual(self.result(dict(state="retry", submitted=True), stage="publish")["result"], "unclear")
        self.assertEqual(self.result(dict(state="check", submitted=True), stage="check")["result"], "unclear")
        self.assertEqual(self.result(dict(state="draft", draftReceipt="d"), stage="drafted")["result"], "draft")

    def test_what_was_not_posted_says_so(self):
        for state, stage, result in (("failed", "partial", "failed"), ("missed", "missed", "missed"),
                                     ("wait", "cancelled", "cancelled"), ("wait", "publish", "waiting"),
                                     ("wait", "review", "stopped")):
            self.assertEqual(self.result(dict(state=state), stage=stage)["result"], result)
        self.assertIn("เก็บคลิป", self.result(dict(state="wait"), stage="publish", intent="hold")["text"])

    def test_names_of_sets_and_places(self):
        one = task("a", 1, dest=dests(fb=("fb1", "p2"), yt=("yt2", ""), ph="gone"))
        found = history.entry(one, dict(accounts=ACCOUNTS, rows=[dict(id="r1", name="ชุดเช้า")], tasks=[one]))
        self.assertEqual(found["set"], "ชุดเช้า")
        self.assertEqual([p["name"] for p in found["places"]], ["เพจสอง", "ช่อง C", "บัญชีที่ลบไปแล้ว"])


class HistoryPageTests(PageCase):
    def fill(self, *tasks):
        with self.engine.lock:
            state = self.engine.get("state")
            state["tasks"] = list(tasks)
            state["accounts"] += ACCOUNTS
            self.engine.commit(state)

    def ask(self, **query):
        return self.get("/api/product-history?" + "&".join(f"{k}={quote(str(v))}" for k, v in query.items()))

    def test_the_history_lists_real_use_and_can_be_searched(self):
        self.fill(task("a" * 32, 1, days=3, row="b" * 32), task("c" * 32, 2, days=1),
                  task("d" * 32, 3, intent="preview", stage="review", legs={}), task("e" * 32, None))
        found = self.ask()
        self.assertEqual([i["itemId"] for i in found["items"]], ["2", "1"], "newest first, looks left out")
        self.assertEqual(found["items"][0]["places"][0]["result"], "posted")
        self.assertEqual([i["itemId"] for i in self.ask(row="b" * 32)["items"]], ["1"])
        self.assertEqual([i["itemId"] for i in self.ask(q="แก้ว 2")["items"]], ["2"])
        self.assertEqual(self.ask(q="ไม่มี")["items"], [])

    def test_long_histories_come_in_pages_without_gaps_also_from_the_kept_records(self):
        now = self.engine.clock()
        self.fill(*[dict(task(f"n{n}", n, days=0), at=(now - timedelta(hours=n // 3)).isoformat()) for n in range(1, 101)])
        with self.engine.lock:
            for n in range(101, 131):
                self.engine.history.keep(dict(task(f"n{n}", n), at=(now - timedelta(days=100 + n)).isoformat()), "finished", now)
            self.engine.sql.commit()
        seen, before = [], ""
        for _ in range(10):
            found = self.ask(before=before)
            seen += [i["id"] for i in found["items"]]
            before = found["next"]
            if not before:
                break
        self.assertEqual((len(seen), len(set(seen))), (130, 130))

    def test_bad_requests_are_refused(self):
        for query in (dict(row="../x"), dict(q="x" * 101), dict(before="' OR 1=1"), dict(before="2026-12-25T09:00:00+07:00")):
            with self.assertRaises(HTTPError) as caught:
                self.ask(**query)
            self.assertEqual(caught.exception.code, 400)

    def test_cards_tell_where_a_product_was_last_used(self):
        self.fill(task("a" * 32, 1, days=3))
        self.look()
        shown = {i["itemId"]: i["lastUse"] for i in self.results()["items"]}
        self.assertEqual((shown["1"]["set"], shown["1"]["places"][0]["name"], shown["2"]), ("ชุด r1", "เพจหนึ่ง", None))
        json.dumps(shown)


if __name__ == "__main__":
    unittest.main()
