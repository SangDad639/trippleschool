"""MV Studio local server.

Serves the wizard UI and a small JSON API. The UI only collects input; the actual work is done by
Claude (skill `mv-studio`), which watches `projects/` for new jobs and writes progress back to each
project's status.json. The KIE API key never leaves this machine.

Endpoints
  GET  /api/kie/status            -> {connected, credit, masked}
  POST /api/kie/check   {key}     -> verify with KIE, save to .env
  POST /api/kie/reset             -> forget the saved key
  POST /api/upload?name=f.jpg     -> raw body saved to library/uploads, returns {url}
  GET  /api/library               -> library.json
  POST /api/library               -> overwrite library.json
  GET  /api/projects              -> [status summaries]
  POST /api/jobs        {...}     -> create project, returns {id}
  GET  /api/jobs/<id>             -> status.json
  POST /api/jobs/<id>/command     -> append {gate, action, note} to commands.jsonl
  GET  /projects/<id>/<file>      -> project outputs (images, audio, video)
  GET  /api/account               -> Triple School login state + edition + pro-pack install progress
  POST /api/account/login {email, password} | /api/account/logout | /api/account/recheck (after buying)
  GET  /api/account/google -> {url} Google sign-in; Google returns to GET /oauth/google/callback (PKCE, loopback)
On launch the app and (for buyers) the pro pack update themselves first — tools/cloud.py.
"""
import datetime
import html
import http.server
import json
import os
import re
import socket
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import cloud  # noqa: E402

ROOT = Path(__file__).resolve().parent
UI_DIR = ROOT / "ui"
PROJECTS = ROOT / "projects"
LIBRARY = ROOT / "library"
ENV_FILE = ROOT / ".env"
PRO_FILE = ROOT / "pro" / "PRO.md"  # shipped only in the paid edition (ตัวเต็ม)
BUY_URL = "https://www.triple-school.com/programs/mv-studio"
REGISTER_URL = "https://www.triple-school.com/register"
PREFERRED_PORT = int(os.environ.get("MVSTUDIO_PORT", "8765"))  # override only for testing a second copy
KIE_CREDIT_URL = "https://api.kie.ai/api/v1/chat/credit"
MAX_UPLOAD = 200 * 1024 * 1024
SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
JOB_ID = re.compile(r"^[a-z0-9-]{3,80}$")
# Changes whenever start.py changes, so a newer launch can replace an outdated server (the UI is read from disk per request).
VERSION = str(int(Path(__file__).stat().st_mtime))


SYNC = {"busy": "", "error": "", "done": ""}  # pro-pack install started from the UI (login / recheck)
SYNC_LOCK = threading.Lock()


def sync_pro_in_background():
    """After login or "ซื้อแล้ว ตรวจสิทธิ์": fetch + install the pro pack if the account owns it (can take minutes)."""
    if not SYNC_LOCK.acquire(blocking=False):
        return
    SYNC.update(busy="กำลังตรวจสิทธิ์ตัวเต็ม...", error="", done="")

    def work():
        try:
            done = cloud.sync(include_app=False, log=lambda m: SYNC.update(busy=m))
            SYNC["done"] = f"ติดตั้งตัวเต็มเวอร์ชัน {done['pro']} แล้ว" if done["pro"] else ""
        except Exception as e:  # shown in the UI; never crash the server
            SYNC["error"] = str(e)
        finally:
            SYNC["busy"] = ""
            SYNC_LOCK.release()
    threading.Thread(target=work, daemon=True).start()


GOOGLE_PENDING = {}  # state -> (PKCE verifier, redirect uri, created) for sign-ins started from the UI
GOOGLE_PENDING_TTL = 600
GOOGLE_CALLBACK = "/oauth/google/callback"


def google_done_page(ok, message):
    color = "#ff9a1f" if ok else "#ff7a7a"
    return (f"<!doctype html><meta charset='utf-8'><title>MV Studio</title>"
            f"<body style='background:#121212;color:#eee;font-family:sans-serif;display:grid;place-items:center;height:100vh'>"
            f"<div style='text-align:center'><h2 style='color:{color}'>{html.escape(message)}</h2>"
            f"<p>กลับไปที่หน้า MV Studio ได้เลย · ปิดแท็บนี้ได้</p></div>"
            f"<script>setTimeout(() => window.close(), 1500)</script></body>").encode("utf-8")


