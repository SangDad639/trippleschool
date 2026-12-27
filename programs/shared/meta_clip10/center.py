"""เทมเพลตจาก Template Center สำหรับ "วิดีโอ 10 วิ" — ตัดสินแบบเดียวกันทั้งสามโปรแกรม

id และ revision เป็นของคลังกลาง (ไม่ใช่ id ในเครื่องของโปรแกรม) จึงตรงกันทุกโปรแกรม
รองรับเมื่อ: Thaimart มี videoGuide · Shopee Auto ทุกแนวกลาง (มีฟิลด์วิดีโออยู่แล้ว) · Ads เปิดรูปแบบ video
"""
from __future__ import annotations

import os

from .host import Host
from .store import ClipError

_RULES = {
    "affiliate-link-post": (
        lambda p: bool(p.get("videoGuide")),
        lambda p: {"image": p.get("imagePrompt"), "motion": p.get("videoGuide"), "script": p.get("captionGuide")},
    ),
    "shopee-affiliate-auto": (
        lambda p: bool(p.get("videoPrompt")),
        lambda p: {"image": f"{p.get('scene', '')} {p.get('presenter', '')}".strip(), "motion": p.get("motion"),
                   "script": p.get("scriptGuide"), "hook": p.get("hook"), "video": p.get("videoPrompt")},
    ),
    "shopee-to-facebook-ads-affiliate": (
        lambda p: "video" in (p.get("formats") or []),
        lambda p: {"image": p.get("description"), "motion": (p.get("directions") or {}).get("video"),
                   "script": p.get("captionPattern")},
    ),
}


def _off() -> bool:
    """สวิตช์เดียวกับที่โปรแกรมใช้ปิดคลังกลาง"""
    return os.environ.get("TRIPLE_TEMPLATE_CENTER", "").lower() == "off"


class CenterHost(Host):
    """โปรแกรมให้ ``center()`` (TemplateCatalog) และ ``selected_ids(row_id)``"""

    def center(self):
        raise NotImplementedError

    def selected_ids(self, row_id: str) -> set:
        """id ของเทมเพลตที่แถวนี้เลือกไว้ (id กลาง หรือ id เดิมที่เทมเพลตกลางมาแทน)"""
        return set()

    def templates(self, row_id: str) -> list[dict]:
        supports, _guide = _RULES[self.program]
        if _off():
            return []
        center = self.center()
        selected = self.selected_ids(row_id)
        return [{"id": item["id"], "name": item["name"], "revision": item["revision"],
                 "category": item.get("category", ""), "preview": center.preview_file(item) is not None,
                 "selected": bool(selected & {item["id"], *item.get("legacyIds", [])})}
                for item in center.items() if supports(item["payload"])]

    def pin(self, template_id: str) -> dict:
        supports, guide = _RULES[self.program]
        pinned = None if _off() else self.center().pin(template_id)
        if not pinned or not supports(pinned["payload"]):
            raise ClipError("เทมเพลตนี้ไม่มีในคลังแล้ว หรือไม่รองรับวิดีโอ 10 วิ")
        return {"templateId": pinned["templateId"], "revision": pinned["revision"], "releaseId": pinned["releaseId"],
                "checksum": pinned["checksum"], "name": pinned["name"], "previewFile": pinned.get("previewFile"),
                "guide": {k: str(v or "") for k, v in guide(pinned["payload"]).items()}}

    def cover(self, template_id: str):
        center = self.center()
        return center.preview_file(center.item(template_id))
