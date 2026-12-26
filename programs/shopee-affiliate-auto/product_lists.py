"""The blacklist ("บัญชีดำ"): products and shops that are never chosen, by the queue or on the page.

Kept in product-lists.json by Shopee's own numbers, so a renamed product or shop stays blocked. As text, one per
line, tab between the parts; the same text can be pasted back:
    สินค้า<TAB>https://shopee.co.th/product/7/11<TAB>name
    ร้าน<TAB>7<TAB>name
A line may also be just a Shopee address: a product blocks that product, /shop/<number> blocks that shop."""
from pathlib import Path
import re

import shopee_api as api
from product_store import Kept
from storage import write

PRODUCT, SHOP = "product", "shop"
MAX_EACH = 2000
MAX_TEXT, MAX_LINES = 200_000, 4000
_NUMBER = re.compile(r"[1-9][0-9]{0,19}")
_WORDS = {"สินค้า": PRODUCT, "product": PRODUCT, "ร้าน": SHOP, "shop": SHOP}


def product_key(item):
    return f"{item['shopId']}/{item['itemId']}"


def _name(value):
    return " ".join(str(value or "").split())[:200]


def _entry(what, shop_id, item_id="", name=""):
    if not _NUMBER.fullmatch(str(shop_id)) or (what == PRODUCT and not _NUMBER.fullmatch(str(item_id))):
        raise ValueError("เลขสินค้าหรือเลขร้านไม่ถูกต้อง")
    found = dict(what=what, shopId=str(shop_id), name=_name(name))
    return {**found, "itemId": str(item_id)} if what == PRODUCT else found


def entry_of(item, what):
    """The entry that blocks a product this program already knows, or its whole shop."""
    if what not in (PRODUCT, SHOP):
        raise ValueError("เลือกว่าจะไม่ใช้สินค้านี้หรือทั้งร้าน")
    return _entry(what, item.get("shopId"), item.get("itemId"), item.get("name" if what == PRODUCT else "shop"))


def _line(line, what, follow):
    parts = [p.strip() for p in line.split("\t")]
    chosen = _WORDS.get(parts[0].casefold())
    if chosen:
        parts = parts[1:] or [""]
    if chosen == SHOP and _NUMBER.fullmatch(parts[0]):
        return _entry(SHOP, parts[0], name=" ".join(parts[1:]))
    found, words = api.addresses(parts[0])
    if chosen and len(found) == 1 and not words:        # a saved line: what follows is the name, whatever is in it
        words = " ".join(parts[1:])
    else:
        found, words = api.addresses(" ".join(parts))
    if len(found) != 1:
        raise ValueError("ไม่พบลิงก์ Shopee ในบรรทัดนี้" if not found else "ใส่ลิงก์บรรทัดละ 1 ลิงก์")
    what = chosen or what
    if what == SHOP:
        return _entry(SHOP, api.pasted_shop(found[0]), name=words if chosen else "")
    try:
        named = api.pasted_product(found[0])
    except ValueError as exc:
        if chosen or str(exc) != api.NOT_PRODUCT:
            raise
        return _entry(SHOP, api.pasted_shop(found[0]))      # a bare /shop/<number> address
    if "short" in named:
        named = dict(zip(("shopId", "itemId"), follow(named["short"])))
    return _entry(PRODUCT, named["shopId"], named["itemId"], words or named.get("name"))


def _no_follow(link):
    raise ValueError(api.OTHER_SHORT)


def read_text(text, what=PRODUCT, follow=_no_follow):
    """``(entries, refused)`` from pasted text. ``refused`` says for each bad line which one and why; nothing in it
    is guessed. ``what`` is meant by a product address that stands alone; ``follow`` opens a short link."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("วางลิงก์สินค้าหรือรายการก่อน")
    lines = text.replace("\ufeff", "").splitlines()
    if len(text) > MAX_TEXT or len(lines) > MAX_LINES:
        raise ValueError(f"รายการยาวเกินไป แบ่งครั้งละไม่เกิน {MAX_LINES:,} บรรทัด")
    entries, refused = [], []
    for n, line in enumerate(lines, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            entries.append(_line(line.strip(), what, follow))
        except ValueError as exc:
            refused.append(dict(line=n, text=line.strip()[:120], why=str(exc)))
    return entries, refused


class Blacklist(Kept):
    WHAT = "บัญชีดำ"

    def __init__(self, root):
        super().__init__(Path(root) / "product-lists.json")

    def _both(self):
        data = self.load()
        return dict(data.get("products") or {}), dict(data.get("shops") or {})

    def add(self, entries, at):
        """How many were new. A name is filled in when the saved one had none."""
        with self.lock:
            products, shops = self._both()
            before = len(products) + len(shops)
            for entry in entries:
                group = products if entry["what"] == PRODUCT else shops
                key = product_key(entry) if entry["what"] == PRODUCT else entry["shopId"]
                known = group.get(key)
                kept = {k: v for k, v in entry.items() if k != "what"}
                group[key] = {**known, "name": known.get("name") or kept["name"]} if known else {**kept, "at": at}
            if max(len(products), len(shops)) > MAX_EACH:
                raise ValueError(f"บัญชีดำเก็บได้ไม่เกิน {MAX_EACH:,} สินค้า และ {MAX_EACH:,} ร้าน "
                                 "เอารายการเก่าออกก่อน")
            write(self.path, dict(products=products, shops=shops))
            return len(products) + len(shops) - before

    def remove(self, what, key):
        """True when it was there."""
        with self.lock:
            products, shops = self._both()
            group = {PRODUCT: products, SHOP: shops}.get(what, {})
            if group.pop(key if isinstance(key, str) else "", None) is None:
                return False
            write(self.path, dict(products=products, shops=shops))
            return True

    def _stamp(self):
        """Changes when the saved list does."""
        try:
            seen = self.path.stat()
        except FileNotFoundError:
            return None
        except OSError:
            return object()     # equal to nothing, so the list is read again
        return seen.st_mtime_ns, seen.st_size, seen.st_ino

    def checker(self):
        """``check(item) -> (code, why) | None``. It follows the saved list: what is blocked while a search is
        running counts for that search too. A list that cannot be read is an error here, never "nothing blocked"."""
        seen = self._stamp()
        products, shops = self._both()

        def check(item):
            nonlocal seen, products, shops
            now = self._stamp()
            if now != seen:
                (products, shops), seen = self._both(), now
            if product_key(item) in products:
                return "blockedProduct", "สินค้านี้อยู่ในบัญชีดำ"
            if item["shopId"] in shops:
                return "blockedShop", "ร้านนี้อยู่ในบัญชีดำ"
            return None
        return check

    def view(self):
        """Both lists for the screen, the newest first."""
        def newest(group):
            return sorted((dict(entry, id=key) for key, entry in group.items()),
                          key=lambda e: (e.get("at") or "", e["id"]), reverse=True)
        products, shops = self._both()
        return dict(products=newest(products), shops=newest(shops))

    def text(self):
        """Everything as text that ``read_text`` takes back unchanged."""
        lists = self.view()
        lines = ["\t".join(("สินค้า", api.product_url(p["shopId"], p["itemId"]), p.get("name") or ""))
                 for p in lists["products"]]
        lines += ["\t".join(("ร้าน", s["shopId"], s.get("name") or "")) for s in lists["shops"]]
        return "\n".join(line.rstrip("\t") for line in lines)
