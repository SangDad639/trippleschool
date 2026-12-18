"""Plan visual changes on spoken phrases, independently of the illustration preset."""
import re
from opus_stages import SCENES

TEXT_MODES = {"TypeBold", "TypePop", "TypeNote", "Chat"}
BOX = "OpusBoxBot"
HOST_MODES = set(SCENES) - {BOX}
THINKING = "OpusPersonThinking"
RIGS = {BOX, THINKING}
BOX_STYLE = (
    "เจ้ากล่องจอมสงสัย Opus BoxBot แบบ sketch ลูกบาศก์สีส้มดินเผา เส้นดินสอแรเงาไขว้บนกระดาษสีครีม "
    "ใช้กระดาษ #DFD6C5 หมึกสีน้ำตาล #2E2A26 และสีส้ม #CF8465 เท่านั้น สเก็ตช์ฉากด้วยเส้นบาง "
    "เว้นพื้นที่กลางภาพให้กล่องและอุปกรณ์ เว้นด้านล่างสำหรับซับ ห้ามใช้พื้นสีสดหรือรัศมีการ์ตูน"
)
THINKING_STYLE = (
    "ผู้ชายนักคิด เล่าด้วยการ์ตูนเวกเตอร์ผู้ใหญ่ 2D หัวโต เสื้อสีน้ำเงินและเขียวอมฟ้า "
    "ฉากเปลี่ยนตามเรื่อง สีสดนุ่ม เงาแบน ขอบมน แสงอุ่นกับเงากรมท่า "
    "เว้นพื้นที่ด้านบนสำหรับซับและช่วงกลางภาพสำหรับคนกับพร็อพ"
)


def visual_mode(template):
    match = re.match(r"\[([A-Za-z]+)\]", template)
    return match[1] if match and match[1] in TEXT_MODES | RIGS | HOST_MODES | {"Doc"} else "Story"


