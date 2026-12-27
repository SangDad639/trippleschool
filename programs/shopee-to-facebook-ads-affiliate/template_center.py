"""คลัง Template กลางของ Triple School สำหรับ Shopee to Facebook Ads (docs/template-center/PLAN.md "Ads")

- บัญชี: ใช้บัญชี Triple School ที่ล็อกอินใน MV Studio (support.account — ทางเดียวกับการส่งรายงาน)
  ผู้ดูแลต้องให้สิทธิ์อ่านคลังของ Ads เป็นรายบัญชี (tc grant) เพราะ Ads ยังไม่มีสินค้า/ระบบล็อกอินของตัวเอง
- แม่แบบกลาง: id = hub_<templateId> แยกจากเลข 0-4 ของสไตล์ในโค้ด และ id 12 หลักของแม่แบบที่ผู้ใช้แกะเอง
  เก็บ directions ต่อรูปแบบ (square/carousel/video) ไปถึงขั้นวางภาพจริง (templates.guidance)
- แคปชันกลาง: id ถาวร hub_<templateId> · งานเก็บเป็นก้อน {id,title,text,revision} ใน job["captions"]
  คู่กับเลข index เดิม 0-9 (ตารางคงที่ ไม่เลื่อน) · -1 ยังหมายถึงข้อความที่เขียนเอง
- ไม่แตะ library/ ของลูกค้า ไม่อัปโหลดอะไรกลับ
"""
import re

from template_catalog import TemplateCatalog, adapters

PROGRAM = "shopee-to-facebook-ads-affiliate"
HUB_TEMPLATE = re.compile(r"^hub_tpl_[a-f0-9]{12}$")
HUB_CAPTION = re.compile(r"^hub_tpl_[a-f0-9]{12}$")
PREVIEW_PATH = re.compile(r"^/hub-preview/(tpl_[a-f0-9]{12})\.jpg$")
_center = None


def credentials():
    import support
    try:
        acc = support.account()
    except ValueError:
        return None
    return {"token": acc["token"], "device_id": acc["device_id"], "user_id": acc["email"].strip().casefold()}


def center(root=None):
    global _center
    if _center is None or (root is not None and _center.store.root.parents[1] != root):
        from core import ROOT
        _center = TemplateCatalog(PROGRAM, root or ROOT, credentials, track_account=False)  # ไม่มี worker process
    return _center


def _items():
    try:
        return center().items()
    except Exception:  # คลังกลางมีปัญหาต้องไม่ทำให้หน้าเลือกเทมเพลตพัง
        return []


def merge_library(base):
    """แม่แบบเดิม (ตัวอย่างที่มากับโปรแกรม + สไตล์ในโค้ด + ของผู้ใช้) + แม่แบบกลาง"""
    items = _items()
    return adapters.merge(base, items, adapters.ads_template) if items else base


def hub_captions():
    return [adapters.ads_caption(it) for it in _items()]


def preview_file(path):
    m = PREVIEW_PATH.match(path)
    if not m:
        return None
    c = center()
    return c.preview_file(c.item(m.group(1)))


def status():
    try:
        return center().status()
    except Exception as exc:
        return {"usingFallback": True, "reason": f"อ่านคลังกลางไม่ได้: {type(exc).__name__}"}


def sync():
    return {"center": center().sync(manual=True)}
