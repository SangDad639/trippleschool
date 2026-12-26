"""Does a text hold a web address or a key? For everything that is spoken or posted, and for product names.

A site makes a link of a bare name such as ``shop.com``, so a seller could put one into a product name and have it posted
from our customer's page. A product name therefore loses every dot between words, whatever the ending, and keeps its words
(``without_links``). A caption or a template is refused instead, so there an ending counts by how it is written: "2 in 1.Top"
and "Size.XL/XXL" are not addresses. Every text is read once from left to right: its length never makes this slow.
"""
import re

# Sites read these as a full stop too. One character for one character, so positions stay the same.
_DOTS = {ord("。"): ".", ord("．"): ".", ord("｡"): "."}
_WIDE = {code: chr(code - 0xFEE0) for code in range(0xFF01, 0xFF5F)}
_PLAIN = {**_WIDE, **_DOTS}
_THAI = r"\u0e00-\u0e7f"
_REST = rf"[^\s{_THAI}]*"           # an address runs on to a space or a Thai letter

# Only ever an address, however it is written.
_ALWAYS = "com net org info biz xyz online site website".split()
# An address in small letters ("shop.top"), but a new sentence or a name when written "Shop.Top".
_USUAL = frozenset(_ALWAYS + (
    "shop store app dev club top vip link page live fun space tech asia click cc co ly me io gg tv gl ee cn ru ai to pro bio sh "
    "icu buzz sale deals market promo cloud today world blog news video media agency digital group cyou bond sbs lol win best "
    "work rest run fit games gift zone beauty homes care art love cool photo city plus life style").split())
_COUNTRIES = frozenset(
    "ac ad ae af ag ai al am ao ar as at au az ba bb bd be bf bg bh bi bj bm bn bo br bs bt bw by bz ca cc cd cf cg ch ci ck cl "
    "cm cn co cr cu cv cw cx cy cz de dj dk dm do dz ec ee eg es et eu fi fj fk fm fo fr ga gd ge gf gg gh gi gl gm gn gp gq gr "
    "gs gt gu gw gy hk hm hn hr ht hu id ie il im in io iq ir is it je jm jo jp ke kg kh ki km kn kr kw ky kz la lb lc li lk lr "
    "ls lt lu lv ly ma mc md me mg mk ml mm mn mo mp mq mr ms mt mu mv mw mx my mz na nc ne nf ng ni nl no np nr nu nz om pa pe "
    "pf pg ph pk pl pm pn pr ps pt pw py qa re ro rs ru rw sa sb sc sd se sg sh si sk sl sm sn so sr ss st su sv sx sy sz tc td "
    "tf tg th tj tk tl tm tn to tr tt tv tw tz ua ug uk us uy uz va vc ve vg vi vn vu wf ws ye yt za zm zw".split())
_BARE_COUNTRIES = _COUNTRIES - frozenset("am cm in kg km mg ml mm pm th".split())       # units and times without a space
_WITH_PATH = (_USUAL | _COUNTRIES) - frozenset("pro cc co th".split())       # "Bit.Ly/abc" opens; "Air.Pro/Max" is a product
_UNDER_TH = frozenset("co in or ac go net mi".split())

_CLEAR = rf"(?:https?://|www\.){_REST}"
_HOST = re.compile(rf"(?P<clear>{_CLEAR})|(?P<host>[a-z0-9][a-z0-9.-]*)(?P<path>/[a-z0-9])?", re.I)
# What starts in another alphabet, or ends in one: ร้านดี.com, evil.ไทย
_OTHER = re.compile(rf"[\w{_THAI}]\.(?:(?:ไทย|คอม)(?![{_THAI}])|xn--|(?:{'|'.join(_ALWAYS)}|co\.th|in\.th)(?![a-z0-9]))", re.I)
_NUMBERS = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}")

