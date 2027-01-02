"""An optional per-Flow supply of verified products. Replenishment never creates a post or clip."""
from datetime import datetime, timedelta
from io import BytesIO
import json
import random
import re
import tempfile

import capabilities
from errors import ServiceError
import product_history
from product_lists import Blacklist
from product_relevance import verified_relevance
from product_rules import repeat_days, validate_product_rules
from rows import AUTO_RESERVE_MIN, RESERVE_POOL_LIMIT
import scheduler
import shopee_api as api
import shopee_limits as limits
import shopee_search as search
import style_gate

INTERVAL = 600                  # at most one refill round per owner per ten minutes
BATCH_SIZE = 5                 # serial attempts, including rejected or unverified links
LIFETIME = 7 * 86400           # seven days from each insert, unchanged by rechecks or restarts
RECHECK = 48 * 3600            # maximum age for ordinary stock
REFRESH_AFTER = 36 * 3600      # leave twelve hours for paced price/stock checks
REFRESH_BATCH = 3
BATCH_TTL = 6 * 3600
LOW = 6 * 3600
EMPTY_WAIT = 3600


def init(sql):
    sql.execute("""CREATE TABLE IF NOT EXISTS product_reserve (
        flow TEXT, scope TEXT, url TEXT, saved REAL, product TEXT, affiliate TEXT, photo BLOB NOT NULL,
        PRIMARY KEY(flow,url))""")
    sql.execute("""CREATE TABLE IF NOT EXISTS reserve_candidates (
        flow TEXT PRIMARY KEY, scope TEXT, found REAL, candidates TEXT NOT NULL)""")


def scope(state, row):
    owner = search.owner_of(state, row["sp"])
    return search._digest([row["sp"], owner, row["productRules"]], 64) if owner else ""


def _job(row):
    return dict(id="reserve-" + row["id"], row=row["id"], config=row, legs={})


def _usable(item, link, sp, owner, links, refused, rules, used, blocked, now):
    """The same owner, destination, relevance, exclusion and repeat rules apply to every source."""
    proof = search.LinkMemory.lookup(links, sp, owner, item)
    url = item["url"]
    return (proof and proof["checked"] == "same" and proof["link"] == link
            and url == api.product_url(item["shopId"], item["itemId"])
            and refused.get(sp + ":" + item["itemId"], 0) <= now.timestamp()
            and not blocked(item) and not search.verdict(item, rules)[0]
            and verified_relevance(item, rules["terms"], item.get("relevance"))
            and not search._too_soon(used.get(url) or search._never_used(), rules))


def _eligible(provider, state, task, now, blocked):
    """Read metadata only. The image stays in SQLite until assigned to a real scheduled task."""
    row = task["config"]
    sp, owner = row["sp"], search.owner_of(state, row["sp"])
    if not owner:
        return []
    rules = validate_product_rules(row["productRules"])
    used = product_history.recent(state, task, now)
    engine = provider.engine
    with engine.lock:
        entries = engine.sql.execute(
            "SELECT url, product, affiliate, saved FROM product_reserve "
            "WHERE flow=? AND scope=? AND saved>? AND length(photo)>0 ORDER BY saved,url",
            (task["row"], scope(state, row), now.timestamp()-LIFETIME)).fetchall()
    if not entries:
        return []
    links = search.LinkMemory(engine.root).load()
    refused = provider.refused._all()
    ready = []
    for url, data, link, saved in entries:
        item = json.loads(data)
        if item["url"] == url and _usable(item, link, sp, owner, links, refused, rules, used, blocked, now):
            ready.append((item, link, saved))
    return ready


def _expires(entry):
    item, _, saved = entry
    return min(saved + LIFETIME, item.get("reserveCheckedAt", saved) + RECHECK)


def _fresh(entries, now):
    return [entry for entry in entries if _expires(entry) > now.timestamp()]


def _due_checks(entries, now, early):
    """Oldest assessments first. Do not refresh items expiring before their next assessment."""
    due = []
    for entry in entries:
        product, _, saved = entry
        checked = product.get("reserveCheckedAt", saved)
        if checked + RECHECK <= now.timestamp() or (
                early and checked + REFRESH_AFTER <= now.timestamp() and checked + RECHECK < saved + LIFETIME):
            due.append(entry)
    return sorted(due, key=_expires)


