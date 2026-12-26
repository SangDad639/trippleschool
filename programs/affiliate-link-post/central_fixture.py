"""คลังกลางจำลองสำหรับเทสต์: เขียนผลซิงก์ที่ตรวจแล้วลงเครื่องแบบเดียวกับ client จริง (ไม่บรรจุในตัวติดตั้ง)

ต้นฉบับ 20 แบบอยู่ที่ tools/template-center/library/thaimart — ชุดเดียวกับที่ยกขึ้น Server
"""
import hashlib
import json
from pathlib import Path

import template_center
from template_catalog import account_key, validate

PROGRAM = "affiliate-link-post"
LIBRARY = Path(__file__).resolve().parents[2] / "tools" / "template-center" / "library" / "thaimart"


def library_items():
    """[(item แบบที่ Server ส่ง, ไบต์ภาพตัวอย่าง)] เรียงตามคลัง"""
    out = []
    for n, entry in enumerate(json.loads((LIBRARY / "library.json").read_text(encoding="utf-8")), 1):
        draft = json.loads((LIBRARY / f"{entry['key']}.draft.json").read_text(encoding="utf-8"))
        image = (LIBRARY / f"{entry['key']}.jpg").read_bytes()
        payload = draft["variants"][PROGRAM]
        out.append(({"id": f"tpl_{n:012x}", "revision": 1, "name": draft["name"], "category": draft["category"],
                     "sortOrder": draft["sortOrder"], "legacyIds": [entry["legacyId"]] if entry["legacyId"] else [],
                     "checksum": validate.checksum(payload), "payload": payload,
                     "preview": {"assetId": f"ast_{n:024x}", "sha256": hashlib.sha256(image).hexdigest(), "kind": draft["previewKind"]}}, image))
    return out


def plant_library(root, user_id=7, release=20):
    entries = library_items()
    center = template_center.make(root)
    key = account_key(user_id)
    center.store.set_account(key)
    assets = []
    for item, image in entries:
        preview = item["preview"]
        center.store.put_asset(key, preview["sha256"], image)
        assets.append({"assetId": preview["assetId"], "sha256": preview["sha256"], "mime": "image/jpeg", "bytes": len(image),
                       "width": 1080, "height": 1080, "path": f"/api/template-center/v1/catalog/{PROGRAM}/assets/{preview['assetId']}"})
    manifest = {"schemaVersion": 2, "program": PROGRAM, "mode": "on", "releaseId": release,
                "items": [item for item, _ in entries], "assets": assets}
    validate.manifest(manifest, PROGRAM)
    center.store.activate(key, manifest, f'"e{release}"', 1.0)
    return manifest["items"]
