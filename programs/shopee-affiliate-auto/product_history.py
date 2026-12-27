"""Which product went where. Read from the queue's own tasks, never from what the page only looked at.

Two rules use it: a set does not use a product again for ``repeat`` days, and one Page, channel or phone does not
get it again for ``repeatDest`` days, whatever set or account it comes from. For the screen, only a destination with
a receipt counts as posted. ``Claims`` covers the minutes between choosing a product and saving it on the task, so
two sets searching at the same time never take the same product to the same place."""
from datetime import datetime, timedelta
from pathlib import Path

import legs
import shopee_api as api
from product_store import Saved
from rows import DESTS
from storage import write

LIVE_DAYS = 85          # the live queue drops finished work after 90 days (history.py); older work is read back
PAGE = 200
DEST_NAMES = {"fb": "Facebook Reels", "yt": "YouTube Shorts", "ph": "Shopee Video"}


# ----- places ---------------------------------------------------------------------------------------

def _accounts(state):
    return {a["id"]: a for a in [*(state.get("removedAccounts") or []), *(state.get("accounts") or [])]}


def _place(kind, dest, accounts):
    """The Page, channel or phone itself; "" when only the account is known (old data)."""
    if kind == "ph":
        return dest.get("account") or ""
    if kind == "fb":
        return dest.get("page") or ""
    channels = [c.get("id") for c in accounts.get(dest.get("account"), {}).get("channels") or [] if c.get("id")]
    return dest.get("channel") or (channels[0] if len(channels) == 1 else "")


def targets(task, accounts, *, used_only=False):
    """``[(kind, account, place)]`` this task posts to; one with nothing chosen yet (a phone) is no place.
    ``used_only`` leaves out destinations that ended without sending anything: the product never reached them."""
    found = []
    for kind in DESTS:
        dest = (task["config"]["dest"].get(kind) or {})
        leg = (task.get("legs") or {}).get(kind)
        if not dest.get("on") or (used_only and leg and _ended_unsent(leg)):
            continue
        account, place = dest.get("account") or "", _place(kind, dest, accounts)
        if account or place:
            found.append((kind, account, place))
    return found


def _ended_unsent(leg):
    return leg.get("state") in ("failed", "missed") and not (leg.get("receipt") or leg.get("submitted"))


def same_place(one, other):
    """The same Page, channel or phone. When one side does not say which, the same account is enough."""
    if one[0] != other[0]:
        return False
    return one[2] == other[2] if one[2] and other[2] else one[1] == other[1]


def _meet(mine, theirs):
    return any(same_place(a, b) for a in mine for b in theirs)


# ----- use ------------------------------------------------------------------------------------------

def url_of(product):
    product = product or {}
    if product.get("url"):
        return product["url"]
    ids = str(product.get("shopId") or ""), str(product.get("itemId") or "")
    return api.product_url(*ids) if all(ids) else ""


def counts(task):
    """Is the product of this task used, or about to be? Looking only, and work dropped before anything was sent,
    leave the product free. A stopped job a person can still go on with keeps it: it would post this very product."""
    if not url_of(task.get("product")):
        return False
    if legs.sent(task):
        return True
    if legs.intent_of(task) == "preview" or task["stage"] in ("cancelled", "missed"):
        return False
    return task["stage"] != "review" or bool(task.get("stopped") and not task.get("slim"))


def last_use(task):
    """When the product was used: its planned time, or the real post when that came later."""
    times = [task["at"], *(leg["postedAt"] for leg in (task.get("legs") or {}).values() if leg.get("postedAt"))]
    return max(datetime.fromisoformat(t) for t in times)