def _requirements(state, row, now):
    """Production times still needing a product. One clip counts once across destinations."""
    schedule = row["schedule"]
    queued, needed = set(), []
    for t in state["tasks"]:
        if t["row"] != row["id"] or t["test"] or not t.get("slot"):
            continue
        queued.add(datetime.fromisoformat(t["slot"]))
        if t["stage"] == "search" and not t.get("product"):
            needed.append(max(now, datetime.fromisoformat(t["start"])))
    lead = timedelta(minutes=schedule["lead"])
    horizon = now + timedelta(seconds=LIFETIME)
    if schedule.get("auto"):
        # The shared agent fixes only its current cycle. Estimate later cycles at its daily rate.
        agent = state.get("agent") or {}
        for entry, at in scheduler.agent_plan.open_posts(agent):
            if entry["set"] == row["id"] and at not in queued and at >= now and scheduler.on_day(row, at):
                needed.append(max(now, at - lead))
        step = timedelta(days=1) / len(schedule["times"])
        cursor = max([now, *needed, *(t-lead for t in queued)]) + step
        while cursor <= horizon:
            if scheduler.on_day(row, cursor + lead):
                needed.append(cursor)
            cursor += step
    else:
        start = now.astimezone(scheduler.BKK).replace(hour=0, minute=0, second=0, microsecond=0)
        # Include posts beyond the horizon whose production starts within it.
        for d in range((horizon + lead - start).days + 1):
            day = start + timedelta(days=d)
            if not scheduler.on_day(row, day):
                continue
            for clock in schedule["times"]:
                at = day.replace(hour=int(clock[:2]), minute=int(clock[3:]))
                if at >= now and at not in queued and at - lead <= horizon:
                    needed.append(max(now, at - lead))
    return sorted(needed)


def _coverage(state, row, now, fresh):
    """Seconds to the first uncovered production slot without more access to Shopee."""
    if not row["active"]:
        return min(LIFETIME, len(fresh) * 86400 / len(row["schedule"]["times"]))
    available = iter(fresh)
    for at in _requirements(state, row, now):
        if not any(_expires(entry) > at.timestamp() for entry in available):
            return min(LIFETIME, (at - now).total_seconds())
    return LIFETIME


def _inventory(engine, state, row, now, details=None):
    account = _account(state, row)
    if not _can_read_stock(account):
        return 0, 0, 0
    history = product_history.with_older(engine, state, now, max(repeat_days(row["productRules"])))
    entries = _eligible(engine.provider, history, _job(row), now, Blacklist(engine.root).checker())
    fresh = _fresh(entries, now)
    if details is not None:
        details["early"] = len(_due_checks(fresh, now, row["active"]))
        scheduled = dict(_job(row), slot=True, intent="publish")
        if not fresh and _fallback_allowed(engine.provider, history, scheduled):
            rules = validate_product_rules(row["productRules"])
            past = _old_products(engine.provider, history, scheduled, now, rules, Blacklist(engine.root).checker(),
                                 {item["url"] for item, _, _ in entries})
            details["fallback"] = sum(1 for _ in past)
    return len(fresh), len(entries) - len(fresh), _coverage(state, row, now, fresh)


def _can_read_stock(account):
    return bool(account and not account.get("standIn")
                and (account.get("connected") or api.listing_only_failure(account)))


def available(engine, state, row):
    """Revalidate the local stock at Play time. Never trust a count from the browser."""
    if not row.get("reserveTarget") or not row.get("productRules"):
        return False
    try:
        return _inventory(engine, state, row, engine.clock())[0] > 0
    except (ServiceError, ValueError, TypeError, KeyError, OSError, AttributeError):
        return False


