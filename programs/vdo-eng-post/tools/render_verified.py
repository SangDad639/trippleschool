"""Build illustrated and text-mode covers from the production renderer without network or voice charges."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import providers  # resolves Triple Viral
import chat_clip
from cut_renderer import rt
from visual_story import visual_mode
from motion_style import catalogue

SCRIPTS = {
    76: ["คืนนี้","เจ้า**จิ้งจอก**","ออกตามหา","แสง**ดวงเล็ก**","ในป่า","**แสนกว้าง**"],
    77: ["อีกแค่ **นาที**","จะเลิกงาน","เสียงแจ้งเตือน","ดังขึ้น","**ขอแก้**","อีกนิดนะ"],
    78: ["ถ้าคุณ","มี **เวทมนตร์**","เพียงครั้งเดียว","คุณจะเสก","อะไร","**ให้ตัวเอง?**"],
    79: ["คิด **ไม่ออก?**","วางปากกา","พักก่อน","เดินเล่น","แล้วจู่ ๆ","**นึกออก!**"],
    80: ["กล่องนี้","มีอะไรอยู่?","ลอง **เขย่า**","เงียบกริบ","ลองเปิดดู","**ว่างเปล่า!**"],
    81: ["ใคร **ตามมา?**","เขารีบหนี","ข้ามหลังคา","ก่อนรู้ว่า","นั่นคือ","**เงาตัวเอง**"],
    82: ["กระต่ายน้อย","ข้ามภูเขา","ตามหา **ดาว**","แต่พอก้มมอง","ดาวอยู่ใน","**สายน้ำ**"],
    83: ["ในหัวคุณ","มี **สองเสียง**","ตื่นได้แล้ว","กับอีกเสียง","ที่บอกว่า","**ขอนอนต่อ**"],
    84: ["ทุกเช้า","เราผ่าน","สี่แยกเดิม","แต่วันนี้","ลองมอง","**อีกมุม**"],
    85: ["ขับไป","ตามทาง","ที่ **แสงไฟ**","พาเรา","ย้อนกลับไป","**วันวาน**"],
    86: ["บางคืน","เสียง **ฝน**","ทำให้เรา","นึกถึง","คนที่","**เคยรู้จัก**"],
    87: ["เช้านี้","ใน **ป่าสน**","แสงแรก","ค่อย ๆ ลอด","ผ่านม่านหมอก","**มาหาเรา**"],
    88: ["ฝูงปลา","เปลี่ยนทิศ","พร้อมกัน","แบบนี้","ใครเป็น","**คนนำ?**"],
    89: ["จดหมาย","ฉบับนี้","เดินทาง","มาพร้อม","**กลีบดอกไม้**","ในฤดูใหม่"],
    90: ["นับถอยหลัง","**สาม**","**สอง**","**หนึ่ง**","แล้วเริ่ม","**ใหม่อีกครั้ง**"],
    91: ["ถ้าคุณ","ข้าม **เวลา**","ได้หนึ่งครั้ง","คุณอยาก","กลับไป","**วันไหน?**"],
    92: ["ลมพัด","รวงข้าว","ไหวเบา ๆ","ใต้แสงจันทร์","ที่เรา","**คุ้นเคย**"],
    93: ["แค่ **เพลงเดียว**","ก็พาเรา","ย้อนกลับไป","วันที่","เปิดฟัง","**ครั้งแรก**"],
    94: ["แสงเล็ก ๆ","ใน **ทุ่งหญ้า**","กำลัง","กะพริบ","บอกอะไร","**กับใคร?**"],
    95: ["เรือลำน้อย","ออกจากฝั่ง","ในวันที่","ลมแรง","เพื่อไปถึง","**ฝั่งฝัน**"],
    15: ["อีก **5 นาที**", "ขออีก **นิด**", "รู้ตัวอีกที", "**สายแล้ว!**", "นาฬิกาปลุก", "**ช่วยด้วย!**"],
    16: ["**ถึงไหน** แล้ว?", "ใกล้แล้ว", "ใกล้ **ถึง?**", "ใกล้ **ตื่น**", "เอาจริงดิ", "**ล้อเล่น!**"],
    21: ["**1** เรื่อง", "ที่คุณ **ทำได้**", "ใน **วันนี้**", "วางมือถือ", "แล้วออกไป", "**เดินเล่น**"],
    22: ["บันทึก **วันนี้**", "ฝนตกตอนเช้า", "กาแฟ **แก้วแรก**", "หนังสือเล่มเก่า", "วันช้า ๆ", "**ที่ชอบ**"],
}


def text_plan(mode, lines):
    return rt.Plan.model_validate(dict(
        title=mode, cta="แล้วคุณล่ะ",
        cast=[dict(id="me", name="ผู้เล่า", look="voice only narrator", gender="m", age=30)],
        sets=[dict(id="bg", look="graphic text only")],
        beats=[dict(set="bg", phrases=[dict(sub=line, say=line.replace("**", ""))]) for line in lines]))


async def render(number, lines):
    template, preset = next((text, row) for text, row in catalogue().items()
                            if row["cover"] == f"/previews/{number}.gif")
    mode = visual_mode(template)
    assert mode in chat_clip.TEXT_MODES
    dest = ROOT / "build" / "verified-covers"
    config = dict(theme="วันธรรมดา", template=template, cutStyle="brisk", voice="m")
    task = dict(id=mode, title=mode, story=" ".join(lines), seconds=15)
    run = chat_clip.run_folder(dest, config, task)
    plan = text_plan(mode, lines)
    (run / "voice").mkdir(parents=True, exist_ok=True)
    (run / "plan.json").write_text(json.dumps({"plan":plan.model_dump()},ensure_ascii=False), encoding="utf8")
    def ffmpeg(*args):
        subprocess.run([rt.FFMPEG,"-v","error","-xerror","-y",*args],check=True)
    # Silent timing track, one beat per second. Only the rendered video stream is exported.
    ffmpeg("-f","lavfi","-i","anullsrc=r=24000:cl=mono","-t","0.78",str(dest/"silence.mp3"))
    silence = (dest / "silence.mp3").read_bytes()
    for stem, _ in chat_clip.voice.lines(plan):
        (run / "voice" / f"{stem}.mp3").write_bytes(silence)
    with (patch.object(chat_clip.VoiceClient, "create_task", side_effect=AssertionError("offline")),
          patch.object(chat_clip.chat_agent, "ask", side_effect=AssertionError("offline"))):
        clip = await chat_clip.make_clip("",config,task,dest,lambda:None,None)
    ffmpeg("-i",clip,"-f","null","-")
    out = dest / f"{preset['sampleGif']}.gif"
    ffmpeg("-i",clip,"-t","5.9","-an","-vf",
           "fps=10,scale=216:384:flags=lanczos,split[a][b];[a]palettegen=max_colors=160[p];[b][p]paletteuse=dither=none",
           "-loop","0",str(out))
    print(mode, out, flush=True)


async def main():
    numbers = [int(n) for n in sys.argv[1:]] or list(SCRIPTS)
    for number in numbers:
        await render(number, SCRIPTS.get(number, []))


if __name__ == "__main__":
    asyncio.run(main())
