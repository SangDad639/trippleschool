"""Choose products and get their short links. The browser and the AI are passed in.

Searching and judging (``find``) is apart from making a link (``make_link``), so the Flow (``run``)
and the "สินค้า Shopee" page use the same rules, limits and pauses. Links are remembered per
Shopee user (``LinkMemory``) and the page's results per account and rules (``Previews``)."""
from contextlib import suppress
from datetime import datetime
import hashlib
import json
from pathlib import Path
import random
import threading
import time

import legs
import shopee_api as api
from errors import ServiceError
from product_rules import split_terms, validate_product_rules
from rows import DESTS
from storage import read, write

NOTHING_FOUND_WAIT = 3600
AI_CHECKS = 50          # rule-passing products the AI judges per search (two requests)
LINK_TRIES = 3
REFRESH_AFTER = 600     # results newer than this are not asked for again just because none passed
WALK_GAP = 120          # seconds between two list walks of one account
REFUSED_FOR = 86400     # a product Shopee gave no link for is left alone this long
_ESCALATE = (1, 3, 18)  # 20 minutes, 1 hour, 6 hours when walls keep coming
_RANK = {"payout": "payout", "rate": "rate", "sold": "sold", "low": "price", "high": "price"}
LINK_ELSEWHERE = "ลิงก์ที่ Shopee ให้มาไม่ได้เปิดไปที่สินค้านี้"


class SearchCache:
    """Shopee is asked once; clips made within the hour reuse the answer."""
    def __init__(self, root, ttl=3600, clock=time.time):
        self.folder, self.ttl, self.clock = Path(root) / "search-cache", ttl, clock

    def _file(self, key):
        return self.folder / (hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest() + ".json")

    def get(self, key, newer_than=None):
        try:
            saved = read(self._file(key))
        except (OSError, ValueError):
            return None
        return saved["rows"] if self.clock() - saved["at"] < (newer_than or self.ttl) else None

    def put(self, key, rows):
        self.folder.mkdir(parents=True, exist_ok=True)
        write(self._file(key), dict(at=self.clock(), rows=rows))


class Cooldown:
    """Things to leave alone for a while (a walled account, a refused product), kept across restarts."""
    def __init__(self, root, clock=time.time, name="shopee-cooldown.json"):
        self.path, self.clock = Path(root) / name, clock
        self.lock = threading.RLock()       # workers share the file; Windows cannot replace it mid-read

    def _all(self):
        with self.lock:
            try:
                return read(self.path)
            except (OSError, ValueError):
                return {}

    def remaining(self, key):
        return max(0, int(self._all().get(key, 0) - self.clock()))

    def start(self, key, seconds):
        """Never shortens a pause that is already running."""
        with self.lock:
            saved = self._all()
            write(self.path, {**saved, key: max(saved.get(key, 0), self.clock() + seconds)})

    def wall(self, key, seconds):
        """A pause that grows while Shopee keeps refusing."""
        with self.lock:
            count = self._all().get("walls:" + key, 0)
            if not self.remaining(key):
                self.start(key, seconds * _ESCALATE[min(count, len(_ESCALATE) - 1)])
                write(self.path, {**self._all(), "walls:" + key: count + 1})
            else:
                self.start(key, seconds)

    def calm(self, key):
        with self.lock:
            saved = self._all()
            if saved.pop("walls:" + key, None) is not None:
                write(self.path, saved)


def reason(product, rules, seen=()):
    """Why the rules leave this product out; empty when it qualifies."""
    name = product["name"].casefold()
    checks = (
        (product["url"] in seen, "เคยใช้ในปลายทางนี้ภายในระยะห้ามซ้ำ"),
        (not name or not product["image"], "ข้อมูลชื่อหรือรูปสินค้าไม่ครบ"),
        (any(word.casefold() in name for word in split_terms(rules["avoid"])), "มีคำที่ไม่ต้องการ"),
        (product["price"] is None, "ไม่มีข้อมูลราคา"),
    )
    for failed, why in checks:
        if failed:
            return why
    if rules["min"] is not None and product["price"] < rules["min"]:
        return "ราคาต่ำกว่าที่กำหนด"
    if rules["max"] is not None and product["priceMax"] > rules["max"]:
        return "ราคาสูงกว่าที่กำหนด"
    if product["rate"] is None:
        return "ไม่มีข้อมูลค่าคอม"
    if rules["extra"] and not product["extra"]:
        return "ไม่ใช่สินค้าค่าคอมพิเศษ"
    if product["rate"] < rules["rate"]:
        return "ค่าคอม (%) ต่ำกว่าที่กำหนด"
    if product["payout"] < rules["payout"]:
        return "ค่าคอม (บาท) ต่ำกว่าที่กำหนด"
    return "สินค้าหมด" if product["stock"] == 0 else ""


