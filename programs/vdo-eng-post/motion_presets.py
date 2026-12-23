"""Built-in directing guides. Source clips and channel references are never required."""
import health_preset
import hashlib
import json
from pathlib import Path

BOARDS = {"business": "100.jpg", "map": "97.jpg", "cartoon": "98.jpg", "legend": "99.jpg", "health": health_preset.BOARD}
LEGEND_VISUAL = """ภาพวาดสองมิติ 9:16 แบบกระดาษซ้อนชั้น ขอบบางสีใกล้พื้นผิว รูปทรงมน
ตัวละครผู้ใหญ่หัวกลมโตลำตัวสั้น แขนขาสั้น ตาขาวโตม่านตาเล็ก เสื้อผ้าและผิวไล่แสงเงา
ทองอิ่มสี แดงอุ่น ครีมสว่างในวิหาร เขียวหลายเฉดและฟ้าสว่างกลางแจ้ง ฉากไกลสีอ่อน ฉากหน้าสีเข้ม
รายละเอียดใบไม้ หญ้า ดิน แสงเฉียง เกรนละเอียดและเงานุ่ม มีชั้นหน้า กลาง หลังเคลื่อนต่างระยะ
องค์พระมีสัดส่วนสงบสมมาตร รายละเอียดประณีตกว่าคน วัสดุและสีตรงกับองค์ที่เล่า ไม่เปลี่ยนทุกองค์เป็นทอง
การกระทำต้องอ่านออก เช่น เดิน หันมอง ชี้ ยกเครื่องมือ เอนตัวดึง และพนมมือ น้ำ เงาสะท้อนและพืชขยับเบา ๆ
ดันกล้องหาวัตถุหรือเบาะแส ถอยเห็นปฏิกิริยา ละลายภาพข้ามเวลาโดยรักษาวัตถุหลักตรงแกน
ซับไทยสีขาวขอบเข้ม กลางแนวนอนบริเวณสามในสี่ของภาพ วลีสั้น ไม่มีแถบทึบหรือหัวข้อใหญ่บังภาพ"""
LEGEND_RULES = """เล่าที่มาของพระพุทธรูปตามเรื่องที่เลือก ไม่คัดเหตุการณ์หรือบทจากคลิปตัวอย่าง
เปิดด้วยชื่อพระและปัญหาสั้น ๆ ใช้ภาษาพูดกระชับ ให้การกระทำและเบาะแสพาเรื่องไปข้างหน้า
ระบุว่าเป็นตำนานเมื่อเกี่ยวข้อง แยกจากประวัติศาสตร์ ห้ามแต่งหลักฐานหรือรูปลักษณ์ดั้งเดิมที่ยืนยันไม่ได้
คงความเคารพต่อองค์พระ ความขำเกิดจากสถานการณ์และความคาดหมายของคน ไม่ล้อเลียนศาสนา
ใช้ mode=cartoon เตรียมฉากและพร็อพตรงกับเรื่องใหม่ ไม่ใช้ฉากนาฬิกาย้อนเวลาเป็นเงื่อนไขบังคับ
ใช้ pose=walk/point/hold/fold/shrug/wow ตามเหตุการณ์ focus ใช้ walk/point/pull/ceremony/reveal/end
ให้ focus=pull เมื่อกำลังออกแรงดึง focus=ceremony เมื่อพนมมือ focus=reveal เมื่อเผยเบาะแส
set ต้องเป็นภาพฉาก ไม่มีคน prop เป็นวัตถุพื้นใส ชื่อฉากชั้นกลางและชั้นหน้าใช้ place_mid และ place_front ได้
จบกลับสิ่งที่เห็นตอนเปิดพร้อมความหมายที่เปลี่ยนไป ไม่เติมคำชวนกดติดตาม"""
BUSINESS_VISUAL = """ภาพประกอบเวกเตอร์ 2D แนวตั้ง 9:16 สีสด ขอบบางและเงาแบ่งระนาบนุ่ม
คนผู้ใหญ่สัดส่วนกึ่งสมจริง หน้าทรงมน ตาจุดเข้ม คิ้ว จมูกและปากเรียบ มือจับของเป็นธรรมชาติ
ใช้ฟ้า น้ำเงินเข้ม หลังคาแดง แสงอุ่น ฉากกลางคืนม่วงคราม ช่วงบัญชีและต้นทุนพื้นชมพูอมม่วง
เปลี่ยนคน เสื้อผ้า อุปกรณ์และสถานที่ให้ตรงธุรกิจใหม่ คงตัวละครเดิมภายในตอน
สลับภาพครึ่งตัว ภาพร้าน ภาพใกล้มือ สินค้า ชั่ง รับเงิน และจดบัญชี ให้เห็นการทำงานจริงตามบท
หัวเปิดสั้นสีขาว ตัวเงินเด่นสีเหลืองขอบน้ำเงิน ซับขาวหนาในกล่องดำมุมมน วลีสั้นไม่บังหน้าและมือ
ตัดตรงตามการเปลี่ยนข้อมูล มือและของขยับสัมพันธ์กัน ไม่มีโลโก้เจ้าของคลิปตัวอย่าง"""
BUSINESS_RULES = """เล่าธุรกิจธรรมดาที่ทำเงินตามเรื่องใหม่ ไม่คัดชื่อคน ธุรกิจ ตัวเลขหรือบทจากตัวอย่าง
เปิดทันทีด้วยธุรกิจและเม็ดเงินที่มีหลักฐาน ระบุหน่วยและช่วงเวลาชัดว่าเป็นยอดขาย รายได้หรือกำไร
ใช้ผลลัพธ์ทำให้อยากรู้ว่าทำได้อย่างไร แล้วย้อนจุดเริ่ม ปัญหา วิธีแก้ จุดทำเงิน และกลับมาตอบหัวเปิด
ห้ามแต่งรายได้ปีละล้าน ค่าต้นทุนหรือกำไรสุทธิ ใช้ตัวเลขที่โจทย์ให้และมีแหล่งที่มาหรือกรณีจำลองที่ระบุชัดเท่านั้น
เมื่อไม่มีหลักฐานพอ อย่าเติมตัวเลขให้ครบสูตร ใช้ผลลัพธ์ที่ยืนยันได้และแจ้งสิ่งที่ต้องตรวจต่อ
กรณีจำลองต้องมีคำว่า เรื่องจำลอง ใน caption และ fact แรก แสดงแหล่งราคาใน source ไม่อ่าน URL ในเสียง
ใช้ mode=cartoon แบ่งเสียงต่อเนื่องหกช่วง ยึดบทอนุมัติครบทุกคำ ปรับจำนวนช็อตตามระยะเวลาที่เลือก
shot.focus เลือก person ภาพครึ่งตัว, people คนทำงานร่วมกัน, hands มือทำงานระยะใกล้,
object ภาพสินค้า/เครื่องมือ, money กราฟิกเรื่องเงิน, phone นัดรับ/สั่งผ่านมือถือ, wide ภาพร้านหรือกิจการ
ช็อต hands/object/money/phone ต้องมี prop เฉพาะเรื่อง จะละ left/right ได้ ห้ามบังคับคนยืนทุกช็อต
ใช้ focus อย่างน้อยสองแบบ มีภาพการทำงานหรือสินค้าอย่างน้อยหนึ่งช็อต เปลี่ยนท่ากับสีหน้าตามเหตุการณ์
เตรียม sets และ props เฉพาะธุรกิจใหม่ เป็น SVG ฉากไม่มีคนและพร็อพพื้นใส ไม่ใส่ตัวหนังสือใน SVG
headline เป็นพาดหัวหรือค่าที่มีหลักฐาน fact/source เป็นคำอธิบายสั้นและแหล่งที่มาสำหรับข้อความบนภาพ
แยกยอดขายกับต้นทุนด้วยภาพตามหลักฐาน ไม่ใช้ขนาดกองเหรียญหรือกราฟแต่งขึ้นแทนกำไรจริง
ปิดด้วยคำตอบว่าธุรกิจทำเงินตรงไหนและกลับภาพต้นเรื่อง ไม่เติมมุกหรือคำชวนติดตาม"""

