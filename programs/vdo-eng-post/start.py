import os
import sys

if __name__ == "__main__" and os.environ.get("VDO_ENG_LAUNCHED") != "1":
    # Opened directly (0.3.6's start-with-Windows shortcut does this): update first, through launch.py,
    # which then runs this file again with VDO_ENG_LAUNCHED=1. Before any heavy import on purpose.
    import runpy
    from pathlib import Path as _Path
    _launcher = _Path(__file__).resolve().with_name("launch.py")
    if _launcher.is_file():
        sys.argv[0] = str(_launcher)
        runpy.run_path(str(_launcher), run_name="__main__")
        sys.exit(0)

if sys.platform == "darwin":
    # Before the imports below: the clip renderer looks for FFmpeg as it loads.
    import mac_env
    mac_env.extend_path()
    mac_env.allow_more_files()

import math
import asyncio
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from playwright.sync_api import TimeoutError as BrowserTimeout
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, HTMLResponse
from pydantic import BaseModel, Field, ValidationError

import studio_steps
import video_library
import engine as db
import providers as api
import accounts
import concept_library as concepts
import facebook_accounts as fb
import operations as ops
import social_accounts
import native_publishing
import support_chat
import desktop_auth

connecting = set()

URL = "http://127.0.0.1:8863"


def guide_saved_key(source):
    """Use a single unambiguous verified key, never a deleted channel's key."""
    from core import read
    encrypted = None
    for path in source.glob("*/state.json"):
        row = read(path)
        if row.get("deletedAt") or not row.get("kieVerified") or not row.get("kie"):
            continue
        if encrypted and api.secret(encrypted, True) != api.secret(row["kie"], True):
            return None
        encrypted = row["kie"]
    return encrypted


def guide_key():
    user = desktop_auth.session.get("user") or {}
    if (db.GUIDE_SOURCE and desktop_auth.allowed() and user.get("id") is not None
            and user["id"] == getattr(app.state, "guide_owner", None)):
        return getattr(app.state, "guide_kie", None)


@asynccontextmanager
async def lifespan(app):
    try:
        await asyncio.to_thread(ops.backup)
    except Exception:
        ops.logging.exception("Startup backup failed")
    db.load()
    owner_email = desktop_auth.saved().get("email") if db.GUIDE_SOURCE else None
    await desktop_auth.check(force=True)
    if db.GUIDE_SOURCE and desktop_auth.allowed() and owner_email and desktop_auth.session["user"]["email"] == owner_email:
        app.state.guide_owner = desktop_auth.session["user"]["id"]
        try:
            app.state.guide_kie = guide_saved_key(db.GUIDE_SOURCE)
        except (OSError, ValueError, TypeError):
            app.state.guide_kie = None
    account_worker = asyncio.create_task(desktop_auth.background())
    for channel in db.channels.values():
        if not channel.get("draftStep") and not channel.get("rolling"):
            channel["rolling"] = True
            if not channel["active"]:
                now = time.time()
                db.align_queue(channel, now)
                db.fill_queue(channel, now)
                channel["revision"] += 1
            db.save(channel)
        if channel.get("verifyBeforeRun") and not channel["active"] and not channel.get("storyReview"):
            scopes = {row.get("scope") for row in channel["config"].get("directions", [])}
            for task in channel["tasks"]:
                if task["state"] == "queued" and task["story"] in scopes and not task.get("editor"):
                    db.request_story(task, "draft")
            channel["storyReview"] = True
            db.save(channel)
    local_worker = asyncio.create_task(ops.background())
    worker = asyncio.create_task(db.scheduler())
    update_worker = asyncio.create_task(watch_updates())
    if getattr(app.state, "open_browser", False):
        # A page left open across a restart or update pings again within PAGE_RETURN_S: no twin.
        asyncio.get_running_loop().call_later(PAGE_RETURN_S, open_unless_page)
    yield
    worker.cancel()
    account_worker.cancel()
    local_worker.cancel()
    update_worker.cancel()


UPDATE_FIRST_CHECK_S = 60
UPDATE_EVERY_S = 6 * 60 * 60
RESTART_EXIT_DELAY_S = 0.5
SHUTDOWN_GRACE_S = 5  # an open video tab must not hold the port past launch.py's wait
# One copy of the app on screen. An open page POSTs /page every PAGE_PING_S (app.js); the user's browser
# opens only when none has, so a page inside the customer's AI, or one left open, never gets a second copy.
PAGE_ALIVE_S = 30
PAGE_RETURN_S = 12
page_seen = None  # time.monotonic() of the last ping from a page


def page_open():
    seen = page_seen
    return seen is not None and time.monotonic() - seen < PAGE_ALIVE_S


def open_unless_page():
    if not page_open():
        open_page(URL)


def current_version():
    try:
        return (api.HERE / "VERSION").read_text(encoding="utf-8-sig").strip()
    except OSError:
        return ""


def find_update():
    """The newer release this account would get, or None. Same feed and rules as launch.py."""
    import launch
    if not launch.updates_enabled():
        return None
    signed_in = launch.account()
    if not signed_in:
        return None
    current = current_version()
    info = launch.check(*signed_in, current)
    return info["latest"] if info and launch.is_newer(info["latest"], current) else None


async def watch_updates():
    """While the app stays open (it starts with Windows), look for a release now and then."""
    await asyncio.sleep(UPDATE_FIRST_CHECK_S)
    while True:
        try:
            app.state.update_latest = await asyncio.to_thread(find_update)
        except Exception:
            ops.logging.exception("Update check failed")
        await asyncio.sleep(UPDATE_EVERY_S)


def busy():
    """A clip is being written, voiced, rendered or posted: restarting now would cut it off."""
    return any(not job.done() for job in list(db.workers.values()))


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(support_chat.router)

# This describes the files loaded by this process, not the latest server release.
from launch_guard import build_info, open_page
LOADED_BUILD = build_info(api.HERE)


@app.get("/build-info")
def loaded_build():
    return LOADED_BUILD


@app.post("/page")
def page_ping():
    """An open page says it is there; a changed build tells it to reload (after an update)."""
    global page_seen
    page_seen = time.monotonic()
    return {"build": LOADED_BUILD["build"]}


@app.get("/page")
def page_state():
    return {"open": page_open()}

