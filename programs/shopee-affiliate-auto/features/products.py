"""Phase 4: the "สินค้า Shopee" page. Search and judge with one Shopee account and a set of rules,
then make the link for one chosen product, as two separate steps. See features/__init__.py.

  productPreview {account, rules}   search in the background with the Flow's own rules and limits
                                    (shopee_search.find); results kept per account and rules, each
                                    with a server id. Looking never counts a product as used.
  createLink     {resultId}         the link for exactly that shop/item, from the same Shopee user,
                                    followed to check it opens that product; kept for the Flow too.
  selectProduct  {resultId}         hand one product to the clip page (``state.selectedProduct``,
                                    read from Python with ``selected(server)``).
  clearProduct   {}                 forget the hand-over.
  GET /api/products?key=…|account=… one saved result set, with its links, paused products, the blacklist as it is
                                    now and where each product was last used (``kind=links``: pasted addresses).
  importProducts, blockProducts, unblockProduct and their GETs: features/product_links.py and product_tools.py.

Slow work runs in a thread that reserves the account in ``engine.busy`` (so the queue does not search
with it at the same time) and never holds ``engine.lock`` while Chrome or Codex works.
"""
from contextlib import nullcontext
import re
import threading
import time

import capabilities
from features import product_links, product_tools
import product_history
from product_judge import BLOCKED, LABELS, removed
from product_lists import Blacklist
import shopee_api as api
import shopee_portal
import shopee_search as search
from errors import ServiceError
from product_rules import split_terms, validate_product_rules
from storage import read, write

SELECTED = "selected-product.json"
_KEY = re.compile(r"[a-f0-9]{24}")
_RESULT = re.compile(r"[a-f0-9]{32}")
BUSY = "บัญชีนี้กำลังทำงานอยู่ รอให้ขั้นตอนปัจจุบันจบแล้วลองใหม่"
CAPTCHA = ("Shopee ขอให้ยืนยันตัวตน พักงานของบัญชีนี้ไว้แล้ว ไปที่หน้าเชื่อมต่อบัญชี "
           "กดเข้าสู่ระบบ Shopee แล้วยืนยันในหน้าต่างที่เปิด")
LOGIN = "กรุณาเข้าสู่ระบบ Shopee Affiliate อีกครั้งที่หน้าเชื่อมต่อบัญชี พักงานของบัญชีนี้ไว้แล้ว"
GAVE_UP = ("ค้นหาไม่สำเร็จ 5 ครั้งติดกัน หยุดค้นหาด้วยบัญชีนี้ไว้ก่อน "
           "กดเข้าสู่ระบบ Shopee ที่หน้าเชื่อมต่อบัญชีใหม่ แล้วลองอีกครั้ง")
RECHECK = "เอาออกจากบัญชีดำแล้ว กดค้นหาใหม่เพื่อตรวจกฎที่เหลือ"
SIM_SHOP = "1000"


def _background(work):
    threading.Thread(target=work, daemon=True).start()


# ----- shared pieces ----------------------------------------------------------------------------

def _root(server):
    return server.engine.root


def _jobs(server):
    """What the page is doing per Shopee account. Read and written under ``engine.lock``."""
    if not hasattr(server, "product_jobs"):
        server.product_jobs = {}
    return server.product_jobs


def _minutes(seconds):
    return max(1, round(seconds / 60))


def _shopee_account(state, account_id):
    account = next((a for a in state["accounts"] if a["id"] == account_id), None)
    if not account or account["service"] != "sp":
        raise ValueError("เลือกบัญชี Shopee ก่อน")
    if not account.get("connected"):
        raise ValueError("บัญชี Shopee นี้ยังไม่ได้เชื่อม กดเข้าสู่ระบบที่หน้าเชื่อมต่อบัญชีก่อน")
    return account


def _ready_to_ask(server, state, account):
    """Why Shopee must not be asked with this account right now, or ""."""
    sp = account["id"]
    hold = state["holds"].get(sp)
    if hold == "captcha":
        return "Shopee ขอให้ยืนยันตัวตน ไปที่หน้าเชื่อมต่อบัญชี กดเข้าสู่ระบบ Shopee แล้วยืนยันก่อน"
    if hold == "login":
        return "กรุณาเข้าสู่ระบบ Shopee Affiliate อีกครั้งที่หน้าเชื่อมต่อบัญชีก่อน"
    paused = server.engine.provider.cooldown.remaining(sp)
    if paused:
        return f"Shopee จำกัดการใช้งานบัญชีนี้ชั่วคราว ลองใหม่ในอีก {_minutes(paused)} นาที"
    return ""