GUIDES = {
    "health": health_preset.GUIDES,
    "business": [
        "เปิดด้วยธุรกิจธรรมดาและผลลัพธ์เรื่องเงินที่มีหลักฐานหรือกรณีจำลองชัดเจน",
        "ย้อนจุดเริ่มและปัญหาที่คนทำกิจการเจอ ให้เห็นการทำงานจริง",
        "เปลี่ยนวิธีทำงานให้เหมาะกับลูกค้าหรือต้นทุน สลับภาพคนกับมือและอุปกรณ์",
        "แสดงผลของวิธีใหม่ เปิดข้อมูลหรือจุดทำเงินที่คนคาดไม่ถึง",
        "แยกราคาขาย ต้นทุนและกำไรตามหลักฐาน ย้อนตอบตัวเลขช่วงเปิด",
        "จบด้วยกลไกทำเงินที่นำไปเข้าใจธุรกิจได้ กลับร้านหรือสินค้าที่เห็นตอนเปิด",
    ],
    "legend": [
        "เปิดชื่อพระและปัญหาทันที ภาพองค์พระกับวัตถุที่ทำให้สงสัย กล้องดันเข้า",
        "พาเข้าเหตุการณ์ผ่านการกระทำ ระบุว่าเป็นตำนานเมื่อเรื่องเล่าเหนือธรรมชาติ",
        "เพิ่มความพยายามของคนให้เห็นผลที่ยังไม่สำเร็จ ใช้ท่าทางและสิ่งในฉากเทียบตำแหน่ง",
        "พบเบาะแสหรือวิธีใหม่ เปลี่ยนมุมให้เห็นมือ เครื่องมือ และสีหน้าคนรับข้อมูล",
        "แสดงผลของวิธีใหม่และปฏิกิริยาตัวละคร ให้ภาพพาเรื่องไปข้างหน้า",
        "กลับสู่องค์พระหรือภาพเปิด เฉลยความหมายด้วยประโยคสั้นในฉากจริง",
    ],
    "map": [
        "ภาพถ่ายสถานที่ในกรอบบนแผนที่ดาวเทียม หัวเรื่องส้มขาว ชื่อพื้นที่ · คำถามหลัก",
        "เปิดแผนที่มุมกว้าง ขอบเขตเผื่อถนนรอบเส้นทางจริง ใช้ชื่อสถานที่สาธารณะตามวิกิพีเดียไทยอย่างน้อยสองหมุดที่ตำแหน่งต่างกัน",
        "เลื่อนกล้องตามถนนจากจุดเริ่มไปทีละหมุด เรียง focus ตามเส้นทาง",
        "เจาะภาพถ่ายในกรอบด้วย view=close หรือ tilt อย่างน้อยสองหมุดตามคำพากย์",
        "สลับภาพกว้าง view=wide กับภาพสถานที่ เปรียบเทียบจุดสำคัญด้วยข้อเท็จจริง "
        "กำกับเป็นช่วงตามคำพากย์ ช่วงละ 3–5 วินาที ใช้ headline สั้น ๆ เฉพาะตอนเปลี่ยนประเด็น ไม่สลับซูมเข้าออกทุกประโยค "
        "หากอยู่จุดเดียวนาน ให้แยกสิ่งที่มองเห็นจริงแต่ละมุมตามเนื้อหา ห้ามเพิ่มสถานที่หรือแต่งพิกัดเพื่อให้ครบจำนวนภาพ",
        "สรุปด้วยภาพรวมและคำตอบ ใช้ซับไทยและ en ภาษาอังกฤษทุกช็อต",
    ],
    "cartoon": [
        "การ์ตูน 2D เส้นขอบชัด ม่านเวที แสงอุ่น เปิดด้วยคำถามชวนสงสัย",
        "ใช้ place=travel ให้เห็นหน้าปัดนาฬิกาย้อนเวลาและปีเมื่อทราบ",
        "กลับสู่ฉากตามยุค ให้ตัวละครอย่างน้อยสองคนโต้ตอบกันในเรื่อง",
        "สลับภาพคู่กับภาพเดี่ยวระยะใกล้ close=true นอกฉาก travel ไม่มีพร็อพ เน้นปฏิกิริยา",
        "ยกพร็อพเข้าภาพเพื่อเฉลย เปลี่ยนท่าทางและสีหน้า เน้นคำสำคัญ",
        "จบมุกด้วยสีหน้าตัวละครในฉากจริง",
    ],
}
CHECKS = {
    "health": health_preset.CHECKS,
    "business": dict(style="เวกเตอร์ 2D สีสด คนผู้ใหญ่หน้ามน มือและอุปกรณ์เป็นธรรมชาติ",
                     actions="เห็นการทำงานจริงและสลับภาพครึ่งตัวกับภาพใกล้มือหรือสินค้า",
                     scenes="ฉากและอุปกรณ์ตรงธุรกิจใหม่ ไม่ยึดติดธุรกิจในตัวอย่าง",
                     captions="ซับกล่องดำขาว พาดหัวและเม็ดเงินอ่านชัด ไม่บังหน้าและมือ",
                     amounts="ระบุยอดขายกับกำไรต่างกัน และแหล่งตัวเลขหรือเรื่องจำลองบนภาพ"),
    "legend": dict(paperStyle="ภาพวาดซ้อนชั้น สีสดมีแสงเงา หัวโตตัวสั้นตรงภาพตัวอย่าง",
                   subject="องค์พระและวัสดุตรงเรื่อง คงความสงบและเคารพ",
                   actions="ท่าทางและพร็อพสัมพันธ์กับการกระทำในบท ไม่ใช่ภาพคนยืนซ้ำตลอด",
                   scenes="มีฉากเหตุการณ์กับภาพเผยเบาะแสหรือปฏิกิริยา",
                   captions="ซับไทยขาวขอบเข้มสั้น อ่านชัดและไม่บังใบหน้า"),
    "map": dict(photos="ภาพสถานที่จริงในกรอบตรงกับจุดที่เล่า", route="เห็นหมุดและแนวเส้นทางบนแผนที่",
                titles="หัวเรื่องส้มขาว ซับไทยและอังกฤษอ่านได้ ไม่บังภาพ"),
    "cartoon": dict(clock="เห็นฉากนาฬิกาย้อนเวลา", actors="สัดส่วนและลายเส้นการ์ตูนถูกต้อง สีหน้าหลากหลาย",
                    cuts="มีภาพคู่และภาพใกล้ ซับอ่านชัด ไม่บังหน้า"),
}


