"""MV Studio local server.

Serves the wizard UI and a small JSON API. The UI only collects input; the actual work is done by
Claude (skill `mv-studio`), which watches `projects/` for new jobs and writes progress back to each
project's status.json. The KIE API key never leaves this machine.

Request contract (CSRF / DNS-rebinding guard, see Handler.guard):
  every request   Host must be exactly 127.0.0.1:<port> or localhost:<port>
  every POST      header `X-MV-Studio: 1`; an Origin header, if sent, must be http://127.0.0.1:<port>
                  or http://localhost:<port>. POST bodies need a Content-Length.

Endpoints
  GET  /api/kie/status            -> {connected, credit, masked}
  POST /api/kie/check   {key}     -> verify with KIE, save to .env
  POST /api/kie/reset             -> forget the saved key
  POST /api/upload?name=f.jpg     -> raw body saved to library/uploads, returns {url, path}
  GET  /api/library               -> library.json
  POST /api/library               -> overwrite library.json
  GET  /api/projects              -> [status summaries]
  POST /api/jobs        {...}     -> create project, returns {id}
  GET  /api/jobs/<id>             -> status.json
  POST /api/jobs/<id>/command     -> append {gate, action, note, ...} to commands.jsonl
  GET  /api/jobs/<id>/timeline    -> the storyboard page's data (tools/editor_api.py); /reshoot?start=&end= -> prices
  POST /api/jobs/<id>/timeline {rev, request, op} | /assemble | /reshoot | /reshoot/cancel | /reprice
  GET  /projects/<id>/<file>      -> project outputs (images, audio, video)
  POST /api/projects/trash {ids} | /api/trash/restore {ids} | /api/trash/delete {ids};  GET /api/trash
  POST /api/jobs/<id>/session     -> simple mode: {manual, command}; config.json auto_launch: opens a Claude window
  GET  /api/account               -> Triple School login, access state (tools/entitlement.py) and install progress
  POST /api/account/login {email, password} | /api/account/logout | /api/account/recheck (after buying)
  GET  /api/account/google -> {url} Google sign-in; Google returns to GET /oauth/google/callback (PKCE, loopback;
                              a plain browser GET, so it passes the Host guard and needs no X-MV-Studio header)
  GET  /api/feedback              -> {messages, aiOnline, handled}   💬 chat (answered by the user's own AI)
  POST /api/feedback {kind, text, images[≤5 uploads]} | /api/feedback/send {n} (report -> school backend)
  POST /api/feedback/image?name=x.png -> like /api/upload, images only: works without the purchase
  GET  /api/feedback/remote       -> what the team did with this account's reports
On launch the app and (for buyers) the pro pack update themselves first — tools/cloud.py.

MV Studio is paid only. Every button that makes or changes something asks the server first (tools/entitlement.py);
opening finished work needs just a login and works offline.
"""
import datetime
import hashlib
import html
import http.server
import json
import math
import os
import re
import shutil
import socket
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import processutil as subprocess

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import statusio  # noqa: E402  (tools/statusio.py: locked read-modify-write of status.json)
import reviews
import cloud  # noqa: E402  (tools/cloud.py: Triple School account + self-update)
import entitlement  # noqa: E402  (tools/entitlement.py: may this account make something right now)
import editor_api  # noqa: E402  (tools/editor_api.py: storyboard page)
import artists  # noqa: E402  (tools/artists.py: singers and bands kept for the next song)
import modes  # noqa: E402  (tools/modes.py: what a project makes)
import studio_api  # noqa: E402  (tools/studio_api.py: project tools)
import teaser  # noqa: E402  (tools/teaser.py: cut from a finished MV)
import paths  # noqa: E402  (tools/paths.py: names from the page stay inside one folder)
import feedback  # noqa: E402  (tools/feedback.py: 💬 แจ้งปัญหา / เสนอความคิดเห็น chat)

UI_DIR = ROOT / "ui"
PROJECTS = ROOT / "projects"
TRASH = PROJECTS / ".trash"  # deleted projects wait here until restored or deleted for good
LIBRARY = ROOT / "library"
ENV_FILE = ROOT / ".env"
CONFIG_FILE = ROOT / "config.json"
BUY_URL = "https://www.triple-school.com/programs/mv-studio"
REGISTER_URL = "https://www.triple-school.com/register"
# Folder Claude windows open in (where the user's Claude Code permissions live). Saved in config.json
# on first run, then always reused — see load_claude_cwd().
CLAUDE_CWD = Path.home()
TRANSCRIPTS = Path.home() / ".claude" / "projects"
HEARTBEAT_S = 15  # legacy: old watch.py --job touched .alive every 2 s while the window listened
LAUNCH_GRACE_S = 90  # a window opened this recently counts as open (Claude takes a while to start)
LEGACY_QUIET_S = 1800  # old-protocol windows: transcript touched within 30 min = still open
PREFERRED_PORT = 8765
KIE_CREDIT_URL = "https://api.kie.ai/api/v1/chat/credit"
MAX_BODY = 1024 * 1024
MAX_UPLOAD = 200 * 1024 * 1024
CHUNK = 1 << 20
STATUS_READ_RETRY_S = 0.5  # read-only status reads retry briefly; launch_session uses statusio.read (5 s, raises)
THAI_CHARS = "฀-๿"  # Thai vowel/tone marks are not \w, keep the whole block
SAFE_NAME = re.compile(rf"[^\w.\-{THAI_CHARS}]+")
SLUG = re.compile(r"[^a-z0-9]+")
TITLE_UNSAFE = re.compile(rf"[^\w .\-·{THAI_CHARS}]")
JOB_ID = re.compile(r"^[a-z0-9-]{3,80}$")
SESSION_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
UPLOAD_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp3", ".wav", ".m4a", ".ogg", ".flac",
              ".mp4", ".mov", ".webm", ".txt", ".md"}
INLINE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp3", ".wav", ".m4a", ".ogg", ".flac",
              ".mp4", ".mov", ".webm", ".mkv", ".m4v"}  # everything else is served as a download
ACTIONS = {"approve", "redo", "chat", "redo_clip", "open_folder"}
NO_CLAUDE = "ไม่พบโปรแกรม Claude Code ในเครื่อง"
# Changes whenever start.py changes, so a newer launch can replace an outdated server (the UI is read from disk per request).
VERSION = str(int(Path(__file__).stat().st_mtime))
# An open MV Studio page asks /api/agent every 8 s. Open the user's browser only when no page does, so an AI
# that shows the page in its own window, or a page left open across a restart, never gets a second copy.
PAGE_ALIVE_S = 30
PAGE_RETURN_S = 9  # after a (re)start, an open page comes back within one poll
page_seen = None  # time.monotonic() of the last poll from a page


def page_open():
    return page_seen is not None and time.monotonic() - page_seen < PAGE_ALIVE_S


def open_unless_page(url):
    if not page_open():
        webbrowser.open(url)


class HttpError(Exception):
    def __init__(self, code, msg, state=""):
        super().__init__(msg)
        self.code, self.state = code, state


class LaunchError(Exception):
    pass


SYNC = {"busy": "", "error": "", "done": ""}  # full-pack install started from the UI (login / recheck)
SYNC_LOCK = threading.Lock()


def sync_pro_in_background():
    """After login or "ซื้อแล้ว ตรวจสิทธิ์": fetch + install the pro pack if the account owns it (can take minutes)."""
    if not SYNC_LOCK.acquire(blocking=False):
        return
    SYNC.update(busy="กำลังตรวจสิทธิ์...", error="", done="")

    def work():
        try:
            done = cloud.sync(include_app=False, log=lambda m: SYNC.update(busy=m))
            SYNC["done"] = f"ติดตั้งโปรแกรมเวอร์ชัน {done['pro']} แล้ว" if done["pro"] else ""
        except Exception as e:  # shown in the UI; never crash the server
            SYNC["error"] = str(e)
        finally:
            SYNC["busy"] = ""
            entitlement.forget()
            SYNC_LOCK.release()
    threading.Thread(target=work, daemon=True).start()


GOOGLE_PENDING = {}  # state -> (PKCE verifier, redirect uri, created) for sign-ins started from the UI
GOOGLE_PENDING_TTL = 600
GOOGLE_CALLBACK = "/oauth/google/callback"
_google_lock = threading.Lock()