def _simulated(server):
    return getattr(server.engine.provider, "MODE", "") == "simulation"


class _SimPortal:
    """Pretend Shopee for simulate.py: no browser, no network, every name says จำลอง."""
    def fetch(self, groups):
        rows = []
        for n in range(1, 9):
            item, low = str(90000 + n), (99 + 40 * n) * api.PRICE_SCALE
            rows.append({"item_id": item, "default_commission_rate": f"{4 + n}%", "batch_item_for_item_card_full": {
                "itemid": item, "shopid": SIM_SHOP, "name": f"สินค้าจำลอง {n}", "price": low, "price_min": low,
                "price_max": low, "historical_sold": 30 * n, "stock": 0 if n == 8 else 10,
                "catid": 100636 if n % 2 else 100630, "item_rating": {"rating_star": 3.9 + n / 10},
                "image": "sim-" + item, "shop_name": "ร้านจำลอง"}})
        return rows

    def link(self, shop_id, item_id):
        return "https://s.shopee.co.th/sim" + item_id

    def resolve(self, link):
        item = link.rsplit("sim", 1)[-1]
        return (SIM_SHOP, item) if item.isdigit() else None


def _sim_classify(products, terms):
    return {p["url"]: {"version": 1, "terms": split_terms(terms), "matched": True,
                       "reason": "จำลอง · ไม่ได้ตรวจด้วย AI"} for p in products}


def _tools(server, account, folder):
    """``(portal context, classify)``: the real ones, or pretend ones in simulation."""
    provider = server.engine.provider
    if _simulated(server):
        return nullcontext(_SimPortal()), _sim_classify
    return provider.open_portal(account), provider.classify(folder)


def follow_short(server, link):
    """``(shopId, itemId)`` a short link opens, or None. No account, no cookies; pretend in simulation."""
    if _simulated(server):
        return _SimPortal().resolve(link)
    return shopee_portal.resolve_short_link(link)


def _hold(engine, sp, kind):
    """Pause everything that uses this Shopee account until it is signed in again."""
    with engine.lock:
        state = engine.get("state")
        state["holds"][sp] = kind
        engine.commit(state)


def _start(server, sp, job, work):
    """Reserve the account, record the job, and run ``work`` in the background."""
    engine = server.engine
    with engine.lock:
        if sp in engine.busy:
            raise ValueError(BUSY)
        engine.busy.add(sp)
        _jobs(server)[sp] = dict(job, status="running", at=time.time())

    def run():
        try:
            outcome = work()
        except Exception as exc:        # never leave the page spinning: say what happened
            outcome = dict(status="error", message="ทำรายการไม่สำเร็จ · " + str(exc)[:200])
        finally:
            with engine.lock:
                engine.busy.discard(sp)
        with engine.lock:
            _jobs(server)[sp] = dict(job, **outcome, at=time.time())
    _background(run)


def _human(server, sp, exc):
    """A wall only a person can pass: pause the account and say what to do."""
    if exc.kind == "captcha":
        _hold(server.engine, sp, "captcha")
        return dict(status="hold", message=CAPTCHA)
    _hold(server.engine, sp, "login")
    return dict(status="hold", message=LOGIN)


# ----- productPreview -----------------------------------------------------------------------------

def preview(server, payload):
    if getattr(server, "ui_only", False):
        raise ValueError("ขณะนี้เปิดเฉพาะหน้าตั้งค่า ยังค้นหาสินค้าไม่ได้")
    state = server.engine.snapshot()
    account = _shopee_account(state, payload.get("account"))
    rules = validate_product_rules(payload.get("rules") or {})
    sp, owner = account["id"], account.get("email")
    if search.Previews(_root(server)).given_up(sp, account.get("checkedAt")):
        raise ValueError(GAVE_UP)
    refusal = _ready_to_ask(server, state, account)
    if refusal:
        raise ValueError(refusal)
    key = search.preview_key(sp, owner, rules)
    _start(server, sp, dict(kind="preview", key=key, message="กำลังค้นหาสินค้า Shopee…"),
           lambda: _search(server, account, rules, key))
    return {"ok": True, "key": key}


