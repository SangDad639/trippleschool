"""ตัวซิงก์คลัง Template กลางสำหรับโปรแกรมลูกค้า (ใช้ร่วมกันสามโปรแกรม — stdlib ล้วน)

ลำดับต่อรอบ: ขอ manifest (If-None-Match) → ตรวจทั้งชุด → โหลดเฉพาะภาพที่ checksum ยังไม่มี → ตรวจภาพ
→ สลับ active แบบ atomic · ล้มตรงไหนก็ใช้รุ่นเดิมต่อและบันทึกสาเหตุให้หน้าจอ

- ซิงก์ได้ทีละรอบ (single-flight) · รอบอัตโนมัติเว้นช่วงตามจำนวนครั้งที่ล้ม · ปุ่ม "อัปเดตคลัง" ข้ามการเว้นช่วง
- คุยได้เฉพาะ Server ที่ตั้งไว้ (ไม่ตาม redirect, ภาพต้องอยู่ใต้ path ของคลังโปรแกรมนี้) จำกัดขนาด manifest/ภาพ
- ผลที่ releaseId เก่ากว่ารุ่นที่ใช้อยู่ (ตอบช้า) ไม่ทับรุ่นใหม่
- cache แยกต่อบัญชี · Server ตอบว่าไม่มีสิทธิ์ (403) = หยุดใช้รายการกลางของบัญชีนี้จนกว่าจะได้สิทธิ์คืน
"""
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import validate
from .store import Store, account_key

DEFAULT_SERVER = "https://be-production-0eef4.up.railway.app"
SERVER_ENV = "TRIPLE_TEMPLATE_CENTER_URL"
CATALOG_PATH = "/api/template-center/v1/catalog/"
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
TIMEOUT = 20
INTERVAL = 300
MAX_BACKOFF = 3600


class SyncError(Exception):
    def __init__(self, message, code="SYNC_FAILED", revoke=False):
        super().__init__(message)
        self.code = code
        self.revoke = revoke


def server_url(value=None):
    """Server ที่อนุญาต: https เท่านั้น · http ได้เฉพาะ 127.0.0.1/localhost (ระบบทดสอบในเครื่อง)"""
    raw = (value or os.environ.get(SERVER_ENV) or DEFAULT_SERVER).strip().rstrip("/")
    u = urllib.parse.urlsplit(raw)
    local = u.hostname in ("127.0.0.1", "localhost")
    if u.scheme != "https" and not (u.scheme == "http" and local):
        raise ValueError("Server ของคลัง Template ต้องเป็น https://")
    if u.username or u.password or u.query or u.fragment or (u.path not in ("", "/")):
        raise ValueError("URL ของ Server คลัง Template ไม่ถูกต้อง")
    return f"{u.scheme}://{u.netloc}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirect ไม่อนุญาต", headers, fp)


def _opener():
    return urllib.request.build_opener(_NoRedirect())


def _read_limited(response, limit):
    raw = response.read(limit + 1)
    if len(raw) > limit:
        raise SyncError("ไฟล์จาก Server ใหญ่เกินกำหนด", "TOO_LARGE")
    return raw


