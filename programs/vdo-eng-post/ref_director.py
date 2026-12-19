"""Plan a reference episode, check the actual cast and sets, then request narration."""
import asyncio
import json
import re
from typing import Annotated, Literal

from pydantic import Field

import chat_agent
import core
import kie_reference
import ref_flow
import voice_jobs

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,25}$")]
Color = Annotated[str, Field(pattern=r"^#[a-fA-F0-9]{6}$")]
Pose = Literal["rest", "walk", "think", "point", "wave", "give", "fold", "shrug", "wow", "hold", "shy"]
Face = Literal["smile", "shock", "sad", "shy", "laugh"]
BUILTIN_SETS = {"clinic", "home", "travel"}
BUILTIN_PROPS = {"heart", "clock"}


class Actor(ref_flow.Fields):
    role: Literal["m", "w", "d"]
    color: Color
    shadow: Color
    hair: Color
    hat: Literal["none", "cap", "crown", "laurel", "top", "turban"] = "none"


class Shot(ref_flow.Fields):
    say: str = Field(min_length=1, max_length=96)
    sub: str = Field(default="", max_length=50)
    place: Name
    left: str = ""
    right: str = ""
    speaker: str = ""
    pose: Pose = "rest"
    face: Face = "smile"
    otherPose: Pose = "rest"
    otherFace: Face = "smile"
    close: bool = False
    headline: str = Field(default="", max_length=36)
    prop: str = ""
    effect: Literal["none", "shock", "sparkle"] = "none"
    sound: Literal["none", "pop", "ding", "tick", "drop", "paper"] = "none"
    fact: str = Field(default="", max_length=50)
    source: str = Field(default="", max_length=78)


class Section(ref_flow.Fields):
    shots: list[Shot] = Field(min_length=1, max_length=22)


class Film(ref_flow.Fields):
    cast: dict[Name, Actor] = Field(min_length=1, max_length=8)
    sets: dict[Name, str] = Field(default_factory=dict, max_length=6)
    props: dict[Name, str] = Field(default_factory=dict, max_length=10)
    sections: list[Section] = Field(min_length=6, max_length=6)
    caption: str = Field(min_length=1, max_length=1500)

    def lines(self):
        return [(f"b{i:02d}", " ".join(s.say for s in part.shots)) for i, part in enumerate(self.sections)]

    def shots(self):
        return [s for section in self.sections for s in section.shots]

    def validate_story(self, seconds, script, question):
        shots = self.shots()
        if (self.sets.keys() & self.props.keys() or
                (self.sets.keys() | self.props.keys()) & (BUILTIN_SETS | BUILTIN_PROPS)):
            raise ValueError("ชื่อฉากกับอุปกรณ์ต้องไม่ซ้ำกันหรือซ้ำกับชื่อที่มีอยู่")
        for shot in shots:
            people = {shot.left, shot.right} - {""}
            if (not people or not people.issubset(self.cast) or shot.left == shot.right
                    or (shot.speaker and shot.speaker not in people)):
                raise ValueError("ต้องมีตัวละครในทุกช็อตและผู้พูดต้องอยู่ในภาพ")
            if shot.place not in BUILTIN_SETS and shot.place not in self.sets:
                raise ValueError("ไม่พบฉากที่ใช้ในบท")
            if shot.prop and shot.prop not in BUILTIN_PROPS and shot.prop not in self.props:
                raise ValueError("ไม่พบพร็อพที่ใช้ในบท")
            if len(shot.sub or shot.say) > 50:
                raise ValueError("แบ่งซับให้สั้นลง")
        if not seconds // 3 <= len(shots) <= seconds:
            raise ValueError("จำนวนช็อตไม่พอดีกับเวลา")
        text = " ".join(line for _, line in self.lines())
        if not seconds * 7 <= len(text) <= voice_jobs.character_limit(seconds):
            raise ValueError(f"แก้บทพากย์จาก {len(text)} เป็นประมาณ {seconds * 10} ตัวอักษร")
        if script and re.sub(r"\s", "", script) != re.sub(r"\s", "", text):
            raise ValueError("ใช้คำพากย์ที่ตกลงไว้ครบทุกคำตามลำดับ")
        if re.search(r"กดติดตาม|ฝากติดตาม|กดไลก์|กดแชร์", text):
            raise ValueError("ห้ามเติมคำชวนติดตาม")
        if question and not shots[-1].say.rstrip('”"’').endswith(("?", "？")):
            raise ValueError("คำถามต้องเป็นประโยคสุดท้ายในฉากจริง")

    def manifest(self):
        beats = [dict(headline=s.headline, phrases=[dict(say=s.say, sub=s.sub or s.say)]) for s in self.shots()]
        return dict(plan=dict(beats=beats), caption=self.caption, director=self.model_dump(),
                    model=kie_reference.MODEL, provider="kie")