def google_done_page(ok, message):
    color = "#ff9a1f" if ok else "#ff7a7a"
    return (f"<!doctype html><meta charset='utf-8'><title>MV Studio</title>"
            f"<body style='background:#121212;color:#eee;font-family:sans-serif;display:grid;place-items:center;height:100vh'>"
            f"<div style='text-align:center'><h2 style='color:{color}'>{html.escape(message)}</h2>"
            f"<p>กลับไปที่หน้า MV Studio ได้เลย · ปิดแท็บนี้ได้</p></div>"
            f"<script>setTimeout(() => window.close(), 1500)</script></body>").encode("utf-8")


PAGE_CHECK_S = 60  # the page asks often; the server is asked again this often unless someone presses ตรวจสิทธิ์
DENIED_CODE = {"signed_out": 401, "needs_install": 409, "unreachable": 503}  # every other refusal: 403
OPEN_POSTS = {"/api/account/login", "/api/account/logout", "/api/account/recheck", "/api/shutdown", "/api/kie/reset",
              "/api/feedback", "/api/feedback/send"}  # signing in, closing, removing the key, asking for help
LOGIN_POSTS = re.compile(r"/api/jobs/[^/]+/open|/api/feedback/image")  # these need a login, not a purchase
EDITOR_PATH = re.compile(r"/api/jobs/([^/]+)/(" + "|".join(sorted(map(re.escape, {*editor_api.GETS, *editor_api.POSTS}), key=len, reverse=True)) + ")")
VIEW_APIS = {"/api/recent-media", "/api/library", "/api/projects", "/api/trash", "/api/artists"}  # plus /api/jobs/<id>


def account_state(fresh=False):
    access = entitlement.evaluate(max_age=0 if fresh else PAGE_CHECK_S)  # may end a dead session: read it first
    return {**cloud.status(), **SYNC, "access": access, "buyUrl": BUY_URL, "registerUrl": REGISTER_URL}


def require_entitled():
    """Refuse unless the server says, now, that this account may make things."""
    try:
        entitlement.require("app")
    except entitlement.Denied as e:
        raise HttpError(DENIED_CODE.get(e.state, 403), str(e), e.state) from e


def require_login():
    """Looking at finished work needs a login, not a purchase, and works offline."""
    if not cloud.load_account():
        raise HttpError(401, entitlement.MESSAGES["signed_out"], "signed_out")


def validate_job(job):
    def reject(message):
        raise HttpError(400, message)

    if not isinstance(job, dict) or any(not isinstance(job.get(k), dict)
                                        for k in ("models", "song", "style", "budget", "scenes")):
        reject("ข้อมูลสร้างงานไม่ครบ กรุณาโหลดหน้าใหม่")
    models, song, style, budget = (job[k] for k in ("models", "song", "style", "budget"))
    checks = job.get("checkpoints", {})
    if not isinstance(checks, dict) or any(type(v) is not bool for v in checks.values()):
        reject("กรุณาตรวจจุดหยุดให้ตรวจอีกครั้ง")
    if models.get("video") != "HappyWan" or models.get("videoRes") not in ("480P", "720P", "1080P"):
        reject("เลือก HappyWan และความละเอียดที่รองรับ")
    if style.get("aspect") not in ("16:9", "9:16", "1:1") or style.get("videoMode") not in ("parts45", "clips"):
        reject("ตรวจสัดส่วนภาพและวิธีสร้างคลิป")
    try:
        mode = modes.check(style)
    except reviews.Blocked as e:
        reject(str(e))
    if any(type(budget.get(k)) not in (int, float) or not (budget[k] > 0 or mode["kind"] == "pictures" and budget[k] == 0)
           or (isinstance(budget[k], float) and not math.isfinite(budget[k]))
           for k in ("capCredits", "estimate")) or budget["estimate"] > budget["capCredits"]:
        reject("ตรวจเพดานเครดิต ต้องมากกว่า 0 และไม่น้อยกว่าราคาประเมิน")
    reserve = budget.get("reserveCredits", 0)
    if type(reserve) not in (int, float) or not 0 <= reserve <= budget["capCredits"] - budget["estimate"]:
        reject("เงินที่กันไว้แก้งานต้องไม่เกินส่วนที่เหลือจากราคาประเมิน")
    scenes = job["scenes"]
    if scenes.get("mode") == "custom" and not str(scenes.get("text") or "").strip():
        reject("กรอกฉากที่ต้องการ")
    if song.get("mode") == "new":
        if type(song.get("seconds")) is not int or not 30 <= song["seconds"] <= 480:
            reject("กำหนดความยาวเพลง 30–480 วินาที")
        link, file = song.get("reference"), song.get("referenceFile")
        if not any(str(x or "").strip() for x in (song.get("story"), song.get("lyrics"), link, file)):
            reject("เพิ่มเรื่องของเพลง เนื้อเพลง หรือเพลงอ้างอิง")
        if song.get("genre") == "เหมือนเพลงอ้างอิง" and not (link or file):
            reject("เลือกเพลงอ้างอิงก่อน")
        if len(str(song.get("lyrics") or "")) > 5000:
            reject("เนื้อเพลงยาวเกิน 5,000 ตัวอักษร")
    elif song.get("mode") == "have":
        link, file = song.get("link"), song.get("file")
        if not (link or file):
            reject("เพิ่มเพลงก่อน")
    else:
        reject("เลือกที่มาของเพลง")
    if link and (file or not isinstance(link, str) or not re.fullmatch(r"https?://[^/\s?#]+[^\s]*", link, re.I)):
        reject("เลือกไฟล์หรือลิงก์เพลงที่ถูกต้องอย่างใดอย่างหนึ่ง")


def load_claude_cwd():
    """The saved Claude folder; on first run take MV_CLAUDE_CWD or the launch folder (home if that is ROOT) and save it."""
    try:
        cfg = statusio.read(CONFIG_FILE, {})
    except Exception:
        cfg = None  # unreadable config: don't overwrite it
    saved = (cfg or {}).get("claude_cwd") if isinstance(cfg, dict) else None
    if isinstance(saved, str) and Path(saved).is_dir():
        return Path(saved)
    cwd = Path(os.getcwd()).resolve()
    chosen = Path(os.environ.get("MV_CLAUDE_CWD") or (Path.home() if cwd == ROOT else cwd))
    if isinstance(cfg, dict):
        try:
            statusio.update(CONFIG_FILE, lambda c: dict(c if isinstance(c, dict) else {}, claude_cwd=str(chosen)), default={})
        except Exception:
            traceback.print_exc()
    return chosen


def read_key():
    if not ENV_FILE.exists():
        return ""
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith("KIE_API_KEY="):
            return line.split("=", 1)[1].strip()
    return ""


def kie_credit(key):
    req = urllib.request.Request(KIE_CREDIT_URL, headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read())
    if data.get("code") != 200:
        raise ValueError(data.get("msg") or "KIE rejected the key")
    return data["data"]


OEMBED = {
    ("youtube.com", "youtu.be"): "https://www.youtube.com/oembed?format=json&url=",
    ("open.spotify.com",): "https://open.spotify.com/oembed?url=",
    ("tiktok.com",): "https://www.tiktok.com/oembed?url=",
}
NO_OEMBED = {("facebook.com", "fb.watch"): "Facebook", ("instagram.com",): "Instagram"}  # need a token; downloaded by the worker anyway


def host_is(host, domains):
    return any(host == d or host.endswith("." + d) for d in domains)