def account_state():
    return {**cloud.status(), **SYNC, "buyUrl": BUY_URL, "registerUrl": REGISTER_URL}


def free_job(job):
    """Free edition: drop full-edition options the UI should already have locked (old page, failed /api/edition)."""
    song = dict(job.get("song") or {})
    if song.get("mode") != "new":
        song = {"mode": "new", "genre": "ป็อปพังก์", "story": "", "lyrics": "", "seconds": 180}
    if song.get("genre") == "เหมือนเพลงอ้างอิง":
        song["genre"] = "ป็อปพังก์"
    for k in ("reference", "referenceTitle", "referenceFile"):
        song.pop(k, None)
    style = {**(job.get("style") or {}), "cut": "slow", "grade": "none"}
    return {**job, "song": song, "style": style, "edition": "free"}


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
    r"youtu\.?be": "https://www.youtube.com/oembed?format=json&url=",
    r"open\.spotify\.com": "https://open.spotify.com/oembed?url=",
    r"tiktok\.com": "https://www.tiktok.com/oembed?url=",
}
NO_OEMBED = {r"facebook\.com": "Facebook", r"instagram\.com": "Instagram"}  # need a token; downloaded by the worker anyway


def ref_info(url):
    """Title/artist of a reference link via the platform's public oEmbed (metadata only, no audio)."""
    for pattern, endpoint in OEMBED.items():
        if re.search(pattern, url):
            try:
                req = urllib.request.Request(endpoint + urllib.parse.quote(url, safe=""), headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    d = json.loads(r.read())
                return {"ok": True, "title": d.get("title", ""), "author": d.get("author_name", "")}
            except Exception:
                return {"ok": False, "error": "เปิดลิงก์นี้ไม่ได้ ลองก๊อปลิงก์ใหม่"}
    for pattern, site in NO_OEMBED.items():
        if re.search(pattern, url):
            return {"ok": True, "title": f"คลิปจาก {site}", "author": ""}
    return {"ok": False, "error": "รองรับลิงก์ YouTube, TikTok, Facebook, Instagram และ Spotify"}


TRANSCRIPTS = Path.home() / ".claude" / "projects"
THAI = re.compile(r"[฀-๿]")
CODE_BLOCK = re.compile(r"```.*?```", re.S)
_narr_cache = {}  # transcript path -> (bytes parsed, [messages])
_worker_cache = {}  # job id -> (checked at, transcript path)


def worker_transcript(d, job_id):
    """The Claude Code session working this job: recorded at claim time, else the transcript that ran status.py for it most."""
    claimed = d / ".claimed"
    if claimed.exists():
        parts = claimed.read_text(encoding="utf-8").split(maxsplit=2)
        if len(parts) == 3 and Path(parts[2]).is_file():
            return Path(parts[2])
    hit = _worker_cache.get(job_id)
    if hit and datetime.datetime.now().timestamp() - hit[0] < 60:
        return hit[1]
    best, hits = None, 0
    needle = f"status.py {job_id}"
    for f in TRANSCRIPTS.glob("*/*.jsonl"):
        try:
            n = f.read_text(encoding="utf-8", errors="ignore").count(needle)
        except OSError:
            continue
        if n > hits:
            best, hits = f, n
    _worker_cache[job_id] = (datetime.datetime.now().timestamp(), best)
    return best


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
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") != "assistant" or e.get("isSidechain"):
                continue
            for c in e.get("message", {}).get("content", []):
                text = CODE_BLOCK.sub("", c.get("text", "")).strip() if c.get("type") == "text" else ""
                if text and THAI.search(text):
                    ts = e.get("timestamp", "")
                    try:  # transcript is UTC; job times are local
                        ts = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
                    except ValueError:
                        pass
                    msgs.append({"from": "claude", "text": text, "at": ts})
        _narr_cache[f] = (offset, msgs)
    return [m for m in msgs if m["at"] >= since]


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


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def new_job_id(title):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = SAFE_NAME.sub("-", title.lower()).strip("-.")[:30] or "mv"
    return f"{stamp}-{slug}".lower()


ACTIVE = ("running", "waiting")


def busy_job(exclude):
    """The job a Claude worker is on right now (running/waiting, newest update), so a queued job can point to it."""
    best = None
    for f in PROJECTS.glob("*/status.json"):
        if f.parent.name == exclude:
            continue
        st = read_json(f, {})
        if st.get("state") in ACTIVE and (best is None or st.get("updated", "") > best["updated"]):
            best = {"id": f.parent.name, "title": st.get("title"), "state": st.get("state"),
                    "message": st.get("message"), "updated": st.get("updated", "")}
    return best


def replace_queued():
    for f in PROJECTS.glob("*/status.json"):
        st = read_json(f, {})
        if st.get("state") == "queued" and not (f.parent / ".claimed").exists():
            st.update(state="replaced", message="ถูกแทนด้วยงานใหม่ที่กดเริ่มทีหลัง")
            f.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


CMD_TEXT = {"approve": "✓ ผ่าน ไปต่อ", "redo": "↻ ทำใหม่", "open_folder": "📁 เปิดโฟลเดอร์", "redo_clip": "↻ ทำคลิปใหม่"}


def chat_log(d, st):
    """User side = commands.jsonl, Claude side = status.json 'chat'; merged by time."""
    msgs = [dict(m, **{"from": "claude"}) for m in st.get("chat", [])]
    said = {m["text"] for m in msgs}
    job = read_json(d / "job.json", {})
    try:
        msgs += [m for m in narration(d, d.name, job.get("created", "")) if m["text"] not in said]
    except OSError:
        pass
    c = d / "commands.jsonl"
    if c.exists():
        for line in c.read_text(encoding="utf-8").splitlines():
            try:
                cmd = json.loads(line)
            except ValueError:
                continue
            label = CMD_TEXT.get(cmd.get("action"), "") + (f" {cmd['clip']}" if cmd.get("clip") else "")
            text = cmd.get("note", "") if cmd.get("action") == "chat" else " · ".join(x for x in (label, cmd.get("note", "")) if x)
            files = [{"url": f.get("url"), "name": f.get("name")} for f in cmd.get("files", []) if f.get("url")]
            if text or files:
                msgs.append({"from": "user", "text": text, "files": files, "at": cmd.get("at", "")})
    return sorted(msgs, key=lambda m: m.get("at", ""))


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(UI_DIR), **kw)

    def log_message(self, fmt, *args):  # quiet: never risk logging request bodies
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    # ---------- helpers ----------
    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self, limit=1024 * 1024):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("body too large")
        return self.rfile.read(n)

    def body_json(self):
        return json.loads(self.body() or b"{}")

    @staticmethod
    def job_dir(job_id):
        if not JOB_ID.match(job_id):
            raise ValueError("bad job id")
        d = PROJECTS / job_id
        if not d.is_dir():
            raise FileNotFoundError(job_id)
        return d

    def send_file(self, f):
        size = f.stat().st_size
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].partition("-")
            start = int(a) if a else max(0, size - int(b))
            end = min(int(b), size - 1) if a and b else size - 1
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", self.guess_type(str(f)))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        with open(f, "rb") as fh:
            fh.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = fh.read(min(1 << 20, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (ConnectionResetError, BrokenPipeError):
                    return
                remaining -= len(chunk)

    # ---------- routing ----------
    def do_GET(self):
        path = urllib.parse.unquote(self.path.split("?")[0])
        try:
            if path == "/api/recent-media":
                return self.send_json(recent_media())
            if path == "/api/version":
                return self.send_json({"version": VERSION, "root": str(ROOT)})
            if path == "/api/edition":
                return self.send_json({"pro": PRO_FILE.exists(), "buyUrl": BUY_URL})
            if path == "/api/account":
                return self.send_json(account_state())
            if path == "/api/account/google":
                redirect = f"http://127.0.0.1:{self.server.server_address[1]}{GOOGLE_CALLBACK}"
                try:
                    url, state, verifier = cloud.google_start(redirect)
                except cloud.CloudError as e:
                    return self.send_json({"error": str(e)}, 400)
                now_ts = datetime.datetime.now().timestamp()
                for s in [s for s, v in GOOGLE_PENDING.items() if now_ts - v[2] > GOOGLE_PENDING_TTL]:
                    GOOGLE_PENDING.pop(s, None)
                GOOGLE_PENDING[state] = (verifier, redirect, now_ts)
                return self.send_json({"url": url})
            if path == GOOGLE_CALLBACK:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                pending = GOOGLE_PENDING.pop(q.get("state", [""])[0], None)
                if not pending or "code" not in q:
                    page = google_done_page(False, "เข้าสู่ระบบด้วย Google ไม่สำเร็จ — กดปุ่มในหน้า MV Studio ใหม่อีกครั้ง")
                else:
                    try:
                        cloud.google_finish(q["code"][0], pending[0], pending[1])
                        sync_pro_in_background()
                        page = google_done_page(True, "เข้าสู่ระบบแล้ว 🎉")
                    except cloud.CloudError as e:
                        page = google_done_page(False, str(e))
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
                return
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
            if path == "/api/projects":
                out = []
                for f in sorted(PROJECTS.glob("*/status.json"), reverse=True):
                    st = read_json(f, {})
                    st["id"] = f.parent.name
                    out.append({k: st.get(k) for k in ("id", "title", "state", "progress", "preview", "updated", "meta", "message")})
                return self.send_json(out)
            m = re.match(r"^/api/jobs/([^/]+)$", path)
            if m:
                d = self.job_dir(m.group(1))
                st = read_json(d / "status.json", {})
                st["chat"] = chat_log(d, st)
                if st.get("state") == "queued":  # tell the UI which job Claude is busy with instead
                    st["busyWith"] = busy_job(d.name)
                return self.send_json(st)
            for prefix, base in (("/projects/", PROJECTS), ("/library/", LIBRARY)):
                if path.startswith(prefix):
                    f = (base / path[len(prefix):]).resolve()
                    if base.resolve() not in f.parents or not f.is_file():
                        return self.send_error(404)
                    return self.send_file(f)
            return super().do_GET()
        except FileNotFoundError:
            self.send_json({"error": "not found"}, 404)
        except ValueError as e:
            self.send_json({"error": str(e)}, 400)

    def do_POST(self):
        path, _, query = self.path.partition("?")
        try:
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
            if path == "/api/shutdown":  # a newer start.py replacing this outdated server
                self.send_json({"ok": True})
                threading.Thread(target=self.server_ref.shutdown, daemon=True).start()
                return
            if path == "/api/account/login":
                b = self.body_json()
                try:
                    cloud.login(str(b.get("email", "")), str(b.get("password", "")))
                except cloud.CloudError as e:
                    msg = ("บัญชีนี้สมัครด้วย Google — ตั้งรหัสผ่านที่เว็บ Triple School ก่อน แล้วเข้าระบบด้วยอีเมล + รหัสผ่าน"
                           if e.code == "GOOGLE_ONLY" else str(e))
                    return self.send_json({"ok": False, "error": msg, "code": e.code}, 400)
                sync_pro_in_background()
                return self.send_json({"ok": True, **account_state()})
            if path == "/api/account/logout":
                cloud.logout()
                return self.send_json({"ok": True, **account_state()})
            if path == "/api/account/recheck":
                sync_pro_in_background()
                return self.send_json({"ok": True, **account_state()})
            if path == "/api/kie/reset":
                ENV_FILE.unlink(missing_ok=True)
                return self.send_json({"ok": True})
            if path == "/api/upload":
                name = SAFE_NAME.sub("_", urllib.parse.parse_qs(query).get("name", ["file"])[0])[-60:]
                up = LIBRARY / "uploads"
                up.mkdir(parents=True, exist_ok=True)
                dest = up / f"{datetime.datetime.now():%Y%m%d%H%M%S%f}_{name}"
                dest.write_bytes(self.body(MAX_UPLOAD))
                return self.send_json({"url": "/library/uploads/" + dest.name, "path": str(dest)})
            if path == "/api/library":
                LIBRARY.mkdir(exist_ok=True)
                (LIBRARY / "library.json").write_text(json.dumps(self.body_json(), ensure_ascii=False, indent=1), encoding="utf-8")
                return self.send_json({"ok": True})
            if path == "/api/jobs":
                if not cloud.load_account():
                    return self.send_json({"error": "เข้าสู่ระบบ Triple School ก่อนเริ่มสร้าง MV"}, 401)
                job = self.body_json()
                if not PRO_FILE.exists():
                    job = free_job(job)
                replace_queued()  # a newer ▶ supersedes jobs nobody has picked up yet
                job_id = new_job_id(job.get("title") or "mv")
                d = PROJECTS / job_id
                d.mkdir(parents=True)
                job.update(id=job_id, created=now())
                (d / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
                status = {"id": job_id, "title": job.get("title") or "MV ใหม่", "state": "queued", "progress": 0,
                          "message": "รอ AI ผู้ช่วยรับงาน · หน้าต่าง AI ที่สั่ง 'เปิด MV Studio' ต้องเปิดค้างไว้",
                          "tasks": [], "gate": None, "outputs": [], "creditsUsed": 0, "updated": job["created"]}
                (d / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
                return self.send_json({"id": job_id})
            m = re.match(r"^/api/jobs/([^/]+)/open$", path)
            if m:  # open the project folder right here — works even after the worker session has stopped
                d = self.job_dir(m.group(1))
                sub = d / "final" if (d / "final").is_dir() else d
                os.startfile(sub) if hasattr(os, "startfile") else subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(sub)])
                return self.send_json({"ok": True})
            m = re.match(r"^/api/jobs/([^/]+)/command$", path)
            if m:
                d = self.job_dir(m.group(1))
                cmd = self.body_json()
                cmd["at"] = now()
                with open(d / "commands.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps(cmd, ensure_ascii=False) + "\n")
                return self.send_json({"ok": True})
            self.send_json({"error": "not found"}, 404)
        except FileNotFoundError:
            self.send_json({"error": "not found"}, 404)
        except ValueError as e:
            self.send_json({"error": str(e)}, 400)


def free_port(start):
    for port in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    sys.exit("ไม่มีพอร์ตว่างสำหรับเปิด MV Studio")


def running_server(port):
    """(version, root) of an MV Studio server on this port; None when the port is free or not an MV Studio server.
    root is "" for builds that did not report it (another install, or this one before an update)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version", timeout=2) as r:
            d = json.loads(r.read())
            return d.get("version", ""), d.get("root", "")
    except urllib.error.HTTPError:
        return "", ""  # something else (or a very old build) answers on this port
    except Exception:
        return None


def stop_server(port):
    try:
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/api/shutdown", data=b"{}", method="POST"), timeout=3)
    except Exception:
        pass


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


DETACH_WAIT = 300  # seconds: covers a self-update download before the server is up


def detach():
    """--detach: run the server as its own process (so no agent CLI timeout can kill it), print its URL, exit.
    Works the same for Claude Code, Codex, Antigravity, Copilot, opencode … — they only see a short command."""
    log = PROJECTS / ".server.log"
    PROJECTS.mkdir(exist_ok=True)
    args = [sys.executable, str(Path(__file__).resolve()), *[a for a in sys.argv[1:] if a != "--detach"]]
    flags = {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" \
        else {"start_new_session": True}
    with open(log, "w", encoding="utf-8") as out:
        subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, cwd=ROOT, **flags)
    deadline = datetime.datetime.now().timestamp() + DETACH_WAIT
    while datetime.datetime.now().timestamp() < deadline:
        text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        if "running at" in text or "already running at" in text:
            print(text.strip(), flush=True)
            return
        if "Traceback" in text or "ไม่พบ" in text or "ไม่มีพอร์ต" in text:
            sys.exit(text.strip())
        threading.Event().wait(1)
    sys.exit(f"MV Studio ยังไม่ขึ้นภายใน {DETACH_WAIT} วินาที — ดู {log}")


def main():
    if not (UI_DIR / "index.html").exists():
        sys.exit(f"ไม่พบหน้า UI ที่ {UI_DIR}")
    if "--detach" in sys.argv:
        return detach()
    update_then_relaunch()
    PROJECTS.mkdir(exist_ok=True)
    LIBRARY.mkdir(exist_ok=True)
    # One server per install: reuse a current one, replace an outdated one OF THIS FOLDER only —
    # never stop a server that belongs to another MV Studio folder (it may be serving someone's running job).
    for p in range(PREFERRED_PORT, PREFERRED_PORT + 5):
        found = running_server(p)
        if not found or found[1] != str(ROOT):
            continue
        if found[0] == VERSION:
            url = f"http://127.0.0.1:{p}/"
            if "--no-browser" not in sys.argv:
                webbrowser.open(url)
            print(f"MV Studio already running at {url} (reused)", flush=True)
            return
        stop_server(p)
    port = free_port(PREFERRED_PORT)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    Handler.server_ref = server
    url = f"http://127.0.0.1:{port}/"
    if "--no-browser" not in sys.argv:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    print(f"MV Studio running at {url}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
