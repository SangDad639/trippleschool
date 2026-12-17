import json
import asyncio
import base64
import ctypes as ct
import os
import shared_facebook
import chat_agent
import reference_style
import tempfile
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
    """Windows DPAPI, scoped to the signed-in user."""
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
    return round(seconds * 10 * 15 / 1000, 1)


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


async def facebook_publish(folder, config, task):
    account = config.get("facebook_account", "") or ("existing" if config.get("shared") else "")
    async with facebook_accounts.lock(account, folder.name):
        profile = facebook_accounts.folder(folder.parent, account, folder.name)
        return await _facebook_publish(profile, config, task)


async def _facebook_publish(folder, config, task):
    from triple_bot_app.facebook_cdp import TARGET_PAGE

    page = config["facebook_page"]
    if config.get("shared"):
        data = await asyncio.to_thread(shared_facebook.publish, folder, config, task)
        if data.get("posted") and data.get("confirmed"):
            return {"results": {"facebook": {"success": True, "url": data.get("url")}}}
        return {}
    driver = facebook_client(folder)
    try:
        data = await driver.stage(
            Path(task["file"]), task.get("caption") or task["title"],
            target=TARGET_PAGE, target_id=page, switch_profile_id=page,
            owner_name=config["accounts"]["facebook"], person_name=config["facebook_person"],
            persist_profile=folder / "facebook-chrome", auto_post=True,
        )
        if data.get("posted") and data.get("confirmed"):
            return {"results": {"facebook": {"success": True, "url": data.get("url")}}}
        return {}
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


async def analyze(_key, url, video, field="template", reference=""):
    from shutil import which

    limit = 80 * 1024 * 1024
    with tempfile.TemporaryDirectory(prefix="vdo-reference-") as directory:
        folder = Path(directory)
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
            downloader = which("yt-dlp", path=str(Path(sys.executable).parent)) or which("yt-dlp")
            if link.path.lower().endswith(".mp4"):
                source = await direct_mp4(url, folder / "reference.mp4", limit)
            elif downloader and any(link.hostname == site or link.hostname.endswith("." + site) for site in sites):
                await reference_command(downloader, "--ignore-config", "--use-extractors",
                    "Facebook.*,Instagram.*,TikTok.*,Youtube.*", "--no-playlist", "--no-cache-dir",
                    "--max-filesize", "80M", "-f", "b[ext=mp4][height<=720]/b[ext=mp4]",
                    "-o", str(folder / "reference.mp4"), "--", url)
                downloaded = folder / "reference.mp4"
                if downloaded.is_file() and downloaded.stat().st_size <= limit:
                    source = downloaded
        if not source:
            raise ValueError("อ่านคลิปไม่ได้ ใช้ลิงก์สาธารณะจาก Facebook, Instagram, TikTok, YouTube หรืออัปโหลด MP4")
        frames, sheets, brief, speech = await reference_style.evidence(source, field, reference_command)
        thumbnail = motion_cover(frames)
        key = reference or reference_style.archive(source, url, getattr(video, "filename", ""), thumbnail)
        cover = thumbnail if field == "template" else None
        try:
            result = await chat_agent.ask_json(reference_style.instructions(field), brief, sheets)
        except chat_agent.ThreadInUse:
            return reference_style.queue_job(field, brief, sheets, cover, speech, key)
    response = reference_style.response(result, cover, speech)
    reference_style.save_analysis(key, field, response)
    response["reference"] = key
    return response


async def write(_key, system, prompt):
    return await chat_agent.ask(system, prompt)


async def suggest_directions(body):
    idea = str(body.get("idea", "")).strip()[:1200]
    ids = [] if idea else body.get("references", [])
    if not idea and not ids:
        raise ValueError("พิมพ์ไอเดียหรือเลือกคลิปก่อน")
    if not isinstance(ids, list) or len(ids) > 5:
        raise ValueError("เลือกได้สูงสุด 5 คลิป")
    rows = {row["id"]: row for row in reference_style.history() if row.get("theme")} if ids else {}
    if any(key not in rows for key in ids):
        raise ValueError("เลือกคลิปที่แกะเนื้อเรื่องแล้ว")
    if idea:
        previous = body.get("previous", [])
        previous = [n[:300] for n in previous[:30] if isinstance(n, str)] if isinstance(previous, list) else []
        brief = json.dumps({"ไอเดีย": idea, "โทนภาษา": str(body.get("tone") or "")[:1200]}, ensure_ascii=False)
        # Compare the old cards locally, without priming the first generation with their topics.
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

    brief = "\n".join(rows[key]["theme"].split("\n\nวิธีเล่า")[0][:1800] for key in ids)
    brief += "\nแนวทางเดิมและข้อเสนอที่ไม่ต้องซ้ำ: " + str(body.get("context", ""))[:3500]
    try:
        result = await chat_agent.ask_json(reference_style.IDEAS, brief)
    except chat_agent.ThreadInUse:
        return reference_style.queue_job("ideas", brief, [], None, False)
    return {"directions": reference_style.choices(result)}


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


async def topics(key, config, previous, count=3):
    slots = list(episode_slots(config, count))
    order = [direction for direction, _ in slots]
    schedule = "\n".join(f"{i}. direction={direction} angle={angle}" for i, (direction, angle) in enumerate(slots, 1))
    history = EpisodeHistory(config.get("history", []), previous)
    prompt = (chat_agent.idea_brief(config) + f"แนวทางตามลำดับตอน ห้ามสลับหรือรวมกัน\n{schedule}\nวิธีเล่า {config.get('narration', '')}"
              f"\nโทนภาษา บทสนทนา และแคปชัน {config.get('tone', '')}\nหลีกเลี่ยงเรื่องเดิม {previous[-60:]}\nเหตุการณ์ที่ผ่านมา {history.brief()}")
    ideas = await chat_agent.ask_json(chat_agent.EPISODE_RULES + f'คิดเรื่องคลิปสั้นภาษาไทย {count} เรื่องต่างกัน ชวนคนดูคอมเมนต์ '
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
            result.append(dict(title=title, story=story, caption=item.get("caption",""), angle=slots[len(result)][1],
                               direction=order[len(result)] if config.get("selectedDirections") else ""))
        else:
            break
    if not result:
        raise ValueError("AI ยังไม่มีเรื่องใหม่ ลองปรับธีมช่อง")
    return result[:count]


async def render(key, config, task, folder, checkpoint):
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
