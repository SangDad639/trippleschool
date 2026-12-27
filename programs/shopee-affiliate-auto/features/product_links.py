"""Product addresses pasted by hand on the "สินค้า Shopee" page (part of features/products.py).

  importProducts {account, text}    up to MAX_LINKS addresses, one per line, checked in the background.

An address only names a shop and an item. Price and commission must come from Shopee's own affiliate list, and that
list finds a product by its name, not by its number. So the name is taken from the address, from the words pasted
with it, or from a product already seen; the list is asked for that name; and only a row with exactly the same shop
and item counts. Anything else is refused with the reason: nothing is filled in from the address alone."""
from datetime import datetime

from product_judge import leave_out, verdict
from product_lists import Blacklist
import product_history
import shopee_api as api
import shopee_search as search
from product_rules import validate_product_rules

MAX_LINKS = api.MAX_CALLS       # each one may cost one list call
MAX_TEXT = 20_000
FRESH = 3600                    # a product read from the list this recently is not asked for again
NO_NAME = "ลิงก์นี้ไม่มีชื่อสินค้า Shopee ค้นด้วยเลขสินค้าไม่ได้ วางชื่อสินค้าต่อท้ายลิงก์ในบรรทัดเดียวกัน"
NOT_LISTED = ("ไม่พบสินค้านี้ในรายการ Affiliate ของ Shopee จึงยืนยันราคาและค่าคอมไม่ได้ "
              "ถ้าแน่ใจว่าเป็นสินค้า Affiliate ลองวางชื่อเต็มต่อท้ายลิงก์")
SHORT_ELSEWHERE = "ลิงก์ย่อนี้ไม่ได้เปิดไปที่หน้าสินค้าของ shopee.co.th"
SHORT_UNREAD = "เปิดลิงก์ย่อไม่สำเร็จ ลองใหม่ หรือวางที่อยู่เต็มของหน้าสินค้า"


def read_links(text):
    """One entry per pasted address: ``{line, text, shopId, itemId, short, name, why}``; ``why`` is why it is out."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("วางลิงก์สินค้า Shopee ก่อน")
    if len(text) > MAX_TEXT:
        raise ValueError("ข้อความยาวเกินไป วางเฉพาะลิงก์สินค้า")
    entries, above = [], ""
    for n, line in enumerate(text.splitlines(), 1):
        found, words = api.addresses(line)
        for address in found:
            entry = dict(line=n, text=address[:300], shopId="", itemId="", short="", name="", why="")
            try:
                entry.update(api.pasted_product(address))
            except ValueError as exc:
                entry["why"] = str(exc)
            # Words beside a single address name it; so does the line above, as Shopee's app shares it.
            entry["name"] = entry["name"] or ((words or above)[:300] if len(found) == 1 else "")
            entries.append(entry)
        above = words if not found else ""
    if not entries:
        raise ValueError("ไม่พบลิงก์ Shopee ในข้อความที่วาง")
    if len(entries) > MAX_LINKS:
        raise ValueError(f"วางได้ครั้งละไม่เกิน {MAX_LINKS} ลิงก์")
    return entries


def start(server, payload):
    from features import products as page
    if getattr(server, "ui_only", False):
        raise ValueError("ขณะนี้เปิดเฉพาะหน้าตั้งค่า ยังตรวจลิงก์ไม่ได้")
    state = server.engine.snapshot()
    account = page._shopee_account(state, payload.get("account"))
    entries = read_links(payload.get("text"))
    sp = account["id"]
    if search.Previews(server.engine.root).given_up(sp, account.get("checkedAt")):
        raise ValueError(page.GAVE_UP)
    refusal = page._ready_to_ask(server, state, account)
    if refusal:
        raise ValueError(refusal)
    page._start(server, sp, dict(kind="links", message="กำลังตรวจลิงก์ที่วาง…"),
                lambda: _check(server, account, entries, state))
    return {"ok": True, "links": len(entries)}


def _check(server, account, entries, state):
    from features import products as page
    root, provider = server.engine.root, server.engine.provider
    sp, owner = account["id"], account.get("email")
    blocked, store = Blacklist(root).checker(), search.Previews(root)

    def work(portal, classify, pace):
        entries[:] = [_follow(entry, portal, provider.cache) for entry in entries]
        known = _already_read(store, sp, owner, server.engine.clock())
        names = _known_names(store, state)
        missing = []
        for entry in entries:
            if entry["why"] or _url(entry) in known:
                continue
            entry["name"] = entry["name"] or names.get(_url(entry), "")
            if entry["name"]:
                missing.append(entry["name"])
            else:
                entry["why"] = NO_NAME
        if missing:
            rows = _rows(portal, provider.cache, pace, sp, owner, list(dict.fromkeys(missing)))
            if rows is None:
                return dict(wait=pace.remaining(sp))
            known = {**known, **{p["url"]: p for p in api.products(rows, extra=False)}}
        return dict(products=known)
    found = page._ask(server, account, root / "product-previews", work)
    if "outcome" in found:
        return found["outcome"]
    judged = _judged(entries, found["products"], blocked,
                     lambda item: provider.refused.remaining(sp + ":" + item["itemId"]))
    simulated = page._simulated(server)
    store.put(sp, owner, validate_product_rules({}), judged, at=server.engine.clock().isoformat(),
              simulated=simulated, kind=search.LINKS, lines=judged["lines"])
    good = len(judged["candidates"])
    return dict(status="done" if good else "error", message=("จำลอง · " if simulated else "") + (
        f"ตรวจ {len(entries)} ลิงก์ ใช้ได้ {good} สินค้า" if good
        else "ยังไม่มีลิงก์ที่ใช้ได้ ดูเหตุผลของแต่ละลิงก์ด้านล่าง"))


def _url(entry):
    return api.product_url(entry["shopId"], entry["itemId"])


def _follow(entry, portal, cache):
    """A short link opened without any account's cookies, only as far as the address it leads to."""
    if entry["why"] or not entry["short"]:
        return entry
    key = ["short", entry["short"]]
    ids = cache.get(key)
    if not ids:
        try:
            ids = portal.resolve(entry["short"])
        except Exception:       # offline or Shopee slow
            return dict(entry, why=SHORT_UNREAD)
        if not ids:
            return dict(entry, why=SHORT_ELSEWHERE)
        cache.put(key, list(ids))
    return dict(entry, shopId=ids[0], itemId=ids[1])


