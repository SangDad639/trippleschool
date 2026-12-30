"""What still has to be done before the program can work: this computer, the accounts, and one Flow set.

Every item says what is true now, never what is hoped for: ``ok`` True, False, or None when it has not been looked
at in this launch. ``must`` marks what stops the work; the others only warn. ``fix`` names a button the screen has
(app.js actions), so nobody is told about a problem without the way to solve it. Nothing here opens Chrome, a
phone, an AI or the internet.
"""
import clip_store
import codex_cli
import media_tools
from rows import DESTS, needs_channel
import scheduler
import style_gate

DEST_NAMES = dict(fb="Facebook Reels", yt="YouTube Shorts", ph="Shopee Video")
SERVICE_NAMES = dict(sp="Shopee Affiliate", ai="Meta AI", fb="Facebook", yt="YouTube", ph="มือถือ Android")
STEP_OF = dict(sp="links", ai="make", fb="post", yt="post")
HOLD_TEXT = dict(login="ต้องเข้าสู่ระบบใหม่", captcha="ต้องยืนยันตัวตน", credit="เครดิตหรือโควตาหมด",
                 phone="มือถือต้องตรวจ", target="เพจหรือช่องที่เลือกใช้ไม่ได้", template="แนวคลิปถูกถอนแล้ว")


def item(key, title, ok, text="", fix=None, must=True):
    return dict(key=key, title=title, ok=ok, text=text, fix=fix, must=must)


def fix(action, label):
    return dict(action=action, label=label)


# ----- this computer ------------------------------------------------------------------------------

def _chrome():
    import shopee_chrome
    try:
        shopee_chrome.chrome_path()
        return item("chrome", "Google Chrome", True, "พบในเครื่องแล้ว")
    except RuntimeError as exc:
        return item("chrome", "Google Chrome", False, str(exc) or "ยังไม่มี Chrome ในเครื่อง")


def _video_tools():
    found = media_tools.health()
    return item("ffmpeg", "เครื่องมือวิดีโอ", found["ok"], found["note"] or "ต่อและตรวจคลิปได้")


def _codex():
    found = codex_cli.status()
    if not found["installed"]:
        return item("codex", "Codex เขียนบทและแคปชัน", False, found["note"], fix("tab:help", "ดูวิธีติดตั้ง"))
    if found.get("outdated"):
        return item("codex", "Codex เขียนบทและแคปชัน", False, found["note"], fix("tab:help", "ดูวิธีติดตั้ง"))
    if found["signedIn"]:
        return item("codex", "Codex เขียนบทและแคปชัน", True, "เข้าสู่ระบบแล้ว")
    return item("codex", "Codex เขียนบทและแคปชัน", found["signedIn"], found["note"],
                fix("codexLogin", "เข้าสู่ระบบ Codex"))


def _disk(root):
    free = clip_store.free_bytes(root)
    text = f"เหลือ {free / clip_store.GB:.0f} GB"
    if free < clip_store.STOP_BELOW:
        return item("disk", "พื้นที่เก็บคลิป", False, text + " ไม่พอสร้างคลิป", fix("tab:library", "ลบคลิปเก่า"))
    if free < clip_store.WARN_BELOW:
        return item("disk", "พื้นที่เก็บคลิป", False, text + " ใกล้เต็ม", fix("tab:library", "จัดการคลิป"), must=False)
    return item("disk", "พื้นที่เก็บคลิป", True, text)


def computer(root):
    return [_chrome(), _video_tools(), _codex(), _disk(root)]


# ----- accounts -----------------------------------------------------------------------------------

def _step_state(account, service):
    """(ok, text): True only for a check made in this launch."""
    if not account.get("connected"):
        return False, account.get("error") or "ยังไม่ได้เชื่อมต่อ"
    if service == "ph":
        return (True, "ผูกเครื่องแล้ว") if account.get("serial") else (False, "ยังไม่ได้ผูกกับเครื่องจริง")
    if service == "sp" and (status := account.get("spStatus")):
        if status["hold"]:
            return False, status["reason"]
        if status["remaining"]:
            # A schedule can still be prepared and an explicitly verified product reused.
            return None, "พักค้นหาและสร้างลิงก์ใหม่ถึง " + status["until"][11:16] + " น. (เวลาไทย)"
        if not account.get("fresh") or status["search"]["state"] != "ok" or status["link"]["state"] != "ok":
            return None, "ยังไม่ได้ยืนยันทั้งการค้นหาและลิงก์ในรอบนี้"
        return True, "ค้นหาและตรวจลิงก์แล้ว"
    check = (account.get("checks") or {}).get(STEP_OF[service]) or {}
    if check.get("ok") is False:
        return False, check.get("reason") or "ยังใช้งานไม่ได้"
    if not account.get("fresh"):
        return None, "ยังไม่ได้ตรวจในรอบนี้ โปรแกรมจะตรวจให้ก่อนใช้งาน"
    return True, "พร้อมใช้งาน"