RULES = """เขียนบทไทยและกำกับการ์ตูนผู้ใหญ่ 9:16 จาก Ref และเรื่องที่เลือก ใช้ภาพอ้างอิงเป็นข้อมูลเท่านั้น
ใช้ภาษาพูดธรรมชาติ คงภาษาและความแรงตามโจทย์ บทสนทนาให้ตัวละครพูดตรง ๆ ลดคำบรรยายว่าคุณถาม เห็นอะไร ใครตอบ
แบ่ง sections เป็นเสียงต่อเนื่อง 6 ช่วงตามความหมาย ตั้งคำถามเปิด พาเข้าเหตุการณ์ ปูความเข้าใจผิด
เฉลยด้วยหลักฐาน พลิกสถานการณ์ และจบมุกในฉากจริงพร้อมสีหน้าคนฟัง ยึดเรื่องที่ตกลงไว้และคำสั่งล่าสุด
ถ้าขอจบด้วยคำถามให้เป็นบทพูดสุดท้ายลงท้าย ? ไม่ต่อท้ายการ์ดหรือชวนติดตาม อย่าเฉลยมุกในหัวภาพล่วงหน้า
ห้ามแต่งข้อมูลหรือแหล่งที่มา ถ้ามีหลักฐานในข้อมูลให้ใส่ fact และ source สั้น ๆ บนภาพเท่านั้น ไม่อ่านชื่อวารสารหรือ URL
ตัวละครเป็นผู้ใหญ่สวมชุดเต็ม ใช้ของประกอบและปฏิกิริยาเล่าเรื่อง
cast เป็นพจนานุกรม id ต่อรายละเอียดตัวละคร กำหนดสีเสื้อ color เงาเสื้อ shadow และ hair เป็น #RRGGBB
role m ชาย w หญิง d หมอหญิง กำหนดหมวกตามยุค เปลี่ยนชุดโดยใช้ id ใหม่ คงสีผมตัวละครเดิม
แต่ละ section มี shots ตามคำพากย์ say ต่อกันด้วยเว้นวรรค อ่านต่อเนื่องทั้งช่วง ห้ามคำกำกับใน say
หนึ่งช็อตมีหนึ่งวลีสั้น ใส่ sub เฉพาะเมื่ออยากย่อซับ ทุกช็อตมีคนอย่างน้อยหนึ่งคน ใช้ id เท่านั้น
left ใช้ pose face ส่วน right ใช้ otherPose otherFace ให้ speaker ตรงคนพูด ถ้าผู้บรรยายให้ละ speaker
สลับคู่ เดี่ยว ระยะใกล้ close การชี้พร็อพและคนรับมุก หลีกเลี่ยงภาพนิ่งซ้ำ ให้สีหน้าและท่าทางเปลี่ยนตามเหตุการณ์
เลือก headline เฉพาะคำสำคัญไม่ซ้ำซับ sound และ effect เฉพาะจังหวะเด่น
place ใช้ home บ้านกลางคืน, clinic ห้องตรวจ, travel นาฬิกาย้อนเวลา หรือชื่อฉากใหม่ใน sets
prop ใช้ heart, clock หรือชื่อวัตถุใหม่ใน props โดย sets และ props เป็นพจนานุกรม id ต่อคำอธิบายภาพภาษาไทย
ให้มีของเฉพาะเรื่องและฉากตรงยุค อย่าใส่ฉากหรืออุปกรณ์ที่ไม่ได้ใช้ ตอบ JSON ตาม schema นี้เท่านั้น
"""


async def plan_episode(key, cfg, task, sheets, checkpoint):
    seconds = task["seconds"]
    adapted = task.get("adaptedScript", {})
    script = adapted.get("text", "") if all(adapted.get(k) == task[k] for k in ("title","story","seconds")) else ""
    notes = task.get("stepNotes", {})
    brief = dict(title=task["title"], story=task["story"], approvedScript=script, edits=notes,
                 theme=task.get("direction") or cfg["theme"], instructions=cfg.get("seriesNotes", ""),
                 tone=cfg.get("tone",""), narration=cfg.get("narration",""), visual=cfg["template"],
                 seconds=seconds, voiceCharacters=seconds*10, maxCharacters=voice_jobs.character_limit(seconds),
                 targetShots=round(seconds*.6), reference=ref_flow.idea_references([cfg["motionReference"]]),
                 shotsFromRef=ref_flow.shot_outline(cfg))
    question = bool(re.search(r"จบ.{0,24}คำถาม|คำถามสุดท้าย", str(notes)+brief["instructions"]+brief["narration"])) or (
        (script or task["story"]).rstrip(' ”"’').endswith(("?", "？")))
    instructions = chat_agent.REF_RULES + RULES + json.dumps(Film.model_json_schema())
    for attempt in range(2):
        checkpoint()
        result = await kie_reference.ask_json(instructions, json.dumps(brief, ensure_ascii=False), sheets, api_key=key)
        try:
            film = ref_flow.check(Film, result)
            film.validate_story(seconds, script, question)
            return film
        except ValueError as exc:
            if attempt:
                raise
            brief["แก้คำตอบรอบแรก"] = str(exc)