class TemplateCatalog:
    """credentials(): คืน {"token", "device_id", "user_id"} ของบัญชีที่ล็อกอินและมีสิทธิ์อยู่ หรือ None"""

    def __init__(self, program, data_root, credentials, server=None, opener=None, clock=time.time, track_account=True):
        if program not in validate.PROGRAMS:
            raise ValueError(f"ไม่รู้จักโปรแกรม {program}")
        self.program = program
        self.store = Store(data_root, program)
        self.credentials = credentials
        self.server = server_url(server)
        self.opener = opener or _opener()
        self.clock = clock
        # track_account: เขียน current-account.json ให้ worker process อ่าน (โปรแกรมที่ไม่มี worker ปิดได้)
        self.track_account = track_account
        self._flight = threading.Lock()
        self._asked = None  # บัญชีที่ซิงก์แล้วตั้งแต่เปิดโปรแกรม

    # ------------------------------------------------------------ อ่าน (ใช้ได้ทั้ง main และ worker)

    def account(self):
        """บัญชีของ cache ที่จะอ่าน
        main process (มี credentials): บัญชีที่ล็อกอินอยู่ และอัปเดต current-account.json ให้ worker ทันที
        (เปลี่ยนบัญชี/ออกจากระบบแล้ว worker ต้องไม่อ่าน cache ของบัญชีเดิม) · worker: อ่านจาก current-account.json
        """
        if self.credentials is None:
            return self.store.current_account()
        creds = self._creds()
        key = account_key(creds["user_id"]) if creds else None
        if self.track_account and self.store.current_account() != key:
            self.store.set_account(key)
        return key

    def snapshot(self):
        """manifest ที่ใช้งานได้ของบัญชีปัจจุบัน หรือ None (ใช้คลังแถมของโปรแกรม)"""
        key = self.account()
        if not key or self.store.status(key).get("revoked"):
            return None
        active = self.store.active(key)
        if not active:
            return None
        manifest = active["manifest"]
        try:
            validate.manifest(manifest, self.program)
        except validate.InvalidCatalog:
            return None
        return manifest if manifest["mode"] == "on" else None

    def items(self):
        snap = self.snapshot()
        return list(snap["items"]) if snap else []

    def item(self, template_id):
        return next((i for i in self.items() if i["id"] == template_id), None)

    def preview_file(self, item):
        """ไฟล์ภาพตัวอย่างในเครื่องที่ตรวจ checksum แล้ว หรือ None"""
        key = self.account()
        preview = (item or {}).get("preview")
        if not key or not preview:
            return None
        # ตรวจ checksum ทุกครั้ง: ไฟล์ที่เสียหรือถูกแก้ในเครื่องไม่ถูกแสดง (ซิงก์รอบถัดไปโหลดใหม่)
        return self.store.asset_path(key, preview["sha256"]) if self.store.has_asset(key, preview["sha256"]) else None

    def video_example(self, template_id):
        item = self.item(template_id) if validate.TEMPLATE_ID.fullmatch(str(template_id)) else None
        video = ((item or {}).get("payload") or {}).get("video")
        creds = self.credentials() if self.credentials else None
        if not video or not creds:
            return None
        path = CATALOG_PATH + self.program + "/assets/" + video["exampleAssetId"]
        with self._request(path, creds, accept="video/mp4") as response:
            if response.headers.get_content_type() != "video/mp4":
                raise SyncError("ไฟล์ตัวอย่างไม่ใช่วิดีโอ")
            return _read_limited(response, 24 * 1024 * 1024)

    def pin(self, template_id):
        """ตรึงรายการไว้กับงาน: revision, payload, checksum และภาพ (คัดลอกไว้ไม่ให้ถูกเก็บกวาด)"""
        snap = self.snapshot()
        item = next((i for i in (snap or {}).get("items", []) if i["id"] == template_id), None)
        if not item:
            return None
        key = self.account()
        image = None
        if item.get("preview") and self.store.has_asset(key, item["preview"]["sha256"]):
            image = str(self.store.pin_asset(key, item["preview"]["sha256"]))
        return {
            "source": "template-center",
            "templateId": item["id"],
            "revision": item["revision"],
            "releaseId": snap["releaseId"],
            "checksum": item["checksum"],
            "name": item["name"],
            "payload": json.loads(json.dumps(item["payload"])),
            "previewFile": image,
            "previewSha256": item["preview"]["sha256"] if item.get("preview") else None,
            "previewKind": item["preview"]["kind"] if item.get("preview") else None,
        }

    def status(self):
        key = self.account()
        s = dict(self.store.status(key)) if key else {}
        active = self.store.active(key) if key else None
        s.update({
            "program": self.program,
            "loggedIn": bool(self._creds()),
            "releaseId": active["pointer"]["releaseId"] if active else None,
            "items": len(self.items()),
            "usingFallback": self.snapshot() is None,
        })
        if s["usingFallback"] and not s.get("reason"):
            s["reason"] = "ใช้คลังที่มากับโปรแกรม (ยังไม่เคยซิงก์สำเร็จ)" if not active else "คลังกลางปิดอยู่ ใช้คลังที่มากับโปรแกรม"
        return s

    # ------------------------------------------------------------ ซิงก์ (main process เท่านั้น)

    def maybe_sync(self):
        """รอบอัตโนมัติ: ทุก ~5 นาที และเว้นช่วงยาวขึ้นเมื่อเชื่อมต่อไม่ได้
        เปิดโปรแกรมหรือเปลี่ยนบัญชีแล้วซิงก์ทันทีหนึ่งครั้ง ไม่รอเวลาที่โปรแกรมรุ่นก่อนจดไว้"""
        creds = self._creds()
        if not creds:
            return None
        key = account_key(creds["user_id"])
        s = self.store.status(key)
        if self._asked == key and self.clock() < float(s.get("nextAttemptAt") or 0):
            return None
        return self.sync()

    def sync(self, manual=False):
        """ซิงก์หนึ่งรอบ — คืนสถานะ ไม่โยน exception (ปุ่มในหน้าจอแสดงผลได้เสมอ)"""
        if not self._flight.acquire(blocking=False):
            return {"ok": False, "busy": True, "message": "กำลังอัปเดตคลังอยู่"}
        try:
            return self._sync_locked(manual)
        except OSError as e:  # ดิสก์เต็มหรือไฟล์ถูกล็อกนาน: รอบถัดไปลองใหม่ ตัวตั้งเวลาต้องไม่ตาย
            return {"ok": False, "message": f"บันทึกคลังลงเครื่องไม่สำเร็จ ({e.strerror or e})", "code": "DISK"}
        finally:
            self._flight.release()

    def _creds(self):
        try:
            c = self.credentials() if self.credentials else None
        except Exception:
            return None
        if not c or not c.get("token") or not c.get("device_id") or c.get("user_id") in (None, ""):
            return None
        return c

    def _sync_locked(self, manual):
        creds = self._creds()
        if not creds:
            return {"ok": False, "message": "เข้าสู่ระบบก่อนจึงอัปเดตคลังได้"}
        key = account_key(creds["user_id"])
        self.store.set_account(key)
        self._asked = key
        now = self.clock()
        status = dict(self.store.status(key))
        status["lastAttemptAt"] = now
        try:
            changed, release = self._fetch_and_activate(key, creds, now)
        except SyncError as e:
            failures = int(status.get("failures") or 0) + 1
            status.update({
                "failures": failures, "lastError": str(e), "lastErrorCode": e.code, "lastErrorAt": now,
                "nextAttemptAt": now + min(INTERVAL * (2 ** (failures - 1)), MAX_BACKOFF),
                "reason": f"ใช้คลังเดิมต่อ: {e}",
            })
            if e.revoke:
                status["revoked"] = True
                status["reason"] = str(e)
            self.store.save_status(key, status)
            return {"ok": False, "message": str(e), "code": e.code, **self._public(status)}
        status.update({"failures": 0, "lastSuccessAt": now, "nextAttemptAt": now + INTERVAL, "reason": "",
                       "revoked": False, "lastError": "", "lastErrorCode": "", "releaseId": release})
        self.store.save_status(key, status)
        return {"ok": True, "changed": changed, "releaseId": release, **self._public(status)}

    @staticmethod
    def _public(status):
        return {k: status.get(k) for k in ("lastSuccessAt", "lastAttemptAt", "lastError", "nextAttemptAt", "failures")}

    def _request(self, path, creds, etag=None, accept="application/json"):
        headers = {"Authorization": f"Bearer {creds['token']}", "X-Device-Id": creds["device_id"], "Accept": accept}
        if etag:
            headers["If-None-Match"] = etag
        req = urllib.request.Request(self.server + path, headers=headers)
        try:
            return self.opener.open(req, timeout=TIMEOUT)
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return None
            code = "HTTP_%d" % e.code
            try:
                body = json.loads(e.read(65536).decode("utf-8"))
                code = body.get("code") or code
                message = body.get("error") or ""
            except (ValueError, OSError):
                message = ""
            if e.code == 403:
                raise SyncError(message or "บัญชีนี้ยังไม่มีสิทธิ์รับคลัง Template", code, revoke=True)
            if e.code == 401:
                raise SyncError(message or "เข้าสู่ระบบใหม่เพื่ออัปเดตคลัง", code)
            raise SyncError(message or f"Server ตอบ {e.code}", code)
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise SyncError(f"เชื่อมต่อ Server ไม่ได้ ({getattr(e, 'reason', e)})", "NETWORK")

    def _fetch_and_activate(self, key, creds, now):
        current = self.store.active(key)
        if current:
            try:
                validate.manifest(current["manifest"], self.program)
            except validate.InvalidCatalog:
                current = None  # ไฟล์ในเครื่องเสีย: ไม่ส่ง ETag เดิม เพื่อให้ได้คลังเต็มกลับมา
        etag = current["pointer"].get("etag") if current else None
        response = self._request(f"{CATALOG_PATH}{self.program}?schema={validate.SCHEMA_VERSION}", creds, etag=etag)
        if response is None:
            # คลังไม่เปลี่ยน — ซ่อมภาพที่หายหรือเสียในเครื่องโดยไม่สลับรุ่น
            self._ensure_assets(key, current["manifest"], creds)
            self.store.touch(key, now)
            return False, current["pointer"]["releaseId"]
        with response:
            if response.status != 200:
                raise SyncError(f"Server ตอบ {response.status}")
            new_etag = response.headers.get("ETag")
            raw = _read_limited(response, MAX_MANIFEST_BYTES)
        try:
            data = json.loads(raw.decode("utf-8"))
        except ValueError:
            raise SyncError("คลังที่ได้รับอ่านไม่ได้ (ไฟล์เสีย)", "CORRUPT")
        try:
            validate.manifest(data, self.program)
        except validate.InvalidCatalog as e:
            raise SyncError(str(e), "INVALID")
        if current and data["releaseId"] < current["pointer"]["releaseId"]:
            raise SyncError("ได้คลังรุ่นเก่ากว่าที่ใช้อยู่ ไม่สลับ", "STALE")
        self._ensure_assets(key, data, creds)
        data.pop("generatedAt", None)
        self.store.activate(key, data, new_etag, now)
        return True, data["releaseId"]

    def _ensure_assets(self, key, manifest, creds):
        """โหลดเฉพาะภาพที่ยังไม่มีหรือ checksum ไม่ตรง (ภาพเดิมที่ถูกต้องไม่โหลดซ้ำ)"""
        for a in manifest["assets"]:
            if not self.store.has_asset(key, a["sha256"]):
                self.store.put_asset(key, a["sha256"], self._download_asset(a, creds))

    def _download_asset(self, asset, creds):
        response = self._request(asset["path"], creds, accept="image/jpeg")
        if response is None:
            raise SyncError("Server ไม่ส่งภาพ", "ASSET")
        with response:
            raw = _read_limited(response, validate.MAX_ASSET_BYTES)
        if hashlib.sha256(raw).hexdigest() != asset["sha256"] or not validate.is_jpeg(raw):
            raise SyncError("ภาพตัวอย่างที่ได้รับไม่ตรง checksum (ไฟล์เสีย)", "ASSET_CORRUPT")
        return raw


def start_background(catalog, stop=None, wake=None, poll=30):
    """thread ซิงก์เบื้องหลัง: ตอนเปิดโปรแกรม แล้วทุก ~5 นาที (maybe_sync ดูช่วงเว้นเอง)"""
    stop = stop or threading.Event()
    wake = wake or threading.Event()

    def loop():
        while not stop.is_set():
            try:
                catalog.maybe_sync()
            except Exception:  # ไม่ให้ thread ตาย — สาเหตุถูกบันทึกใน status แล้ว
                pass
            wake.wait(poll)
            wake.clear()

    t = threading.Thread(target=loop, name=f"template-catalog-{catalog.program}", daemon=True)
    t.start()
    return t
