"""ตรวจ manifest ที่ได้จาก Triple School ก่อนใช้งาน — ไม่ผ่านแม้ข้อเดียว = ไม่สลับคลัง (ใช้ของเดิมต่อ)

กฎตรงกับ server/src/services/templateCatalog/schema.ts (ฝั่งที่ส่ง) แต่ตรวจซ้ำที่เครื่องลูกค้าเพราะ
ข้อมูลจากเครือข่ายเชื่อไม่ได้: schema, program, id ไม่ซ้ำ, checksum ของ payload, ภาพที่อ้างครบ
"""
import hashlib
import json
import re

SCHEMA_VERSION = 3          # รุ่นที่ client นี้ขอจาก Server (?schema=2)
SUPPORTED = (1, 2, 3)         # รุ่น 1 ยังรับ: Server ที่ยังไม่อัปเดต และ cache ที่ค้างในเครื่องหลังอัปเดตโปรแกรม
PROGRAMS = ("affiliate-link-post", "shopee-affiliate-auto", "shopee-to-facebook-ads-affiliate")
MAX_ITEMS = 500
MAX_ASSETS = 500
MAX_ASSET_BYTES = 5 * 1024 * 1024
TEMPLATE_ID = re.compile(r"^tpl_[a-f0-9]{12}$")
ASSET_ID = re.compile(r"^ast_[a-f0-9]{24}$")
SHA256 = re.compile(r"^[a-f0-9]{64}$")
HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
LEGACY_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")
ADS_FORMATS = ("square", "carousel", "video")

TEXT = {
    "affiliate-link-post": {"imagePrompt": 2000, "captionGuide": 600},
    "shopee-affiliate-auto": {"scene": 600, "presenter": 600, "motion": 600, "hook": 600,
                              "videoPrompt": 2000, "scriptGuide": 600, "captionGuide": 600},
    "shopee-to-facebook-ads-affiliate": {"description": 600, "captionPattern": 600},
}
EXTRA = {"shopee-to-facebook-ads-affiliate": {"palette", "angle", "formats", "directions"}}
# ฟิลด์ไม่บังคับ → รุ่นข้อมูลที่เริ่มมี (ตรงกับ FIELD_SINCE ใน schema.ts)
OPTIONAL = {"affiliate-link-post": {"albumScenes": 2, "photoFormat": 2}}
ALBUM_SCENE_COUNT = 3


class InvalidCatalog(ValueError):
    pass


def canonical(value):
    """JSON เรียง key แบบเดียวกับ canonicalJson ฝั่ง server (ไม่มีช่องว่าง ไม่ escape ภาษาไทย)"""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def checksum(payload):
    return "sha256:" + hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def _text(value, limit, where):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise InvalidCatalog(f"{where} ต้องเป็นข้อความไม่ว่าง ยาวไม่เกิน {limit}")


def _payload(program, payload, where, version):
    if not isinstance(payload, dict):
        raise InvalidCatalog(f"{where} ไม่ใช่ object")
    optional = {key for key, since in OPTIONAL.get(program, {}).items() if since <= version}
    if version >= 3:
        optional.add('video')
    allowed = set(TEXT[program]) | EXTRA.get(program, set()) | optional
    unknown = set(payload) - allowed
    if unknown:
        raise InvalidCatalog(f"{where} มีฟิลด์ที่โปรแกรมนี้ไม่รู้จัก: {sorted(unknown)}")
    for key, limit in TEXT[program].items():
        _text(payload.get(key), limit, f"{where}.{key}")
    if "video" in payload:
        video = payload["video"]
        if (not isinstance(video, dict) or set(video) != {"seconds", "exampleAssetId", "systemPrompt", "titleStyle", "wordingStyle"}
                or video["seconds"] != 30 or not ASSET_ID.fullmatch(str(video["exampleAssetId"]))):
            raise InvalidCatalog(f"{where}.video ไม่ถูกต้อง")
        for key, limit in (("systemPrompt", 24000), ("titleStyle", 2000), ("wordingStyle", 2000)):
            _text(video[key], limit, f"{where}.video.{key}")
    if "albumScenes" in payload:
        scenes = payload["albumScenes"]
        if not isinstance(scenes, list) or len(scenes) != ALBUM_SCENE_COUNT:
            raise InvalidCatalog(f"{where}.albumScenes ต้องมี {ALBUM_SCENE_COUNT} ข้อ")
        for i, scene in enumerate(scenes):
            _text(scene, 600, f"{where}.albumScenes[{i}]")
    if "photoFormat" in payload and (payload["photoFormat"] != "album" or "albumScenes" not in payload):
        raise InvalidCatalog(f"{where}.photoFormat ไม่ถูกต้อง")
    if program != "shopee-to-facebook-ads-affiliate":
        return
    palette = payload.get("palette")
    if not (isinstance(palette, list) and len(palette) == 2 and all(isinstance(c, str) and HEX_COLOR.match(c) for c in palette)):
        raise InvalidCatalog(f"{where}.palette ต้องเป็นสี HEX สองค่า")
    angle = payload.get("angle")
    if type(angle) is not int or not -30 <= angle <= 30:
        raise InvalidCatalog(f"{where}.angle ต้องเป็นจำนวนเต็ม -30..30")
    formats = payload.get("formats")
    if not (isinstance(formats, list) and formats and len(set(formats)) == len(formats) and all(f in ADS_FORMATS for f in formats)):
        raise InvalidCatalog(f"{where}.formats ไม่ถูกต้อง")
    directions = payload.get("directions")
    if not isinstance(directions, dict) or set(directions) != set(formats):
        raise InvalidCatalog(f"{where}.directions ต้องมีคำแนะนำครบทุกรูปแบบที่เปิด")
    for f in formats:
        _text(directions[f], 600, f"{where}.directions.{f}")


