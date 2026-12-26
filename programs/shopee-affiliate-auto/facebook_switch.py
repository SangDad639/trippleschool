"""Act as the chosen Page on www.facebook.com, through Facebook's own controls.

``switch_page`` is ported from Thaimart Affiliate Auto 0.1.5 (programs/affiliate-link-post/facebook_pages.py),
which works in production: the "Switch now" button of the Page, the plain "Switch" / "สลับ" button in the side
bar of a managed Page, or the account menu with "See all profiles", then Facebook's second confirmation.
``save_diagnostic`` follows its facebook_receipts.py (``record_scan``), through facebook_common.py.

A name only finds the control to press. What proves the switch is the caller's ``is_target``, which reads the
``i_user`` cookie: Facebook puts the id of the Page being acted as there. Nothing is posted here.
"""
import re
from urllib.parse import urlsplit

from facebook_account import normalize_pages
from facebook_common import save_screen

DIAGNOSTIC = "fb-switch-check"
_SURFACE = "main,[role=main],nav,[role=navigation],aside,[role=complementary],[role=dialog]"
_HEADER = "header,[role=banner],[role=navigation]"
_POPOVER = "[role=menu],[role=dialog],[role=listbox]"
_DIALOG = "[role=dialog]"
_OUTSIDE_POSTS = ":visible:not(:is(article,[role=article],[role=feed]) *)"
_SWITCH = re.compile(r"^(Switch now|Switch|สลับเลย|สลับตอนนี้|สลับ)$", re.I)
_CONFIRM = re.compile(r"^(Switch|สลับ|เปลี่ยนไปใช้)$", re.I)
_ACCOUNT = re.compile(r"^(Your profile|Your account|Account|โปรไฟล์ของคุณ|บัญชีของคุณ|บัญชี)$", re.I)
_ALL_PROFILES = re.compile(r"^(See all profiles|ดูโปรไฟล์ทั้งหมด)$", re.I)
_MORE_PROFILES = re.compile(r"^(See more profiles|ดูโปรไฟล์เพิ่ม)$", re.I)
_LIST_ROUNDS = 21
_CONFIRM_ROUNDS = 24        # of half a second


class SwitchFailed(RuntimeError):
    """The Page was not reached. Nothing was sent."""


def _click(page, scope, label, timeout, *, menu=False):
    """Press the one control called ``label`` inside ``scope``. False when it is not there."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    # Never a control inside a post, even when its text matches.
    surface = page.locator(scope).locator(_OUTSIDE_POSTS)
    controls = page.get_by_role("button", name=label)
    if menu:
        for role in ("menuitem", "menuitemradio", "link"):
            controls = controls.or_(page.get_by_role(role, name=label))
    match = controls.and_(surface)
    try:
        match.first.wait_for(state="visible", timeout=timeout)
    except PlaywrightTimeout:
        return False
    if match.count() != 1:
        raise SwitchFailed("พบตัวเลือกสลับเพจซ้ำ จึงยังไม่ส่งงาน")
    address = urlsplit(page.url)
    if (address.scheme, address.hostname) != ("https", "www.facebook.com"):
        raise SwitchFailed("ยังยืนยันหน้า Facebook สำหรับสลับเพจไม่ได้")
    match.click(timeout=4000)
    return True


def _only_name(pages, page_id):
    """The Page's name when no other known Page shares it. Two alike are never guessed between."""
    known = normalize_pages(pages)
    name = next((p["name"] for p in known if p["id"] == page_id), "")
    if not name or sum(p["name"].casefold() == name.casefold() for p in known) != 1:
        raise SwitchFailed("ยังสลับเพจไม่ได้ เพราะไม่พบชื่อเพจที่ระบุได้เพียงเพจเดียว")
    return name


def _from_account_menu(page, name):
    if not _click(page, _HEADER, _ACCOUNT, 3000):
        raise SwitchFailed("ยังสลับเพจไม่ได้ เพราะไม่พบเมนูบัญชี Facebook")
    shortcut = re.compile(r"^(Switch to|สลับไปใช้|เปลี่ยนไปใช้)\s+" + re.escape(name) + "$", re.I)
    if _click(page, _POPOVER, shortcut, 2000, menu=True):
        return
    if not _click(page, _POPOVER, _ALL_PROFILES, 4000, menu=True):
        raise SwitchFailed("ยังเปิดรายการโปรไฟล์ Facebook ไม่ได้")
    row = re.compile("^" + re.escape(name) + r"(?:,\s*\d+[^,]*)?$", re.I)     # "Page" or "Page, 7 notifications"
    for batch in range(_LIST_ROUNDS):
        if _click(page, _POPOVER, row, 3000 if batch == 0 else 1500, menu=True):
            return
        if batch == _LIST_ROUNDS - 1 or not _click(page, _POPOVER, _MORE_PROFILES, 1500, menu=True):
            raise SwitchFailed("ยังไม่พบเพจที่เลือกในรายการโปรไฟล์ Facebook")


def _confirmed(page, is_target):
    """Wait for the identity to change, answering the second confirmation some accounts show, once.
    A switch click is never repeated because the cookie has not caught up yet."""
    pressed = False
    for _ in range(_CONFIRM_ROUNDS):
        page.wait_for_timeout(500)
        if is_target():
            return True
        if not pressed and page.locator(_DIALOG + ":visible").count():
            pressed = _click(page, _DIALOG, _CONFIRM, 250)
    return False


def switch_page(page, pages, page_id, is_target, check):
    """Leave ``page`` acting as ``page_id``, or raise. ``check(page)`` raises when Facebook asks to sign in."""
    if not _click(page, _SURFACE, _SWITCH, 4000):
        check(page)
        if is_target():
            return
        _from_account_menu(page, _only_name(pages, page_id))
    if _confirmed(page, is_target):
        return
    check(page)
    raise SwitchFailed("กดสลับเพจแล้ว แต่ยังยืนยันรหัสเพจที่เลือกไม่ได้")


def save_diagnostic(page, folder, page_id, acting, reason):
    """Keep what the screen looked like when the switch failed, in the task's folder."""
    save_screen(page, folder, DIAGNOSTIC, reason, wanted=str(page_id), acting=str(acting or ""))
