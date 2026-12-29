"""คลัง Template กลางของ Triple School สำหรับ Shopee Affiliate Auto (docs/template-center/PLAN.md "Shopee Auto")

แนวคลิปที่หน้าจอ ตัวตรวจ ตัวสร้างคำขอ AI และหน้าทดลองใช้ เป็นรายการเดียวกัน (Provider.catalog()["templates"]):
แนวจากคลังกลาง (แยกแนวเดิมสำหรับงานที่บันทึกไว้เท่านั้น) + เทมเพลตของลูกค้าเอง
(personal_templates.py) แนวกลางที่ผูก legacyIds กับแนวเดิม (เช่น "review") ใช้ id เดิม จึงไม่ต้องย้ายข้อมูล Flow
การซิงก์เขียนเฉพาะโฟลเดอร์ template-catalog/ ไม่แตะไฟล์เทมเพลตของลูกค้า
"""
import re

from template_catalog import TemplateCatalog, adapters

PROGRAM = "shopee-affiliate-auto"
PREVIEW_ROUTE = "/api/template-preview"
PREVIEW_ID = re.compile(r"^tpl_[a-f0-9]{12}$")
_BAD_DATA = {"INVALID", "CORRUPT", "STALE", "TOO_LARGE", "ASSET", "ASSET_CORRUPT"}      # template_catalog.client codes


def credentials(account):
    def read():
        user = getattr(account, "user", None)
        if not account.allowed() or not user:
            return None
        try:
            token = account.token()
        except (OSError, ValueError):
            return None
        return {"token": token, "device_id": account.device, "user_id": user["id"]}
    return read


def make(root, account=None):
    return TemplateCatalog(PROGRAM, root, credentials(account) if account else None)


def preview_url(item):
    return f"{PREVIEW_ROUTE}?id={item['id']}" if item.get("preview") else ""


def legacy_templates(legacy_styles, legacy_names):
    """Resolve old saved jobs without seeding the selectable catalog."""
    return [dict(id=key, name=legacy_names.get(key, key), source="bundled", preview="", **style)
            for key, style in legacy_styles.items()]


def with_own(catalog, own):
    """Add the customer's templates after the others. ``own`` = personal_templates.offered(). Whatever ids a server
    release carries, an own template keeps its place: a server style with the same id is the one left out."""
    styles, info = own
    taken = {s["id"] for s in styles}
    others = [t for t in catalog.get("templates", []) if t["id"] not in taken]
    return dict(catalog, templates=others + styles, mine=info)


def merged(base, center, legacy_styles, legacy_names):
    styles = legacy_templates(legacy_styles, legacy_names)
    info = described(center)
    if info["usingFallback"]:
        return dict(base, templates=[], legacyTemplates=styles, center=info)
    # Keep the published order, including an intentionally empty release. Old Flow ids
    # still resolve, but unmatched local styles aren't offered as new central templates.
    known = {t["id"] for t in styles}
    items = [dict(item, legacyIds=[key for key in item.get("legacyIds", []) if key in known])
             for item in center.items()]
    templates = adapters.merge([], items, lambda it, lid: adapters.shopee_style(it, lid, preview_url))
    published = {t["id"] for t in templates}
    legacy = [t for t in styles if t["id"] not in published]
    return dict(base, templates=templates, legacyTemplates=legacy, center=info)


def _trouble(status):
    """``(state, sentence)`` for why the newest server list is not here, or ("ready", "")."""
    code, error = status.get("lastErrorCode") or "", status.get("lastError") or ""
    if not status.get("loggedIn") and status["usingFallback"]:
        return "signedOut", "เข้าสู่ระบบ Triple School ก่อน จึงจะดึงแนวคลิปจาก Server ได้"
    if status.get("revoked"):
        return "denied", error or "บัญชีนี้ยังไม่มีสิทธิ์รับแนวคลิปจาก Server"
    if code == "NETWORK":
        return "offline", "ต่อ Server ไม่ได้ ตรวจอินเทอร์เน็ตของเครื่องนี้"
    if code in _BAD_DATA:
        return "badData", "ข้อมูลที่ได้จาก Server ไม่ครบ จึงยังไม่เปลี่ยนรายการ"
    if error:
        return "down", "Server ของ Triple School ยังตอบไม่ได้ (" + error[:120] + ")"
    if status["usingFallback"]:
        return ("off", "Server ปิดคลังแนวคลิปอยู่") if status.get("releaseId") else (
            "never", "ยังไม่เคยดึงแนวคลิปจาก Server")
    return "ready", ""


def described(center):
    """center.status() plus ``state`` and ``text``: one Thai sentence on what is wrong and what is used meanwhile."""
    status = center.status()
    state, trouble = _trouble(status)
    if state == "ready":
        text = f"ใช้แนวคลิปจาก Server รุ่น {status['releaseId']} · {status['items']} แนว"
    elif status["usingFallback"]:
        text = trouble + " · ยังไม่มีรายการจากเซิร์ฟเวอร์"
    else:
        text = trouble + f" · ใช้แนวที่บันทึกไว้ในเครื่อง รุ่น {status['releaseId']} ไปก่อน"
    if state in ("offline", "down", "badData"):
        text += " โปรแกรมจะลองใหม่เอง"
    return dict(status, state=state, text=text)


def sync(center):
    """One sync asked for by a person. ``added``: the names of styles that were not here before."""
    before = {i["id"] for i in center.items()}
    result = center.sync(manual=True)
    added = [i["name"] for i in center.items() if i["id"] not in before] if result.get("ok") else []
    return dict(center=result, added=added, status=described(center))


def preview_file(center, template_id):
    if not isinstance(template_id, str) or not PREVIEW_ID.match(template_id):
        return None
    return center.preview_file(center.item(template_id))
