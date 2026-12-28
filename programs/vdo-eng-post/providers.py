import json
import re
import motion_presets
import asyncio
import base64
import ctypes as ct
import os
import shared_facebook
import chat_agent
import kie_reference
import hashlib
from contextlib import ExitStack
import reference_style
import tempfile
import time
import core
import facebook_accounts
import sys
from pathlib import Path
from urllib.parse import quote as url_quote, urlsplit

import httpx

HERE = Path(__file__).resolve().parent
override = HERE / "triple-viral-app.local.txt"
default_app = HERE.parent.parent.parent / "trippleviral/app"
if (HERE / "runtime/app").is_dir():
    default_app = HERE / "runtime/app"
app_path = os.getenv("TRIPLE_VIRAL_APP") or (
    override.read_text(encoding="utf-8-sig").strip() if override.is_file() else str(default_app))
sys.path.insert(0, app_path)
from triple_bot_app.kie import KieClient


SOCIAL = "https://api.upload-post.com/api"
PLATFORMS = ("facebook", "instagram", "tiktok", "youtube")


class Blob(ct.Structure):
    _fields_ = [("size", ct.c_uint32), ("ptr", ct.c_void_p)]


def secret(value, decrypt=False):
    """Only the signed-in user can open it: Windows DPAPI, or the Mac's Keychain (mac_secrets.py)."""
    if sys.platform == "darwin":
        import mac_secrets
        return mac_secrets.decrypt(value) if decrypt else mac_secrets.encrypt(value)
    raw = base64.b64decode(value) if decrypt else value.encode()
    buf = ct.create_string_buffer(raw)
    src, dst = Blob(len(raw), ct.addressof(buf)), Blob()
    lib = ct.windll.crypt32
    fn = lib.CryptUnprotectData if decrypt else lib.CryptProtectData
    if not fn(ct.byref(src), None, None, None, None, 1, ct.byref(dst)):
        raise ValueError("เปิดคีย์ไม่ได้ กรุณาใส่คีย์ใหม่")
    try:
        result = ct.string_at(dst.ptr, dst.size)
        return result.decode() if decrypt else base64.b64encode(result).decode()
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(dst.ptr))


def estimate(seconds):
    from voice_jobs import estimate as voice_estimate
    return voice_estimate(seconds)


async def balance(key):
    return float(await KieClient(key).get_credits())


def facebook_browser():
    from triple_bot_app.launcher import find_chrome

    chrome = find_chrome()
    if not chrome:
        raise ValueError("กรุณาติดตั้ง Google Chrome ก่อนเชื่อม Facebook")
    return chrome


def facebook_client(folder):
    from triple_bot_app.facebook_cdp import FacebookCdpPublish

    return FacebookCdpPublish(str(facebook_browser()), folder / "facebook-cdp")


async def facebook_pages(folder, person):
    profile = folder / "facebook-chrome"
    if not (profile / "Default").exists() or not person.strip():
        raise ValueError("เข้าสู่ระบบ Facebook ก่อนค้นหาเพจ")
    driver = facebook_client(folder)
    data = await driver.discover_targets(kind="page", persist_profile=profile, person_name=person)
    pages = [{"id": str(p["id"]), "name": p["name"]} for p in data.get("pages", [])
             if str(p.get("id", "")).isdigit() and p.get("name")]
    if not pages:
        raise ValueError("ไม่พบเพจ กรุณาตรวจบัญชีและสิทธิ์จัดการเพจ")
    return pages


class UnconfirmedPost(ValueError):
    """A safe explanation for the operator. Never automatically replay a submission."""