def _already_read(store, sp, owner, now):
    """Products of this Shopee user's saved results that are still fresh, by address."""
    found = {}
    for preview in store.load().get("previews", {}).values():
        fresh = (now - datetime.fromisoformat(preview["updatedAt"])).total_seconds() < FRESH
        if fresh and (preview["account"], preview["owner"]) == (sp, owner):
            found.update({item["url"]: item for item in preview["items"]})
    return found


def _known_names(store, state):
    """Names seen before for a product, from any saved result or queued work."""
    seen = [i for p in store.load().get("previews", {}).values() for i in p["items"]]
    seen += [t["product"] for t in state["tasks"] if t.get("product")]
    return {product_history.url_of(p): p["name"] for p in seen if p.get("name")}


def _rows(portal, cache, pace, sp, owner, names):
    """The affiliate list's answer for these names, or None while this account's list walks are spaced."""
    groups = api.lookup_pages(names)
    key = [sp, owner, groups]
    rows = cache.get(key)
    if rows is not None:
        return rows
    if pace and pace.remaining(sp):
        return None
    if pace:
        pace.start(sp, search.WALK_GAP)
    rows = portal.fetch(groups)
    cache.put(key, rows)
    return rows


_READ = ("url", "shopId", "itemId", "name", "image", "shop", "price", "priceMax", "rate", "payout", "sold", "rating",
         "stock", "categoryId", "extra")


def _judged(entries, products, blocked, paused):
    """The products found, each with why it cannot be used, and what became of every pasted address."""
    anything, items, lines = validate_product_rules({}), {}, []
    for entry in entries:
        why, item = entry["why"], None if entry["why"] else products.get(_url(entry))
        if not why and not item:
            why = NOT_LISTED
        if item and item["url"] not in items:
            item = items[item["url"]] = {k: item.get(k) for k in _READ}
            leave_out(item, *(blocked(item) or verdict(item, anything)))
            if not item["reason"] and paused(item):
                leave_out(item, "held", "Shopee ไม่ออกลิงก์ให้ พักสินค้านี้ 1 วัน")
        elif item:
            why = "ซ้ำกับลิงก์ด้านบน"
        why = why or item["reason"]
        lines.append(dict(line=entry["line"], text=entry["text"], ok=not why, why=why,
                          name=(item or {}).get("name") or entry["name"][:120]))
    found = list(items.values())
    return dict(items=found, candidates=[i for i in found if not i["reason"]], lines=lines)
