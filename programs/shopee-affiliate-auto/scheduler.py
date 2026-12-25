"""Decides which step runs next. Holds no state of its own."""
import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import random
import uuid

import agent_plan
import legs
from rows import DESTS, MAX_PER_DAY

BKK = timezone(timedelta(hours=7))


def new_task(row, at, *, test=False, publish=False, auto=False):
    """``at`` is the scheduled time, or now for a task started by hand."""
    slot = None if test else at.isoformat()
    key = uuid.uuid4().hex if test else ":".join(
        filter(None, (row["id"], "auto" if auto else "", at.strftime("%Y-%m-%d:%H:%M"), row.get("flowGeneration"))))
    jitter = 0 if test or auto else row["schedule"]["jitter"]
    at += timedelta(minutes=random.randint(-jitter, jitter))
    deadline = (at + legs.LATE_MAX).timestamp()
    task = dict(id=uuid.uuid4().hex, key=key, row=row["id"], name=row["name"], at=at.isoformat(),
                start=(at - timedelta(minutes=row["schedule"]["lead"])).isoformat(), stage="search",
                slot=slot, go=test, test=test, publish=publish, config=copy.deepcopy(row),
                intent="preview" if test and not publish else "publish",
                legs=legs.new_legs(row, deadline),
                attempts=0, retryAt=0, running=False, design=random.choice(row["designs"]),
                style=random.choice(row["styles"]) if row["styles"] else None)
    if auto:
        task["auto"] = True
    return task


def enqueue_due(state, row, now):
    """Queue today's and tomorrow's slots; preparation can start the day before."""
    if row["schedule"].get("auto"):
        return      # its times come from the Auto Agent's timeline (enqueue_auto)
    mine = [t for t in state["tasks"] if t["row"] == row["id"]]
    known = {t["key"] for t in mine}
    # A slot that already reached a service stays filled, also after the flow is started again.
    used = {t["slot"] for t in mine if t.get("slot") and legs.sent(t)}
    jitter = timedelta(minutes=row["schedule"]["jitter"])
    for offset in (0, 1):
        day = (now + timedelta(days=offset)).date()
        for text in row["schedule"]["times"]:
            at = datetime.fromisoformat(f"{day}T{text}").replace(tzinfo=BKK)
            if at + jitter < now:
                continue
            task = new_task(row, at)
            if task["key"] not in known and task["slot"] not in used:
                state["tasks"].append(task)
                known.add(task["key"])


# ----- Auto Agent: times spread over every set together -------------------------------------------

def _manual_times(state, now):
    """Times the manual schedules already hold today and tomorrow, so automatic posts keep clear of them."""
    busy = [datetime.fromisoformat(t["at"]) for t in state["tasks"]
            if not t.get("auto") and not t["test"] and t["stage"] not in legs.TERMINAL]
    for row in state["rows"]:
        if row["active"] and not row["schedule"].get("auto"):
            for offset in (0, 1):
                day = (now + timedelta(days=offset)).date()
                busy += [datetime.fromisoformat(f"{day}T{t}").replace(tzinfo=BKK) for t in row["schedule"]["times"]]
    return busy


def _started(task):
    return task["running"] or task["stage"] != "search" or task["attempts"] or legs.sent(task)


def _pinned(state, row_id):
    """A set's automatic posts already started: they keep their times when the sets change."""
    return [datetime.fromisoformat(t["at"]) for t in state["tasks"]
            if t["row"] == row_id and t.get("auto") and t["stage"] not in legs.TERMINAL and _started(t)]


def _day_count(state, row_id, at):
    day = at.astimezone(BKK).date()
    return sum(1 for t in state["tasks"] if t["row"] == row_id and not t["test"] and t["stage"] != "cancelled"
               and datetime.fromisoformat(t["at"]).astimezone(BKK).date() == day)