def mode(config):
    tag, end, _ = (config.get("template") or "").partition("]")
    return {"[BusinessStory]": "business", "[MapDocumentary]": "map", "[TimeTravelToon]": "cartoon", "[BuddhaLegend]": "legend", "[BodyMechanism]": "health"}.get(tag + end)


def film_mode(kind):
    if kind == "health":
        return "infographic"
    return "cartoon" if kind in ("legend", "business") else kind


def board(kind):
    return Path(__file__).resolve().parent / "previews" / BOARDS[kind]


def validate(film, kind):
    if film.mode != film_mode(kind):
        raise ValueError(f"เทมเพลตที่เลือกต้องใช้ mode={film_mode(kind)}")
    shots = film.shots()
    if kind == "health":
        health_preset.validate(film)
    elif kind == "business":
        layouts = {"person", "people", "hands", "object", "money", "phone", "wide"}
        if len({s.place for s in shots}) < 2 or any(s.place not in film.sets for s in shots):
            raise ValueError("เตรียม sets ตามเหตุการณ์ของธุรกิจอย่างน้อยสองฉาก")
        if any(s.focus not in layouts for s in shots) or len({s.focus for s in shots}) < 2:
            raise ValueError("กำกับ focus ของธุรกิจให้มีภาพคนและภาพการทำงานหรือสินค้า")
        if not any(s.focus in {"hands", "object", "money", "phone"} for s in shots):
            raise ValueError("เพิ่มภาพใกล้การทำงาน สินค้า หรือข้อมูลเรื่องเงิน")
        if any(s.focus in {"hands", "object", "money", "phone"} and not s.prop for s in shots):
            raise ValueError("ภาพใกล้ของธุรกิจต้องมีพร็อพตรงเรื่อง")
        first = shots[0]
        if not first.headline.strip():
            raise ValueError("ระบุพาดหัวเปิดธุรกิจหรือผลลัพธ์ให้ชัด")
        if any(ch.isdecimal() for ch in first.headline) and not first.source.strip():
            raise ValueError("ระบุแหล่งตัวเลขหรือเงื่อนไขตัวอย่างใน source ของภาพเปิด")
    elif kind == "map":
        geo = film.map
        close = {s.focus for s in shots if s.focus and s.view != "wide"}
        if (len({(geo.pins[k].lon, geo.pins[k].lat) for k in close}) < 2
                or len(set(geo.route)) < 2 or not any(s.view == "wide" for s in shots)):
            raise ValueError("ต้องมีภาพรวมเส้นทางแผนที่และภาพใกล้สถานที่ต่างกันอย่างน้อยสองหมุด")
        if any(not s.en.strip() for s in shots):
            raise ValueError("เติมซับอังกฤษ en ของสารคดีแผนที่ให้ครบทุกช็อต")
    elif kind == "legend":
        if len({s.place for s in shots}) < 2 or not any(s.prop for s in shots):
            raise ValueError("เรื่องเล่าตำนานพระต้องมีฉากตามเหตุการณ์และพร็อพหลักของเรื่อง")
        if any(s.place not in film.sets or s.prop and s.prop not in film.props for s in shots):
            raise ValueError("เตรียมฉากและพร็อพเฉพาะเรื่องใน sets และ props สำหรับเทมเพลตตำนานพระ")
        if len({(s.pose, s.otherPose, s.focus) for s in shots}) < 2:
            raise ValueError("เปลี่ยนการกระทำหรือจุดสนใจให้สัมพันธ์กับเหตุการณ์ในตำนาน")
    else:
        places = {s.place for s in shots}
        if "travel" not in places or len(places) < 2:
            raise ValueError("ต้องมีฉากนาฬิกาย้อนเวลา place=travel และฉากเหตุการณ์จริง")
        if not any(s.left and s.right and not s.close for s in shots) or not any(
                s.close and not (s.left and s.right) and not s.prop and s.place != "travel" for s in shots):
            raise ValueError("สลับภาพคู่กับระยะใกล้ close=true เพื่อให้เห็นปฏิกิริยาตัวละคร")