def _recheck(provider, state, row, stale, now, blocked):
    """Look up a small batch by name. Only matching IDs, photo, stock, price and rules can pass."""
    sp = row["sp"]
    account = _account(state, row)
    if (not stale or not account or limits.blocker(provider, account, recheck=True, state=state)
            or any(state["holds"].get(k) in ("captcha", "login") for k in limits._keys(account, state))):
        return []
    rules = validate_product_rules(row["productRules"])
    batch = stale[:REFRESH_BATCH]
    groups = [[api.offer_url(keyword=name, extra=rules["extra"])]
              for name in dict.fromkeys(item["name"] for item, _, _ in batch)]
    with limits.requests(provider, account) as pace:
        if pace and pace.remaining(sp):
            return []
        if pace:
            pace.start(sp, search.WALK_GAP)
        with provider.open_portal(account) as opened:
            portal = limits.ObservedPortal(provider, account, opened)
            products = api.products(portal.fetch(groups), extra=rules["extra"])
    found = {p["url"]: p for p in products}
    verified = []
    engine = provider.engine
    with engine.lock, engine.sql:
        for old, link, saved in batch:
            url = old["url"]
            latest = found.get(url)
            key = (row["id"], scope(state, row), url, saved)
            where = " WHERE flow=? AND scope=? AND url=? AND saved=?"
            if (not latest or latest["name"] != old["name"] or latest["image"] != old["image"]
                    or not latest.get("price") or type(latest.get("stock")) not in (int, float)
                    or latest["stock"] <= 0 or blocked(latest) or search.verdict(latest, rules)[0]
                    or not verified_relevance(latest, rules["terms"], old.get("relevance"))):
                engine.sql.execute("DELETE FROM product_reserve" + where, key)
                continue
            current = dict(old, **latest, reserveCheckedAt=now.timestamp())
            if engine.sql.execute("UPDATE product_reserve SET product=?" + where,
                                  (json.dumps(current, ensure_ascii=False), *key)).rowcount:
                verified.append((current, link, saved))
    return verified


def _batch(engine, job, now):
    """Return search statistics and the queue. Older builds stored a bare list."""
    cutoff = now.timestamp() - BATCH_TTL
    with engine.lock:
        saved = engine.sql.execute(
            "SELECT found,candidates FROM reserve_candidates WHERE flow=? AND scope=? AND found>?",
            (job["id"], job["scope"], cutoff)).fetchone()
    if not saved:
        return dict(items=[], discovered=None, passed=None)
    found, payload = saved
    batch = json.loads(payload)
    if isinstance(batch, list):
        batch = dict(items=batch, discovered=None, passed=None)
    batch["items"] = [dict(p, reserveCheckedAt=p.get("reserveCheckedAt", found))
                      for p in batch["items"] if p.get("reserveCheckedAt", found) > cutoff]
    return batch


def remember(engine, job, now, found):
    """Keep all qualified products before creating the first link, including normal Flow searches.
    Merge by product URL. A later search cannot refresh the age of a different product.
    """
    with engine.lock, engine.sql:
        state = engine.get("state")
        row = next((r for r in state["rows"] if r["id"] == job["id"]), None)
        if not row or not row.get("reserveTarget") or not job["scope"] or scope(state, row) != job["scope"]:
            return
        batch = _batch(engine, job, now)
        items = {p["url"]: p for p in batch["items"]}
        for p in found["items"]:
            items.pop(p["url"], None)
        checked = now.timestamp() - found.get("listingAge", 0)
        items.update((p["url"], dict(p, reserveCheckedAt=checked)) for p in found["candidates"])
        batch.update(items=list(items.values()), discovered=len(found["items"]), passed=len(found["candidates"]))
        engine.sql.execute("INSERT OR REPLACE INTO reserve_candidates VALUES (?,?,?,?)",
                           (job["id"], job["scope"], now.timestamp(), json.dumps(batch, ensure_ascii=False)))


def _dequeue(engine, job, now, url, *, retry=False):
    """Remove a finished item or send a temporary failure to the back, preserving its age."""
    batch = _batch(engine, job, now)
    deferred = [p for p in batch["items"] if retry and p["url"] == url]
    batch["items"] = [p for p in batch["items"] if p["url"] != url]
    batch["items"].extend(deferred)
    engine.sql.execute("UPDATE reserve_candidates SET candidates=? WHERE flow=? AND scope=?",
                       (json.dumps(batch, ensure_ascii=False), job["id"], job["scope"]))


def _pending(engine, state, row, now, batch, blocked, used):
    """The same checks feed the dashboard and the worker. Never expose products to another owner."""
    if not batch["items"] or not _can_read_stock(_account(state, row)):
        return []
    rules = validate_product_rules(row["productRules"])
    with engine.lock:
        stored = {u for u, in engine.sql.execute(
            "SELECT url FROM product_reserve WHERE flow=? AND scope=? AND saved>?",
            (row["id"], scope(state, row), now.timestamp()-LIFETIME))}
    refused = engine.provider.refused._all()
    return [p for p in batch["items"]
            if p["url"] not in stored and not blocked(p) and not search.verdict(p, rules)[0]
            and p["url"] == api.product_url(p["shopId"], p["itemId"])
            and refused.get(row["sp"] + ":" + p["itemId"], 0) <= now.timestamp()
            and not search._too_soon(used.get(p["url"]) or search._never_used(), rules)
            and verified_relevance(p, rules["terms"], p.get("relevance"))]


