"""Service connectors. Shopee product search is real; clips and posting are not built yet.

Contract for the posting steps (``fb``, ``yt``, ``ph``), read from ``task["legs"][step]``:
  * ``submitted``: an earlier try may have published. Look for the post before sending anything.
  * ``checkOnly``: it is too late to send. Only look; answer ``{"state": "absent"}`` when it is not there.
  * ``receipt``: the post is up. Only the link comment may still be added.
Answer ``{"state": "comment" or "done", "receipt": proof, "url": link}``. Raise ``ServiceError`` with
``nothing_sent=True`` only when certain that nothing reached the service.
"""
import importlib
from pathlib import Path
import re
import threading

import ai
import capabilities
import incidents
import shopee_api as api
import shopee_portal
import shopee_search as search
from errors import ServiceError
from product_relevance import classify_products
from storage import read

APP = Path(__file__).resolve().parent
NOT_READY = "ยังไม่เปิดใช้ในช่วงพัฒนานี้"
SEARCH_ATTEMPTS = 5     # technical failures before a search gives up
STOP_HERE = "เลือกสินค้าและสร้างลิงก์สั้นแล้ว · รุ่นนี้ยังไม่สร้างคลิป"
# step -> module with perform(provider, task, state, step), same contract as Provider.perform.
STEP_MODULES = dict(creative="steps.creative", render="steps.render", fb="steps.facebook",
                    yt="steps.youtube", ph="steps.phone")


class Provider:
    MODE = "production"

    def __init__(self, engine):
        self.engine = engine
        self.cache = search.SearchCache(engine.root)
        def clock():
            return engine.clock().timestamp()
        self.cooldown = search.Cooldown(engine.root, clock)
        self.refused = search.Cooldown(engine.root, clock, "shopee-refused.json")
        self.pace = search.Cooldown(engine.root, clock, "shopee-walks.json")
        self.locks, self.guard = {}, threading.Lock()

    def capabilities(self):
        return capabilities.production()

    def connect_refusal(self, account):
        """Why this one account cannot be connected here, beyond what the capabilities say. Another
        program's Chrome profile is a development-only shortcut, never part of the sold program."""
        import account_checks
        return account_checks.SHARED_ONLY_IN_DEV if account.get("sharedProfile") else ""

    def catalog(self):
        return read(APP / "catalog.json")

    def sync_catalog(self):
        raise ValueError("การโหลดคลังจาก Server " + NOT_READY)

    def account_lock(self, account_id):
        with self.guard:
            return self.locks.setdefault(account_id, threading.Lock())

    def profile(self, account_id):
        if not re.fullmatch("[a-f0-9]{32}", account_id):
            raise ValueError("บัญชีไม่ถูกต้อง")
        return self.engine.root / "profiles" / account_id

    def connect(self, account, progress, cancel=None, *, recheck=False):
        """Open this account's own Chrome profile and let the person sign in, or with ``recheck``
        only look in the background, then save what was found (account_checks.py). Slow: runs on
        its own thread, never under engine.lock. Checked again here, not only by the screen."""
        import account_checks
        refused = account_checks.refusal(self, account)
        if refused:
            self.engine.set_account(account["id"], connected=False, error=refused)
            return
        account_checks.connect(self, account, progress, cancel, recheck=recheck)

    def open_portal(self, account):
        return shopee_portal.Portal(self.profile(account["id"]))

    def classify(self, folder):
        return lambda products, terms: classify_products(products, terms, ai.cli_json, folder)

    def perform(self, task, state, step):
        if step == "search":
            return self._search(task, state)
        if step not in STEP_MODULES:
            raise ServiceError("technical", "ขั้นตอนนี้" + NOT_READY, nothing_sent=True)
        return importlib.import_module(STEP_MODULES[step]).perform(self, task, state, step)

    def _search(self, task, state):
        account = next((a for a in state["accounts"] if a["id"] == task["config"]["sp"]), None)
        if not account:
            raise ServiceError("technical", "ไม่พบบัญชี Shopee ของชุดนี้")
        paused = self.cooldown.remaining(account["id"])
        if paused:
            return dict(wait=paused, note="Shopee พักการค้นหาชั่วคราว จะลองใหม่เอง")
        folder = self.engine.root / "tasks" / task["id"]
        try:
            with self.account_lock(account["id"]), self.open_portal(account) as portal:
                # Links made on the "สินค้า Shopee" page for the same Shopee user are used again.
                result = search.run(task, state, folder, portal, self.classify(folder), self.cache,
                                    now=self.engine.clock(), refused=self.refused, pace=self.pace,
                                    links=search.LinkMemory(self.engine.root))
        except api.ShopeeBusy as busy:
            self.cooldown.wall(account["id"], busy.seconds)
            return dict(wait=self.cooldown.remaining(account["id"]),
                        note="Shopee จำกัดการใช้งานชั่วคราว จะลองใหม่เอง")
        except Exception as exc:
            kind = getattr(exc, "kind", "technical")
            if kind != "technical" or task.get("attempts", 0) + 1 < SEARCH_ATTEMPTS:
                raise
            return dict(stop=True, note="ค้นหาไม่สำเร็จ 5 ครั้ง หยุดงานนี้ · " + str(exc)[:150])
        if "product" in result:
            self.cooldown.calm(account["id"])
        # A look-only test never expires, so it must end here rather than search again every hour.
        if result.get("empty") and task["test"] and not task["publish"]:
            return dict(stop=True, note="ยังไม่มีสินค้าผ่านกฎสินค้า ดูเหตุผลที่ปุ่มกฎสินค้า แล้วทดสอบใหม่")
        return result

    def incident(self, task, kind):
        incidents.report(self.engine.root, task, kind, self.engine.snapshot()["settings"].get("thread"))