def ref_info(url):
    """Title/artist of a reference link via the platform's public oEmbed (metadata only, no audio)."""
    try:
        parts = urllib.parse.urlsplit(url.strip())
        host = (parts.hostname or "").lower()
    except ValueError:
        parts, host = None, ""
    if not parts or parts.scheme not in ("http", "https"):
        host = ""
    for domains, endpoint in OEMBED.items():
        if host_is(host, domains):
            try:
                req = urllib.request.Request(endpoint + urllib.parse.quote(url, safe=""), headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    d = json.loads(r.read())
                return {"ok": True, "title": d.get("title", ""), "author": d.get("author_name", "")}
            except Exception:
                return {"ok": False, "error": "เปิดลิงก์นี้ไม่ได้ ลองก๊อปลิงก์ใหม่"}
    for domains, site in NO_OEMBED.items():
        if host_is(host, domains):
            return {"ok": True, "title": f"คลิปจาก {site}", "author": ""}
    return {"ok": False, "error": "รองรับลิงก์ YouTube, TikTok, Facebook, Instagram และ Spotify"}


THAI = re.compile(r"[฀-๿]")
CODE_BLOCK = re.compile(r"```.*?```", re.S)
_narr_cache = {}  # transcript path -> (bytes parsed, [messages])


def worker_transcript(d, job_id):
    """The Claude Code session working this job: its recorded session id, else the transcript named in .claimed."""
    t = transcript_of(session_of(d))
    if t:
        return t
    parts = read_text(d / ".claimed").split(maxsplit=2)
    if len(parts) == 3 and parts[2].endswith(".jsonl") and Path(parts[2]).is_file():
        return Path(parts[2])
    return None  # never scan every transcript on disk (GBs, seconds per poll)


PERMISSION_QUIET_S = 20     # a tool call with no result this long = probably a permission prompt in the window
LONG_TOOL_QUIET_S = 300     # ... unless the call itself asked for a long timeout (ffmpeg, demucs, waits)
TAIL_BYTES = 256 * 1024


def waiting_in_window(d, job_id):
    """The project's Claude window is stuck on something only the user can click (permission prompt / question).

    Read from its transcript: the newest tool call has no result yet and nothing was written for a while.
    Returns {"kind": "permission"|"question", "what": short text, "since": seconds} or None.
    """
    f = worker_transcript(d, job_id)
    if not f:
        return None
    try:
        quiet = time.time() - f.stat().st_mtime
        if quiet < PERMISSION_QUIET_S:
            return None
        with open(f, "rb") as fh:
            fh.seek(max(0, f.stat().st_size - TAIL_BYTES))
            lines = fh.read().decode("utf-8", errors="ignore").splitlines()[1:]
    except OSError:
        return None
    calls, done = {}, set()
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        content = (e.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for c in content:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "tool_use":
                calls[c.get("id")] = c
            elif c.get("type") == "tool_result":
                done.add(c.get("tool_use_id"))
    pending = [c for cid, c in calls.items() if cid not in done]
    if not pending:
        return None
    c = pending[-1]
    inp = c.get("input") or {}
    if c.get("name") == "AskUserQuestion":
        return {"kind": "question", "what": "AI ถามคำถามในหน้าต่าง", "since": int(quiet)}
    if (inp.get("timeout") or 0) > 120000 and quiet < LONG_TOOL_QUIET_S:
        return None  # a long job (render, separation) is just running
    what = inp.get("description") or inp.get("command") or inp.get("file_path") or c.get("name") or ""
    return {"kind": "permission", "what": str(what)[:90], "since": int(quiet)}


def narration(d, job_id, since):
    """What the worker Claude wrote to the user (Thai text only, no thinking/code), to mirror into the UI chat."""
    f = worker_transcript(d, job_id)
    if not f:
        return []
    size = f.stat().st_size
    offset, msgs = _narr_cache.get(f, (0, []))
    if size < offset:  # file replaced/truncated
        offset, msgs = 0, []
    if size > offset:
        with open(f, "rb") as fh:  # read only what was appended since last time
            fh.seek(offset)
            chunk = fh.read()
        complete = chunk[: chunk.rfind(b"\n") + 1]  # leave a half-written last line for next time
        offset += len(complete)
        msgs = list(msgs)
        for line in complete.decode("utf-8", errors="ignore").splitlines():
            msgs.extend(narration_of_line(line))
        _narr_cache[f] = (offset, msgs)
    return [m for m in msgs if m["at"] >= since]


def narration_of_line(line):
    try:
        e = json.loads(line)
    except ValueError:
        return []
    if not isinstance(e, dict) or e.get("type") != "assistant" or e.get("isSidechain"):
        return []
    content = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
    out = []
    for c in content if isinstance(content, list) else []:
        if not isinstance(c, dict) or c.get("type") != "text" or not isinstance(c.get("text"), str):
            continue
        text = CODE_BLOCK.sub("", c["text"]).strip()
        if text and THAI.search(text):
            ts = str(e.get("timestamp", ""))
            try:  # transcript is UTC; job times are local
                ts = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
            except ValueError:
                pass
            out.append({"from": "claude", "text": text, "at": ts})
    return out


MEDIA_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".mp3", ".wav", ".m4a"}
RECENT_HOURS = 48
RECENT_LIMIT = 6


def recent_media():
    """Newest audio/video files the user already has in Downloads (nothing is downloaded by us)."""
    folder = Path.home() / "Downloads"
    cutoff = datetime.datetime.now().timestamp() - RECENT_HOURS * 3600
    files = [f for f in folder.glob("*") if f.suffix.lower() in MEDIA_EXT and f.is_file() and f.stat().st_mtime > cutoff]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return [{"name": f.name, "path": str(f), "mb": round(f.stat().st_size / 1e6, 1), "video": f.suffix.lower() not in {".mp3", ".wav", ".m4a"},
             "when": datetime.datetime.fromtimestamp(f.stat().st_mtime).strftime("%d/%m %H:%M")} for f in files[:RECENT_LIMIT]]


def mask(key):
    return f"{key[:4]}••••••••{key[-4:]}" if len(key) > 8 else "••••"


def read_text(path, default=""):
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return default


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def read_status(d, default=None):
    """status.json of a project dir, or `default` if it can't be read. Never writes anything back.

    Short retry only (busy / half-written file): this runs on every UI poll, and statusio.read's
    5 s retry would stall polling on a file that is permanently broken.
    """
    fallback = {} if default is None else default
    deadline = time.time() + STATUS_READ_RETRY_S
    while True:
        try:
            st = json.loads((d / "status.json").read_text(encoding="utf-8"))
            return st if isinstance(st, dict) else fallback
        except (PermissionError, ValueError):
            if time.time() > deadline:
                return fallback
            time.sleep(0.02)
        except OSError:
            return fallback


def safe_title(title):
    """Title fit for a window/session name: letters (incl. Thai), digits, space . - · only."""
    return TITLE_UNSAFE.sub("", str(title or ""))[:50].strip() or "MV"


def new_job_id(title):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = SLUG.sub("-", title.lower()).strip("-")[:30].strip("-") or "mv"
    return f"{stamp}-{slug}"


STALE_S = 30 * 60  # running/waiting, no AI window on it, untouched this long = stuck (shown as "ค้าง")


def is_stale(d, st):
    if st.get("state") not in ("running", "waiting", "queued") or worker_alive(d):
        return False
    try:
        age = time.time() - datetime.datetime.fromisoformat(str(st.get("updated"))).timestamp()
    except ValueError:
        return False
    return age > STALE_S


def summary(f):
    st = read_status(f.parent)
    st["id"] = f.parent.name
    out = {k: st.get(k) for k in ("id", "title", "state", "progress", "preview", "updated", "meta", "message")}
    out["stale"] = is_stale(f.parent, st)
    out["canTeaser"] = st.get("state") == "done" and teaser.available(f.parent)
    return out


def ids_of(body):
    ids = body.get("ids") or []
    if not isinstance(ids, list) or not all(isinstance(i, str) and JOB_ID.match(i) for i in ids):
        raise ValueError("bad ids")
    return ids


def trash_projects(ids):
    """Move projects into .trash; a job a live Claude window is working on is left alone."""
    TRASH.mkdir(exist_ok=True)
    moved, skipped = [], []
    for i in ids:
        d = PROJECTS / i
        if not d.is_dir():
            skipped.append({"id": i, "reason": "ไม่พบงาน"}); continue
        if read_status(d).get("state") in ACTIVE and worker_alive(d):
            skipped.append({"id": i, "reason": "AI กำลังทำงานนี้อยู่"}); continue
        try:
            shutil.move(str(d), str(TRASH / i))
            (TRASH / i / ".trashed").write_text(now(), encoding="utf-8")
            moved.append(i)
        except OSError:
            skipped.append({"id": i, "reason": "มีไฟล์เปิดค้างอยู่ ปิดวิดีโอแล้วลองใหม่"})
    return {"moved": moved, "skipped": skipped}


def restore_projects(ids):
    done, skipped = [], []
    for i in ids:
        src, dst = TRASH / i, PROJECTS / i
        if not src.is_dir() or dst.exists():
            skipped.append({"id": i, "reason": "กู้คืนไม่ได้"}); continue
        try:
            shutil.move(str(src), str(dst))
        except OSError:
            skipped.append({"id": i, "reason": "มีไฟล์เปิดค้างอยู่"}); continue
        (dst / ".trashed").unlink(missing_ok=True)
        done.append(i)
    return {"moved": done, "skipped": skipped}


def purge_projects(ids):
    done, skipped = [], []
    for i in ids:
        d = TRASH / i
        if not d.is_dir():
            skipped.append({"id": i, "reason": "ไม่พบในถังขยะ"}); continue
        try:
            shutil.rmtree(d)
            done.append(i)
        except OSError:
            skipped.append({"id": i, "reason": "มีไฟล์เปิดค้างอยู่"})
    return {"moved": done, "skipped": skipped}


ACTIVE = ("running", "waiting")


def session_of(d):
    """This project's Claude session id: status.json "session", else the transcript that claimed it."""
    sid = read_status(d).get("session")
    if isinstance(sid, str) and SESSION_ID.match(sid):
        return sid
    parts = read_text(d / ".claimed").split(" ", 2)
    stem = Path(parts[2]).stem if len(parts) > 2 and parts[2].endswith(".jsonl") else None
    return stem if stem and SESSION_ID.match(stem) else None


def transcript_of(sid):
    return next(TRANSCRIPTS.glob(f"*/{sid}.jsonl"), None) if sid and SESSION_ID.match(sid) else None


def watch_lock_held(lock_file):
    """True if another process (watch.py --job) holds the exclusive lock on byte 0 of .watch.lock."""
    try:
        fh = open(lock_file, "rb+")
    except FileNotFoundError:
        return False
    except OSError:
        return True  # exists but can't even be opened: somebody has it
    with fh:
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh, fcntl.LOCK_UN)
        except OSError:
            return True
    return False


