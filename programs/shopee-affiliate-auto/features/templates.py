"""หน้าคลังเทมเพลต: แนวจาก Server (template_center.py) และเทมเพลตของลูกค้าเอง (personal_templates.py)

ปุ่ม "ดึงแนวใหม่" ใช้ action syncCatalog เดิม (start.py → provider.sync_catalog) ซึ่งตรวจสิทธิ์ผ่าน capabilities
Nothing here asks an AI or reaches a service. A form that cannot be saved answers {"ok": False, "fields": {key: reason}}
so the page can put each reason next to its field; every other refusal is a ValueError as in the other features.
"""
import json
import re
from urllib.parse import quote

import creative_plan
import personal_templates
import template_center

EXPORT_NAME = "shopee-templates"
_ID = re.compile(r"[a-f0-9]{32}")


def _store(server):
    return personal_templates.store(server.engine.root)


def _found(server, ident):
    """The catalog's style with this id: own, bundled or from the server."""
    catalog = server.engine.provider.catalog()
    found = next((t for t in catalog["templates"] if t["id"] == ident), None)
    if not found:
        raise ValueError("ไม่พบเทมเพลตนี้ อาจถูกลบหรือถอนออกจากคลังแล้ว")
    return found


# ----- actions ------------------------------------------------------------------------------------

def save(server, payload):
    """Create (no ``id``) or save a new version of an own template."""
    store, ident = _store(server), payload.get("id")
    if ident:
        item, problems = store.update(ident, payload.get("version"), payload.get("fields"))
    else:
        item, problems = store.create(payload.get("fields"))
    if problems:
        return {"ok": False, "fields": problems, "error": "ยังบันทึกไม่ได้ แก้ช่องที่มีข้อความสีแดงก่อน"}
    return {"ok": True, "template": item}


def copy(server, payload):
    """An own copy of any template in the catalog. The original is never changed."""
    ident = payload.get("id")
    if creative_plan.is_own(ident):
        return {"ok": True, "template": _store(server).copy(_store(server).get(ident)["fields"])}
    found = _found(server, ident)
    fields = {k: found[k] for k in ("name", *creative_plan.STYLE_HINTS) if isinstance(found.get(k), str)}
    return {"ok": True, "template": _store(server).copy(fields)}


def users(state, ident):
    """The Flow sets that chose this template: [{id, name}]."""
    return [dict(id=r["id"], name=r["name"] or f"ชุดที่ {n}") for n, r in enumerate(state["rows"], 1)
            if ident in (r.get("designs") or [])]


def delete(server, payload):
    """``sets``: the ids of the Flow sets the person was warned about. One they were not told of stops the delete."""
    ident, told = payload.get("id"), payload.get("sets")
    with server.engine.lock:        # no Flow set can start using it between the look and the delete
        using = users(server.engine.get("state"), ident)
        unseen = [u["name"] for u in using if not isinstance(told, list) or u["id"] not in told]
        if unseen:
            raise ValueError("ยังไม่ได้ลบ เทมเพลตนี้ใช้อยู่ในชุด: " + ", ".join(unseen)[:300])
        _store(server).delete(ident)
    return {"ok": True}


def _product(server, choice):
    """The product of the preview, by an id this server knows; the page never sends product facts."""
    state = server.engine.snapshot()
    if choice == "selected":
        from features import products
        found = products.selected(server, state)
    elif isinstance(choice, str) and _ID.fullmatch(choice):
        found = next((t.get("product") for t in state["tasks"] if t["id"] == choice), None)
    else:
        return personal_templates.SAMPLE
    if not (found or {}).get("name"):
        raise ValueError("ไม่พบสินค้านี้แล้ว เลือกสินค้าอื่น")
    return found


def preview(server, payload):
    """What the AI would be told, for a saved template (``id``) or the form as it is now (``fields``)."""
    product = _product(server, payload.get("product"))
    if "fields" not in payload:
        ident = payload.get("id")
        fields = _store(server).get(ident)["fields"] if creative_plan.is_own(ident) else None
        return {"ok": True, **personal_templates.preview(_found(server, ident), product, fields)}
    fields, problems = personal_templates.clean(payload["fields"])
    if problems:
        return {"ok": False, "fields": problems}
    draft = personal_templates.style(dict(id=creative_plan.OWN_PREFIX + "0" * 12, version=1, fields=fields))
    return {"ok": True, **personal_templates.preview(draft, product, fields)}


