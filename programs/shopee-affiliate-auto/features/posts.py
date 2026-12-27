"""Post history: what went out, what did not, and what a person still has to look at.

  GET /api/history?cursor=&q=&dest=&state=&row=   newest first, a page at a time
  GET /api/history-item?id=<task>                 the whole record, also of work already moved out of the live state

Reads the live state and the history table (history.py) as one list. Nothing here changes anything.
"""
import heapq
import json

from rows import DESTS

PAGE = 40
SCAN = 4000             # finished jobs looked at for one page of a search
_HEAVY = ("styleSet", "templatePin", "candidates")
# What each filter on the page means, by the state of a destination.
STATES = {"posted": {"done", "comment"}, "failed": {"failed"}, "check": {"check"}, "missed": {"missed"},
          "draft": {"draft"}}


def _live(state, row):
    """Jobs of the live state that ended, or already reached a destination, newest first."""
    found = [t for t in state["tasks"] if (not row or t["row"] == row) and (t["stage"] in (
        "done", "partial", "missed", "check", "drafted", "cancelled") or t.get("stopped") or any(
        leg.get("receipt") for leg in t["legs"].values()))]
    return sorted(found, key=lambda t: (t["at"], t["id"]), reverse=True)


def _older(history, cursor, row, lock):
    """Every finished job of the table, read in pieces."""
    while True:
        with lock:
            piece = history.page(cursor, 200, row)
        yield from piece
        if len(piece) < 200:
            return
        cursor = (piece[-1]["at"], piece[-1]["id"])


def _wanted(task, text, dest, wanted):
    product = task.get("product") or {}
    if text and text not in f"{product.get('name', '')} {product.get('shop', '')} {task.get('name', '')}".lower():
        return False
    legs = {k: leg["state"] for k, leg in task["legs"].items() if not dest or k == dest}
    if dest and not legs:
        return False
    if wanted == "stopped":
        return bool(task.get("stopped"))
    return wanted not in STATES or bool(STATES[wanted] & set(legs.values()))


def _public(task):
    keep = ("id", "row", "name", "at", "stage", "test", "intent", "kind", "auto", "stopped", "affiliate", "error", "slim")
    product = task.get("product") or {}
    video = task.get("video") if isinstance(task.get("video"), dict) else {}
    legs = {k: {f: leg[f] for f in ("state", "url", "receipt", "note", "postedAt", "attempts", "link", "review") if f in leg}
            for k, leg in task["legs"].items()}
    dest = (task.get("config") or {}).get("dest") or {}
    targets = {k: {f: dest[k].get(f, "") for f in ("account", "page", "channel")} for k in DESTS if k in legs and k in dest}
    return {**{k: task[k] for k in keep if k in task}, "legs": legs, "targets": targets,
            "product": {k: product[k] for k in ("name", "image", "shop", "price", "rate", "payout") if k in product},
            "seconds": video.get("seconds") or 0, "clip": bool(video) and video.get("status") != "deleted"}


def _cursor(raw):
    at, _, ident = str(raw or "").partition("|")
    return (at, ident) if at and ident else None


def listing(server, cursor=None, text="", dest="", wanted="", row="", limit=PAGE):
    engine = server.engine
    state = engine.snapshot()
    live = _live(state, row)
    known = {t["id"] for t in state["tasks"]}
    after = [t for t in live if cursor is None or (t["at"], t["id"]) < cursor]
    older = (t for t in _older(engine.history, cursor, row, engine.lock) if t["id"] not in known)
    found, looked, last = [], 0, None
    for task in heapq.merge(after, older, key=lambda t: (t["at"], t["id"]), reverse=True):
        if len(found) >= limit or looked >= SCAN:
            return dict(items=found, cursor="|".join(last))
        looked, last = looked + 1, (task["at"], task["id"])
        if _wanted(task, text, dest, wanted):
            found.append(_public(task))
    return dict(items=found, cursor="")


def page(handler, query):
    first = lambda key: (query.get(key) or [""])[0].strip()[:200]       # noqa: E731
    dest = first("dest") if first("dest") in DESTS else ""
    return handler.reply(listing(handler.server, _cursor(first("cursor")), first("q").lower(), dest, first("state"), first("row")))


def one(handler, query):
    engine, ident = handler.server.engine, (query.get("id") or [""])[0]
    with engine.lock:
        live = next((t for t in engine.get("state")["tasks"] if t["id"] == ident), None)
        saved = engine.history.full(ident) if not live or live.get("slim") else None
    if not live and not saved:
        return handler.reply({"error": "ไม่พบงานนี้"}, 404)
    # The live record knows what happened since; the saved one has the script and captions.
    task = {**(saved or {}), **{k: v for k, v in (live or {}).items() if k not in ("config", "product") or not saved}}
    task = json.loads(json.dumps({k: v for k, v in task.items() if k not in _HEAVY}))
    return handler.reply(dict(task=dict(task, slim=False)))


ACTIONS = {}
GETS = {"/api/history": page, "/api/history-item": one}