def _has_stock(item):
    return type(item.get("stock")) in (int, float) and item["stock"] > 0


def fresh_history(item, saved, now):
    """Only a dated product assessment counts. A post or link timestamp is not a stock check."""
    checked = item.get("reserveCheckedAt")
    stamp = now.timestamp()
    return (type(checked) in (int, float) and type(saved) in (int, float)
            and stamp - LIFETIME < saved <= stamp and stamp - RECHECK < checked <= stamp)


def return_for_check(engine, state, task, row, now):
    """Restore an unsent reserve choice with its ORIGINAL dates before rewinding the job."""
    item, saved = task["product"], task.get("fromReserve")
    if (not saved or not row.get("reserveTarget") or not now.timestamp()-LIFETIME < saved <= now.timestamp()
            or not re.fullmatch("[a-f0-9]{32}", task["id"]) or item.get("reference") != "reference.jpg"
            or sum(_stored(engine, now).values()) >= RESERVE_POOL_LIMIT):
        return
    identity = scope(state, row)
    if not identity or identity != scope(state, task["config"]):
        return
    owner = search.owner_of(state, row["sp"])
    proof = search.LinkMemory(engine.root).get(row["sp"], owner, item)
    if not proof or proof["checked"] != "same" or proof["link"] != task.get("affiliate"):
        return
    try:
        photo = (engine.root / "tasks" / task["id"] / "reference.jpg").read_bytes()
    except OSError:
        return
    original = {k: v for k, v in item.items()
                if k not in ("fallbackSource", "reference", "reserveOriginAt", "linkCheck")}
    engine.sql.execute("INSERT OR IGNORE INTO product_reserve VALUES (?,?,?,?,?,?,?)",
                       (row["id"], identity, item["url"], saved, json.dumps(original, ensure_ascii=False),
                        task["affiliate"], photo))


def _old_products(provider, state, task, now, rules, blocked, exclude):
    """Only a verified listing and a local picture from this Flow, never an old clip or a new link."""
    engine, config = provider.engine, task["config"]
    sp = config["sp"]
    owner = search.owner_of(state, sp)
    if not owner:
        return
    links = search.LinkMemory(engine.root).load()
    refused = provider.refused._all()
    used = product_history.recent(state, task, now)
    seen = set(exclude)
    for source in sorted(state["tasks"], key=lambda t: t.get("at", ""), reverse=True):
        if (source.get("row") != task["row"] or source.get("stage") not in ("done", "partial", "review")
                or source.get("config", {}).get("sp") != sp or not source.get("product")
                or source.get("at", "") < (now - timedelta(seconds=LIFETIME)).isoformat()
                or not re.fullmatch("[a-f0-9]{32}", source["id"])):
            continue
        if source.get("slim"):
            with engine.lock:
                source = engine.history.full(source["id"])
            if not source:
                continue
        item = source.get("product") or {}
        url = item.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        if (item.get("linkCheck") != "same" or not _has_stock(item)
                or not item.get("shopId") or not item.get("itemId")
                or not re.fullmatch(r"reference\.(?:jpg|jpeg|png|webp)", item.get("reference") or "")):
            continue
        try:
            if not _usable(item, source.get("affiliate"), sp, owner, links, refused, rules, used, blocked, now):
                continue
            saved = item.get("reserveOriginAt") or source.get("fromReserve") or item.get("reserveCheckedAt")
            if not fresh_history(item, saved, now):
                continue
            picture = engine.root / "tasks" / source["id"] / item["reference"]
            if not picture.is_file():
                continue
        except (KeyError, OSError, TypeError, ValueError):
            continue
        yield item, source["affiliate"], saved, picture


def _fallback_allowed(provider, state, task):
    config = task["config"]
    if (not task.get("slot") or task.get("test") or task.get("kind") == "manual"
            or task.get("intent") != "publish" or not config.get("reserveTarget")
            or not config.get("reserveFallback", True)):
        return False
    account = _account(state, config)
    return bool(_can_read_stock(account) and (scheduler.local_search(state, config)
                or limits.blocker(provider, account, state=state)))