def recent(state, task, now):
    """``{product address: {"set": days or None, "there": days or None}}`` since the last use in this task's set,
    and on a Page, channel or phone this task posts to."""
    accounts, found = _accounts(state), {}
    mine = targets(task, accounts)
    for other in state["tasks"]:
        if other["id"] == task["id"] or not counts(other):
            continue
        in_set = bool(task["row"]) and other["row"] == task["row"]
        there = _meet(mine, targets(other, accounts, used_only=True))
        if not in_set and not there:
            continue
        days = max(0, (now - last_use(other)).days)
        known = found.setdefault(url_of(other["product"]), {"set": None, "there": None})
        for key, hit in (("set", in_set), ("there", there)):
            if hit:
                known[key] = days if known[key] is None else min(known[key], days)
    return found


def with_older(engine, state, now, days):
    """``state`` with the finished work the live queue has already dropped, when a rule looks back that far."""
    history = getattr(engine, "history", None)
    if days <= LIVE_DAYS or history is None:
        return state
    known, older = {t["id"] for t in state["tasks"]}, []
    cursor, oldest = ((now - timedelta(days=LIVE_DAYS)).isoformat(), ""), (now - timedelta(days=days)).isoformat()
    while cursor:
        with engine.lock:       # page by page, so a long history never holds up the queue
            read = history.page(cursor, PAGE)
        older += [t for t in read if t["id"] not in known and t["at"] >= oldest]
        known.update(t["id"] for t in read)
        cursor = _key(read[-1]) if len(read) == PAGE and read[-1]["at"] >= oldest else None
    return {**state, "tasks": [*older, *state["tasks"]]}


def _key(task):
    """Where a task stands in "newest first"; also the cursor ``History.page`` takes."""
    return task["at"], task["id"]


# ----- two searches at the same time ----------------------------------------------------------------

class Claims(Saved):
    """One claim per task: "this product goes to these places". It only has to outlive a search that started before
    the claiming task saved its product, so an hour is plenty; after that the queue's own tasks say the same."""
    LIFE = 3600

    def __init__(self, root):
        super().__init__(Path(root) / "product-claims.json")

    def take(self, task, url, state, now, days, *, hold=True):
        """False when another task holds this product for the same set or place. ``days`` is the task's own
        ``(repeat in the set, repeat on the destination)``; 0 means it may repeat. ``hold=False`` only asks."""
        dropped = {t["id"] for t in state["tasks"] if t["stage"] in ("cancelled", "missed", "review")
                   and not legs.sent(t)}
        mine, stamp = [list(t) for t in targets(task, _accounts(state))], now.timestamp()
        with self.lock:
            live = {k: c for k, c in self.load().items()
                    if abs(stamp - c.get("at", 0)) < self.LIFE and k not in dropped}
            for key, claim in live.items():
                if key == task["id"] or claim["url"] != url:
                    continue
                same_set = days[0] and task["row"] and claim["row"] == task["row"]
                if same_set or (days[1] and _meet(mine, claim["places"])):
                    return False
            if hold:
                write(self.path, {**live, task["id"]: dict(url=url, row=task["row"], places=mine, at=stamp)})
            return True

    def release(self, task_id):
        with self.lock:
            saved = self.load()
            if saved.pop(task_id, None) is not None:
                write(self.path, saved)


# ----- for the screen -------------------------------------------------------------------------------

def _outcome(task, leg):
    """``(result, words)`` of one destination. Posted needs the service's own receipt, never only a state."""
    if leg.get("receipt"):
        return "posted", "โพสต์แล้ว"
    state = leg.get("state")
    if state == "draft" and leg.get("draftReceipt"):
        return "draft", "บันทึกแบบร่างแล้ว ยังไม่โพสต์"
    if state == "check" or leg.get("submitted"):
        return "unclear", "รอตรวจสอบ ยังยืนยันไม่ได้ว่าโพสต์ขึ้น"
    if state in ("done", "draft"):
        return "unclear", "ไม่มีหลักฐานยืนยัน"
    if state in ("failed", "missed"):
        return state, "โพสต์ไม่สำเร็จ" if state == "failed" else "เลยเวลา ไม่ได้โพสต์"
    if task["stage"] == "cancelled":
        return "cancelled", "หยุดก่อนโพสต์"
    if task["stage"] == "review":
        return "stopped", "หยุดรอให้ตรวจ ยังไม่โพสต์"
    if legs.intent_of(task) == "hold":
        return "waiting", "เก็บคลิปไว้ ยังไม่ส่ง"
    return "waiting", "อยู่ในคิว ยังไม่โพสต์"


