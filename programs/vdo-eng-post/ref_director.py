"""Plan a reference episode, check the actual cast and sets, then request narration."""
import asyncio
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError

import chat_agent
import core
import kie_reference
import motion_presets
import heartbreak_preset
import ref_flow
import voice_jobs

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,25}$")]
Color = Annotated[str, Field(pattern=r"^#[a-fA-F0-9]{6}$")]
Pose = Literal["rest", "walk", "think", "point", "wave", "give", "fold", "shrug", "wow", "hold", "shy", "lie", "sniff", "jump", "scratch"]
Face = Literal["smile", "shock", "sad", "shy", "laugh"]
BUILTIN_SETS = {"clinic", "home", "travel"}
BUILTIN_PROPS = {"heart", "clock"}


class Actor(ref_flow.Fields):
    role: Literal["m", "w", "d", "cat", "dog", "rabbit", "bird", "fish", "hamster", "turtle"]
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
    source: str = Field(default="", max_length=200)
    focus: str = ""
    view: Literal["wide", "close", "tilt"] = "wide"
    en: str = Field(default="", max_length=120)


class Section(ref_flow.Fields):
    shots: list[Shot] = Field(min_length=1, max_length=22)


class MapPin(ref_flow.Fields):
    label: str = Field(min_length=1, max_length=50)
    lat: float = Field(ge=-85.05113, le=85.05113, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    kind: Literal["town", "waterfall", "pagoda", "summit"] = "town"
    elevation: float | None = Field(default=None, ge=-500, le=9000, allow_inf_nan=False)


class MapData(ref_flow.Fields):
    title: str = Field(min_length=1, max_length=100)
    bounds: tuple[float, float, float, float]
    pins: dict[Name, MapPin] = Field(min_length=1, max_length=20)
    route: list[tuple[float, float]] = Field(min_length=2, max_length=5000)
    attribution: str = Field(min_length=1, max_length=200)
    sourceUrls: list[str] = Field(default_factory=list, max_length=12)

    def validate_geo(self):
        west, south, east, north = self.bounds
        if (not all(math.isfinite(n) for n in self.bounds)
                or not -180 <= west < east <= 180 or not -85.05113 <= south < north <= 85.05113):
            raise ValueError("ขอบเขตแผนที่ไม่ถูกต้อง")
        points = [(pin.lon, pin.lat) for pin in self.pins.values()] + self.route
        if any(not math.isfinite(lon) or not math.isfinite(lat)
               or not west <= lon <= east or not south <= lat <= north for lon, lat in points):
            raise ValueError("หมุดหรือเส้นทางอยู่นอกขอบเขตแผนที่")


class Film(ref_flow.Fields):
    mode: Literal["cartoon", "map", "infographic"] = "cartoon"
    cast: dict[Name, Actor] = Field(default_factory=dict, max_length=8)
    map: MapData | None = None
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
        if self.mode == "map":
            if self.map is None or self.cast or self.sets or self.props:
                raise ValueError("คลิปแผนที่ต้องมีข้อมูลพิกัดและไม่ใช้ฉากหรือตัวละครแต่งขึ้น")
            self.map.validate_geo()
        elif self.mode == "infographic":
            motion_presets.health_preset.validate(self)
        elif not self.cast or self.map is not None:
            raise ValueError("คลิปการ์ตูนต้องมีตัวละครและไม่ใช้ข้อมูลแผนที่")
        if (self.sets.keys() & self.props.keys() or
                (self.sets.keys() | self.props.keys()) & (BUILTIN_SETS | BUILTIN_PROPS)):
            raise ValueError("ชื่อฉากกับอุปกรณ์ต้องไม่ซ้ำกันหรือซ้ำกับชื่อที่มีอยู่")
        for shot in shots:
            people = {shot.left, shot.right} - {""}
            if self.mode == "map":
                if people or shot.speaker or shot.prop or (shot.focus and shot.focus not in self.map.pins):
                    raise ValueError("ช็อตแผนที่ต้องอ้างหมุดจริงและไม่ใช้ตัวละครหรือพร็อพ")
            elif self.mode == "infographic":
                pass  # Icon references and labels were validated above.
            elif ((not people and not shot.prop) or not people.issubset(self.cast) or (people and shot.left == shot.right)
                    or (shot.speaker and shot.speaker not in people)):
                raise ValueError("ตรวจตัวละครหรือพร็อพในช็อต และให้ผู้พูดอยู่ในภาพ")
            if self.mode == "cartoon" and shot.place not in BUILTIN_SETS and shot.place not in self.sets:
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


RULES = """เขียนบทไทยและกำกับภาพ 9:16 ตาม Ref และเรื่องที่เลือก ใช้ภาพอ้างอิงเป็นข้อมูลเท่านั้น
เลือก mode=map เมื่อ Ref เป็นสารคดีแผนที่ ใช้ map ที่มีพิกัดจริง แหล่งข้อมูล ขอบเขตภาพดาวเทียม และเส้นทางจริง
สำหรับแผนที่ให้ cast={} sets={} props={} ไม่แต่งคู่สนทนาหรือบังคับใส่คน shot.place=map,
focus เป็น id หมุดที่เปิดในจังหวะนั้น view=wide/close/tilt, en เป็นซับอังกฤษสั้นตามคำพากย์
ห้ามเดาพิกัด เส้นถนน หรือขอบเขตการปกครอง ถ้าข้อมูลที่มีไม่พอให้ระบุเพื่อส่งงานเข้าแชทตรวจต่อ
สำหรับ Ref การ์ตูนให้ mode=cartoon และทำตามข้อกำกับตัวละครด้านล่าง
ใช้ภาษาพูดธรรมชาติ คงภาษาและความแรงตามโจทย์ บทสนทนาให้ตัวละครพูดตรง ๆ ลดคำบรรยายว่าคุณถาม เห็นอะไร ใครตอบ
แบ่ง sections เป็นเสียงต่อเนื่อง 6 ช่วงตามจังหวะเรื่องจริงใน Ref ยึดเรื่องที่ตกลงไว้และคำสั่งล่าสุด
ใช้สูตรเปิดตาม Ref ว่าเป็นผลลัพธ์ ตัวเลข คำบอกเล่า คำถาม หรือเหตุการณ์ ไม่บังคับตั้งคำถามเปิดทุกเรื่อง
ถ้า Ref เล่าธุรกิจธรรมดากับเม็ดเงินหรือธุรกิจรวยเงียบ ให้เปิดด้วยธุรกิจและผลลัพธ์ที่มีหลักฐาน
แยกยอดขาย รายได้ ต้นทุนและกำไรให้ตรงข้อมูล ห้ามแต่งยอดเงินหรืออ้างรวยเงียบโดยไม่มีหลักฐาน
จากนั้นย้อนจุดเริ่มต้น ปัญหา วิธีแก้ จุดทำเงิน และเฉลยผลลัพธ์ตาม Ref ไม่บังคับพลิกมุกหรือจบตลก
ระบุภาพเปิดและการสลับภาพใกล้มือ สินค้า การทำงาน และภาพรวมให้สัมพันธ์กับแต่ละวลี ไม่ใช้คู่คนยืนซ้ำ
ถ้าขอจบด้วยคำถามให้เป็นบทพูดสุดท้ายลงท้าย ? ไม่ต่อท้ายการ์ดหรือชวนติดตาม อย่าเฉลยมุกในหัวภาพล่วงหน้า
ห้ามแต่งข้อมูลหรือแหล่งที่มา ถ้ามีหลักฐานในข้อมูลให้ใส่ fact และ source สั้น ๆ บนภาพเท่านั้น ไม่อ่านชื่อวารสารหรือ URL
ข้อกำกับตัวละครและฉากต่อไปนี้ใช้เฉพาะ mode=cartoon เท่านั้น ไม่ใช้กับสารคดี mode=map
ตัวละครเป็นผู้ใหญ่สวมชุดเต็ม ใช้ของประกอบและปฏิกิริยาเล่าเรื่อง
cast เป็นพจนานุกรม id ต่อรายละเอียดตัวละคร กำหนดสีเสื้อ color เงาเสื้อ shadow และ hair เป็น #RRGGBB
role m ชาย w หญิง d หมอหญิง กำหนดหมวกตามยุค เปลี่ยนชุดโดยใช้ id ใหม่ คงสีผมตัวละครเดิม
แต่ละ section มี shots ตามคำพากย์ say ต่อกันด้วยเว้นวรรค อ่านต่อเนื่องทั้งช่วง ห้ามคำกำกับใน say
หนึ่งช็อตมีหนึ่งวลีสั้น ใส่ sub เฉพาะเมื่ออยากย่อซับ ใช้ id เท่านั้น
ช็อตภาพใกล้มือ สินค้า อุปกรณ์หรืออินโฟกราฟิกตาม Ref ละ left/right ได้เมื่อมี prop ไม่บังคับให้คนยืนเต็มตัวทุกช็อต
left ใช้ pose face ส่วน right ใช้ otherPose otherFace ให้ speaker ตรงคนพูด ถ้าผู้บรรยายให้ละ speaker
สลับคู่ เดี่ยว ระยะใกล้ close การชี้พร็อพและคนรับมุก หลีกเลี่ยงภาพนิ่งซ้ำ ให้สีหน้าและท่าทางเปลี่ยนตามเหตุการณ์
เลือก headline เฉพาะคำสำคัญไม่ซ้ำซับ sound และ effect เฉพาะจังหวะเด่น
place ใช้ home บ้านกลางคืน, clinic ห้องตรวจ, travel นาฬิกาย้อนเวลา หรือชื่อฉากใหม่ใน sets
prop ใช้ heart, clock หรือชื่อวัตถุใหม่ใน props โดย sets และ props เป็นพจนานุกรม id ต่อคำอธิบายภาพภาษาไทย
ให้มีของเฉพาะเรื่องและฉากตรงยุค อย่าใส่ฉากหรืออุปกรณ์ที่ไม่ได้ใช้ ตอบ JSON ตาม schema นี้เท่านั้น
"""


def _validate_plan(data, seconds, script, question, preset=None):
    film = Film.model_validate(data)
    # A duration change can leave an inherited shorter script tagged with the new duration.
    if script and not seconds * 7 <= len(script) <= voice_jobs.character_limit(seconds):
        script = ""
    film.validate_story(seconds, script, question)
    if preset == "map" and not script and any(re.search(r"https?://|\]\(", s.say) for s in film.shots()):
        raise ValueError("นำลิงก์และเชิงอรรถออกจากเสียงพากย์แผนที่")
    if preset:
        motion_presets.validate(film, preset)
        if preset == "school":
            # This is the existing school renderer selector, independent of the generated story.
            film.sections[0].shots[0].focus = "school-reference-v1"
    return film


def _plan_problem(exc, candidate, seconds):
    issues = []
    if isinstance(exc, ValidationError):
        issues = [dict(field=".".join(map(str, issue["loc"])), reason=issue["msg"], type=issue["type"])
                  for issue in exc.errors(include_url=False, include_context=False, include_input=False)[:20]]
        error = "คำตอบไม่ครบหรือผิดรูปแบบ (" + (issues[0]["field"] if issues else "plan") + ")"
    else:
        error = str(exc)
    sections = candidate.get("sections", []) if isinstance(candidate, dict) else []
    sections = sections if isinstance(sections, list) else []
    lines, shots = [], []
    for section in sections:
        rows = section.get("shots", []) if isinstance(section, dict) else []
        rows = rows if isinstance(rows, list) else []
        shots.extend(row for row in rows if isinstance(row, dict))
        lines.append(" ".join(row["say"] for row in rows
                              if isinstance(row, dict) and isinstance(row.get("say"), str)))
    return dict(error=error, issues=issues, narrationCharacters=len(" ".join(lines)),
                minCharacters=seconds * 7, targetCharacters=seconds * 10,
                maxCharacters=voice_jobs.character_limit(seconds), sectionCount=len(sections),
                requiredSections=6, shotCount=len(shots), minShots=seconds // 3, maxShots=seconds)


def _fingerprint(context):
    return hashlib.sha256(json.dumps(context, ensure_ascii=False, sort_keys=True).encode("utf8")).hexdigest()


def _save_candidate(run, context, candidate, problem, attempts, *, source="kie"):
    record = dict(version=1, fingerprint=_fingerprint(context), attempts=attempts, source=source,
                  candidate=candidate, validation=problem)
    core.write(run / "plan-candidate.json", record)
    return record


async def _repair_plan(run, context, record, task, checkpoint, script, question):
    import render_recovery

    task.get("_source", task)["repairContinuation"] = True
    task["note"] = "ส่งงานเข้าแชทเพื่อแก้บทและแผนฉาก"
    checkpoint()
    repaired = await render_recovery.exchange(
        run, stage="plan", context=context, candidate=record["candidate"],
        error=record["validation"]["error"], schema=Film.model_json_schema(), checkpoint=checkpoint)
    try:
        film = _validate_plan(repaired, context["seconds"], script, question, context.get("preset"))
    except ValueError as exc:
        problem = _plan_problem(exc, repaired, context["seconds"])
        _save_candidate(run, context, repaired, problem, record["attempts"], source="chat")
        render_recovery.reject(run, stage="plan", error=problem["error"], candidate=repaired)
        task["note"] = "แชทกำลังแก้บทและแผนฉากต่อจากผลตรวจล่าสุด"
        checkpoint()
        raise chat_agent.WaitingForChat() from None
    _save_candidate(run, context, repaired, {"ok": True}, record["attempts"], source="chat")
    return film


def photo_documentary(shots):
    """Recognize satellite travel references from the previously saved shot analysis."""
    maps = sum(bool(re.search("แผนที่|ดาวเทียม|satellite|\\bmap\\b", shot, re.I)) for shot in shots)
    return maps >= max(2, math.ceil(len(shots) / 5)) and any(
        re.search("กรอบ|ภาพถ่าย|รูปสถานที่|photo", shot, re.I) for shot in shots)


async def plan_episode(key, cfg, task, sheets, checkpoint, *, run=None):
    seconds = task["seconds"]
    adapted = task.get("adaptedScript", {})
    script = adapted.get("text", "") if all(adapted.get(k) == task[k] for k in ("title","story","seconds")) else ""
    notes = task.get("stepNotes", {})
    preset = motion_presets.mode(cfg)
    brief = dict(title=task["title"], story=task["story"], approvedScript=script, edits=notes,
                 theme=task.get("direction") or cfg["theme"], instructions=cfg.get("seriesNotes", ""),
                 tone=cfg.get("tone",""), narration=cfg.get("narration",""), visual=cfg["template"],
                 seconds=seconds, voiceCharacters=seconds*10, maxCharacters=voice_jobs.character_limit(seconds),
                 targetShots=round(seconds*.6), reference=[] if preset else ref_flow.idea_references([cfg["motionReference"]]),
                 shotsFromRef=motion_presets.GUIDES[preset] if preset else ref_flow.shot_outline(cfg))
    if preset == "heartbreak":
        brief["visual"] = heartbreak_preset.VISUAL
        brief["targetShots"] = max(6, round(seconds*.6))
    if preset == "health":
        brief["visual"] = cfg["template"]
        brief["targetShots"] = max(6, round(seconds * .6))
    if preset == "business":
        brief["visual"] = motion_presets.BUSINESS_VISUAL
        brief["targetShots"] = max(6, seconds // 3, round(seconds * .36))
    if preset in ("pet", "family"):
        brief["visual"] = motion_presets.PET_VISUAL if preset == "pet" else motion_presets.FAMILY_VISUAL
        brief["targetShots"] = max(6, round(seconds * .55))
    if preset == "horror":
        brief["visual"] = motion_presets.horror_preset.VISUAL
        brief["targetShots"] = max(6, round(seconds * .6))
    linked = cfg.get("_mapReference")
    if preset == "legend":
        brief["visual"] = motion_presets.LEGEND_VISUAL
    if linked:
        evidence = motion_presets.reference_brief(cfg)
        shots = evidence.pop("shotsFromRef")
        brief.update(reference=evidence, shotsFromRef=shots,
                     targetShots=max(seconds // 3, round(seconds * .38)))
        story = task.get("mapStory") or {}
        if story.get("title") == task["title"] and story.get("story") == task["story"]:
            brief["storyEvidence"] = story
    question = bool(re.search(r"จบ.{0,24}คำถาม|คำถามสุดท้าย", str(notes)+brief["instructions"]+brief["narration"])) or (
        (script or task["story"]).rstrip(' ”"’').endswith(("?", "？")))
    instructions = chat_agent.REF_RULES + RULES + json.dumps(Film.model_json_schema())
    if photo_documentary(brief["shotsFromRef"]):
        instructions = ("กำกับสารคดีแผนที่ mode=map ตาม Ref ที่มีภาพถ่ายจริง "
                        "map.title ใช้รูปแบบ ชื่อพื้นที่ · คำถามหลัก เปิดเรื่องด้วยภาพสถานที่เด่น "
                        "จากนั้นเห็นภาพรวมเส้นทาง สลับภาพจริงกับการเดินทางตามลำดับหมุดบนถนน "
                        "แต่ละจุดใช้ focus และ view=close หรือ tilt ให้ตรงบท มีซับไทยและอังกฤษทุกช็อต "
                        "สรุปด้วยภาพเทียบสถานที่และคำถามท้ายคลิปเมื่อโจทย์กำหนด\n" + instructions)
    context = dict(brief, requireQuestionEnding=question, minCharacters=seconds * 7,
                   requiredSections=6, targetSectionCharacters=round(seconds * 10 / 6),
                   minShots=seconds // 3, maxShots=seconds, maxSubtitleCharacters=50,
                   repairInstructions=chat_agent.REF_RULES + RULES,
                   referenceImages=[str(Path(sheet).resolve()) for sheet in sheets])
    if preset:
        guide = (f"ใช้เทมเพลต mode={motion_presets.film_mode(preset)} ตาม shotsFromRef ให้ครบ ใช้ภาพเพื่อดูสไตล์เท่านั้น "
                 "รักษาเรื่องที่เลือก ไม่ยกเนื้อหาจากตัวอย่างมาปนกับโจทย์ใหม่\n")
        if preset == "heartbreak":
            guide = heartbreak_preset.RULES + "\n" + guide
        if preset == "school":
            guide = motion_presets.SCHOOL_RULES + "\n" + guide
        if preset == "health":
            guide = motion_presets.health_preset.RULES + "\n" + guide
        if preset == "horror":
            guide = motion_presets.horror_preset.RULES + "\n" + guide
        if preset == "legend":
            guide = motion_presets.LEGEND_RULES + "\n" + guide
        if preset == "business":
            guide = motion_presets.BUSINESS_RULES + "\n" + guide
        if preset in ("pet", "family"):
            guide = (motion_presets.PET_RULES if preset == "pet" else motion_presets.FAMILY_RULES) + "\n" + guide
        if linked:
            guide = (motion_presets.MAP_STORY +
                     "ยึดลำดับการเล่าจาก shotsFromRef ของคลิปจริงและภาพต้นฉบับ ไม่ต้องคัดจำนวนช็อต "
                     "เปิดชื่อพื้นที่ · คำถาม ใช้ภาพมุมเฉียง สลับมุมกว้างกับภาพจริงในกรอบตามหมุด "
                     "จับคู่คำพากย์กับ focus แต่ละจุด ห้ามใช้เส้นรถแทนแม่น้ำ "
                     "ให้กลับภาพเปิดตอนท้าย ตรวจที่มาของข้อเท็จจริงแยกจากเสียงพากย์\n"
                     + "\n".join(motion_presets.GUIDES["map"]) + "\n")
        instructions = guide + instructions.replace(chat_agent.REF_RULES, "", 1)
        context.update(preset=preset, repairInstructions=guide + RULES)
    if run is not None:
        run = Path(run)
        cached = run / "plan.json"
        record_path = run / "plan-candidate.json"
        cached_failure = None
        if cached.is_file():
            candidate = None
            try:
                data = core.read(cached)
                candidate = data.get("director") if isinstance(data, dict) else None
                return _validate_plan(candidate, seconds, script, question, preset)
            except (OSError, ValueError) as exc:
                cached_failure = (candidate, _plan_problem(exc, candidate, seconds))
        if record_path.is_file():
            try:
                record = core.read(record_path)
            except (OSError, ValueError):
                record = None
            if not isinstance(record, dict):
                record = _save_candidate(run, context, None,
                    dict(error="อ่านแผนที่บันทึกไว้ไม่ได้ กรุณาสร้างแผนจากโจทย์เดิมในแชท"), 0)
            if isinstance(record, dict) and record.get("fingerprint") == _fingerprint(context):
                candidate = record.get("candidate")
                validation = record.get("validation", {})
                if isinstance(validation, dict) and validation.get("error") and (
                        candidate is None or validation.get("outcomeUnknown")):
                    return await _repair_plan(run, context, record, task, checkpoint, script, question)
                try:
                    return _validate_plan(candidate, seconds, script, question, preset)
                except ValueError as exc:
                    record = _save_candidate(run, context, candidate, _plan_problem(exc, candidate, seconds),
                                             record.get("attempts", 0), source=record.get("source", "kie"))
                    return await _repair_plan(run, context, record, task, checkpoint, script, question)
        if cached_failure is not None:
            candidate, problem = cached_failure
            record = _save_candidate(run, context, candidate, problem, 0)
            return await _repair_plan(run, context, record, task, checkpoint, script, question)
    previous_candidate, previous_problem = None, None
    for attempt in range(2):
        checkpoint()
        if run is not None:
            pending = dict(previous_problem or {})
            pending.update(error="คำขอวางแผน KIE ครั้งนี้ยังไม่ทราบผล อาจถูกคิดเครดิตแล้ว "
                           "กรุณาทำแผนต่อในแชทโดยไม่ส่งคำขอ KIE ซ้ำ", outcomeUnknown=True)
            _save_candidate(run, context, previous_candidate, pending, attempt + 1)
        try:
            result = await kie_reference.ask_json(instructions, json.dumps(brief, ensure_ascii=False), sheets, api_key=key)
        except ValueError as exc:
            if run is None:
                raise
            record = _save_candidate(run, context, None, _plan_problem(exc, None, seconds), attempt + 1)
            return await _repair_plan(run, context, record, task, checkpoint, script, question)
        if run is not None:
            _save_candidate(run, context, result, {"error": "กำลังตรวจบทและแผนฉาก"}, attempt + 1)
        try:
            film = _validate_plan(result, seconds, script, question, preset)
            if run is not None:
                _save_candidate(run, context, result, {"ok": True}, attempt + 1)
            return film
        except ValueError as exc:
            problem = _plan_problem(exc, result, seconds)
            previous_candidate, previous_problem = result, problem
            if run is not None:
                record = _save_candidate(run, context, result, problem, attempt + 1)
            if attempt:
                if run is not None:
                    return await _repair_plan(run, context, record, task, checkpoint, script, question)
                raise
            brief["แก้คำตอบรอบแรก"] = dict(error=problem, previousPlan=result,
                instructions="แก้จากแผนเดิมนี้โดยรักษาเรื่องและเวลาที่ตั้งไว้ นับคำพากย์รวมเว้นวรรคให้ผ่านก่อนส่ง")



def _render_model(run):
    """An explicit run override affects drawing/review only, never reference extraction."""
    path = run / "render-model.json"
    if not path.exists():
        return kie_reference.MODEL
    choice = core.read(path)
    if (not isinstance(choice, dict) or set(choice) != {"version", "model"}
            or type(choice["version"]) is not int or choice["version"] != 1
            or choice["model"] != kie_reference.RENDER_MODEL):
        raise ValueError("ตรวจรุ่นวาดภาพของงานนี้ก่อนทำต่อ")
    return choice["model"]


async def _stage_reply(run, stage, instructions, brief, sheets, key):
    """Keep an uncertain paid request fenced until chat repairs its saved files."""
    path = run / f"{stage}-request.json"
    model = _render_model(run)
    context = dict(instructions=instructions, brief=brief,
                   referenceImages=[str(Path(sheet).resolve()) for sheet in sheets])
    if model != kie_reference.MODEL:
        context["model"] = model
    fingerprint = _fingerprint(context)
    waiting = f"รอแชทตรวจขั้นตอน {stage} และแก้ไฟล์ในโฟลเดอร์งานก่อนทำต่อ"
    if path.is_file():
        try:
            record = core.read(path)
        except (OSError, ValueError):
            raise ValueError(waiting + " · อ่านบันทึกคำขอเดิมไม่ได้") from None
        if not isinstance(record, dict) or record.get("fingerprint") != fingerprint:
            raise ValueError(waiting + " · โจทย์ปัจจุบันไม่ตรงกับคำขอที่บันทึกไว้")
        if "reply" in record and record.get("outcomeUnknown") is False:
            return record["reply"]
        raise ValueError(waiting + " · ยังไม่ทราบผลคำขอ KIE เดิม จึงไม่ส่งคำขอซ้ำ")
    record = dict(version=1, stage=stage, model=model, fingerprint=fingerprint, context=context, outcomeUnknown=True)
    core.write(path, record)
    try:
        data = await kie_reference.ask_json(instructions, brief, sheets, api_key=key,
            **({"model": model} if model != kie_reference.MODEL else {}))
    except ValueError as exc:
        record["error"] = str(exc)
        core.write(path, record)
        raise ValueError(waiting + " · " + str(exc)) from None
    record.update(outcomeUnknown=False, reply=data)
    core.write(path, record)
    return data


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
    seconds = task["seconds"]
    if movie.is_file():
        await asyncio.to_thread(ref_stage.verify_time, movie, seconds)
        try:
            cached = core.read(plan)
            if isinstance(cached, dict) and isinstance(cached.get("caption"), str):
                task["caption"] = cached["caption"]
        except (OSError, ValueError):
            pass
        return str(movie)
    preset = motion_presets.mode(config)
    # Keep the original run directory and paid work on resume, even across profile upgrades.
    binding = run / "map-reference.json"
    fresh = not plan.exists() and not (run / "plan-candidate.json").exists()
    # Only new horror jobs inherit the approved sample model; never rebind paid work.
    if (preset == "horror" and fresh and not (run / "render-model.json").exists()
            and not any(run.glob("*-request.json"))):
        core.write(run / "render-model.json", {"version": 1, "model": kie_reference.RENDER_MODEL})
    if preset == "map" and (fresh or binding.is_file()):
        config = motion_presets.with_reference(folder, config)
        profile = config.get("_mapReference")
        if binding.is_file():
            if not profile or core.read(binding) != _fingerprint(profile):
                raise ValueError("ผลแกะ Ref ของงานนี้เปลี่ยนไป ตรวจต้นฉบับก่อนทำต่อ")
        elif profile:
            core.write(binding, _fingerprint(profile))
    linked = config.get("_mapReference")
    if linked:
        sheets = [config["_mapSheet"]]
    else:
        sheets = [motion_presets.board(preset)] if preset else ref_flow.style_images(config)
    status("อ่านบทและแผนฉากที่บันทึกไว้" if plan.is_file() else
           "KIE GPT 6.3 Astra · เขียนบทและกำกับช็อตจาก" + (" Ref " + linked["name"] if linked else "เทมเพลต" if preset else " Ref"))
    film = await plan_episode(key, config, task, sheets, checkpoint, run=run)
    use_photos = preset == "map" if preset else bool(
        config.get("motionReference") and photo_documentary(ref_flow.shot_outline(config)))
    if use_photos and film.mode != "map":
        raise ValueError("Ref เป็นสารคดีภาพถ่ายแผนที่ แก้แผนเป็น mode=map และใช้พิกัดจริงตามบทเดิม")
    manifest = film.manifest()
    if linked:
        manifest["reference"] = linked["reference"]
    candidate_file = run / "plan-candidate.json"
    try:
        candidate = core.read(candidate_file)
    except (OSError, ValueError):
        candidate = None
    repaired = isinstance(candidate, dict) and candidate.get("source") == "chat"
    if repaired:
        manifest.update(provider="codex", model=None,
                        repairedFrom=dict(provider="kie", model=kie_reference.MODEL))
    core.write(plan, manifest)
    if repaired:
        import render_recovery
        render_recovery.mark_consumed(run, "plan")
    task["caption"] = film.caption

    assets = run / "drawing.json"
    if preset == "heartbreak":
        drawings = heartbreak_preset.layout(film)
        core.write(assets, drawings)
    elif film.mode == "map":
        status("เตรียมภาพสถานที่จริง เส้นทาง และขอบเขตแผนที่" if use_photos else "เตรียมภาพแผนที่และตรวจพิกัดสถานที่")
        map_assets = run / "map-assets.json"
        if preset == "map" and not map_assets.is_file():
            import preset_map
            generated = await asyncio.to_thread(preset_map.prepare, film.map)
            ref_stage.artwork(film, generated)
            core.write(map_assets, generated)
            checkpoint()
        if not map_assets.is_file():
            raise ValueError("ไม่พบภาพแผนที่ที่ตรวจพิกัดแล้ว ส่งให้แชทจัดเตรียมภาพและเส้นทางจริงก่อนทำต่อ")
        drawings = core.read(map_assets)
        if preset == "map" and isinstance(drawings, dict) and "locations" in drawings:
            if drawings["locations"] != film.map.model_dump()["pins"]:
                raise ValueError("หมุดแผนที่เปลี่ยนแล้ว ให้ตรวจเส้นทางและภาพใหม่ก่อนทำต่อ")
        if preset == "map" and isinstance(drawings, dict) and "road" in drawings:
            film.map = MapData.model_validate(dict(film.map.model_dump(), route=drawings["road"],
                                                    attribution=drawings["attribution"]))
            film.map.validate_geo()
            motion_presets.validate(film, preset)
            manifest["director"] = film.model_dump()
            core.write(plan, manifest)
        if linked:
            import preset_map
            ref_stage.artwork(film, drawings)
            if drawings.get("referenceEdit") is not True:
                status("ตรวจภาพจริงแต่ละหมุดและจัดจังหวะภาพตาม Ref")
                await asyncio.to_thread(preset_map.arrange, film, drawings, seconds)
                ref_stage.artwork(film, drawings)
                core.write(map_assets, drawings)
                checkpoint()
            preset_map.check_coverage(film, drawings, seconds)
        checked = ref_stage.artwork(film, drawings)
        if use_photos and film.map.pins.keys() - checked.get("photos", {}).keys():
            raise ValueError("แผนที่ยังขาดภาพจริงของหมุดใน map-assets.json ให้จัดภาพพร้อมแหล่งที่มาแล้วทำต่อ")
    elif assets.is_file():
        drawings = core.read(assets)
        ref_stage.artwork(film, drawings)
    elif film.sets or film.props:
        status("KIE " + kie_reference.model_name(_render_model(run)) + " · วาดฉากและพร็อพตามเรื่อง")
        data = await _stage_reply(run, "drawing",
            'วาด SVG ตามโทนเส้นและสีจากภาพอ้างอิง ตอบ {"art":{"id":"SVG fragment"}} ให้ครบทุก id '
            'sets เต็มพื้นที่ 720x1280 มีพื้นและฉากหลัง ไม่มีคน props ชิ้นเดียวพื้นใส 400x400 '
            'ใช้ path rect circle ellipse polygon line g และสี fill stroke เท่านั้น ห้าม svg ครอบ '
            'ห้ามข้อความ ภาพภายนอก สคริปต์ ตัวย่อ หรือ CSS',
            json.dumps(dict(sets=film.sets, props=film.props), ensure_ascii=False), sheets, key)
        drawings = data.get("art") if isinstance(data, dict) else None
        ref_stage.artwork(film, drawings)
        core.write(assets, drawings)
    else:
        drawings = {}

    if preset == "health":
        drawings = dict(drawings, _referenceStyle="body-infographic")
        core.write(assets, drawings)
    if preset == "pet":
        drawings = dict(drawings, _referenceStyle="pet-story")
        core.write(assets, drawings)
    if preset == "family":
        import base64
        backgrounds = {}
        for place in film.sets:
            if place in {"yard", "living", "kitchen", "porch"}:
                image = ref_stage.HERE / "preset-assets" / "family" / (place + ".jpg")
                backgrounds[place] = "data:image/jpeg;base64," + base64.b64encode(image.read_bytes()).decode("ascii")
        # The raster loader requires all sets. Mixed or new locations keep their generated SVGs.
        drawings = dict(drawings, _referenceStyle="rural-family")
        if "_ruralBackgrounds" not in drawings and backgrounds.keys() == film.sets.keys():
            drawings["_ruralBackgrounds"] = backgrounds
        core.write(assets, drawings)
    if preset == "horror":
        drawings = dict(drawings, _referenceStyle="thai-folk-mystery")
        core.write(assets, drawings)
    if preset == "legend":
        drawings = dict(drawings, _referenceStyle="thai-legend-paper")
        core.write(assets, drawings)

    if film.mode == "cartoon" and not preset and config.get("motionReference"):
        style_binding = ref_flow.reference_style.source_for(config["motionReference"]).with_name("render-style.json")
        style_config = core.read(style_binding) if style_binding.is_file() else None
        if style_config in ({"style": "thai-paper"}, {"style": "thai-paper-motion"}):
            drawings = dict(drawings, _referenceStyle=style_config["style"])
            core.write(assets, drawings)

    if preset == "business":
        drawings = dict(drawings, _referenceStyle="business-template")
        core.write(assets, drawings)

    verdict = review / "style.json"
    map_review = (_fingerprint(dict(plan=film.model_dump(),
        imageDigest=_fingerprint(drawings) if drawings.get("photos") else hashlib.sha256(drawings["image"].encode("ascii")).hexdigest()))
        if film.mode == "map" else None)
    renderer_code = b""
    if film.mode in ("cartoon", "infographic"):
        style = drawings.get("_referenceStyle")
        names = ["ref_heartbreak.js"] if style == "heartbreak" else ["ref_stage.js"]
        if style in ("thai-paper", "thai-paper-motion", "thai-legend-paper"):
            names = ["ref_paper_stage.js"]
            if style != "thai-paper":
                names.append("ref_paper_motion.js")
            if style == "thai-legend-paper":
                names.append("ref_legend_stage.js")
        elif film.mode == "infographic":
            names.append("ref_body_stage.js")
        elif style == "pet-story":
            names.append("ref_pet_story.js")
        elif style == "rural-family":
            names.append("ref_rural_stage.js")
        elif style in ("business-vector", "business-template"):
            names.append("ref_business_stage.js")
            if style == "business-template":
                names.append("ref_business_template.js")
        renderer_code = b"".join((ref_stage.HERE / name).read_bytes() for name in names)
    cartoon_review = (_fingerprint([film.model_dump(), drawings,
        hashlib.sha256(renderer_code).hexdigest()])
        if film.mode in ("cartoon", "infographic") else None)
    cached_verdict = None
    if verdict.is_file():
        try:
            cached_verdict = core.read(verdict)
        except (ValueError, OSError):
            pass
    preset_review = None
    review_checks = dict(motion_presets.CHECKS[preset]) if preset else {}
    if linked:
        review_checks["original"] = "เปิดและปิดด้วยหมุดเดียวกัน ภาพจริงในกรอบ เปลี่ยนมุมตามเรื่องโดยยังเห็นแผนที่"
    if preset:
        preset_review = _fingerprint(dict(
            board=hashlib.sha256(sheets[0].read_bytes()).hexdigest(), checks=review_checks,
            content=map_review or _fingerprint([film.model_dump(), drawings])))
        if preset == "legend":
            renderer = b"".join((ref_stage.HERE / name).read_bytes() for name in
                                ("ref_paper_stage.js", "ref_paper_motion.js", "ref_legend_stage.js"))
            preset_review = _fingerprint([preset_review, hashlib.sha256(renderer).hexdigest()])
    if preset == "health":
        renderer = b"".join((ref_stage.HERE / name).read_bytes() for name in ("ref_stage.js", "ref_body_stage.js"))
        preset_review = _fingerprint([preset_review, hashlib.sha256(renderer).hexdigest()])
    if preset == "business":
        renderer = b"".join((ref_stage.HERE / name).read_bytes() for name in
                            ("ref_stage.js", "ref_business_stage.js", "ref_business_template.js"))
        preset_review = _fingerprint([preset_review, hashlib.sha256(renderer).hexdigest()])
    if preset in ("horror", "pet", "family", "school", "heartbreak"):
        # The paid review stage must change along with its effective renderer.
        preset_review = _fingerprint([preset_review, hashlib.sha256(renderer_code).hexdigest()])
    reusable = (motion_presets.approved(cached_verdict, preset)
                and (not cartoon_review or cached_verdict.get("cartoonFingerprint") == cartoon_review)
                and (not map_review or cached_verdict.get("mapFingerprint") == map_review)
                and (not preset or cached_verdict.get("presetFingerprint") == preset_review))
    if not reusable:
        status("ตรวจภาพแผนที่ หมุด และซับเทียบกับ Ref ก่อนพากย์" if film.mode == "map"
               else "ตรวจตัวละคร ลายเส้น และซับเทียบกับ Ref ก่อนพากย์")
        proof = review / "proof.jpg"
        await asyncio.to_thread(ref_stage.proof, film, drawings, proof)
        checkpoint()
        review_instructions = (
            'เทียบภาพสุดท้าย 9 ช่องกับ Ref ก่อนหน้า เป็นสารคดีแผนที่ ไม่ต้องมีคนหรือการ์ตูน '
            'ตรวจภาพดาวเทียมเป็นหลัก หมุดสถานที่ เส้นทางตามเรื่อง ตัวหนังสือและซับอ่านชัด '
            'ปฏิเสธภาพว่าง แผนที่ที่อ่านไม่ได้ หรือภาพหลุดเป็นการ์ตูนคู่สนทนา '
            if film.mode == "map" else
            'เทียบภาพสุดท้าย 9 ช่องกับ Ref ก่อนหน้า ตรวจสัดส่วนตัวการ์ตูน สีหน้า เส้น ฉาก และซับ '
            'เปลี่ยนตัวละคร เสื้อผ้าและสถานที่ได้ตามเรื่อง ปฏิเสธเมื่อสไตล์ผิดชัดเจน '
            'อวัยวะผิดรูป ภาพว่าง หรือข้อความอ่านไม่ออก ')
        if film.mode == "infographic":
            review_instructions = ("เทียบภาพอินโฟกราฟิกตามลำดับกับตัวอย่างสไตล์ ไม่บังคับอวัยวะให้เหมือนตัวอย่าง "
                                  "ภาพเปิดเป็นคนการ์ตูนAnatomy เห็นอวัยวะภายในตำแหน่งถูกต้อง ภาพกลไกไม่มีคนยืนคั่น ตรวจไอคอน ต้นทาง ปลายทาง ลูกศร ชื่อกำกับและซับ "
                                  "ภาพต้องตอบคำถามตอนนี้โดยไม่สร้างกลไกใหม่จากรูปเปรียบเทียบ "
                                  "ตรวจแหล่งความรู้และข้อจำกัด ไม่อนุมานว่าสารหายไปหรือรักษาโรคได้ ")
        style_stage = ("style-map-" + map_review[:16] if map_review else
                       "style-cartoon-" + cartoon_review[:16] if cartoon_review else "style")
        if film.mode == "map" and drawings.get("photos"):
            review_instructions += ("เทียบภาพถ่ายเปิดเรื่อง ภาพสถานที่ในกรอบ เส้นทางบนแผนที่ "
                                    "หัวเรื่องส้มขาวและซับสองภาษา ตรวจว่าป้ายไม่บังภาพและไม่มีกรอบว่าง ")
        answer = dict(ok=True, reason="เหตุผลภาษาไทย")
        if preset:
            style_stage = f"style-{preset}-{preset_review[:16]}"
            checks = review_checks
            if linked:
                review_instructions = review_instructions.replace("9 ช่อง", "ทุกช่องเรียงตามเวลา")
                review_instructions += "เทียบกับภาพต้นฉบับและวิธีวางภาพ " + linked["visual"]
            review_instructions += ("ตรวจแต่ละข้อ ใส่ false เมื่อไม่เห็นหลักฐานหรือไม่ผ่าน และให้ ok=false เมื่อมีข้อไม่ผ่าน "
                                    + json.dumps(checks, ensure_ascii=False))
            answer["checks"] = dict.fromkeys(checks, True)
        if preset == "heartbreak":
            review_instructions = (
                f"ภาพแรกถึงภาพที่ {len(sheets)} เป็นตัวอย่างสไตล์เท่านั้น "
                "ตรวจชื่อเรื่องและเหตุการณ์กับภาพชุดสุดท้ายเท่านั้น "
                "วัตถุเปิดเรื่องและเหตุการณ์ต่างจากตัวอย่างได้ " + review_instructions)
        output_format = json.dumps(answer, ensure_ascii=False, separators=(",", ":"))
        result = await _stage_reply(run, style_stage, review_instructions + 'ตอบ ' + output_format,
            task["title"], [*sheets, proof], key)
        if preset and isinstance(result, dict):
            result = dict(result, presetFingerprint=preset_review)
            if linked and (not isinstance(result.get("checks"), dict) or result["checks"].get("original") is not True):
                result.update(ok=False, reason=review_checks["original"] + " " + str(result.get("reason", "")))
        if map_review and isinstance(result, dict):
            result = dict(result, mapFingerprint=map_review)
        if cartoon_review and isinstance(result, dict):
            result = dict(result, cartoonFingerprint=cartoon_review)
        core.write(verdict, result)
    result = core.read(verdict)
    if not motion_presets.approved(result, preset):
        reason = result.get("reason", "") if isinstance(result, dict) else "คำตอบผิดรูปแบบ"
        if preset and isinstance(result, dict):
            checks = result.get("checks")
            reason = " ".join(v for k,v in motion_presets.CHECKS[preset].items()
                              if not isinstance(checks, dict) or checks.get(k) is not True) + " " + str(reason)
        raise ValueError("ตรวจภาพก่อนพากย์ไม่ผ่าน · " + str(reason)[:240] + " กรุณาปรับคำกำกับภาพ")

    status("กำลังสร้างเสียงพากย์ 6 ช่วงต่อเนื่องผ่าน KIE")
    client = VoiceClient(key, task.get("_source", task))
    lines = film.lines()
    stopped = lambda: client.source.get("stopRequested")
    try:
        await voice_jobs.make_voice(client, lines, run, voice_id(config["voice"]), seconds,
                                    lambda: balance(key), stopped,
                                    progress=status)
    finally:
        checkpoint()
    status(f"จัดซับตามเสียง เรนเดอร์และตรวจไฟล์ {seconds} วินาที")
    report = await asyncio.to_thread(ref_stage.encode, film, drawings, run, seconds, stopped)
    checkpoint()
    core.write(review / "report.json", report)
    (run / "partial.mp4").replace(movie)
    task["spent"] = f"เสียงประมาณ {sum(len(t) for _, t in lines)*voice_jobs.RATE:.1f} เครดิต + ค่า GPT 6.3 ตามการใช้จริงที่ KIE"
    return str(movie)
