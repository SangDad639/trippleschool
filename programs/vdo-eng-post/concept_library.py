"""Voice selection and reusable breakdowns for the concept editor."""
import json
from pathlib import Path


from triple_bot_app.config import _frozen_data_root
from triple_bot_app.drama.voice import catalog_public
from triple_bot_app.drama.pageclone.kie_json import reply_says_unseen
from triple_bot_app.motion_toon.voice import VOICES

SAMPLES = Path(__file__).resolve().parent / "samples"
CATALOG = catalog_public() + [
    dict(id="hpp4J3VqNfWAUOO0d1Us", name="Bella", note="หญิง เสียงสดใส อบอุ่น"),
    dict(id="SOYHLrjzK2X1ezoPC6cr", name="Harry", note="ชาย เสียงหนักแน่น มีพลัง"),
]
VOICE_CHOICES = [row for row in CATALOG if (SAMPLES / (row["id"]+".mp3")).is_file()]
VOICE_IDS = {row["id"] for row in VOICE_CHOICES}
def preview_path(selected):
    return SAMPLES / (voice_id(selected) + ".mp3")


def voice_id(value: str) -> str:
    selected = VOICES.get(value, value)
    if selected not in VOICE_IDS:
        raise ValueError("เลือกเสียงพากย์จากรายการ")
    return selected


def read_breakdown(path):
    try:
        if path.stat().st_size <= 2_000_000:
            value = json.loads(path.read_text(encoding="utf-8-sig"))
            return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        pass
    return {}


def previous_breakdowns():
    from triple_bot_app.config import user_data_base
    roots = dict.fromkeys((user_data_base(), _frozen_data_root()))
    paths = [path for root in roots for path in (root / "pageclone").glob("*/analysis/*.json")]
    results = []
    for path in sorted(paths, key=lambda p: (p.parent.parent.name, p.name))[-100:]:
        clip = read_breakdown(path)
        if not clip or reply_says_unseen(clip):
            continue
        fields = {"visual_style": "ภาพ", "color": "สี", "edit_pace": "จังหวะตัดต่อ",
                  "subtitle_style": "ซับไตเติล", "transitions": "การเปลี่ยนฉาก"}
        style = clip.get("style")
        motion = "\n".join(f"{label} · {style[key]}" for key, label in fields.items()
                           if isinstance(style, dict) and isinstance(style.get(key), str) and style[key].strip())
        story = clip.get("story_summary")
        theme = ("ใช้เป็นไอเดียหัวข้อและแนวเรื่องสำหรับแต่งเรื่องใหม่: " + story.strip()
                 if isinstance(story, str) and story.strip() else "")
        if motion or theme:
            name = read_breakdown(path.parent.parent / "page.json").get("name") or "คลิปที่เคยแกะ"
            results.append({"name": f"{str(name)[:65]} · {path.stem[-10:]}", "template": motion[:3000],
                            "theme": theme[:1000]})
    return results