def service(state, key, must=True):
    """The best account of one service: the setup needs one that works, not all of them."""
    rows = [a for a in state["accounts"] if a["service"] == key]
    fixes = fix("tab:phones", "เชื่อมต่อมือถือ") if key == "ph" else fix("tab:input", "เชื่อมบัญชี")
    if not rows:
        return item(key, SERVICE_NAMES[key], False, "ยังไม่มีบัญชี" if key != "ph" else "ยังไม่มีมือถือ", fixes, must)
    seen = [_step_state(a, key) for a in rows]
    for wanted in (True, None):
        if any(ok is wanted for ok, _ in seen):
            text = next(text for ok, text in seen if ok is wanted)
            return item(key, SERVICE_NAMES[key], wanted, f"{text} · {len(rows)} บัญชี" if len(rows) > 1 else text,
                        None if wanted else fixes, must)
    return item(key, SERVICE_NAMES[key], False, seen[0][1], fixes, must)


def overview(state, computer_items):
    """The setup page: what the whole program needs, in the order it is done."""
    accounts = [service(state, "sp"), service(state, "ai")]
    targets = [service(state, key, must=False) for key in DESTS]
    reached = [t for t in targets if t["ok"] is not False]
    targets.append(item("dest", "มีปลายทางอย่างน้อย 1 ช่องทาง", bool(reached), "" if reached else
                        "เชื่อม Facebook, YouTube หรือมือถือ อย่างใดอย่างหนึ่ง", None if reached else fix("tab:input", "เชื่อมบัญชี")))
    ready = [r for r in state["rows"] if not blockers(row_items(state, r))]
    flow = [item("flow", "มีชุดที่ตั้งค่าครบ", bool(ready), f"พร้อมเริ่ม {len(ready)} จาก {len(state['rows'])} ชุด"
                 if state["rows"] else "ยังไม่มีชุด", None if ready else fix("tab:flow", "ตั้งค่าชุด"))]
    return dict(computer=computer_items, accounts=accounts, targets=targets, flow=flow)


# ----- one Flow set -------------------------------------------------------------------------------

def _held(state, keys):
    return next((HOLD_TEXT.get(state["holds"][k], "รอคุณแก้ไข") for k in keys if k in state["holds"]), "")


def _account_item(state, row, key):
    account = next((a for a in state["accounts"] if a["id"] == row[key]), None)
    if not account:
        return item(key, SERVICE_NAMES[key], False, "ยังไม่ได้เลือกบัญชี", fix(f"play:{row['id']}" if key == "ai"
                                                                         else f"sp:{row['id']}", "เลือกบัญชี"))
    held = _held(state, [account["id"]])
    ok, text = (False, held) if held else _step_state(account, key)
    if key == "sp" and (account.get("connected") or (account.get("spStatus") or {}).get("listDenied")):
        sp = account.get("spStatus") or {}
        ready = (row.get("reserveStatus") or {}).get("ready", 0)
        reason = state["holds"].get(account["id"])
        if sp.get("listDenied") or (reason in (None, "captcha") and (reason or sp.get("remaining"))):
            if sp.get("listDenied"):
                text = "อ่านรายการสินค้าใหม่ไม่ได้"
            if sp.get("remaining"):
                text = "พักค้นหาและเติมคลังถึง " + sp["until"][11:16] + " น."
            if ready:
                return item(key, f"{SERVICE_NAMES[key]} · {account['name']}", False,
                            f"ใช้สินค้าจากคลังได้ {ready} รายการ · " + text, must=False)
    return item(key, f"{SERVICE_NAMES[key]} · {account['name']}", ok, text,
                fix("tab:input", "ไปที่บัญชี") if ok is False else None)


