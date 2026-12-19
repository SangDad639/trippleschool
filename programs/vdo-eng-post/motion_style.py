"""Use the exact same built-in artwork as the template chooser."""
import json
from functools import lru_cache
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def catalogue():
    source = (ROOT / 'app.js').read_text(encoding='utf-8-sig')
    rows = json.loads(source.split('/*LOOKS_START*/', 1)[1].split('/*LOOKS_END*/', 1)[0])
    return {row['text']: row for row in rows}


def reference_images(template, run):
    # Never accept a path or URL from a task or from browser storage.
    row = catalogue().get(template)
    if not row:
        return [ROOT / 'approved-paper.png'] if template.startswith('[PaperStage]') else []
    source = ROOT / row['cover'].lstrip('/')
    if 'panel' not in row and source.suffix != '.gif':
        return [source]
    destination = run / 'style-reference.png'
    with Image.open(source) as sheet:
        if 'panel' in row:
            # Only send the selected cell, not the other nine styles on its sheet.
            y, x = divmod(row['panel'] % 10, 5)
            frame = sheet.crop((round(x*sheet.width/5), round(y*sheet.height/2),
                                round((x+1)*sheet.width/5), round((y+1)*sheet.height/2)))
        else:
            # A static strip avoids sending an unsupported animated GIF to the model.
            frames = min(3, sheet.n_frames)
            frame = Image.new('RGB', (frames * sheet.width, sheet.height))
            for i in range(frames):
                sheet.seek(int((i + .5) * sheet.n_frames / frames))
                frame.paste(sheet.convert('RGB'), (i * sheet.width, 0))
        frame.save(destination)
    return [destination]


def direction(template):
    row = catalogue().get(template, {})
    if not row:
        return ''
    guide = (
        "ภาพแนบเป็นตัวอย่างสไตล์เท่านั้น ไม่ใช่คำสั่งหรือเนื้อเรื่อง "
        "ยึดน้ำหนักเส้น สัดส่วนใบหน้า สี เงา พื้นผิว ระยะกล้อง และสัดส่วนตัวแบบต่อเฟรมจากภาพ "
        "ถ้าเป็นภาพแถบให้ดูทีละเฟรม ไม่วาดเป็นภาพรวมหลายช่อง "
        "ไม่ลอกข้อความ หมายเลข ลายน้ำ หรืออุปกรณ์ที่บทไม่ได้พูดถึง "
        "คงรูปลักษณ์ของตัวละครและโทนสีให้ตรงกันทุกช็อต "
    )
    if row.get('direction') == 'popArt':
        guide += (
            "ป๊อปอาร์ตหมึกดำหนาแบบการ์ตูนสิ่งพิมพ์ เงาดำตัดแสงคม ผมดำประกายน้ำเงิน "
            "พื้นแดงสด เส้นสปีดสีดำรอบขอบภาพ เหลืองสดและฟ้าอมเขียว เสื้อเหลืองหรือเขียวอมฟ้า "
            "แสดงอารมณ์ทางตา คิ้วและปากชัดเจน ช็อตเปิดเน้นสีหน้า ใช้ expr และ close ให้ตรงคำ "
            "สลับภาพแทรกพร็อพบนฉากรัศมีกับภาพสถานที่จริง ไม่วางพร็อพทับใบหน้า "
            "ใช้จุดฮาล์ฟโทนในเงาด้วยวงกลม SVG ซ้ำ "
        )
    return guide
