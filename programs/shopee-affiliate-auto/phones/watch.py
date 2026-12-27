"""The light background scan, so a phone plugged back in is noticed with the phone page closed.

Without it the queue only knows what the last open page saw: a phone away at post time would stay "away"
until somebody opened the page. One thread, started with the queue and stopped with the program.

How often (``need``): nothing at all with no phone bound; every ``FAST`` seconds while a post waits for a
phone or is due soon; every ``SLOW`` seconds otherwise. After a scan that failed the pause doubles, up to
``REST``, or up to ``WAITING_REST`` while a post is waiting. The phone page keeps its own faster scan; whichever comes first counts for both, and two at
once share one. It only looks (``Scanner.glance``), and skips its turn while Triple Bot keeps every phone still.
"""
from datetime import datetime, timedelta
import threading
import time

import capabilities
import legs

LOOK, FAST, SLOW, REST, WAITING_REST = 10, 18, 120, 600, 60       # seconds
SOON = timedelta(minutes=10)
STOP_WAIT = 3.0


def _wants_phone(task, rows, bound, now):
    """Is this task's phone destination waiting now, or about to be sent?"""
    leg = task["legs"].get("ph")
    if (not leg or task["stage"] in legs.TERMINAL or leg["state"] in legs.SETTLED or task.get("paused")
            or leg.get("holdKind") in ("late", "noPhone") or not legs.sendable(task)
            or task["config"]["dest"]["ph"].get("account") not in bound or now.timestamp() > leg["deadline"]):
        return False
    asked = bool(task.get("go") or leg.get("forced"))
    if not (asked or task.get("kind") == "manual" or rows.get(task["row"])):
        return False        # its set is switched off
    return asked or datetime.fromisoformat(task["at"]) - now <= SOON


def need(state, now):
    """"" (no phone bound, nothing to look for) | "slow" | "fast". Pure."""
    bound = {a["id"] for a in state["accounts"] if a["service"] == "ph" and a.get("serial")}
    if not bound:
        return ""
    rows = {r["id"]: r.get("active") for r in state["rows"]}
    return "fast" if any(_wants_phone(t, rows, bound, now) for t in state["tasks"]) else "slow"


class Watch:
    """``service`` is the PhoneService. ``step`` does one round and says how long to rest, so tests need no thread."""

    def __init__(self, service, clock=time.monotonic):
        self.service, self.engine, self.clock = service, service.engine, clock
        self.fails = 0
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self._run, name="phone-watch", daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        """Ends at once when resting; a scan already running is only a look and is not waited out for long."""
        self.stopped.set()
        if self.thread.is_alive():
            self.thread.join(STOP_WAIT)

    def _run(self):
        while not self.stopped.is_set():
            try:
                rest = self.step()
            except Exception:       # one bad round must not end the watch: rest longer, then look again
                self.fails += 1
                rest = self._pause(FAST)
            self.stopped.wait(rest)

    def _pause(self, every):
        most = WAITING_REST if every == FAST else REST
        return min(most, every * 2 ** min(self.fails, 6)) if self.fails else every

    def _may_look(self):
        engine = self.engine
        return not (engine.closed.is_set() or engine.paused or (engine.allowed and not engine.allowed())
                    or not capabilities.allowed(engine.capabilities(), "phoneScan"))

    def step(self):
        """At most one scan. Returns the seconds until the next round."""
        if not self._may_look():
            return LOOK
        want = need(self.engine.snapshot(), self.engine.clock())
        if not want:
            return LOOK
        service, live = self.service, self.service.live
        if live and live.get("ok"):
            self.fails = 0          # also when it was the page's own scan that worked again
        rest = self._pause(FAST if want == "fast" else SLOW)
        left = rest - (self.clock() - service.scanned_at) if service.scanned_at is not None else 0
        if left > 0:                # looked at a moment ago, by the open page or a post
            if live and live.get("ok"):
                service.look_after()
            return min(LOOK, left)
        if service.busy() or service.locks.gate_held():
            return LOOK
        found = service.scan_now(quiet=True)
        if not (found and found.get("ok")):
            self.fails += 1
        else:
            service.look_after()
        return LOOK