WORKER_QUIET_S = 20 * 60  # simple mode: the AI calls watch.py --next between steps; quiet this long = gone


def auto_launch():
    """config.json "auto_launch": true = the server opens a Claude window per project. Default: the user
    opens the AI (Claude Code or Codex) and types /mv-studio — simple, nothing launches behind their back."""
    cfg = statusio.read(CONFIG_FILE, {})
    return isinstance(cfg, dict) and cfg.get("auto_launch") is True


LISTENER_QUIET_S = 30  # watch.py --next-job polls every 2 s and is re-run right after each WAIT


def listener_info():
    """The AI waiting for the next ▶ (watch.py --next-job): {alive, agent, imageTool}."""
    raw = read_text(PROJECTS / ".listener", "")
    try:
        info = json.loads(raw) if raw.startswith("{") else {"t": float(raw or 0)}
    except ValueError:
        info = {}
    alive = time.time() - float(info.get("t") or 0) < LISTENER_QUIET_S
    tool = info.get("imageTool") if info.get("imageTool") in ("gpt-image", "nano-banana") else None
    return {"alive": alive, "agent": info.get("agent") if alive else None, "imageTool": tool if alive else None}


def listener_alive():
    """Some AI window is running `watch.py --next-job` right now (ready to take the next ▶)."""
    return listener_info()["alive"]


def worker_alive(d):
    """True while this project's Claude window is listening (watch.py holds .watch.lock) or was just launched."""
    try:
        if watch_lock_held(d / ".watch.lock"):
            return True
        if (d / ".claimed").exists() and time.time() - float(read_text(d / ".alive", "0") or 0) < WORKER_QUIET_S:
            return True  # simple mode: between two `watch.py --next` calls the AI is working
        st = read_status(d)
        opened = st.get("sessionOpened")
        if isinstance(opened, str) and opened and time.time() - datetime.datetime.fromisoformat(opened).timestamp() < LAUNCH_GRACE_S:
            return True  # just launched — Claude is still starting; don't open a second window
        if (d / ".watch.lock").exists() or st.get("watchLock"):
            return False  # new protocol: lock not held = nobody listening
        # legacy windows (started before .watch.lock existed): old heartbeat, else recent transcript activity
        if time.time() - float(read_text(d / ".alive", "0") or 0) < HEARTBEAT_S:
            return True
        t = transcript_of(session_of(d))
        return bool(t) and time.time() - t.stat().st_mtime < LEGACY_QUIET_S
    except (OSError, ValueError):
        return False


DUP_WINDOW_S = 30
_job_lock = threading.Lock()  # recent_same_job + project creation must not interleave


def bust(url):
    """/projects/... URL + ?v=<file mtime>: a file regenerated under the same name reloads in the browser."""
    if not isinstance(url, str) or not url.startswith("/projects/"):
        return url
    path = url.split("?", 1)[0]
    try:
        v = int((PROJECTS / urllib.parse.unquote(path[len("/projects/"):])).stat().st_mtime)
    except (OSError, ValueError):
        return url
    return f"{path}?v={v}"


FILE_GROUPS = [("final", "ผลงาน"), ("clips", "คลิป"), ("story", "เรื่องราว"), ("design/cast", "นักแสดง"),
               ("design/locations", "ฉาก"), ("design/props", "พร็อพ"), ("design", "ออกแบบ"), ("song", "เพลง"),
               ("reference", "MV อ้างอิง")]
FILE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".mp3", ".wav", ".m4a", ".mp4", ".mov", ".md", ".srt"}


def job_mode(d):
    """What this project makes, and whether its song is ready for the storyboard page."""
    job = read_json(d / "job.json", {})
    mode = modes.of(job if isinstance(job, dict) else {})
    ready = (d / "clips/clips.json").exists() or ((d / "song/song.mp3").exists() and (d / "work/beatmap.json").exists())
    return {**{k: mode[k] for k in ("id", "name", "kind")}, "ready": ready}


def project_files(d):
    """Every viewable file the job made (images, audio, video, Thai notes), newest first per group — the files tab
    shows them all, not only the ones the agent remembered to register with `status.py output`."""
    seen, out = set(), []
    for sub, group in FILE_GROUPS:
        base = d / sub
        if not base.is_dir():
            continue
        found = base.glob("*") if sub == "reference" else base.rglob("*")  # reference/frames = hundreds of stills
        files = [f for f in found if f.is_file() and f.suffix.lower() in FILE_EXT and f not in seen
                 and not any(p.startswith((".", "_")) for p in f.relative_to(d).parts)
                 and f.name != "ref.mp4" and "final_parts" not in f.parts and "audio" not in f.parts]
        for f in sorted(files, key=lambda f: f.stat().st_mtime, reverse=True):
            seen.add(f)
            out.append({"group": group, "url": bust(f"/projects/{d.name}/{f.relative_to(d).as_posix()}")})
    return out[:400]


def versioned(st):
    st["preview"] = bust(st.get("preview"))
    for key in ("outputs", "clips"):
        if not isinstance(st.get(key), list):
            continue
        for o in st[key]:
            if isinstance(o, dict) and isinstance(o.get("url"), str):
                url = o["url"].replace("/projects//", f"/projects/{st.get('id', '')}/") if key == "clips" else o["url"]  # older clips.py lost the id
                o["url"] = bust(url)
    gate = st.get("gate")
    for it in (gate.get("items") if isinstance(gate, dict) else None) or []:
        if isinstance(it, dict):
            it["url"] = bust(it.get("url"))


REQUEST = ".request"  # fingerprint of what the page sent: job.json itself may have more in it (the artist)