def take(provider, state, task, now, folder, blocked):
    """Use the oldest suitable entry first. The engine consumes it in the same commit as the task."""
    if not task["config"].get("reserveTarget") or not (task.get("slot") or task["test"]):
        return None
    account = _account(state, task["config"])
    if not _can_read_stock(account):
        return None
    engine = provider.engine
    rules = validate_product_rules(task["config"]["productRules"])
    claims = product_history.Claims(engine.root)
    entries = _eligible(provider, state, task, now, blocked)
    fresh = _fresh(entries, now)
    fallback = not fresh and _fallback_allowed(provider, state, task)
    if entries and not fresh and not fallback:
        if task.get("reserveOnly") or scheduler.local_search(state, task["config"]):
            return None
        fresh = _recheck(provider, state, task["config"], entries, now, blocked)
        if not fresh:
            return dict(wait=search.WALK_GAP, note="รอตรวจราคาและสต็อกสินค้าเกิน 48 ชม. หรือหาสินค้าใหม่")
    preview = task["test"] and not task["publish"]
    for item, affiliate, saved in fresh:
        with engine.lock:
            # A remote recheck can run past this individual item's retention deadline.
            if _expires((item, affiliate, saved)) <= engine.clock().timestamp():
                continue
            result = engine.sql.execute("SELECT photo FROM product_reserve WHERE flow=? AND url=? AND saved=?",
                                        (task["row"], item["url"], saved)).fetchone()
        if not result or not claims.take(task, item["url"], state, now, repeat_days(rules), hold=not preview):
            continue
        folder.mkdir(parents=True, exist_ok=True)
        picture = folder / "reference.jpg"
        tmp = picture.with_suffix(".reserve-tmp")
        tmp.write_bytes(result[0])
        tmp.replace(picture)
        product = dict(item, reference=picture.name, linkCheck="same", reserveOriginAt=saved)
        return dict(product=product, affiliate=affiliate, fromReserve=saved)
    if fallback:
        for item, affiliate, saved, source in _old_products(
                provider, state, task, now, rules, blocked, {p["url"] for p, _, _ in entries}):
            try:
                photo = _jpeg(source.read_bytes())
            except (OSError, ValueError):
                continue
            if _expires((item, affiliate, saved)) <= engine.clock().timestamp() or not claims.take(
                    task, item["url"], state, now, repeat_days(rules)):
                continue
            folder.mkdir(parents=True, exist_ok=True)
            picture = folder / "reference.jpg"
            picture.write_bytes(photo)
            product = dict(item, reference=picture.name, reserveOriginAt=saved, fallbackSource="history")
            return dict(product=product, affiliate=affiliate)
    return None


def consume(engine, task, row):
    if task["test"] and not task["publish"]:
        return  # previews borrow a copy, without taking a scheduled slot's product
    engine.sql.execute("DELETE FROM product_reserve WHERE flow=? AND url=? AND saved=?",
                       (task["row"], task["product"]["url"], task["fromReserve"]))
    check = row.get("reserveCheck", {})
    if check.pop("full", False):
        check["next"] = check.get("last", 0) + INTERVAL


def _account(state, row):
    return next((a for a in state["accounts"] if a["id"] == row["sp"] and a["service"] == "sp"), None)


def _enabled(engine, row, state):
    if not row or not row.get("reserveTarget") or engine._idle_row(row["id"]):
        return False
    if not row["active"] and not row.get("primeReserve"):
        return False
    account = _account(state, row)
    return bool(account and account.get("connected") and account.get("email") and not account.get("standIn")
                and not any(k in state["holds"] for k in (row["sp"], "codex"))
                and all(capabilities.allowed(engine.capabilities(), k) for k in ("schedule", "search", "makeLink")))


def _stored(engine, now):
    """Space used by all Flows, including paused sets and items awaiting a recheck."""
    with engine.lock:
        return dict(engine.sql.execute(
            "SELECT flow, COUNT(*) FROM product_reserve WHERE saved>? GROUP BY flow",
            (now.timestamp() - LIFETIME,)))


def _has_space(stored, flow, keep):
    # A refill replaces invalid entries of its own Flow only. Never evict another Flow.
    return sum(stored.values()) - stored.get(flow, 0) + keep < RESERVE_POOL_LIMIT


