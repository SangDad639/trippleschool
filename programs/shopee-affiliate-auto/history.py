"""Finished work, kept beside the live state instead of inside it.

The live state is one JSON value read and written on every change, so it must stay small for a program that makes
30 clips a day for months. A finished task is written here in full after a few days; the live state keeps a short
form of it (who, what, where, receipts) for the rules and the dashboard, and drops even that after 90 days.
Nothing is ever deleted from here by the program.
"""
from datetime import datetime, timedelta
import json

SLIM_AFTER = timedelta(days=3)
SLIM_WAITING = timedelta(days=30)       # drafts and stopped work a person may still come back to
DROP_AFTER = timedelta(days=90)
_ENDED = {"done", "partial", "missed", "cancelled"}
_WAITING = {"review", "drafted"}
_KEEP = ("id", "key", "row", "name", "at", "start", "stage", "slot", "go", "test", "publish", "intent", "kind", "auto",
         "trial", "clipTest", "legs", "affiliate", "video", "error", "stopped", "cancelledAt", "cancelledFrom",
         "running", "attempts", "retryAt", "design", "style", "seconds", "clip", "aiLabel")
_PRODUCT = ("shopId", "itemId", "name", "image", "shop", "price", "rate", "payout", "url")


def slim(task):
    config = task.get("config") or {}
    small = {k: task[k] for k in _KEEP if k in task}
    small.update(slim=True, config={k: config[k] for k in ("sp", "ai", "dest", "length") if k in config},
                 product={k: v for k, v in (task.get("product") or {}).items() if k in _PRODUCT})
    if not small["product"]:
        del small["product"]
    return small


class History:
    """Uses the engine's own connection; callers hold ``engine.lock``."""

    def __init__(self, sql):
        self.sql = sql
        sql.execute("CREATE TABLE IF NOT EXISTS history (id TEXT NOT NULL, why TEXT NOT NULL, row TEXT NOT NULL,"
                    " at TEXT NOT NULL, savedAt TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (id, why, savedAt))")
        sql.execute("CREATE INDEX IF NOT EXISTS history_at ON history (at)")
        sql.commit()

    def keep(self, task, why, now):
        if why == "finished":       # finished again after a person retried it: one line in the history, the latest
            self.sql.execute("DELETE FROM history WHERE id=? AND why='finished'", (task["id"],))
        self.sql.execute("INSERT OR IGNORE INTO history VALUES (?,?,?,?,?,?)",
                         (task["id"], why, task.get("row") or "", task.get("at") or "", now.isoformat(),
                          json.dumps(task, ensure_ascii=False)))

    def full(self, task_id):
        """The whole saved record of a finished task, the latest one, or None."""
        found = self.sql.execute("SELECT value FROM history WHERE id=? ORDER BY savedAt DESC LIMIT 1",
                                 (task_id,)).fetchone()
        return json.loads(found[0]) if found else None

    def page(self, before=None, limit=50, row=""):
        """Finished tasks after ``before`` in newest-first order: (time, id) of the last one already read, so jobs
        planned for the same minute are never passed over."""
        at, ident = before or ("", "")
        found = self.sql.execute(
            "SELECT value FROM history WHERE why='finished' AND (?='' OR at<? OR (at=? AND id<?)) "
            "AND (?='' OR row=?) ORDER BY at DESC, id DESC LIMIT ?",
            (at, at, at, ident, row, row, max(1, min(int(limit), 200)))).fetchall()
        return [slim(json.loads(v[0])) for v in found]

    def compact(self, state, now):
        """Move what finished long enough ago out of ``state``. True when something moved."""
        kept, moved = [], False
        for task in state["tasks"]:
            age = now - datetime.fromisoformat(task["at"])
            wait = SLIM_AFTER if task["stage"] in _ENDED else SLIM_WAITING if task["stage"] in _WAITING else None
            if wait is None or task.get("running") or age < wait:
                kept.append(task)
                continue
            if not task.get("slim"):
                self.keep(task, "finished", now)
                task, moved = slim(task), True
            if age >= DROP_AFTER:
                moved = True
                continue
            kept.append(task)
        state["tasks"] = kept
        for old in state.pop("archive", None) or []:        # earlier builds kept these in the live state
            self.keep(old, "replaced", now)
            moved = True
        return moved
