"""แปลงรายการกลางเป็นรูปข้อมูลเดิมของแต่ละโปรแกรม แล้วรวมกับคลังที่มากับโปรแกรม

กติการวม (เหมือนกันทุกโปรแกรม):
- รายการกลางที่ผูก legacyIds กับรายการเดิมของโปรแกรม → แสดงแทนที่ตำแหน่งเดิม "โดยใช้ id เดิม"
  จึงไม่ต้องย้ายข้อมูล Flow/งานของลูกค้า (แถวที่เลือก id เดิมไว้ได้เนื้อหาใหม่หลังเผยแพร่)
- โปรแกรมที่ไม่แถมเทมเพลตแล้ว (base ว่าง): รายการกลางที่ผูก legacyIds ยังใช้ id เดิม
  ถ้า base มาจากคลัง URL ของลูกค้าเอง ใช้ id กลางเหมือนรุ่นก่อน เพราะแถวบันทึก id นั้นไว้แล้ว
- รายการกลางใหม่ต่อท้ายตามลำดับกลาง (sortOrder) ด้วย id กลาง
- รายการเดิมที่ไม่ถูกแทนคงอยู่ครบ · ไม่แตะรายการที่ลูกค้าสร้างเอง
"""

SOURCE = "template-center"


def merge(base, items, convert, base_id="id"):
    """base: รายการเดิมของโปรแกรม · items: รายการกลางที่ตรวจแล้ว · convert(item, local_id) → รูปของโปรแกรม"""
    base_ids = {str(b.get(base_id)) for b in base}
    replaced = {}
    for it in items:
        for legacy in it.get("legacyIds", []):
            if legacy in base_ids and legacy not in replaced:
                replaced[legacy] = it
    out = [convert(replaced[str(b.get(base_id))], str(b.get(base_id))) if str(b.get(base_id)) in replaced else b for b in base]
    used = {id(v) for v in replaced.values()}
    taken = set(base_ids)
    for it in items:
        if id(it) in used:
            continue
        kept = None if base else next((x for x in it.get("legacyIds", []) if x not in taken), None)
        if kept:
            taken.add(kept)
        out.append(convert(it, kept))
    return out


def _meta(item, local_id):
    return {"centralId": item["id"], "revision": item["revision"], "checksum": item["checksum"],
            "source": SOURCE, "legacyId": local_id, "category": item["category"],
            **({"video": item["payload"]["video"]} if item["payload"].get("video") else {}),
            "previewKind": (item.get("preview") or {}).get("kind")}


# ---------------------------------------------------------------- Thaimart (affiliate-link-post)

def thaimart_template(item, local_id, preview_url):
    p = item["payload"]
    return {"id": local_id or item["id"], "name": item["name"], "prompt": p["imagePrompt"],
            "captionGuide": p["captionGuide"], "preview": preview_url(item) or "",
            **({"albumScenes": list(p["albumScenes"])} if p.get("albumScenes") else {}),
            **({"photoFormat": p["photoFormat"]} if p.get("photoFormat") else {}), **_meta(item, local_id)}


# ---------------------------------------------------------------- Shopee Affiliate Auto

SHOPEE_STYLE_FIELDS = ("scene", "presenter", "motion", "hook", "videoPrompt", "scriptGuide", "captionGuide")


def shopee_style(item, local_id, preview_url):
    p = item["payload"]
    return {"id": local_id or item["id"], "name": item["name"], "preview": preview_url(item) or "",
            **{k: p[k] for k in SHOPEE_STYLE_FIELDS}, **_meta(item, local_id),
            **({"lengths": [p["video"]["seconds"]]} if p.get("video") else {})}


# ---------------------------------------------------------------- Shopee to Facebook Ads

HUB_PREFIX = "hub_"


def ads_template(item, local_id):
    """ใช้ id กลางแบบมีคำนำหน้า hub_ แยกจากเลข 0-4 ของสไตล์ในโค้ดและ id 12 หลักของแม่แบบผู้ใช้"""
    p = item["payload"]
    return {"id": local_id or HUB_PREFIX + item["id"], "name": item["name"], "description": p["description"],
            "palette": list(p["palette"]), "angle": p["angle"], "formats": list(p["formats"]),
            "directions": dict(p["directions"]), "captionPattern": p["captionPattern"],
            "preview": bool(item.get("preview")), "hub": True, **_meta(item, local_id)}


def ads_caption(item):
    """แคปชันกลางใช้ id ถาวร hub_<templateId> — ไม่ต่อท้ายรายการตัวเลขเดิม (index เดิมไม่เลื่อน)"""
    return {"id": HUB_PREFIX + item["id"], "title": item["name"], "text": item["payload"]["captionPattern"],
            "revision": item["revision"], "source": SOURCE}
