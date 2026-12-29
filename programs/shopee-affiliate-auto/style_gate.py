"""Clip styles checked before a search spends anything. Ported in spirit from Thaimart 0.1.5
``Engine.lock_template``: a style taken off the server is not the same as a server that cannot be read.

  ready  at least one chosen (or newly added) style can be used
  wait   the server catalog (or the customer's own template file) cannot be read yet: try again soon, nothing is
         spent, nobody is asked
  gone   every chosen style was withdrawn, deleted by the customer, or cannot make the length the set asks for:
         the set is paused until a person chooses again
"""
import random

import creative_plan

WAIT_SECONDS = 20
WAITING = "รอดึงแนวคลิปจาก Server แล้วจะทำต่อเอง"
GONE = ("แนวคลิปที่เลือกไว้ใช้ไม่ได้แล้ว (ถูกถอนออกจากคลัง ถูกลบ หรือไม่รองรับความยาวคลิปของชุดนี้) "
        "เลือกแนวใหม่แล้วกดเริ่มอีกครั้ง")
HOLD = "template"


def hold_key(row_id):
    """The Row itself waits, not one of its accounts."""
    return "row:" + row_id


def read(provider):
    """The provider's template_state(), or None for one that has none (tests) or could not be read now."""
    declare = getattr(provider, "template_state", None)
    if not declare:
        return None
    try:
        return declare()
    except (OSError, ValueError):
        return None


def _may_return(design, styles):
    """A missing style that is only unread, not gone. An own template never waits for the server."""
    return not styles.get("ownRead", True) if creative_plan.is_own(design) else not styles["synced"]


def verdict(config, styles):
    if styles is None:
        return "ready"
    ids, by_id = set(styles["ids"]), {t["id"]: t for t in styles["templates"]}
    chosen = list(dict.fromkeys(config.get("designs") or []))
    missing = [d for d in chosen if d not in ids]
    if any(_may_return(d, styles) for d in missing):
        return "wait"
    usable = [d for d in chosen if d in ids and creative_plan.fits(by_id.get(d, {}), config.get("length"))]
    if usable or creative_plan.new_styles(config, styles["templates"]):
        return "ready"
    return "gone"


def freeze(task, styles):
    """Put the definitions of the chosen styles on the task when its work begins, so an edit or a delete while the
    product is being searched changes nothing in it. Call after verdict() said "ready"."""
    if styles is not None and not creative_plan._frozen(task):
        designs = creative_plan._designs(task)
        added = creative_plan.new_styles(task.get("config"), styles["templates"])
        task["styleSet"] = dict(version=1, designs=designs, styles=creative_plan.freeze_styles(designs + added, styles))
        # The scheduler picked from the saved row before the current catalog was known.
        # Pick once from the expanded set. Retries keep the same video and revision.
        if added:
            options = creative_plan.style_set(task)
            if options:
                task["design"] = random.choice(options)["id"]
