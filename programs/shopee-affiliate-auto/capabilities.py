"""What this build can really do, and why it cannot do the rest.

The screen draws its buttons from this, the server refuses commands with it, and the queue checks it
again right before a step touches a service. A button that is merely hidden is not enough: old data,
a resumed task or a hand-made request would still reach a service this build never finished.
"""
from datetime import datetime
from pathlib import Path

import legs
from rows import DESTS
from storage import read

APP = Path(__file__).resolve().parent
BUILD = "build.json"                    # written by tools/package.py: "channel" is "rc" or "final"
EVIDENCE = "release-evidence.json"      # {capability: {"at", "version", "what"}}: seen working on the real service
MODES = ("simulation", "development", "production")
_STAGES = ("search", "creative", "render")

_LATER = "รุ่นนี้ยังไม่เปิดใช้"
REASONS = dict(
    creative="รุ่นนี้ยังไม่เขียนบทและแคปชัน การทดสอบจะจบหลังได้สินค้าและลิงก์",
    render="รุ่นนี้ยังไม่สร้างคลิป",
    phoneDraft="รุ่นนี้ยังไม่ส่งคลิปเข้ามือถือ",
    publishPh="รุ่นนี้ยังไม่โพสต์ Shopee Video",
    publishFb="รุ่นนี้ยังไม่โพสต์ Facebook Reels",
    publishYt="รุ่นนี้ยังไม่โพสต์ YouTube Shorts",
    schedule="ยังเริ่มตามตารางไม่ได้ เพราะรุ่นนี้ยังสร้างคลิปและโพสต์ไม่ได้ ใช้ “ดูสินค้าและลิงก์ 1 ครั้ง” แทน",
    syncCatalog="การโหลดคลัง Template จาก Server " + _LATER,
    connectAi="การเชื่อม Meta AI ในโปรแกรมนี้" + _LATER,
    connectFb="การเชื่อม Facebook ในโปรแกรมนี้" + _LATER,
    connectYt="การเชื่อม YouTube ในโปรแกรมนี้" + _LATER,
)
KEYS = ("phoneScan", "phoneView", "search", "makeLink", "creative", "render", "phoneDraft",
        "publishPh", "publishFb", "publishYt", "schedule", "syncCatalog",
        "connectSp", "connectAi", "connectFb", "connectYt")
STEP = dict(search="search", creative="creative", render="render",
            fb="publishFb", yt="publishYt", ph="publishPh")
CONNECT = dict(sp="connectSp", ai="connectAi", fb="connectFb", yt="connectYt")
_PUBLISH = dict(fb="publishFb", yt="publishYt", ph="publishPh")
PHONE_CONNECT = "มือถือไม่ต้องกดเชื่อม ตรวจและตั้งชื่อที่หน้า “เชื่อมต่อมือถือ”"


def _declare(on, notes=None):
    notes = notes or {}
    return {k: dict(on=k in on, reason="" if k in on else REASONS.get(k, _LATER), note=notes.get(k, ""))
            for k in KEYS}


# Built and tested offline, never yet against the real service. The sold build keeps them off until a
# person has seen each one work for real; development turns them on so they can be tried.
UNPROVEN = ("connectAi", "connectFb", "connectYt", "creative", "render", "phoneDraft", "publishPh", "publishFb",
            "publishYt", "schedule", "syncCatalog")
UNPROVEN_NOTE = "ยังไม่เคยทดสอบกับของจริง · ใช้บัญชี โควตา และโพสต์จริงเมื่อคุณกด"
RC_NOTE = "รุ่นทดสอบ · ขั้นนี้ยังไม่เคยยืนยันกับบริการจริง ตรวจผลทุกครั้ง"
# On in every build: these look at things or make a link, and publish nothing. Nobody has written down having seen
# them work for real either, so a build for sale needs a record of each of them too (``unproven_for_release``).
OPEN = {"phoneScan", "phoneView", "search", "makeLink", "connectSp"}


def _saved(app, name):
    try:
        found = read(Path(app) / name)
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def channel(app=APP):
    """"rc" for a build made to be tried by people who know it is one, "final" for the one that is sold."""
    return "rc" if _saved(app, BUILD).get("channel") == "rc" else "final"


def _is_evidence(entry):
    try:
        datetime.fromisoformat(entry["at"])
        return bool(entry["version"].strip()) and len(entry["what"].strip()) >= 10
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def proven(app=APP):
    """What a person has seen work for real, with a written record of it."""
    record = _saved(app, EVIDENCE)
    return {k for k in KEYS if _is_evidence(record.get(k))}


def unproven_for_release(app=APP):
    """What still keeps this program from being sold. tools/package.py asks before it makes a final build."""
    known = proven(app)
    return [k for k in KEYS if k not in known]


def production(app=APP):
    known = proven(app)
    if channel(app) == "rc":
        return _declare(set(KEYS), {k: RC_NOTE for k in KEYS if k not in known})
    return _declare(OPEN | known)


def development():
    return _declare(OPEN | set(UNPROVEN), {k: UNPROVEN_NOTE for k in UNPROVEN})


def simulation():
    return _declare(set(KEYS))


