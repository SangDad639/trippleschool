"""Triple School desktop login. No saved edition grants access on its own."""
import asyncio
import hashlib
import json
import re
import sys
import time
import uuid
import html
from pathlib import Path

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, HTMLResponse

import core
import engine
import providers
import desktop_google

API = "https://be-production-0eef4.up.railway.app/api/programs/vdo-eng-post/auth"
router = APIRouter(prefix="/api/account")
gate = asyncio.Lock()
session = dict(allowed=False, checked=0.0, user=None, error="เข้าสู่ระบบ Triple School ก่อนใช้งาน")
CHECK_SECONDS = 60
MAX_AGE = 90
google_pending = {}
GOOGLE_TTL = 600


def directory():
    return (engine.GUIDE_SOURCE or engine.ROOT) / "desktop-account"


def saved():
    path = directory() / "account.json"
    return core.read(path) if path.exists() else {}


def machine_id():
    if sys.platform == "darwin":
        import mac_env
        return mac_env.machine_id()
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
            return winreg.QueryValueEx(key, "MachineGuid")[0]
    except (ImportError, OSError):
        return None


def device():
    path = directory() / "device.json"
    if not path.exists():
        identifier = machine_id() or uuid.uuid4()
        core.write(path, {"id":hashlib.sha256(str(identifier).encode()).hexdigest()})
    identifier = core.read(path).get("id", "")
    if not re.fullmatch("[a-f0-9]{64}", identifier):
        raise ValueError("ข้อมูลเครื่องไม่ถูกต้อง")
    return identifier


def allowed():
    return session["allowed"] and time.monotonic()-session["checked"] < MAX_AGE


def public():
    verified = bool(session["user"] and session["checked"] > 0 and time.monotonic()-session["checked"] < MAX_AGE)
    return dict(allowed=bool(allowed()), user=session["user"], error=session["error"],
                loggedIn=verified, email=(session["user"] or {}).get("email",""), pro=bool(allowed()),
                registerUrl="https://www.triple-school.com/register",
                buyUrl="https://www.triple-school.com/programs/vdo-eng-post",
                profileUrl="https://www.triple-school.com/profile")


def pause():
    for channel in engine.channels.values():
        if channel.get("active"):
            channel.update(active=False, warning="ตรวจสิทธิ์ Triple School ก่อนรันงานอีกครั้ง")
            engine.save(channel)
        for task in channel.get("tasks", []) + ([channel["pilot"]] if channel.get("pilot") else []):
            if task.get("state") == "making" or task.get("preview") in ("pending","working","waiting"):
                task["stopRequested"] = True
                engine.save(channel)


def lock(message):
    session.update(allowed=False, checked=0.0, error=message)
    pause()


def require():
    if not allowed():
        raise ValueError("เข้าสู่ระบบและตรวจสิทธิ์ Auto Motion Post ก่อนใช้งาน")


async def remote(method, path, body=None, token=""):
    headers = {"X-Device-Id":device()}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        async with httpx.AsyncClient(timeout=25, follow_redirects=False) as client:
            res = await client.request(method, API+path, json=body, headers=headers)
    except httpx.HTTPError:
        raise ValueError("ต่ออินเทอร์เน็ตเพื่อตรวจสิทธิ์ Triple School แล้วลองอีกครั้ง") from None
    try:
        data = res.json()
    except ValueError:
        raise ValueError("ตรวจสิทธิ์ Triple School ไม่สำเร็จ กรุณาลองใหม่") from None
    if not res.is_success:
        code = data.get("code")
        messages = {
            "DEVICE_CHANGED":"บัญชีนี้ล็อกอินจากเครื่องอื่น กรุณาเข้าสู่ระบบใหม่",
            "DEVICE_REQUIRED":"เข้าสู่ระบบบนเครื่องนี้ใหม่อีกครั้ง",
            "GOOGLE_ONLY":"บัญชีนี้สมัครด้วย Google ให้กด “เข้าสู่ระบบด้วย Google”",
            "INVALID_CREDENTIALS":"อีเมลหรือรหัสผ่านไม่ถูกต้อง",
        }
        raise ValueError(messages.get(code, "เข้าสู่ระบบ Triple School ใหม่เพื่อตรวจสิทธิ์"))
    return data


