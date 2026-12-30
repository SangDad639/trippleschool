"""Reading what is on the phone's screen, and comparing product names. Pure functions only.

Ported from Triple Bot ``triple_bot_app/phone_ui.py`` (the tree and the matching), the name
comparison of ``phone_runner.py`` (``_norm``, ``codes``, ``match_strength``, ``same_product``), the
selector table of ``phone_shopee.py`` and the screen readers of ``phone_runner.py``
(``on_publish_screen``, ``flow_screen``, ``tile_is_the_clip``, ``_link_icon``, ``_link_list_rows``,
``_pick_link_row``, ``_import_button``).

The tree comes from ``uiautomator dump``, which installs nothing on the phone. A control is found
by resource id first (exact, but Shopee's ids carry a plugin version and rot), then by its label in
Thai or English, matched exactly or by a contains-match that must cover most of the label: a bare
substring is how ``ค้นหา`` once matched ``ค้นหาตำแหน่งที่ตั้ง``.
"""
from dataclasses import dataclass
from difflib import SequenceMatcher
import re

_NODE_RE = re.compile(r"<node\b([^>]*?)/?>")
_ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
_BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
_ENTITIES = {"lt": "<", "gt": ">", "quot": '"', "apos": "'", "amp": "&"}
_ENTITY_RE = re.compile(r"&([a-z]+|#[0-9]+|#x[0-9a-fA-F]+);")
_DUMPED = "dumped to"


def dump_written(stdout):
    """Did ``uiautomator dump`` say it wrote its file? Its words, not its exit code: a Lenovo
    TB128XU wrote every read and then exited 143."""
    return _DUMPED in (stdout or "").lower()


def _decode_entity(match):
    ref = match[1]
    if not ref.startswith("#"):
        return _ENTITIES.get(ref, match[0])
    hex_ref = ref.startswith("#x")
    digits = ref[2:] if hex_ref else ref[1:]
    digits = digits.lstrip("0") or "0"
    if len(digits) > 7:
        return match[0]
    code = int(digits, 16 if hex_ref else 10)
    # XML 1.0 characters only. Keep malformed input visible to the read-back check.
    if code in (9, 10, 13) or 32 <= code <= 0xD7FF or 0xE000 <= code <= 0xFFFD or 0x10000 <= code <= 0x10FFFF:
        return chr(code)
    return match[0]


def _unescape(text):
    # Android can report 🌶 as &#127798;. One pass keeps literal &amp;#127798; distinct.
    return _ENTITY_RE.sub(_decode_entity, text) if "&" in text else text