_SURE_IN_NAME = re.compile(rf"{_CLEAR}|(?<![a-z0-9.-])[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:{'|'.join(_ALWAYS)}|(?:co|in|or)\.th)(?![a-z0-9]){_REST}", re.I)
# A dot with a word behind it. "Dr.Jill" and "St.Ives" keep theirs: two letters at most, both words with a capital, no path.
_TITLE = rf"(?:(?<=\b[A-Z]\.)|(?<=\b[A-Z][A-Za-z]\.))(?!(?i:{'|'.join(_ALWAYS)})\b)[A-Z][A-Za-z]*(?![\w./-])"
_WORD_DOT = re.compile(rf"(?<=www)\.|\.(?=[^\W\d_{_THAI}]{{2}}|xn--|ไทย|คอม)(?!{_TITLE})")

_KEY_STARTS = re.compile(r"\beyJ[\w-]{8,}|\bsk[-_](?=[\w-]{0,80}?(?:[A-Za-z]\d|\d[A-Za-z]))[\w-]{12,}|\bgh[opsu]_\w{12,}"
                         r"|\b(?:xox[abp]|glpat)-[\w-]{8,}|\bgithub_pat_\w{8,}|\bAIza[\w-]{20,}|\bAKIA[A-Z0-9]{12,}"
                         r"|\bya29\.[\w-]{8,}", re.A)
_LONG_WORD = re.compile(r"[A-Za-z0-9_+=-]{32,}")
_TURN = re.compile(r"(?<=[A-Za-z])(?=[0-9])|(?<=[0-9])(?=[A-Za-z])")
_KEY_PIECE, _KEY_TURNS = 12, 6      # a key is one long piece whose letters and digits keep changing places


def _is_ending(label: str, before: str, path: bool, strict: bool) -> bool:
    """Is ``label``, written behind ``before.``, where a web address ends?"""
    low = label.lower()
    if not label.isalpha() or not 2 <= len(label) <= 24:
        return False
    if low in _ALWAYS or (low == "th" and before.lower() in _UNDER_TH):
        return True
    if label.islower():
        if path:
            return len(label) > 2 or label in _WITH_PATH or label in _USUAL
        return label in _USUAL | _BARE_COUNTRIES and not before.isdigit()      # "10.co" may be a measure; "1688.com" is above
    if label.istitle() and (path and low in _WITH_PATH or strict and len(before) > 2 and low in _USUAL | _BARE_COUNTRIES):
        return True
    return before.isupper() and len(before) > 2 and low in _USUAL      # EVIL.SHOP, not J.CC


def _is_host(host: str, path: bool, strict: bool) -> bool:
    labels = host.rstrip(".-").split(".")
    path = path and not host.endswith((".", "-"))
    if [label.lower() for label in labels[:2]] == ["s", "shopee"] or (path and _NUMBERS.fullmatch(host)):
        return True
    last = len(labels) - 1
    return any(labels[i - 1] and _is_ending(labels[i], labels[i - 1], path and i == last, strict) for i in range(1, last + 1))


def has_link(text: str, strict: bool = False) -> bool:
    """``strict`` is for a template, which a stranger may have written: "Evil.Store" counts there."""
    plain = text.translate(_PLAIN)
    return bool(_OTHER.search(plain)) or any(
        match["clear"] or ("." in match["host"] and _is_host(match["host"], bool(match["path"]), strict))
        for match in _HOST.finditer(plain))


def without_links(name: object) -> str:
    """The product's name with nothing a site could make a link of."""
    if not isinstance(name, str):
        return ""
    plain = name.translate(_PLAIN)
    kept = _SURE_IN_NAME.sub(" ", plain)
    if not kept.strip():       # nothing but an address: its words are all there is
        kept = re.sub(r"https?://|/", " ", plain)
    kept = re.sub(rf"({_NUMBERS.pattern})/", r"\1 ", _WORD_DOT.sub(" ", kept))
    return " ".join(kept.split())


def has_key(text: str) -> bool:
    """A key, a token or other machine text, which never belongs in what is spoken or posted."""
    if _KEY_STARTS.search(text):
        return True
    for word in _LONG_WORD.findall(text):
        pieces = re.split(r"[_+=-]", word)
        if max(map(len, pieces)) >= _KEY_PIECE and sum(len(_TURN.findall(piece)) for piece in pieces) >= _KEY_TURNS:
            return True
    return False