desktop_auth.install(app)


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
    motionReference: str = Field(default="", pattern=r"^(?:[a-f0-9]{32})?$")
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
    social_accounts: dict[str, str] = Field(default_factory=dict, max_length=2)
    social_targets: dict[str, str] = Field(default_factory=dict, max_length=2)
    platform_metadata: dict[str, dict] = Field(default_factory=dict, max_length=2)
    theme: str = Field(min_length=1)
    narration: str = Field(default="", max_length=12000)
    narrationName: str = Field(default="", max_length=100)
    seriesNotes: str = Field(default="", max_length=1200)
    tone: str = Field(default="", max_length=1200)
    channelIdea: str = Field(default="", max_length=1200)
    ideaCardsVersion: int = Field(default=0, ge=0, le=3)
    directionSource: str = Field(default="idea", pattern="^(idea|clip|manual)$")
    referenceIds: list[str] = Field(default_factory=list, max_length=5)
    directions: list[dict[str, str]] = Field(default_factory=list)
    selectedDirections: list[str] = Field(default_factory=list)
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
        if cfg["method"] == "chrome":
            if not set(cfg["platforms"]) <= {"facebook", "tiktok", "youtube"}:
                raise ValueError("เลือก Facebook, TikTok หรือ YouTube")
            if "facebook" in cfg["platforms"] and (not cfg["facebook_person"].strip() or not cfg["facebook_page"].isdigit()):
                raise ValueError("เชื่อม Facebook และเลือกเพจก่อนสร้าง Task")
            for field in ("social_accounts", "social_targets", "platform_metadata"):
                if not set(cfg[field]) <= native_publishing.SOCIAL:
                    raise ValueError("ข้อมูลบัญชีแพลตฟอร์มไม่ถูกต้อง")
            for platform in native_publishing.SOCIAL.intersection(cfg["platforms"]):
                if (not re.fullmatch(r"[a-f0-9]{32}", cfg["social_accounts"].get(platform, ""))
                        or not 1 <= len(cfg["social_targets"].get(platform, "")) <= 128):
                    raise ValueError("เชื่อมบัญชีและเลือกช่อง TikTok/YouTube ให้ครบ")
            if len(db.json.dumps(cfg["platform_metadata"], ensure_ascii=False)) > 16000:
                raise ValueError("ข้อมูลแคปชันยาวเกินไป")
        return cfg
    except ValidationError:
        raise ValueError("ตรวจชื่อช่อง โปรไฟล์ ธีม ความยาว วัน และเวลาโพสต์ที่ไม่ซ้ำกัน")

def shared_page_ids(snapshot):
    return sorted({str(page["id"]) for page in snapshot.get("pages", [])})


def remember_shared_pages(result):
    from core import write
    if not result.get("pages"):
        raise ValueError("ยังโหลดรายชื่อเพจไม่ได้ เก็บรายการเดิมไว้แล้ว")
    snapshot = api.shared_facebook.snapshot()
    if not snapshot:
        raise ValueError("การเชื่อมต่อ Facebook เปลี่ยน กรุณาตรวจบัญชีอีกครั้ง")
    # If the load-more control never appeared, the first batch can look
    # complete. Do not replace a verified multi-batch list with that prefix.
    previous = facebook_inventory().get("existing", {})
    if previous.get("cached") and previous.get("owner") == result["owner"]:
        old_ids = [p["id"] for p in previous["pages"]]
        new_ids = [p["id"] for p in result["pages"]]
        if (len(new_ids) <= len(snapshot.get("pages", [])) < len(old_ids)
                and new_ids == old_ids[:len(new_ids)]):
            raise ValueError("Facebook ส่งมาเฉพาะเพจชุดแรก เก็บรายการเดิมไว้ กรุณาโหลดเพจใหม่")
    write((db.GUIDE_SOURCE or db.ROOT) / "facebook-pages-cache.json", {
        "profile": str(api.shared_facebook.profile().resolve()),
        "paginated": True, "syncedAt": time.time(), "sourceIds": shared_page_ids(snapshot),
        "account": {"id": "existing", **{k: result[k] for k in ("person", "pages", "owner")}}})


def facebook_inventory():
    rows = fb.inventory(db.ROOT, db.trash | db.channels, api.shared_facebook.snapshot())
    if "existing" not in rows:
        return rows
    # Shopee's snapshot may only contain the first batch. It is a fallback,
    # never evidence that we finished reading the managed pages.
    row = rows["existing"]
    row["needsRefresh"] = True
    try:
        from core import read
        saved = read((db.GUIDE_SOURCE or db.ROOT) / "facebook-pages-cache.json")
        if (saved.get("paginated") and saved.get("profile") == str(api.shared_facebook.profile().resolve())
                and saved.get("sourceIds") == shared_page_ids(row) and saved["account"].get("pages")):
            age = time.time() - float(saved["syncedAt"])
            rows["existing"] = {**row, **saved["account"], "cached": True,
                                "needsRefresh": not 0 <= age < 3600}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return rows


@app.get("/facebook-accounts")
def facebook_account_list():
    return list(facebook_inventory().values())


@app.get("/social-accounts")
def social_account_list():
    return social_accounts.inventory(db.ROOT)