def unconfirmed(data, task):
    hint = str(data.get("note", "")).lower()
    if data.get("held") or any(s in hint for s in ("ตรวจสอบวิดีโอ", "ตรวจลิขสิทธิ์", "กำลังตรวจ", "processing", "copyright")):
        reason = "Facebook กำลังตรวจวิดีโอ รอผลตรวจ"
    elif any(s in hint for s in ("เจ้าของ", "ไม่ตรง", "owner", "wrong page")):
        reason = "ยืนยันเจ้าของโพสต์ไม่ได้ ตรวจบัญชีและเพจที่เลือก"
    elif "ปุ่ม" in hint or "button" in hint:
        reason = "ไม่พบปุ่มเผยแพร่ ตรวจหน้าสร้างโพสต์ใน Chrome"
    else:
        reason = {"identity": "สลับเพจไม่สำเร็จ ตรวจสิทธิ์บัญชี", "composer": "ตรวจหน้าสร้างโพสต์ใน Chrome",
                  "upload": "ยังยืนยันการอัปโหลดไม่ได้", "attach": "ตรวจไฟล์ที่แนบ",
                  "caption": "ตรวจแคปชันในหน้าสร้างโพสต์"}.get(task.get("publishStage"), "Facebook ยังไม่ยืนยันโพสต์")
    return UnconfirmedPost(reason + " · ตรวจโพสต์บนเพจก่อนส่งซ้ำ")


async def facebook_publish(folder, config, task):
    account = config.get("facebook_account", "") or ("existing" if config.get("shared") else "")
    async with facebook_accounts.lock(account, folder.name):
        profile = facebook_accounts.folder(folder.parent, account, folder.name)
        proof = {}

        async def confirmed(post_id, url):
            # Facebook confirms before Chrome restores the personal profile. Do not
            # lose a published post to an error during that separate cleanup.
            proof.update(postId=post_id, url=url, sentAt=task["sentAt"], page=config["facebook_page"],
                         resultAt=time.time())
            core.write(folder / "receipts" / (task["id"] + ".json"), proof)

        async def progress(message):
            for hint, stage in (("สลับไปโพสต์", "identity"), ("เปิดหน้าสร้าง", "composer"),
                                ("แนบคลิป", "attach"), ("อัปโหลด", "upload"), ("แคปชัน", "caption"),
                                ("กดเผยแพร่", "submit"), ("จับรหัส", "verify"), ("ยืนยันโพสต์", "verify")):
                if hint in message:
                    task["publishStage"] = stage
                    break

        try:
            data = await _facebook_publish(profile, config, task, progress, confirmed)
        except Exception as exc:
            if not proof and task.get("publishStage") == "identity" and (
                    "ไม่พบตัวเลือกสลับไปเพจ" in str(exc) or "Facebook ยังไม่ได้สลับให้" in str(exc)):
                task["notSubmitted"] = True
                raise UnconfirmedPost("ยังไม่ได้โพสต์ · สลับเพจไม่สำเร็จ รีเฟรชเพจและตรวจสิทธิ์ก่อนลองอีกครั้ง") from None
            if not proof:
                raise unconfirmed({"note": str(exc)}, task) from None
            data = {}
        if proof:
            return confirmed_response(proof)
        if data.get("posted") and data.get("confirmed"):
            return {"results": {"facebook": {"success": True, "url": data.get("url")}}}
        if data.get("post_id"):
            task["facebookPostId"] = str(data["post_id"])
        raise unconfirmed(data, task)


def confirmed_response(proof):
    return {"results": {"facebook": {"success": True, "url": proof["url"]}},
            "facebookReceipt": proof}


def saved_facebook_post(folder, config, task):
    if config.get("method") != "chrome" or not task.get("sentAt") or not task.get("id"):
        return None
    try:
        proof = core.read(folder / "receipts" / (task["id"] + ".json"))
        if (isinstance(proof,dict) and proof.get("postId") and proof.get("page") == config.get("facebook_page")
                and proof.get("sentAt") == task["sentAt"] and proof.get("url")
                and isinstance(proof.get("resultAt"), (int,float))):
            return confirmed_response(proof)
    except (OSError, ValueError):
        pass
    return None


async def _facebook_publish(folder, config, task, progress, confirmed):
    from triple_bot_app.facebook_cdp import TARGET_PAGE

    page = config["facebook_page"]
    if config.get("shared"):
        return await asyncio.to_thread(shared_facebook.publish, folder, config, task,
                                       on_step=progress, on_posted=confirmed)
    driver = facebook_client(folder)
    try:
        return await driver.stage(
            Path(task["file"]), task.get("caption") or task["title"],
            target=TARGET_PAGE, target_id=page, switch_profile_id=page,
            owner_name=config["accounts"]["facebook"], person_name=config["facebook_person"],
            persist_profile=folder / "facebook-chrome", auto_post=True, on_step=progress, on_posted=confirmed,
        )
    finally:
        await driver.close_open()