def allowed(caps, key):
    """``caps`` None means a connector that declares nothing (the test doubles): everything runs."""
    return caps is None or caps[key]["on"]


def reason(caps, key):
    return "" if allowed(caps, key) else caps[key]["reason"]


def send_key(intent, dest):
    """What sending ``dest`` with this intent needs. Only the phone saves drafts (``phoneDraft``)."""
    return "phoneDraft" if intent == "draft" and dest == "ph" else _PUBLISH[dest]


def needs(task):
    """The capabilities the rest of this task needs. A look-only test ends wherever the build ends;
    a kept clip ("hold") needs nothing to send until a person chooses how."""
    intent = legs.intent_of(task)
    if intent == "preview" and not task.get("clipTest"):
        return ["search", "makeLink"] if task["stage"] == "search" else []
    keys = []
    if task["stage"] in _STAGES:
        keys = [STEP[s] for s in _STAGES[_STAGES.index(task["stage"]):]]
        if task["stage"] == "search":
            keys.append("makeLink")
    if intent in ("hold", "preview"):
        return keys
    return keys + [send_key(intent, k) for k, leg in task["legs"].items() if leg["state"] not in legs.SETTLED]


def first_missing(caps, keys):
    return next((reason(caps, k) for k in keys if not allowed(caps, k)), "")


def refusal(caps, payload, state, account_refusal=None):
    """Why this command must not run in this build, or "" when it may."""
    if caps is None:
        return ""
    name = payload.get("action")
    if name == "run":
        return reason(caps, "schedule")
    if name == "test":
        if payload.get("publish") is True:
            row = next((r for r in state["rows"] if r["id"] == payload.get("id")), None)
            dests = [k for k in DESTS if row and row["dest"][k]["on"]]
            return first_missing(caps, ["search", "makeLink", "creative", "render"] + [_PUBLISH[k] for k in dests])
        clip = ["creative", "render"] if payload.get("clip") is True else []
        return first_missing(caps, ["search", "makeLink"] + clip)
    if name == "resume":
        open_tasks = [t for t in state["tasks"] if t["row"] == payload.get("id") and t["stage"] not in legs.TERMINAL]
        return next(filter(None, (first_missing(caps, needs(t)) for t in open_tasks)), "")
    if name == "retryTask":
        task = next((t for t in state["tasks"] if t["id"] == payload.get("taskId")), None)
        return first_missing(caps, needs(dict(task, stage=task["stopped"]["stage"]))) if task and task.get("stopped") else ""
    if name in ("retryLeg", "legNoPost"):
        task = next((t for t in state["tasks"] if t["id"] == payload.get("taskId")), None)
        dest = payload.get("dest") if payload.get("dest") in _PUBLISH else "fb"
        return reason(caps, send_key(legs.intent_of(task) if task else "publish", dest))
    if name == "syncCatalog":
        return reason(caps, "syncCatalog")
    if name in ("connect", "reloadPages"):
        account = next((a for a in state["accounts"] if a["id"] == payload.get("id")), None)
        if account and account["service"] == "ph":
            return PHONE_CONNECT
        if account:
            return reason(caps, CONNECT[account["service"]]) or (account_refusal(account) if account_refusal else "")
    if name in ("phoneScan", "phoneBind", "phoneKeyboardInstall"):
        return reason(caps, "phoneScan")
    return ""


# ----- accounts saved by an earlier build ---------------------------------------------------------

# What dev.py used to create on a first run and mark ready without checking anything.
_OLD_STAND_INS = {"Meta AI (จำลอง)", "Facebook (จำลอง)", "ช่อง YouTube (จำลอง)", "มือถือ (จำลอง)"}
_OLD_PHONE_FLAGS = ("usb", "unlocked", "shopee")
STAND_IN_NOTE = "บัญชีจำลองจากรุ่นก่อน ยังไม่เคยตรวจจริง กรุณาเชื่อมใหม่"
LEGACY_PHONE_NOTE = "ยังไม่ได้ผูกกับมือถือจริง เลือกเครื่องที่ตรวจพบในหน้าเชื่อมต่อมือถือ"


def _retire(account):
    """Change ``account`` so nothing pretended survives. True when it changed."""
    before = dict(account)
    if account["service"] == "ph":
        for flag in _OLD_PHONE_FLAGS:
            account.pop(flag, None)
        if not account.get("serial"):
            account.update(connected=False, error=LEGACY_PHONE_NOTE)
    pretend_phone = account.get("simulated") or str(account.get("serial", "")).startswith("sim-")
    if pretend_phone or (account["name"] in _OLD_STAND_INS and not account.get("sharedProfile")
                         and not account.get("serial")):
        account.update(connected=False, standIn=True, error=STAND_IN_NOTE)
    return account != before


def retire_unverified(engine):
    """Keep every saved account and its id, so Rows still point at it, but make what an earlier build
    only pretended read as not connected. Safe to run on every start."""
    with engine.lock:
        state = engine.get("state")
        changed = [_retire(a) for a in state["accounts"] + state["removedAccounts"]]
        if any(changed):
            engine.commit(state)
    return sum(changed)