def claim(engine, state, now):
    """Lowest priority, at most one replenishment worker. Never run the real portal in simulation."""
    provider = engine.provider
    if (not hasattr(provider, "open_portal") or provider.MODE == "simulation" or "restock" in engine.busy):
        return None
    eligible, stored = [], None
    for row in state["rows"]:
        if row.get("reserveCheck", {}).get("next", 0) > now.timestamp() or not _enabled(engine, row, state):
            continue
        # Scheduling limits publication days. An active Flow can restock on idle days too.
        keys = {"restock", "row:" + row["id"], row["sp"]}
        if engine.busy & keys:
            continue
        account = _account(state, row)
        if limits.blocker(provider, account, recheck=True, state=state):
            continue
        owner_keys = limits._keys(account, state)
        if any(state["holds"].get(key) in ("captcha", "login") for key in owner_keys):
            continue
        # Stagger rows sharing the same Shopee account, including its aliases.
        if any(r["sp"] in owner_keys and r.get("reserveCheck", {}).get("last", 0) + INTERVAL > now.timestamp()
               for r in state["rows"]):
            continue
        try:
            details = {}
            count, stale, seconds = _inventory(engine, state, row, now, details)
        except (ServiceError, ValueError, TypeError, KeyError, OSError):
            row.setdefault("reserveCheck", {}).update(next=now.timestamp()+EMPTY_WAIT, note="ตรวจคลังไม่ได้ จะลองใหม่")
            continue
        checking = stale or details.get("early")
        if count >= row["reserveTarget"] and not checking:
            # A full Flow must not spend another Flow's 10-minute account budget.
            row.pop("primeReserve", None)
            row.setdefault("reserveCheck", {}).update(next=now.timestamp()+EMPTY_WAIT, full=True)
            continue
        if stored is None:
            stored = _stored(engine, now)
        if not checking and not _has_space(stored, row["id"], count):
            continue
        last = row.get("reserveCheck", {}).get("last", 0)
        eligible.append(((count >= AUTO_RESERVE_MIN, seconds, count / row["reserveTarget"], last), row, keys))
    if not eligible:
        return None
    _, row, keys = min(eligible, key=lambda item: item[0])
    row["reserveCheck"] = dict(next=now.timestamp()+INTERVAL, last=now.timestamp())
    return dict(id=row["id"], scope=scope(state, row)), "reserve", keys


def _jpeg(data):
    from PIL import Image
    with Image.open(BytesIO(data)) as source:
        if source.width * source.height > 25_000_000:
            raise ValueError("รูปสินค้าใหญ่เกินไป")
        source.thumbnail((1800, 1800))
        output = BytesIO()
        source.convert("RGB").save(output, format="JPEG", quality=92)
        return output.getvalue()


def _current(engine, job):
    if engine.paused or engine.closed.is_set() or (engine.allowed and not engine.allowed()):
        return None
    state = engine.snapshot()
    row = next((r for r in state["rows"] if r["id"] == job["id"]), None)
    if not _enabled(engine, row, state) or scope(state, row) != job["scope"]:
        return None
    return row, state


