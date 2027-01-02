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
import contextlib
import copy
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import threading
import traceback
import hashlib
import uuid

import actions
import capabilities
import clip_store
from history import History
import issue_report
import legs
import product_reserve
import scheduler
import style_gate
from errors import ServiceError
from rows import DESTS, reserve_goal
from scheduler import BKK
from storage import lock_folder
from datetime import datetime

WORKERS = 4
STAGE_ATTEMPTS = 5          # technical failures of one search, script or clip before a person looks

NEXT_STAGE = {"search": "creative", "creative": "render"}
_DONE_TEXT = {"search": "เลือกสินค้าและสร้างลิงก์แล้ว", "creative": "เขียนบทและแคปชันแล้ว",
              "render": "สร้างคลิปแล้ว"}
_HOLD_TEXT = {"login": "กรุณาเข้าสู่ระบบอีกครั้ง", "captcha": "กรุณายืนยันตัวตน",
              "credit": "เครดิตหมด กรุณาเติมเครดิต", "phone": "กรุณาตรวจมือถือ",
              "target": "เลือกเพจหรือช่องใหม่ หรือกดตรวจบัญชีอีกครั้ง"}
_DEST_NAME = {"fb": "Facebook Reels", "yt": "YouTube Shorts", "ph": "Shopee Video"}
_LEG_TEXT = {"done": " โพสต์สำเร็จแล้ว", "comment": " โพสต์แล้ว กำลังแปะลิงก์",
             "missed": " เลยเวลาแล้ว ตรวจไม่พบโพสต์ จึงข้าม", "draft": " บันทึกแบบร่างแล้ว ยังไม่โพสต์",
             "check": " ยังยืนยันไม่ได้ว่าโพสต์ขึ้นหรือไม่ รอตรวจสอบ ไม่ส่งซ้ำ"}
OFFLINE = "ต่ออินเทอร์เน็ตไม่ได้ จะทำต่อเองเมื่อเน็ตกลับมา"
OFFLINE_WAIT = 30       # seconds between looks for the connection
_PHONE_AWAY = "รอมือถือ {} · เสียบสายและปลดล็อกจอ ช่องทางอื่นทำต่อได้ ไม่ย้ายไปเครื่องอื่น"
_PHONE_SWAPPED = "ชื่อมือถือนี้ผูกกับเครื่องอื่นแล้ว ไม่ส่งต่อ ตรวจปลายทางแล้วกดลองใหม่"
_PHONE_UNBOUND = "มือถือนี้ยังไม่ได้ผูกกับเครื่องจริง ผูกเครื่องที่หน้าเชื่อมต่อมือถือ"


def moment():
    return datetime.now(BKK)


