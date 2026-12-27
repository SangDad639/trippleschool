"""Auto Agent: one timeline for every set whose times are spread automatically ("เกลี่ยเวลาอัตโนมัติ").

Ported from Triple-Bot ``app/triple_bot_app/shopee_agent_plan.py`` (read only, never imported). The timeline starts
at the first set's start and runs in 24-hour cycles from then, never reset at midnight. A cycle is planned whole
:data:`LEAD` before it opens: every set at work, T clips a day in all, one post every 24 h / T, the sets taking turns
in proportion to their clips. A set added while a cycle runs is fitted into the time left, each post where it is
farthest from the others; from the next cycle on it is planned with the rest. A set taken out keeps the posts already
queued (``done``); the rest of its share is dropped.

Changes from the source: a set is ``{"id", "perDay"}``; times already taken by manual schedules (``busy``) are kept
clear of, so the two never land on the same minute; everything returns copies.
"""
import math
from datetime import datetime, timedelta

CYCLE = timedelta(hours=24)
LEAD = timedelta(hours=1)
LATE_MAX = timedelta(hours=2)
JOIN_MARGIN = timedelta(minutes=30)
GAP = timedelta(minutes=10)         # an automatic post keeps this far from a manual one


def parse_at(raw):
    try:
        at = datetime.fromisoformat(str(raw or ""))
    except ValueError:
        return None
    return at if at.tzinfo is not None else None


def blank():
    return {"sets": [], "startAt": "", "cycle": 0, "plan": []}


def every(total):
    return CYCLE / max(1, total)


def shares_of(sets):
    return [(s["id"], int(s.get("perDay") or 0)) for s in sets if s.get("id") and int(s.get("perDay") or 0) > 0]


def interleave(shares):
    """Whose turn each post of a cycle is (smooth weighted round robin): 3+3 go A B A B A B, 3+1 go A A B A."""
    total = sum(n for _, n in shares)
    credit = {sid: 0 for sid, _ in shares}
    order = []
    for _ in range(total):
        for sid, n in shares:
            credit[sid] += n
        best = max(shares, key=lambda share: credit[share[0]])[0]
        credit[best] -= total
        order.append(best)
    return order


def cycle_start(start, cycle):
    return start + cycle * CYCLE


def cycle_of(start, at):
    return math.floor((at - start) / CYCLE)


def entry(set_id, at, done=False):
    return {"set": set_id, "at": at.replace(microsecond=0).isoformat(), "done": done}


def clear_of(at, busy):
    """``at`` moved later, a little at a time, until no manual post is within :data:`GAP`."""
    for _ in range(12):
        if not any(abs(at - b) < GAP for b in busy):
            return at
        at += GAP
    return at


def planned(start, cycle, shares, busy=()):
    order = interleave(shares)
    base, step = cycle_start(start, cycle), every(len(order))
    return [entry(sid, clear_of(base + j * step, busy)) for j, sid in enumerate(order)]


def plan_of(agent):
    out = []
    for item in agent.get("plan") or []:
        at = parse_at(item.get("at")) if isinstance(item, dict) else None
        if at is not None:
            out.append((dict(item), at))
    return sorted(out, key=lambda pair: pair[1])


def open_posts(agent):
    running = {s.get("id") for s in agent.get("sets") or []}
    return [(e, at) for e, at in plan_of(agent) if not e.get("done") and e.get("set") in running]


def next_cycle_due(agent):
    start = parse_at(agent.get("startAt"))
    return None if start is None else cycle_start(start, int(agent.get("cycle") or 0) + 1) - LEAD


def queue_time(agent, at):
    """When a post's task is queued: its cycle's planning time."""
    start = parse_at(agent["startAt"])
    return cycle_start(start, cycle_of(start, at)) - LEAD


def mark_done(agent, set_id, at):
    plan = [{**e, "done": True} if e.get("set") == set_id and parse_at(e.get("at")) == at else dict(e)
            for e in agent.get("plan") or []]
    return {**agent, "plan": plan}


