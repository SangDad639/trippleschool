"""Choose products and get their short links. The browser and the AI are passed in.

Searching and judging (``find``) is apart from making a link (``make_link``), so the Flow (``run``)
and the "สินค้า Shopee" page use the same rules, limits and pauses. Links are remembered per
Shopee user (``LinkMemory``) and the page's results per account and rules (``Previews``).

What rules a product out is in product_judge.py, the blacklist in product_lists.py, and what was used where in
product_history.py. A task gets a product only together with a short link that was followed to that very product."""
from contextlib import suppress
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import random
import threading
import time

import product_history
from product_judge import leave_out, rank, reason, removed, scores, verdict     # reason, rank: also used from here
from product_rules import repeat_days, setting, split_terms, validate_product_rules
from product_store import Saved
import shopee_api as api
from errors import ServiceError
from storage import read, write

NOTHING_FOUND_WAIT = 3600
AI_CHECKS = 50          # rule-passing products the AI judges per search (two requests)
LINK_TRIES = 3
REFRESH_AFTER = 600     # results newer than this are not asked for again just because none passed
WALK_GAP = 120          # seconds between two list walks of one account
REFUSED_FOR = 86400     # a product Shopee gave no link for is left alone this long
_ESCALATE = (1, 3, 18)  # 20 minutes, 1 hour, 6 hours when walls keep coming
LINK_WAITS = (300, 900, 1800)       # seconds between looks at a link that could not be followed yet
LINK_ELSEWHERE = "ลิงก์ที่ Shopee ให้มาไม่ได้เปิดไปที่สินค้านี้"
NOT_PROVEN = "ได้ลิงก์ Affiliate แล้ว แต่ยังเปิดตรวจไม่ได้ว่าไปสินค้าเดียวกัน จะตรวจใหม่เอง"
NEVER_PROVEN = ("เปิดตรวจลิงก์ Affiliate ไม่สำเร็จ จึงหยุดงานนี้ "
                "ไม่ใช้ลิงก์ที่ยังไม่ยืนยันและไม่ใช้ลิงก์สินค้าธรรมดาแทน "
                "กดทำต่อเพื่อตรวจใหม่")
CLAIMED = "อีกชุดกำลังใช้สินค้านี้กับชุดหรือปลายทางเดียวกัน"


class SearchCache:
    """Shopee is asked once; clips made within the hour reuse the answer."""
    KEEP = 86400        # seconds; far longer than any answer is used, then its file goes

    def __init__(self, root, ttl=3600, clock=time.time):
        self.folder, self.ttl, self.clock = Path(root) / "search-cache", ttl, clock

    def _file(self, key):
        return self.folder / (hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest() + ".json")

    def get(self, key, newer_than=None):
        return self.dated(key, newer_than)[0]

    def dated(self, key, newer_than=None):
        try:
            saved = read(self._file(key))
        except (OSError, ValueError):
            return None, 0
        age = self.clock() - saved["at"]
        return (saved["rows"], age) if 0 <= age < (newer_than or self.ttl) else (None, 0)

    def put(self, key, rows):
        self.folder.mkdir(parents=True, exist_ok=True)
        write(self._file(key), dict(at=self.clock(), rows=rows))
        for old in self.folder.glob("*.json"):
            with suppress(OSError):         # another search may be reading or removing it
                if time.time() - old.stat().st_mtime > self.KEEP:
                    old.unlink()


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

    def window(self, keys, saved=None):
        """Use the longest unexpired timer, including old per-card entries."""
        saved = self._all() if saved is None else saved
        key = max(keys, key=lambda k: saved.get(k, 0))
        until = saved.get(key, 0)
        return max(0, math.ceil(until - self.clock())), until, saved.get("cause:" + key, "")

    def remaining(self, key):
        return self.window([key])[0]

    def start(self, key, seconds, *, peers=()):
        """Never shortens a pause that is already running."""
        with self.lock:
            saved = self._all()
            until = self.clock() + seconds
            for k in (key, *peers):
                saved[k] = max(saved.get(k, 0), until)
            write(self.path, saved)

    def wall(self, key, seconds, *, peers=(), cause="", escalate=True):
        """One refusal per window. A second check cannot move a running deadline."""
        with self.lock:
            saved, keys = self._all(), (key, *peers)
            remaining, _, _ = self.window(keys, saved)
            if remaining:
                return remaining
            count = max(saved.get("walls:" + k, 0) for k in keys)
            delay = seconds * (_ESCALATE[min(count, len(_ESCALATE) - 1)] if escalate else 1)
            until = self.clock() + delay
            for k in keys:
                saved[k] = until
                saved["cause:" + k] = cause
                if escalate:
                    saved["walls:" + k] = count + 1
            write(self.path, saved)
            return delay

    def verification_window(self, keys, saved, base):
        """Only the extra local delay on a repeated refusal can be released manually."""
        left, until, cause = self.window(keys, saved)
        if not left or cause not in ("search/antibot", "link/antibot"):
            return 0
        for key in keys:
            if saved.get("manualUntil:" + key, 0) > self.clock():
                return 0
            if saved.get(key, 0) <= self.clock():
                continue
            count = saved.get("walls:" + key, 0)
            if (count < 2 or saved[key] != until or saved.get("cause:" + key) != cause
                    or left > base * (_ESCALATE[min(count, len(_ESCALATE))-1] - 1)):
                return 0
        return until

    def retry_verification(self, keys, base, expected):
        """Consume a single explicit retry, leaving other cooldowns and refusal counts intact."""
        with self.lock:
            saved = self._all()
            until = self.verification_window(keys, saved, base)
            if not until or until != expected:
                raise ValueError("สถานะการพักเปลี่ยนแล้ว กรุณาตรวจเวลาที่หน้าบัญชีอีกครั้ง")
            for key in keys:
                saved["manualUntil:" + key] = until
                if saved.get(key) == until:
                    saved.pop(key)
                    saved.pop("cause:" + key, None)
            write(self.path, saved)

    def calm(self, key, *, peers=()):
        with self.lock:
            saved = self._all()
            keys = (key, *peers)
            if self.window(keys, saved)[0]:
                return
            if any("walls:" + k in saved or "cause:" + k in saved for k in keys):
                for k in keys:
                    saved.pop("walls:" + k, None)
                    saved.pop("cause:" + k, None)
                write(self.path, saved)


