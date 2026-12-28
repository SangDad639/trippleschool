"""คลัง Template กลางของ Triple School สำหรับ Thaimart (docs/template-center/PLAN.md "Thaimart")

- รายการกลางถูกแปลงเป็นรูปเดิม {id,name,prompt,preview} แล้วรวมกับคลังที่ใช้อยู่ (คลังแถม หรือคลัง URL ที่ผู้ใช้ตั้งเอง)
- งานใหม่ตรึง Prompt + แนวแคปชัน + ภาพอ้างอิงไว้ใน task["templatePin"] ตอนสร้างงาน
  ขั้นเขียนบทและขั้นเรนเดอร์ (worker คนละ process) และการ retry ใช้ข้อมูลชุดเดียวกันแม้คลังเปลี่ยน
- งานเก่าที่ไม่มี pin ใช้วิธีเดิม (อ่านคลังตาม id)
"""
import re

from template_catalog import TemplateCatalog, adapters
from template_catalog.client import SyncError
from template_catalog.validate import SCHEMA_VERSION

PROGRAM = "affiliate-link-post"
PREVIEW_ROUTE = "/template-center/preview/"
PREVIEW_PATH = re.compile(r"^/template-center/preview/(tpl_[a-f0-9]{12})\.jpg$")


def credentials(account):
    """บัญชี Triple School ของโปรแกรม (desktop_auth.DesktopAccount) → ข้อมูลที่ client ใช้ขอคลัง"""
    def read():
        user = account.user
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
    return PREVIEW_ROUTE + item["id"] + ".jpg" if item.get("preview") else ""


def merged(base, center):
    """คลังที่หน้าจอและงานใหม่เห็น: รายการเดิม + รายการกลาง (รายการที่แทนของเดิมใช้ id เดิม)"""
    items = center.items()
    bundled = base.get("templates", [])
    fallback_id = "local-agate-pov-30"
    fallback = next((template for template in bundled if template.get("id") == fallback_id), None)

    def convert(item, local_id):
        if fallback and fallback_id in item.get("legacyIds", []):
            local_id = fallback_id
        return adapters.thaimart_template(item, local_id, preview_url)

    templates = adapters.merge([template for template in bundled if template is not fallback], items, convert)
    if fallback and not any(template["id"] == fallback_id for template in templates):
        templates.append(fallback)
    return dict(base, templates=templates, center=center.status())


def pin(catalog, center, design):
    """ตรึงเทมเพลตที่สุ่มได้ไว้กับงาน — คืน None ถ้าไม่พบ (ให้ทางเดิมรายงานข้อผิดพลาด)"""
    template = next((t for t in catalog.get("templates", []) if t.get("id") == design), None)
    if not template:
        return None
    if template.get("source") == adapters.SOURCE:
        central = center.pin(template["centralId"])
        if not central:
            return None
        return {"designId": design, "source": adapters.SOURCE, "templateId": central["templateId"],
                "revision": central["revision"], "releaseId": central["releaseId"], "checksum": central["checksum"],
                "name": central["name"], "prompt": central["payload"]["imagePrompt"],
                "captionGuide": central["payload"]["captionGuide"], "previewFile": central["previewFile"],
                "previewSha256": central["previewSha256"], "previewKind": central["previewKind"],
                **_scenes(central["payload"])}
    return {"designId": design, "source": "bundled", "templateId": design, "name": template.get("name", ""),
            "prompt": template.get("prompt", ""), "preview": template.get("preview", ""), **_scenes(template)}


def _scenes(source):
    return {**({"video": source["video"]} if source.get("video") else {}),
            **({"albumScenes": list(source["albumScenes"])} if source.get("albumScenes") else {}),
            **({"photoFormat": "album"} if is_album(source) else {})}


def is_album(source):
    """แบบชุด 4 ภาพ: ภาพตัวอย่างเป็น 4 ช่อง และโพสต์เป็น 4 ภาพเสมอ"""
    return bool(source) and source.get("photoFormat") == "album"


def usable_pin(pin, app):
    """pin จากรุ่นก่อนที่อ้างภาพแถมในโปรแกรม ใช้ต่อได้เมื่อไฟล์นั้นยังอยู่ (รุ่นนี้ไม่มีภาพแถมแล้ว)"""
    preview = str(pin.get("preview") or "")
    return pin.get("source") != "bundled" or not preview.startswith("assets/") or (app / preview).is_file()


def from_pin(task):
    """เทมเพลตของงานจาก pin — None เมื่องานนี้ไม่มี pin (งานเก่า)"""
    p = task.get("templatePin")
    if not isinstance(p, dict) or p.get("designId") != task.get("design"):
        return None
    t = {"id": p["designId"], "name": p.get("name", ""), "prompt": p.get("prompt", ""), "preview": p.get("preview", ""),
         **_scenes(p)}
    if p.get("source") == adapters.SOURCE:
        t.update(centralId=p["templateId"], revision=p["revision"], captionGuide=p.get("captionGuide", ""),
                 previewFile=p.get("previewFile"), previewSha256=p.get("previewSha256"))
    return t


def preview_file(center, path):
    """ไฟล์ภาพตัวอย่างใน cache สำหรับ GET /template-center/preview/<id>.jpg (id ต้องตรงรูปแบบเท่านั้น)"""
    m = PREVIEW_PATH.match(path)
    if not m:
        return None
    return center.preview_file(center.item(m.group(1)))
