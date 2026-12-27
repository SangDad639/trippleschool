"""Local job files, campaign planning and deterministic sales checks."""

import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
_location = APP_ROOT / "data-root.local.txt"
ROOT = Path(_location.read_text(encoding="utf-8-sig").strip()) if _location.exists() else APP_ROOT
if not ROOT.is_absolute() or not ROOT.is_dir():
    raise RuntimeError("ตรวจตำแหน่งข้อมูลใน data-root.local.txt")
DATA = ROOT / "projects"
BKK = timezone(timedelta(hours=7))
LOCK = threading.RLock()
MEDIA_FILES = {
    "square": ("square.jpg",),
    "carousel": ("1.jpg", "2.jpg", "3.jpg", "4.jpg"),
    "video": ("video.mp4",),
}
FORMATS = tuple(MEDIA_FILES)
IMAGE_FORMATS = ("square", "carousel")
BASE = 80


def now():
    return datetime.now(BKK)


def read(path):
    # Windows can briefly deny a reader while another worker replaces this file.
    for attempt in range(5):
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.025 * (attempt + 1))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf8",
    )
    try:
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt==4:
                    raise
                time.sleep(0.025*(attempt+1))
    finally:
        tmp.unlink(missing_ok=True)


def problem_service(status):
    message = str(status.get("message", ""))
    if (status.get("stage") == "preflight" or str(status.get("error_code")).startswith("offer_")
            or "โปร สต๊อก หรือราคาเปลี่ยนแปลง" in message):
        return "shopee"
    if "Meta AI" in message:
        return "meta"
    if "Shopee" in message or "CAPTCHA" in message:
        return "shopee"
    if any(word in message for word in ("Codex", "เอเจนต์", "agent", "CLI")):
        return "agent"
    if status.get("phase") in ("draft", "audit", "submit") or "Ads Manager" in message:
        return "ads"
    return None


def verification_request(d, source):
    request = dict(id=uuid.uuid4().hex, source=source)
    write(d / "shopee-check.json", request)
    return request


def pending_verification(d):
    try:
        return read(d / "shopee-check.json")
    except FileNotFoundError:
        return None


def clear_verification(d):
    (d / "shopee-check.json").unlink(missing_ok=True)
    (d / "shopee-focus.json").unlink(missing_ok=True)


def project(key):
    if not re.fullmatch(r"[a-f0-9]{12}", key):
        raise ValueError("รหัสงานไม่ถูกต้อง")
    if (DATA/".deleted"/(key+".json")).exists():
        raise ValueError("งานนี้ถูกลบแล้ว")
    return DATA / key


