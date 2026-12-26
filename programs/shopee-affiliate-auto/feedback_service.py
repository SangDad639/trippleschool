"""Host adapter. Chat storage, claims, reports and CLI are MV Studio originals."""
import base64
import importlib.util
import re
import sys
import threading
import types
from pathlib import Path
from functools import lru_cache

_IMPORT_LOCK = threading.Lock()


def load_original(root, identity):
    folder = Path(__file__).resolve().parent / "feedback_original"
    with _IMPORT_LOCK:
        def load(name, filename):
            spec = importlib.util.spec_from_file_location(name, folder / filename)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        state = load("mvstudio_feedback_statusio", "statusio.py")
        cloud = types.ModuleType("cloud")
        cloud.load_account = lambda: {"email": identity()}
        saved = {name: sys.modules.get(name) for name in ("cloud", "statusio")}
        sys.modules.update(cloud=cloud, statusio=state)
        original_path = list(sys.path)
        try:
            original = load("mvstudio_feedback_original", "feedback.py")
        finally:
            sys.path[:] = original_path
            for name, module in saved.items():
                if module is None:sys.modules.pop(name, None)
                else:sys.modules[name] = module
        original.ROOT = Path(root)
        original.DIR = Path(root) / "feedback"
        return original


@lru_cache(maxsize=16)
def listener_for(folder):
    # Each account has its own listener. Never share the MV project's heartbeat.
    path = Path(__file__).resolve().parent / "feedback_original" / "listener.py"
    spec = importlib.util.spec_from_file_location("mvstudio_listener", path)
    listener = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(listener)
    listener.PROJECTS = folder
    return listener


class FeedbackService:
    def __init__(self, root, *, name, slug, version, identity, remote):
        self.root, self.name, self.slug, self.version = Path(root), name, slug, version
        self.identity, self.remote = identity, remote
        self.original = load_original(root, identity)
        self.send_lock = threading.Lock()

    def current(self):
        chat = self.original.current()
        if not chat or not self.identity():
            raise ValueError("เข้าสู่ระบบ Triple School ก่อนแจ้งปัญหา")
        return chat

    def scope(self):
        return self.current().scope

    def require_scope(self, body):
        chat = self.current()
        if body.get("scope") != chat.scope:
            raise ValueError("บัญชีเปลี่ยนไป กรุณาเปิดแชทอีกครั้ง")
        return chat

    def state(self):
        chat = self.current()
        return dict(scope=chat.scope, messages=chat.ui_messages(),
                    aiOnline=listener_for(chat.folder).listener_alive(), handled=chat.handled())

    def image(self, scope, identifier):
        if not isinstance(identifier, str) or not re.fullmatch(re.escape(scope) + r"-[a-f0-9]{32}\.(?:jpg|jpeg|png|webp|gif)", identifier):
            raise ValueError("ไม่พบรูป")
        return (self.root / "library" / "uploads" / identifier).read_bytes()

    def upload(self, body):
        from PIL import Image, UnidentifiedImageError
        from io import BytesIO
        import uuid
        chat = self.require_scope(body)
        data = body.get("data")
        if not isinstance(data, str) or len(data) > self.original.MAX_IMAGE_BYTES * 4 // 3 + 8:
            raise ValueError("รูปละไม่เกิน 4 MB")
        raw = base64.b64decode(data, validate=True)
        if not raw or len(raw) > self.original.MAX_IMAGE_BYTES:
            raise ValueError("รูปละไม่เกิน 4 MB")
        try:
            with Image.open(BytesIO(raw)) as image:
                ext = {"JPEG": "jpg", "PNG": "png", "GIF": "gif", "WEBP": "webp"}.get(image.format)
                if not ext or image.width * image.height > 24_000_000:
                    raise ValueError("ไฟล์รูปไม่ถูกต้อง")
                image.verify()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
            raise ValueError("ไฟล์รูปไม่ถูกต้อง") from None
        identifier = chat.scope + "-" + uuid.uuid4().hex + "." + ext
        target = self.root / "library" / "uploads" / identifier
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        return dict(path=str(target), url="/library/uploads/" + identifier, name=str(body.get("name", "รูปแนบ"))) 

    def add_user(self, body):
        chat = self.require_scope(body)
        text, images = body.get("text", ""), body.get("images", [])
        if not isinstance(text, str) or len(text) > self.original.MAX_TEXT or not isinstance(images, list) or len(images) > self.original.MAX_IMAGES:
            raise ValueError("ข้อความไม่เกิน 4,000 ตัวอักษร และแนบได้ไม่เกิน 5 รูป")
        for img in images:
            if not isinstance(img, dict):raise ValueError("ไฟล์รูปไม่ถูกต้อง")
            path = Path(str(img.get("path", "")))
            if path.parent.resolve() != (self.root / "library" / "uploads").resolve():
                raise ValueError("ไฟล์รูปไม่ถูกต้อง")
            self.image(chat.scope, path.name)
        message = chat.add_user(body)
        return dict(ok=True, n=message["n"])

    def send(self, body):
        chat = self.require_scope(body)
        with self.send_lock:
            n = body.get("n")
            if type(n) is not int:raise ValueError("ไม่พบรายงานนี้")
            message = chat.find(n)
            if not message or not message.get("report"):raise ValueError("ไม่พบรายงานนี้")
            if message.get("sent"):return dict(ok=True, id=message["sent"])
            payload = chat.build_payload(n, body.get("includeLog") is True)
            payload["title"] = ("[" + self.name + "] " + payload["title"])[:200]
            payload["app"].update(version=self.version, agent=self.name)
            response = self.remote("POST", "/feedback", payload, chat.scope)
            if not isinstance(response, dict) or type(response.get("id")) is not int or response["id"] <= 0:
                raise ValueError("ยังไม่ได้เลขรายงาน ลองส่งใหม่")
            chat.mark_sent(n, response["id"])
            return dict(ok=True, id=response["id"])

    def remote_status(self):
        chat = self.current()
        sent = {m["sent"] for m in chat.messages() if m.get("sent")}
        if not sent:return []
        rows = self.remote("GET", "/feedback/mine", None, chat.scope)
        if not isinstance(rows, list):raise ValueError("อ่านสถานะรายงานไม่สำเร็จ")
        return [r for r in rows if isinstance(r, dict) and r.get("id") in sent]