def _ask(server, account, folder, work):
    """``work(portal, classify, pace)`` with this account's Shopee; its answer, or ``{"outcome"}`` for the page when
    Shopee or the AI refused. ``{"wait"}`` in the answer becomes an outcome too."""
    provider, sp = server.engine.provider, account["id"]
    store, simulated = search.Previews(_root(server)), _simulated(server)
    portal, classify = _tools(server, account, folder)
    try:
        with provider.account_lock(sp), portal as opened:
            found = work(opened, classify, None if simulated else provider.pace)
    except api.ShopeeBusy as busy:
        provider.cooldown.wall(sp, busy.seconds)
        return dict(outcome=dict(status="wait", message="Shopee จำกัดการใช้งานชั่วคราว พักบัญชีนี้ "
                                 f"{_minutes(provider.cooldown.remaining(sp))} นาที แล้วค่อยลองใหม่"))
    except ServiceError as exc:
        if exc.account == "codex":
            return dict(outcome=dict(status="error", message=str(exc)))
        if exc.kind in ("captcha", "login"):
            return dict(outcome=_human(server, sp, exc))
        return dict(outcome=_failed(store, sp, account, exc))
    except Exception as exc:
        return dict(outcome=_failed(store, sp, account, exc))
    if "wait" in found:
        return dict(outcome=dict(status="wait", retryAt=time.time() + found["wait"], message=(
            f"เพิ่งค้นหาด้วยบัญชีนี้ไป รออีก {found['wait']} วินาที แล้วกดอีกครั้ง")))
    store.succeeded(sp)
    provider.cooldown.calm(sp)
    return found


def _search(server, account, rules, key):
    provider, sp, owner = server.engine.provider, account["id"], account.get("email")

    def work(portal, classify, pace):
        return search.find(sp, owner, rules, portal, classify, provider.cache, refused=provider.refused, pace=pace,
                           blocked=Blacklist(_root(server)).checker())
    found = _ask(server, account, _root(server) / "product-previews" / key, work)
    if "outcome" in found:
        return found["outcome"]
    simulated = _simulated(server)
    done = search.Previews(_root(server)).put(sp, owner, rules, found, at=server.engine.clock().isoformat(),
                                              simulated=simulated)
    message = (f"พบ {done['total']} รายการ ผ่านกฎ {done['passed']} รายการ" if done["total"]
               else "ไม่พบสินค้าจากคำค้นนี้ ลองเปลี่ยนคำค้นหรือกฎ")
    return dict(status="done", message=("จำลอง · " if simulated else "") + message)


def _failed(store, sp, account, exc):
    count = store.failed(sp, account.get("checkedAt"))
    if count >= search.Previews.GIVE_UP:
        return dict(status="error", message=GAVE_UP)
    return dict(status="error", message=f"ค้นหาไม่สำเร็จ (ครั้งที่ {count}/{search.Previews.GIVE_UP}) · {str(exc)[:150]}")


# ----- createLink ---------------------------------------------------------------------------------

def _result(server, state, result_id):
    """The saved result, its account and the item, checked to still belong to the same Shopee user."""
    if not isinstance(result_id, str) or not _RESULT.fullmatch(result_id):
        raise ValueError("ไม่พบสินค้านี้ในผลค้นหา กดค้นหาใหม่")
    found, item = search.Previews(_root(server)).find(result_id)
    if not item:
        raise ValueError("ไม่พบสินค้านี้ในผลค้นหา กดค้นหาใหม่")
    account = _shopee_account(state, found["account"])
    if account.get("email") != found["owner"]:
        raise ValueError("ผู้ใช้ Shopee ของบัญชีนี้เปลี่ยนไปแล้ว ค้นหาใหม่ก่อนสร้างลิงก์")
    item = _current(item, Blacklist(_root(server)).checker())
    if item["reason"]:
        raise ValueError("สินค้านี้ไม่ผ่านกฎ · " + item["reason"])
    return found, account, item