def plan_next_cycle(agent, now, busy=()):
    """The next cycle planned for every set at work; cycles the program was closed through are passed over whole."""
    start = parse_at(agent.get("startAt"))
    if start is None:
        return dict(agent)
    shares = shares_of(agent.get("sets") or [])
    cycle = int(agent.get("cycle") or 0) + 1
    if not shares:
        while cycle_start(start, cycle + 1) - LEAD <= now:
            cycle += 1
        return {**agent, "cycle": cycle}
    total = sum(n for _, n in shares)
    while cycle_start(start, cycle + 1) - every(total) < now - LATE_MAX:
        cycle += 1
    since = cycle_start(start, cycle) - CYCLE
    running = {sid for sid, _ in shares}
    kept = [dict(e) for e, at in plan_of(agent) if at >= since or (not e.get("done") and e.get("set") in running)]
    fresh = planned(start, cycle, shares, busy)
    return {**agent, "cycle": cycle, "plan": [e for e, _ in sorted(
        ((e, parse_at(e["at"])) for e in kept + fresh), key=lambda p: p[1])]}


def share_left(per_day, now, end):
    left = (end - now) / CYCLE
    if left <= 0:
        return 0
    return max(0, min(per_day, math.floor(per_day * left + 0.5)))


def fit_in(times, end, earliest, count):
    """``count`` new times among ``times`` before ``end``, none before ``earliest``, each farthest from its neighbours."""
    if count <= 0 or earliest >= end:
        return []
    points = sorted({t for t in times if t < end} | {end})
    if points[0] > earliest:
        points.insert(0, earliest)
    placed = []
    for _ in range(count):
        best = None
        around = sorted(points + placed)
        for a, b in zip(around, around[1:]):
            if b <= earliest:
                continue
            at = max(a + (b - a) / 2, earliest).replace(microsecond=0)
            room = min(at - a, b - at)
            if room > timedelta(0) and (best is None or room > best[0]):
                best = (room, at)
        if best is None:
            break
        placed.append(best[1])
    return sorted(placed)


def add_set(agent, new, now, busy=(), pinned=()):
    """``agent`` with set ``new`` at work, and the times it was given in the cycle in hand. ``pinned`` are the set's
    own posts already queued and started: they keep their times and count against its share."""
    sets = [dict(s) for s in agent.get("sets") or [] if s.get("id") != new["id"]] + [dict(new)]
    now = now.replace(microsecond=0)
    start = parse_at(agent.get("startAt"))
    others = [s for s in agent.get("sets") or [] if s.get("id") != new["id"]]
    if start is None or not others:
        start = now
        plan = [e for e in planned(now, 0, shares_of(sets), list(busy) + list(pinned))]
        if pinned:
            plan = _drop_for_pinned(plan, new["id"], pinned)
        return ({**agent, "sets": sets, "startAt": now.isoformat(), "cycle": 0, "plan": plan},
                [parse_at(e["at"]) for e in plan if e["set"] == new["id"]])
    end = cycle_start(start, int(agent.get("cycle") or 0) + 1)
    times = [at for _, at in plan_of(agent)] + list(busy) + list(pinned)
    count = share_left(int(new.get("perDay") or 0), now, end) - sum(1 for p in pinned if now <= p < end)
    fitted = fit_in(times, end, now + JOIN_MARGIN, count)
    plan = [e for e, _ in plan_of(agent)] + [entry(new["id"], at) for at in fitted]
    return {**agent, "sets": sets, "plan": sorted(plan, key=lambda e: e["at"])}, fitted


def _drop_for_pinned(plan, set_id, pinned):
    """The first cycle of a set restarted with posts still queued: one planned post fewer for each of them."""
    extra = len(pinned)
    kept = []
    for e in plan:
        if e["set"] == set_id and extra:
            extra -= 1
            continue
        kept.append(e)
    return kept


def drop_set(agent, set_id):
    sets = [dict(s) for s in agent.get("sets") or [] if s.get("id") != set_id]
    if not sets:
        return blank()
    plan = [dict(e) for e, _ in plan_of(agent) if e.get("set") != set_id or e.get("done")]
    return {**agent, "sets": sets, "plan": plan}


def resize_set(agent, set_id, per_day):
    """A set's clips a day changed: the cycle in hand keeps its times, the next cycle uses the new number."""
    return {**agent, "sets": [{**s, "perDay": per_day} if s.get("id") == set_id else dict(s)
                              for s in agent.get("sets") or []]}