def update(d, **fields):
    with LOCK:
        state = read(d / "status.json") if (d / "status.json").exists() else {}
        state.update(
            fields, updated=now().isoformat(timespec="seconds"), pid=os.getpid()
        )
        if "state" in fields:
            state.pop("repair_id", None)
            state.pop("repair_chat", None)
            if fields["state"] == "error" and not fields.get("daily_retry"):
                import repair_chat
                try:
                    repair_chat.on_blocked(d, state)
                except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError):
                    # Reporting must never replace the original failure or cause a retry.
                    state["repair_chat"] = "failed"
            else:
                state.pop("failure_type", None)
        write(d / "status.json", state)
        if fields.get("message"):
            path = d / "events.jsonl"
            with path.open("a", encoding="utf8") as log:
                log.write(
                    json.dumps(
                        dict(
                            time=state["updated"],
                            stage=state.get("stage"),
                            message=fields["message"],
                        ),
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        return state


def money(n):
    x = Decimal(str(n))
    if not x.is_finite() or not 0 <= x <= 100000000:
        raise ValueError("จำนวนเงินผิดปกติ")
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def offers(raw):
    found = {}
    for x in raw:
        try:
            key = str(x["shopId"]) + "-" + str(x["itemId"])
            rate = str(x["commissionRate"]).strip()
            pct = Decimal(rate.rstrip("%"))
            if "%" not in rate and pct <= 1:
                pct *= 100
            price = money(x["price"])
            discount = int(float(x.get("discountPct") or 0))
            flash = x.get("isFlashSale") is True
            if (
                not re.fullmatch(r"\d{1,22}-\d{1,22}", key)
                or not price
                or not 0 < pct <= 100
                or not 0 <= discount <= 100
                or x.get("stock") not in (1, True)
                or x.get("stockCount") == 0
                or x.get("status") == "Inactive"
                or not x["name"].strip()
            ):
                continue
            found[key] = dict(
                key=key,
                name=x["name"].strip()[:160],
                price=float(price),
                rate=float(pct),
                discount=discount,
                flash=flash,
                extra=x.get("isCommXtra") is True,
                estimate=float(money(price * pct / 100)),
                image=x.get("img", ""),
                sold=int(x.get("monthlySold", 0)),
            )
        except (
            KeyError,
            ArithmeticError,
            TypeError,
            ValueError,
            AttributeError,
            OverflowError,
        ):
            continue
    return sorted(
        found.values(),
        key=lambda x: (-x["estimate"], -x["sold"], x["key"]),
    )


def check_plan(choices, candidates, count):
    source = {p["key"]: p for p in candidates}
    if not isinstance(choices, list) or not 1 <= len(choices) <= count:
        raise ValueError("จำนวนสินค้าจากเอเจนต์ไม่ถูกต้อง")
    result = []
    for c in choices:
        p = source.pop(c["key"], None)
        prompts = c["prompts"]
        if (
            not p
            or not isinstance(prompts, list)
            or len(prompts) != 5
            or len(set(prompts)) != 5
        ):
            raise ValueError("สินค้าซ้ำ ไม่อยู่ในรายการ หรือมีคำสั่งภาพไม่ครบ 5 ภาพ")
        for s in [c["reason"], c["caption"], *prompts]:
            if (
                not isinstance(s, str)
                or not 2 <= len(s.strip()) <= 1400
                or re.search(r"https?://|www\.", s, re.I)
            ):
                raise ValueError("ตรวจเหตุผล แคปชัน และคำสั่งภาพอีกครั้ง ห้ามใส่ลิงก์เอง")
        result.append(
            dict(p, reason=c["reason"], caption=c["caption"], prompts=prompts)
        )
    return result


def campaign(d, rows, formats=FORMATS):
    sets = []
    for i, p in enumerate(rows, 1):
        tag = f"as{d.name}{i:03}"
        ads = []
        for kind in formats:
            ads.append(
                dict(
                    name=tag + "-" + kind,
                    kind=kind,
                    files=[f"{tag}/{f}" for f in MEDIA_FILES[kind]],
                )
            )
        sets.append(dict(p, tag=tag, budget=BASE, ads=ads, link="", ready=False))
    return dict(name="AS-" + d.name, sets=sets, initial=BASE * len(sets))


def units(rows, tag, day):
    # Reconcile the entire dated snapshot, never add a snapshot to the previous one.
    seen = {}
    invalid = set()
    for row in rows:
        if row["tag"] != tag or row["day"] != day:
            continue
        if row["state"] in ("cancelled", "returned", "rejected"):
            invalid.add(row["line"])
            continue
        if row["state"] not in ("approved", "completed"):
            return None
        n = row["quantity"]
        line = row["line"]
        if (
            not line
            or type(n) is not int
            or n < 1
            or (line in seen and seen[line] != n)
        ):
            return None
        seen[line] = n
    if invalid.intersection(seen):
        return None
    return sum(seen.values())


def evaluate(tag, snapshot, history, rules, moment):
    daily = bool(rules and rules.get("daily_reset"))
    if daily:
        moment = moment.astimezone(BKK)
    day = moment.date().isoformat()
    prev = history.get(tag, {})

    def wait(reason):
        return dict(action="wait", reason=reason, quantity=None)

    if daily and moment.strftime("%H:%M") < rules["start_time"]:
        return wait("ยังไม่ถึงเวลาเริ่มตรวจ")
    if not snapshot.get("complete") or snapshot.get("day") != day:
        return wait("ข้อมูลวันนี้ยังไม่ครบ")
    stamp = datetime.fromisoformat(snapshot["as_of"])
    if stamp.tzinfo is None or not timedelta(0) <= moment - stamp <= timedelta(
        minutes=15
    ):
        return wait("รายงานล่าช้า")
    ad = snapshot["sets"].get(tag)
    if not ad or not ad.get("active") or ad.get("currency") != "THB":
        return wait("ชุดโฆษณาไม่พร้อม")
    q = units(snapshot["orders"], tag, day)
    if q is None:
        return wait("รอยืนยันยอด")
    old = prev if prev.get("day") == day else {}
    if daily and stamp.astimezone(BKK).date() != moment.date():
        return wait("รอรายงานวันนี้")
    if daily and old:
        first = datetime.fromisoformat(day + "T" + rules["start_time"]).replace(tzinfo=BKK)
        interval = timedelta(minutes=rules["interval_minutes"])
        last = datetime.fromisoformat(old.get("checked_at", old["stamp"]))
        if stamp <= datetime.fromisoformat(old["stamp"]) or (moment-first)//interval <= (last-first)//interval:
            return dict(wait("ยังไม่ครบรอบใหม่"), quantity=q)
    elif old and stamp - datetime.fromisoformat(old["stamp"]) < timedelta(minutes=15):
        return dict(wait("ยังไม่ครบรอบใหม่"), quantity=q)
    if not daily:
        q += snapshot.get("prior", {}).get(tag, 0)
    zero = (old if daily else prev).get("zero", 0) + 1 if not q and (daily or money(ad["spent"]) > 0) else 0
    budget = money(ad["budget"])
    result = dict(
        action="hold",
        quantity=q,
        reason="คงงบ",
        budget=float(budget),
        target=float(budget),
        zero=zero,
        stamp=stamp.isoformat(),
        checked_at=moment.isoformat(),
        day=day,
    )
    if not rules:
        result.update(action="review", reason="รอเกณฑ์ปิดและเพิ่มงบ")
    elif (
        not q
        and rules.get("zero_checks")
        and zero >= rules["zero_checks"]
        and (daily or money(ad["spent"]) > 0)
    ):
        result.update(action="pause", reason="ไม่มียอดครบจำนวนรอบ")
    elif rules.get("increment") and q >= rules["step_units"]:
        target = (
            ad.get("initial", BASE) + (q // rules["step_units"]) * rules["increment"]
        )
        if rules.get("limit"):
            target = min(rules["limit"], target)
        if target > budget:
            result.update(action="scale", reason="ถึงยอดขายที่กำหนด", target=target)
    return result


def validate_rules(r):
    if not r:
        return None
    if isinstance(r,dict) and r.get("kind") == "cpc":
        import cpc
        return cpc.validate(r)
    for k in ("zero_checks", "step_units", "increment", "limit"):
        if k in ("zero_checks", "limit", "increment") and r.get(k) is None:
            continue
        if type(r.get(k)) is not int or not 1 <= r[k] <= 100000:
            raise ValueError("เกณฑ์ต้องเป็นจำนวนเต็มบวก")
    return r