def _current(item, blocked):
    """A saved result as the blacklist stands now, which may have changed since the search."""
    hit = blocked(item)
    if hit:
        return dict(item, rule=hit[0], reason=hit[1])
    # Blocked then, not now: the other rules and the AI never looked at it.
    return dict(item, rule="recheck", reason=RECHECK) if item.get("rule") in BLOCKED else item


def create_link(server, payload):
    if getattr(server, "ui_only", False):
        raise ValueError("ขณะนี้เปิดเฉพาะหน้าตั้งค่า ยังสร้างลิงก์ไม่ได้")
    state = server.engine.snapshot()
    found, account, item = _result(server, state, payload.get("resultId"))
    sp, provider = account["id"], server.engine.provider
    known = search.LinkMemory(_root(server)).get(sp, found["owner"], item)
    if known and known["checked"] == "same":
        return {"ok": True, "link": known["link"]}
    paused = provider.refused.remaining(sp + ":" + item["itemId"])
    if paused:
        raise ValueError(f"Shopee ไม่ออกลิงก์ให้สินค้านี้ พักไว้อีก {_minutes(paused)} นาที เลือกสินค้าอื่นแทน")
    refusal = _ready_to_ask(server, state, account)
    if refusal:
        raise ValueError(refusal)
    _start(server, sp, dict(kind="link", key=found["key"], resultId=item["id"], message="กำลังสร้างลิงก์…"),
           lambda: _link(server, account, found["owner"], item))
    return {"ok": True, "started": True}


def _link(server, account, owner, item):
    provider, sp = server.engine.provider, account["id"]
    portal, _ = _tools(server, account, _root(server) / "product-previews")
    try:
        with provider.account_lock(sp), portal as opened:
            made = search.make_link(opened, item, memory=search.LinkMemory(_root(server)), sp=sp, owner=owner)
    except api.LinkRejected as exc:
        provider.refused.start(sp + ":" + item["itemId"], search.REFUSED_FOR)
        return dict(status="error", message=str(exc) + " พักสินค้านี้ 1 วัน เลือกสินค้าอื่นแทน")
    except api.ShopeeBusy as busy:
        provider.cooldown.wall(sp, busy.seconds)
        return dict(status="wait", message="Shopee จำกัดการใช้งานชั่วคราว พักบัญชีนี้ "
                                           f"{_minutes(provider.cooldown.remaining(sp))} นาที แล้วค่อยลองใหม่")
    except ServiceError as exc:
        if exc.kind in ("captcha", "login"):
            return _human(server, sp, exc)
        return dict(status="error", message="สร้างลิงก์ไม่สำเร็จ · " + str(exc)[:200])
    if made["checked"] != "same":
        return dict(status="done", message="ได้ลิงก์แล้ว แต่ยังเปิดตรวจปลายทางไม่ได้ ลองกดสร้างลิงก์อีกครั้งภายหลัง")
    if _simulated(server):
        return dict(status="done", message="จำลอง · ได้ลิงก์จำลอง ไม่ได้สร้างลิงก์จริง")
    return dict(status="done", message="ได้ลิงก์แล้ว เปิดตรงสินค้านี้")


# ----- hand-over to the clip page -------------------------------------------------------------------

_CARRIED = ("shopId", "itemId", "name", "image", "shop", "price", "priceMax", "rate", "payout", "sold",
            "rating", "extra")


def select(server, payload):
    state = server.engine.snapshot()
    found, account, item = _result(server, state, payload.get("resultId"))
    chosen = dict({k: item.get(k) for k in _CARRIED}, resultId=item["id"], previewKey=found["key"],
                  account=account["id"], owner=found["owner"],
                  productUrl=api.product_url(item["shopId"], item["itemId"]),
                  simulated=bool(found.get("simulated")), selectedAt=server.engine.clock().isoformat())
    write(_root(server) / SELECTED, chosen)
    return {"ok": True, "selectedProduct": selected(server, state)}


def clear(server, payload):
    (_root(server) / SELECTED).unlink(missing_ok=True)
    return {"ok": True}