@dataclass(frozen=True)
class Node:
    text: str
    resource_id: str
    content_desc: str
    clazz: str
    package: str
    clickable: bool
    enabled: bool
    bounds: tuple
    checked: bool = False

    @property
    def center(self):
        x1, y1, x2, y2 = self.bounds
        return ((x1 + x2) // 2, (y1 + y2) // 2)

    @property
    def area(self):
        x1, y1, x2, y2 = self.bounds
        return max(0, x2 - x1) * max(0, y2 - y1)

    @property
    def label(self):
        return self.text or self.content_desc

    @property
    def editable(self):
        return "EditText" in self.clazz


def parse_nodes(xml):
    """``uiautomator dump`` XML -> nodes. A node with unreadable or empty bounds is skipped: a tap at
    the top-left corner is a real tap on whatever is there."""
    nodes = []
    for match in _NODE_RE.finditer(xml or ""):
        attrs = dict(_ATTR_RE.findall(match.group(1)))
        box = _BOUNDS_RE.search(attrs.get("bounds", ""))
        if not box:
            continue
        x1, y1, x2, y2 = (int(g) for g in box.groups())
        if x2 <= x1 or y2 <= y1:
            continue
        nodes.append(Node(text=_unescape(attrs.get("text", "")), resource_id=attrs.get("resource-id", ""),
                          content_desc=_unescape(attrs.get("content-desc", "")), clazz=attrs.get("class", ""),
                          package=attrs.get("package", ""), clickable=attrs.get("clickable") == "true",
                          enabled=attrs.get("enabled") != "false", bounds=(x1, y1, x2, y2),
                          checked=attrs.get("checked") == "true"))
    return nodes


def _word_contains(haystack, needle):
    return needle in haystack and len(needle) >= 0.6 * len(haystack)


def find(nodes, *, ids=(), texts=(), clickable_only=False, prefer="smallest"):
    """The best node for a selector, or None. Id beats exact label beats contains-match. ``prefer``
    "first" keeps document order, for a repeated control (the gallery tiles all share one id and the
    one wanted is the first)."""
    pool = [n for n in nodes if n.enabled and (n.clickable or not clickable_only)]
    if not pool:
        return None

    def pick(cands):
        if not cands:
            return None
        return cands[0] if prefer == "first" else min(cands, key=lambda n: n.area)

    for rid in ids:
        hit = pick([n for n in pool if n.resource_id == rid])
        if hit:
            return hit
    labelled = [(n, (n.label or "").strip().casefold()) for n in pool]
    for exact in (True, False):
        for want in texts:
            w = want.strip().casefold()
            if not w:
                continue
            hit = pick([n for n, lab in labelled if (lab == w if exact else _word_contains(lab, w))])
            if hit:
                return hit
    return None


def find_editable(nodes, *, ids=(), hints=()):
    """A text field: by id, then by its hint, then the only one on screen."""
    edits = [n for n in nodes if n.enabled and n.editable]
    for rid in ids:
        hit = next((n for n in edits if n.resource_id == rid), None)
        if hit:
            return hit
    for hint in hints:
        h = hint.strip().casefold()
        hit = next((n for n in edits if h and h in (n.label or "").casefold()), None)
        if hit:
            return hit
    return edits[0] if len(edits) == 1 else None


def screen_width(nodes, default=1080):
    return max((n.bounds[2] for n in nodes), default=default) or default


# ----- product names ------------------------------------------------------------------------------

def norm(text):
    return re.sub(r"\s+", " ", text or "").strip().casefold()


_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{4,}")
_QTY = r"\d+([.,]\d+)?[a-z]{0,4}"
_NOT_A_CODE = re.compile(rf"(?=.*[a-z]){_QTY}(-{_QTY})*|\d+([.,]\d+)?(x\d+([.,]\d+)?)+[a-z]{{0,4}}"
                         r"|\d+%?|spf\d+|pa\++|\d+in\d+")


def codes(text):
    """Model or article codes in a title. A quantity ("1000ml", "2026") is not one: half a category
    shares it, and treating it as evidence once attached a stranger's blender."""
    out = set()
    for code in _CODE.findall(text or ""):
        if not any(ch.isdigit() for ch in code):
            continue
        if _NOT_A_CODE.fullmatch(code.casefold().strip("._-")):
            continue
        out.add(code.casefold())
    return out


MATCH_NONE, MATCH_FUZZY, MATCH_CONTAINS, MATCH_CODE = 0, 1, 2, 3
MATCH_STRICT = MATCH_CONTAINS
FUZZY_FLOOR = 0.6


def match_strength(want, label):
    """A shared model code (evidence), one title inside the other (a truncated title), a resemblance,
    or nothing. Shopee spells one product two ways ("WARRIX ACTIVE TRAINING SHIRT (WA-231FBACL04)" in
    the offer feed, "WARRIX เสื้อกีฬา Active Training…" on its own sheet)."""
    a, b = norm(want), norm(label)
    if not a or not b:
        return MATCH_NONE
    if codes(a) & codes(b):
        return MATCH_CODE
    if a in b or b in a:
        return MATCH_CONTAINS
    a_cut, b_cut = a.rstrip("…. "), b.rstrip("…. ")
    if a_cut and b_cut and (a_cut in b or b_cut in a):
        return MATCH_FUZZY
    return MATCH_FUZZY if SequenceMatcher(None, a, b).ratio() >= FUZZY_FLOOR else MATCH_NONE


def same_product(a, b):
    return match_strength(a, b) > MATCH_NONE


# ----- Shopee's screens: the selector table ------------------------------------------------------
# Ported from Triple Bot ``phone_shopee.py`` SELECTORS, every one marked verified there against
# CHECKED_AGAINST on a live phone (ids re-confirmed against the 3.86.40 APK). The flow crosses three
# id namespaces (com.shopee.th, ...dfpluginshopee7, ...dfpluginshopee16) and the product picker is
# React Native with no ids at all, so ids are used only where they were measured and text elsewhere.
# A ``point`` is a last resort for a screen whose tree cannot be read (the live feed never idles),
# measured on CALIBRATED_ON; the screen that must follow the press is what proves it landed.

SHOPEE = "com.shopee.th"
CALIBRATED_ON = (1080, 2400, 440)
CHECKED_AGAINST = "Shopee TH 3.82.58 / Android 15 (Redmi Note 12) — วัดโดย Triple Bot"
TILE_SLACK_S = 1.5
_P16 = "com.shopee.th.dfpluginshopee16:id/"


@dataclass(frozen=True)
class Sel:
    key: str
    what: str
    ids: tuple = ()
    texts: tuple = ()
    point: tuple = None


SELECTORS = {s.key: s for s in (
    Sel("nav_video", "แท็บ Live & Video", texts=("tab_bar_button_video_and_live", "Live & Video"),
        point=(0.583, 0.935)),
    Sel("create_entry", "ปุ่มสร้าง (มุมขวาบนของฟีด)", texts=("click top right create icon",), point=(0.934, 0.065)),
    Sel("gallery", "เปิดคลังภาพ", ids=("com.shopee.th:id/ll_gallery_entrance",), texts=("คลังภาพ", "Library", "Gallery")),
    Sel("gallery_tab_video", "แท็บวิดีโอในคลังภาพ", texts=("วิดีโอ", "Video")),
    Sel("gallery_item", "ช่องติ๊กของคลิปในคลังภาพ", ids=("com.shopee.th:id/ll_check",)),
    Sel("gallery_item_duration", "ความยาวคลิปบนช่องในคลังภาพ", ids=("com.shopee.th:id/tv_duration",)),
    Sel("gallery_next", "ปุ่มถัดไปในคลังภาพ", ids=("com.shopee.th:id/tv_pick_top_next", "com.shopee.th:id/tv_pick_next")),
    Sel("editor_next", "ปุ่มถัดไปในหน้าแก้คลิป", ids=("com.shopee.th:id/tv_compress",), texts=("ถัดไป", "Next")),
    Sel("caption_input", "ช่องแคปชั่น", ids=(_P16 + "et_caption",),
        texts=("เพิ่มแคปชั่นในวิดีโอของคุณ", "เพิ่มแคปชั่น", "Add caption")),
    Sel("add_product", "เปิดหน้าเพิ่มสินค้า", ids=(_P16 + "iv_right_arrow", _P16 + "ll_add_product_symbol"),
        texts=("แตะเพื่อเพิ่มสินค้า", "เพิ่มสินค้า", "Add product")),
    Sel("product_link_entry", "ปุ่มลิงก์ที่มุมขวาบนของหน้าเพิ่มสินค้า", point=(0.929, 0.064)),
    Sel("product_link_screen", "หน้ากรอกลิงก์สินค้า", texts=("กรอกลิงก์สินค้า", "Enter product link")),
    Sel("product_link_input", "ช่องวางลิงก์สินค้า", texts=("รองรับเฉพาะลิงก์สินค้าใน Shopee", "Only Shopee product links")),
    Sel("product_link_import", "ปุ่มนำเข้า", texts=("นำเข้า", "Import")),
    Sel("product_link_select_all", "เลือกทั้งหมด", texts=("เลือกทั้งหมด", "Select all")),
    Sel("product_link_add", "ปุ่มเพิ่ม(1)", texts=("เพิ่ม(1)", "Add(1)")),
    Sel("product_tab_affiliate", "แท็บ Affiliate", texts=("Affiliate",)),
    Sel("product_search", "ช่องค้นหาสินค้า", texts=("ค้นหาสินค้า", "Search products")),
    Sel("save_draft", "ปุ่มบันทึกแบบร่าง", ids=(_P16 + "tv_drafts_box",), texts=("แบบร่าง", "Drafts")),
    Sel("post", "ปุ่มโพสต์", ids=(_P16 + "btn_post",), texts=("โพสต์", "Post")),
)}
GALLERY, EDITOR, PUBLISH = "คลังภาพ", "หน้าแก้คลิป", "หน้าโพสต์"


def promo_on_feed(nodes):
    """Known Shopee promotions, not a generic dialog or a post confirmation."""
    if control(nodes, "gallery") or control(nodes, "gallery_item") or control(nodes, "caption_input"):
        return False
    labels = [n.label for n in nodes if n.package == SHOPEE]
    if any(any(m in label for m in ("ดูละครสั้น", "สั่งซื้อสินค้าเพื่อรับ")) for label in labels):
        return True
    # Check-in is also an ordinary shortcut on Shopee's home page. It alone is
    # not evidence of an overlay: BACK there would leave the screen we need.
    dialog = any("Dialog" in n.clazz or any(m in n.resource_id.lower()
                 for m in ("dialog", "popup")) for n in nodes if n.package == SHOPEE)
    return dialog and any(any(m in label for m in ("Check-in", "เช็คอิน", "รับรางวัล", "ดูรางวัล"))
                          for label in labels)
_WINDOWS = (("PublishVideoActivity", PUBLISH), ("SSZMultipleEditActivity", EDITOR), ("SSZMediaActivity", GALLERY))
_LINK_ADD_RE = re.compile(r"^(?:เพิ่ม|add)\s*(?:\(\s*(\d+)\s*\))?$", re.IGNORECASE)


# ----- Shopee's screens (pure) -------------------------------------------------------------------

def control(nodes, key, prefer="smallest"):
    sel = SELECTORS[key]
    return find(nodes, ids=sel.ids, texts=sel.texts, prefer=prefer)


def on_publish_screen(nodes):
    return control(nodes, "post") is not None or control(nodes, "save_draft") is not None


def flow_screen(nodes):
    """The gallery and editor by their own ids BEFORE the publish screen by its words."""
    if find(nodes, ids=SELECTORS["editor_next"].ids):
        return EDITOR
    if find(nodes, ids=SELECTORS["gallery_next"].ids + SELECTORS["gallery_item"].ids):
        return GALLERY
    return PUBLISH if on_publish_screen(nodes) else ""


def window_screen(focus):
    return next((screen for marker, screen in _WINDOWS if marker in (focus or "")), "")


def picker_open(nodes):
    if on_publish_screen(nodes):
        return False
    return control(nodes, "product_tab_affiliate") is not None or control(nodes, "product_search") is not None


def clock_seconds(text):
    parts = (text or "").strip().split(":")
    if len(parts) not in (2, 3) or not all(p.isdecimal() for p in parts):
        return None
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return total


def tile_length(nodes, tick):
    """The length written on the SAME tile as ``tick``: the duration label in its column, below it.
    "" when that tile shows none (a photo, another tab), so it is never read off a neighbour."""
    ids = SELECTORS["gallery_item_duration"].ids
    x1, y1, x2, _ = tick.bounds
    width = max(x2 - x1, 1)
    mine = [n for n in nodes if n.resource_id in ids and abs(n.bounds[0] - x1) <= width // 2
            and 0 <= n.bounds[1] - y1 <= 4 * width]
    return (min(mine, key=lambda n: n.bounds[1] - y1).label or "").strip() if mine else ""


def tile_is_the_clip(tile, seconds):
    shown = clock_seconds(tile)
    return bool(shown) and abs(shown - seconds) <= TILE_SLACK_S


def link_icon(nodes):
    """The unlabelled 🔗 at the right end of the picker's header, by geometry."""
    title = find(nodes, texts=("เพิ่มสินค้า",))
    top = title.bounds[3] + 40 if title is not None else 220
    width = screen_width(nodes)
    cands = [n for n in nodes if "ImageView" in n.clazz and not (n.label or "").strip() and n.bounds[1] < top
             and n.bounds[0] > width * 0.8 and 30 < (n.bounds[2] - n.bounds[0]) < 200]
    return min(cands, key=lambda n: n.area) if cands else None


def link_rows(nodes):
    """The imported rows: a long label between "รายการสินค้า" and "เลือกทั้งหมด" with a price under it.
    One price, one row, titled by the longest label (a badge is long too)."""
    head = find(nodes, texts=("รายการสินค้า",))
    foot = control(nodes, "product_link_select_all")
    lo, hi = (head.bounds[3] if head else 0), (foot.bounds[1] if foot else 10 ** 9)
    prices = [n.bounds for n in nodes if (n.label or "").lstrip().startswith("฿")]
    cards = {}
    for n in nodes:
        label = (n.label or "").strip()
        if n.editable or not lo < n.bounds[1] < hi or len(label) <= 12 or label.startswith(("ค่าคอม", "ขายแล้ว", "฿")):
            continue
        below = [b[3] for b in prices if 0 < b[1] - n.bounds[1] < 320]
        if below:
            bottom = min(below)
            if bottom not in cards or len(label) > len((cards[bottom].label or "").strip()):
                cards[bottom] = n
    return sorted(((n, b) for b, n in cards.items()), key=lambda item: item[0].bounds[1])


def link_titles(nodes):
    return [(n.label or "").strip() for n, _ in link_rows(nodes)]


def link_add_count(nodes):
    for n in nodes:
        found = _LINK_ADD_RE.match((n.label or "").strip())
        if found:
            return int(found.group(1) or 0)
    return None


def pick_link_row(want, before, after):
    """The row the link just imported: the one that was not there before, or, when none is new, the
    one strict name match. None when it cannot be told."""
    fresh = [t for t in after if after.count(t) > before.count(t)]
    if len(set(fresh)) == 1 and after.count(fresh[0]) - before.count(fresh[0]) == 1:
        return after.index(fresh[0])
    if fresh or not want:
        return None
    scores = [match_strength(want, t) for t in after]
    best = max(scores, default=MATCH_NONE)
    if best < MATCH_STRICT:
        return None
    top = [i for i, s in enumerate(scores) if s == best]
    return top[0] if len({norm(after[i]) for i in top}) == 1 else None


def import_button(nodes):
    names = {norm(t) for t in SELECTORS["product_link_import"].texts}
    hits = [n for n in nodes if norm(n.label) in names]
    return min(hits, key=lambda n: n.area) if hits else None


ASKS = ("ยกเลิก", "ยืนยัน", "ตกลง", "ลองอีกครั้ง", "ละทิ้ง", "Cancel", "Confirm", "OK", "Retry", "Discard")


def asks_something(nodes):
    """A question left on the screen (a dialog's own buttons, matched exactly): a press is not
    proven to have gone through while one is up."""
    wanted = {norm(w) for w in ASKS}
    return any(norm(n.label) in wanted for n in nodes if n.enabled)


# Triple Bot read these off a signed-out Shopee app on a real phone.
SIGN_IN = ("ป้อนรหัสผ่าน", "ลืมรหัสผ่าน", "Enter password", "Forgot password")


def sign_in_page(nodes):
    """Is the Shopee app asking for a password instead of showing the page a run needs?"""
    return any(word in (n.label or "") for n in nodes if n.package == SHOPEE for word in SIGN_IN)


def link_box(nodes):
    sel = SELECTORS["product_link_input"]
    box = find_editable(nodes, hints=sel.texts)
    return box if box is not None and box.editable else None


def box_text(box, hints):
    text = (box.text or "").strip() if box is not None else ""
    return "" if any(h in text for h in hints) else text


def holds(shown, want):
    """Does a box show all of the text that was typed (spaces aside)?"""
    whole = norm(want)
    return bool(whole) and norm(shown).startswith(whole)


def product_card(nodes, name, caption):
    """The product's card on the publish screen: a label that names the product and is not the
    caption box (nor a piece of the caption)."""
    said = norm(caption)
    for n in nodes:
        label = (n.label or "").strip()
        seen = norm(label).rstrip("…. ")
        if n.editable or len(label) <= 12 or said.startswith(seen) or seen.startswith(said[:24]):
            continue        # the caption, or a preview of it
        if same_product(name, label):
            return label
    return ""
