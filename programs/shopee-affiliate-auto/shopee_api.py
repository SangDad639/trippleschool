"""What Shopee Affiliate's web portal asks for and answers. No browser and no network here.

Ported from Triple Bot (shopee_offers.py), where these shapes and limits were measured on live
accounts in 2026. Only what product search and one short link need is kept.
"""
import json
import re
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

IMG_HOST = "https://down-th.img.susercontent.com/file/"
PRICE_SCALE = 100_000           # prices arrive as baht x 100000
ANTIBOT = 90309999              # Shopee's "you look like a robot" refusal
LIST_DENIED = "เข้าสู่ระบบแล้วแต่ยังอ่านรายการสินค้าไม่ได้ ตรวจว่าบัญชีนี้สมัคร Shopee Affiliate แล้ว"


def listing_only_failure(account):
    """A known profile was read successfully but its offer list refused access.

    Older versions persisted this as a login hold. Never treat a missing identity,
    a changed owner or an ordinary sign-out as a list-only failure.
    """
    return bool(account and account.get("service") == "sp" and not account.get("standIn")
                and account.get("checkedAt") and account.get("email")
                and account.get("owner") == account["email"]
                and account.get("error") == LIST_DENIED)


OFFER_LIST_PATH = "/api/v3/offer/product/list"
PAGE_SIZE = 20
MAX_CALLS = 10                  # list calls per search; the account was walled on the 15th
FILTER_COMM_XTRA = 2            # the portal's own "ค่าคอมพิเศษ" box
FEEDS = (2, 7, 0)               # best sellers, extra commission, everything
# The portal cannot sort by rating or by several things at once: those two orders walk its nearest list.
_SORT = {"payout": 5, "rate": 5, "sold": 2, "low": 4, "high": 3, "rating": 2, "balanced": 5}
RELEVANCE = 1
CATEGORY_LIST = 3
# A list row carries only the number of its category. These two names were read off the portal's own tabs;
# no other name is known, and none is made up.
CATEGORY_NAMES = {"100630": "ความงามและของใช้ส่วนตัว", "100636": "เครื่องใช้ในบ้าน"}
KEYWORD_MAX = 400               # the portal takes up to 500 characters
_SHORT_LINK = re.compile(r"https://s\.shopee\.co\.th/[A-Za-z0-9_-]+")
# Where a short link may lead, measured on Triple Bot (shopee_links.py, 2026-09-24): the first
# ``Location`` of s.shopee.co.th/<code> is shopee.co.th/opaanlp/<shop>/<item>?...
SHORT_HOST = "s.shopee.co.th"
PRODUCT_HOSTS = frozenset({"shopee.co.th", "www.shopee.co.th"})
REDIRECT_HOSTS = PRODUCT_HOSTS | {SHORT_HOST}
_PATH_IDS = re.compile(r"^/(?:universal-link/)?(?:product|opaanlp)/([0-9]{1,20})/([0-9]{1,20})(?:/|$)")
_SLUG_IDS = re.compile(r"-i\.([0-9]{1,20})\.([0-9]{1,20})/?$")


class ShopeeBusy(Exception):
    """Shopee is refusing for a while; only waiting helps."""
    def __init__(self, reason, seconds):
        super().__init__("Shopee จำกัดการใช้งานชั่วคราว (" + reason + ")")
        self.reason, self.seconds = reason, seconds


class LinkRejected(Exception):
    """Shopee would not give a link for this product. Another product may still work."""


def offer_url(*, keyword="", category="", list_type=0, sort_type=RELEVANCE, page=0, extra=False):
    params = {"list_type": CATEGORY_LIST if category else list_type}
    if category:
        params.update(match_type=2, match_id=category)
    if keyword:
        params["keyword"] = keyword
    params.update(sort_type=sort_type, page_offset=page * PAGE_SIZE, page_limit=PAGE_SIZE)
    if not keyword:
        params["client_type"] = 1       # a keyword search with it answers "error_not_found"
    if extra:
        params["filter_types"] = FILTER_COMM_XTRA
    return OFFER_LIST_PATH + "?" + urlencode(params)