async def reference_command(*args, timeout=120, cwd=None):
    process = await asyncio.create_subprocess_exec(
        *args, cwd=cwd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        return await asyncio.wait_for(process.wait(), timeout)
    except TimeoutError:
        raise ValueError("อ่านคลิปอ้างอิงนานเกินไป ลองอัปโหลด MP4") from None
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


def motion_cover(frames):
    from io import BytesIO
    from PIL import Image, ImageOps, ImageStat

    # Skip flat intro slates when a more useful frame is available.
    for path in frames:
        with Image.open(path) as image:
            cover = ImageOps.fit(image.convert("RGB"), (180, 320), Image.Resampling.LANCZOS)
        if ImageStat.Stat(cover.convert("L")).stddev[0] >= 12:
            break
    buffer = BytesIO()
    cover.save(buffer, "JPEG", quality=78, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


async def direct_mp4(url, target, limit):
    import ipaddress
    import socket

    link = httpx.URL(url)
    host = link.raw_host.decode("ascii")
    try:
        async with asyncio.timeout(90):
            addresses = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            address = ipaddress.ip_address(addresses[0][4][0])
            if not address.is_global or address.is_multicast:
                raise ValueError("ใช้ลิงก์ MP4 สาธารณะ")
            # Pin the validated IP while keeping TLS verification against the original host.
            async with httpx.AsyncClient(trust_env=False, timeout=25) as client:
                async with client.stream("GET", link.copy_with(host=str(address)),
                                         headers={"Host": host}, extensions={"sni_hostname": host}) as response:
                    response.raise_for_status()
                    with target.open("wb") as output:
                        async for chunk in response.aiter_raw(65536):
                            if output.tell() + len(chunk) > limit:
                                raise ValueError("เลือกไฟล์ MP4 ไม่เกิน 80 MB")
                            output.write(chunk)
    except (OSError, httpx.HTTPError) as exc:
        raise ValueError("ดาวน์โหลดคลิปไม่ได้ ลองอัปโหลด MP4") from exc
    return target


_analyses = {}


async def analyze(api_key, url, video, field="template", reference="", refresh=False):
    from shutil import which
    import ref_flow

    if not api_key:
        raise ValueError("กรอก KIE API Key ก่อนแกะคลิปด้วย GPT 6.3 Astra")

    limit = 80 * 1024 * 1024
    with ExitStack() as cleanup:
        folder = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="vdo-reference-")))
        source = None
        if reference:
            from shutil import copyfile
            source = folder / "reference.mp4"
            copyfile(reference_style.source_for(reference), source)
        elif video:
            data = await video.read(limit + 1)
            if len(data) > limit:
                raise ValueError("เลือกไฟล์ MP4 ไม่เกิน 80 MB")
            source = folder / "reference.mp4"
            source.write_bytes(data)
        else:
            link = urlsplit(url)
            if link.scheme != "https" or not link.hostname or link.username or link.password or link.port not in (None, 443):
                raise ValueError("ใช้ลิงก์ HTTPS ของวิดีโอที่เปิดดูได้")
            # Use the site's extractor only. The generic extractor can follow arbitrary URLs.
            sites = ("facebook.com", "fb.watch", "instagram.com", "tiktok.com", "youtube.com", "youtu.be")
            if sys.platform == "darwin":
                # The yt-dlp script pip makes names this folder, so it breaks when the customer moves the program.
                downloader = [sys.executable, "-m", "yt_dlp"]
            else:
                found = which("yt-dlp", path=str(Path(sys.executable).parent)) or which("yt-dlp")
                downloader = [found] if found else None
            if link.path.lower().endswith(".mp4"):
                source = await direct_mp4(url, folder / "reference.mp4", limit)
            elif downloader and any(link.hostname == site or link.hostname.endswith("." + site) for site in sites):
                await reference_command(*downloader, "--ignore-config", "--use-extractors",
                    "Facebook.*,Instagram.*,TikTok.*,Youtube.*", "--no-playlist", "--no-cache-dir",
                    "--max-filesize", "80M", "-f", "b[ext=mp4][height<=720]/b[ext=mp4]",
                    "-o", str(folder / "reference.mp4"), "--", url)
                downloaded = folder / "reference.mp4"
                if downloaded.is_file() and downloaded.stat().st_size <= limit:
                    source = downloaded
        if not source:
            raise ValueError("อ่านคลิปไม่ได้ ใช้ลิงก์สาธารณะจาก Facebook, Instagram, TikTok, YouTube หรืออัปโหลด MP4")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()[:32]
        if reference and digest != reference:
            raise ValueError("ไฟล์ในคลังเปลี่ยนไป กรุณาอัปโหลดใหม่")
        identity = (digest, field, hashlib.sha256(api_key.encode()).digest())
        if identity in _analyses:
            return await asyncio.shield(_analyses[identity])
        if field == "studio" and not refresh and (reference_style.history_root() / digest / "source.mp4").exists():
            saved = ref_flow.cached(digest)
            if saved:
                return saved

        # A disconnected browser must not discard the result of a paid request.
        resources = cleanup.pop_all()
        async def run():
            with resources:
                try:
                    return await _extract(api_key, source, field, reference, url, getattr(video, "filename", ""))
                finally:
                    _analyses.pop(identity, None)

        job = _analyses[identity] = asyncio.create_task(run())
        job.add_done_callback(lambda result: None if result.cancelled() else result.exception())
        return await asyncio.shield(job)


