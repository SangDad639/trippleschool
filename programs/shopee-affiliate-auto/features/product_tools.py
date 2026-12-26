"""The blacklist and the product history of the "สินค้า Shopee" page (part of features/products.py).

  blockProducts  {what: product|shop, resultId | taskId | text}   never choose this product, or anything of its shop:
                                    from a card, from the history, or from pasted addresses / an exported list.
  unblockProduct {what, id}         take one entry off the list again.
  GET /api/product-lists            both lists, and the same as text to copy or save.
  GET /api/product-history?row=&q=&before=   which product was used, when, for which set, with what result."""
import re
import time

import legs
from errors import ServiceError
import product_history
from product_lists import PRODUCT, SHOP, Blacklist, entry_of, read_text
import shopee_api as api
import shopee_search as search

FOLLOW_MAX, FOLLOW_SECONDS = 10, 40     # short links opened for one paste
_RESULT = re.compile(r"[a-f0-9]{32}")
_ROW = re.compile(r"[a-f0-9]{0,32}")
_CURSOR = re.compile(r"\d{4}-\d\d-\d\dT[0-9:.+\-]{5,30}\|[a-zA-Z0-9]{1,40}")


def counts(server):
    """Sizes for the screen; ``error`` when the saved list cannot be read (nothing is searched until it can)."""
    try:
        lists = Blacklist(server.engine.root).view()
    except ServiceError as exc:
        return dict(products=0, shops=0, error=str(exc))
    return dict(products=len(lists["products"]), shops=len(lists["shops"]), error="")


def _known_product(server, payload):
    """The product behind an id this server gave out."""
    result, task_id = payload.get("resultId"), payload.get("taskId")
    if isinstance(result, str) and _RESULT.fullmatch(result):
        item = search.Previews(server.engine.root).find(result)[1]
    elif isinstance(task_id, str) and _RESULT.fullmatch(task_id):
        with server.engine.lock:
            state = server.engine.get("state")
            task = next((t for t in state["tasks"] if t["id"] == task_id), None) or server.engine.history.full(task_id)
        item = (task or {}).get("product")
    else:
        item = None
    if not item:
        raise ValueError("ไม่พบสินค้านี้แล้ว เปิดหน้านี้ใหม่แล้วลองอีกครั้ง")
    return item


def _follower(server):
    """Opens a pasted short link: no account and no cookies, a few links and a limited time per paste."""
    from features import products as page
    opened, until = [], time.monotonic() + FOLLOW_SECONDS

    def follow(link):
        opened.append(link)
        if len(opened) > FOLLOW_MAX or time.monotonic() > until:
            raise ValueError(f"เปิดลิงก์ย่อได้ครั้งละไม่เกิน {FOLLOW_MAX} ลิงก์ วางที่เหลืออีกครั้ง")
        try:
            ids = page.follow_short(server, link)
        except Exception as exc:        # offline or Shopee slow
            raise ValueError("เปิดลิงก์ย่อไม่สำเร็จ ลองใหม่ หรือวางที่อยู่เต็มของหน้าสินค้า") from exc
        if not ids:
            raise ValueError("ลิงก์ย่อนี้ไม่ได้เปิดไปที่หน้าสินค้าของ shopee.co.th")
        return ids
    return follow


def block(server, payload):
    what = payload.get("what", PRODUCT)
    if what not in (PRODUCT, SHOP):
        raise ValueError("เลือกว่าจะไม่ใช้สินค้านี้หรือทั้งร้าน")
    if "text" in payload:
        entries, refused = read_text(payload["text"], what, _follower(server))
        if not entries:
            raise ValueError("ยังไม่ได้เพิ่ม · " + (f"บรรทัดที่ {refused[0]['line']}: {refused[0]['why']}" if refused
                                                 else "ไม่มีรายการในข้อความที่วาง"))
    else:
        entries, refused = [entry_of(_known_product(server, payload), what)], []
    store = Blacklist(server.engine.root)
    try:
        added = store.add(entries, server.engine.clock().isoformat())
    except ServiceError as exc:
        raise ValueError(str(exc)) from exc
    return dict(ok=True, added=added, already=len(entries) - added, refused=refused[:50], refusedCount=len(refused),
                queued=_queued(server, store.checker()))


def _queued(server, blocked):
    """Clips already made or being made from a blocked product. They are not stopped here: a person decides."""
    return sum(1 for t in server.engine.snapshot()["tasks"]
               if t["stage"] not in legs.TERMINAL and not legs.sent(t) and (t.get("product") or {}).get("itemId")
               and t["product"].get("shopId") and blocked(t["product"]))


def unblock(server, payload):
    try:
        found = Blacklist(server.engine.root).remove(payload.get("what"), payload.get("id"))
    except ServiceError as exc:
        raise ValueError(str(exc)) from exc
    if not found:
        raise ValueError("ไม่พบรายการนี้ในบัญชีดำแล้ว")
    return {"ok": True}


def read_lists(handler, query):
    store = Blacklist(handler.server.engine.root)
    try:
        lists = store.view()
        for product in lists["products"]:
            product["url"] = api.product_url(product["shopId"], product["itemId"])
        return handler.reply(dict(lists, text=store.text()))
    except ServiceError as exc:
        return handler.reply({"error": str(exc)}, 500)


def read_history(handler, query):
    row, text, before = ((query.get(k) or [""])[0] for k in ("row", "q", "before"))
    if not _ROW.fullmatch(row) or len(text) > 100 or (before and not _CURSOR.fullmatch(before)):
        return handler.reply({"error": "คำขอประวัติไม่ถูกต้อง"}, 400)
    engine = handler.server.engine
    found = product_history.page(engine, engine.snapshot(), row=row, text=text, before=before)
    try:
        blocked = Blacklist(engine.root).checker()
    except ServiceError:                # the page says so by itself; what was used can still be read
        return handler.reply(found)
    items = [dict(use, blocked=(blocked(use) or ("", ""))[1]) for use in found["items"]]
    return handler.reply(dict(found, items=items))


ACTIONS = {"blockProducts": block, "unblockProduct": unblock}
GETS = {"/api/product-lists": read_lists, "/api/product-history": read_history}
