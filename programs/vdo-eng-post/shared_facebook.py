"""Reuse only Shopee's local, managed Facebook browser. No credential export."""
import asyncio
import json
import os
from contextlib import contextmanager
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

from core import read

SHOPEE = Path(__file__).resolve().parent.parent / "shopee-to-facebook-ads-affiliate"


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




def publish(folder, config, task):
    from triple_bot_app.facebook_cdp import (FacebookCdpPublish, TARGET_PAGE, VISIBILITY_PUBLIC, composer_url)
    import browser
    from providers import facebook_browser

    class SharedDriver(FacebookCdpPublish):
        async def _attach_page(self, conn):
            attached = await conn.cmd("Target.attachToTarget", {"targetId": target, "flatten": True})
            return attached["sessionId"]

    page_id = config["facebook_page"]
    with browser.channel(folder, shared=True, publishing=True) as ctx:
        owner = config.get("facebook_owner")
        if owner and not any(c["name"] == "c_user" and c["value"] == owner
                             for c in ctx.cookies(["https://www.facebook.com/"])):
            raise ValueError("บัญชี Facebook เปลี่ยน กรุณาตรวจบัญชีก่อนโพสต์")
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
                switch_profile_id=page_id, person_name=config["facebook_person"])
        try:
            # Playwright's synchronous context already runs an event loop in this thread.
            from concurrent.futures import ThreadPoolExecutor
            from contextvars import copy_context
            with ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(copy_context().run, asyncio.run, send()).result()
        finally:
            tab.close()