async def _extract(api_key, source, field, reference, url, filename):
    import ref_flow
    try:
        frames, sheets, brief, speech = await reference_style.evidence(source, field, reference_command)
    except FileNotFoundError:
        raise ValueError("อ่านคลิปไม่ได้ ตรวจการติดตั้ง FFmpeg และ ffprobe") from None
    thumbnail = motion_cover(frames)
    key = reference or reference_style.archive(source, url, filename, thumbnail)
    if field == "studio":
        return await ref_flow.analyze(key, frames, sheets, brief, speech, api_key=api_key)
    cover = thumbnail if field == "template" else None
    result = await kie_reference.ask_json(reference_style.instructions(field), brief, sheets, api_key=api_key)
    response = reference_style.response(result, cover, speech)
    reference_style.save_analysis(key, field, response)
    response["reference"] = key
    return response


async def write(_key, system, prompt):
    return await chat_agent.ask(system, prompt)


async def suggest_directions(body, *, api_key=None):
    idea = str(body.get("idea", "")).strip()[:1200]
    ids = [] if idea else body.get("references", [])
    if not idea and not ids:
        raise ValueError("พิมพ์ไอเดียหรือเลือกคลิปก่อน")
    if not isinstance(ids, list) or len(ids) > 5:
        raise ValueError("เลือกได้สูงสุด 5 คลิป")
    rows = {row["id"]: row for row in reference_style.history() if row.get("theme")} if ids else {}
    if any(key not in rows for key in ids):
        raise ValueError("เลือกคลิปที่แกะเนื้อเรื่องแล้ว")
    previous = body.get("previous", [])
    previous = [n[:300] for n in previous if isinstance(n, str)] if isinstance(previous, list) else []
    if idea:
        brief = json.dumps({"ไอเดีย": idea, "โทนภาษา": str(body.get("tone") or "")[:1200]}, ensure_ascii=False)
        if body.get("more") and previous:
            brief += "\nเสนอ 10 คอนเซปต์ใหม่ ห้ามใช้ชื่อเดิม " + json.dumps(previous, ensure_ascii=False)
        # The initial request remains focused on the user's idea.
        for attempt in range(2):
            try:
                result = await chat_agent.ask_json(reference_style.TYPED_IDEAS, brief)
            except chat_agent.ThreadInUse:
                return reference_style.queue_job("ideas", brief, [], None, False, idea=idea, previous=previous)
            try:
                return {"directions": reference_style.direction_batch(result, previous)}
            except ValueError as exc:
                if attempt:
                    raise
                brief += f"\n{exc} คิดใหม่ให้ครบ 10 คอนเซปต์ ส่ง concepts และ angles ตามโครงที่กำหนด ห้ามใช้ชื่อซ้ำกับ " + json.dumps(previous, ensure_ascii=False)

    import ref_flow
    brief = ref_flow.idea_references(ids)
    brief += "\n".join(rows[key]["theme"].split("\n\nวิธีเล่า")[0][:1800] for key in ids)
    brief += "\nแนวทางเดิมและข้อเสนอที่ไม่ต้องซ้ำ: " + str(body.get("context", ""))[:3500]
    if previous:
        brief += "\nเสนอ 10 แนวใหม่ ห้ามใช้ชื่อเดิม " + json.dumps(previous, ensure_ascii=False)
    for attempt in range(2):
        try:
            result = await story_request(api_key, dict(directionSource="clip", referenceIds=ids),
                                         reference_style.IDEAS, brief)
        except chat_agent.ThreadInUse:
            return reference_style.queue_job("ideas", brief, [], None, False, previous=previous)
        try:
            return {"directions": reference_style.choices(result, previous, count=10)}
        except ValueError as exc:
            if attempt:
                raise
            brief += f"\n{exc} เสนอใหม่ให้ครบ 10 แนวที่ไม่ซ้ำ"