LOST = ServiceError("technical", "บันทึกผลของขั้นตอนนี้ไม่ได้ จะตรวจก่อนแล้วจึงทำต่อ")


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
        product_reserve.init(self.sql)
        self.history = History(self.sql)
        self._unsaved = []                # what steps did but could not be written yet: (job, step, result, error)
        self.fault = None                 # the queue itself failed: shown on every page until a round works again
        self._compacted = None
        self.pool = ThreadPoolExecutor(max_workers=WORKERS)
        self.busy = set()
        self.jobs = 0
        self.closed = threading.Event()
        self.wake = threading.Event()
        self.boot = uuid.uuid4().hex      # a check from an earlier launch reads as not checked again
        self.online = None                # asks whether the internet is there (netcheck.online); None: never asked
        self.offline = None               # {since, next} while it is gone: nothing new starts until it is back
        self.paused = False               # an update is about to close the program: nothing new starts
        self._waiting = None              # --wait-for-run: see wait_for_run
        self.prompt_shopee = None
        self.phones = None                # PhoneService: ``live`` is what the latest scan saw (None: not looked yet)
        with self.lock:
            if self.get("state") is None:
                self.put("state", actions.initial_state())
            self._recover()

    def _recover(self):
        """A step cut off by a closed program runs again; a cut-off post or clip request must be checked first.
        Tasks from an earlier build get an intent once (legs.settle_intent); rows, history and proof stay."""
        state = self.get("state")
        # Only rows predating the reserve settings inherit the default. An explicit
        # zero, a manual target, a pause and any account cooldown remain in force.
        inherited = {}
        for row in state["rows"]:
            legacy = "reserveTarget" not in row and "reserveAuto" not in row
            if legacy:
                row["reserveAuto"] = True
            if row.get("reserveAuto"):
                goal = reserve_goal(row["schedule"])
                if goal > row.get("reserveTarget", 0) and row.get("reserveCheck", {}).get("full"):
                    del row["reserveCheck"]["full"]
                row["reserveTarget"] = goal
                if legacy:
                    inherited[row["id"]] = goal
        for task in state["tasks"]:
            if (task.get("row") in inherited and task.get("stage") == "search"
                    and not task.get("test") and task.get("kind") != "manual"
                    and "reserveTarget" not in task["config"] and "reserveAuto" not in task["config"]):
                task["config"].update(reserveAuto=True, reserveTarget=inherited[task["row"]])
            legs.settle_intent(task)
            self._interrupted(task)
            self._check_old_product(state, task, self.clock())
            if task.get("cancelledAt") and not task.get("slim"):
                legs.close(task, self.clock())      # stopped while a step ran, then cut off: what it sent is still open
        self.put("state", state)

    def _check_old_product(self, state, task, now):
        item = task.get("product") or {}
        if (not item.get("fallbackSource") or task["stage"] not in ("creative", "render", "publish")
                or task.get("running") or legs.sent(task) or task.get("cancelledAt")):
            return
        if product_reserve.fresh_history(item, item.get("reserveOriginAt"), now):
            return
        row = actions.row_for(state, task)
        if row:
            product_reserve.return_for_check(self, state, task, row, now)
            reason = "รอตรวจราคาและสต็อกใหม่ · สินค้าเก่าไม่มีผลตรวจภายใน 48 ชั่วโมง"
            actions.rewind(self, task, "search", reason)
            self.event(row, reason)

    @staticmethod
    def _interrupted(task):
        """Nobody knows how far the running step got: it may have sent something, so that is looked for first."""
        if task.get("running"):
            if task["stage"] == "render" and task.get("generation"):
                task["renderSubmitted"] = True
            task.update(running=False, retryAt=0)
        for leg in task["legs"].values():
            if leg.pop("running", False):
                leg.update(submitted=True, retryAt=0)

    @property
    def wait_for_run(self):
        return self._waiting is not None

    @wait_for_run.setter
    def wait_for_run(self, on):
        """Work saved before this launch stays idle until a person presses Run, Test, Resume or Retry on it.
        Kept in memory only: nothing saved changes, and work started after the launch runs as usual."""
        with self.lock:
            state = self.get("state")
            self._waiting = dict(
                rows={r["id"] for r in state["rows"]},
                tasks={t["id"] for t in state["tasks"] if t["stage"] not in legs.TERMINAL}) if on else None

    def start_waiting(self, row_id=None, task_id=None):
        """A person asked for this set (all its work) or this one task."""
        if self._waiting is None:
            return
        with self.lock:
            if row_id:
                self._waiting["rows"].discard(row_id)
                mine = {t["id"] for t in self.get("state")["tasks"] if t["row"] == row_id}
                self._waiting["tasks"] -= mine
            self._waiting["tasks"].discard(task_id)
            self.wake.set()

    def _idle_row(self, row_id):
        return self._waiting is not None and row_id in self._waiting["rows"]

    def _idle_task(self, task_id):
        return self._waiting is not None and task_id in self._waiting["tasks"]

    def _raw(self, key):
        found = self.sql.execute("SELECT value FROM store WHERE key=?", (key,)).fetchone()
        return found[0] if found else None

    def get(self, key):
        found = self._raw(key)
        return json.loads(found) if found else None

    def put(self, key, value):
        text = json.dumps(value, ensure_ascii=False)
        try:
            self.sql.execute("INSERT OR REPLACE INTO store VALUES (?,?)", (key, text))
            self.sql.commit()
        except sqlite3.Error:       # a full disk: this connection must not go on reading what was never saved
            self.sql.rollback()
            raise

    def commit(self, state):
        state["revision"] += 1
        self.put("state", state)

    def snapshot(self):
        """Saved state plus what the screen derives from the account holds."""
        with self.lock:
            state = self.get("state")
        for row in state["rows"]:
            targets = [row["dest"][k]["account"] for k in DESTS if row["dest"][k]["on"]]
            chosen = [scheduler.target_key(row, k) for k in DESTS if row["dest"][k]["on"]]
            holders = (row["ai"], "codex", style_gate.hold_key(row["id"]), *targets, *chosen, row["sp"])
            row["hold"] = next((k for k in map(state["holds"].get, holders) if k), None)
            row["waitingForRun"] = self._idle_row(row["id"]) and (row["active"] or any(
                t["row"] == row["id"] and self._idle_task(t["id"]) for t in state["tasks"]))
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

    @contextlib.contextmanager
    def nothing_half_done(self):
        """A command that is refused halfway leaves nothing behind, not even a line in the history."""
        try:
            yield
        except Exception:
            self.sql.rollback()
            raise

    def action(self, payload):
        with self.lock:
            state = self.get("state")
            with self.nothing_half_done():
                result, changed = actions.perform(self, state, payload)
            if changed:
                self.commit(state)
                self.wake.set()
            if payload["action"] in ("run", "resume"):
                self.start_waiting(row_id=payload.get("id"))
            elif payload["action"] in ("retryLeg", "legNoPost", "legPosted", "retryTask"):
                self.start_waiting(task_id=payload.get("taskId"))
            elif payload["action"] == "test":
                self.start_waiting(task_id=result.get("taskId"))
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
            actions.release(state, actions.holds_of(state, account_id))
            self.commit(state)
            self.wake.set()

    def tick(self):
        self._save_waiting()
        if self.paused or (self.allowed and not self.allowed()):
            return
        now = self.clock()
        waiting = self._still_offline(now)
        with self.lock:
            jobs, busy = self.jobs, set(self.busy)
            try:
                claimed = self._round_of_work(now, waiting)
            except Exception:       # nothing was claimed after all: free what this round took
                self.sql.rollback()
                self.jobs = jobs
                self.busy.intersection_update(busy)
                raise
        for item in claimed:
            if item[1] == "reserve":
                self.pool.submit(product_reserve.execute, self, item[0], item[2])
            else:
                self.pool.submit(self.execute, *item)

    def _round_of_work(self, now, waiting):
        raw = self._raw("state")
        state = json.loads(raw)
        self._housekeeping(state, now)
        if not waiting and self.prompt_shopee:
            self.prompt_shopee(state)
        claimed = [] if waiting else self._claim(state, now)
        if json.dumps(state, ensure_ascii=False) != raw:       # an idle round writes nothing
            self.commit(state)
        return claimed

    def _save_waiting(self):
        """What a step did but could not be written (a full disk) is written before anything new starts."""
        while self._unsaved:
            task, step, result, error = self._unsaved[0]
            try:
                outcome = self._save_outcome(task, step, result, error)
            except (sqlite3.Error, OSError):
                with self.lock:
                    self.sql.rollback()
                raise                       # still full: this round ends here and the page says so
            except Exception as exc:
                self._unsaved.pop(0)
                if error is LOST:
                    raise               # not even that: the step stays open until the program is started again
                self._lose(task, step, exc)
            else:
                self._unsaved.pop(0)
                self._tell(task, *outcome)

    def _lose(self, task, step, exc):
        """The outcome cannot be written down for a reason that will not pass. A plain failure takes its place, with the
        usual waits and limits: what may have been sent is looked for first, never just sent again."""
        with self.lock:
            self._note_fault(exc)
            self._unsaved.append((task, step, None, LOST))

    def cut_off(self):
        """Is the internet gone right now? Slow: never under the lock."""
        return self.online is not None and not self.online()

    def _still_offline(self, now):
        """Looks for the connection every ``OFFLINE_WAIT`` seconds while it is gone. Not under the lock: it is slow."""
        gone = self.offline
        if not gone:
            return False
        if now.timestamp() < gone["next"]:
            return True
        self.offline = None if self.online() else dict(gone, next=now.timestamp() + OFFLINE_WAIT)
        return self.offline is not None

    def _blame_connection(self, error):
        """With the internet gone every page looks broken or signed out. Then the queue waits, no try is used and no
        account is held. Whether something may already have been sent is kept as the step said."""
        if (getattr(error, "withdrawn", False) or getattr(error, "wait", None)
                or getattr(error, "kind", "technical") not in ("technical", "login", "captcha") or not self.cut_off()):
            return error
        now = self.clock()
        self.offline = dict(since=(self.offline or {}).get("since") or now.isoformat(), next=now.timestamp() + OFFLINE_WAIT)
        return ServiceError("technical", OFFLINE, nothing_sent=getattr(error, "nothing_sent", False),
                            wait=OFFLINE_WAIT, offline=True)

    def _housekeeping(self, state, now):
        hour = now.strftime("%Y-%m-%d %H")
        if self._compacted != hour:
            self._compacted = hour
            with self.sql:
                self.sql.execute("DELETE FROM product_reserve WHERE saved<=?", (now.timestamp()-product_reserve.LIFETIME,))
                self.sql.execute("DELETE FROM reserve_candidates WHERE found<=?", (now.timestamp()-product_reserve.BATCH_TTL,))
            clip_store.sweep(self.root, state, now, (state.get("settings") or {}).get("keepClips", 0))
            self.history.compact(state, now)
        keep_late = (state.get("settings") or {}).get("late") == "keep"
        caps = self.capabilities()
        if capabilities.allowed(caps, "schedule"):
            for row in state["rows"]:
                if row["active"] and not self._idle_row(row["id"]):
                    scheduler.enqueue_due(state, row, now)
            if not any(r["active"] and r["schedule"].get("auto") and self._idle_row(r["id"]) for r in state["rows"]):
                scheduler.enqueue_auto(state, now)     # one shared timeline: it waits for every automatic set
        presence = self._phones_now(state)
        for task in state["tasks"]:
            row = actions.row_for(state, task)
            if legs.expire(task, now, keep_late) and row:
                self.event(row, "งานเลยเวลาเกิน 2 ชั่วโมง เก็บคลิปไว้ให้คุณเลือก" if keep_late and task["stage"] == "publish"
                           else "ข้ามงานที่เลยเวลาเกิน 2 ชั่วโมง")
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
        for task in state["tasks"]:
            self._check_old_product(state, task, now)
        ready = [(task, step) for task in state["tasks"]
                 for step in scheduler.due_steps(state, task, actions.row_for(state, task), now)]
        first = {r["id"]: -r.get("priority", 0) for r in state["rows"]}
        ready.sort(key=lambda item: (item[1] not in DESTS, first.get(item[0]["row"], 0), item[0]["at"]))
        claimed, styles, spacing = [], [], scheduler.Spacing(state, now)
        for task, step in ready:
            if self._idle_task(task["id"]):
                continue
            keys = scheduler.busy_keys(state, task, step)
            # A verification window may own the Chrome profile for ten minutes.
            # Keep the row lock but give the worker no right to open the portal.
            local_only = step == "search" and scheduler.local_search(state, task["config"])
            if local_only:
                keys = {"row:" + task["row"], "task:" + task["id"]}
            if self.jobs >= (WORKERS if step in DESTS else WORKERS - 1) or keys & self.busy:
                continue
            if step == "ph":
                why = self._phone_target(state, task, task["legs"]["ph"])
                if why:
                    task["legs"]["ph"].update(state="hold", holdKind="target", note=why)
                    continue
            if step == "search" and not self._styles_ready(state, task, now, styles):
                continue
            if step in DESTS and not self._has_room(task, step, spacing, now):
                continue
            self.jobs += 1
            self.busy.update(keys)
            self._mark_running(task, step)
            work = copy.deepcopy(task)
            if local_only:
                work["reserveOnly"] = True
            claimed.append((work, step, keys))
        if self.jobs < WORKERS - 1 and any(r.get("reserveTarget") for r in state["rows"]):
            refill = product_reserve.claim(self, state, now)
            if refill:
                self.jobs += 1
                self.busy.update(refill[2])
                claimed.append(refill)
        return claimed

    @staticmethod
    def _has_room(task, step, spacing, now):
        """A new post keeps its distance from the last one on the same Page, channel or phone. Looking for a post,
        adding its link and saving a draft are not new posts, and a person's own "now" does not wait."""
        leg = task["legs"][step]
        if leg.get("receipt") or leg.get("submitted") or legs.kind_for(task, leg) != "publish":
            return True
        until, why = (None, "") if leg.get("forced") else spacing.wait(task, step)
        if until:
            leg.update(retryAt=until.timestamp(), note=why, spaced=True)
            return False
        if leg.pop("spaced", None):
            leg["note"] = ""
        spacing.add(scheduler.target_key(task["config"], step), now)
        return True

    def _styles_ready(self, state, task, now, styles):
        """Asked before a search spends anything. ``styles`` keeps one reading of the catalog for this round."""
        if not styles:
            styles.append(style_gate.read(self.provider))
        found = style_gate.verdict(task["config"], styles[0])
        row = actions.row_for(state, task)
        if found == "wait":
            if not task.get("waitingStyles"):
                self.event(row, style_gate.WAITING)
            task.update(waitingStyles=True, retryAt=now.timestamp() + style_gate.WAIT_SECONDS)
            return False
        task.pop("waitingStyles", None)
        if found == "gone":
            state["holds"][style_gate.hold_key(row["id"])] = style_gate.HOLD
            actions._pause_row(self, state, row)
            self.event(row, style_gate.GONE)
            return False
        style_gate.freeze(task, styles[0])      # an edit or a delete from here on changes only later work
        return True

    def _mark_running(self, task, step):
        """Claimed and, in the same commit, what is about to be sent is written down once (legs.record_send)."""
        now = self.clock()
        if step in DESTS:
            leg = task["legs"][step]
            if not leg.get("review"):
                legs.record_send(task, leg, now)
                leg["state"] = "comment" if leg.get("receipt") else "publish"
            leg["running"] = True
        elif step == "render" and not task.get("generation"):
            task["generation"] = dict(at=now.isoformat(), intent=legs.intent_of(task))
        if not task.get("running"):
            task["runningSince"] = now.isoformat()
        task["running"] = True

    def execute(self, task, step, keys):
        """A worker runs one step, then writes down what happened. That is never lost silently."""
        held = set(keys)
        try:
            result, error = self._perform(task, step)
            with self.lock:
                self.busy.difference_update(held)
                held.clear()            # somebody else may take them from here on
                try:
                    error, healthy = self._save_outcome(task, step, result, error)
                except (sqlite3.Error, OSError) as exc:
                    self.sql.rollback()
                    self._unsaved.append((task, step, result, error))
                    return self._note_fault(exc)
            self._tell(task, error, healthy)
        except Exception as exc:
            self._lose(task, step, exc)
        finally:
            with self.lock:
                self.busy.difference_update(held)
                self.jobs -= 1

    def _tell(self, task, error, healthy):
        try:
            if error and self._is_fault(error):
                self.provider.incident(task, type(error).__name__)
            elif not error and healthy:
                issue_report.solved(self.root, task["id"])
        except Exception as exc:        # a report that cannot be written must not undo what is saved already
            with self.lock:
                self._note_fault(exc)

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
        if step in DESTS and (leg is None or legs.lapsed(task, leg, self.clock())):
            return False
        if leg is not None and not legs.sendable(task) and not leg.get("receipt"):
            return False        # the person chose to keep it since the claim
        if step == "ph" and leg.get("phoneWait"):
            return False
        if task.get("cancelledAt") and not (leg or {}).get("checkOnly"):
            return False        # stopped by a person: only a look for what may be public goes on
        return legs.permitted(task, row, leg)

    def refuse_send(self, claimed, step):
        """Asked by every publisher at the last moment before something becomes public, minutes after the claim:
        "" when it may go, else why not. ``claimed`` is the copy the step works with."""
        if self.closed.is_set() or (self.allowed and not self.allowed()):
            return "โปรแกรมกำลังปิดหรือสิทธิ์ใช้งานไม่พร้อม"
        with self.lock:
            state = self.get("state")
        task = self._find(state, claimed["id"])
        leg = task and task["legs"].get(step)
        if not leg or task["stage"] == "cancelled" or task.get("cancelledAt"):
            return "งานนี้ถูกหยุดแล้ว"
        if not legs.sendable(task) or not capabilities.allowed(
                self.capabilities(), capabilities.send_key(legs.intent_of(task), step)):
            return "งานนี้ไม่ได้สั่งให้โพสต์"
        wanted, had = task["config"]["dest"].get(step) or {}, claimed["config"]["dest"].get(step) or {}
        if not wanted.get("on") or any(wanted.get(k) != had.get(k) for k in ("account", "page", "channel")):
            return "ปลายทางของช่องนี้ถูกเปลี่ยน"
        if leg.get("receipt") and not (claimed["legs"].get(step) or {}).get("receipt"):
            return "ช่องทางนี้โพสต์ไปแล้ว"
        if legs.lapsed(task, leg, self.clock()):
            return "เลยเวลาโพสต์แล้ว"
        row = actions.row_for(state, task)
        if not row or not legs.permitted(task, row, leg):
            return "งานนี้ถูกพักไว้"
        if scheduler.held(state, task, step):
            return "บัญชีหรือเพจนี้ถูกพักไว้"
        return ""

    def _perform(self, task, step):
        """Run one step outside the lock -> (result, error). Both None: it was no longer wanted."""
        result = error = None
        with self.lock:
            wanted = self._still_wanted(task["id"], step)
        if wanted:
            try:
                result = self.provider.perform(task, self.snapshot(), step)
                if not isinstance(result, dict):
                    raise ServiceError("technical", "ไม่พบตัวเชื่อมบริการ")
            except Exception as exc:
                error = self._blame_connection(exc)
        return result, error

    def _save_outcome(self, task, step, result, error):
        """Record what the step did -> (what is wrong with it, whether the job has nothing left to complain about)."""
        with self.lock:
            state = self.get("state")
            live = self._find(state, task["id"])
            row = live and actions.row_for(state, live)
            if not live or not row:
                return None, False
            error = self._record(state, live, row, step, result, error)
            live["running"] = any(leg.get("running") for leg in live["legs"].values())
            self.commit(state)
            return error, self._healthy(live)

    @staticmethod
    def _is_fault(error):
        """Something is broken. Waiting for a busy profile or phone, or a person's turn, is not."""
        waiting = getattr(error, "wait", None) and (getattr(error, "nothing_sent", False) or getattr(error, "offline", False))
        return (getattr(error, "kind", "technical") not in legs.HUMAN and not waiting
                and not getattr(error, "withdrawn", False))

    @staticmethod
    def _healthy(task):
        return not task.get("error") and not task.get("stopped") and all(
            leg["state"] in ("wait", "comment", "done", "draft") for leg in task["legs"].values())

    def _find(self, state, task_id):
        return next((t for t in state["tasks"] if t["id"] == task_id), None)

    def _record(self, state, task, row, step, result, error):
        leg = task["legs"].get(step) if step in DESTS else None
        if leg:
            leg.pop("running", None)
        if result is None and error is None:
            if leg:
                legs.stand_down(leg)
                if task.get("cancelledAt"):
                    legs.close(task, self.clock())
            elif step == "render" and not task.get("renderSubmitted"):
                task.pop("generation", None)
            return None
        if task["stage"] == "cancelled" or (task.get("cancelledAt") and not (leg or {}).get("review")):
            # A remote request may finish after cancellation. Nothing more is sent; what went out is told as it is.
            task.setdefault("cancellationResult", {})[step] = result or str(error)[:500]
            if leg:
                legs.settle_stopped(leg, result, error, self.clock())
                legs.close(task, self.clock())
            self.event(row, "ขั้นตอนที่กำลังทำจบแล้ว งานนี้ยังหยุดอยู่")
            return error
        if step in DESTS:
            return self._record_leg(state, task, row, step, result, error)
        return self._record_stage(state, task, row, step, result, error)

    def _record_leg(self, state, task, row, step, result, error):
        leg = task["legs"][step]
        if getattr(error, "withdrawn", False):
            legs.stand_down(leg)
            self.event(row, _DEST_NAME[step] + " · ไม่ได้ส่ง · " + str(error)[:160])
            legs.finish(task)
            return error
        if error is None:
            try:
                legs.apply_result(leg, result, self.clock())
            except ServiceError as exc:
                error = exc
        if error is None:
            self._say(row, _DEST_NAME[step] + _LEG_TEXT[leg["state"]])
        else:
            kind = legs.apply_error(leg, error, self.clock())
            if kind:
                holder = getattr(error, "account", None) or (
                    scheduler.target_key(task["config"], step) if kind == "target"
                    else task["config"]["dest"][step]["account"])
                state["holds"][holder] = kind
                leg["holdOn"] = holder
                if kind == "phone" and step == "ph" and (leg.get("phoneWait") or getattr(error, "wait", None)):
                    leg["phoneGone"] = True
            self.event(row, _DEST_NAME[step] + (_LEG_TEXT["check"] if leg["state"] == "check" else
                                                " · " + (_HOLD_TEXT.get(kind) or str(error)[:180])))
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
            kind, wait = getattr(error, "kind", "technical"), getattr(error, "wait", None)
            task["error"] = str(error)[:500]
            if wait and (getattr(error, "nothing_sent", False) or getattr(error, "offline", False)):    # not a failed try
                task["retryAt"] = self.clock().timestamp() + wait
                self._say(row, str(error)[:180])
                return error
            if kind not in legs.HUMAN:
                task["attempts"] += 1
            task["retryAt"] = self.clock().timestamp() + legs.backoff(task["attempts"])
            if kind in legs.HUMAN:
                used = scheduler.accounts_for(task, step) or ["codex"]
                holder = getattr(error, "account", None) or used[0]
                state["holds"][holder] = kind
                self.event(row, str(error)[:180] if holder == "codex" else _HOLD_TEXT[kind])
            elif task["attempts"] >= STAGE_ATTEMPTS:
                self._stop(task, row, step, f"หยุดงานนี้ไว้ · ลอง {STAGE_ATTEMPTS} ครั้งแล้วไม่สำเร็จ · " + str(error)[:200])
            else:
                self.event(row, "กำลังแก้ไขอัตโนมัติ · " + str(error)[:180])
            return error
        task.update({k: result[k] for k in ("product", "affiliate", "creative", "styleSet", "image", "video", "clip", "fromReserve")
                     if k in result})
        if step == "search" and result.get("fromReserve"):
            product_reserve.consume(self, task, row)
        task.pop("error", None)
        task.update(attempts=0, retryAt=0)
        if result.get("wait"):
            task["retryAt"] = self.clock().timestamp() + result["wait"]
            self._say(row, result.get("note") or "กำลังตรวจสอบผลจากบริการ")
            return None
        if result.get("stop") and not result.get("asked"):
            self._stop(task, row, step, result.get("note") or _DONE_TEXT[step])
            return None
        if result.get("stop"):          # as far as the person asked for
            task["stage"] = "review"
            self.event(row, result.get("note") or _DONE_TEXT[step])
            return None
        task["stage"] = NEXT_STAGE.get(step) or ("review" if legs.intent_of(task) == "preview" else "publish")
        fallback = (result.get("product") or {}).get("fallbackSource")
        if fallback:
            self.event(row, "ใช้สินค้าเก่าจากประวัติชุดนี้ที่ตรวจภายใน 48 ชั่วโมง · ไม่อ้างราคาและสต็อก")
        else:
            self.event(row, "ใช้สินค้าและลิงก์จากคลังสำรอง" if result.get("fromReserve") else _DONE_TEXT[step])
        return None

    def _say(self, row, text):
        """A long wait is one line in the story, not one for every look."""
        if not row.get("events") or row["events"][0]["text"] != text:
            self.event(row, text)

    def _stop(self, task, row, step, why):
        """This one job ends here until a person looks: what stopped it is kept, so it can go on from this step."""
        task.update(stage="review", stopped=dict(stage=step, why=why[:300], at=self.clock().isoformat()))
        self.event(row, why[:200])

    def _round(self):
        try:
            self.tick()
            self.fault = None
        except Exception as exc:        # the next round may work; until then every page says the queue is stuck
            self._note_fault(exc)

    def _note_fault(self, exc):
        """Called inside an ``except``. The page shows it, the file has the details for support."""
        count = (self.fault or {}).get("count", 0) + 1
        self.fault = dict(text=(str(exc) or type(exc).__name__)[:300], at=self.clock().isoformat(), count=count)
        try:
            (self.root / "scheduler-error.txt").write_text(
                self.fault["at"] + "\n" + traceback.format_exc()[-8000:], encoding="utf8")
        except OSError:
            pass            # a full disk: the page still shows ``fault``, and the queue must go on

    def loop(self):
        while not self.closed.is_set():
            self._round()
            self.wake.wait(5)
            self.wake.clear()

    def close(self):
        self.closed.set()
        self.wake.set()
        self.pool.shutdown(wait=True)
        try:
            self._save_waiting()
        except (sqlite3.Error, OSError):
            pass            # the next launch treats those steps as cut off and looks before it sends
        self.sql.close()
        os.close(self.data_lock)
