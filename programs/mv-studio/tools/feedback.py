"""💬 แจ้งปัญหา / เสนอความคิดเห็น — the green chat button in the app.

The customer types in the app; THEIR OWN AI (the window running /mv-studio) answers. watch.py prints
`FEEDBACK <n> <json>` for the oldest pending message (in both --next-job and --job <id> --next).
The AI first looks for the answer in the app itself (skills, job status, server log), most problems are usage.
Only a real bug / an idea it can't solve becomes a report the customer may send to the MV Studio team.

  py tools/feedback.py reply <n> "<thai text>"               answer in the app chat
  py tools/feedback.py report <n> --kind bug|idea --title "…" --summary "…" [--steps "…"] [--tried "…"]
                                                         offer "ส่งให้ทีมงาน" for user message n (the customer
                                                         presses it; nothing leaves the machine before that)
  py tools/feedback.py ack <n>                            message n fully handled
  py tools/feedback.py show                               print unhandled messages

Files (feedback/<account hash>/, user data, never shipped or overwritten by updates):
  chat.jsonl   {n, at, from: user|ai, kind, text, images[{url,path,name}], report?, sent?}
  .cursor      last user message handled in order
  .claim       {n, t}: a window is answering message n (another window skips it for CLAIM_S)
"""
import argparse
import datetime
import hashlib
import json
import uuid
import os
import platform
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud
import statusio  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "feedback"
CLAIM_S = 600  # a window that took a message but died: another window may answer it after 10 min
MAX_IMAGES = 5
MAX_TEXT = 4000
LOG_LINES = 80
KINDS = ("bug", "idea")
SECRET_RE = re.compile(r"(?i)(api[_-]?key|token|password|secret|authorization)([\"'=:\s]+)(?:bearer\s+)?([^\s\"',}]+)")
BEARER_RE = re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]+")
MAX_IMAGE_BYTES = 4 * 1024 * 1024  # the school backend refuses bigger images


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def scrub(text):
    """Remove the KIE key and anything that looks like a secret before text leaves the machine."""
    key = ""
    try:
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
            if line.startswith("KIE_API_KEY="):
                key = line.split("=", 1)[1].strip()
    except OSError:
        pass
    if key:
        text = text.replace(key, "<KIE_KEY>")
    account_token = (cloud.load_account() or {}).get("token")
    if account_token:
        text = text.replace(account_token, "<hidden>")
    text = re.sub(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "<hidden>", text)
    text = BEARER_RE.sub("Bearer <hidden>", text)
    text = SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}<hidden>", text)
    home = str(Path.home())
    for form in (home, home.replace("\\", "\\\\"), home.replace("\\", "/")):  # plain, JSON-escaped, forward slashes
        text = text.replace(form, "~")
    return text


def log_tail():
    try:
        lines = (ROOT / "projects" / ".server.log").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return scrub("\n".join(lines[-LOG_LINES:]))[-20000:]


def agent_name():
    try:
        return json.loads((ROOT / "projects" / ".listener").read_text(encoding="utf-8")).get("agent", "")
    except (OSError, ValueError):
        return ""


def clean(text, limit=MAX_TEXT):
    return str(text or "").strip()[:limit]


# ---------- used by start.py (/api/feedback*) ----------

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
UI_LIMIT = 200  # newest messages the app shows