def accept(data, token):
    user = data.get("user")
    if (not isinstance(user, dict) or not isinstance(user.get("id"), int)
            or not isinstance(user.get("email"), str) or user.get("edition") not in ("free","full")
            or not isinstance(token, str) or not token):
        raise ValueError("ข้อมูลสิทธิ์จาก Triple School ไม่ครบ")
    core.write(directory() / "account.json", {"email":user["email"], "token":providers.secret(token)})
    session.update(user={k:user[k] for k in ("id","email","edition")},
                   allowed=user["edition"]=="full", checked=time.monotonic(),
                   error="" if user["edition"]=="full" else "บัญชีนี้ยังไม่มีสิทธิ์ Auto Motion Post ซื้อโปรแกรมหรือใช้สมาชิกรายปีที่ยังไม่หมดอายุ")
    if not session["allowed"]:
        pause()
    return public()


async def check(force=False):
    async with gate:
        if not force and session["checked"] > 0 and time.monotonic()-session["checked"] < CHECK_SECONDS:
            return public()
        try:
            account = saved()
            if not account.get("token"):
                lock("เข้าสู่ระบบ Triple School ก่อนใช้งาน")
                session["user"] = None
                return public()
            token = providers.secret(account["token"], True)
            result = await remote("POST", "/refresh", token=token)
            return accept(result, result.get("token", ""))
        except (ValueError, OSError):
            lock("ตรวจสิทธิ์ไม่สำเร็จ เชื่อมต่ออินเทอร์เน็ตแล้วเข้าสู่ระบบหรือตรวจสิทธิ์อีกครั้ง")
            return public()


async def background():
    while True:
        await asyncio.sleep(CHECK_SECONDS)
        await check(force=True)


async def body(request):
    data = await request.body()
    if len(data)>8192:
        raise ValueError("ข้อมูลยาวเกินไป")
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError("ข้อมูลไม่ถูกต้อง")
    return value


@router.get("")
async def status():
    return await check()


@router.post("/login")
async def login(request: Request):
    try:
        data = await body(request)
        email, password = data.get("email"), data.get("password")
        if (not isinstance(email,str) or not 3<=len(email)<=254 or "@" not in email
                or not isinstance(password,str) or not 1<=len(password)<=512):
            raise ValueError("กรอกอีเมลและรหัสผ่าน Triple School")
        async with gate:
            result = await remote("POST","/login", dict(email=email.strip(),password=password,device_id=device()))
            return accept(result, result.get("token",""))
    except (ValueError, OSError) as exc:
        lock(str(exc))
        return JSONResponse({"error":str(exc)},400)


@router.post("/recheck")
async def recheck():
    return await check(force=True)


@router.get("/google")
@router.post("/google")
async def google_start(request: Request):
    try:
        redirect = "http://127.0.0.1:8863/oauth/google/callback"
        url, state, verifier = desktop_google.google_start(redirect)
        now = time.monotonic()
        for key, pending in list(google_pending.items()):
            if now-pending["at"] > GOOGLE_TTL:
                google_pending.pop(key, None)
        google_pending[state] = dict(verifier=verifier,redirect=redirect,at=now)
        if request.method == "POST":
            try:
                await asyncio.to_thread(desktop_google.open_chrome, url)
            except ValueError:
                google_pending.pop(state, None)
                raise
            return {"opened": True, "expiresIn": GOOGLE_TTL}
        return {"url":url}
    except ValueError as exc:
        return JSONResponse({"error":str(exc)},400)


async def exchange_google(code, verifier, redirect):
    cid, secret = desktop_google.google_client()
    try:
        async with httpx.AsyncClient(timeout=25,follow_redirects=False) as client:
            response = await client.post(desktop_google.GOOGLE_TOKEN_URL,data=dict(
                code=code,client_id=cid,client_secret=secret,code_verifier=verifier,
                redirect_uri=redirect,grant_type="authorization_code"))
        data = response.json()
        if not response.is_success or not isinstance(data.get("id_token"),str):
            raise ValueError()
        return data["id_token"]
    except (httpx.HTTPError,ValueError):
        raise ValueError("Google ไม่ยืนยันการเข้าสู่ระบบ ลองใหม่อีกครั้ง") from None