def selected(server, state=None):
    """The product chosen for the clip page, or None. ``affiliate`` is the link made for it ("" until
    then); ``ready`` is True only with a link that was followed to this very product, from the same Shopee user that
    is still connected, and while neither the product nor its shop is on the blacklist."""
    try:
        chosen = read(_root(server) / SELECTED)
    except (OSError, ValueError):
        return None
    if not isinstance(chosen, dict) or not all(k in chosen for k in ("account", "owner", "shopId", "itemId")):
        return None
    state = state or server.engine.snapshot()
    account = next((a for a in state["accounts"] if a["id"] == chosen.get("account")), None)
    made = search.LinkMemory(_root(server)).get(chosen["account"], chosen["owner"], chosen)
    note = ""
    if not account or not account.get("connected") or account.get("email") != chosen["owner"]:
        note = "บัญชี Shopee ที่ค้นสินค้านี้ไม่ได้เชื่อมอยู่แล้ว ค้นหาและเลือกใหม่"
    elif why := _why_blocked(server, chosen):
        note = why + " เลือกสินค้าอื่น หรือเอาออกจากบัญชีดำก่อน"
    elif not made:
        note = "ยังไม่มีลิงก์ Affiliate กดสร้างลิงก์ที่หน้าสินค้า Shopee"
    elif made["checked"] != "same":
        note = "ลิงก์นี้ยังไม่ได้ตรวจว่าเปิดไปสินค้านี้ กดตรวจลิงก์อีกครั้งที่หน้าสินค้า Shopee"
    return dict(chosen, affiliate=made["link"] if made else "", linkCheck=made["checked"] if made else "",
                ready=not note, note=note)


# ----- reading back -------------------------------------------------------------------------------

def _why_blocked(server, item):
    try:
        return (Blacklist(_root(server)).checker()(item) or ("", ""))[1]
    except ServiceError as exc:
        return str(exc)


def _shown(server, found):
    provider, memory = server.engine.provider, search.LinkMemory(_root(server))
    blocked = Blacklist(_root(server)).checker()
    used = product_history.latest(server.engine.snapshot(), {item["url"] for item in found["items"]})
    items = []
    for item in found["items"]:
        made = memory.get(found["account"], found["owner"], item)
        paused = provider.refused.remaining(found["account"] + ":" + item["itemId"])
        items.append(dict(_current(item, blocked), link=made and dict(link=made["link"], checked=made["checked"]),
                          pausedFor=paused, categoryName=api.category_name(item.get("categoryId")),
                          lastUse=used.get(item["url"])))
    return dict(found, items=items, passed=sum(not i["reason"] for i in items), removed=removed(items))


def read_results(handler, query):
    store = search.Previews(_root(handler.server))
    key = (query.get("key") or [""])[0]
    account = (query.get("account") or [""])[0]
    kind = search.LINKS if query.get("kind") == [search.LINKS] else search.SEARCH
    if key and not _KEY.fullmatch(key):
        return handler.reply({"error": "ไม่พบผลค้นหานี้"}, 404)
    if not key:
        key = next((p["key"] for p in store.summaries() if p["account"] == account
                    and p.get("kind", search.SEARCH) == kind), "")
    found = store.get(key) if key else None
    try:
        return handler.reply({"preview": _shown(handler.server, found) if found else None})
    except ServiceError as exc:         # the blacklist cannot be read: nothing is shown as usable
        return handler.reply({"error": str(exc)}, 500)


def public(server, state):
    with server.engine.lock:
        jobs = {k: dict(v) for k, v in _jobs(server).items()}
    return {"productPage": {"jobs": jobs, "previews": search.Previews(_root(server)).summaries(),
                            "categoryNames": api.CATEGORY_NAMES, "ruleLabels": LABELS,
                            "blacklist": product_tools.counts(server)},
            "selectedProduct": selected(server, state)}


ACTIONS = {"productPreview": preview, "createLink": create_link, "selectProduct": select, "clearProduct": clear,
           "importProducts": product_links.start, **product_tools.ACTIONS}
GETS = {"/api/products": read_results, **product_tools.GETS}
STREAMS = {}
REFUSALS = {"productPreview": lambda caps, payload, state: capabilities.reason(caps, "search"),
            "importProducts": lambda caps, payload, state: capabilities.reason(caps, "search"),
            "createLink": lambda caps, payload, state: capabilities.reason(caps, "makeLink")}