def sync_agent(state, now):
    """Keep the timeline's sets equal to the active rows that spread their times automatically.
    A set taken out drops its posts that never started; started ones stay, pinned to their times."""
    agent = state.get("agent") or agent_plan.blank()
    wanted = {r["id"]: len(r["schedule"]["times"]) for r in state["rows"]
              if r["active"] and r["schedule"].get("auto")}
    for entry in list(agent["sets"]):
        if entry["id"] not in wanted:
            agent = agent_plan.drop_set(agent, entry["id"])
            state["tasks"] = [t for t in state["tasks"] if not (
                t["row"] == entry["id"] and t.get("auto") and t["stage"] not in legs.TERMINAL and not _started(t))]
        elif entry["perDay"] != wanted[entry["id"]]:
            agent = agent_plan.resize_set(agent, entry["id"], wanted[entry["id"]])
    have = {s["id"] for s in agent["sets"]}
    for row_id, per_day in wanted.items():
        if row_id not in have:
            agent, _ = agent_plan.add_set(agent, {"id": row_id, "perDay": per_day}, now,
                                          busy=_manual_times(state, now), pinned=_pinned(state, row_id))
    state["agent"] = agent
    return agent


def enqueue_auto(state, now):
    """Plan the next cycle when it is due, and queue every planned post whose cycle has been planned."""
    agent = sync_agent(state, now)
    if not agent["sets"]:
        return []
    due = agent_plan.next_cycle_due(agent)
    if due is not None and due <= now:
        agent = agent_plan.plan_next_cycle(agent, now, _manual_times(state, now))
    rows = {r["id"]: r for r in state["rows"]}
    known = {t["key"] for t in state["tasks"]}
    made = []
    for item, at in agent_plan.open_posts(agent):
        if agent_plan.queue_time(agent, at) > now:
            continue
        agent = agent_plan.mark_done(agent, item["set"], at)
        row = rows.get(item["set"])
        if not row or at + agent_plan.LATE_MAX < now or _day_count(state, row["id"], at) >= MAX_PER_DAY:
            continue        # passed over: too late, or the set already has its 30 clips that day
        task = new_task(row, at, auto=True)
        if task["key"] not in known:
            state["tasks"].append(task)
            known.add(task["key"])
            made.append(task)
    state["agent"] = agent
    return made


# ----- what runs now ------------------------------------------------------------------------------

def accounts_for(task, step):
    """Only the accounts this one step touches are reserved."""
    config = task["config"]
    if step in DESTS:
        return [config["dest"][step]["account"]]
    return {"search": [config["sp"]], "render": [config["ai"]]}.get(step, [])


def busy_keys(state, task, step):
    keys = {f"leg:{task['id']}:{step}"} if step in DESTS else {"row:" + task["row"], "task:" + task["id"]}
    for account in state["accounts"]:
        if account["id"] not in accounts_for(task, step):
            continue
        keys.add(account["id"])
        if account.get("sharedProfile"):
            keys.add("profile:" + str(Path(account["sharedProfile"]).resolve()).lower())
    return keys


def held(state, task, step):
    holds = state["holds"]
    if step in ("search", "creative") and "codex" in holds:
        return True
    return any(a in holds for a in accounts_for(task, step))


def _leg_due(task, leg, row, now):
    if leg.get("running") or leg["state"] in legs.LEG_DONE or leg["state"] == "hold" or leg.get("phoneWait"):
        return False
    if not legs.sendable(task) and leg["state"] != "comment":
        return False        # kept or look-only: nothing goes out until a person says so
    if leg.get("retryAt", 0) > now.timestamp() or not legs.permitted(task, row, leg):
        return False
    return (leg["state"] == "comment" or bool(task.get("go")) or bool(leg.get("forced"))
            or datetime.fromisoformat(task["at"]) <= now)


def due_steps(state, task, row, now):
    """The steps of this task that may start now."""
    if task["stage"] in legs.TERMINAL or not row or task.get("parked"):
        return []
    if task["stage"] == "publish":
        ready = [k for k, leg in task["legs"].items() if _leg_due(task, leg, row, now)]
    else:
        ready = [task["stage"]]
        if (task["running"] or task.get("retryAt", 0) > now.timestamp() or not legs.permitted(task, row)
                or (datetime.fromisoformat(task["start"]) > now and not task.get("go"))):
            ready = []
    return [step for step in ready if not held(state, task, step)]
