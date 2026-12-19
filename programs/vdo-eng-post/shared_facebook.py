"""Reuse only Shopee's local, managed Facebook browser. No credential export."""
import asyncio
import json
import logging
import os
import re
from contextlib import contextmanager
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

from core import read

def shopee_installation(app):
    """A local build lives under vdo-eng-post/build/<version>/vdo-eng-post."""
    sibling = app.parent / "shopee-to-facebook-ads-affiliate"
    if sibling.exists():
        return sibling
    build = app.parent.parent
    if app.name == "vdo-eng-post" and build.name == "build" and build.parent.name == app.name:
        return build.parent.parent / sibling.name
    return sibling


SHOPEE = shopee_installation(Path(__file__).resolve().parent)


def profiles():
    pointer = SHOPEE / "data-root.local.txt"
    root = Path(pointer.read_text(encoding="utf-8-sig").strip()) if pointer.exists() else SHOPEE
    if not root.is_absolute():
        raise ValueError("ตรวจตำแหน่งข้อมูล Shopee")
    return root / "profiles"


def profile():
    root = profiles()
    folder = root / "ads" if (root / "ads/Default").is_dir() else root / "persist-meta_ai-studio"
    if not (folder / "Default").is_dir():
        raise ValueError("ไม่พบ Facebook จาก Shopee")
    return folder


def snapshot():
    try:
        folder = profile()
        state = read(folder.parent / "connections-state.json")
        ads = state.get("ads") or {}
        if ads.get("connected") is not True or ads.get("disabled"):
            return None
        pages = [{"id": str(p["id"]), "name": p["name"], "picture": p.get("picture", "")}
                 for p in ads.get("pages", []) if str(p.get("id", "")).isdigit() and p.get("name")]
        return {"pages": pages, "person": "Facebook จาก Shopee", "shared": True}
    except (ValueError, OSError, AttributeError, TypeError):
        return None


@contextmanager
def exclusive():
    """Release the OS lock even if a worker crashes; never share one live editor."""
    path = profiles() / "ads-operation.lock"
    if not snapshot():
        raise ValueError("กรุณาเชื่อม Facebook ใน Shopee อีกครั้ง หรือเลือกใช้บัญชีอื่น")
    with path.open("a+b") as handle:
        if not path.stat().st_size:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError("Ads Manager มีงานกำลังใช้หน้าต่างอยู่ กรุณารอให้งานนั้นจบ") from error
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(handle.fileno(),fcntl.LOCK_UN)