def episode_slots(config, count):
    selected = config.get("selectedDirections") or [config["theme"]]
    cards = {r.get("name", "") + " · " + r.get("scope", ""): r for r in config.get("directions", [])}
    offset = config.get("directionOffset", 0)
    for index in range(offset, offset + count):
        cycle, slot = divmod(index, len(selected))
        direction = selected[slot]
        angles = cards.get(direction, {}).get("angles", "").split("|")
        yield direction, angles[cycle % len(angles)]


def episode_key(text):
    return "".join(c for c in text.casefold() if c.isalnum() or "\u0e31" <= c <= "\u0e4e")


class EpisodeHistory:
    def __init__(self, tasks, previous=()):
        self.titles = {episode_key(title) for title in previous}
        self.stories = set()
        self.recent = []
        for task in tasks:
            if task.get("editor", {}).get("mode") != "draft":
                self.remember(task.get("title", ""), task.get("story", ""))

    def remember(self, title, story):
        self.titles.add(episode_key(title))
        self.stories.add(episode_key(story))
        self.recent.append((title, story[:140]))

    def repeated(self, title, story):
        return episode_key(title) in self.titles or (len(story) >= 24 and episode_key(story) in self.stories)

    def brief(self):
        return self.recent[-30:]


def uses_reference(config):
    return config.get("directionSource") == "clip" and bool(config.get("referenceIds") or config.get("motionReference"))


async def story_request(key, config, instructions, brief):
    if config.get("_mapReference"):
        evidence = json.dumps(motion_presets.reference_brief(config), ensure_ascii=False)
        return await chat_agent.ask_json(motion_presets.MAP_STORY + instructions,
                                         evidence + "\n" + brief, [config["_mapSheet"]])
    if not uses_reference(config):
        return await chat_agent.ask_json(instructions, brief)
    import ref_flow
    if not key:
        raise ValueError("ตรวจสอบ KIE API Key ก่อนคิดเรื่องจาก Ref")
    sheets = []
    for ref in dict.fromkeys(config.get("referenceIds") or [config["motionReference"]]):
        try:
            sheets.extend(ref_flow.style_images({"motionReference": ref}))
        except ValueError:
            # Older theme-only references do not include an artwork sheet.
            continue
    return await ref_flow.kie_reference.ask_json(instructions, brief, sheets, api_key=key, text_only=not sheets)