def install_google_callback(app):
    @app.get("/oauth/google/callback")
    async def google_callback(request: Request):
        query = request.query_params
        pending = google_pending.pop(query.get("state",""),None)
        ok = False
        message = "เข้าสู่ระบบด้วย Google ไม่สำเร็จ กดปุ่มในหน้า Auto Motion Post ใหม่อีกครั้ง"
        if pending and time.monotonic()-pending["at"] <= GOOGLE_TTL and query.get("code") and not query.get("error"):
            try:
                credential = await exchange_google(query["code"],pending["verifier"],pending["redirect"])
                async with gate:
                    result = await remote("POST","/google",dict(credential=credential,device_id=device()))
                    state = accept(result,result.get("token",""))
                ok = True
                message = "เข้าสู่ระบบแล้ว กลับไปที่ Auto Motion Post ได้เลย"
                if not state["allowed"]:
                    message = "เข้าสู่ระบบแล้ว บัญชีนี้ยังไม่มีสิทธิ์ Auto Motion Post"
            except (ValueError,OSError):
                message = "ยืนยันบัญชีกับ Auto Motion Post ไม่สำเร็จ กรุณาลองใหม่"
        color = "#ff9a1f" if ok else "#ff7a7a"
        return HTMLResponse("<!doctype html><meta charset='utf-8'><title>Auto Motion Post</title>"
                            "<body style='background:#121212;color:#eee;font-family:sans-serif;display:grid;place-items:center;height:100vh'>"
                            f"<div style='text-align:center'><h2 style='color:{color}'>{html.escape(message)}</h2>"
                            "<p>ปิดแท็บนี้ได้</p></div></body>", status_code=200 if ok else 400)


@router.post("/logout")
async def logout():
    async with gate:
        try:
            account = saved()
            if account.get("token"):
                await remote("POST","/logout",token=providers.secret(account["token"],True))
        except (ValueError,OSError):
            pass
        (directory() / "account.json").unlink(missing_ok=True)
        session["user"] = None
        lock("ออกจากระบบแล้ว เข้าสู่ระบบก่อนใช้งาน")
        return public()


def install(app):
    app.include_router(router)
    install_google_callback(app)
    assets = {"/build-info","/","/index.html","/account.js","/account.css","/account-view.html","/app.js","/support.js","/operations.js",
              "/operations.css","/style.css","/studio.css","/hero.svg"}

    @app.middleware("http")
    async def protect(request, call_next):
        path = request.url.path
        public_asset = request.method=="GET" and (
            path in assets or re.fullmatch(r"/(?:Kanit-[A-Za-z]+[.]ttf|previews/[A-Za-z0-9_.-]+|kie_g[0-9]+[a-z]?_[a-z]+[.]jpg)",path))
        public_page = path == "/page" and request.method in ("GET", "POST")  # no data: a page is open or not
        public_account = path in ("/api/account","/api/account/login","/api/account/recheck","/api/account/logout")
        public_oauth = (request.method in ("GET","POST") and path=="/api/account/google"
                        or request.method=="GET" and path=="/oauth/google/callback")
        if not public_account and not public_oauth and not public_asset and not public_page:
            if not allowed():
                return JSONResponse({"error":"เข้าสู่ระบบและตรวจสิทธิ์ Auto Motion Post ก่อนใช้งาน","code":"ACCOUNT_REQUIRED"},401)
            if request.method=="POST" and path in ("/action/run","/action/postNow","/action/createPilot","/action/previewClip"):
                await check(force=True)
                if not allowed():
                    return JSONResponse({"error":session["error"],"code":"ACCOUNT_REQUIRED"},403)
        return await call_next(request)

    # Background workers use the same authorization state as HTTP routes.
    tick = engine.tick
    schedule = engine.schedule_drafts
    preview = engine.start_preview
    checkpoint = engine.production_checkpoint
    perform = engine.perform

    def guarded_tick(channel, now):
        if allowed():
            return tick(channel, now)
        pause()

    def guarded_schedule(channel):
        if allowed():
            return schedule(channel)

    def guarded_preview(*args, **kwargs):
        require()
        return preview(*args, **kwargs)

    def guarded_checkpoint(channel, task):
        if not allowed():
            task.update(state="queued",preview="paused",previewNote="รอตรวจสิทธิ์ Triple School",
                        note="รอตรวจสิทธิ์ Triple School")
            engine.save(channel)
            raise asyncio.CancelledError()
        return checkpoint(channel,task)

    async def guarded_perform(channel, action, task, manual=False, **kwargs):
        if action!="poll" and not allowed():
            pause()
            return
        return await perform(channel,action,task,manual=manual,**kwargs)

    engine.tick = guarded_tick
    engine.schedule_drafts = guarded_schedule
    engine.start_preview = guarded_preview
    engine.production_checkpoint = guarded_checkpoint
    engine.perform = guarded_perform
    try:
        import operations
        sync = operations.sync

        async def guarded_sync():
            if allowed():
                return await sync()

        operations.sync = guarded_sync
    except ImportError:
        pass