def fingerprint(job):
    return hashlib.sha256(json.dumps(job, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def recent_same_job(sent):
    for f in PROJECTS.glob(f"*/{REQUEST}"):
        try:
            if time.time() - f.stat().st_mtime <= DUP_WINDOW_S and f.read_text(encoding="utf-8") == sent:
                return f.parent.name
        except OSError:
            continue
    return None


def create_job(job):
    """New project dir + job.json + status.json. Returns (id, status, duplicate_of)."""
    title, sent = job.get("title") or "mv", fingerprint(job)
    with _job_lock:
        dup = recent_same_job(sent)
        if dup:
            return dup, None, True
        base = new_job_id(title)
        for n in range(1, 100):
            job_id = base if n == 1 else f"{base}-{n}"
            try:
                (PROJECTS / job_id).mkdir(parents=True)
                break
            except FileExistsError:
                continue
        else:
            raise HttpError(500, "สร้างงานไม่ได้ ลองใหม่อีกครั้ง")
        d = PROJECTS / job_id
        try:
            job = artists.attach(LIBRARY, PROJECTS, d, dict(job, id=job_id, created=now()))
        except reviews.Blocked as e:
            shutil.rmtree(d, ignore_errors=True)  # the folder made a moment ago
            raise HttpError(409, str(e)) from e
        (d / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
        (d / REQUEST).write_text(sent, encoding="utf-8")
    status = {"id": job_id, "title": job.get("title") or "MV ใหม่", "state": "queued", "progress": 0,
              "message": "รอ AI รับงาน · หน้าต่าง AI ที่สั่ง 'เปิด MV Studio' ไว้จะรับงานนี้เอง",
              "tasks": [], "gate": None, "outputs": [], "creditsUsed": 0, "updated": job["created"],
              "reviewSteps": reviews.required(job), "approvals": {}}
    statusio.write(d / "status.json", status)
    (d / ".cmd_cursor").write_text("0")
    return job_id, status, False


def launch_session(d, title):
    """Open a Claude Code window bound to this project: a new session the first time, the same one after."""
    status_file = d / "status.json"
    if not shutil.which("claude"):
        statusio.update(status_file, lambda st: st.update(message=NO_CLAUDE, sessionError=NO_CLAUDE))
        raise LaunchError(NO_CLAUDE)
    try:
        st = statusio.read(status_file)  # never launch on a guessed state
    except (OSError, ValueError) as e:
        raise LaunchError("อ่านสถานะงานนี้ไม่ได้ ลองใหม่อีกครั้ง") from e
    if not isinstance(st, dict):
        raise LaunchError("อ่านสถานะงานนี้ไม่ได้ ลองใหม่อีกครั้ง")
    sid = session_of(d)
    name = safe_title(title)
    prompt = f"/mv-studio job {d.name}"
    saved_cwd = st.get("cwd")
    if sid and transcript_of(sid):
        cwd = Path(saved_cwd) if isinstance(saved_cwd, str) and Path(saved_cwd).is_dir() else CLAUDE_CWD
        args = ["claude", "--resume", sid, prompt]
    else:
        cwd = CLAUDE_CWD
        sid = sid or str(uuid.uuid4())
        args = ["claude", "--session-id", sid, "-n", f"MV · {name}", prompt]
    if shutil.which("wt.exe"):
        cmd = ["wt.exe", "-w", "new", "--title", f"MV Studio · {name}", "-d", str(cwd), *args]
    else:  # cmd.exe re-parses its command line: no user text at all here
        plain = [a for a in args if a not in ("-n", f"MV · {name}")]
        cmd = ["cmd.exe", "/c", "start", "", "/D", str(cwd), "cmd.exe", "/k", *plain]
    import subprocess as interactive_process
    interactive_process.Popen(cmd, cwd=str(cwd))

    def mark(s):
        s.update(session=sid, sessionOpened=now(), cwd=str(cwd), watchLock=True)
        s.pop("sessionError", None)
    statusio.update(status_file, mark)
    return sid


CMD_TEXT = {"approve": "✓ ผ่าน ไปต่อ", "redo": "↻ ทำใหม่", "open_folder": "📁 เปิดโฟลเดอร์", "redo_clip": "↻ ทำคลิปใหม่",
            "assemble": "🎬 ใช้ลำดับภาพนี้ ประกอบ MV", "reshoot": "↻ สร้างช่วงนี้ใหม่", "stills": "🖼 ทำภาพนิ่ง",
            "cover_ai": "🖼 ทำภาพปกใหม่", "captions": "✍️ เขียนข้อความโพสต์", "inspect": "🔍 ดูภาพทั้งเรื่องแล้วจดสิ่งที่ผิด"}


def user_message(cmd):
    """commands.jsonl line -> chat bubble, or None for malformed/empty lines."""
    if not isinstance(cmd, dict):
        return None
    action, note, clip, at = cmd.get("action"), cmd.get("note"), cmd.get("clip"), cmd.get("at")
    note = note if isinstance(note, str) else ""
    label = (CMD_TEXT.get(action, "") if isinstance(action, str) else "") + (f" {clip}" if isinstance(clip, str) and clip else "")
    text = note if action == "chat" else " · ".join(x for x in (label, note) if x)
    raw_files = cmd.get("files") if isinstance(cmd.get("files"), list) else []
    files = [{"url": f["url"], "name": f.get("name") if isinstance(f.get("name"), str) else ""}
             for f in raw_files if isinstance(f, dict) and isinstance(f.get("url"), str) and f["url"]]
    if not (text or files):
        return None
    return {"from": "user", "text": text, "files": files, "at": at if isinstance(at, str) else ""}


def chat_log(d, st):
    """User side = commands.jsonl, Claude side = status.json 'chat'; merged by time."""
    chat = st.get("chat") if isinstance(st.get("chat"), list) else []
    msgs = [dict(m, **{"from": "claude"}) for m in chat if isinstance(m, dict) and isinstance(m.get("text"), str)]
    said = {m["text"] for m in msgs}
    job = read_json(d / "job.json", {})
    since = job.get("created") if isinstance(job, dict) and isinstance(job.get("created"), str) else ""
    try:
        msgs += [m for m in narration(d, d.name, since) if m["text"] not in said]
    except OSError:
        pass
    c = d / "commands.jsonl"
    if c.exists():
        for line in c.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                m = user_message(json.loads(line))
            except ValueError:
                continue
            if m:
                msgs.append(m)
    return sorted(msgs, key=lambda m: str(m.get("at", "")))


def clean_command(body):
    """Validated /command body (only known fields are kept)."""
    action = body.get("action")
    if action not in ACTIONS:
        raise ValueError("bad action")
    cmd = {"action": action}
    gate = body.get("gate")
    if gate is not None and not isinstance(gate, str):
        raise ValueError("bad gate")
    cmd["gate"] = gate
    if "token" in body:
        if not isinstance(body["token"], str) or len(body["token"]) > 64:
            raise ValueError("bad token")
        cmd["token"] = body["token"]
    note = body.get("note", "")
    if not isinstance(note, str):
        raise ValueError("bad note")
    cmd["note"] = note[:20000]
    if "pick" in body:
        if action != "approve" or isinstance(body["pick"], bool) or not isinstance(body["pick"], int):
            raise ValueError("bad pick")
        cmd["pick"] = body["pick"]
    if "clip" in body:
        if not isinstance(body["clip"], str) or len(body["clip"]) > 80:
            raise ValueError("bad clip")
        cmd["clip"] = body["clip"]
    if "files" in body:
        files = body["files"]
        if not isinstance(files, list) or len(files) > 50:
            raise ValueError("bad files")
        out = []
        for f in files:
            if not isinstance(f, dict) or not all(isinstance(f.get(k), str) for k in ("url", "name")):
                raise ValueError("bad files")
            if "path" in f and not isinstance(f["path"], str):
                raise ValueError("bad files")
            out.append({k: f[k] for k in ("url", "path", "name") if k in f})
        cmd["files"] = out
    return cmd


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def job_revision(d):
    # The other writers are separate processes. Only stat the small markers while idle.
    parts = []
    for name in ("status.json", "commands.jsonl", ".cmd_cursor"):
        try:
            info = (d / name).stat()
            parts.append(f"{info.st_mtime_ns}-{info.st_size}")
        except FileNotFoundError:
            parts.append("0")
    return ".".join(parts)


def wait_revision(d, previous):
    deadline = time.monotonic() + 4
    while True:
        current = job_revision(d)
        if current != previous or time.monotonic() >= deadline:
            return current
        time.sleep(.08)


def dispatch_approval(d):
    # A listener normally takes the command. Cover the gap between AI turns too.
    import watch
    watch.dispatch_idle(d)


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(UI_DIR), **kw)

    def log_message(self, fmt, *args):  # quiet: never risk logging request bodies
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    # ---------- guard ----------
    def allowed_hosts(self):
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def guard(self, post=False):
        """Block DNS rebinding (Host) and cross-site requests (custom header + Origin). Returns True if allowed."""
        hosts = self.allowed_hosts()
        if self.headers.get("Host", "") not in hosts:
            self.send_json({"error": "forbidden"}, 403)
            return False
        if post:
            origin = self.headers.get("Origin")
            if self.headers.get("X-MV-Studio") != "1" or (origin is not None and origin not in {f"http://{h}" for h in hosts}):
                self.send_json({"error": "forbidden"}, 403)
                return False
        return True

    # ---------- helpers ----------
    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def content_length(self, limit):
        raw = self.headers.get("Content-Length")
        try:
            n = int(raw)
        except (TypeError, ValueError):
            raise HttpError(400, "missing Content-Length")
        if n < 0:
            raise HttpError(400, "bad Content-Length")
        if n > limit:
            raise HttpError(413, "body too large")
        return n

    def body(self, limit=MAX_BODY):
        n = self.content_length(limit)
        data = self.rfile.read(n)
        if len(data) != n:
            raise HttpError(400, "incomplete body")
        return data

    def body_json(self):
        try:
            data = json.loads(self.body() or b"{}")
        except ValueError:
            raise HttpError(400, "bad json")
        if not isinstance(data, dict):
            raise HttpError(400, "body must be an object")
        return data

    @staticmethod
    def job_dir(job_id):
        if not JOB_ID.match(job_id):
            raise ValueError("bad job id")
        d = PROJECTS / job_id
        if not d.is_dir():
            raise FileNotFoundError(job_id)
        return d

    def parse_range(self, size):
        """(start, end) for a single satisfiable range, None for the whole file. Raises HttpError(416)."""
        rng = self.headers.get("Range")
        if not rng or not rng.startswith("bytes=") or "," in rng:
            return None  # no range, other unit, or multi-range: serve the whole file
        a, _, b = rng[6:].strip().partition("-")
        try:
            if a:
                start = int(a)
                end = min(int(b), size - 1) if b else size - 1
            else:
                n = int(b)
                if n <= 0:
                    raise HttpError(416, "range not satisfiable")
                start, end = max(0, size - n), size - 1
        except ValueError:
            return None
        if start < 0 or start >= size or end < start:
            raise HttpError(416, "range not satisfiable")
        return start, end

    def send_file(self, f):
        size = f.stat().st_size
        try:
            rng = self.parse_range(size)
        except HttpError:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        start, end = rng or (0, size - 1)
        self.send_response(206 if rng else 200)
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Type", self.guess_type(str(f)))
        if f.suffix.lower() not in INLINE_EXT:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(f.name))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-cache")  # files get regenerated under the same name
        self.send_header("Last-Modified", self.date_time_string(int(f.stat().st_mtime)))
        self.send_header("Content-Length", str(max(0, end - start + 1)))
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(f, "rb") as fh:
            fh.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = fh.read(min(CHUNK, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                    return
                remaining -= len(chunk)

    def discard_body(self):
        """Read and drop a refused request's body, so the refusal reaches the page instead of a reset connection."""
        try:
            left = min(int(self.headers.get("Content-Length") or 0), MAX_UPLOAD)
        except ValueError:
            return
        while left > 0:
            chunk = self.rfile.read(min(CHUNK, left))
            if not chunk:
                return
            left -= len(chunk)

    def data_file(self, path):
        """/projects/... or /library/... -> file Path, None if not such a URL. Raises FileNotFoundError."""
        for prefix, base in (("/projects/", PROJECTS), ("/library/", LIBRARY)):
            if path.startswith(prefix):
                require_login()
                rel = path[len(prefix):]
                if any(p.startswith(".") for p in re.split(r"[\\/]", rel) if p):
                    raise FileNotFoundError(path)  # .trash, .claimed, .watch.lock ... stay private
                f = paths.inside(base, rel)
                if not f or not f.is_file():
                    raise FileNotFoundError(path)
                return f
        return None

    def fail(self, code, msg, state=""):
        if self.command == "HEAD":
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_json({"error": msg, "state": state} if state else {"error": msg}, code)

    def dispatch(self, route):
        try:
            route()
        except FileNotFoundError:
            self.fail(404, "not found")
        except HttpError as e:
            self.fail(e.code, str(e), e.state)
        except ValueError as e:
            self.fail(400, str(e))
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass
        except Exception:
            traceback.print_exc()
            try:
                self.fail(500, "เกิดข้อผิดพลาดในเครื่อง ลองใหม่อีกครั้ง")
            except Exception:
                pass

    # ---------- routing ----------
    def do_HEAD(self):
        if self.guard():
            self.dispatch(self.route_head)

    def do_GET(self):
        if self.guard():
            self.dispatch(self.route_get)

    def do_POST(self):
        if self.guard(post=True):
            self.dispatch(self.route_post)

    def route_head(self):
        path = urllib.parse.unquote(self.path.split("?")[0])
        if path.startswith("/api/"):
            raise HttpError(405, "method not allowed")
        f = self.data_file(path)
        return self.send_file(f) if f else super().do_HEAD()

    def route_get(self):
        path = urllib.parse.unquote(self.path.split("?")[0])
        if path.startswith("/api/"):
            return self.route_api_get(path)
        if path == GOOGLE_CALLBACK:
            return self.google_callback()
        f = self.data_file(path)
        return self.send_file(f) if f else super().do_GET()

    def google_start(self):
        redirect = f"http://127.0.0.1:{self.server.server_address[1]}{GOOGLE_CALLBACK}"
        try:
            url, state, verifier = cloud.google_start(redirect)
        except cloud.CloudError as e:
            return self.send_json({"error": str(e)}, 400)
        now_ts = time.time()
        with _google_lock:
            for s in [s for s, v in GOOGLE_PENDING.items() if now_ts - v[2] > GOOGLE_PENDING_TTL]:
                GOOGLE_PENDING.pop(s, None)
            GOOGLE_PENDING[state] = (verifier, redirect, now_ts)
        return self.send_json({"url": url})

    def google_callback(self):
        """Google sends the browser back here (a top-level GET, so no X-MV-Studio header); the state must match a
        sign-in this server started, so a forged link cannot log the app into someone else's account."""
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        with _google_lock:
            pending = GOOGLE_PENDING.pop(q.get("state", [""])[0], None)
        if not pending or "code" not in q or time.time() - pending[2] > GOOGLE_PENDING_TTL:
            page = google_done_page(False, "เข้าสู่ระบบด้วย Google ไม่สำเร็จ — กดปุ่มในหน้า MV Studio ใหม่อีกครั้ง")
        else:
            try:
                cloud.google_finish(q["code"][0], pending[0], pending[1])
                entitlement.forget()
                sync_pro_in_background()
                page = google_done_page(True, "เข้าสู่ระบบแล้ว 🎉")
            except cloud.CloudError as e:
                page = google_done_page(False, str(e))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def route_api_get(self, path):
        if path in VIEW_APIS or path.startswith("/api/jobs/"):
            require_login()
        if path == "/api/recent-media":
            return self.send_json(recent_media())
        if path == "/api/version":
            ui = int(max(f.stat().st_mtime for f in UI_DIR.rglob("*") if f.suffix in (".html", ".js", ".css")))  # UI edits alone must also reload open pages
            return self.send_json({"version": VERSION, "ui": ui, "root": str(ROOT), "pageOpen": page_open(),
                                   "release": cloud.read_version(ROOT / "VERSION")})
        if path == "/api/feedback":
            chat = feedback.current()
            return self.send_json({"scope": chat.scope if chat else "", "messages": chat.ui_messages() if chat else [],
                                   "aiOnline": bool(chat) and ai_online(), "handled": not chat or chat.handled()})
        if path == "/api/feedback/remote":
            # Auto Motion Post files reports with the same service: list only MV Studio's.
            return self.send_json(cloud_call("GET", "/feedback/mine?product=mvstudio"))
        if path == "/api/agent":  # which AI waits for jobs + its own image tool (offered as a free image option)
            global page_seen
            page_seen = time.monotonic()  # only an open page asks this
            return self.send_json(listener_info())
        if path == "/api/account":
            return self.send_json(account_state())
        if path == "/api/account/google":
            return self.google_start()
        if path == "/api/ref":
            return self.send_json(ref_info(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("url", [""])[0]))
        if path == "/api/kie/status":
            key = read_key()
            if not key:
                return self.send_json({"connected": False})
            try:
                return self.send_json({"connected": True, "credit": kie_credit(key), "masked": mask(key)})
            except Exception:
                return self.send_json({"connected": False, "error": "key ที่บันทึกไว้ใช้ไม่ได้แล้ว ใส่ key ใหม่"})
        if path == "/api/library":
            return self.send_json(read_json(LIBRARY / "library.json", {"face": [], "outfit": [], "char": []}))
        if path == "/api/artists":
            return self.send_json({"artists": artists.listing(LIBRARY, PROJECTS)})
        if path == "/api/modes":
            return self.send_json({"modes": modes.listing()})
        if path == "/api/projects":
            return self.send_json([summary(f) for f in sorted(PROJECTS.glob("*/status.json"), reverse=True)])
        if path == "/api/trash":
            out = []
            for f in sorted(TRASH.glob("*/status.json"), reverse=True):
                row = summary(f)
                row.update(preview=None, trashed=read_text(f.parent / ".trashed"))
                out.append(row)
            return self.send_json(out)
        m = re.match(r"^/api/jobs/([^/]+)$", path)
        if m:
            d = self.job_dir(m.group(1))
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            revision = wait_revision(d, query.get("since", [""])[0])
            st = read_status(d)
            if not st:
                raise HttpError(503, "กำลังอ่านสถานะงาน")
            st["revision"] = revision
            if (st.get("gate") or {}).get("answered"):
                st["listening"] = watch_lock_held(d / ".watch.lock")
            st["chat"] = chat_log(d, st)
            versioned(st)
            st["allFiles"] = project_files(d)
            st["mode"] = job_mode(d)
            st["canTeaser"] = st.get("state") == "done" and teaser.available(d)
            if st.get("state") == "done":
                st["teaserFiles"] = studio_api.teaser_files(d)
            st["sessionAlive"] = worker_alive(d)
            st["stale"] = is_stale(d, st)
            if st.get("state") == "queued":
                st["listenerAlive"] = listener_alive()
            st["waitingInWindow"] = waiting_in_window(d, d.name) if st["sessionAlive"] else None
            return self.send_json(st)
        m = EDITOR_PATH.fullmatch(path)
        if m and m.group(2) in editor_api.GETS:
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            return self.editor(editor_api.GETS[m.group(2)], m.group(1), query)
        raise FileNotFoundError(path)

    def editor(self, action, job_id, data):
        try:
            return self.send_json(action(self.job_dir(job_id), data))
        except entitlement.Denied as e:
            raise HttpError(DENIED_CODE.get(e.state, 403), str(e), e.state) from e
        except editor_api.timeline.Stale as e:
            raise HttpError(409, str(e), "stale") from e
        except reviews.Blocked as e:
            raise HttpError(409, str(e)) from e

    def route_post(self):
        path, _, query = self.path.partition("?")
        if path not in OPEN_POSTS:
            try:
                require_login() if LOGIN_POSTS.fullmatch(path) else require_entitled()
            except HttpError:
                self.discard_body()
                raise
        if path == "/api/kie/check":
            key = str(self.body_json().get("key", "")).strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", key):
                return self.send_json({"ok": False, "error": "รูปแบบ API Key ไม่ถูกต้อง"}, 400)
            try:
                credit = kie_credit(key)
            except Exception:
                return self.send_json({"ok": False, "error": "KIE ไม่ยอมรับ key นี้ ลองคัดลอกใหม่"}, 400)
            ENV_FILE.write_text(f"KIE_API_KEY={key}\n", encoding="utf-8")
            return self.send_json({"ok": True, "credit": credit, "masked": mask(key)})
        if path == "/api/shutdown":  # a newer start.py of this same install replacing this outdated server
            self.send_json({"ok": True})
            threading.Thread(target=self.server_ref.shutdown, daemon=True).start()
            return
        if path == "/api/kie/reset":
            ENV_FILE.unlink(missing_ok=True)
            return self.send_json({"ok": True})
        if path == "/api/account/login":
            b = self.body_json()
            try:
                cloud.login(str(b.get("email", "")), str(b.get("password", "")))
            except cloud.CloudError as e:
                msg = ("บัญชีนี้สมัครด้วย Google — ตั้งรหัสผ่านที่เว็บ Triple School ก่อน แล้วเข้าระบบด้วยอีเมล + รหัสผ่าน"
                       if e.code == "GOOGLE_ONLY" else str(e))
                return self.send_json({"ok": False, "error": msg, "code": e.code}, 400)
            entitlement.forget()
            sync_pro_in_background()
            return self.send_json({"ok": True, **account_state(fresh=True)})
        if path == "/api/account/logout":
            cloud.logout()
            entitlement.forget()
            SYNC.update(error="", done="")
            return self.send_json({"ok": True, **account_state()})
        if path == "/api/account/recheck":
            entitlement.forget()
            sync_pro_in_background()
            return self.send_json({"ok": True, **account_state(fresh=True)})
        if path == "/api/upload":
            return self.upload(query)
        if path == "/api/feedback/image":  # a locked account can still show its problem to support
            return self.upload(query, feedback.IMAGE_EXT, feedback.MAX_IMAGE_BYTES)
        if path == "/api/feedback":
            chat = feedback.current()
            body = self.body_json()
            if not chat or chat.scope != body.get("scope"):
                raise HttpError(409, "บัญชีเปลี่ยนไป กรุณาเปิดแชทอีกครั้ง")
            return self.send_json({"ok": True, "n": chat.add_user(body)["n"]})
        if path == "/api/feedback/send":
            body = self.body_json()
            return self.send_json(send_report(body.get("n"), body.get("includeLog") is True))
        if path == "/api/library":
            lib = self.body_json()
            LIBRARY.mkdir(exist_ok=True)
            statusio.write(LIBRARY / "library.json", lib)
            return self.send_json({"ok": True})
        if path in ("/api/artists", "/api/artists/remove"):
            return self.artist(path.endswith("remove"), self.body_json())
        if path == "/api/jobs":
            return self.new_job()
        if path == "/api/projects/trash":
            return self.send_json(trash_projects(ids_of(self.body_json())))
        if path == "/api/trash/restore":
            return self.send_json(restore_projects(ids_of(self.body_json())))
        if path == "/api/trash/delete":  # permanent — the UI confirms first
            return self.send_json(purge_projects(ids_of(self.body_json())))
        m = EDITOR_PATH.fullmatch(path)
        if m and m.group(2) in editor_api.POSTS:
            return self.editor(editor_api.POSTS[m.group(2)], m.group(1), self.body_json())
        m = re.match(r"^/api/jobs/([^/]+)/(session|open|command)$", path)
        if not m:
            raise FileNotFoundError(path)
        d = self.job_dir(m.group(1))
        if m.group(2) == "session":  # open (or bring back) this project's own Claude window
            if worker_alive(d):
                return self.send_json({"ok": True, "alive": True})
            if not auto_launch():  # simple mode: the user opens the AI and types the command
                return self.send_json({"ok": True, "alive": False, "manual": True, "command": f"/mv-studio job {d.name}"})
            try:
                launch_session(d, read_status(d).get("title") or "MV")
            except (LaunchError, OSError, ValueError, TimeoutError) as e:
                traceback.print_exc()
                return self.send_json({"ok": False, "session": False, "error": str(e) or NO_CLAUDE}, 503)
            return self.send_json({"ok": True, "alive": False})
        if m.group(2) == "open":  # open the project folder right here — works even after the worker session has stopped
            sub = d / "final" if (d / "final").is_dir() else d
            os.startfile(sub) if hasattr(os, "startfile") else subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(sub)])
            return self.send_json({"ok": True})
        cmd = clean_command(self.body_json())
        cmd["at"] = datetime.datetime.now().isoformat(timespec="microseconds")
        try:
            result = reviews.submit(d, cmd)
        except reviews.Blocked as e:
            raise HttpError(409, str(e)) from e
        if result.get("auto"):
            threading.Thread(target=dispatch_approval, args=(d,), daemon=True).start()
        return self.send_json(result)

    def artist(self, removing, body):
        try:
            saved = artists.remove(LIBRARY, body.get("id")) if removing else artists.save(LIBRARY, body)
        except reviews.Blocked as e:
            raise HttpError(409, str(e)) from e
        return self.send_json({"ok": True, "saved": saved, "artists": artists.listing(LIBRARY, PROJECTS)})

    def new_job(self):
        job = self.body_json()
        job.pop("edition", None)  # the free edition no longer exists
        validate_job(job)
        image = job["models"].get("imageId")
        if image in ("agent-gpt-image", "agent-nano-banana") and image != "agent-" + (listener_info()["imageTool"] or ""):
            raise HttpError(409, "AI สร้างภาพที่เลือกไม่พร้อม กรุณาเปิด AI เดิมหรือเลือกโมเดลใหม่")
        title = job.get("title")
        if title is not None and not isinstance(title, str):
            raise HttpError(400, "title must be text")
        job_id, status, dup = create_job(job)
        if dup:  # double-click on ▶: same inputs a moment ago → same project, no second window
            return self.send_json({"id": job_id, "session": True})
        if not auto_launch():  # simple mode: an AI window running /mv-studio picks it up (watch.py --next-job)
            return self.send_json({"id": job_id, "session": False, "manual": True})
        try:
            launch_session(PROJECTS / job_id, status["title"])
        except (LaunchError, OSError, ValueError, TimeoutError) as e:
            traceback.print_exc()
            return self.send_json({"id": job_id, "session": False, "error": str(e) or NO_CLAUDE})
        return self.send_json({"id": job_id, "session": True})

    def upload(self, query, allowed=UPLOAD_EXT, limit=MAX_UPLOAD):
        """Raw body -> library/uploads/<stamp>_<name>, streamed to disk. The UI uses both url and path."""
        raw = urllib.parse.parse_qs(query).get("name", ["file"])[0]
        name = SAFE_NAME.sub("_", Path(raw.replace("\\", "/")).name).strip("._ ")[-60:] or "file"
        if Path(name).suffix.lower() not in allowed:
            raise HttpError(400, "ไฟล์ชนิดนี้อัปโหลดไม่ได้")
        n = self.content_length(limit)
        up = LIBRARY / "uploads"
        up.mkdir(parents=True, exist_ok=True)
        dest = up / f"{datetime.datetime.now():%Y%m%d%H%M%S%f}_{name}"
        part = dest.with_name(dest.name + ".part")
        try:
            with open(part, "xb") as fh:
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(CHUNK, left))
                    if not chunk:
                        raise HttpError(400, "incomplete body")
                    fh.write(chunk)
                    left -= len(chunk)
            os.replace(part, dest)
        finally:
            part.unlink(missing_ok=True)
        return self.send_json({"url": "/library/uploads/" + urllib.parse.quote(dest.name), "path": str(dest)})


