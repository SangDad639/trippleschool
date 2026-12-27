"""Auto Agent: one 24-hour timeline for every set that spreads its times automatically."""
from datetime import datetime, timedelta
import unittest

import agent_plan as plan
import rows
import scheduler
from scheduler import BKK
from test_engine import NOW, QueueCase

T0 = datetime(2026, 12, 25, 9, 0, tzinfo=BKK)


def times(agent, set_id=None):
    return [at for e, at in plan.plan_of(agent) if set_id is None or e["set"] == set_id]


class PlanTests(unittest.TestCase):
    def test_sets_take_turns_in_proportion(self):
        self.assertEqual(plan.interleave([("a", 3), ("b", 3)]), list("ababab"))
        self.assertEqual(plan.interleave([("a", 3), ("b", 1)]), list("aaba"))

    def test_the_first_set_starts_the_day_from_its_start(self):
        agent, given = plan.add_set(plan.blank(), {"id": "a", "perDay": 3}, T0)
        self.assertEqual(given, [T0, T0 + timedelta(hours=8), T0 + timedelta(hours=16)])
        self.assertEqual(agent["startAt"], T0.isoformat())

    def test_a_set_added_later_fits_in_the_gaps_and_moves_nothing(self):
        agent, _ = plan.add_set(plan.blank(), {"id": "a", "perDay": 2}, T0)
        before = times(agent, "a")
        agent, given = plan.add_set(agent, {"id": "b", "perDay": 2}, T0 + timedelta(hours=1))
        self.assertEqual(times(agent, "a"), before, "slots already planned are pinned")
        self.assertTrue(given)
        self.assertTrue(all(g >= T0 + timedelta(hours=1, minutes=30) for g in given))
        self.assertTrue(all(abs(g - a) >= timedelta(hours=3) for g in given for a in before))

    def test_manual_times_are_kept_clear_of(self):
        busy = [T0 + timedelta(hours=8)]
        agent, given = plan.add_set(plan.blank(), {"id": "a", "perDay": 3}, T0, busy=busy)
        self.assertTrue(all(abs(g - busy[0]) >= plan.GAP for g in given))

    def test_the_next_cycle_shares_the_day_among_the_sets_left(self):
        agent, _ = plan.add_set(plan.blank(), {"id": "a", "perDay": 2}, T0)
        agent, _ = plan.add_set(agent, {"id": "b", "perDay": 2}, T0 + timedelta(hours=1))
        agent = plan.drop_set(agent, "b")
        agent = plan.plan_next_cycle(agent, T0 + timedelta(hours=23))
        nxt = [at for at in times(agent) if at >= T0 + plan.CYCLE]
        self.assertEqual(nxt, [T0 + plan.CYCLE, T0 + plan.CYCLE + timedelta(hours=12)])

    def test_a_day_the_program_was_closed_through_is_passed_over(self):
        agent, _ = plan.add_set(plan.blank(), {"id": "a", "perDay": 2}, T0)
        now = T0 + timedelta(days=3, hours=1)
        agent = plan.plan_next_cycle(agent, now)
        self.assertGreaterEqual(agent["cycle"], 3)
        self.assertFalse([at for at in times(agent) if T0 + plan.CYCLE <= at < T0 + 3 * plan.CYCLE],
                         "the days missed are not planned")
        row = rows.blank_row("a")
        row.update(active=True, designs=["x"])
        row["schedule"].update(times=["09:00", "21:00"], auto=True)
        state = dict(agent=agent, rows=[row], tasks=[])
        made = scheduler.enqueue_auto(state, now)
        self.assertTrue(made)
        self.assertTrue(all(datetime.fromisoformat(t["at"]) >= T0 + 3 * plan.CYCLE for t in made),
                        "posts long gone are passed over, never made late")

    def test_a_restarted_set_counts_its_started_posts(self):
        pinned = [T0 + timedelta(hours=2)]
        agent, given = plan.add_set(plan.blank(), {"id": "a", "perDay": 3}, T0, pinned=pinned)
        self.assertEqual(len(given), 2)


class AgentQueueTests(QueueCase):
    def spread_row(self, **extra):
        row_id = self.add_row(schedule=dict(times=["09:00", "15:00", "21:00"], lead=60, jitter=0, auto=True), **extra)
        return row_id

    def auto_tasks(self, row_id):
        return [t for t in self.engine.snapshot()["tasks"] if t["row"] == row_id and t.get("auto")]

    def test_two_sets_share_one_timeline_and_manual_times_stay_manual(self):
        self.run_row()                                  # the setUp row keeps its own 10:00
        first = self.spread_row()
        self.engine.action({"action": "run", "id": first})
        self.engine.tick()
        second = self.spread_row()
        self.now = NOW + timedelta(minutes=10)
        self.engine.action({"action": "run", "id": second})
        self.engine.tick()
        a, b = self.auto_tasks(first), self.auto_tasks(second)
        self.assertEqual(len(a), 3)
        self.assertTrue(b)
        manual = [t for t in self.engine.snapshot()["tasks"] if t["row"] == self.row_id]
        self.assertTrue(manual and not any(t.get("auto") for t in manual))
        stamps = sorted(datetime.fromisoformat(t["at"]) for t in a + b + manual if t["at"] < "2026-12-26T09")
        self.assertTrue(all(y - x >= timedelta(minutes=10) for x, y in zip(stamps, stamps[1:])), stamps)
        self.assertFalse([t for t in a if t["slot"][11:16] in ("09:00", "15:00", "21:00") and t["at"] != t["slot"]])

    def test_pausing_a_set_drops_only_the_posts_that_never_started(self):
        row_id = self.spread_row()
        self.engine.action({"action": "run", "id": row_id})
        self.drain()                                    # the first post's clip is made at once
        started = [t["id"] for t in self.auto_tasks(row_id) if t["stage"] != "search"]
        self.assertTrue(started)
        self.engine.action({"action": "pause", "id": row_id})
        self.engine.tick()
        left = [t["id"] for t in self.auto_tasks(row_id)]
        self.assertEqual(left, started)
        self.engine.action({"action": "run", "id": row_id})
        self.engine.tick()
        self.assertEqual(len(self.auto_tasks(row_id)), 3, "restarted: its started post counts against its share")

    def test_switching_to_spread_drops_the_unsent_manual_slots(self):
        self.run_row()
        self.engine.tick()
        self.engine.action({"action": "pause", "id": self.row_id})
        self.assertTrue(self.engine.snapshot()["tasks"])
        self.engine.action({"action": "run", "id": self.row_id, "spread": True})
        self.engine.tick()
        tasks = [t for t in self.engine.snapshot()["tasks"] if t["row"] == self.row_id]
        self.assertTrue(tasks and all(t.get("auto") for t in tasks))
        with self.engine.lock:
            kept = self.engine.sql.execute("SELECT count(*) FROM history WHERE why='replaced' AND row=?",
                                           (self.row_id,)).fetchone()[0]
        self.assertGreater(kept, 0, "replaced work is kept as history")

    def test_a_set_never_gets_more_than_thirty_a_day(self):
        row_id = self.spread_row()
        with self.engine.lock:
            s = self.engine.get("state")
            row = next(r for r in s["rows"] if r["id"] == row_id)
            s["tasks"] += [dict(scheduler.new_task(row, NOW + timedelta(minutes=i)), key=f"k{i}") for i in range(30)]
            self.engine.commit(s)
        self.engine.action({"action": "run", "id": row_id})
        self.engine.tick()
        self.assertFalse([t for t in self.auto_tasks(row_id) if t["at"].startswith("2026-12-25")])


if __name__ == "__main__":
    unittest.main()