def remote(folder):
    """Find only the debugging endpoint recorded for this app's profile."""
    path = folder / "studio-browser.json"
    if not path.exists():
        return None
    try:
        saved = read(path)
        url = f"http://127.0.0.1:{int(saved['port'])}"
        with build_opener(ProxyHandler({})).open(
            url + "/json/version", timeout=0.7
        ) as res:
            data = json.load(res)
        if data["webSocketDebuggerUrl"] == saved["browser"]:
            return data["webSocketDebuggerUrl"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None




def owner_name(ctx, tab, config):
    """The shared connection's display label is not a Facebook profile name."""
    from accounts import visit
    owner = next((c["value"] for c in ctx.cookies(["https://www.facebook.com/"])
                  if c["name"] == "c_user"), "")
    if not owner.isdigit() or config.get("facebook_owner") not in (None, "", owner):
        raise ValueError("บัญชี Facebook เปลี่ยน กรุณาตรวจบัญชีก่อนโพสต์")
    visit(tab, "https://www.facebook.com/profile.php?id=" + owner, "ads")
    heading = tab.locator("h1:visible").first
    name = re.sub(r"^\(\d+\)\s*", "", tab.title()).removesuffix(" | Facebook").strip()
    search = tab.locator('[aria-label^="ค้นหาโปรไฟล์ของ "]:visible').first
    if search.is_visible():
        name = search.get_attribute("aria-label").removeprefix("ค้นหาโปรไฟล์ของ ").strip()
    elif heading.is_visible():
        name = heading.inner_text().split("\n")[0].strip()
    if not name or name in ("Facebook", config["accounts"]["facebook"]) or len(name)>140:
        raise ValueError("ตรวจชื่อโปรไฟล์ส่วนตัวก่อนโพสต์")
    return name


def restore_owner(ctx, config):
    """Repair a previously interrupted switch only for the Page this channel used."""
    from triple_bot_app.facebook_identity import (ACCOUNT_MENU_LABELS, click_labelled_js,
                                                switch_labels, SEE_ALL_LABELS, click_profile_row_js)
    from accounts import visit

    def acting_page():
        return next((c["value"] for c in ctx.cookies(["https://www.facebook.com/"])
                     if c["name"] == "i_user"), "")
    if not acting_page():
        return True
    if acting_page() != config["facebook_page"]:
        return False
    tab = ctx.new_page()
    try:
        name = owner_name(ctx, tab, config)
        visit(tab, "https://www.facebook.com/", "ads")
        if acting_page() != config["facebook_page"]:
            return not acting_page()
        tab.evaluate(click_labelled_js(ACCOUNT_MENU_LABELS))
        tab.wait_for_timeout(2500)
        if not json.loads(tab.evaluate(click_labelled_js(switch_labels(name)))):
            tab.evaluate(click_labelled_js(SEE_ALL_LABELS))
            tab.wait_for_timeout(2500)
            tab.evaluate(click_profile_row_js(name))
        for _ in range(20):
            tab.wait_for_timeout(1000)
            if not acting_page():
                return True
        return False
    finally:
        tab.close()


def publish(folder, config, task, *, on_step=None, on_posted=None):
    from triple_bot_app.facebook_cdp import (FacebookCdpPublish, TARGET_PAGE, VISIBILITY_PUBLIC, composer_url)
    import browser
    from providers import facebook_browser

    class SharedDriver(FacebookCdpPublish):
        async def _attach_page(self, conn):
            attached = await conn.cmd("Target.attachToTarget", {"targetId": target, "flatten": True})
            return attached["sessionId"]

    page_id = config["facebook_page"]
    with browser.channel(folder, shared=True, publishing=True) as ctx:
        tab = ctx.new_page()
        session = ctx.new_cdp_session(tab)
        target = session.send("Target.getTargetInfo")["targetInfo"]["targetId"]
        session.detach()
        driver = SharedDriver(str(facebook_browser()), folder / "facebook-cdp")
        async def send():
            return await driver._run(
                browser.ENDPOINT.get(), composer_url(TARGET_PAGE, page_id), [],
                Path(task["file"]), task.get("caption") or task["title"], target=TARGET_PAGE,
                target_id=page_id, owner_name=config["accounts"]["facebook"], auto_post=True,
                visibility=VISIBILITY_PUBLIC, schedule_at="", inject_cookies=False,
                switch_profile_id=page_id, person_name=person,
                on_step=on_step, on_posted=on_posted)
        try:
            # Let Triple Viral read the signed-in identity itself on a fresh session.
            actor = {c["name"]: c["value"] for c in ctx.cookies(["https://www.facebook.com/"])
                     if c["name"] in ("c_user", "i_user")}
            if not actor.get("c_user") or config.get("facebook_owner") not in ("",None,actor["c_user"]):
                raise ValueError("บัญชี Facebook เปลี่ยน กรุณาตรวจบัญชีก่อนโพสต์")
            person = owner_name(ctx, tab, config) if actor.get("i_user") else ""
            # Playwright's synchronous context already runs an event loop in this thread.
            from concurrent.futures import ThreadPoolExecutor
            from contextvars import copy_context
            with ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(copy_context().run, asyncio.run, send()).result()
        finally:
            try:
                if not restore_owner(ctx, config):
                    logging.warning("Facebook did not restore the personal profile")
            except Exception as exc:
                logging.warning("Profile cleanup failed: %s", type(exc).__name__)
            finally:
                tab.close()