MAP_PITCH = """คิดสองทางเลือกต่อ slot เรียงตามความน่าสนใจ ใช้แหล่งที่ตรวจสอบได้ ระบุชื่อเอกสารหรือหน่วยงานและข้อเท็จจริงที่รองรับใน evidence แยกจากเรื่องเล่า
ค้นเว็บและเปิดหน้าต้นทางก่อนเสนอแต่ละเรื่อง ใส่ source เป็น HTTPS ของหน้าที่เปิดจริงและ evidence เป็นชื่อแหล่งพร้อมชื่อสถานที่และข้อเท็จจริงที่อธิบายหมุดอย่างน้อยหนึ่งจุด
ถ้าเปิดตรวจไม่ได้ ให้ข้ามเรื่องนั้น ห้ามแต่ง URL ห้ามอ้างหน้าค้นหา อย่าใส่ลิงก์ในบทพากย์หรือแคปชัน
เลือกสถานที่คุ้นตาที่ภาพวันนี้ดูขัดกับอดีต เส้นทางต้องช่วยไขปริศนา ลองตัดแผนที่ออก ถ้ายังเล่าได้เหมือนเดิมให้คิดใหม่
เปลี่ยนทั้งสถานที่ ปริศนา และวิธีเฉลยในแต่ละตอน ใช้ angle เท่าที่เข้ากับ Ref อย่าตั้งคำถามซ้ำแล้วสลับชื่อ
title มีชื่อ place และคำถามเฉพาะเรื่อง opening ต้องเปิดด้วยคำถามที่ระบุสถานที่ จบด้วย question ที่คนพื้นที่ตอบได้
story ย่อให้ครบตั้งแต่ต้นจนเฉลย ใช้ชื่อสองหมุดในเรื่องจริง turn อธิบายสิ่งที่พบ ณ หมุดใดหมุดหนึ่งและคลี่คลายปริศนา
ตอบ JSON {"ideas":[{"slot":1,"place":"ชื่อสั้น","title":"ชื่อ","pins":["จุดเริ่ม","จุดเฉลย"],
"opening":"คำถามเปิด","turn":"หลักฐานพลิกความเข้าใจ","question":"ชวนคนพื้นที่ต่อเรื่อง",
"story":"เรื่องพร้อมเฉลย","source":"HTTPS ของหน้าหลักฐาน","evidence":"ชื่อแหล่งกับข้อมูลที่ยืนยัน","caption":"แคปชันและแฮชแท็ก 3 คำ"}]}
"""


MAP_QUESTION = re.compile(r"ทำไม|เหตุใด|แค่ไหน|ไหน|อย่างไร|ยังไง|ใคร|เมื่อไ[รห]|อะไร|หรือเปล่า|กี่|เท่าไร|[?？]")
MAP_PLACEHOLDER = re.compile(r"ไม่มีหลักฐาน|ไม่พบหลักฐาน|ยังไม่ยืนยัน|ไม่สามารถตรวจ|รอตรวจ|ไม่ทราบที่มา|ไม่มีข้อมูล|ข้อมูลสมมติ|ตัวอย่างสมมุติ|placeholder|^N/?A$", re.I)


def map_candidate(item, history):
    if not isinstance(item, dict) or type(item.get("slot")) is not int:
        return
    fields = ("title", "story", "place", "evidence", "source", "opening", "turn", "question")
    if not all(isinstance(item.get(k), str) and item[k].strip() for k in fields):
        return
    row = {k: " ".join(item[k].split()) for k in fields}
    title, story, place = row["title"], row["story"], row["place"]
    pins = item.get("pins")
    # The source is provenance, never a URL for the renderer to fetch.
    if (not re.fullmatch(r"https://(?:[\w-]+\.)+[^\W\d_]{2,}/[^\s]+", row["source"], re.I)
            or len(row["source"]) > 1800 or MAP_PLACEHOLDER.search(row["evidence"])
            or not all(MAP_QUESTION.search(row[k]) for k in ("title", "opening", "question"))
            or len(row["turn"]) < 12 or len(row["evidence"]) > 500):
        return
    if (len(title) > 120 or len(story) > 1200 or len(place) < 3 or place not in title
            or not isinstance(pins, list) or not 2 <= len(pins) <= 8
            or not all(isinstance(p, str) and len(p.strip()) >= 3 and p in story for p in pins)
            or len(set(map(episode_key, pins))) != len(pins)
            or not all(any(p in row[k] for p in [place, *pins]) for k in ("opening", "turn", "evidence"))
            or re.search(r"จริงหรือมั่ว|จริงไหม|จริงหรือไม่|รู้หรือไม่|https?://|\]\(",
                         " ".join(row[k] for k in ("title","story","opening","turn","question")), re.I)
            or len(row["evidence"]) < 12 or history.repeated(title, story)):
        return
    row.update(pins=pins, caption=str(item.get("caption") or "")[:1500])
    score = (3 * (place in row["opening"]) + 2 * (place in story)
             + 2 * any(p in row["turn"] for p in pins)
             + any(p in row["question"] for p in pins)
             + int(any(p in row["evidence"] for p in pins)))
    return score, row