def recent_products(state, task, now):
    """``{product address: days since used}`` in this set, or on a destination this task posts to."""
    return {url: min(d for d in days.values() if d is not None)
            for url, days in product_history.recent(state, task, now).items()}


def _too_soon(days, rules):
    """``(code, why)`` when this product was used too recently in the set or on the destination."""
    for code, place, used, limit in zip(("repeatSet", "repeatDest"), ("ชุดนี้", "ปลายทางเดียวกัน"),
                                        (days["set"], days["there"]), repeat_days(rules)):
        if used is not None and used < limit:
            return code, f"{place}ใช้ไปแล้ว{f'เมื่อ {used} วันก่อน' if used else 'วันนี้'} · ห้ามซ้ำ {limit} วัน"
    return None


def _never_used():
    return {"set": None, "there": None}


def _judge(found, rules, classify, used, held=lambda item: False, blocked=lambda item: None):
    """Mark every product with why it is out, and return the ones that may be chosen, best first."""
    anything = validate_product_rules({})
    for item in found:
        days = used.get(item["url"]) or _never_used()
        leave_out(item, *(blocked(item) or _too_soon(days, rules) or verdict(item, rules)))
        # The screen re-judges price, commission, words, the blacklist and repeats while the rules are edited;
        # only what no setting can change is fixed here.
        item["immutableRule"], item["immutableReason"] = verdict(item, anything)
        if item["url"] in used:
            item.update(daysInSet=days["set"], daysThere=days["there"],
                        daysSinceLastUse=min(d for d in days.values() if d is not None))
        if held(item) and not blocked(item):
            leave_out(item, "held", "Shopee ไม่ออกลิงก์ให้ พักสินค้านี้ 1 วัน")
            item["immutableRule"], item["immutableReason"] = item["rule"], item["reason"]
    ranked = rank([p for p in found if not p["reason"]], rules["order"])
    limit = AI_CHECKS if split_terms(rules["terms"]) else len(ranked)     # no keyword, no AI cost
    checked, rest = ranked[:limit], ranked[limit:]
    for item in rest:
        leave_out(item, "aiLimit", "เกินจำนวนที่ให้ AI ตรวจในรอบนี้")
    if not checked:
        return []
    verdicts = classify(checked, rules["terms"])
    for item in checked:
        item["relevance"] = verdicts[item["url"]]
        if not item["relevance"]["matched"]:
            leave_out(item, "terms", "ไม่ตรงคำค้น · " + item["relevance"]["reason"])
            item["immutableRule"], item["immutableReason"] = item["rule"], item["reason"]
    passed = rank([p for p in checked if not p["reason"]], rules["order"])
    if rules["order"] == "balanced":        # its points compare the products that are left
        points = scores(passed)
        for item in passed:
            item["score"] = points[item["url"]]
    return passed


