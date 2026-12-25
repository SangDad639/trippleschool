"""Durable queue. Each destination keeps its own publication receipt.

What a step answers (``Provider.perform``; see legs.py for the intents and providers.py for the leg flags):
  search / creative / render:
    {"product":…, "affiliate":…, "creative":…, "image":…, "video":…, "clip": media id}  any of these, saved on the task
    {"wait": seconds, "note": text}      look again later, nothing changes
    {"stop": True, "note": text}         end here for a person to look at (stage "review")
  fb / yt / ph (the task's ``intent`` and ``leg["sent"]["kind"]`` say what was asked: publish | draft | comment):
    {"state": "done", "receipt": proof, "url": link}      public, link placed
    {"state": "comment", "receipt": proof, "url": link}   public, the link comment still to add
    {"state": "draft", "receipt": proof, "url": ""}       saved as a draft in the app, not public
    {"state": "absent"}                                   only with ``checkOnly``: looked, it is not there
    every answer may add "evidence": [file names saved in tasks/<id>/]
  raise ServiceError(kind, text, nothing_sent=True) only when certain nothing reached the service;
  kind "phone" holds only that phone's destinations until it is fixed or plugged back.
"""
import copy
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import threading
import hashlib
import uuid

import actions
import capabilities
import legs
import scheduler
from errors import ServiceError
from rows import DESTS
from scheduler import BKK
from storage import lock_folder
from datetime import datetime

WORKERS = 4

NEXT_STAGE = {"search": "creative", "creative": "render"}
_DONE_TEXT = {"search": "เลือกสินค้าและสร้างลิงก์แล้ว", "creative": "เขียนบทและแคปชันแล้ว",
              "render": "สร้างคลิปแล้ว"}
_HOLD_TEXT = {"login": "กรุณาเข้าสู่ระบบอีกครั้ง", "captcha": "กรุณายืนยันตัวตน",
              "credit": "เครดิตหมด กรุณาเติมเครดิต", "phone": "กรุณาตรวจมือถือ",
              "target": "เลือกเพจหรือช่องใหม่ หรือกดตรวจบัญชีอีกครั้ง"}
_DEST_NAME = {"fb": "Facebook Reels", "yt": "YouTube Shorts", "ph": "Shopee Video"}
_LEG_TEXT = {"done": " โพสต์สำเร็จแล้ว", "comment": " โพสต์แล้ว กำลังแปะลิงก์",
             "missed": " เลยเวลาแล้ว ตรวจไม่พบโพสต์ จึงข้าม", "draft": " บันทึกแบบร่างแล้ว ยังไม่โพสต์"}
_PHONE_AWAY = "รอมือถือ {} · เสียบสายและปลดล็อกจอ ช่องทางอื่นทำต่อได้ ไม่ย้ายไปเครื่องอื่น"
_PHONE_SWAPPED = "ชื่อมือถือนี้ผูกกับเครื่องอื่นแล้ว ไม่ส่งต่อ ตรวจปลายทางแล้วกดลองใหม่"
_PHONE_UNBOUND = "มือถือนี้ยังไม่ได้ผูกกับเครื่องจริง ผูกเครื่องที่หน้าเชื่อมต่อมือถือ"


def moment():
    return datetime.now(BKK)