def rank(products, order):
    key = _RANK[order]
    return sorted(products, key=lambda p: (
        p[key] is None, (p[key] or 0) * (1 if order == "low" else -1), -(p["payout"] or 0), p["url"]))


def _targets(task):
    return {(kind, dest["account"], dest.get("page", "")) for kind in DESTS
            if (dest := task["config"]["dest"][kind])["on"]}


def recent_products(state, task, now):
    """``{product address: days since used}`` in this set, or on a destination this task posts to."""
    used, mine = {}, _targets(task)
    for other in state["tasks"]:
        url = (other.get("product") or {}).get("url")
        look_only = other["test"] and not other["publish"]
        dropped = other["stage"] in ("cancelled", "missed", "review") and not legs.sent(other)
        if other["id"] == task["id"] or not url or look_only or dropped:
            continue
        if other["row"] != task["row"] and not mine & _targets(other):
            continue
        days = max(0, int((now - datetime.fromisoformat(other["at"])).total_seconds() // 86400))
        used[url] = min(used.get(url, days), days)
    return used


def _judge(found, rules, classify, used, held=lambda item: False):
    """Mark every product with why it is out, and return the ones that may be chosen, best first."""
    seen = {url for url, days in used.items() if days < rules["repeat"]}
    anything = validate_product_rules({})
    for item in found:
        item["reason"] = reason(item, rules, seen)
        # The screen re-judges price, commission, words and repeats while the rules are edited;
        # only what no setting can change is fixed here.
        item["immutableReason"] = reason(item, anything)
        if item["url"] in used:
            item["daysSinceLastUse"] = used[item["url"]]
        if held(item):
            item["reason"] = item["immutableReason"] = "Shopee ไม่ออกลิงก์ให้ พักสินค้านี้ 1 วัน"
    ranked = rank([p for p in found if not p["reason"]], rules["order"])
    limit = AI_CHECKS if split_terms(rules["terms"]) else len(ranked)     # no keyword, no AI cost
    checked, rest = ranked[:limit], ranked[limit:]
    for item in rest:
        item["reason"] = "เกินจำนวนที่ให้ AI ตรวจในรอบนี้"
    if not checked:
        return []
    verdicts = classify(checked, rules["terms"])
    for item in checked:
        item["relevance"] = verdicts[item["url"]]
        if not item["relevance"]["matched"]:
            item["reason"] = item["immutableReason"] = "ไม่ตรงคำค้น · " + item["relevance"]["reason"]
    return [p for p in checked if not p["reason"]]


def _trial_order(candidates, pick, rng):
    if pick == "first":
        return candidates
    head = candidates[:3] if pick == "top" else list(candidates)
    rng.shuffle(head)
    return head + candidates[len(head):]


def _link_one(candidates, portal, folder, set_aside, make):
    last = None
    for item in candidates[:LINK_TRIES]:
        try:
            data, suffix = portal.image(item["image"])      # before asking Shopee for a link
            made = make(item)
        except (api.LinkRejected, ValueError) as exc:
            last = item["reason"] = item["immutableReason"] = str(exc)
            set_aside(item)
            continue
        (folder / ("reference" + suffix)).write_bytes(data)
        return {**item, "reference": "reference" + suffix, "linkCheck": made["checked"]}, made["link"]
    raise ServiceError("technical", "เตรียมสินค้าไม่สำเร็จ · " + str(last))


def owner_of(state, sp):
    """The Shopee user signed in on the card: results and links belong to them, not just to the card."""
    return next((a.get("email") for a in state.get("accounts", []) if a["id"] == sp), None)


def find(sp, owner, rules, portal, classify, cache, *, used=None, refused=None, pace=None, shown=None):
    """Search with validated ``rules`` and judge every product, without asking for any link.

    ``{"items", "candidates"}``: every product with its ``reason`` ("" = passes), and the ones that
    pass, best first. ``{"wait", "note", "items"}`` while this account's list walks are spaced.
    ``shown["items"]`` is filled as soon as there is a list, so a caller keeps it on a failure."""
    shown = {} if shown is None else shown
    groups = api.search_pages(split_terms(rules["terms"]), rules["order"], rules["extra"])
    key = [sp, owner, groups]
    rows = cache.get(key)
    candidates = []

    def held(item):
        return bool(refused and refused.remaining(sp + ":" + item["itemId"]))
    for fresh in (rows is None, True):
        if fresh:
            if pace and (soon := pace.remaining(sp)):
                return dict(wait=soon, note="เว้นช่วงการค้นหา Shopee จะค้นต่อเอง", items=shown.get("items", []))
            if pace:
                pace.start(sp, WALK_GAP)
            rows = portal.fetch(groups)
            cache.put(key, rows)
        shown["items"] = api.products(rows, extra=rules["extra"])
        candidates = _judge(shown["items"], rules, classify, used or {}, held)
        if candidates or fresh or cache.get(key, REFRESH_AFTER) is not None:
            break
    return dict(items=shown["items"], candidates=candidates)


def make_link(portal, item, *, memory=None, sp="", owner=None):
    """The short link for exactly this product, never another one.

    ``{"link", "productUrl", "shopId", "itemId", "checked", "at"}``; ``checked`` is ``same`` when
    the link was followed to this shop and item, ``unknown`` when it could not be followed. Raises
    ``api.LinkRejected`` when Shopee gives no link or the link leads to another product."""
    known = memory.get(sp, owner, item) if memory else None
    if known and known["checked"] == "same":
        return known
    link = known["link"] if known else portal.link(item["shopId"], item["itemId"])
    if not api.is_short_link(link):
        raise api.LinkRejected("Shopee ไม่ออกลิงก์ให้สินค้านี้")
    checked, resolve = "unknown", getattr(portal, "resolve", None)
    if resolve:
        try:
            target = resolve(link)
        except Exception:       # offline or Shopee slow: the link stays, marked as not followed
            target = None
        if target and tuple(target) != (item["shopId"], item["itemId"]):
            if memory and known:
                memory.forget(sp, owner, item)
            raise api.LinkRejected(LINK_ELSEWHERE)
        checked = "same" if target else "unknown"
    made = dict(link=link, productUrl=api.product_url(item["shopId"], item["itemId"]), shopId=item["shopId"],
                itemId=item["itemId"], checked=checked, at=time.time())
    if memory:
        memory.put(sp, owner, item, made)
    return made


def run(task, state, folder, portal, classify, cache, *, now, rng=random, refused=None, pace=None, links=None):
    """``{"product", "affiliate"}``, or ``{"wait", "note"}``; ``empty`` marks that nothing qualified.
    The link is made here, before any later step can spend a clip quota on the product."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rules = validate_product_rules(task["config"]["productRules"])
    selection = folder / "selection.json"
    sp = task["config"]["sp"]
    owner = owner_of(state, sp)
    fingerprint = hashlib.sha256(json.dumps([sp, owner, rules], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if selection.exists() and (saved := read(selection))["fingerprint"] == fingerprint:
        return dict(product=saved["product"], affiliate=saved["affiliate"])
    preview = dict(updatedAt=now.isoformat(), items=[], message="")
    try:
        found = find(sp, owner, rules, portal, classify, cache, used=recent_products(state, task, now),
                     refused=refused, pace=pace, shown=preview)
        if "wait" in found:
            return dict(wait=found["wait"], note=found["note"])
        candidates = found["candidates"]
        if not candidates:
            preview["message"] = "ยังไม่มีสินค้าผ่านกฎสินค้า"
            return dict(wait=NOTHING_FOUND_WAIT, empty=True,
                        note="ยังไม่มีสินค้าผ่านกฎสินค้า จะค้นใหม่ในอีก 1 ชั่วโมง ดูเหตุผลที่ผลค้นหา")

        def set_aside(item):
            if refused:
                refused.start(sp + ":" + item["itemId"], REFUSED_FOR)

        def make(item):
            return make_link(portal, item, memory=links, sp=sp, owner=owner)
        product, link = _link_one(_trial_order(candidates, rules["pick"], rng), portal, folder, set_aside, make)
        write(selection, dict(fingerprint=fingerprint, product=product, affiliate=link))
        preview.update(selectedUrl=product["url"], message="เลือกสินค้าและสร้างลิงก์แล้ว")
        return dict(product=product, affiliate=link)
    finally:
        if preview["items"] or preview["message"]:      # keep the last good list when nothing came back
            with suppress(OSError):     # a locked preview must not hide what really happened
                write(folder / "product-preview.json", preview)


# ----- what the "สินค้า Shopee" page keeps -------------------------------------------------------

_GUARD = threading.Lock()
_LOCKS = {}
_SHOWN = ("url", "shopId", "itemId", "name", "image", "shop", "price", "priceMax", "rate", "payout",
          "sold", "rating", "stock", "extra", "reason", "daysSinceLastUse")


def _lock(path):
    """One lock per file for every object that opens it, so two threads never write it at once."""
    with _GUARD:
        return _LOCKS.setdefault(str(Path(path).resolve()).lower(), threading.RLock())


def _digest(value, size):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:size]


class _Saved:
    def __init__(self, path):
        self.path, self.lock = Path(path), _lock(path)

    def load(self):
        with self.lock:
            try:
                data = read(self.path)
            except (OSError, ValueError):
                return {}
            return data if isinstance(data, dict) else {}


class LinkMemory(_Saved):
    """Short links already made, per Shopee user and product. A link is never used for another user."""
    KEEP = 2000

    def __init__(self, root):
        super().__init__(Path(root) / "product-links.json")

    @staticmethod
    def key(sp, owner, item):
        return "|".join((sp, owner or "", str(item["shopId"]), str(item["itemId"])))

    def get(self, sp, owner, item):
        found = self.load().get(self.key(sp, owner, item))
        ok = (isinstance(found, dict) and api.is_short_link(found.get("link"))
              and found.get("checked") in ("same", "unknown"))
        return found if ok else None

    def put(self, sp, owner, item, made):
        with self.lock:
            saved = {**self.load(), self.key(sp, owner, item): made}
            if len(saved) > self.KEEP:
                newest = sorted(saved.items(), key=lambda pair: pair[1].get("at", 0), reverse=True)
                saved = dict(newest[:self.KEEP])
            write(self.path, saved)

    def forget(self, sp, owner, item):
        with self.lock:
            saved = self.load()
            if saved.pop(self.key(sp, owner, item), None) is not None:
                write(self.path, saved)


def preview_key(sp, owner, rules):
    return _digest([sp, owner, rules], 24)


def result_id(key, item):
    return _digest([key, item["shopId"], item["itemId"]], 32)


class Previews(_Saved):
    """The page's search results, one set per account, Shopee user and rules. Looking is not using:
    nothing here counts toward the repeat rule, which reads only the queue's own tasks."""
    KEEP, MAX_ITEMS, GIVE_UP = 12, 300, 5

    def __init__(self, root):
        super().__init__(Path(root) / "product-previews.json")

    def put(self, sp, owner, rules, found, *, at, simulated=False):
        key = preview_key(sp, owner, rules)
        place = {item["url"]: n for n, item in enumerate(found["candidates"])}
        items = []
        for item in found["items"]:
            shown = {k: item.get(k) for k in _SHOWN}
            shown.update(id=result_id(key, item), rank=place.get(item["url"]))
            if isinstance(item.get("relevance"), dict):
                shown["relevance"] = {k: item["relevance"].get(k) for k in ("matched", "reason")}
            items.append(shown)
        items.sort(key=lambda shown: (shown["rank"] is None, shown["rank"] or 0))
        preview = dict(key=key, account=sp, owner=owner, rules=rules, updatedAt=at, simulated=simulated,
                       passed=len(found["candidates"]), total=len(items), items=items[:self.MAX_ITEMS])
        with self.lock:
            data = self.load()
            kept = {**data.get("previews", {}), key: preview}
            newest = sorted(kept.values(), key=lambda p: p["updatedAt"], reverse=True)[:self.KEEP]
            write(self.path, {**data, "previews": {p["key"]: p for p in newest}})
        return preview

    def get(self, key):
        return self.load().get("previews", {}).get(key)

    def find(self, result):
        """``(preview, item)`` for a result id this server issued, else ``(None, None)``."""
        for preview in self.load().get("previews", {}).values():
            for item in preview["items"]:
                if item["id"] == result:
                    return preview, item
        return None, None

    def summaries(self):
        found = sorted(self.load().get("previews", {}).values(), key=lambda p: p["updatedAt"], reverse=True)
        return [{k: v for k, v in p.items() if k != "items"} for p in found]

    def failed(self, sp, signed_in_at):
        """Count one technical failure of a search with this account; the count so far."""
        with self.lock:
            data = self.load()
            last = data.get("failures", {}).get(sp, {})
            count = last.get("count", 0) + 1 if last.get("signedInAt") == signed_in_at else 1
            failures = {**data.get("failures", {}), sp: dict(count=count, signedInAt=signed_in_at)}
            write(self.path, {**data, "failures": failures})
            return count

    def given_up(self, sp, signed_in_at):
        """True after GIVE_UP failures in a row, until the account is signed in again."""
        last = self.load().get("failures", {}).get(sp, {})
        return last.get("count", 0) >= self.GIVE_UP and last.get("signedInAt") == signed_in_at

    def succeeded(self, sp):
        with self.lock:
            data = self.load()
            failures = dict(data.get("failures", {}))
            if failures.pop(sp, None) is not None:
                write(self.path, {**data, "failures": failures})