def ai_online():
    """Some AI window can answer the 💬 chat: waiting for jobs, or working a project right now."""
    if listener_alive():
        return True
    return any(worker_alive(f.parent) for f in PROJECTS.glob("*/.claimed"))


def cloud_call(method, path, body=None, scope=None):
    """School backend call as the logged-in account; renews an expired token once."""
    acc = cloud.load_account()
    if not acc or (scope and feedback.Chat(acc).scope != scope):
        raise HttpError(401, "เข้าสู่ระบบ Triple School ก่อน")
    try:
        return cloud.request(method, path, body, acc["token"])
    except cloud.CloudError as e:
        if e.status != 401:
            raise HttpError(502, str(e))
    acc = cloud.refresh()
    if not acc or (scope and feedback.Chat(acc).scope != scope):
        raise HttpError(401, "เข้าสู่ระบบ Triple School ใหม่อีกครั้ง")
    try:
        return cloud.request(method, path, body, acc["token"])
    except cloud.CloudError as e:
        raise HttpError(502, str(e))


_send_lock = threading.Lock()  # one ส่งให้ทีมงาน at a time: a double click must not email the team twice


def send_report(n, include_log=False):
    """The customer pressed ส่งให้ทีมงาน on report message n: scrubbed report + images -> school backend (once)."""
    if not isinstance(n, int):
        raise HttpError(400, "bad report")
    with _send_lock:
        return _send_report(n, include_log)