def account_settings(account, channel):
    row = facebook_inventory().get(account)
    if account and not row:
        raise ValueError("บัญชี Facebook นี้ใช้งานไม่ได้ กรุณาเลือกอีกครั้ง")
    return fb.folder(db.ROOT, account, channel), {
        "person": (row or {}).get("person", ""),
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
    return {"voices": concepts.VOICE_CHOICES, "breakdowns": [] if db.GUIDE_SOURCE else concepts.previous_breakdowns(),
            "hasGuideKey": bool(guide_key()),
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


def verified_kie(c, body):
    warning = "กรุณาตรวจสอบ KIE API Key ที่หน้าบัญชีก่อน"
    if not c or not c.get("kie") or not c.get("kieVerified"):
        raise ValueError(warning)
    saved = key(c, {}, "kie")
    if body.get("kie") and body["kie"] != saved:
        raise ValueError(warning)
    return saved


async def check_kie(c, body):
    if body.get("id") and not c:
        raise ValueError("ไม่พบช่อง")
    if c and c["active"]:
        raise ValueError("พักช่องก่อนตรวจสอบหรือเปลี่ยนคีย์")
    if body.get("useGuideKey") is True and not body.get("kie") and not (c or {}).get("kie"):
        encrypted = guide_key()
        if not encrypted:
            raise ValueError("ไม่พบคีย์ที่บันทึกไว้ กรุณาตรวจสอบบัญชีอีกครั้ง")
        candidate = api.secret(encrypted, True)
    else:
        candidate = key(c or {}, body, "kie")
    previous = c.get("kie") if c else None
    try:
        balance = await api.balance(candidate)
        if not math.isfinite(balance):
            raise ValueError()
    except Exception:
        if (c and previous and not body.get("kie") and c.get("kieVerified")
                and db.channels.get(c["id"]) is c and c.get("kie") == previous and not c["active"]):
            c["kieVerified"] = False
            db.save(c)
        raise ValueError("ตรวจสอบยอด KIE ไม่สำเร็จ ตรวจ API Key และการเชื่อมต่ออินเทอร์เน็ต") from None
    if c is None:
        if "config" not in body:
            return {"balance": balance}
        draft = db.clean_draft(body.get("config") or {})
        draft["name"] = str(draft.get("name") or "ช่องใหม่").strip()[:80] or "ช่องใหม่"
        draft.setdefault("times", ["09:00"])
        c = dict(id=db.uid(), config=draft, tasks=[], active=False, draftStep=1, revision=0)
    elif db.channels.get(c["id"]) is not c or c["active"] or c.get("kie") != previous:
        raise ValueError("ข้อมูลช่องเปลี่ยนแล้ว กรุณาตรวจสอบอีกครั้ง")
    updated = dict(c, kie=api.secret(candidate), kieVerified=True, balance=balance)
    db.save(updated)
    c.update(updated)
    db.channels[c["id"]] = c
    return {"balance": balance, "channel": db.public(c)}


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


async def verify_destinations(cfg, c, *, verify=True):
    pages = c.get("pages", [])
    if "facebook" in cfg["platforms"]:
        if verify:
            pages = await verify_page(cfg, c)
        else:
            cfg["accounts"] = {"facebook": cfg.get("profile") or cfg["name"]}
    else:
        cfg["accounts"] = {}
    if native_publishing.enabled(cfg):
        updated = await social_accounts.validate_config(db.ROOT, cfg, verify=verify)
        cfg.update(updated)
    cfg["profile"] = cfg.get("profile") or cfg["name"]
    return pages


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
    # The UI displays placeholders while the writer creates episodes. Never seed it with a sample plot.
    return [dict(title="กำลังคิดตอนใหม่ · " + (angle or direction.split(" · ")[0])[:90],
                 story="", direction=direction, angle=angle)
            for direction, angle in api.episode_slots(cfg, count)]


def idea_settings(cfg):
    return {k: cfg.get(k) for k in ("directionSource", "channelIdea", "theme", "selectedDirections",
                                   "directions", "narration", "tone")}


def render_settings(cfg):
    return {**idea_settings(cfg), **{k: cfg.get(k) for k in ("template", "motionReference", "voice", "cutStyle", "low", "high", "seriesNotes")}}


def check_lab(c, body):
    if (not c or c["active"] or c.get("deletedAt") or c["revision"] != body.get("revision")
            or c["id"] in connecting or db.channels.get(c["id"]) is not c):
        raise ValueError("พักช่องและเปิดข้อมูลล่าสุดก่อนสร้างต้นแบบ")


idea_deliveries = set()


def idea_text(data):
    result = {}
    for field, limit in (("title", 120), ("story", 1200)):
        value = data.get(field) if isinstance(data, dict) else None
        if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
            raise ValueError("ตรวจชื่อและเรื่องย่อก่อนส่งเข้าแชท")
        result[field] = value.strip()
    return result


def apply_idea_edit(item, proposal):
    item.update(title=proposal["title"], story=proposal["story"])
    item["pilotNotes"] = proposal.get("changes", "")[:1200]
    item["editVersion"] = item.get("editVersion", 0) + 1
    for field in ("opening", "turn", "question", "caption"):
        item.pop(field, None)


async def deliver_idea_edit(c, item, edit):
    try:
        if "items" in edit:
            delivery = await api.chat_agent.queue_edit(edit["job"], "เรื่อง", batch=True)
        else:
            delivery = await api.chat_agent.queue_edit(edit["job"], "เรื่อง", idea=True)
    except Exception as exc:
        delivery = "manual"
        api.chat_agent.report("queueEdit", exc)
    if (db.channels.get(c["id"]) is c and item.get("editor") is edit
            and (item is c.get("pilotLab") or any(row is item for row in c.get("pilotLab", {}).get("items", [])))):
        edit["delivery"] = delivery
        db.save(c)


async def pilot_action(c, action, body):
    check_lab(c, body)
    lab = c.get("pilotLab", {})
    batch = action == "pilotStoryEdit" and body.get("scope") == "all"
    if lab.get("editor") and not batch and action != "stopPilot":
        raise ValueError("เลือกใช้ชุดใหม่หรือชุดเดิมก่อน")
    if action == "pilotStoryEdit":
        index = body.get("index")
        if not lab or body.get("deck") != lab["id"]:
            raise ValueError("เปิดชุดไอเดียล่าสุดก่อนแก้เรื่อง")
        cfg = config(body["config"])
        if idea_settings(cfg) != idea_settings(lab["config"]):
            raise ValueError("แนวทางเปลี่ยนแล้ว คิดไอเดียใหม่ก่อนแก้เรื่อง")
        if batch:
            if len(lab["items"]) != 10 or any(row.get("editor") for row in lab["items"]):
                raise ValueError("ตรวจเรื่องที่กำลังปรับก่อนปรับทั้งหมด")
            item = lab
        elif type(index) is int and 0 <= index < len(lab["items"]):
            item = lab["items"][index]
        else:
            raise ValueError("เลือกเรื่องที่ต้องการปรับ")
        edit = item.get("editor", {})
        op = body.get("op")
        if op == "discuss":
            if edit and edit.get("delivery") != "manual":
                return db.public(c)
            if not edit:
                if batch:
                    rows = body.get("items")
                    if not isinstance(rows, list) or len(rows) != len(lab["items"]):
                        raise ValueError("เลือกชุดไอเดียให้ครบ 10 เรื่อง")
                    snapshot = [dict(index=i, direction=row.get("direction", cfg["theme"]),
                                     angle=row.get("angle", ""), **idea_text(text))
                                for i, (row, text) in enumerate(zip(lab["items"], rows), 1)]
                    db.request_story(lab, "discuss")
                    lab["editor"]["items"] = snapshot
                else:
                    item.update(idea_text({**item, **body}))
                    item.update(id=db.uid(), state="queued", seconds=cfg["high"], config=cfg)
                    db.request_story(item, "discuss")
            item["editor"].update(step="เรื่อง", delivery="sending")
        elif edit and edit.get("job") == body.get("job") and op in ("accept", "cancel"):
            if op == "accept":
                if not edit.get("proposal"):
                    raise ValueError("รอฉบับใหม่ก่อน")
                if batch:
                    if len(edit["proposal"]) != len(lab["items"]):
                        raise ValueError("รอฉบับใหม่ให้ครบทั้งชุด")
                    for row, proposal in zip(lab["items"], edit["proposal"]):
                        ops.learn(c,"avoid",row["title"])
                        apply_idea_edit(row, proposal)
                else:
                    ops.learn(c,"avoid",item["title"])
                    apply_idea_edit(item, edit["proposal"])
            item.pop("editor", None)
        else:
            raise ValueError("ตรวจสถานะการแก้เรื่องอีกครั้ง")
        c["revision"] += 1
        db.save(c)
        db.sync_stories()
        if op == "discuss":
            job = asyncio.create_task(deliver_idea_edit(c, item, item["editor"]))
            idea_deliveries.add(job)
            job.add_done_callback(idea_deliveries.discard)
        return db.public(c)
    pilot = c.get("pilot")
    if action == "stopPilot":
        if not pilot or body.get("pilotId") != pilot["id"]:
            raise ValueError("ต้นแบบเปลี่ยนแล้ว")
        await db.pause_clip(c, pilot)
        return db.public(c)
    if any(k[0] == c["id"] for k in db.workers):
        raise ValueError("รอให้งานที่กำลังสร้างเสร็จก่อน")
    cfg = config(body["config"])
    if cfg["method"] != "chrome" or not cfg["narration"].strip():
        raise ValueError("เลือกบัญชีและวิธีเล่าก่อน")
    if action == "pilotIdeas":
        import ref_flow
        if any(row.get("editor") for row in lab.get("items", [])):
            raise ValueError("ตรวจเรื่องที่กำลังปรับก่อนคิดใหม่")
        history = c["tasks"] + lab.get("items", [])
        studio = ref_flow.idea_studio(lab, cfg)
        idea_key = verified_kie(c, body) if api.uses_reference(cfg) else None
        offset = c.get("directionOffset", 0) if cfg["theme"] == c["config"].get("theme") else 0
        items = []
        for _ in range(3):
            remaining = 10 - len(items)
            recent = history + items
            items.extend(await api.topics(idea_key, dict(db.story_config(c, cfg), history=recent, referenceStudio=studio,
                                                     directionOffset=offset + len(items)),
                                          [t["title"] for t in recent], remaining))
            if len(items) == 10:
                break
        check_lab(c, body)
        if len(items) != 10:
            raise ValueError("ยังได้ไอเดียไม่ครบ 10 เรื่อง กดคิดใหม่อีกครั้ง")
        c["pilotLab"] = dict(id=db.uid(), config=cfg, items=items, offset=offset)
        if studio:
            c["pilotLab"]["studio"] = studio
    else:
        index = body.get("index")
        if (not lab or body.get("deck") != lab["id"] or type(index) is not int or not 0 <= index < len(lab["items"])
                or idea_settings(cfg) != idea_settings(lab["config"])):
            raise ValueError("แนวทางเปลี่ยนแล้ว กดคิด 10 ไอเดียใหม่ก่อน")
        item = dict(lab["items"][index])
        if item.get("editor"):
            raise ValueError("เลือกใช้ฉบับใหม่หรือใช้เรื่องเดิมก่อนสร้างต้นแบบ")
        for field, limit in (("title", 120), ("story", 1200)):
            value = body.get(field, item[field])
            if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
                raise ValueError("ตรวจชื่อและเรื่องย่อของต้นแบบ")
            if value.strip() != item[field]:
                item["caption"] = ""
            item[field] = value.strip()
        notes = body.get("notes", item.get("pilotNotes", ""))
        if not isinstance(notes, str) or len(notes) > 1200:
            raise ValueError("ระบุข้อแก้ไม่เกิน 1,200 ตัวอักษร")
        kie = verified_kie(c, body)
        same = (pilot and pilot["deck"] == lab["id"] and pilot["index"] == index and
                pilot.get("ideaVersion", 0) == item.get("editVersion", 0) and
                render_settings(pilot["config"]) == render_settings(cfg) and
                pilot["title"] == item["title"] and pilot["story"] == item["story"] and
                pilot.get("pilotNotes", "") == notes)
        if same and pilot["state"] == "ready" and db.Path(pilot["file"]).is_file():
            folder = db.ROOT / c["id"]
            if (studio_steps.run_folder(folder, cfg, pilot) ==
                    studio_steps.run_folder(folder, cfg, pilot, production=True)):
                return db.public(c)
        if not same or pilot["state"] != "queued":
            video_library.archive_pilot(c)
            pilot = db.new_episode(cfg, item, draw=c.setdefault("trialDurationDraw", {}))
            c["trialCursor"] = c.get("trialCursor", 0) + 1
            pilot.update(deck=lab["id"], index=index, pilotNotes=notes,
                         ideaVersion=lab["items"][index].get("editVersion", 0))
            if notes:
                pilot["stepNotes"] = {"ข้อแก้ต้นแบบ": notes}
            if item.get("script") and all(item[k] == lab["items"][index][k] for k in ("title", "story")):
                pilot["adaptedScript"] = dict(title=pilot["title"], story=pilot["story"],
                                              seconds=pilot["seconds"], text=item["script"])
        ops.learn(c,"likes",item["title"])
        db.start_preview(c, pilot, kie)
        c["pilot"] = pilot
        if lab.get("studio"):
            lab["studio"]["index"] = index
        lab["config"] = cfg
    c["revision"] += 1
    db.save(c)
    return db.public(c)


def approved_pilot(c, body, cfg):
    pilot = c.get("pilot")
    lab = c.get("pilotLab")
    if not pilot and not lab and not body.get("pilotId"):
        return None
    if (not pilot or not lab or pilot["deck"] != lab["id"] or body.get("pilotId") != pilot["id"]
            or pilot.get("preview") != "done" or pilot["state"] != "ready"
            or render_settings(cfg) != render_settings(pilot["config"]) or not db.Path(pilot["file"]).is_file()
            or lab.get("editor") or lab["items"][pilot["index"]].get("editor")
            or lab["items"][pilot["index"]].get("editVersion", 0) != pilot.get("ideaVersion", 0)):
        raise ValueError("ตรวจคลิปต้นแบบที่ตรงกับการตั้งค่าก่อนวางคิว")
    return pilot


def ref_check(c, body):
    check_lab(c, body)
    if any(k[0] == c["id"] for k in db.workers) or any(
            t["state"] in ("sending", "making", "pending") for t in c["tasks"]):
        raise ValueError("รอคลิปที่กำลังผลิตหรือส่งให้เสร็จก่อน")
    if c.get("pilotLab", {}).get("editor") or any(
            t.get("editor") for t in c.get("pilotLab", {}).get("items", [])):
        raise ValueError("สรุปการแก้ไขเดิมก่อนเปลี่ยนต้นแบบ")


async def ref_action(c, action, body):
    import ref_flow
    ref_check(c, body)
    base = body["config"]
    if action == "refStart":
        row = ref_flow.cached(body.get("reference"))
        if not row:
            raise ValueError("กรุณาวิเคราะห์คลิปก่อน")
        studio = ref_flow.new_studio(row)
        cfg = config(ref_flow.settings(base, studio))
        items = [dict(item, direction=cfg["theme"]) for item in studio["episodes"]]
        index = 0
    else:
        lab = c.get("pilotLab", {})
        cfg = config(base)
        index = body.get("index")
        if (not lab.get("studio") or lab["id"] != body.get("deck") or type(index) is not int
                or not 0 <= index < len(lab["items"]) or idea_settings(cfg) != idea_settings(lab["config"])
                or cfg["motionReference"] != lab["studio"]["reference"] or not cfg["template"].startswith("[Reference] ")):
            raise ValueError("เปิดต้นแบบและเลือกเรื่องที่ต้องการปรับอีกครั้ง")
        items = db.copy.deepcopy(lab["items"])
        item = items[index]
        for field, limit in (("title",120), ("story",1200), ("pilotNotes",1200)):
            value = body.get(field, item.get(field, ""))
            if not isinstance(value, str) or len(value) > limit or (field != "pilotNotes" and not value.strip()):
                raise ValueError("ตรวจชื่อเรื่องและข้อแก้ไขอีกครั้ง")
            item[field] = value.strip()
        studio = ref_flow.context(ref_flow.idea_studio(lab, cfg) or lab["studio"], cfg, items, index)
        rendered = None
        if (pilot := c.get("pilot")) and pilot["state"] == "ready" and pilot["index"] == index:
            rendered = studio_steps.manifest(db.ROOT / c["id"], pilot["config"], pilot)["script"]
        update = await ref_flow.discuss(studio, body.get("message"), rendered, api_key=verified_kie(c, body))
        ref_check(c, body)
        if all(update[k] == studio[k] for k in ("episodes","direction","notes","script")):
            lab["studio"].update(messages=update["messages"], index=index)
            c["revision"] += 1
            db.save(c)
            return db.public(c)
        cfg = config(ref_flow.settings(cfg, update, previous=studio))
        if update["episodes"] != studio["episodes"]:
            items = [dict(item, direction=cfg["theme"]) for item in update["episodes"]]
            index = update["index"]
        items[index].update(pilotNotes=update["notes"], script=update["script"])
        for row in items:
            row["direction"] = cfg["theme"]
        studio = update
    video_library.archive_pilot(c)
    c.pop("pilot", None)
    c["pilotLab"] = dict(id=db.uid(), config=cfg, items=items, offset=0,
                         studio=dict(index=index, model=studio.get("model"), acceptedExamples=studio.get("acceptedExamples"),
                                     **{k:studio[k] for k in ("reference","speech","summary","shots","messages")}))
    c["revision"] += 1
    db.save(c)
    return db.public(c)



@app.post("/action/{action}")
async def handle(action: str, request: Request):
    try:
        if action == "analyze":
            async with request.form() as form:
                field = form.get("field", "template")
                if field not in ("theme", "template", "studio"):
                    raise ValueError("เลือกสิ่งที่จะใช้จากคลิปอ้างอิง")
                c = db.channels.get(form.get("id"), {})
                kie = verified_kie(c, form)
                return await api.analyze(kie, form.get("url", ""), form.get("video"), field,
                                         form.get("reference", ""), refresh=form.get("refresh") == "1")
        body = await request.json()
        if action in ("socialConnect", "socialVerify"):
            platform = body.get("platform")
            account = body.get("account") or ""
            if platform not in native_publishing.SOCIAL or (account and not re.fullmatch(r"[a-f0-9]{32}", str(account))):
                raise ValueError("เลือกบัญชี TikTok หรือ YouTube ให้ถูกต้อง")
            if action == "socialConnect":
                return await social_accounts.connect(db.ROOT, platform, account)
            return await social_accounts.verify(db.ROOT, platform, account)
        if action == "directions":
            if body.get("references") and not body.get("idea"):
                return await api.suggest_directions(body, api_key=verified_kie(db.channels.get(body.get("id")), body))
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
                    {"shared":account=="existing","owner":"" if account=="existing" else row.get("owner",""),
                     "inventory_refresh":True,"person":row.get("person")}, folder)
                if account != "existing":
                    fb.remember(folder,result)
                else:
                    remember_shared_pages(result)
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
        if action in ("refStart", "refChat"):
            verified_kie(c, body)
            return await ref_action(c, action, body)
        if not c and action not in ("plan", "draft", "analyze", "feedback", "checkKey", "connect", "checkAccounts", "facebookLogin", "voicePreview"):
            raise ValueError("ไม่พบช่อง")
        if action in ("pilotIdeas", "createPilot", "stopPilot", "pilotStoryEdit"):
            return await pilot_action(c, action, body)
        if action in ("taskSettings", "useVideo", "postNow", "retryIdentity"):
            task = next((t for t in c["tasks"] if t["id"] == body.get("task")), None)
            retry = action == "retryIdentity"
            if retry and (not task or not db.safe_retry(c,task)):
                raise ValueError("ยืนยันไม่ได้ว่าหยุดก่อนเผยแพร่ ตรวจโพสต์บนเพจก่อน")
            adding = action == "useVideo" and body.get("createTask") is True
            if (c["id"] in connecting or c["active"] or c["revision"] != body.get("revision") or
                    any(k[0] == c["id"] for k in db.workers) or
                    (not adding and not retry and (not task or task["state"] not in ("queued","ready")))):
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
                if at != task["at"] and (at <= time.time() or any(t is not task and t["at"] == at and t["state"] not in ("cancelled", "reserve") for t in c["tasks"])):
                    raise ValueError("เลือกเวลาในอนาคตที่ไม่ซ้ำกับงานอื่น")
                resizing = seconds != task["seconds"]
                needs_render = resizing or any(cfg[k] != original.get(k, "") for k in allowed if k != "motionName")
                if (at != task["at"] and (task["state"] != "ready" or needs_render)
                        and at < time.time() + db.LEAD):
                    raise ValueError("งานที่ยังต้องผลิตต้องตั้งเวลาล่วงหน้า 2 ชั่วโมง หรือสร้างคลิปให้พร้อมก่อนเลือกเวลาใกล้กว่านี้")
                if resizing and body.get("publishAfterResize") is True:
                    if not db.same_destination(c["config"], task.get("config")):
                        raise ValueError(db.DESTINATION_WARNING)
                    if c["config"].get("method") == "chrome":
                        verified = dict(c["config"])
                        connecting.add(c["id"])
                        try:
                            await verify_destinations(verified, c)
                        finally:
                            connecting.discard(c["id"])
                        if (c["active"] or c["revision"] != body["revision"] or any(k[0] == c["id"] for k in db.workers)
                                or not db.same_destination(verified, c["config"])):
                            raise ValueError("คิวเปลี่ยนแล้ว ตรวจ Task อีกครั้ง")
                        if verified.get("facebook_owner"):
                            c["config"]["facebook_owner"] = verified["facebook_owner"]
                if resizing:
                    prior = {k: db.copy.deepcopy(task[k]) for k in
                             ("title", "story", "seconds", "postText", "caption", "settings", "config", "stepNotes", "adaptedScript")
                             if k in task}
                    prior["savedAt"] = time.time()
                    task.setdefault("storyVersions", []).append(prior)
                    script = studio_steps.manifest(db.ROOT / c["id"], original, task)["script"]
                    prior["script"] = script
                if needs_render:
                    db.clear_preview(task)
                if cfg["tone"] != original.get("tone", ""):
                    task.pop("adaptedScript", None)
                if at != task["at"]:
                    task["fixedTime"] = True
                task.pop("deliveryClaimedAt", None)
                task.update(postText=text.strip(),settings={k:cfg[k] for k in allowed},seconds=seconds,at=at)
                if resizing:
                    db.request_story(task, "resize")
                    task["editor"].update(originalSeconds=prior["seconds"], originalStory=prior["story"],
                                          originalScript=script, postAfterResize=body.get("publishAfterResize") is True)
                c["tasks"].sort(key=lambda t:t["at"])
            elif action == "useVideo":
                row = next((r for r in library_rows() if r["id"] == body.get("video")),None)
                if not row or (task and task.get("editor")):
                    raise ValueError("เลือกคลิปและสรุปข้อแก้ไขก่อน")
                if adding:
                    if body.get("task") or c.get("draftStep"):
                        raise ValueError("เลือกช่องที่ตั้งค่าแล้วก่อนเพิ่ม Task")
                    at = body.get("at")
                    if (type(at) not in (int, float) or not time.time() < at < 253402214400 or at % 60
                            or any(t["at"] == at and t["state"] not in ("cancelled", "reserve") for t in c["tasks"])):
                        raise ValueError("เลือกเวลาในอนาคตที่ไม่ซ้ำกับงานอื่น")
                    task = dict(db.new_episode(c["config"], row), at=at, fixedTime=True)
                target = video_library.copy_into(db.ROOT / c["id"], row)
                db.clear_preview(task)
                task.update(state="ready",file=str(target),preview="done",previewPath=str(target),
                            note="มีคลิปแล้ว · รอโพสต์",postText=db.post_text(row),caption=row["caption"],title=row["title"],
                            story=row["story"],direction=row["direction"])
                if row["seconds"]:
                    task["seconds"]=row["seconds"]
                if adding:
                    c["tasks"].append(task)
                    db.align_queue(c, time.time())
            else:
                initial = task["state"]
                create = task["state"] == "queued" and body.get("create") is True
                if not db.same_destination(c["config"], task.get("config")):
                    raise ValueError(db.DESTINATION_WARNING)
                if task.get("editor") or (not create and not retry and (task["state"] != "ready" or not db.Path(task.get("file","")).is_file())):
                    raise ValueError("ต้องมีคลิปพร้อมโพสต์ก่อน")
                connecting.add(c["id"])
                try:
                    if c["config"].get("method") == "chrome":
                        verified = dict(c["config"])
                        await verify_destinations(verified, c)
                        if not db.same_destination(verified, c["config"]):
                            raise ValueError(db.DESTINATION_WARNING)
                        if verified.get("facebook_owner"):
                            c["config"]["facebook_owner"] = verified["facebook_owner"]
                        if retry:
                            if not db.safe_retry(c,task) or await asyncio.to_thread(ops.duplicate,c,task):
                                raise ValueError("พบคลิปซ้ำหรือมีหลักฐานการส่ง ตรวจเพจก่อน")
                        c["config"].update(accounts=verified["accounts"],facebook_person=verified["facebook_person"])
                    if (c["active"] or c["revision"] != body.get("revision") or task["state"] != initial
                            or task.get("editor") or any(k[0] == c["id"] for k in db.workers)):
                        raise ValueError("คิวเปลี่ยนแล้ว ตรวจ Task อีกครั้ง")
                    if create:
                        task.update(preview="pending",previewNote="สร้างแล้วโพสต์ทันที",postAfterRender=True)
                    else:
                        if retry:
                            if not db.safe_retry(c,task):
                                raise ValueError("สถานะโพสต์เปลี่ยนแล้ว")
                            for field in ("recovery","sentAt","publishStage","note","notSubmitted","resultAt"):
                                task.pop(field,None)
                            c["warning"]=""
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
            return await check_kie(c, body)
        if c and c["id"] in connecting:
            raise ValueError("รอการเชื่อมต่อบัญชีให้เสร็จก่อน")
        if action == "facebookLogin":
            account = "local:" + db.uid()
            folder = fb.folder(db.ROOT, account, "")
            async with fb.lock(account, "inventory"):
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
                    elif account == "existing" and action == "facebookPages":
                        remember_shared_pages(result)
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
            draft = db.clean_draft(body["config"])
            name = str(draft.get("name", "")).strip()[:80]
            if not name or body["step"] not in (1, 2, 3):
                raise ValueError("กรอกชื่อช่องก่อนบันทึก")
            if c and not c.get("draftStep"):
                raise ValueError("ช่องนี้มีแผนงานแล้ว")
            if body["step"] > 1:
                verified_kie(c, body)
            c = c or dict(id=db.uid(), tasks=[], active=False, revision=0)
            if body["step"] == 1 and body.get("kie"):
                c.update(kie=api.secret(body["kie"].strip()), kieVerified=False)
            if value := str(body.get("social", "")).strip()[:1000]:
                c["social"] = api.secret(value)
            c.update(config={**draft, "name": name}, draftStep=body["step"])
            if lab := c.get("pilotLab"):
                lab["config"].update({k: draft[k] for k in ("voice", "low", "high") if k in draft})
            db.save(c)
            db.channels[c["id"]] = c
            return db.public(c)
        if action in ("retry", "checkPost", "resolvePost") and c and native_publishing.enabled(c["config"]):
            task = next((t for t in c["tasks"] if t["id"] == body.get("task")), None)
            platform = body.get("platform")
            if task is None or not task.get("nativePublishing") or platform not in task["platforms"]:
                raise ValueError("เลือกปลายทางของ Task ที่ส่งแล้ว")
            if (c["active"] and action != "checkPost") or any(k[0] == c["id"] for k in db.workers):
                raise ValueError("พักช่องและรอให้งานที่กำลังส่งเสร็จก่อนตรวจหรือส่งใหม่")
            if not db.same_destination(c["config"], task.get("config")):
                raise ValueError(db.DESTINATION_WARNING)
            if action == "checkPost":
                await native_publishing.check(db.ROOT / c["id"], c["config"], task, lambda: db.save(c), platform=platform)
            elif action == "resolvePost":
                if body.get("confirm") is not True or body.get("outcome") not in ("not_found", "found"):
                    raise ValueError("ยืนยันหลังตรวจหน้า Posts/Studio รวมงานที่กำลังประมวลผลและฉบับร่างก่อน")
                if body["outcome"] == "found":
                    native_publishing.resolve_found(db.ROOT / c["id"], c["config"], task,
                        platform, body.get("url", ""), lambda: db.save(c))
                else:
                    native_publishing.resolve_not_found(db.ROOT / c["id"], c["config"], task,
                        platform, lambda: db.save(c))
            else:
                if not native_publishing.retryable(task.get("results", {}).get(platform, {})):
                    raise ValueError("ส่งใหม่ได้เฉพาะปลายทางที่ยืนยันว่าล้มเหลวแล้ว")
                revision = c["revision"]
                connecting.add(c["id"])
                try:
                    if platform in native_publishing.SOCIAL:
                        if native_publishing.account_key(c["config"], platform) in db.blocked_social_accounts(exclude=task):
                            raise ValueError("บัญชีนี้มีงานที่ยังไม่ทราบผล ตรวจงานเดิมก่อนส่งเพิ่ม")
                        await social_accounts.verify(db.ROOT, platform, c["config"]["social_accounts"][platform])
                    if (c["active"] or c["revision"] != revision or any(k[0] == c["id"] for k in db.workers)
                            or not db.same_destination(c["config"], task.get("config"))
                            or not native_publishing.retryable(task.get("results", {}).get(platform, {}))):
                        raise ValueError("คิวเปลี่ยนแล้ว กรุณาเปิดผลการส่งอีกครั้ง")
                finally:
                    connecting.discard(c["id"])
                task["state"] = "sending"
                job = asyncio.create_task(db.perform(c, "publish", task, manual=True, platform=platform, retry=True))
                db.workers[(c["id"], task["id"])] = job
                def release(completed):
                    key = (c["id"], task["id"])
                    if db.workers.get(key) is completed:
                        db.workers.pop(key)
                job.add_done_callback(release)
            c["revision"] += 1
            db.save(c)
            return db.public(c)
        if action == "retry":
            task = next((t for t in c["tasks"] if t["id"] == body.get("task")), None)
            if task is None or task["state"] not in ("failed", "partial") or not task.get("request"):
                raise ValueError("ลองใหม่ได้เฉพาะงานที่ยืนยันแล้วว่าบางแพลตฟอร์มล้มเหลว")
            if not db.same_destination(c["config"], task.get("config")):
                raise ValueError(db.DESTINATION_WARNING)
            if task["profile"] != c["config"]["profile"] or (task.get("accounts") and
                    task["accounts"] != c["config"].get("accounts")):
                raise ValueError("โปรไฟล์ปลายทางเปลี่ยน กรุณาตรวจสอบโพสต์จาก Upload-Post")
            task.pop("recovery", None)
            task.update(state="sending", retry_started=time.time())
            db.save(c)
            try:
                response = await api.retry(key(c, {}, "social"), task["request"])
                task.update(state="pending", request=response["request_id"], poll=0,
                            note="กำลังส่งใหม่เฉพาะแพลตฟอร์มที่ล้มเหลว")
                task["results"] = {p: r for p, r in task["results"].items() if r["ok"] or r.get("draft")}
            except Exception as exc:
                task.update(state="unknown", note="ตรวจผลการส่งซ้ำจาก Upload-Post")
                db.flag_post_issue(task, exc)
                c.update(active=False, warning=task["note"])
            db.save(c)
            return db.public(c)
        send_edit = False
        if action == "schedule":
            if (c["active"] or c.get("draftStep") or c["revision"] != body.get("revision")
                    or any(k[0] == c["id"] for k in db.workers)):
                raise ValueError("พักช่องและตรวจตารางล่าสุดก่อนเปลี่ยนเวลา")
            checked = config(dict(c["config"], days=body.get("days"), times=body.get("times")))
            db.change_schedule(c, checked, time.time())
            db.sync_stories()
            return db.public(c)
        elif action == "deleteTask":
            task = next((t for t in c["tasks"] if t["id"] == body.get("task")), None)
            if not task or c["revision"] != body.get("revision") or task["state"] not in ("queued", "ready"):
                raise ValueError("คิวเปลี่ยนแล้ว กรุณาเปิดรายการอีกครั้ง")
            if (db.manual_render(task) or task.get("stopRequested") or task.get("postAfterRender")
                    or (c["id"], task["id"]) in db.workers):
                raise ValueError("รอให้หยุดสร้างคลิปก่อนลบ Task")
            # Keep the render paths and captions available to the video library.
            task["state"] = "cancelled"
            task.pop("editor", None)
            db.fill_queue(c, time.time())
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
            elif op == "retryDraft" and editor.get("failed") and editor["mode"] in ("draft", "resize"):
                editor.pop("failed")
                editor.pop("retryAt", None)
                editor["job"] = db.uid()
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
                task.pop("deliveryClaimedAt", None)
                if task["state"] == "making" or task.get("repairContinuation"):
                    await db.pause_clip(c,task)
        elif action == "plan":
            cfg = config(body["config"])
            c = c or dict(id=db.uid(), tasks=[], active=False, revision=0)
            db.check_queue_destination(c, cfg)
            revision = c["revision"]
            if body.get("revision", revision) != revision:
                raise ValueError("คิวเปลี่ยนแล้ว กรุณาเปิด Task อีกครั้ง")
            if c["active"] or any(k[0] == c["id"] for k in db.workers) or any(
                    t["state"] == "pending" for t in c["tasks"]):
                raise ValueError("หยุดช่องและรอให้งานที่กำลังส่งหรือผลิตเสร็จก่อน")
            quick = cfg["method"] == "chrome" and body.get("previewPlan") is True
            kie = verified_kie(c, body) if c.get("kieVerified") or (quick and c.get("draftStep")) else key(c, body, "kie")
            pilot = approved_pilot(c, body, cfg)
            social = ""
            if cfg["method"] == "chrome":
                pages = await verify_destinations(cfg, c, verify=not quick)
            else:
                social = key(c, body, "social")
                cfg["accounts"] = await api.accounts(social, cfg["profile"], cfg["platforms"])
            credit = c.get("balance") if quick else await api.balance(kie)
            if not quick and credit <= 0:
                raise ValueError("เครดิต KIE หมด")
            kept = sum(t["state"] in db.OPEN_STATES or t["state"] == "reserve" for t in c["tasks"])
            count = max(0, db.queue_size(cfg) - kept)
            topics = []
            previous = [t["title"] for t in c["tasks"]]
            same_series = cfg.get("selectedDirections") and cfg["selectedDirections"] == c.get("config", {}).get("selectedDirections")
            offset = c.get("directionOffset", 0) if same_series else 0
            if pilot:
                if not quick:
                    raise ValueError("กรุณาวางคิวจากหน้าคอนเซปต์")
                lab = c["pilotLab"]
                if studio_steps.directed(cfg) and not cfg.get("seriesNotes"):
                    import ref_flow
                    studio = ref_flow.idea_studio(lab, cfg) or {}
                    cfg["seriesNotes"] = (studio.get("acceptedExamples") or {}).get("sharedNotes", "")[:1200]
                offset = lab["offset"]
                # A trial is library-only, including earlier trials from this idea set.
                tested = {p["index"] for p in c.get("pilotVideos", {}).values() if p.get("deck") == lab["id"]}
                tested.add(pilot["index"])
                order = [item for i, item in enumerate(lab["items"]) if i not in tested]
                topics = order[:count]
                if count > len(order):
                    topics.extend(preview_topics(dict(cfg, directionOffset=offset + len(lab["items"])), previous, count - len(order)))
            elif quick:
                topics = preview_topics(dict(cfg, directionOffset=offset), previous, count)
            while not quick and len(topics) < count:
                batch = await api.topics(kie, dict(db.story_config(c, cfg), directionOffset=offset + len(topics), history=c["tasks"] + topics), previous + [t["title"] for t in topics],
                                         min(12, count - len(topics)))
                topics.extend(batch[:count - len(topics)])
            if c["active"] or revision != c["revision"]:
                raise ValueError("ข้อมูลเปลี่ยน กรุณาเปิดช่องใหม่")
            for t in c["tasks"]:
                if "config" not in t:
                    t["config"] = db.copy.deepcopy(c["config"])
            if cfg["method"] == "chrome" and "facebook" in cfg["platforms"] and not quick:
                previous_account = facebook_inventory().get("channel:" + c["id"])
                if previous_account and cfg["facebook_account"]:
                    previous_folder = db.ROOT / c["id"]
                    if not (previous_folder / "account.json").exists():
                        fb.remember(previous_folder, {**previous_account, "owner": ""})
                c.update(shared=cfg["shared"], person=cfg["facebook_person"], pages=pages)
            c["verifyBeforeRun"] = quick
            c.update(config=cfg, directionOffset=offset + len(topics), kie=api.secret(kie), social=api.secret(social) if social else None, warning="",
                     balance=credit, creditFloor=2 * api.estimate(cfg["high"]), ideas=[], revision=revision+1)
            c.pop("draftStep", None)
            now = time.time()
            c["rolling"] = True
            db.align_queue(c, now, reschedule=True)
            c["ideas"] = topics
            batch = db.fill_queue(c, now, drafts=False)
            if pilot:
                video_library.archive_pilot(c)
                c["ideas"] = order[count:]
                c["directionOffset"] = offset + len(lab["items"]) + max(0, count - len(order))
                del c["pilot"], c["pilotLab"]
            if quick:
                c["storyReview"] = True
                for task in (batch[len(order):] if pilot else batch):
                    db.request_story(task, "draft")
            db.channels[c["id"]] = c
        elif action == "run":
            db.check_queue_destination(c, c["config"])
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
                    credit = c.get("balance")
                    if any(t["state"] == "queued" and not db.manual_render(t) and not db.render_progress(c, t)
                           for t in c["tasks"]):
                        credit = await asyncio.wait_for(api.balance(key(c, {}, "kie")), 30)
                        if credit <= 0:
                            raise ValueError("เครดิต KIE หมด")
                    pages = await verify_destinations(settings, c)
                finally:
                    connecting.discard(c["id"])
                if c["active"] or c["revision"] != body["revision"]:
                    raise ValueError("ข้อมูลเปลี่ยน กรุณาเปิดช่องใหม่")
                db.check_queue_destination(c, settings)
                c.update(config=settings, balance=credit, pages=pages, person=settings["facebook_person"])
                for task in c["tasks"]:
                    if task["state"] in ("queued", "ready"):
                        task.update(profile=settings["profile"], accounts=settings["accounts"])
            if "person" in c and c["config"].get("method") == "chrome" and "facebook" in c["config"]["platforms"] and (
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
            db.align_queue(c, now)
            db.fill_queue(c, now)
            c["rolling"] = True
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


ops.install(app, verify_destinations, verified_kie)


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
    if c and c.get("pilot", {}).get("id") == task:
        row = c["pilot"]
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
    c = db.channels.get(channel, {})
    row = next((t for t in c.get("tasks", []) if t["id"] == task), None)
    if c.get("pilot", {}).get("id") == task:
        row = c["pilot"]
    field = "previousPath" if previous else "previewPath" if preview else "file"
    if row and row.get(field):
        path = db.Path(row[field]).resolve()
        if path.is_relative_to((db.ROOT / channel).resolve()) and path.is_file():
            return FileResponse(path, media_type="video/mp4")
    return JSONResponse({}, 404)


@app.get("/api/update")
def update_status():
    return {"current": current_version(), "latest": getattr(app.state, "update_latest", None), "busy": busy()}


@app.post("/api/update/restart")
async def update_restart():
    """Close and reopen through launch.py, which installs the release before the app comes back."""
    if not getattr(app.state, "update_latest", None):
        return JSONResponse({"error": "ยังไม่มีเวอร์ชั่นใหม่"}, 409)
    if busy():
        return JSONResponse({"error": "มีคลิปกำลังทำอยู่ รอให้เสร็จก่อนแล้วค่อยอัปเดต"}, 409)
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    env = {k: v for k, v in os.environ.items() if k != "VDO_ENG_LAUNCHED"}
    env["VDO_ENG_RESTART"] = "1"
    # Outside any AI app's job, so closing that AI does not stop the update half-way.
    import outside_job
    log = None
    if sys.platform == "darwin":  # the only trace when the app does not come back
        log = api.HERE / "build" / "update.log"
        log.parent.mkdir(exist_ok=True)
    outside_job.start([windowless if windowless.is_file() else exe, api.HERE / "launch.py", "--open"],
                      cwd=api.HERE, env=env, log=log)
    server = getattr(app.state, "server", None)
    if server is not None:
        asyncio.get_running_loop().call_later(RESTART_EXIT_DELAY_S, setattr, server, "should_exit", True)
    return {"ok": True, "latest": app.state.update_latest}


@app.get("/reference-video/{key}")
def ref_video(key: str):
    try:
        return FileResponse(api.reference_style.source_for(key), media_type="video/mp4")
    except ValueError:
        return JSONResponse({},404)


@app.get("/{name:path}")
def static(name: str):
    if name in ("", "account.js", "account.css", "account-view.html", "support.js", "operations.js", "operations.css", "app.js", "style.css", "studio.css", "Kanit-Regular.ttf", "Kanit-Medium.ttf", "Kanit-SemiBold.ttf",
                "hero.svg", "toon-room.jpg", "toon-stage.jpg", "approved-paper.png") or re.fullmatch(r"previews/(?:(?:[0-9]{1,2}|100|101|102|103|104|105|106)\.gif|picks[12]\.png)", name) or re.fullmatch(r"kie_g\d+a?_[a-z]+\.jpg", name):
        path = api.HERE / (name or "index.html")
        if not name and db.GUIDE_SOURCE:
            return HTMLResponse(path.read_text(encoding="utf8").replace('<html lang="th">', '<html lang="th" data-guide-workspace>', 1))
        if path.is_file():
            return FileResponse(path)
    return JSONResponse({}, 404)


if __name__ == "__main__":
    import socket
    if "--guide" in sys.argv:
        db.GUIDE_SOURCE = db.ROOT
        db.ROOT = db.GUIDE_SOURCE / "guide-workspace"
        ops.DEST = db.ROOT / "exports"
    app.state.open_browser = "--open" in sys.argv
    # Own the port before loading any queues, including on a second double-click.
    with socket.socket() as listener:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        elif sys.platform == "darwin":
            # Pages the old server closed hold the port for half a minute after an update. A program
            # already listening on this address still stops us; launch_guard looks at the port first.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", 8863))
        except OSError:
            if app.state.open_browser and "--require-current" not in sys.argv:
                from launch_guard import main as launch_current
                sys.exit(launch_current())
            raise
        app.state.server = uvicorn.Server(uvicorn.Config(app, access_log=False, timeout_graceful_shutdown=SHUTDOWN_GRACE_S))
        app.state.server.run(sockets=[listener])