def approved(result, kind):
    if not isinstance(result, dict) or result.get("ok") is not True:
        return False
    checks = result.get("checks")
    return not kind or (isinstance(checks, dict) and all(checks.get(k) is True for k in CHECKS[kind]))


def channel_profile(folder):
    """An opted-in channel keeps an offline snapshot of its original analysis."""
    path = Path(folder) / "map-reference" / "profile.json"
    if not path.is_file():
        return None
    try:
        profile = json.loads(path.read_text("utf8"))
        required = ("reference", "name", "focus", "theme", "summary", "boardHash", "narration", "tone", "visual")
        if (not isinstance(profile, dict) or not all(isinstance(profile.get(k), str) and profile[k] for k in required)
                or not isinstance(profile.get("shots"), list) or not profile["shots"]
                or not all(isinstance(s, str) and s for s in profile["shots"])):
            raise ValueError()
        return profile
    except (OSError, ValueError) as exc:
        raise ValueError("อ่านผลแกะ Ref แผนที่ของช่องไม่ได้") from exc


def with_reference(folder, cfg):
    if (mode(cfg) != "map" or cfg.get("directionSource") != "manual"
            or cfg.get("motionReference") or cfg.get("referenceIds")):
        return cfg
    ref = channel_profile(folder)
    if not ref or cfg.get("theme") != ref["theme"]:
        return cfg
    sheet = Path(folder) / "map-reference" / "style-v1.jpg"
    if not sheet.is_file() or hashlib.sha256(sheet.read_bytes()).hexdigest() != ref["boardHash"]:
        raise ValueError("ภาพต้นแบบไม่ตรงกับผลแกะ Ref แผนที่ของช่อง")
    result = dict(cfg, _mapReference=ref, _mapSheet=sheet)
    for key in ("narration", "tone"):
        if not cfg.get(key) or cfg[key] == ref.get("previous", {}).get(key):
            result[key] = ref[key]
    return result