class Chat:
    def __init__(self, account):
        self.scope = hashlib.sha256(account["email"].strip().casefold().encode()).hexdigest()
        self.folder = DIR / self.scope
        self.chat = self.folder / "chat.jsonl"
        self.cursor_file = self.folder / ".cursor"
        self.claim = self.folder / ".claim"

    def messages(self):
        try:
            text = self.chat.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        out = []
        for line in text.split("\n"):
            try:
                m = json.loads(line)
            except ValueError:
                continue  # half-written last line: picked up next poll
            if isinstance(m, dict):
                out.append(m)
        return out

    def append(self, msg):
        """Append one message with the next n (locked, so the server and the AI never take the same number)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        with statusio.lock(self.chat):
            # Unique across accounts so a late AI reply cannot reference a different user's message.
            seq = DIR / ".sequence"
            n = statusio.update(seq, lambda last: last + 1, default=0)
            msg = {"n": n, "at": now(), **msg}
            with open(self.chat, "a", encoding="utf-8") as f:
                f.write(json.dumps(msg, ensure_ascii=False) + "\n")
        return msg

    def cursor(self):
        try:
            return int(self.cursor_file.read_text(encoding="utf-8").strip() or 0)
        except FileNotFoundError:
            return 0

    def next_user(self):
        done = self.cursor()
        return next((m for m in self.messages() if m["from"] == "user" and m["n"] > done), None)

    def pending(self):
        if not self.folder.exists():
            return []
        with statusio.lock(self.claim):
            item = self.next_user()
            if not item:
                return []
            claim = statusio.read(self.claim, {})
            if claim.get("n") == item["n"] and time.time() - claim["t"] < CLAIM_S:
                return []
            statusio.write(self.claim, {"n": item["n"], "t": time.time()})
            return [item]

    def ack(self, n):
        with statusio.lock(self.claim):
            if n == self.cursor():
                return
            if (self.next_user() or {}).get("n") != n:
                raise ValueError("ack the oldest pending message first")
            statusio.write(self.cursor_file, n)

    def find(self, n):
        for m in self.messages():
            if m.get("n") == n:
                return m
        return None

    def build_payload(self, report_n, include_log=False):
        """The body POSTed to the school backend when the customer presses ส่งให้ทีมงาน on report message report_n."""
        rep = self.find(report_n)
        if not rep or not rep.get("report"):
            raise ValueError("no such report")
        r = rep["report"]
        about = self.find(r.get("about", 0)) or {}
        images = []
        for img in (about.get("images") or [])[:MAX_IMAGES]:
            p = Path(img.get("path", ""))
            try:
                p.resolve().relative_to((ROOT / "library" / "uploads").resolve())
            except (ValueError, OSError):
                continue  # only files the app itself saved
            ext = p.suffix.lower().lstrip(".")
            typ = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}.get(ext)
            if typ and p.is_file() and p.stat().st_size <= MAX_IMAGE_BYTES:
                import base64
                images.append({"type": typ, "data": base64.b64encode(p.read_bytes()).decode()})
        pro = ROOT / "pro" / "VERSION"
        return {
            "requestId": rep["requestId"],
            "kind": r.get("kind", "bug"), "title": scrub(r.get("title", ""))[:200],
            "summary": scrub(r.get("summary", "")), "steps": scrub(r.get("steps", "")), "tried": scrub(r.get("tried", "")),
            "userMessage": scrub(about.get("text", "")), "log": log_tail() if include_log else "", "images": images,
            "app": {"version": (ROOT / "VERSION").read_text(encoding="utf-8").strip() if (ROOT / "VERSION").exists() else "",
                    "pro": pro.read_text(encoding="utf-8").strip() if pro.exists() else "",
                    "os": f"{platform.system()} {platform.release()}", "agent": agent_name()},
        }

    def mark_sent(self, report_n, remote_id):
        """Rewrite chat.jsonl with `sent` on that report (small file; locked like append)."""
        with statusio.lock(self.chat):
            ms = self.messages()
            for m in ms:
                if m.get("n") == report_n:
                    m["sent"] = remote_id
            tmp = self.chat.with_suffix(".tmp")
            tmp.write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in ms), encoding="utf-8")
            for attempt in range(20):  # Windows: a reader holding chat.jsonl open makes os.replace fail for a moment
                try:
                    os.replace(tmp, self.chat)
                    return
                except PermissionError:
                    if attempt == 19:
                        raise
                    time.sleep(0.1)

    def add_user(self, body):
        """POST /api/feedback {kind, text, images:[{url,path,name}]} -> the stored message. Raises ValueError (Thai)."""
        kind = body.get("kind") if body.get("kind") in KINDS else "bug"
        text = clean(body.get("text"))
        raw = body.get("images") or []
        if not isinstance(raw, list) or len(raw) > MAX_IMAGES:
            raise ValueError(f"แนบรูปได้ไม่เกิน {MAX_IMAGES} รูป")
        uploads = (ROOT / "library" / "uploads").resolve()
        images = []
        for img in raw:
            p = uploads / Path(str((img or {}).get("path", ""))).name  # never look at a place the page names
            try:
                ok = p.suffix.lower() in IMAGE_EXT and p.is_file()
            except OSError:
                ok = False
            if not ok:
                raise ValueError("แนบได้เฉพาะรูปภาพ")
            if p.stat().st_size > MAX_IMAGE_BYTES:
                raise ValueError("รูปละไม่เกิน 4 MB")
            images.append({"url": "/library/uploads/" + p.name, "path": str(p), "name": clean(img.get("name"), 80)})
        if not text and not images:
            raise ValueError("พิมพ์ข้อความหรือแนบรูปก่อนส่ง")
        return self.append({"from": "user", "kind": kind, "text": text, "images": images})

    def ui_messages(self):
        """Messages for the app: no local file paths."""
        out = []
        for m in self.messages()[-UI_LIMIT:]:
            m = dict(m)
            m.pop("requestId", None)
            m["images"] = [{"url": i.get("url"), "name": i.get("name")} for i in m.get("images") or []]
            out.append(m)
        return out

    def handled(self):
        """True when every user message has been answered (acked)."""
        users = [m["n"] for m in self.messages() if m.get("from") == "user"]
        return not users or max(users) <= self.cursor()


def current():
    account = cloud.load_account()
    return Chat(account) if account and account.get("email") else None


def pending():
    chat = current()
    return chat.pending() if chat else []


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("reply")
    p.add_argument("about", type=int)
    p.add_argument("text")
    p = sub.add_parser("report")
    p.add_argument("about", type=int, help="the user message this report is about")
    p.add_argument("--kind", choices=KINDS, required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--summary", required=True)
    p.add_argument("--steps", default="")
    p.add_argument("--tried", default="")
    p = sub.add_parser("ack")
    p.add_argument("n", type=int)
    sub.add_parser("show")
    a = ap.parse_args()
    chat = current()
    if not chat:
        sys.exit("เข้าสู่ระบบก่อน")
    if a.cmd in ("reply", "report") and (chat.next_user() or {}).get("n") != a.about:
        sys.exit("message is not pending for this account")
    if a.cmd == "reply":
        chat.append({"from": "ai", "text": clean(a.text)})
    elif a.cmd == "report":
        chat.append({"from": "ai", "requestId": str(uuid.uuid4()),
                "text": "ตรวจข้อความและรูปแนบก่อนส่ง หากมีคีย์หรือข้อมูลส่วนตัว ให้ส่งข้อความใหม่พร้อมรูปที่ปิดบังข้อมูลแล้ว",
                "report": {"about": a.about, "kind": a.kind, "title": clean(a.title, 200), "summary": clean(a.summary),
                           "steps": clean(a.steps), "tried": clean(a.tried)}})
    elif a.cmd == "ack":
        chat.ack(a.n)
    else:
        for m in chat.messages():
            if m.get("from") == "user" and m.get("n", 0) > chat.cursor():
                print(f"FEEDBACK {m['n']} {json.dumps(m, ensure_ascii=False)}")
    print("ok")


if __name__ == "__main__":
    main()