class Engine:
    def __init__(self, root, provider=None, *, allowed=None, clock=moment):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.allowed, self.clock, self.provider = allowed, clock, provider
        self.lock = threading.RLock()
        self.data_lock = lock_folder(self.root)     # before anything is read: one copy per data folder
        self.sql = sqlite3.connect(self.root / "state.sqlite", check_same_thread=False)
        self.sql.execute("PRAGMA journal_mode=WAL")
        self.sql.execute("CREATE TABLE IF NOT EXISTS store (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
        self.pool = ThreadPoolExecutor(max_workers=WORKERS)
        self.busy = set()
        self.jobs = 0
        self.closed = threading.Event()
        self.wake = threading.Event()
        self.boot = uuid.uuid4().hex      # a check from an earlier launch reads as not checked again
        self.phones = None                # PhoneService: ``live`` is what the latest scan saw (None: not looked yet)
        with self.lock:
            if self.get("state") is None:
                self.put("state", actions.initial_state())
            self._recover()

    def _recover(self):
        """A step cut off by a closed program runs again; a cut-off post or clip request must be checked first.
        Tasks from an earlier build get an intent once (legs.settle_intent); rows, history and proof stay."""
        state = self.get("state")
        for task in state["tasks"]:
            legs.settle_intent(task)
            if task.get("running"):
                if task["stage"] == "render" and task.get("generation"):
                    task["renderSubmitted"] = True
                task.update(running=False, retryAt=0)
            for leg in task["legs"].values():
                if leg.pop("running", False):
                    leg.update(submitted=True, retryAt=0)
        self.put("state", state)

    def get(self, key):
        found = self.sql.execute("SELECT value FROM store WHERE key=?", (key,)).fetchone()
        return json.loads(found[0]) if found else None

    def put(self, key, value):
        self.sql.execute("INSERT OR REPLACE INTO store VALUES (?,?)", (key, json.dumps(value, ensure_ascii=False)))
        self.sql.commit()

    def commit(self, state):
        state["revision"] += 1
        self.put("state", state)

    def snapshot(self):
        """Saved state plus what the screen derives from the account holds."""
        with self.lock:
            state = self.get("state")
        for row in state["rows"]:
            targets = [row["dest"][k]["account"] for k in DESTS if row["dest"][k]["on"]]
            kinds = [state["holds"].get(k) for k in (row["sp"], row["ai"], "codex", *targets)]
            row["hold"] = next((k for k in kinds if k), None)
        for account in state["accounts"]:
            account["fresh"] = bool(account.get("checkedBoot")) and account["checkedBoot"] == self.boot
        return state

    def capabilities(self):
        """What the connector says it can do, or None for one that declares nothing."""
        declare = getattr(self.provider, "capabilities", None)
        return declare() if declare else None

    def event(self, row, text):
        row.setdefault("events", []).insert(0, dict(at=self.clock().isoformat(), text=text))
        del row["events"][150:]

    def action(self, payload):
        with self.lock:
            state = self.get("state")
            result, changed = actions.perform(self, state, payload)
            if changed:
                self.commit(state)
                self.wake.set()
            return result

    def set_account(self, account_id, **values):
        """Record what a connector learned about an account. Unknown (deleted) accounts are ignored."""
        with self.lock:
            state = self.get("state")
            account = next((a for a in state["accounts"] if a["id"] == account_id), None)
            if account:
                account.update(values)
                if values.get("connected") is True:
                    account.update(checkedAt=self.clock().isoformat(), checkedBoot=self.boot)
                self.commit(state)

    def clear_hold(self, account_id):
        """Called after a successful sign-in so waiting work continues by itself."""
        with self.lock:
            state = self.get("state")
            actions.release(state, {account_id})
            self.commit(state)
            self.wake.set()

    def tick(self):
        if self.allowed and not self.allowed():
            return
        now = self.clock()
        with self.lock:
            state = self.get("state")
            self._housekeeping(state, now)
            claimed = self._claim(state, now)
            self.commit(state)
        for item in claimed:
            self.pool.submit(self.execute, *item)

    def _housekeeping(self, state, now):
        caps = self.capabilities()
        if capabilities.allowed(caps, "schedule"):
            for row in state["rows"]:
                if row["active"]:
                    scheduler.enqueue_due(state, row, now)
            scheduler.enqueue_auto(state, now)
        presence = self._phones_now(state)
        for task in state["tasks"]:
            row = actions.row_for(state, task)
            if legs.expire(task, now) and row:
                self.event(row, "ข้ามงานที่เลยเวลาเกิน 2 ชั่วโมง")
            legs.finish(task)
            self._park(task, row, caps)
            self._follow_phone(state, task, presence)

    def _phones_now(self, state):
        """{phone account id: "ready" | "away"} from the latest scan, or None when this launch has not looked."""
        live = getattr(self.phones, "live", None)
        if not live or not live.get("ok"):
            return None
        ready = {d["serial"] for d in live.get("devices", []) if d.get("state") == "ready"}
        return {a["id"]: "ready" if a.get("serial") in ready else "away"
                for a in state["accounts"] if a["service"] == "ph"}

    def _follow_phone(self, state, task, presence):
        """Only the phone destination waits for its own phone. Plugged back, it goes on by itself only if it was
        waiting for that phone; whatever a person kept is still kept, and no other phone is ever used."""
        leg = task["legs"].get("ph")
        if presence is None or not leg or task["stage"] in legs.TERMINAL or leg["state"] in legs.LEG_DONE:
            return
        account = task["config"]["dest"]["ph"].get("account")
        if not account:
            return
        if presence.get(account) != "ready":
            name = next((a["name"] for a in state["accounts"] if a["id"] == account), "")
            leg["phoneWait"] = _PHONE_AWAY.format(name).replace("  ", " ")
            if leg["state"] == "hold" and leg.get("holdKind") == "phone":
                leg["phoneGone"] = True
            return
        leg.pop("phoneWait", None)
        if leg["state"] == "hold" and leg.get("holdKind") == "phone" and leg.pop("phoneGone", False):
            actions.release(state, {account})
            leg.pop("holdKind", None)

    @staticmethod
    def _device_mark(serial):
        return hashlib.sha256(("ph:" + serial).encode()).hexdigest()[:16]

    def _phone_target(self, state, task, leg):
        """"" when the phone destination still points at the handset it was meant for, else why not."""
        account_id = task["config"]["dest"]["ph"].get("account")
        account = next((a for a in state["accounts"] if a["id"] == account_id and a["service"] == "ph"), None)
        if not account:
            return _PHONE_UNBOUND
        if not account.get("serial"):
            return ""       # nothing to compare against: the phone step itself finds no handset and stops
        mark = self._device_mark(account["serial"])
        if leg.get("device") and leg["device"] != mark:
            return _PHONE_SWAPPED
        leg["device"] = mark
        return ""

    def _park(self, task, row, caps):
        """Stop a task before it reaches a step this build cannot do: old data, a resumed task, a test.
        A look-only test simply ends there. Anything else waits, untouched, for a person."""
        if caps is None or task["stage"] in legs.TERMINAL or task.get("parked") or task.get("running"):
            return
        step = capabilities.STEP.get(task["stage"])
        if legs.intent_of(task) == "preview" and step and step != "search" and not capabilities.allowed(caps, step):
            task["stage"] = "review"
            if row:
                self.event(row, capabilities.reason(caps, step))
            return
        missing = capabilities.first_missing(caps, capabilities.needs(task))
        if missing:
            task["parked"] = missing
            if row:
                self.event(row, "พักงานนี้ไว้ ไม่ได้ส่งอะไรออกไป · " + missing)

    def _claim(self, state, now):
        """Take only what a free worker can start now, so nothing waits unchecked inside the pool.
        Posts go first and one worker is always left for them."""
        ready = [(task, step) for task in state["tasks"]
                 for step in scheduler.due_steps(state, task, actions.row_for(state, task), now)]
        ready.sort(key=lambda item: (item[1] not in DESTS, item[0]["at"]))
        claimed = []
        for task, step in ready:
            keys = scheduler.busy_keys(state, task, step)
            if self.jobs >= (WORKERS if step in DESTS else WORKERS - 1) or keys & self.busy:
                continue
            if step == "ph":
                why = self._phone_target(state, task, task["legs"]["ph"])
                if why:
                    task["legs"]["ph"].update(state="hold", holdKind="target", note=why)
                    continue
            self.jobs += 1
            self.busy.update(keys)
            self._mark_running(task, step)
            claimed.append((copy.deepcopy(task), step, keys))
        return claimed

    def _mark_running(self, task, step):
        """Claimed and, in the same commit, what is about to be sent is written down once (legs.record_send)."""
        now = self.clock()
        if step in DESTS:
            leg = task["legs"][step]
            legs.record_send(task, leg, now)
            leg.update(running=True, state="comment" if leg.get("receipt") else "publish")
        elif step == "render" and not task.get("generation"):
            task["generation"] = dict(at=now.isoformat(), intent=legs.intent_of(task))
        task["running"] = True

    def execute(self, task, step, keys):
        try:
            self._execute(task, step, keys)
        finally:
            with self.lock:
                self.jobs -= 1

    def _still_wanted(self, task_id, step):
        """Asked again right before the service is touched: things may have changed since the claim."""
        if self.allowed and not self.allowed():
            return False
        state = self.get("state")
        task = self._find(state, task_id)
        row = task and actions.row_for(state, task)
        if not row or task["stage"] == "cancelled":
            return False
        key = capabilities.send_key(legs.intent_of(task), step) if step in DESTS else capabilities.STEP[step]
        if not capabilities.allowed(self.capabilities(), key):
            return False      # a draft needs only phoneDraft, a post its publish key
        leg = task["legs"].get(step) if step in DESTS else None
        if step in DESTS and (leg is None or legs.lapsed(leg, self.clock())):
            return False
        if leg is not None and not legs.sendable(task) and not leg.get("receipt"):
            return False        # the person chose to keep it since the claim
        if step == "ph" and leg.get("phoneWait"):
            return False
        return legs.permitted(task, row, leg)

    def _execute(self, task, step, keys):
        """Run one step outside the lock, then record what happened."""
        result = error = None
        with self.lock:
            wanted = self._still_wanted(task["id"], step)
        if wanted:
            try:
                result = self.provider.perform(task, self.snapshot(), step)
                if not isinstance(result, dict):
                    raise ServiceError("technical", "ไม่พบตัวเชื่อมบริการ")
            except Exception as exc:
                error = exc
        with self.lock:
            state = self.get("state")
            self.busy.difference_update(keys)
            live = self._find(state, task["id"])
            row = live and actions.row_for(state, live)
            if not live or not row:
                return
            error = self._record(state, live, row, step, result, error)
            live["running"] = any(leg.get("running") for leg in live["legs"].values())
            self.commit(state)
        if error and getattr(error, "kind", "technical") not in legs.HUMAN:
            self.provider.incident(task, type(error).__name__)

    def _find(self, state, task_id):
        return next((t for t in state["tasks"] if t["id"] == task_id), None)

    def _record(self, state, task, row, step, result, error):
        leg = task["legs"].get(step) if step in DESTS else None
        if leg:
            leg.pop("running", None)
        if result is None and error is None:
            if leg:
                legs.stand_down(leg)
            elif step == "render" and not task.get("renderSubmitted"):
                task.pop("generation", None)
            return None
        if task["stage"] == "cancelled":
            # A remote request may finish after cancellation. Keep its evidence only.
            task.setdefault("cancellationResult", {})[step] = result or str(error)[:500]
            if leg and not getattr(error, "nothing_sent", False):
                leg["submitted"] = True
            self.event(row, "ขั้นตอนที่กำลังทำจบแล้ว งานนี้ยังหยุดอยู่")
            return error
        if step in DESTS:
            return self._record_leg(state, task, row, step, result, error)
        return self._record_stage(state, task, row, step, result, error)

    def _record_leg(self, state, task, row, step, result, error):
        leg = task["legs"][step]
        if error is None:
            try:
                legs.apply_result(leg, result, self.clock())
            except ServiceError as exc:
                error = exc
        if error is None:
            self.event(row, _DEST_NAME[step] + _LEG_TEXT[leg["state"]])
        else:
            kind = legs.apply_error(leg, error, self.clock())
            if kind:
                holder = getattr(error, "account", None) or task["config"]["dest"][step]["account"]
                state["holds"][holder] = kind
                leg["holdOn"] = holder
                if kind == "phone" and step == "ph" and leg.get("phoneWait"):
                    leg["phoneGone"] = True
            self.event(row, _DEST_NAME[step] + " · " + (_HOLD_TEXT.get(kind) or str(error)[:180]))
        legs.finish(task)
        return error

    def _record_stage(self, state, task, row, step, result, error):
        if step == "render":
            if error is not None:
                if not getattr(error, "nothing_sent", False):
                    task["renderSubmitted"] = True       # a clip may have been asked for: look before asking again
                elif not task.get("renderSubmitted"):
                    task.pop("generation", None)
            elif not result.get("wait"):
                task.pop("generation", None)
                task.pop("renderSubmitted", None)
        if error:
            kind = getattr(error, "kind", "technical")
            task.update(error=str(error)[:500], attempts=task["attempts"] + 1)
            task["retryAt"] = self.clock().timestamp() + legs.backoff(task["attempts"])
            if kind in legs.HUMAN:
                used = scheduler.accounts_for(task, step) or ["codex"]
                holder = getattr(error, "account", None) or used[0]
                state["holds"][holder] = kind
                self.event(row, str(error)[:180] if holder == "codex" else _HOLD_TEXT[kind])
            else:
                self.event(row, "กำลังแก้ไขอัตโนมัติ · " + str(error)[:180])
            return error
        task.update({k: result[k] for k in ("product", "affiliate", "creative", "image", "video", "clip") if k in result})
        task.pop("error", None)
        task.update(attempts=0, retryAt=0)
        if result.get("wait"):
            task["retryAt"] = self.clock().timestamp() + result["wait"]
            self.event(row, result.get("note") or "กำลังตรวจสอบผลจากบริการ")
            return None
        if result.get("stop"):
            task["stage"] = "review"
            self.event(row, result.get("note") or _DONE_TEXT[step])
            return None
        task["stage"] = NEXT_STAGE.get(step) or ("review" if legs.intent_of(task) == "preview" else "publish")
        self.event(row, _DONE_TEXT[step])
        return None

    def loop(self):
        while not self.closed.is_set():
            try:
                self.tick()
            except Exception as exc:
                (self.root / "scheduler-error.txt").write_text(str(exc), encoding="utf8")
            self.wake.wait(5)
            self.wake.clear()

    def close(self):
        self.closed.set()
        self.wake.set()
        self.pool.shutdown(wait=True)
        self.sql.close()
        os.close(self.data_lock)