def _dest_name(kind, dest, accounts):
    account = accounts.get(dest.get("account"), {})
    listed = account.get("pages" if kind == "fb" else "channels") or []
    place = _place(kind, dest, accounts) if kind != "ph" else ""
    name = next((p.get("name") for p in listed if p.get("id") == place), "") if place else ""
    return name or account.get("name") or "บัญชีที่ลบไปแล้ว"


def entry(task, state):
    """One use of a product, with the result on each destination."""
    accounts, product = _accounts(state), task["product"]
    row = next((r for r in state.get("rows") or [] if r["id"] == task["row"]), None)
    places = []
    for kind in DESTS:
        dest, leg = task["config"]["dest"].get(kind) or {}, (task.get("legs") or {}).get(kind)
        if not dest.get("on") or leg is None:
            continue
        result, words = _outcome(task, leg)
        places.append(dict(kind=kind, name=_dest_name(kind, dest, accounts), result=result, text=words,
                           at=leg.get("postedAt") or "", url=leg.get("url") if leg.get("receipt") else ""))
    named = (row or {}).get("name") or task.get("name") or "ชุดที่ไม่มีชื่อ"
    return dict(id=task["id"], at=task["at"], row=task["row"], counts=counts(task), places=places,
                set="เพิ่มเองที่คิวโพสต์" if task.get("kind") == "manual" else named,
                shopId=str(product.get("shopId") or ""), itemId=str(product.get("itemId") or ""),
                name=str(product.get("name") or "")[:300], shop=str(product.get("shop") or "")[:80],
                image=product.get("image") or "", url=url_of(product))


def _shown(task, row, words):
    product = task.get("product") or {}
    if not url_of(product) or (legs.intent_of(task) == "preview" and not legs.sent(task)):
        return False
    text = f"{product.get('name') or ''} {product.get('shop') or ''}".casefold()
    ids = (str(product.get("itemId") or ""), str(product.get("shopId") or ""))
    return (not row or task["row"] == row) and all(w in text or w in ids for w in words)


def page(engine, state, *, row="", text="", before="", limit=40):
    """``{"items", "next"}``: uses of products, newest first. ``next`` ("time|id") goes back in as ``before``."""
    words, start = text.casefold().split(), tuple(before.split("|", 1)) if before else ()
    known = {t["id"] for t in state["tasks"]}
    found = [t for t in state["tasks"] if (not start or _key(t) < start) and _shown(t, row, words)]
    history, edge = getattr(engine, "history", None), ((engine.clock() - timedelta(days=LIVE_DAYS)).isoformat(), "")
    cursor = min(start, edge) if start else edge        # the live queue still has everything newer
    while history is not None and cursor and len(found) <= limit:
        with engine.lock:
            old = history.page(cursor, PAGE, row)
        found += [t for t in old if t["id"] not in known and _shown(t, row, words)]
        known.update(t["id"] for t in old)
        cursor = _key(old[-1]) if len(old) == PAGE else None
    found = sorted(found, key=_key, reverse=True)
    shown = found[:limit]
    return dict(items=[entry(t, state) for t in shown], next="|".join(_key(shown[-1])) if len(found) > limit else "")


def latest(state, urls):
    """``{product address: its newest use}`` for these addresses over the live queue, for the product cards."""
    found = {}
    for task in state["tasks"]:
        url = url_of(task.get("product"))
        if url in urls and counts(task) and (url not in found or task["at"] > found[url]["at"]):
            found[url] = task
    return {url: entry(task, state) for url, task in found.items()}