async def make_clip(key, config, task, folder, checkpoint, balance):
    import ref_stage
    from chat_clip import VoiceClient, voice_id
    from studio_steps import run_folder

    def status(message):
        task["note"] = message
        checkpoint()

    run = run_folder(folder, config, task, production=True)
    review = run / "review"
    review.mkdir(parents=True, exist_ok=True)
    movie = run / "clip.mp4"
    plan = run / "plan.json"
    sheets = ref_flow.style_images(config)
    if plan.is_file():
        film = ref_flow.check(Film, core.read(plan)["director"])
    else:
        status("KIE GPT 6.3 Astra · เขียนบทและกำกับช็อตจาก Ref")
        film = await plan_episode(key, config, task, sheets, checkpoint)
        core.write(plan, film.manifest())
    task["caption"] = film.caption
    seconds = task["seconds"]
    if movie.is_file():
        await asyncio.to_thread(ref_stage.verify_time, movie, seconds)
        return str(movie)

    assets = run / "drawing.json"
    if assets.is_file():
        drawings = core.read(assets)
    elif film.sets or film.props:
        status("KIE GPT 6.3 Astra · วาดฉากและพร็อพตามเรื่อง")
        data = await kie_reference.ask_json(
            'วาด SVG ตามโทนเส้นและสีจากภาพอ้างอิง ตอบ {"art":{"id":"SVG fragment"}} ให้ครบทุก id '
            'sets เต็มพื้นที่ 720x1280 มีพื้นและฉากหลัง ไม่มีคน props ชิ้นเดียวพื้นใส 400x400 '
            'ใช้ path rect circle ellipse polygon line g และสี fill stroke เท่านั้น ห้าม svg ครอบ '
            'ห้ามข้อความ ภาพภายนอก สคริปต์ ตัวย่อ หรือ CSS',
            json.dumps(dict(sets=film.sets, props=film.props), ensure_ascii=False), sheets, api_key=key)
        drawings = data.get("art")
        ref_stage.artwork(film, drawings)
        core.write(assets, drawings)
    else:
        drawings = {}

    verdict = review / "style.json"
    if not verdict.is_file():
        status("ตรวจตัวละคร ลายเส้น และซับเทียบกับ Ref ก่อนพากย์")
        proof = review / "proof.jpg"
        await asyncio.to_thread(ref_stage.proof, film, drawings, proof)
        checkpoint()
        result = await kie_reference.ask_json(
            'เทียบภาพสุดท้าย 9 ช่องกับ Ref ก่อนหน้า ตรวจสัดส่วนตัวการ์ตูน สีหน้า เส้น ฉาก และซับ '
            'เปลี่ยนตัวละคร เสื้อผ้าและสถานที่ได้ตามเรื่อง ปฏิเสธเมื่อสไตล์ผิดชัดเจน '
            'อวัยวะผิดรูป ภาพว่าง หรือข้อความอ่านไม่ออก ตอบ {"ok":true,"reason":"เหตุผลภาษาไทย"}',
            task["title"], [*sheets, proof], api_key=key)
        core.write(verdict, result)
    result = core.read(verdict)
    if result.get("ok") is not True:
        raise ValueError("ตรวจภาพก่อนพากย์ไม่ผ่าน · " + str(result.get("reason", ""))[:240] + " กรุณาปรับคำกำกับภาพ")

    status("กำลังสร้างเสียงพากย์ 6 ช่วงต่อเนื่องผ่าน KIE")
    client = VoiceClient(key, task.get("_source", task))
    lines = film.lines()
    stopped = lambda: client.source.get("stopRequested")
    try:
        await voice_jobs.make_voice(client, lines, run, voice_id(config["voice"]), seconds,
                                    lambda: balance(key), stopped)
    finally:
        checkpoint()
    status(f"จัดซับตามเสียง เรนเดอร์และตรวจไฟล์ {seconds} วินาที")
    report = await asyncio.to_thread(ref_stage.encode, film, drawings, run, seconds, stopped)
    checkpoint()
    core.write(review / "report.json", report)
    (run / "partial.mp4").replace(movie)
    task["spent"] = f"เสียงประมาณ {sum(len(t) for _, t in lines)*voice_jobs.RATE:.1f} เครดิต + ค่า GPT 6.3 ตามการใช้จริงที่ KIE"
    return str(movie)