def search_pages(terms, order, extra, categories=()):
    """Groups of list addresses, one group per keyword (or feed), never more than MAX_CALLS in all.
    Shopee has no list for a keyword inside a category: with keywords, the category only sorts out what came back."""
    ordered = _SORT[order]
    if categories and not terms:
        pages = max(1, min(3, MAX_CALLS // len(categories)))
        return [[offer_url(category=c, sort_type=ordered, page=n, extra=extra) for n in range(pages)]
                for c in categories]
    if not terms:
        return [[offer_url(list_type=feed, sort_type=ordered, page=n, extra=extra) for n in range(2)]
                for feed in FEEDS]
    share = max(1, MAX_CALLS // len(terms))
    also_sorted = 1 if share >= 2 else 0
    relevant = max(1, min(3, share - also_sorted))
    groups = []
    for term in terms:
        groups.append([offer_url(keyword=term, page=n, extra=extra) for n in range(relevant)])
        if also_sorted:
            groups.append([offer_url(keyword=term, sort_type=ordered, extra=extra)])
    return groups


def lookup_pages(names):
    """One relevance search per product name. Shopee finds nothing by a product's number."""
    return [[offer_url(keyword=name[:KEYWORD_MAX])] for name in names]


def product_url(shop_id, item_id):
    return f"https://shopee.co.th/product/{shop_id}/{item_id}"


def _number(value):
    text = re.sub(r"[^0-9.]", "", str(value if value is not None else ""))
    try:
        return float(text)
    except ValueError:
        return None


def _baht(value):
    number = _number(value)
    if not number or str(value).strip().startswith("-"):
        return None
    return round(number / PRICE_SCALE, 2) or None


def product(row, *, extra):
    """One list row as the program's product, or None when it names no product."""
    card = row.get("batch_item_for_item_card_full") or {}
    item_id, shop_id = str(card.get("itemid") or row.get("item_id") or ""), str(card.get("shopid") or "")
    if not item_id.isdigit() or not shop_id.isdigit():
        return None
    price = _baht(card.get("price_min") or card.get("price"))
    rate = _number(row.get("default_commission_rate") or row.get("seller_commission_rate"))
    rating = card.get("item_rating")
    if isinstance(rating, dict):
        rating = rating.get("rating_star")
    image = str(card.get("image") or next(iter(card.get("images") or []), ""))
    if image and not image.startswith("http"):
        image = IMG_HOST + image
    return dict(url=product_url(shop_id, item_id), shopId=shop_id, itemId=item_id,
                name=" ".join(str(card.get("name") or "").split())[:300], image=image,
                shop=str(card.get("shop_name") or "")[:80],
                price=price, priceMax=_baht(card.get("price_max")) or price, rate=rate,
                payout=round(price * rate / 100, 2) if price and rate is not None else None,
                sold=int(_number(card.get("historical_sold")) or 0),
                rating=round(_number(rating) or 0, 2),
                stock=card.get("stock"), categoryId=_category(card.get("catid")), extra=extra)


def _category(value):
    text = str(value if type(value) in (int, str) else "")
    return text if text.isdigit() and int(text) else ""


def category_name(category_id):
    return CATEGORY_NAMES.get(category_id, "")


def products(rows, *, extra):
    found = {}
    for row in rows:
        item = product(row, extra=extra)
        if item:
            found.setdefault(item["url"], item)
    return list(found.values())


def link_from_reply(body, shop_id, item_id):
    """``(short link, "")`` from the custom link page's reply, else ``("", why)``."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError):
        return "", "unreadable"
    if not isinstance(data, dict):
        return "", "unreadable"
    if ANTIBOT in (data.get("error"), data.get("3")):
        signed_in = data.get("is_login", data.get("2"))
        return "", "antibot" if signed_in else "login"
    rows = (data.get("data") or {}).get("batchCustomLink") if isinstance(data.get("data"), dict) else None
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        return "", "unreadable"
    row = rows[0]
    short = str(row.get("shortLink") or "").strip()
    if row.get("failCode") not in (0, "0", None) or not _SHORT_LINK.fullmatch(short):
        return "", "rejected"
    # Shopee's long link must name exactly this product. A reply without one proves nothing by itself:
    # the caller follows the short link before it is used (shopee_search.make_link).
    named = str(row.get("longLink") or "").strip()
    if named and item_ids(named) != (shop_id, item_id):
        return "", "other_product"
    return short, ""


def is_short_link(value):
    return isinstance(value, str) and bool(_SHORT_LINK.fullmatch(value))


def item_ids(url, _depth=0):
    """``(shopId, itemId)`` named by a shopee.co.th product address, else None. A ``redir=``
    wrapper is opened once. Ids on any other host are not Shopee's to vouch for."""
    try:
        parts = urlsplit(str(url or "").strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or (parts.hostname or "").lower() not in PRODUCT_HOSTS:
        return None
    path = unquote(parts.path)
    found = _PATH_IDS.match(path) or _SLUG_IDS.search(path)
    if found:
        return found.group(1), found.group(2)
    inner = (parse_qs(parts.query).get("redir") or [""])[0]
    return item_ids(inner, 1) if inner and not _depth else None


def may_follow(url):
    """A redirect hop is requested only when it stays on Shopee's own hosts over http(s)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and (parts.hostname or "").lower() in REDIRECT_HOSTS


# ----- addresses a person pasted --------------------------------------------------------------------

NOT_SHOPEE = "ไม่ใช่ลิงก์ของ shopee.co.th"
OTHER_SHORT = "ลิงก์ย่อแบบนี้ตรวจไม่ได้ เปิดในเบราว์เซอร์ก่อน แล้วคัดลอกที่อยู่ของหน้าสินค้ามาวาง"
NOT_PRODUCT = "ลิงก์นี้ไม่ใช่หน้าสินค้า เปิดหน้าสินค้าแล้วคัดลอกที่อยู่มาวาง"
_OTHER_SHORT_HOSTS = frozenset({"shp.ee", "th.shp.ee", "shope.ee", "th.shope.ee"})
_ID = r"([1-9][0-9]{0,19})"
_PASTED_PATH = re.compile(rf"/(?:universal-link/)?(?:product|opaanlp)/{_ID}/{_ID}/?")
_PASTED_SLUG = re.compile(rf"/([^/]*)-i\.{_ID}\.{_ID}/?")
_SHOP_PATH = re.compile(rf"/shop/{_ID}(?:/[^/]*)?/?")
# Without https:// everything written up against the name is taken too, so the host check sees "not" in notshopee.co.th.
_ADDRESS = re.compile(r"https?://\S+|(?<![\w.@%=?#&+~\\/-])[A-Za-z0-9._@%=?#&+~\\/-]*shopee\.co\.th/\S+", re.IGNORECASE)


def addresses(line):
    """``(addresses in this line, the other words)``."""
    found = [a.rstrip(",;)>\"'") for a in _ADDRESS.findall(line)]
    return found, " ".join(_ADDRESS.sub(" ", line).split())


def _shopee_parts(text):
    """A pasted address, split, when it is certainly on Shopee's own hosts. Nothing is guessed: a name before
    ``@``, a port, a backslash or a hidden character can make an address look like Shopee and open elsewhere."""
    text = str(text or "").strip()
    if not re.match(r"https?://", text, re.IGNORECASE):
        text = "https://" + text
    if len(text) > 2000 or "\\" in text or any(ord(c) < 33 or ord(c) == 127 for c in text):
        raise ValueError("ลิงก์ไม่ถูกต้อง")
    try:
        parts = urlsplit(text)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        raise ValueError("ลิงก์ไม่ถูกต้อง") from None
    if "@" in parts.netloc or port is not None or parts.netloc.lower() != host:
        raise ValueError(NOT_SHOPEE)
    if host in _OTHER_SHORT_HOSTS:
        raise ValueError(OTHER_SHORT)
    if host not in REDIRECT_HOSTS:
        raise ValueError(NOT_SHOPEE)
    return host, unquote(parts.path)


def pasted_product(text):
    """What a pasted product address names: ``dict(shopId, itemId, name)`` (``name`` from the address itself, often
    ""), or ``dict(short)`` for a short link still to be followed. Raises ValueError with the reason in Thai."""
    host, path = _shopee_parts(text)
    if host == SHORT_HOST:
        short = f"https://{SHORT_HOST}{path.rstrip('/')}"       # tracking after "?" is dropped
        if not is_short_link(short):
            raise ValueError("ลิงก์ย่อไม่ถูกต้อง")
        return dict(short=short)
    if found := _PASTED_PATH.fullmatch(path):
        return dict(shopId=found[1], itemId=found[2], name="")
    if found := _PASTED_SLUG.fullmatch(path):
        return dict(shopId=found[2], itemId=found[3], name=" ".join(found[1].replace("-", " ").split())[:300])
    raise ValueError(NOT_PRODUCT)


def pasted_shop(text):
    """The shop number in a pasted ``/shop/<number>`` address, or in the address of one of its products."""
    host, path = _shopee_parts(text)
    found = _SHOP_PATH.fullmatch(path) if host != SHORT_HOST else None
    if found:
        return found[1]
    try:
        named = pasted_product(text)
    except ValueError:
        named = {}
    if "shopId" not in named:
        raise ValueError("ลิงก์นี้ไม่มีเลขร้าน วางลิงก์สินค้าของร้านนั้น หรือลิงก์แบบ shopee.co.th/shop/เลขร้าน")
    return named["shopId"]