def manifest(data, program):
    """คืน manifest เดิมเมื่อผ่าน — โยน InvalidCatalog พร้อมเหตุผลภาษาไทยเมื่อไม่ผ่าน"""
    if program not in PROGRAMS:
        raise InvalidCatalog(f"ไม่รู้จักโปรแกรม {program}")
    if not isinstance(data, dict):
        raise InvalidCatalog("คลังที่ได้รับไม่ใช่ JSON object")
    version = data.get("schemaVersion")
    if type(version) is not int:
        raise InvalidCatalog("ไม่มี schemaVersion")
    if version > SCHEMA_VERSION:
        raise InvalidCatalog(f"คลังรุ่น {version} ใหม่กว่าโปรแกรมนี้ อัปเดตโปรแกรมก่อน")
    if version not in SUPPORTED:
        raise InvalidCatalog(f"ไม่รองรับคลังรุ่น {version}")
    if data.get("program") != program:
        raise InvalidCatalog("คลังที่ได้รับเป็นของโปรแกรมอื่น")
    if data.get("mode") not in ("on", "off"):
        raise InvalidCatalog("mode ไม่ถูกต้อง")
    if type(data.get("releaseId")) is not int or data["releaseId"] < 0:
        raise InvalidCatalog("releaseId ไม่ถูกต้อง")
    items, assets = data.get("items"), data.get("assets")
    if not isinstance(items, list) or not isinstance(assets, list):
        raise InvalidCatalog("คลังไม่ครบ (ไม่มี items หรือ assets)")
    if len(items) > MAX_ITEMS or len(assets) > MAX_ASSETS:
        raise InvalidCatalog("รายการหรือภาพมากเกินกำหนด")
    asset_ids = {}
    prefix = f"/api/template-center/v1/catalog/{program}/assets/"
    for i, a in enumerate(assets):
        where = f"assets[{i}]"
        if not isinstance(a, dict) or not ASSET_ID.match(str(a.get("assetId"))) or not SHA256.match(str(a.get("sha256"))):
            raise InvalidCatalog(f"{where} ไม่ถูกต้อง")
        if a.get("mime") != "image/jpeg" or type(a.get("bytes")) is not int or not 0 < a["bytes"] <= MAX_ASSET_BYTES:
            raise InvalidCatalog(f"{where} ต้องเป็น JPEG ไม่เกิน 5 MB")
        if a.get("path") != prefix + a["assetId"]:
            raise InvalidCatalog(f"{where}.path ไม่ใช่ที่อยู่ของคลังโปรแกรมนี้")
        if a["assetId"] in asset_ids:
            raise InvalidCatalog(f"{where} ซ้ำ")
        asset_ids[a["assetId"]] = a
    seen = set()
    for i, item in enumerate(items):
        where = f"items[{i}]"
        if not isinstance(item, dict) or not TEMPLATE_ID.match(str(item.get("id"))):
            raise InvalidCatalog(f"{where}.id ไม่ถูกต้อง")
        if item["id"] in seen:
            raise InvalidCatalog(f"{where}.id ซ้ำ ({item['id']})")
        seen.add(item["id"])
        if type(item.get("revision")) is not int or item["revision"] < 1:
            raise InvalidCatalog(f"{where}.revision ไม่ถูกต้อง")
        _text(item.get("name"), 80, f"{where}.name")
        _text(item.get("category"), 60, f"{where}.category")
        if type(item.get("sortOrder")) is not int:
            raise InvalidCatalog(f"{where}.sortOrder ไม่ถูกต้อง")
        legacy = item.get("legacyIds")
        if not isinstance(legacy, list) or not all(isinstance(x, str) and LEGACY_ID.match(x) for x in legacy):
            raise InvalidCatalog(f"{where}.legacyIds ไม่ถูกต้อง")
        _payload(program, item.get("payload"), f"{where}.payload", version)
        if item.get("checksum") != checksum(item["payload"]):
            raise InvalidCatalog(f"{where} checksum ไม่ตรงกับข้อมูล (ไฟล์อาจเสียระหว่างทาง)")
        preview = item.get("preview")
        if preview is not None:
            if not isinstance(preview, dict) or preview.get("assetId") not in asset_ids:
                raise InvalidCatalog(f"{where}.preview อ้างภาพที่ไม่มีในคลัง")
            if preview.get("sha256") != asset_ids[preview["assetId"]]["sha256"] or preview.get("kind") not in ("reference", "generated"):
                raise InvalidCatalog(f"{where}.preview ไม่ถูกต้อง")
    if data["mode"] == "off" and items:
        raise InvalidCatalog("คลังปิดอยู่แต่มีรายการ")
    return data


def is_jpeg(raw):
    return len(raw) > 3 and raw[:3] == b"\xff\xd8\xff"
