"""โพสต์ชุด 4 ภาพ: ฉาก แผน และหลักฐานของแต่ละภาพ

ภาพที่ 1 คือภาพเดี่ยวเดิมทุกอย่าง (data/tasks/<id>/image.png) ภาพที่ 2-4 อยู่ใน shot-2 .. shot-4
แต่ละโฟลเดอร์มีแผน คำขอ และใบรับรองของตัวเอง จึงใช้ render_plan / meta_media เดิมได้โดยไม่แก้
"""
import json
from io import BytesIO
from pathlib import Path

from PIL import Image

from render_plan import (RECEIPT_FILE, cached_render, compile_photo_plan, compile_render_plan, has_publication,
                         require_render_receipt, same_image, save_render_result, write_plan)

SHOT_COUNT = 4
MAX_REJECTED = 2
PLAN_FILE = "render-plan.json"
REQUEST_FILE = "image.request.json"
CHAT_FILE = "meta-page-debug.json"      # แชตที่ meta_media.recover ใช้รับภาพเดิม
TEMPLATE_IMAGE = "template-reference.jpg"
COVER_CELL = (0.49, 0.36)               # ช่องซ้ายบน เว้นเส้นแบ่งและแถบหัวข้อ
DEFAULT_SCENES = (
    "Macro detail of a visible feature or texture of the product.",
    "Realistic use of the product in context, from a different angle than a front view.",
    "Wide lifestyle shot showing the same product within the whole setting.",
)


class DuplicateShot(RuntimeError):
    pass


def is_album(task):
    return task.get("format") == "album"


def shot_folder(folder, shot):
    return Path(folder) if shot == 1 else Path(folder) / f"shot-{shot}"


def media_url(task_id, shot):
    return f"/media/{task_id}/" + ("" if shot == 1 else f"shot-{shot}/") + "image.png"


def scenes(template):
    """ฉากภาพ 2-4 ของเทมเพลต · ไม่มีหรือไม่ครบ 3 ข้อ (pin เก่า/คลัง URL เอง) = ฉากมาตรฐาน"""
    own = template.get("albumScenes")
    if isinstance(own, list) and len(own) == SHOT_COUNT - 1 and all(isinstance(s, str) and s.strip() for s in own):
        return tuple(own)
    return DEFAULT_SCENES


def cover_reference(preview):
    """ภาพตัวอย่างของแบบชุดเป็น 4 ช่องและมีหัวข้อพาดตรงกลาง: ส่งให้ AI เฉพาะช่องแรก ส่วนที่อยู่เหนือหัวข้อ
    ไม่เช่นนั้น AI จะวาดภาพแบ่งช่องหรือลอกตัวอักษรตาม"""
    with Image.open(BytesIO(preview)) as image:
        width, height = image.size
        cell = image.convert("RGB").crop((0, 0, int(width * COVER_CELL[0]), int(height * COVER_CELL[1])))
    output = BytesIO()
    cell.save(output, "JPEG", quality=94)
    return output.getvalue()


def started(folder):
    """เคยส่งคำขอหรือได้ภาพแล้วอย่างน้อยหนึ่งภาพ: ภาพตัวอย่างเทมเพลตต้องคงไฟล์เดิม"""
    return any((shot_folder(folder, n) / name).exists()
               for n in range(1, SHOT_COUNT + 1) for name in (REQUEST_FILE, RECEIPT_FILE))


def compile_plans(task, template, folder, template_image):
    reference = Path(folder) / "reference.jpg"
    plans = {1: compile_render_plan(task, template, reference, template_image)}
    for shot, scene in enumerate(scenes(template), 2):
        plans[shot] = compile_photo_plan(task, template, reference, template_image, shot, SHOT_COUNT, scene)
    for shot, plan in plans.items():
        write_plan(shot_folder(folder, shot) / PLAN_FILE, plan)
    return plans


def missing(folder, plans):
    return [shot for shot, plan in plans.items() if cached_render(shot_folder(folder, shot), plan) is None]


def require_new_request(home):
    if (home / RECEIPT_FILE).exists():
        raise RuntimeError("ต้องตรวจสอบหลักฐานสร้างภาพเดิมก่อนผลิตภาพใหม่")
    if rejected(home) > MAX_REJECTED:
        raise RuntimeError("ได้ภาพซ้ำกันหลายครั้ง จึงหยุดสร้างเพิ่ม กดหยุดงานนี้แล้วเริ่มงานใหม่")


def rejected(home):
    return len(list(home.glob("image.request.rejected-*.json")))


def retire_request(home):
    """เก็บคำขอที่ได้ภาพซ้ำไว้เป็นหลักฐาน รอบถัดไปจึงขอภาพใหม่แทนการรับภาพเดิมซ้ำ"""
    number = rejected(home) + 1
    kept, request, chat = home / f"image.request.rejected-{number}.json", home / REQUEST_FILE, home / CHAT_FILE
    if request.exists():
        request.rename(kept)
    else:  # ภาพมาจากแชตที่ค้างอยู่ ไม่มีไฟล์คำขอ: ต้องนับด้วย ไม่เช่นนั้นจะวนรับภาพเดิมไม่จบ
        kept.write_text("{}", encoding="utf-8")
    if chat.exists():
        chat.replace(home / f"meta-page-debug.rejected-{number}.json")


def save_shot(folder, shot, plan, data, url=None):
    if has_publication(folder):
        raise ValueError("งานนี้มีข้อมูลส่งโพสต์หรือคอมเมนต์แล้ว ต้องคงภาพเดิมไว้เพื่อตรวจสอบผล")
    for other in range(1, SHOT_COUNT + 1):
        home = shot_folder(folder, other)
        if other != shot and (home / RECEIPT_FILE).exists() and same_image(data, (home / "image.png").read_bytes()):
            raise DuplicateShot(f"ภาพที่ {shot} ซ้ำกับภาพที่ {other} กำลังสร้างใหม่")
    return save_render_result(shot_folder(folder, shot), plan, data, url)


def verified(folder, task):
    """คืน (ไฟล์ 4 ภาพตามลำดับ, hash ตามลำดับ) — ขาดหรือไม่ตรงแม้ภาพเดียวให้ ValueError"""
    folder = Path(folder)
    files, hashes = [], []
    for shot in range(1, SHOT_COUNT + 1):
        home = shot_folder(folder, shot)
        try:
            plan = json.loads((home / PLAN_FILE).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"ยังไม่มีแผนของภาพที่ {shot}") from error
        # แผนเก็บ path เต็ม ลูกค้าอาจย้ายโฟลเดอร์ data มาแล้ว จึงชี้กลับมาที่โฟลเดอร์งานปัจจุบัน
        here = {**plan, "referencePath": str(folder / "reference.jpg"),
                "templateImagePath": str(folder / TEMPLATE_IMAGE) if plan.get("templateImageHash") else None}
        record = require_render_receipt(home, here)
        if record.get("taskId") != task["id"] or record.get("templateId") != task["design"]:
            raise ValueError(f"ภาพที่ {shot} ไม่ใช่ของงานนี้")
        files.append(home / "image.png")
        hashes.append(record["outputHash"])
    return files, hashes