async def map_topics(key, cfg, history, slots):
    selected, patterns, rejected = {}, set(), []
    recent = set(history.titles)
    for _ in range(2):
        schedule = [dict(slot=i, direction=d, angle=a)
                    for i, (d, a) in enumerate(slots, 1) if i not in selected]
        brief = dict(schedule=schedule, notes=cfg.get("seriesNotes", ""), recent=history.brief(),
                     retry=rejected[-15:], avoidPatterns=sorted(patterns))
        reply = await story_request(key, cfg, MAP_PITCH, json.dumps(brief, ensure_ascii=False))
        groups = {s["slot"]: [] for s in schedule}
        ideas = reply.get("ideas") if isinstance(reply, dict) else None
        for item in ideas if isinstance(ideas, list) else []:
            candidate = map_candidate(item, history)
            if candidate and item["slot"] in groups:
                groups[item["slot"]].append(candidate)
            elif isinstance(item, dict):
                rejected.append(str(item.get("title", ""))[:120])
        for slot, choices in groups.items():
            for _, row in sorted(choices, key=lambda pair: -pair[0]):
                place = episode_key(row["place"])
                pattern = re.sub(r"\d+", "", episode_key(row["title"]).replace(place, ""))
                if (not pattern or pattern in patterns or any(place in old for old in recent)
                        or history.repeated(row["title"], row["story"])):
                    rejected.append(row["title"])
                    continue
                direction, angle = slots[slot - 1]
                row["evidence"] += " (" + row.pop("source") + ")"
                row.update(angle=angle, direction=direction if cfg.get("selectedDirections") else "")
                history.remember(row["title"], row["story"])
                recent.add(episode_key(row["title"]))
                patterns.add(pattern)
                selected[slot] = row
                break
        if len(selected) == len(slots):
            return [selected[i] for i in range(1, len(slots)+1)]
    # Keep the original direction/angle alignment if the caller requests a refill.
    result = []
    for i in range(1, len(slots)+1):
        if i not in selected:
            break
        result.append(selected[i])
    if not result:
        raise ValueError("ยังไม่ได้เรื่องตาม Ref ที่มีหมุดและที่มาครบ")
    return result


async def topics(key, config, previous, count=3):
    slots = list(episode_slots(config, count))
    order = [direction for direction, _ in slots]
    schedule = "\n".join(f"{i}. direction={direction} angle={angle}" for i, (direction, angle) in enumerate(slots, 1))
    history = EpisodeHistory(config.get("history", []), previous)
    if config.get("_mapReference"):
        return await map_topics(key, config, history, slots)
    prompt = (chat_agent.idea_brief(config) + f"แนวทางตามลำดับตอน ห้ามสลับหรือรวมกัน\n{schedule}\nวิธีเล่า {config.get('narration', '')}"
              f"\nโทนภาษา บทสนทนา และแคปชัน {config.get('tone', '')}\nหลีกเลี่ยงเรื่องเดิม {previous[-60:]}\nเหตุการณ์ที่ผ่านมา {history.brief()}")
    ideas = await story_request(key, config, chat_agent.EPISODE_RULES + f'คิดเรื่องคลิปสั้นภาษาไทย {count} เรื่องต่างกัน ชวนคนดูคอมเมนต์ '
                      'ทุกเรื่องต้องอยู่ในขอบเขตหัวข้อช่อง ใช้คลิปต้นฉบับเป็นตัวอย่างเฉพาะเมื่อมีคลิปอ้างอิง ห้ามเล่าเรื่องเดิมซ้ำ '
                      'เปลี่ยนประเด็นย่อยในแต่ละตอนและใช้วิธีเล่าที่กำหนด '
                      + chat_agent.story_guide("\n".join(order)) +
                      'แต่ละเรื่องย่อให้เห็นเหตุเปิด สิ่งที่ทำ ข้อมูลใหม่กลางเรื่องที่มีผลต่อคำตอบ และตอนจบที่รับกับตอนเปิด '
                      'ใช้ประโยคสั้นตามจำเป็น ไม่เกิน 1200 ตัวอักษร ไม่ต้องเขียนบทเต็ม '
                      'ตอบ JSON {"ideas":[{"title":"ชื่อ","story":"เรื่องย่อที่เล่าถึงตอนจบ","caption":"แคปชันไทยพร้อมแฮชแท็กที่ตรงเรื่อง 3 คำ"}]}', prompt)
    result = []
    for item in ideas.get("ideas", [])[:count]:
        if not isinstance(item, dict):
            break
        title = " ".join(str(item.get("title") or "").split())[:120]
        story = str(item.get("story") or "").strip()[:1200]
        if title and story and not history.repeated(title, story):
            history.remember(title, story)
            beats = {k: item[k].strip()[:350] for k in ("opening", "turn", "question")
                     if isinstance(item.get(k), str) and item[k].strip()}
            result.append(dict(title=title, story=story, caption=str(item.get("caption",""))[:1500],
                               **(beats if len(beats) == 3 else {}), angle=slots[len(result)][1],
                               direction=order[len(result)] if config.get("selectedDirections") else ""))
        else:
            break
    if not result:
        raise ValueError("AI ยังไม่มีเรื่องใหม่ ลองปรับธีมช่อง")
    return result[:count]