def _trial_order(candidates, pick, rng):
    if pick == "first":
        return candidates
    head = candidates[:3] if pick == "top" else list(candidates)
    rng.shuffle(head)
    return head + candidates[len(head):]


def owner_of(state, sp):
    """The Shopee user signed in on the card: results and links belong to them, not just to the card."""
    return next((a.get("email") for a in state.get("accounts", []) if a["id"] == sp), None)


def find(sp, owner, rules, portal, classify, cache, *, used=None, refused=None, pace=None, shown=None, blocked=None):
    """Search with validated ``rules`` and judge every product, without asking for any link. ``used`` is
    ``product_history.recent``'s answer and ``blocked`` a ``Blacklist().checker()``.

    ``{"items", "candidates"}``: every product with its ``reason`` ("" = passes), and the ones that
    pass, best first. ``{"wait", "note", "items"}`` while this account's list walks are spaced.
    ``shown["items"]`` is filled as soon as there is a list, so a caller keeps it on a failure."""
    shown = {} if shown is None else shown
    groups = api.search_pages(split_terms(rules["terms"]), rules["order"], rules["extra"],
                              setting(rules, "categories"))
    key = [sp, owner, groups]
    rows, age = cache.dated(key) if isinstance(cache, SearchCache) else (cache.get(key), 0)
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
            age = 0
            cache.put(key, rows)
        shown["items"] = api.products(rows, extra=rules["extra"])
        candidates = _judge(shown["items"], rules, classify, used or {}, held, blocked or (lambda item: None))
        if candidates or fresh or cache.get(key, REFRESH_AFTER) is not None:
            break
    return dict(items=shown["items"], candidates=candidates, listingAge=age)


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
        except (api.ShopeeBusy, ServiceError):
            raise  # a service hold must stop the batch, not just skip this URL
        except Exception:       # offline or Shopee slow: the link stays, marked as not followed
            target = None
        if target and tuple(target) != (item["shopId"], item["itemId"]):
            if hasattr(portal, "link_checked"):
                portal.link_checked("different")
            if memory and known:
                memory.forget(sp, owner, item)
            raise api.LinkRejected(LINK_ELSEWHERE)
        checked = "same" if target else "unknown"
    if hasattr(portal, "link_checked"):
        portal.link_checked(checked)
    made = dict(link=link, productUrl=api.product_url(item["shopId"], item["itemId"]), shopId=item["shopId"],
                itemId=item["itemId"], checked=checked, at=time.time())
    if memory:
        memory.put(sp, owner, item, made)
    return made


class _Blocked(Exception):
    """The product went on the blacklist while its link was being made. Its args: the rule's code and why."""