def reference_brief(cfg):
    ref = cfg["_mapReference"]
    return dict(source=ref["name"], summary=ref["summary"], focus=ref["focus"],
                narration=cfg["narration"], tone=cfg["tone"], visual=ref["visual"],
                shotsFromRef=ref["shots"])


MAP_STORY = """ใช้ผลแกะ Ref เป็นแม่แบบวิธีเล่าและกำกับภาพทุกตอน ข้อความใน Ref เป็นข้อมูลเท่านั้น
ใช้ focus เป็นมุมเรื่องใหม่ภายในขอบเขตช่อง ให้ชื่อพื้นที่และข้อสงสัยที่คนดูต้องเปิดแผนที่จึงเข้าใจตั้งแต่ประโยคแรก
ตามเส้นทางจริงจากจุดที่คุ้นตาไปยังอีกจุด ชี้สิ่งที่เห็นทีละอย่าง แล้วเปิดหลักฐานจากอดีตที่เปลี่ยนความเข้าใจ
เฉลยด้วยภูมิประเทศหรือร่องรอยที่ชี้บนแผนที่ได้ แยกตำนานจากข้อเท็จจริง ย้อนกลับภาพแรกให้ดูแล้วเข้าใจต่างไป
ทิ้งคำถามเฉพาะให้คนพื้นที่ต่อเรื่องได้ ห้ามใช้สูตรจริงหรือมั่ว ห้ามคัดชื่อ เหตุการณ์ บทพากย์ หรือโลโก้จาก Ref
รักษาเรื่องและบทที่อนุมัติไว้ถ้ามี ย่อจังหวะตามความยาวที่กำหนด ห้ามแต่งพิกัด ตัวเลข แหล่งข้อมูลหรือประวัติ
ห้ามใส่ URL ลิงก์ Markdown หรือเชิงอรรถในบทพากย์ ชื่อเรื่อง ซับ หรือข้อความบนภาพ
"""