def _fill(engine, job):
    current = _current(engine, job)
    if not current:
        return {}
    row, state = current
    provider, now = engine.provider, engine.clock()
    sp, owner = row["sp"], search.owner_of(state, row["sp"])
    account = _account(state, row)
    blocked = Blacklist(engine.root).checker()
    rules = validate_product_rules(row["productRules"])
    state = product_history.with_older(engine, state, now, max(repeat_days(rules)))
    task = _job(row)
    ready = _eligible(provider, state, task, now, blocked)
    due = _due_checks(ready, now, row["active"])
    if due:
        refreshed = _recheck(provider, state, row, due, now, blocked)
        return dict(note=f"ตรวจราคาและสต็อกซ้ำแล้ว {len(refreshed)} รายการ" if refreshed
                    else "รอสินค้าที่ตรวจราคาและสต็อกได้")
    urls = {item["url"] for item, _, _ in ready}
    if len(urls) >= row["reserveTarget"]:
        return dict(full=True, delay=EMPTY_WAIT)
    if not _has_space(_stored(engine, now), row["id"], len(urls)):
        return dict(note="คลังรวมเต็ม รอให้มีที่ว่าง")
    if style_gate.verdict(row, style_gate.read(provider)) != "ready":
        return dict(note="รอเทมเพลตพร้อมใช้ก่อนเติมคลัง")

    def exclude(item):
        return blocked(item) or (("reserved", "อยู่ในคลังแล้ว") if item["url"] in urls else None)

    used = product_history.recent(state, task, now)
    memory = search.LinkMemory(engine.root)
    batch = _batch(engine, job, now)
    candidates = _pending(engine, state, row, now, batch, blocked, used)
    with limits.requests(provider, account) as pace, provider.open_portal(account) as opened:
        portal = limits.ObservedPortal(provider, account, opened)
        # Reuse the classified batch while fresh, without another list walk or AI call per link.
        if not candidates:
            with tempfile.TemporaryDirectory(dir=engine.root) as work:
                found = search.find(sp, owner, rules, portal, provider.classify(work), provider.cache,
                                    used=used, refused=provider.refused, pace=pace, blocked=exclude)
            if found.get("wait"):
                return dict(delay=found["wait"], note=found["note"])
            remember(engine, job, now, found)
            candidates = _pending(engine, state, row, now, _batch(engine, job, now), blocked, used)
        if not candidates:
            return dict(delay=EMPTY_WAIT, note="ยังไม่มีสินค้าใหม่ผ่านกฎ จะค้นอีกครั้งใน 1 ชั่วโมง")
        added, skipped = 0, 0
        for item in search._trial_order(candidates, rules["pick"], random)[:BATCH_SIZE]:
            current = _current(engine, job)
            if not current:
                return {}
            live, live_state = current
            if len(urls) >= live["reserveTarget"] or not _has_space(_stored(engine, engine.clock()), row["id"], len(urls)):
                break
            if limits.blocker(provider, account, recheck=True, state=live_state):
                break
            if (item["url"] in urls or Blacklist(engine.root).checker()(item)
                    or item["reserveCheckedAt"] <= engine.clock().timestamp() - BATCH_TTL):
                continue
            try:
                data, _ = portal.image(item["image"])
                photo = _jpeg(data)
                if not _current(engine, job):
                    return {}
                made = search.make_link(portal, item, memory=memory, sp=sp, owner=owner)
            except api.LinkRejected:
                provider.refused.start(sp + ":" + item["itemId"], search.REFUSED_FOR)
                with engine.lock, engine.sql:
                    _dequeue(engine, job, engine.clock(), item["url"])
                skipped += 1
                continue
            except (ValueError, OSError):
                made = None
            if not made or made["checked"] != "same":
                with engine.lock, engine.sql:
                    _dequeue(engine, job, engine.clock(), item["url"], retry=True)
                skipped += 1
                continue
            # Commit before the next request. A refusal or shutdown must not undo earlier links.
            if not _finish(engine, job, dict(entry=(item, made["link"], photo), keep=urls)):
                return {}
            urls.add(item["url"])
            added += 1
            if len(urls) >= live["reserveTarget"]:
                break
        if added and portal.asked:
            limits.calm(provider, account)
        note = f"รอบล่าสุดเติมแล้ว {added} รายการ"
        if skipped:
            note += f" · รูปหรือลิงก์ยังไม่ผ่าน {skipped} รายการ"
        return dict(note=note, full=len(urls) >= row["reserveTarget"])


def _finish(engine, job, outcome):
    with engine.lock:
        state, now = engine.get("state"), engine.clock()
        row = next((r for r in state["rows"] if r["id"] == job["id"]), None)
        if not row or scope(state, row) != job["scope"] or not row.get("reserveTarget"):
            return
        check = row["reserveCheck"] = dict(next=now.timestamp()+outcome.get("delay", INTERVAL),
                                          last=now.timestamp(), note=outcome.get("note", ""),
                                          full=bool(outcome.get("full")))
        if outcome.get("hold"):
            state["holds"][outcome.get("account") or row["sp"]] = outcome["hold"]
            engine.event(row, check["note"])
        if check["full"]:
            row.pop("primeReserve", None)
        if outcome.get("entry") and (row["active"] or row.get("primeReserve")):
            item, link, photo = outcome["entry"]
            keep = outcome["keep"]
            if len(keep) < row["reserveTarget"] and not Blacklist(engine.root).checker()(item):
                if not _has_space(_stored(engine, now), row["id"], len(keep)):
                    check["note"] = "คลังรวมเต็ม รอให้มีที่ว่าง"
                    engine.commit(state)
                    return
                with engine.nothing_half_done():
                    # An expiry between hourly sweeps can make room for this insert.
                    engine.sql.execute("DELETE FROM product_reserve WHERE saved<=?", (now.timestamp()-LIFETIME,))
                    placeholders = ",".join("?" for _ in keep) or "''"
                    engine.sql.execute(
                        f"DELETE FROM product_reserve WHERE flow=? AND url NOT IN ({placeholders})",
                        (row["id"], *keep))
                    engine.sql.execute("INSERT OR REPLACE INTO product_reserve VALUES (?,?,?,?,?,?,?)",
                                       (row["id"], job["scope"], item["url"], now.timestamp(),
                                        json.dumps(item, ensure_ascii=False), link, photo))
                    _dequeue(engine, job, now, item["url"])
                    for task in state["tasks"]:
                        if task["row"] == row["id"] and task["stage"] == "search" and task["config"].get("reserveTarget"):
                            task["retryAt"] = 0
                    check["full"] = len(keep)+1 >= row["reserveTarget"]
                    if check["full"]:
                        row.pop("primeReserve", None)
                    engine.commit(state)
                return True
        engine.commit(state)