def storyboard_targets(seconds, rhythm):
    # One beat is a change of subject or composition. Allow for the separate closing card.
    body = max(12, seconds - 5)
    seconds_per_shot = {"calm": 4.5, "rapid": 2.2}.get(rhythm, 3)
    beats = max(6, round(body / seconds_per_shot))
    return beats, max(3, min(5, 2 + beats // 7)), min(8, max(2, round(beats * .4))), max(2, round(beats * .27))


def shot_guide(mode, seconds=50, rhythm="brisk"):
    if mode in TEXT_MODES:
        return (
            "งานตัวหนังสือเป็นภาพหลัก ให้แยกวลีสั้นไม่เกิน 22 ตัวอักษรต่อซับตามคำพากย์ "
            "ไม่ใส่ตัวละครใน beats ใช้ chars=[] และ cues=[] ไม่ใส่กราฟิกอื่นทับ "
            "ให้ cast มีตัวแทนผู้เล่าตาม schema เท่านั้น "
            + ("แยกผู้พูดคนละ beat สลับฝั่ง ไม่ตัดคำตอบกลางประโยค " if mode == "Chat" else "")
        )
    cast = ("ให้ cast มีผู้เล่าในข้อมูลเท่านั้น ทุก beat ใช้ chars=[] วาดวัตถุ สถานที่ แผนภาพเป็นพระเอก ห้ามวาดผู้บรรยาย "
            if mode == "Doc" else
            "วางคนเฉพาะเมื่อมีบทบาทในช็อต ให้ close.who สลับไปหาคนพูดตามวลีและคนฟังเมื่อรับมุก "
            "สลับภาพคู่กับภาพเดี่ยวของผู้พูด เปลี่ยนท่าจากท่าเริ่มด้วย pose, expr หรือ head ตามเหตุการณ์ในอย่างน้อยครึ่งของช็อตที่มีคน ")
    shots, sets, props, inserts = storyboard_targets(seconds, rhythm)
    if mode in HOST_MODES:
        return (
            f"สร้างอย่างน้อย {shots} beats ตามคำพากย์ มีผู้เล่าเฉพาะเสียงใน cast ทุก beat ใช้ chars=[] และไม่ใช้ card "
            "ใช้ set id host เป็นภาพเคลื่อนไหวต้นแบบที่เตรียมไว้แล้วในช็อตแรกและบางจังหวะพักเท่านั้น "
            "ประกาศ host ใน sets ห้ามวางของหรือคิวใน host ห้ามใช้ host ติดกันหรือเกินครึ่งเรื่อง "
            f"สลับกับอย่างน้อย {sets-1} ฉากใหม่ที่ต่างกันจริง วาดสถานที่ ผลของการกระทำ และมุมมองผ่านตา "
            f"ใช้ props แยกอย่างน้อย {props} ชิ้นที่เกี่ยวข้องกับบท ทุกช็อตนอก host ต้องมี prop ขนาดใหญ่ตรงกลางภาพ "
            "ใช้ cue.prop เวลาขยับตามคำด้วย slide drop pop หรือ wiggle เปลี่ยนวัตถุหรือฉากทุกช็อต "
            "เล่าภาพตามเหตุ ผล และจุดพลิก ไม่สปอยล์ วลีซับสั้นไม่เกิน 22 ตัวอักษร"
        )
    if mode in RIGS:
        cast = (
            ("ใช้ตัวละครกล่องกระดาษที่เตรียมไว้แล้ว ตัวเอกเป็นกล่องสีส้ม ตัวรองเป็นกล่องแบบเดียวกันติดดอกไม้ กำหนดตัวเอกก่อนใน cast "
             "ตัวละครเป็นผู้ใหญ่ในเรื่อง เล่าผ่านสีหน้าและท่าทางเท่านั้น ไม่แสดงกิจกรรมทางเพศหรือภาพเปลือย รวมไม่เกินสองตัว "
             if mode == BOX else "ใช้ผู้เล่าผู้ใหญ่ชายเสื้อน้ำเงินและตัวละครสมทบผู้ใหญ่ตามเรื่อง รวมไม่เกินสองคน ")
            + "วางคนเดียว x=.5 หรือคู่ x=.25 และ .75 รักษาฝั่งเดิม ใช้ close.who ระบุผู้พูดหรือคนรับมุก "
            "ระบุ pose เป็น rest, think, point, shrug, heart, hold หรือ give และ face เป็น smile, sorry, shock, dry, ask, think หรือ neutral "
            "ใช้ pose hold กับ props หนึ่งชิ้นเมื่อต้องหยิบ ใช้ give คู่กับคนรับและ props หนึ่งชิ้นเมื่อส่งของ "
            "ใช้ cue.prop และ anim slide, drop, pop หรือ wiggle เมื่อต้องขยับตรงคำ "
            "ช็อตแทรกใช้ chars=[] และ props ที่นิยามไว้ เช่น มุมใกล้ของในมือก่อนตัดกลับไปดูสีหน้า "
            "สลับการกระทำกับภาพแทรกทั้งต้นกลางท้าย ห้ามใช้ card ให้เล่าข้อมูลผ่านอุปกรณ์และวลีซับสั้นไม่เกิน 22 ตัวอักษร "
            "ให้ฉากมีรายละเอียดแวดล้อมชัด ระบุแหล่งแสงและระยะภาพใน look ใช้ id เดิมเมื่อกลับมาที่เดิม "
        )
    return cast + (
        f"วาง storyboard ก่อนวาด แบ่งเป็น {shots}–{round(shots*1.45)} beats ตามการกระทำ รวมภาพแทรก ไม่รวมการ์ดจบ "
        f"ใช้ {sets}–6 ฉากและอุปกรณ์ที่แยกขยับได้ {props}–8 ชิ้นจากเรื่องจริง หมุนเวียนใช้ของเดิมโดยเปลี่ยนสถานะ "
        f"แทรกอย่างน้อย {inserts} ช็อตกระจายทั้งเรื่อง ใช้ chars=[] และ prop, card หรือกราฟิกที่เล่าแทนคำได้ "
        "แยกฉากหลัง ตัวละคร และอุปกรณ์ อย่าวาดของที่ต้องขยับติดลงในฉาก "
        "จัดเป็นเหตุการณ์ → ภาพแทรกตอนลงมือ → ผล → ปฏิกิริยา ตอนเฉลยอย่าขึ้นภาพหรือซับเฉลยก่อนคำพากย์ "
        "ห้ามใช้ close แทนการขยับ อย่าใช้ผังคนและอุปกรณ์ชุดเดิมติดกันสามช็อต "
        "ออกแบบภาพทีละวลีตามความหมาย หนึ่งเรื่องต่อเนื่องเปลี่ยนสิ่งที่คนดูเห็นได้โดยไม่ย้ายสถานที่จริง "
        "เลือก sets ที่ต่างกันจริง เช่น ภาพกว้างสถานที่จริง ภาพมุมมองผ่านตา ฉากแทรกวัตถุเต็มจอ และฉากกราฟิกเฉลย "
        "ระบุขนาดภาพ มุมมอง แสง และจุดเด่นใน look ของแต่ละ set ไม่ฝังตัวละครหลักหรือข้อความในฉาก "
        "เร็วขึ้นเมื่อทดลองซ้ำ ช็อตสั้น 1–2 วินาทีสำหรับผลลัพธ์แล้วกลับมาดูปฏิกิริยา "
        "เมื่อพูดถึงสิ่งของหรือการลงมือ ให้สลับไปอินเสิร์ต chars=[] พร้อม prop ชิ้นใหญ่แบบเดี่ยว "
        "เมื่อพูดซ้ำให้กลับมุมเดิมพร้อมสถานะใหม่ ห้ามค้างสองคนฉากเดิมทุก beat "
        "ภาพเปลี่ยนตรงคำด้วย cue.at และ word เช่น เวลาเดินให้ขึ้นนาฬิกา ยื่นมือถือให้เห็นจอ ประโยคเฉลยให้ pop คำจากบท "
        "ใช้ prop ที่ตรงเรื่องอย่างน้อยสองจุด ใช้ข้อมูลที่มีจริงเท่านั้น "
        "เปลี่ยนมุมมองด้วยภาพ set และระยะ ไม่อาศัยซูมอย่างเดียว ให้ช่วงท้ายย้อนภาพเปิดโดยเปลี่ยนการกระทำ "
    )


def blocking_issues(plan, mode, seconds=None, rhythm="brisk"):
    """Reject storyboard faults that would make a whole clip unusable before TTS."""
    if mode not in RIGS | HOST_MODES:
        return []
    sets = {s.id for s in plan.sets}
    people = {c.id for c in plan.cast}
    props = {p.id for p in plan.props}
    backgrounds, inserts, appearances = set(), set(), set()
    problems = set()
    layouts = []
    for i, beat in enumerate(plan.beats):
        backgrounds.add(beat.set)
        cast = {c.who for c in beat.chars}
        appearances.update(cast)
        items = {p.id for p in beat.props}
        for q in beat.cues:
            if q.at >= len(beat.phrases) or (q.who and q.who not in cast):
                problems.add("แก้คิวให้ตรงลำดับวลีเริ่มที่ 0 และใช้คนที่อยู่ในช็อต")
            if q.t == "prop" and q.prop:
                items.add(q.prop.id)
        if not items <= props or not cast <= people or beat.set not in sets:
            problems.add("ใช้เฉพาะรหัสฉาก คน และของที่ประกาศในแผน")
        if len(cast) > 2 or beat.card:
            problems.add("ใช้คนไม่เกินสองคนต่อช็อต เปลี่ยนการ์ดเป็นภาพแทรกวัตถุ")
        if not cast and items:
            inserts.add(i)
        layouts.append((beat.set, cast, items))
        if mode in HOST_MODES:
            if cast or (beat.set == "host" and (items or beat.cues)) or (beat.set != "host" and not items):
                problems.add("ใช้ host เป็นช่วงคั่นเท่านั้น ทุกฉากแทรกต้องมีวัตถุตรงบท ไม่ใส่ตัวละคร")
        elif not cast and not items:
            problems.add("ทุกช็อตต้องมีตัวละครหรือภาพแทรก")
    if mode in HOST_MODES:
        names = [b.set for b in plan.beats]
        if not names or names[0] != "host" or names.count("host")*2 > len(names) or any(
                a == b == "host" for a,b in zip(names, names[1:])):
            problems.add("เริ่มด้วย host แล้วคั่นด้วยภาพเล่าเรื่อง ห้ามวน host ซ้ำ")
    elif not appearances or len(appearances) > 2:
        problems.add("ใช้ตัวละครหลักหนึ่งถึงสองตัว")
    if len(backgrounds) < 2 or not inserts:
        problems.add("ต้องมีอย่างน้อยสองฉาก และมีภาพแทรกที่ใช้ chars=[] กับ props จริง")
    if seconds is not None:
        shots, sets, props, cuts = storyboard_targets(seconds, rhythm)
        if len(layouts) < shots or len(backgrounds) < sets or len(inserts) < cuts:
            problems.add(f"ต้องมีอย่างน้อย {shots} ช็อต {sets} ฉาก {cuts} ภาพแทรก")
        if len(set().union(*(layout[2] for layout in layouts))) < min(3, props):
            problems.add("ใช้วัตถุที่ต่างกันตามบท หรือแสดงสถานะก่อนและหลังแยกชิ้น")
        if any(a == b == c for a,b,c in zip(layouts,layouts[1:],layouts[2:])):
            problems.add("ห้ามใช้ผังเดิมสามช็อตติดกัน")
        if any(len({row[0] for row in layouts[i:i+4]}) == 1 for i in range(len(layouts)-3)):
            problems.add("กระจายฉากแทรกให้ทั่วเรื่อง อย่าใช้ฉากเดิมติดกันสี่ช็อต")
    return sorted(problems)


def visual_issues(plan, mode, seconds=50, rhythm="brisk"):
    if mode in TEXT_MODES:
        return []
    beats = plan.beats
    shots, sets, props, inserts = storyboard_targets(seconds, rhythm)
    issues = []
    if len(beats) < shots:
        issues.append(f"มี {len(beats)} ช็อต แยกเป็นอย่างน้อย {shots} ช็อตตามคำพากย์โดยไม่เพิ่มบท")
    if len({b.set for b in beats}) < sets:
        issues.append(f"เปลี่ยนฉากและผังภาพให้หลากหลาย ใช้ชุดภาพต่างกันอย่างน้อย {sets} ชุด")
    objects = set()
    cutaways = actors = gesturing = 0
    layouts = []
    for b in beats:
        used = {p.id for p in b.props} | {q.prop.id for q in b.cues if q.t == "prop" and q.prop}
        objects.update(used)
        people = {c.who for c in b.chars} if mode != "Doc" else set()
        layouts.append((b.set, people, used, bool(b.card)))
        if people:
            actors += 1
            if any(q.who in people and q.t in ("pose", "head", "expr", "enter", "exit") for q in b.cues):
                gesturing += 1
        elif used or b.card or any(q.t in ("pop", "count", "stamp") for q in b.cues):
            cutaways += 1
    if len(objects) < props:
        issues.append(f"ใช้อุปกรณ์แยกชิ้นที่เข้ากับเนื้อหาอย่างน้อย {props} ชิ้น วางในช็อตด้วย props หรือ cue.prop")
    if cutaways < inserts:
        issues.append(f"มีภาพแทรก {cutaways} ช็อต ให้มีอย่างน้อย {inserts} ช็อตที่ใช้ chars=[] พร้อมวัตถุหรือกราฟิก")
    if gesturing * 2 < actors:
        issues.append("ตัวละครนิ่งเกินไป ใส่คิวเปลี่ยนท่า สีหน้า หรือขยับศีรษะตามบทอย่างน้อยครึ่งหนึ่งของช็อตที่มีคน")
    if any(a == b == c for a,b,c in zip(layouts, layouts[1:], layouts[2:])):
        issues.append("ผังภาพซ้ำสามช็อตติดกัน ให้เปลี่ยนคนในเฟรม แทรกการกระทำ แล้วตัดกลับมารับมุก")
    return issues


def add_reaction_cues(plan):
    """Give a static speaker a gesture on a question or a deliberate pause."""
    from triple_bot_app.motion_toon.plan_schema import Cue
    for beat in plan.beats:
        if not beat.chars or beat.card or any(q.t in ("pose", "head", "expr", "enter", "exit") for q in beat.cues):
            continue
        actors = {c.who: c for c in beat.chars}
        for i, phrase in enumerate(beat.phrases):
            speaker = next((q.who for q in beat.cues if q.at == i and q.t == "close" and q.who in actors), None)
            if not speaker and len(actors) == 1:
                speaker = beat.chars[0].who
            if not speaker or actors[speaker].pose != "neutral":
                continue
            if re.search(r"[?？]|ไหม|เหรอ|ทำไม|หรือเปล่า", phrase.say):
                pose = "think"
            elif re.search("หยุด|เดี๋ยวก่อน|รอก่อน", phrase.say):
                pose = "stop"
            elif re.search("ตกใจ|อ้าว|เฮ้ย", phrase.say):
                pose = "shock"
            else:
                continue
            beat.cues.append(Cue(at=i, t="pose", pose=pose, who=speaker))
            break


def prepare_visuals(plan, mode):
    if mode == "Story" or mode in RIGS:
        add_reaction_cues(plan)
    if mode == "Doc" or mode in TEXT_MODES:
        for beat in plan.beats:
            beat.chars = []
            beat.cues = [cue for cue in beat.cues if not cue.who and cue.t in
                         ('prop', 'pop', 'stamp', 'count', 'source', 'item')]


def insert_for(shot, lt):
    """Choose an object already placed by the plan, never an unrelated stock shot."""
    b = shot.beat
    if not b.chars or b.card or not shot.phrase_t:
        return None
    for index, phrase in enumerate(b.phrases):
        start = shot.phrase_t[index]
        end = shot.phrase_t[index + 1] if index + 1 < len(shot.phrase_t) else shot.length
        if not start <= lt < end or end - start < 1.05:
            continue
        props = [q for q in b.cues if q.t == "prop" and q.at == index and q.prop]
        if any(q.at == index and q.t in ("pop", "stamp", "count") for q in b.cues):
            return None
        word = ""
        if props:
            prop, word = props[0].prop.id, props[0].word
        elif "ครึ่งชั่วโมง" in phrase.say:
            prop = "@clock"
            word = "ครึ่งชั่วโมง"
        elif b.props:
            if re.search("วางมือถือ|เก็บมือถือ|วางโทรศัพท์", phrase.say):
                return None
            elif re.search("มือถือ|โทรศัพท์|ยื่นจอ|ไถจอ", phrase.say):
                prop = next((p.id for p in b.props if re.search("phone|mobile|screen", p.id, re.I)), None)
                word = "มือถือ" if "มือถือ" in phrase.say else "จอ"
            else:
                return None
        else:
            return None
        if not prop:
            return None
        offset = phrase.say.find(word) / max(1, len(phrase.say)) if word else .24
        duration = min(1.65, (end-start)*.68)
        cut = min(end-duration, start+max(0, offset)*(end-start))
        if cut <= lt < cut+duration:
            return prop, (lt-cut)/duration
    return None
