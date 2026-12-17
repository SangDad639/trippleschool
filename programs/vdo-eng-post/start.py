import math
import asyncio
import re
import time
import webbrowser
from contextlib import asynccontextmanager
from datetime import datetime

from playwright.sync_api import TimeoutError as BrowserTimeout
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, ValidationError

import studio_steps
import video_library
import engine as db
import providers as api
import accounts
import concept_library as concepts
import facebook_accounts as fb

connecting = set()

URL = "http://127.0.0.1:8863"


@asynccontextmanager
async def lifespan(app):
    db.load()
    for channel in db.channels.values():
        if channel.get("verifyBeforeRun") and not channel["active"] and not channel.get("storyReview"):
            scopes = {row.get("scope") for row in channel["config"].get("directions", [])}
            for task in channel["tasks"]:
                if task["state"] == "queued" and task["story"] in scopes and not task.get("editor"):
                    db.request_story(task, "draft")
            channel["storyReview"] = True
            db.save(channel)
    worker = asyncio.create_task(db.scheduler())
    if getattr(app.state, "open_browser", False):
        asyncio.get_running_loop().call_later(0.5, webbrowser.open, URL)
    yield
    worker.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def local(request: Request, call_next):
    if request.headers.get("host") != "127.0.0.1:8863" or (
            request.method != "GET" and request.headers.get("origin") != URL):
        return JSONResponse({}, 403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = "default-src 'self'; media-src 'self'; img-src 'self' data: https://*.fbcdn.net https://*.facebook.com; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    return response


class Config(BaseModel):
    cover: str = Field(default="", max_length=690000, pattern=r"^(data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+)?$")
    name: str = Field(min_length=1, max_length=80)
    picture: str = Field(default="", max_length=5000)
    customName: str = Field(default="", max_length=80)
    profile: str = Field(default="", max_length=100)
    method: str = Field(default="legacy", pattern="^(chrome|legacy)$")
    shared: bool = False
    facebook_account: str = Field(default="", pattern=rf"^(?:{fb.ACCOUNT_ID}|existing)?$")
    facebook_owner: str = Field(default="", pattern=r"^[0-9]{0,32}$")
    facebook_person: str = Field(default="", max_length=140)
    facebook_page: str = Field(default="", max_length=32)
    platforms: list[str] = Field(min_length=1, max_length=4)
    theme: str = Field(min_length=1, max_length=12000)
    narration: str = Field(default="", max_length=12000)
    narrationName: str = Field(default="", max_length=100)
    tone: str = Field(default="", max_length=1200)
    channelIdea: str = Field(default="", max_length=1200)
    ideaCardsVersion: int = Field(default=0, ge=0, le=2)
    directionSource: str = Field(default="idea", pattern="^(idea|clip|manual)$")
    referenceIds: list[str] = Field(default_factory=list, max_length=5)
    directions: list[dict[str, str]] = Field(default_factory=list, max_length=10)
    selectedDirections: list[str] = Field(default_factory=list, max_length=10)
    themeMode: str = Field(default="pick", pattern="^(pick|custom)$")
    template: str = Field(min_length=1, max_length=12000)
    cutStyle: str = Field(default="classic", pattern=r"^(classic|calm|brisk|rapid)$")
    motionName: str = Field(default="", max_length=200)
    voice: str = Field(max_length=24)
    low: int = Field(ge=15, le=180)
    high: int = Field(ge=15, le=180)
    days: list[int] = Field(min_length=1, max_length=7)
    times: list[str] = Field(min_length=1, max_length=24)


def config(body):
    try:
        cfg = Config(**body).model_dump()
        selected = cfg["selectedDirections"]
        if selected and (len(set(selected)) != len(selected) or any(not x.strip() for x in selected)
                         or cfg["theme"] != "\n".join(selected)):
            raise ValueError("กรุณาเลือกแนวทางช่องอีกครั้ง")
        concepts.voice_id(cfg["voice"])
        if (cfg["low"] > cfg["high"] or not set(cfg["platforms"]) <= set(api.PLATFORMS)
                or not set(cfg["days"]) <= set(range(7))
                or any(len(cfg[k]) != len(set(cfg[k])) for k in ("times", "days", "platforms"))
                or any(not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", x) for x in cfg["times"])):
            raise ValueError()
        if cfg["method"] == "chrome" and (cfg["platforms"] != ["facebook"]
                or not cfg["facebook_person"].strip() or not cfg["facebook_page"].isdigit()):
            raise ValueError("เชื่อม Facebook และเลือกเพจก่อนสร้าง Task")
        return cfg
    except ValidationError:
        raise ValueError("ตรวจชื่อช่อง โปรไฟล์ ธีม ความยาว วัน และเวลาโพสต์ที่ไม่ซ้ำกัน")


def facebook_inventory():
    rows = fb.inventory(db.ROOT, db.trash | db.channels, api.shared_facebook.snapshot())
    cache = db.ROOT / "facebook-pages-cache.json"
    if "existing" in rows and cache.is_file():
        try:
            saved = db.json.loads(cache.read_text(encoding="utf8"))
            if saved.get("profile") == str(api.shared_facebook.profile().resolve()):
                rows["existing"] = {**rows["existing"], **saved["account"], "cached":True}
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return rows


@app.get("/facebook-accounts")
def facebook_account_list():
    return list(facebook_inventory().values())


def account_settings(account, channel):
    row = facebook_inventory().get(account)
    if account and not row:
        raise ValueError("บัญชี Facebook นี้ใช้งานไม่ได้ กรุณาเลือกอีกครั้ง")
    return fb.folder(db.ROOT, account, channel), {
        "shared": account == "existing", "owner": (row or {}).get("owner", "")}


@app.get("/state")
async def state():
    return [db.public(c) for c in db.channels.values()]


@app.get("/deleted-channels")
async def deleted_channels():
    return [dict(id=c["id"], name=c["config"]["name"], revision=c["revision"], deletedAt=c["deletedAt"])
            for c in sorted(db.trash.values(), key=lambda c: c["deletedAt"], reverse=True)]


@app.get("/concept-library")
def concept_library():
    return {"voices": concepts.VOICE_CHOICES, "breakdowns": concepts.previous_breakdowns(),
            "references": api.reference_style.history()}


@app.get("/voice-preview/{selected}")
def voice_preview_audio(selected: str):
    if selected in concepts.VOICE_IDS:
        path = concepts.preview_path(selected)
        if path.is_file():
            return FileResponse(path, media_type="audio/mpeg")
    return JSONResponse({}, 404)


@app.get("/estimate/{low}/{high}")
async def estimate(low: int, high: int):
    if 15 <= low <= high <= 180:
        return [api.estimate(low), api.estimate(high)]
    return JSONResponse({}, 400)


def key(c, body, field):
    if value := body.get(field, "").strip():
        return value
    if c.get(field):
        return api.secret(c[field], True)
    raise ValueError("กรอก API Key ให้ครบก่อนเริ่ม")


async def verify_page(cfg, c):
    # Retry only read-only discovery. Never replay login, page creation or publishing.
    for attempt in range(2):
        try:
            return await discover_page(cfg, c)
        except BrowserTimeout as exc:
            if attempt:
                api.chat_agent.report("verifyPage", exc)
                raise ValueError("ตรวจเพจ Facebook ไม่ทันเวลา · ยังไม่เริ่มโพสต์ สร้างคลิปเก็บไว้ก่อนได้") from exc
            await asyncio.sleep(1)


async def discover_page(cfg, c):
    account = cfg["facebook_account"] or ("existing" if cfg["shared"] else "")
    folder, settings = account_settings(account, c["id"])
    cfg["shared"] = settings["shared"]
    if cfg.get("facebook_owner"):
        settings["owner"] = cfg["facebook_owner"]
    if account == "existing":
        settings["verify_target"] = cfg["facebook_page"]
        settings["person"] = cfg["facebook_person"]
    async with fb.lock(account, c["id"]):
        if account:
            verified = await asyncio.to_thread(accounts.connect, db.ROOT / c["id"],
                                               "facebookPages", settings, folder)
            pages = verified["pages"]
            cfg.update(facebook_person=verified["person"], facebook_owner=verified["owner"],
                       facebook_account=account)
            if account.startswith("local:"):
                fb.remember(folder, verified)
        else:
            pages = await api.facebook_pages(folder, cfg["facebook_person"])
    page = next((p for p in pages if p["id"] == cfg["facebook_page"]), None)
    if not page:
        raise ValueError("ไม่พบเพจที่เลือก กรุณากลับไปตรวจสอบบัญชี Facebook")
    cfg.update(profile=page["name"], accounts={"facebook": page["name"]})
    return pages


def preview_topics(cfg, previous, count):
    selected = cfg.get("selectedDirections") or [cfg["theme"]]
    cards = {r.get("name", "") + " · " + r.get("scope", ""): r for r in cfg.get("directions", [])}
    seen = set(previous)
    topics = []
    for index in range(count):
        direction = selected[index % len(selected)]
        card = cards.get(direction, {})
        title = next((v for v in (card.get("example"), card.get("second")) if v and v[:120] not in seen), None)
        if not title:
            title = direction.split(" · ")[0][:100]
            if title in seen:
                title += f" · ตอนที่ {len(previous)+index+1}"
        seen.add(title[:120])
        topics.append(dict(title=title[:120], story=(card.get("scope") or direction)[:1200], direction=direction))
    return topics


@app.post("/action/{action}")
async def handle(action: str, request: Request):
    try:
        if action == "analyze":
            async with request.form() as form:
                field = form.get("field", "template")
                if field not in ("theme", "template"):
                    raise ValueError("เลือกสิ่งที่จะใช้จากคลิปอ้างอิง")
                return await api.analyze(None, form.get("url", ""), form.get("video"), field, form.get("reference", ""))
        body = await request.json()
        if action == "directions":
            return await api.suggest_directions(body)
        if action == "referenceResult":
            return api.reference_style.read_job(body.get("job"))
        if action == "accountPages":
            account = body.get("account","")
            row = facebook_inventory().get(account)
            if not row:
                raise ValueError("ไม่พบบัญชีที่เลือก")
            async with fb.lock(account, "inventory"):
                folder = fb.folder(db.ROOT, account, "facebook-inventory")
                result = await asyncio.to_thread(accounts.connect, folder, "facebookPages",
                    {"shared":account=="existing","owner":"" if account=="existing" else row.get("owner","")}, folder)
                if account != "existing":
                    fb.remember(folder,result)
                else:
                    from core import write
                    write(db.ROOT / "facebook-pages-cache.json", {
                        "profile":str(api.shared_facebook.profile().resolve()),
                        "account":{"id":"existing",**{k:result[k] for k in ("person","pages","owner")}}})
                return {**result,"id":account}
        identifier = body.get("id")
        c = db.channels.get(identifier)
        if action in ("deleteChannel", "restoreChannel"):
            restore = action == "restoreChannel"
            channel = db.trash.get(identifier) if restore else c
            if not channel or channel["revision"] != body.get("revision"):
                raise ValueError("ข้อมูลช่องเปลี่ยนแล้ว กรุณาเปิดรายการอีกครั้ง")
            if identifier in connecting:
                raise ValueError("รอเชื่อมต่อบัญชีเสร็จก่อน")
            updated = db.move_channel(channel, restore=restore)
            return db.public(updated) if restore else {"id": identifier}
        if identifier in db.trash:
            raise ValueError("ช่องนี้อยู่ในถังขยะ")
        if not c and action not in ("plan", "draft", "analyze", "feedback", "checkKey", "connect", "checkAccounts", "facebookLogin", "voicePreview"):
            raise ValueError("ไม่พบช่อง")
        if action in ("taskSettings", "useVideo", "postNow"):
            task = next((t for t in c["tasks"] if t["id"] == body.get("task")), None)
            if (not task or c["id"] in connecting or c["active"] or c["revision"] != body.get("revision") or
                    any(k[0] == c["id"] for k in db.workers) or task["state"] not in ("queued","ready")):
                raise ValueError("พักช่องและตรวจคิวล่าสุดก่อนแก้ไข")
            if action == "taskSettings":
                text = body.get("postText", db.post_text(task))
                if not isinstance(text,str) or not 0 < len(text.strip()) <= 1500:
                    raise ValueError("กรอกแคปชันไม่เกิน 1,500 ตัวอักษร")
                settings = body.get("settings", {})
                allowed = ("template", "motionName", "cutStyle", "narration", "tone", "voice")
                original = db.task_config(c, task)
                cfg = config({**original, **{k:v for k,v in settings.items() if k in allowed}})
                seconds = int(body.get("seconds", task["seconds"]))
                at = float(body.get("at", task["at"]))
                if not 15 <= seconds <= 180 or not math.isfinite(at):
                    raise ValueError("ตรวจเวลาและความยาว")
                if task.get("editor"):
                    raise ValueError("สรุปข้อแก้ไขในแชตก่อนบันทึก")
                if at != task["at"] and (at <= time.time() or any(t is not task and t["at"] == at and t["state"] != "cancelled" for t in c["tasks"])):
                    raise ValueError("เลือกเวลาในอนาคตที่ไม่ซ้ำกับงานอื่น")
                resizing = seconds != task["seconds"]
                if resizing:
                    prior = {k: db.copy.deepcopy(task[k]) for k in
                             ("title", "story", "seconds", "postText", "caption", "settings", "config", "stepNotes", "adaptedScript")
                             if k in task}
                    prior["savedAt"] = time.time()
                    task.setdefault("storyVersions", []).append(prior)
                    script = studio_steps.manifest(db.ROOT / c["id"], original, task)["script"]
                    prior["script"] = script
                if resizing or any(cfg[k] != original.get(k, "") for k in allowed if k != "motionName"):
                    db.clear_preview(task)
                if cfg["tone"] != original.get("tone", ""):
                    task.pop("adaptedScript", None)
                task.update(postText=text.strip(),settings={k:cfg[k] for k in allowed},seconds=seconds,at=at)
                if resizing:
                    db.request_story(task, "resize")
                    task["editor"].update(originalSeconds=prior["seconds"], originalStory=prior["story"],
                                          originalScript=script, postAfterResize=body.get("publishAfterResize") is True)
                c["tasks"].sort(key=lambda t:t["at"])
            elif action == "useVideo":
                row = next((r for r in library_rows() if r["id"] == body.get("video")),None)
                if not row or task.get("editor"):
                    raise ValueError("เลือกคลิปและสรุปข้อแก้ไขก่อน")
                target = video_library.copy_into(db.ROOT / c["id"], row)
                db.clear_preview(task)
                task.update(state="ready",file=str(target),preview="done",previewPath=str(target),
                            note="มีคลิปแล้ว · รอโพสต์",postText=db.post_text(row),caption=row["caption"],title=row["title"],
                            story=row["story"],direction=row["direction"])
                if row["seconds"]:
                    task["seconds"]=row["seconds"]
            else:
                create = task["state"] == "queued" and body.get("create") is True
                if task.get("editor") or (not create and (task["state"] != "ready" or not db.Path(task.get("file","")).is_file())):
                    raise ValueError("ต้องมีคลิปพร้อมโพสต์ก่อน")
                connecting.add(c["id"])
                try:
                    if c["config"].get("method") == "chrome":
                        await verify_page(dict(c["config"]), c)
                    if (c["active"] or c["revision"] != body.get("revision") or task["state"] != ("queued" if create else "ready")
                            or task.get("editor") or any(k[0] == c["id"] for k in db.workers)):
                        raise ValueError("คิวเปลี่ยนแล้ว ตรวจ Task อีกครั้ง")
                    if create:
                        task.update(preview="pending",previewNote="สร้างแล้วโพสต์ทันที",postAfterRender=True)
                    else:
                        task["state"] = "sending"
                finally:
                    connecting.discard(c["id"])
                job = asyncio.create_task(db.create_and_post(c,task) if create else db.perform(c, "publish", task, manual=True))
                db.workers[(c["id"],task["id"])] = job
                job.add_done_callback(lambda _: db.workers.pop((c["id"],task["id"]),None))
            c["revision"] += 1
            db.save(c)
            if action == "taskSettings":
                db.schedule_drafts(c)
            return db.public(c)
        if action == "feedback":
            folder = db.ROOT / "feedback"
            folder.mkdir(parents=True, exist_ok=True)
            name = db.uid() + ".txt"
            (folder / name).write_text(f"{datetime.now(db.BKK)}\n{body['text'][:3000]}", "utf8")
            return {"file": name}
        if action == "voicePreview":
            sample = concepts.preview_path(body.get("voice", ""))
            return {"url": "/voice-preview/" + sample.stem}
        if action == "checkKey":
            return {"balance": await api.balance(key(c or {}, body, "kie"))}
        if c and c["id"] in connecting:
            raise ValueError("รอการเชื่อมต่อบัญชีให้เสร็จก่อน")
        if action == "facebookLogin":
            account = "local:" + db.uid()
            folder = fb.folder(db.ROOT, account, "")
            result = await asyncio.to_thread(accounts.connect, folder, action, {})
            fb.remember(folder, result)
            return {**result, "id": account}
        if action in ("facebookPages", "pagePreview", "brand", "makePage"):
            if c["active"] or any(k[0] == c["id"] for k in db.workers):
                raise ValueError("หยุดช่องและรอให้งานที่กำลังทำเสร็จก่อนเชื่อม Facebook")
            connecting.add(c["id"])
            try:
                if action == "brand":
                    from triple_bot_app.prompt_think import parse_script_json
                    text = await api.write(None,
                        'ตั้งชื่อเพจ Facebook ภาษาไทยกับคำอธิบายสั้น ๆ ตอบ JSON {"name":"...","bio":"..."}',
                        str(body["topic"])[:100])
                    brand = parse_script_json(text)
                    if not brand.get("name") or not brand.get("bio"):
                        raise ValueError("AI ยังไม่ได้ให้ชื่อและคำอธิบาย ลองอีกครั้ง")
                    return {"name": str(brand["name"])[:75], "bio": str(brand["bio"])[:220]}
                if action == "pagePreview":
                    import page_setup
                    return await page_setup.preview(db.ROOT / c["id"], None,
                                                    body["name"], body["bio"], body["category"])
                account = body.get("facebook_account", "")
                folder, settings = account_settings(account, c["id"])
                async with fb.lock(account, c["id"]):
                    result = await asyncio.to_thread(accounts.connect, db.ROOT / c["id"],
                        action, {**body, **settings}, folder)
                    if account.startswith("local:"):
                        fb.remember(folder, result)
                return result
            finally:
                connecting.discard(c["id"])
        if action in ("connect", "checkAccounts"):
            social = key(c or {}, body, "social")
            profile = str(body.get("profile", ""))[:100].strip()
            if not profile:
                raise ValueError("กรอกชื่อโปรไฟล์ Upload-Post")
            if action == "connect":
                return {"url": await api.connection(social, profile, body["platform"])}
            return {"accounts": await api.profile_accounts(social, profile)}
        if action == "draft":
            draft = body["config"]
            name = str(draft.get("name", "")).strip()[:80]
            if not name or body["step"] not in (1, 2, 3):
                raise ValueError("กรอกชื่อช่องก่อนบันทึก")
            if c and not c.get("draftStep"):
                raise ValueError("ช่องนี้มีแผนงานแล้ว")
            c = c or dict(id=db.uid(), tasks=[], active=False, revision=0)
            for field in ("kie", "social"):
                if value := str(body.get(field, "")).strip()[:1000]:
                    c[field] = api.secret(value)
            c.update(config={**draft, "name": name}, draftStep=body["step"])
            db.save(c)
            db.channels[c["id"]] = c
            return db.public(c)
        if action == "retry":
            task = next((t for t in c["tasks"] if t["id"] == body.get("task")), None)
            if task is None or task["state"] not in ("failed", "partial") or not task.get("request"):
                raise ValueError("ลองใหม่ได้เฉพาะงานที่ยืนยันแล้วว่าบางแพลตฟอร์มล้มเหลว")
            if task["profile"] != c["config"]["profile"] or (task.get("accounts") and
                    task["accounts"] != c["config"].get("accounts")):
                raise ValueError("โปรไฟล์ปลายทางเปลี่ยน กรุณาตรวจสอบโพสต์จาก Upload-Post")
            task.update(state="sending", retry_started=time.time())
            db.save(c)
            try:
                response = await api.retry(key(c, {}, "social"), task["request"])
                task.update(state="pending", request=response["request_id"], poll=0,
                            note="กำลังส่งใหม่เฉพาะแพลตฟอร์มที่ล้มเหลว")
                task["results"] = {p: r for p, r in task["results"].items() if r["ok"] or r.get("draft")}
            except Exception:
                task.update(state="unknown", note="ตรวจผลการส่งซ้ำจาก Upload-Post")
                c.update(active=False, warning=task["note"])
            db.save(c)
            return db.public(c)
        send_edit = False
        if action == "deleteTask":
            task = next((t for t in c["tasks"] if t["id"] == body.get("task")), None)
            if not task or c["revision"] != body.get("revision") or task["state"] not in ("queued", "ready"):
                raise ValueError("คิวเปลี่ยนแล้ว กรุณาเปิดรายการอีกครั้ง")
            if (db.manual_render(task) or task.get("stopRequested") or task.get("postAfterRender")
                    or (c["id"], task["id"]) in db.workers):
                raise ValueError("รอให้หยุดสร้างคลิปก่อนลบ Task")
            # Keep the render paths and captions available to the video library.
            task["state"] = "cancelled"
            task.pop("editor", None)
            c["revision"] += 1
        elif action in ("previewClip", "stopPreview"):
            task = next((t for t in c["tasks"] if t["id"] == body.get("task")), None)
            if not task or c["revision"] != body.get("revision") or c.get("draftStep"):
                raise ValueError("ตรวจคิวล่าสุดก่อนสร้างคลิป")
            if action == "previewClip":
                db.start_preview(c, task)
            else:
                selected = body.get("editStep")
                if selected is not None and selected not in (*studio_steps.STEPS, "เรื่อง"):
                    raise ValueError("เลือกขั้นตอนก่อนแก้ไข")
                if task.get("stopRequested") or task.get("editor"):
                    raise ValueError("คลิปนี้กำลังหยุด")
                await db.pause_clip(c, task)
                if selected:
                    db.request_story(task, "discuss")
                    task["editor"].update(step=selected, delivery="sending")
                    send_edit = True
                c["revision"] += 1
        elif action == "storyEdit":
            task = next((t for t in c["tasks"] if t["id"] == body.get("task")), None)
            if (c["active"] or c["revision"] != body.get("revision") or not task or
                    task["state"] not in ("queued", "ready") or (c["id"], task["id"]) in db.workers):
                raise ValueError("ตรวจคิวล่าสุดก่อนแก้เรื่อง")
            editor = task.get("editor", {})
            if editor.get("job") != body.get("job"):
                raise ValueError("เรื่องนี้มีการอัปเดตแล้ว")
            op = body.get("op")
            if op == "discuss" and not editor:
                selected = body.get("step", "เรื่อง")
                if selected not in (*studio_steps.STEPS, "เรื่อง"):
                    raise ValueError("เลือกขั้นตอนก่อนแก้ไข")
                db.request_story(task, "discuss")
                task["editor"].update(step=selected, delivery="sending")
                send_edit = True
            elif op == "accept" and editor.get("proposal"):
                db.clear_preview(task)
                proposed = dict(editor["proposal"])
                changes = proposed.pop("changes", "")
                if changes:
                    task.setdefault("stepNotes", {})[editor.get("step", "เรื่อง")] = changes
                task.update(proposed)
                task["postText"] = db.post_text({**proposed,"direction":task.get("direction")})
                task.pop("editor")
            elif op == "cancel" and editor and editor["mode"] == "discuss":
                task.pop("editor")
            else:
                raise ValueError("ตรวจสถานะเรื่องอีกครั้ง")
            c["revision"] += 1
        elif action == "stop":
            c.update(active=False)
            for task in c["tasks"]:
                if task["state"] == "making":
                    await db.pause_clip(c,task)
        elif action == "plan":
            cfg = config(body["config"])
            c = c or dict(id=db.uid(), tasks=[], active=False, revision=0)
            revision = c["revision"]
            if body.get("revision", revision) != revision:
                raise ValueError("คิวเปลี่ยนแล้ว กรุณาเปิด Task อีกครั้ง")
            if c["active"] or any(k[0] == c["id"] for k in db.workers) or any(
                    t["state"] == "pending" for t in c["tasks"]):
                raise ValueError("หยุดช่องและรอให้งานที่กำลังส่งหรือผลิตเสร็จก่อน")
            kie = key(c, body, "kie")
            quick = cfg["method"] == "chrome" and body.get("previewPlan") is True
            social = ""
            if cfg["method"] == "chrome":
                if quick:
                    cfg.update(profile=cfg["profile"] or cfg["name"])
                    cfg["accounts"] = {"facebook": cfg["profile"]}
                    pages = c.get("pages", [])
                else:
                    pages = await verify_page(cfg, c)
            else:
                social = key(c, body, "social")
                cfg["accounts"] = await api.accounts(social, cfg["profile"], cfg["platforms"])
            credit = c.get("balance") if quick else await api.balance(kie)
            if not quick and credit <= 0:
                raise ValueError("เครดิต KIE หมด")
            start = max(time.time() + db.LEAD, max((t["at"] for t in c["tasks"]
                        if t["state"] != "cancelled"), default=0) + 1)
            count = sum(1 for at in db.slots(cfg, start) if at < start + db.WEEK)
            topics = []
            previous = [t["title"] for t in c["tasks"]]
            if quick:
                topics = preview_topics(cfg, previous, count)
            while not quick and len(topics) < count:
                batch = await api.topics(kie, dict(cfg, directionOffset=len(topics)), previous + [t["title"] for t in topics],
                                         min(12, count - len(topics)))
                topics.extend(batch[:count - len(topics)])
            if c["active"] or revision != c["revision"]:
                raise ValueError("ข้อมูลเปลี่ยน กรุณาเปิดช่องใหม่")
            for t in c["tasks"]:
                if "config" not in t:
                    t["config"] = db.copy.deepcopy(c["config"])
            if cfg["method"] == "chrome" and not quick:
                previous_account = facebook_inventory().get("channel:" + c["id"])
                if previous_account and cfg["facebook_account"]:
                    previous_folder = db.ROOT / c["id"]
                    if not (previous_folder / "account.json").exists():
                        fb.remember(previous_folder, {**previous_account, "owner": ""})
                c.update(shared=cfg["shared"], person=cfg["facebook_person"], pages=pages)
            c["verifyBeforeRun"] = quick
            c.update(config=cfg, directionOffset=len(topics), kie=api.secret(kie), social=api.secret(social) if social else None, warning="",
                     balance=credit, creditFloor=2 * api.estimate(cfg["high"]), ideas=[], revision=revision+1)
            c.pop("draftStep", None)
            start = max(time.time() + db.LEAD, max((t["at"] for t in c["tasks"]
                         if t["state"] != "cancelled"), default=0) + 1)
            batch = db.new_tasks(cfg, topics, start, db.skipped_slots(c))
            if quick:
                c["storyReview"] = True
                for task in batch:
                    db.request_story(task, "draft")
            c["tasks"].extend(batch)
            db.channels[c["id"]] = c
        elif action == "run":
            if db.flow_blocked(c):
                raise ValueError("รอให้งานที่กำลังส่งหรือหยุดเสร็จก่อน")
            if any(t.get("editor") for t in c["tasks"] if t["state"] in ("queued", "ready")):
                raise ValueError("รอสรุปเรื่องใน Task ก่อนเริ่มทำงาน")
            if c.get("verifyBeforeRun"):
                if c["active"] or c["revision"] != body["revision"]:
                    raise ValueError("ข้อมูลเปลี่ยน กรุณาเปิดช่องใหม่")
                settings = dict(c["config"])
                connecting.add(c["id"])
                try:
                    credit = await asyncio.wait_for(api.balance(key(c, {}, "kie")), 30)
                    if credit <= 0:
                        raise ValueError("เครดิต KIE หมด")
                    pages = await verify_page(settings, c)
                finally:
                    connecting.discard(c["id"])
                if c["active"] or c["revision"] != body["revision"]:
                    raise ValueError("ข้อมูลเปลี่ยน กรุณาเปิดช่องใหม่")
                c.update(config=settings, balance=credit, pages=pages, person=settings["facebook_person"])
                for task in c["tasks"]:
                    if task["state"] in ("queued", "ready"):
                        task.update(profile=settings["profile"], accounts=settings["accounts"])
            if "person" in c and c["config"].get("method") == "chrome" and (
                    not c["person"] or c["person"] != c["config"].get("facebook_person")
                    or not any(p["id"] == c["config"].get("facebook_page") for p in c["pages"])):
                raise ValueError("ตรวจเพจและสร้างแผนใหม่ก่อนเริ่มงาน")
            if c.get("draftStep"):
                raise ValueError("สร้างรายการ Task ก่อนเริ่มทำงาน")
            if c["active"] or body["revision"] != c["revision"] or db.flow_blocked(c):
                raise ValueError("มีงานกำลังทำหรือแผนเปลี่ยน กรุณาเปิดช่องอีกครั้ง")
            queue = [t for t in c["tasks"] if t["state"] == "queued" and not db.manual_render(t)]
            edits = {i["id"]: i for i in body["tasks"]}
            for t in queue:
                edit = edits[t["id"]]
                if not edit["title"].strip() or not edit["story"].strip():
                    raise ValueError("กรอกชื่อและเนื้อเรื่องให้ครบ")
            for t in queue:
                edit = edits[t["id"]]
                if (t["title"], t["story"]) != (edit["title"], edit["story"]):
                    db.clear_preview(t)
                    t.pop("script", None)
                t.update(title=edit["title"][:120], story=edit["story"][:1200], note="")
            now = time.time()
            # Only clips that have not started need the full production lead time.
            pending = [t for t in c["tasks"] if t["state"] in ("queued", "ready")]
            occupied = {t["at"] for t in c["tasks"] if t["state"] not in ("queued", "ready", "cancelled")}
            deferred = []
            for task in sorted(pending, key=lambda t: (t["state"] != "ready", t["at"])):
                earliest = now + (1 if task["state"] == "ready" or db.manual_render(task) else db.LEAD)
                if task["at"] >= earliest and task["at"] not in occupied:
                    occupied.add(task["at"])
                else:
                    deferred.append((task, earliest))
            skipped = db.skipped_slots(c)
            occupied.update(skipped)
            for task, earliest in deferred:
                task["at"] = next(at for at in db.slots(c["config"], earliest, 60 + 7 * len(skipped)) if at not in occupied)
                occupied.add(task["at"])
            c["tasks"].sort(key=lambda t: t["at"])
            c.update(active=True, warning="", revision=c["revision"]+1)
        else:
            raise ValueError("ไม่พบคำสั่ง")
        db.save(c)
        if action in ("storyEdit", "plan", "deleteTask") or send_edit:
            db.sync_stories()
        if send_edit:
            edit = task["editor"]
            try:
                edit["delivery"] = await api.chat_agent.queue_edit(edit["job"], edit["step"])
            except Exception as exc:
                edit["delivery"] = "manual"
                api.chat_agent.report("queueEdit", exc)
            db.save(c)
        return db.public(c)
    except Exception as e:
        if not isinstance(e, ValueError):
            api.chat_agent.report(action, e)
        return JSONResponse({"error": db.error(e)}, 400)


@app.get("/feedback/{name}")
def feedback(name: str):
    if re.fullmatch(r"[a-f0-9]{32}\.txt", name):
        return FileResponse(db.ROOT / "feedback" / name, filename="VDO-ENG-report.txt")
    return JSONResponse({}, 404)


@app.get("/outputs/{channel}/{task}")
@app.get("/outputs/{channel}/{task}/{asset:path}")
def outputs(channel: str, task: str, asset: str = ""):
    c = db.channels.get(channel)
    row = next((t for t in c["tasks"] if t["id"] == task), None) if c else None
    if not row:
        return JSONResponse({}, 404)
    folder = db.ROOT / channel
    data = studio_steps.manifest(folder, db.task_config(c, row), row)
    if not asset:
        return data
    if asset not in data["images"] and asset not in data["audio"]:
        return JSONResponse({}, 404)
    return FileResponse(studio_steps.run_folder(folder, db.task_config(c, row), row) / asset)


@app.get("/task-versions/{channel}")
def task_versions(channel: str):
    c = db.channels.get(channel)
    if not c:
        return JSONResponse({}, 404)
    return video_library.task_versions(db.ROOT, c)


def library_rows():
    return video_library.rows(db.ROOT, db.channels | db.trash)


@app.get("/videos")
def videos():
    return [{k:v for k,v in r.items() if k in ("id","title","channel","channelName","modified")} for r in library_rows()]


@app.get("/videos/{video}")
def video(video: str):
    row = next((r for r in library_rows() if r["id"] == video),None)
    if row: return FileResponse(row["path"],media_type="video/mp4")
    return JSONResponse({},404)


@app.get("/clip/{channel}/{task}")
def clip(channel: str, task: str, preview: bool = False, previous: bool = False):
    row = next((t for t in db.channels.get(channel, {}).get("tasks", []) if t["id"] == task), None)
    field = "previousPath" if previous else "previewPath" if preview else "file"
    if row and row.get(field):
        path = db.Path(row[field]).resolve()
        if path.is_relative_to((db.ROOT / channel).resolve()) and path.is_file():
            return FileResponse(path, media_type="video/mp4")
    return JSONResponse({}, 404)


@app.get("/{name:path}")
def static(name: str):
    if name in ("", "app.js", "style.css", "studio.css", "Kanit-Regular.ttf", "Kanit-Medium.ttf", "Kanit-SemiBold.ttf",
                "hero.svg", "toon-room.jpg", "toon-stage.jpg", "approved-paper.png") or re.fullmatch(r"previews/(?:[0-9]{1,2}\.gif|picks[12]\.png)", name) or re.fullmatch(r"kie_g\d+a?_[a-z]+\.jpg", name):
        path = api.HERE / (name or "index.html")
        if path.is_file():
            return FileResponse(path)
    return JSONResponse({}, 404)


if __name__ == "__main__":
    import socket
    import sys
    app.state.open_browser = "--open" in sys.argv
    # Own the port before loading any queues, including on a second double-click.
    with socket.socket() as listener:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind(("127.0.0.1", 8863))
        except OSError:
            if app.state.open_browser:
                webbrowser.open(URL)
                sys.exit(0)
            raise
        uvicorn.Server(uvicorn.Config(app, access_log=False)).run(sockets=[listener])