def execute(engine, job, keys):
    try:
        try:
            result = _fill(engine, job)
        except api.ShopeeBusy as exc:
            result = dict(delay=exc.seconds, note="พักเติมคลังตามเวลาพักของ Shopee")
        except ServiceError as exc:
            if exc.kind in ("captcha", "login", "credit"):
                result = dict(hold=exc.kind, account=exc.account, note="พักเติมคลัง · " + str(exc)[:155])
            else:
                result = dict(delay=exc.wait or EMPTY_WAIT, note="ยังเติมคลังไม่ได้ · " + str(exc)[:155])
        except Exception as exc:
            result = dict(delay=EMPTY_WAIT, note="เติมคลังไม่สำเร็จ · " + type(exc).__name__)
        if result:
            _finish(engine, job, result)
    except Exception as exc:
        with engine.lock:
            engine._note_fault(exc)
    finally:
        with engine.lock:
            engine.busy.difference_update(keys)
            engine.jobs -= 1


def _capacity(state, row):
    """Peak combined demand of active sets sharing a Shopee identity on the same day."""
    account = _account(state, row)
    if not row["active"] or not account:
        return ""
    peers = limits._keys(account, state)
    demand = [0] * 7
    for other in state["rows"]:
        if not other["active"] or not other.get("reserveTarget") or other["sp"] not in peers:
            continue
        for day in other["schedule"].get("days", range(7)):
            demand[day] += len(other["schedule"]["times"])
    peak = max(demand[d] for d in row["schedule"].get("days", range(7)))
    ceiling = BATCH_SIZE * (86400 // INTERVAL)
    if peak >= ceiling:
        return (f"วันโพสต์ที่แน่นที่สุด บัญชีนี้ใช้ {peak} รายการต่อวัน "
                f"เติมได้สูงสุด {ceiling} รายการต่อวัน อาจเติมไม่ทัน")
    return ""


def describe(engine, state):
    now = engine.clock()
    if not any(row.get("reserveTarget") for row in state["rows"]):
        return
    stored = _stored(engine, now)
    with engine.lock:
        first_expiry = {(flow, key): datetime.fromtimestamp(saved + LIFETIME, scheduler.BKK).isoformat()
                        for flow, key, saved in engine.sql.execute(
                            "SELECT flow, scope, MIN(saved) FROM product_reserve WHERE saved>? GROUP BY flow, scope",
                            (now.timestamp()-LIFETIME,))}
    state["reservePool"] = dict(used=sum(stored.values()), limit=RESERVE_POOL_LIMIT)
    for row in state["rows"]:
        if not row.get("reserveTarget") or not row.get("productRules"):
            continue
        check = row.get("reserveCheck", {})
        batch, pending, details = {}, None, {}
        try:
            n, stale, seconds = _inventory(engine, state, row, now, details)
            note = check.get("note", "")
        except (ServiceError, ValueError, TypeError, KeyError, OSError, AttributeError):
            n, stale, seconds, note = 0, 0, 0, "ยังตรวจคลังสินค้าไม่ได้"
        try:
            job = dict(id=row["id"], scope=scope(state, row))
            batch = _batch(engine, job, now)
            if not batch["items"]:
                pending = 0
            else:
                history = product_history.with_older(engine, state, now, max(repeat_days(row["productRules"])))
                used = product_history.recent(history, _job(row), now)
                pending = len(_pending(engine, history, row, now, batch, Blacklist(engine.root).checker(), used))
        except (ServiceError, ValueError, TypeError, KeyError, OSError, AttributeError):
            note = "ยังตรวจคิวสร้างลิงก์ไม่ได้"
        row["reserveStatus"] = dict(ready=n, stale=stale, early=details.get("early", 0),
                                    fallback=details.get("fallback", 0), minutes=int(seconds // 60),
                                    firstExpiry=first_expiry.get((row["id"], scope(state, row))),
                                    discovered=batch.get("discovered"), passed=batch.get("passed"),
                                    pending=pending, batchSize=BATCH_SIZE,
                                    poolFull=not stale and not _has_space(stored, row["id"], n),
                                    low=row["active"] and seconds < LOW, note=note, capacity=_capacity(state, row))
