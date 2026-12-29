"""Service connectors. Shopee product search is real; clips and posting are not built yet.

Contract for the posting steps (``fb``, ``yt``, ``ph``), read from ``task["legs"][step]``:
  * ``submitted``: an earlier try may have published. Look for the post before sending anything.
  * ``checkOnly``: it is too late to send. Only look; answer ``{"state": "absent"}`` when it is not there.
  * ``receipt``: the post is up. Only the link comment may still be added.
Answer ``{"state": "comment" or "done", "receipt": proof, "url": link}``. Raise ``ServiceError`` with
``nothing_sent=True`` only when certain that nothing reached the service.
"""
import importlib
import os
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

    @property
    def center(self):
        """คลัง Template กลาง (template_center.py) — start.py ใส่ credentials ของบัญชีที่ล็อกอิน"""
        if self.__dict__.get("_center") is None:
            import template_center
            self.__dict__["_center"] = template_center.make(self.engine.root)
        return self.__dict__["_center"]

    def catalog(self):
        import creative_plan
        import personal_templates
        import template_center
        base, own = read(APP / "catalog.json"), personal_templates.offered(self.engine.root)
        names = {s: creative_plan._style_name(s) for s in creative_plan.CLIP_STYLES}
        if os.environ.get("TRIPLE_TEMPLATE_CENTER", "").lower() == "off":
            return template_center.with_own(dict(base, templates=[], legacyTemplates=template_center.legacy_templates(
                creative_plan.CLIP_STYLES, names)), own)
        return template_center.with_own(
            template_center.merged(base, self.center, creative_plan.CLIP_STYLES, names), own)

    def template_state(self):
        """The clip styles that can be used now. ``synced`` False: the server catalog could not be read yet,
        so a missing style is not a withdrawn one. ``ownRead`` False: the same for the customer's own templates."""
        from template_catalog.validate import SCHEMA_VERSION
        import creative_plan
        catalog = self.catalog()
        found = self.center.snapshot() if "center" in catalog else None
        templates = catalog["templates"] + catalog.get("legacyTemplates", [])
        return dict(ids=[t["id"] for t in templates if creative_plan.freeze_styles([t["id"]], catalog)],
                    templates=templates, synced=bool(found and found["schemaVersion"] == SCHEMA_VERSION),
                    ownRead=not catalog["mine"]["error"])

    def sync_catalog(self):
        """ปุ่ม "อัปเดตคลัง Template" — ซิงก์ทันทีโดยไม่รอรอบเบื้องหลัง"""
        import template_center
        return template_center.sync(self.center)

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
        from product_history import Claims, with_older
        from product_lists import Blacklist
        from product_rules import repeat_days, validate_product_rules
        account = next((a for a in state["accounts"] if a["id"] == task["config"]["sp"]), None)
        if not account:
            raise ServiceError("technical", "ไม่พบบัญชี Shopee ของชุดนี้")
        paused = self.cooldown.remaining(account["id"])
        if paused:
            return dict(wait=paused, note="Shopee พักการค้นหาชั่วคราว จะลองใหม่เอง")
        folder, now = self.engine.root / "tasks" / task["id"], self.engine.clock()
        try:
            days = max(repeat_days(validate_product_rules(task["config"]["productRules"])))
            state = with_older(self.engine, state, now, days)
            blocked = Blacklist(self.engine.root).checker()
            with self.account_lock(account["id"]), self.open_portal(account) as portal:
                # Links made on the "สินค้า Shopee" page for the same Shopee user are used again.
                result = search.run(task, state, folder, portal, self.classify(folder), self.cache,
                                    now=now, refused=self.refused, pace=self.pace,
                                    links=search.LinkMemory(self.engine.root), blocked=blocked,
                                    claims=Claims(self.engine.root))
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