ACTIONS = dict(templateSave=save, templateCopy=copy, templateDelete=delete, templatePreview=preview)


# ----- reading back and files -----------------------------------------------------------------------

def picture(handler, query):
    center = getattr(handler.server.engine.provider, "center", None)
    file = template_center.preview_file(center, (query.get("id") or [""])[0]) if center else None
    if not file:
        return handler.reply({"error": "ไม่พบภาพตัวอย่าง"}, 404)
    raw = file.read_bytes()
    handler.send_response(200)
    handler.send_header("Content-Type", "image/jpeg")
    handler.send_header("Content-Length", str(len(raw)))
    handler.send_header("Cache-Control", "private, max-age=300")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(raw)


def video_example(handler, query):
    center = getattr(handler.server.engine.provider, "center", None)
    try:
        raw = center.video_example((query.get("id") or [""])[0]) if center else None
    except Exception:
        raw = None
    if not raw:
        return handler.reply({"error": "ไม่พบวิดีโอตัวอย่าง"}, 404)
    handler.send_response(200)
    handler.send_header("Content-Type", "video/mp4")
    handler.send_header("Content-Length", str(len(raw)))
    handler.end_headers()
    handler.wfile.write(raw)


def listing(handler, query):
    """The form's fields with their limits, and every own template with its earlier versions."""
    store = _store(handler.server)
    form = dict(form=personal_templates.FIELDS, blank=personal_templates.blank(), voices=personal_templates.VOICE_NAMES,
                lengths=creative_plan.LENGTHS, importBytes=personal_templates.MAX_IMPORT_BYTES)
    try:
        return handler.reply(dict(form, templates=store.templates(), damaged=store.damaged(), restored=store.restored))
    except personal_templates.Unreadable as error:
        return handler.reply(dict(form, templates=[], damaged=0, restored=False, error=str(error)))


def export(handler, query):
    """One own template (``id``) or all of them, as a file for another computer."""
    ident = (query.get("id") or [""])[0]
    try:
        data = _store(handler.server).export(ident or None)
    except ValueError as error:
        return handler.reply({"error": str(error)}, 404)
    raw = json.dumps(data, ensure_ascii=False, indent=1).encode()
    name = quote(f"{EXPORT_NAME}-{data['templates'][0]['name'] if ident else 'ทั้งหมด'}.json", safe="")
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Disposition", f"attachment; filename=\"{EXPORT_NAME}.json\"; filename*=UTF-8''{name}")
    handler.send_header("Content-Length", str(len(raw)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(raw)


def import_file(handler):
    """The raw file as the body. Checked in full before anything is saved; it only ever adds new templates."""
    size = handler.headers.get("Content-Length") or ""
    if not re.fullmatch(r"[0-9]{1,12}", size) or not int(size):
        raise ValueError("ไฟล์ว่าง เลือกไฟล์ .json ที่ส่งออกจากหน้าคลังเทมเพลต")
    if int(size) > personal_templates.MAX_IMPORT_BYTES:
        handler.close_connection = True
        raise ValueError(f"ไฟล์ใหญ่เกิน {personal_templates.MAX_IMPORT_BYTES // 1024} KB")
    made = _store(handler.server).import_file(handler.rfile.read(int(size)))
    handler.reply({"ok": True, "names": [t["fields"]["name"] for t in made]})


GETS = {"/api/template-video": video_example, template_center.PREVIEW_ROUTE: picture, "/api/my-templates": listing, "/api/my-templates/export": export}
STREAMS = {"/api/my-templates/import": import_file}


def public(server, state):
    """``myTemplates.revision`` changes with every save, so an open page knows when to read its lists again."""
    center = getattr(server.engine.provider, "center", None)
    own = personal_templates.info(server.engine.root)
    return {"myTemplates": own, **({"templateCenter": template_center.described(center)} if center else {})}