def _send_report(n, include_log):
    chat = feedback.current()
    if not chat:
        raise HttpError(401, "เข้าสู่ระบบ Triple School ก่อน")
    msg = chat.find(n)
    if not msg or not msg.get("report"):
        raise HttpError(404, "ไม่พบรายงานนี้")
    if msg.get("sent"):
        return {"ok": True, "id": msg["sent"]}
    res = cloud_call("POST", "/feedback", chat.build_payload(n, include_log), scope=chat.scope)
    if not res.get("id"):
        raise HttpError(502, "ยังไม่ได้เลขรายงาน ลองส่งใหม่")
    chat.mark_sent(n, res["id"])
    chat.append({"from": "ai", "text": f"ส่งให้ทีมงานแล้ว ✓ เลขที่ #{res.get('id')} แก้เสร็จเมื่อไหร่ จะขึ้นบอกตรงนี้ แล้วโปรแกรมจะอัพเดทเองตอนเปิดครั้งถัดไป"})
    return {"ok": True, "id": res.get("id")}


def free_port(start):
    for port in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    sys.exit("ไม่มีพอร์ตว่างสำหรับเปิด MV Studio")


def local_request(port, path, data=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method="POST" if data is not None else "GET",
                                 headers={"Host": f"127.0.0.1:{port}", "X-MV-Studio": "1", "Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=3)


def running_server(port):
    """{'version', 'root'} of an MV Studio server on this port; root None if it can't tell; None if not ours/nothing."""
    try:
        with local_request(port, "/api/version") as r:
            info = json.loads(r.read())
    except Exception:
        return None
    if not isinstance(info, dict) or "version" not in info:
        return None
    if "root" not in info:  # older build without "root": same install if it lists exactly our projects
        try:
            with local_request(port, "/api/projects") as r:
                theirs = {p.get("id") for p in json.loads(r.read())}
            ours = {f.parent.name for f in PROJECTS.glob("*/status.json")}
            info["root"] = str(ROOT) if ours and theirs == ours else None
        except Exception:
            info["root"] = None
    return info


def stop_server(port):
    try:
        local_request(port, "/api/shutdown", data=b"{}").close()
    except Exception:
        pass


DETACH_WAIT_S = 300  # covers a self-update download before the server is up
DETACH_FAIL = ("Traceback", "ไม่พบหน้า UI", "ไม่มีพอร์ต")


def detach():
    """`start.py --detach`: run the server as its own process and return at once (for AI agents without a
    "run in background" tool — Gemini, Codex, Grok…; and so no agent CLI timeout can kill it). Prints the URL like
    the foreground server does. The server log is projects/.server.log (only this run's lines are read)."""
    args = [a for a in sys.argv[1:] if a != "--detach"]
    PROJECTS.mkdir(exist_ok=True)
    log = PROJECTS / ".server.log"
    start_at = log.stat().st_size if log.exists() else 0
    command = [sys.executable, str(Path(__file__).resolve()), *args]
    if os.name == "nt":
        # Out of the AI app's job (Codex …): closing or restarting the AI must not stop the server, or the page
        # beside it stops answering and starting MV Studio again opens the user's browser on top of it.
        import outside_job
        outside_job.start(command, cwd=os.getcwd(), log=log)
    else:
        with open(log, "a", encoding="utf-8") as fh:
            subprocess.Popen(command, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             cwd=os.getcwd(), start_new_session=True)
    deadline = time.time() + DETACH_WAIT_S
    while time.time() < deadline:
        time.sleep(0.5)
        with open(log, "rb") as fh:
            fh.seek(start_at)
            text = fh.read().decode("utf-8", errors="ignore")
        for line in text.splitlines():
            if "MV Studio running at" in line or "MV Studio already running at" in line:
                print(line, flush=True)
                return
        if any(x in text for x in DETACH_FAIL):
            sys.exit(text.strip())
    sys.exit(f"MV Studio ยังไม่ขึ้นภายใน {DETACH_WAIT_S} วินาที — ดู {log}")


def update_then_relaunch():
    """Self-update before serving. If files changed, run the NEW start.py as a child and stay alive as its parent,
    so the background task that launched us keeps running."""
    if "--no-update" in sys.argv:
        return
    try:
        done = cloud.sync(include_app=True)
    except Exception as e:  # offline / server down: start the version we have
        print(f"ข้ามการอัปเดต: {e}", flush=True)
        return
    if done["app"] or done["pro"]:
        print(f"MV Studio UPDATED app={done['app'] or '-'} pro={done['pro'] or '-'} "
              "(AI agent: re-read the mv-studio skill files before working)", flush=True)
        sys.exit(subprocess.call([sys.executable, str(Path(__file__).resolve()), *sys.argv[1:], "--no-update"]))


class Server(http.server.ThreadingHTTPServer):
    # a page asks for about fifteen files at once; Python's own waiting line of 5 drops some when several pages open together
    request_queue_size = 128


def main():
    global CLAUDE_CWD
    if not (UI_DIR / "index.html").exists():
        sys.exit(f"ไม่พบหน้า UI ที่ {UI_DIR}")
    if "--detach" in sys.argv:
        return detach()
    update_then_relaunch()
    PROJECTS.mkdir(exist_ok=True)
    LIBRARY.mkdir(exist_ok=True)
    CLAUDE_CWD = load_claude_cwd()
    # MV_STUDIO_PORT (MVSTUDIO_PORT in 1.0.x): only for testing a second copy
    preferred = int(os.environ.get("MV_STUDIO_PORT") or os.environ.get("MVSTUDIO_PORT") or PREFERRED_PORT)
    # One server per install: reuse a current one, replace an outdated one OF THIS FOLDER only —
    # never stop a server that belongs to another MV Studio folder (it may be serving someone's running job).
    for p in range(preferred, preferred + 5):
        info = running_server(p)
        if not info or info.get("root") != str(ROOT):
            continue
        if info.get("version") == VERSION:
            url = f"http://127.0.0.1:{p}/"
            if "--no-browser" not in sys.argv and not info.get("pageOpen"):
                webbrowser.open(url)
            print(f"MV Studio already running at {url} (reused)", flush=True)
            return
        stop_server(p)
    port = free_port(preferred)
    server = Server(("127.0.0.1", port), Handler)
    Handler.server_ref = server
    url = f"http://127.0.0.1:{port}/"
    if "--no-browser" not in sys.argv:
        threading.Timer(PAGE_RETURN_S, open_unless_page, args=(url,)).start()
    print(f"MV Studio running at {url}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