class _Choice:
    """One task's product and link: chosen once, proven, and kept in the task's own folder."""

    def __init__(self, task, state, folder, portal, now, rules, *, used, refused, links, blocked, claims):
        self.task, self.state, self.folder, self.portal, self.now, self.rules = task, state, folder, portal, now, rules
        self.used, self.refused, self.links, self.blocked, self.claims = used, refused, links, blocked, claims
        self.sp = task["config"]["sp"]
        self.owner = owner_of(state, self.sp)
        self.selection, self.unproven = folder / "selection.json", folder / "unproven-link.json"
        self.fingerprint = hashlib.sha256(json.dumps(
            [self.sp, self.owner, rules], sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def _saved(self, path):
        """What this task already chose with the same account and rules, or {}."""
        try:
            saved = read(path)
        except (OSError, ValueError):
            return {}
        usable = isinstance(saved, dict) and saved.get("fingerprint") == self.fingerprint
        return saved if usable and isinstance(saved.get("product"), dict) else {}

    def again(self):
        """The answer of an earlier try of this task: a proven product, or one whose link is still to be proven.
        None: choose a product now."""
        saved = self._saved(self.selection)
        if not saved or not self._is_free(saved["product"]):
            saved = self._saved(self.unproven)
        elif self._is_proven(saved):
            return dict(product=saved["product"], affiliate=saved["affiliate"])
        item = saved.get("product")
        if not item:
            return None
        if self._is_refused(item) or not self._is_free(item):
            self._let_go()
            return None
        try:
            return self._finish(item)
        except _Blocked:
            self._let_go()
        except (api.LinkRejected, ValueError):
            self._set_aside(item)
        return None

    def _is_free(self, item):
        """Hours may have passed since this product was chosen: it may be blocked, or used by another job, by now."""
        return not (self.blocked(item) or _too_soon(self.used.get(item["url"]) or _never_used(), self.rules)
                    or not self._claim(item))

    def _is_proven(self, saved):
        """The link was made for exactly this shop and item, and followed there when this portal can follow links."""
        item, made = saved["product"], saved.get("link")
        ids = item.get("shopId"), item.get("itemId")
        return (isinstance(made, dict) and all(ids) and (made.get("shopId"), made.get("itemId")) == ids
                and item.get("url") == api.product_url(*ids) and made.get("link") == saved.get("affiliate")
                and api.is_short_link(saved["affiliate"])
                and (made.get("checked") == "same" or not hasattr(self.portal, "resolve")))

    def _claim(self, item):
        look_only = self.task["test"] and not self.task["publish"]
        return self.claims is None or self.claims.take(self.task, item["url"], self.state, self.now,
                                                       repeat_days(self.rules), hold=not look_only)

    def _is_refused(self, item):
        return bool(self.refused and self.refused.remaining(self.sp + ":" + item["itemId"]))

    def _let_go(self):
        self.unproven.unlink(missing_ok=True)
        if self.claims:
            self.claims.release(self.task["id"])

    def _set_aside(self, item):
        self._let_go()
        if self.refused:
            self.refused.start(self.sp + ":" + item["itemId"], REFUSED_FOR)

    def first_with_a_link(self, candidates):
        """The first candidate nobody else is taking whose link is proven. None when others hold all of them."""
        tries, last = 0, None
        for item in candidates:
            if tries == LINK_TRIES:
                break
            hit = self.blocked(item)        # it may have been blocked since this search began
            if hit:
                leave_out(item, *hit)
                continue
            if not self._claim(item):
                leave_out(item, "claimed", CLAIMED)
                continue
            tries += 1
            try:
                data, suffix = self.portal.image(item["image"])      # before asking Shopee for a link
                return self._finish({**item, "reference": "reference" + suffix}, data)
            except _Blocked as gone:
                leave_out(item, *gone.args)
                self._let_go()
            except (api.LinkRejected, ValueError) as exc:
                last = str(exc)
                leave_out(item, "link", last)
                item["immutableRule"], item["immutableReason"] = "link", last
                self._set_aside(item)
        if last is not None:
            raise ServiceError("technical", "เตรียมสินค้าไม่สำเร็จ · " + last)
        return None

    def _finish(self, item, picture=None):
        """The task's answer once the link is proven to open this product, or a wait while that cannot be seen."""
        made = make_link(self.portal, item, memory=self.links, sp=self.sp, owner=self.owner)
        hit = self.blocked(item)
        if hit:
            raise _Blocked(*hit)
        if picture is not None:
            (self.folder / item["reference"]).write_bytes(picture)
        if made["checked"] != "same" and hasattr(self.portal, "resolve"):
            return self._look_later(item)
        product = {**item, "linkCheck": made["checked"]}
        write(self.selection, dict(fingerprint=self.fingerprint, product=product, affiliate=made["link"], link=made))
        self.unproven.unlink(missing_ok=True)
        return dict(product=product, affiliate=made["link"])

    def _look_later(self, item):
        """Keep the same product and look at its link again, a few times. An unproven link is never handed on."""
        looks = self._saved(self.unproven).get("looks", 0)
        done = looks >= len(LINK_WAITS)
        write(self.unproven, dict(fingerprint=self.fingerprint, product=item, looks=0 if done else looks + 1))
        return dict(stop=True, note=NEVER_PROVEN) if done else dict(wait=LINK_WAITS[looks], note=NOT_PROVEN)


def run(task, state, folder, portal, classify, cache, *, now, rng=random, refused=None, pace=None, links=None,
        blocked=None, claims=None, on_found=None):
    """``{"product", "affiliate"}``, ``{"wait", "note"}`` (``empty`` marks that nothing qualified) or
    ``{"stop", "note"}``. The link is made and proven here, before any later step can spend a clip quota on it."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rules = validate_product_rules(task["config"]["productRules"])
    blocked = blocked or (lambda item: None)
    used = product_history.recent(state, task, now)
    choice = _Choice(task, state, folder, portal, now, rules, used=used, refused=refused, links=links,
                     blocked=blocked, claims=claims)
    earlier = choice.again()
    if earlier:
        return earlier
    preview = dict(updatedAt=now.isoformat(), items=[], message="")
    try:
        found = find(choice.sp, choice.owner, rules, portal, classify, cache, refused=refused, pace=pace,
                     used=used, shown=preview, blocked=blocked)
        if "wait" in found:
            return dict(wait=found["wait"], note=found["note"])
        if on_found:
            on_found(found)
        checked = now.timestamp() - found.get("listingAge", 0)
        for item in found["candidates"]:
            item["reserveCheckedAt"] = checked
        result = choice.first_with_a_link(_trial_order(found["candidates"], rules["pick"], rng))
        if not result:
            preview["message"] = "ยังไม่มีสินค้าผ่านกฎสินค้า"
            return dict(wait=NOTHING_FOUND_WAIT, empty=True,
                        note="ยังไม่มีสินค้าผ่านกฎสินค้า จะค้นใหม่ในอีก 1 ชั่วโมง ดูเหตุผลที่ผลค้นหา")
        if "product" in result:
            preview.update(selectedUrl=result["product"]["url"], message="เลือกสินค้าและสร้างลิงก์แล้ว")
        else:
            preview["message"] = result["note"]
        return result
    finally:
        if preview["items"] or preview["message"]:      # keep the last good list when nothing came back
            preview.update(total=len(preview["items"]), removed=removed(preview["items"]))
            with suppress(OSError):     # a locked preview must not hide what really happened
                write(folder / "product-preview.json", preview)


# ----- what the "สินค้า Shopee" page keeps -------------------------------------------------------

_SHOWN = ("url", "shopId", "itemId", "name", "image", "shop", "price", "priceMax", "rate", "payout",
          "sold", "rating", "stock", "categoryId", "extra", "rule", "reason", "score", "daysSinceLastUse")
SEARCH, LINKS = "search", "links"       # where a saved result set came from: a search, or addresses pasted by hand


def _digest(value, size):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:size]


class LinkMemory(Saved):
    """Short links already made, per Shopee user and product. A link is never used for another user."""
    KEEP = 2000

    def __init__(self, root):
        super().__init__(Path(root) / "product-links.json")

    @staticmethod
    def key(sp, owner, item):
        return "|".join((sp, owner or "", str(item["shopId"]), str(item["itemId"])))

    def get(self, sp, owner, item):
        return self.lookup(self.load(), sp, owner, item)

    @classmethod
    def lookup(cls, saved, sp, owner, item):
        found = saved.get(cls.key(sp, owner, item))
        ok = (isinstance(found, dict) and api.is_short_link(found.get("link"))
              and (found.get("shopId"), found.get("itemId")) == (str(item["shopId"]), str(item["itemId"]))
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


def preview_key(sp, owner, rules, kind=SEARCH):
    return _digest([sp, owner, rules] if kind == SEARCH else [sp, owner, kind], 24)


def result_id(key, item):
    return _digest([key, item["shopId"], item["itemId"]], 32)


class Previews(Saved):
    """The page's search results, one set per account, Shopee user and rules. Looking is not using:
    nothing here counts toward the repeat rule, which reads only the queue's own tasks."""
    KEEP, MAX_ITEMS, GIVE_UP = 12, 300, 5

    def __init__(self, root):
        super().__init__(Path(root) / "product-previews.json")

    def put(self, sp, owner, rules, found, *, at, simulated=False, kind=SEARCH, lines=None):
        """``lines``: for pasted addresses, what became of each."""
        key = preview_key(sp, owner, rules, kind)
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
                       kind=kind, passed=len(found["candidates"]), total=len(items), removed=removed(items),
                       items=items[:self.MAX_ITEMS])
        if lines is not None:
            preview["lines"] = lines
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
        return [{k: v for k, v in p.items() if k not in ("items", "lines")} for p in found]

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