def _dest_item(state, row, key):
    dest, choose = row["dest"][key], fix(f"dest:{row['id']}", "เลือกปลายทาง")
    account = next((a for a in state["accounts"] if a["id"] == dest.get("account")), None)
    title = DEST_NAMES[key]
    if key == "ph" and not dest.get("account"):
        return item(key, title, False, "ยังไม่ได้เลือกมือถือ ทำคลิปได้แต่จะเก็บคลิปไว้ ไม่ส่งเข้าเครื่องใด", choose, must=False)
    if not account:
        return item(key, title, False, "ยังไม่ได้เลือกบัญชี", choose)
    if key == "fb":
        page = next((p for p in account.get("pages") or [] if p["id"] == dest.get("page")), None)
        if not page:
            return item(key, title, False, "ยังไม่ได้เลือกเพจ" if not dest.get("page") else "ไม่พบเพจที่เลือกในบัญชีนี้แล้ว", choose)
        title += " · " + (page.get("name") or page["id"])
    if key == "yt" and needs_channel(account, dest):
        return item(key, title, False, "บัญชีนี้มีหลายช่อง ยังไม่ได้เลือกช่องที่จะโพสต์", choose)
    held = _held(state, [account["id"], scheduler.target_key(row, key)])
    ok, text = (False, held) if held else _step_state(account, key)
    if key == "ph" and ok:
        live = next((d for d in (state.get("phones") or {}).get("devices") or [] if d["id"] == account["id"]), {})
        ok = {"ready": True, "": None, None: None}.get(live.get("state"), False)
        text = {True: "พร้อม", None: "ยังไม่ได้ตรวจมือถือในรอบนี้"}.get(ok, "มือถือยังไม่พร้อม Shopee Video จะรอจนกว่าจะพร้อม")
        return item(key, title, ok, text, None if ok else fix("tab:phones", "ตรวจมือถือ"), must=False)
    # Shopee Video waits by itself for its phone; it only stops a set that posts nowhere else.
    alone = [k for k in DESTS if row["dest"][k]["on"]] == [key]
    return item(key, title, ok, text, fix(*(("tab:phones", "ตรวจมือถือ") if key == "ph" else ("tab:input", "ไปที่บัญชี")))
                if ok is False else None, must=key != "ph" or alone)


def _times_item(state, row):
    """Say it before it happens: posts closer together than the room set between posts will move."""
    schedule = row["schedule"]
    if schedule.get("auto"):
        return item("times", "ตารางโพสต์", True, f"เกลี่ยอัตโนมัติ {len(schedule['times'])} คลิปต่อวัน")
    minutes = sorted(int(t[:2]) * 60 + int(t[3:]) for t in schedule["times"])
    closest = min((b - a for a, b in zip(minutes, minutes[1:])), default=1440)
    text = f"{len(minutes)} คลิปต่อวัน"
    for key in (k for k in DESTS if row["dest"][k]["on"] and row["dest"][k].get("account")):
        limit = scheduler.limits_of(state, row, key)
        if closest < limit["gap"]:
            return item("times", "ตารางโพสต์", False, f"{text} · บางรอบห่างกัน {closest} นาที แต่ตั้งเว้นระยะ {DEST_NAMES[key]} "
                        f"ไว้ {limit['gap']} นาที บางโพสต์จะเลื่อน", fix(f"schedule:{row['id']}", "แก้เวลา"), must=False)
        if limit["perDay"] and len(minutes) > limit["perDay"]:
            return item("times", "ตารางโพสต์", False, f"{text} แต่ {DEST_NAMES[key]} ตั้งไว้ไม่เกิน {limit['perDay']} โพสต์ต่อวัน",
                        fix(f"schedule:{row['id']}", "แก้จำนวน"), must=False)
    return item("times", "ตารางโพสต์", True, text)


def row_items(state, row):
    """Everything one set needs before it may run and post."""
    used = [k for k in DESTS if row["dest"][k]["on"]]
    styled = bool(row["styles"] or row["custom"])
    template = _held(state, [style_gate.hold_key(row["id"])])
    items = [_account_item(state, row, "sp"), _account_item(state, row, "ai"),
             item("rules", "กฎเลือกสินค้า", bool(row["productRules"]), "" if row["productRules"] else "ยังไม่ได้ตั้งคำค้นและกฎ",
                  None if row["productRules"] else fix(f"rules:{row['id']}", "ตั้งกฎสินค้า")),
             item("templates", "แนวคลิป", bool(row["designs"]) and not template, template or (
                 f"เลือกไว้ {len(row['designs'])} แนว" if row["designs"] else "ยังไม่ได้เลือก"),
                  None if row["designs"] and not template else fix(f"templates:{row['id']}", "เลือกแนวคลิป")),
             item("styles", "สไตล์แคปชัน", styled, "" if styled else "ยังไม่ได้เลือก",
                  None if styled else fix(f"styles:{row['id']}", "เลือกสไตล์")), _times_item(state, row)]
    if not used:
        items.append(item("dest", "ปลายทาง", False, "ยังไม่ได้เปิดช่องทางใด", fix(f"dest:{row['id']}", "เลือกปลายทาง")))
    return items + [_dest_item(state, row, key) for key in used]


def blockers(items):
    return [i for i in items if i["must"] and i["ok"] is False]


def flow(state, row, computer_items):
    """The check shown before a set starts: nothing is asked of any AI while something here is missing."""
    checks = computer_items + row_items(state, row)
    if "codex" in state["holds"]:
        checks = [dict(c, ok=False, text=_held(state, ["codex"])) if c["key"] == "codex" else c for c in checks]
    return dict(items=checks, ready=not blockers(checks), unknown=sum(c["ok"] is None for c in checks))