async def render(key, config, task, folder, checkpoint):
    from studio_steps import directed
    if directed(config):
        from ref_director import make_clip
    else:
        from chat_clip import make_clip
    return await make_clip(key, config, task, folder, checkpoint, balance)


def client(key):
    return httpx.AsyncClient(headers={"Authorization": "Apikey " + key}, timeout=180)


async def accounts(key, profile, platforms):
    linked = await profile_accounts(key, profile)
    if all(linked.get(p) for p in platforms):
        return {p: linked[p] for p in platforms}
    raise ValueError("ตรวจชื่อโปรไฟล์และเชื่อมบัญชีที่เลือกใน Upload-Post ให้ครบ")


async def profile_accounts(key, profile):
    async with client(key) as api:
        data = (await api.get(SOCIAL + "/uploadposts/users/" + url_quote(profile, safe=""))).raise_for_status().json()
    row = data.get("profile") or data
    linked = row.get("social_accounts") or {}
    return {p: (value.get("username") or value.get("handle") if isinstance(value, dict) else value)
            for p, value in linked.items() if p in PLATFORMS and value}


async def connection(key, profile, platform):
    if platform not in PLATFORMS or not profile.strip():
        raise ValueError("กรอกชื่อโปรไฟล์และเลือกแพลตฟอร์ม")
    async with client(key) as api:
        response = (await api.post(SOCIAL + "/uploadposts/users/generate-jwt", json={
            "username": profile, "platforms": [platform], "preserve_settings": True
        })).raise_for_status().json()
    link = urlsplit(response["access_url"])
    if link.scheme != "https" or link.netloc != "app.upload-post.com":
        raise ValueError("บริการส่งลิงก์เชื่อมบัญชีไม่ถูกต้อง")
    return link.geturl()


async def publish(key, config, task):
    if await accounts(key, config["profile"], config["platforms"]) != config["accounts"]:
        raise ValueError("บัญชีปลายทางเปลี่ยน กรุณาตรวจสอบใหม่")
    form = {"user": config["profile"], "platform[]": config["platforms"],
            "title": task["title"][:95], "async_upload": "true", "external_id": task["id"],
            "description": task.get("caption", "")[:1500],
            "facebook_media_type": "REELS", "containsSyntheticMedia": "true",
            "is_aigc": "true"}
    async with client(key) as api:
        with open(task["file"], "rb") as video:
            return (await api.post(SOCIAL + "/upload", data=form,
                                   files={"video": ("clip.mp4", video, "video/mp4")})).raise_for_status().json()


async def status(key, request_id=None, external_id=None):
    params = {"request_id": request_id} if request_id else {"external_id": external_id}
    async with client(key) as api:
        return (await api.get(SOCIAL + "/uploadposts/status",
                              params=params)).raise_for_status().json()


async def retry(key, request_id):
    async with client(key) as api:
        return (await api.post(SOCIAL + "/uploadposts/posts/retry",
                               json={"request_id": request_id})).raise_for_status().json()
