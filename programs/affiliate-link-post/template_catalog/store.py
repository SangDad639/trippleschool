"""ที่เก็บคลังในเครื่อง — แยกต่อโปรแกรมและต่อบัญชี สลับรุ่นแบบ atomic เก็บรุ่นก่อนหน้าไว้หนึ่งรุ่น

<data>/template-catalog/<tm|sa|ads>/      (ชื่อสั้นเพราะ Windows จำกัดความยาว path 260 ตัวอักษร)
    current-account.json         บัญชีที่ล็อกอินอยู่ (worker อ่านเพื่อหา cache ของบัญชีนี้)
    acct-<hash>/
        active.json              ตัวชี้รุ่นที่ใช้อยู่  {releaseId, etag, snapshot, syncedAt}
        previous.json            ตัวชี้รุ่นก่อนหน้า (ย้อนได้ถ้ารุ่นใหม่มีปัญหาในเครื่อง)
        snapshots/<release>-<etag>.json   manifest เต็มที่ตรวจแล้ว
        assets/<sha256[:32]>.jpg ภาพตัวอย่าง (ตรวจ sha256 เต็มทุกครั้ง)
        pinned/<sha256[:32]>.jpg ภาพที่งานตรึงไว้ — ไม่ถูกเก็บกวาด
        status.json              ผลซิงก์ล่าสุดสำหรับหน้าจอ
"""
import hashlib
import json
import os
import shutil
import time
import uuid
from pathlib import Path

ACCOUNT_DIR = "acct-"
PROGRAM_DIRS = {"affiliate-link-post": "tm", "shopee-affiliate-auto": "sa", "shopee-to-facebook-ads-affiliate": "ads"}


def account_key(user_id):
    """คีย์บัญชีสำหรับชื่อโฟลเดอร์ — ไม่เก็บอีเมลหรือ id ตรง ๆ บนดิสก์"""
    return ACCOUNT_DIR + hashlib.sha256(f"triple-school:{user_id}".encode()).hexdigest()[:16]


def _while_locked(action, tries=40):
    """Windows ปฏิเสธไฟล์ที่อีก thread/process กำลังอ่านหรือแทนที่อยู่ชั่วครู่: รอแล้วลองใหม่ (สูงสุดราว 1 วินาที)"""
    for left in range(tries - 1, -1, -1):
        try:
            return action()
        except PermissionError:
            if not left:
                raise
            time.sleep(0.025)


def _replace(tmp, path):
    try:
        _while_locked(lambda: os.replace(tmp, path))
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def read_json(path, default=None):
    try:
        return json.loads(_while_locked(lambda: Path(path).read_text(encoding="utf-8-sig")))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    """เขียนไฟล์ชั่วคราวแล้ว os.replace — ปิดโปรแกรมกลางคันได้ไฟล์เดิมหรือไฟล์ใหม่ครบ ไม่มีครึ่ง ๆ"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    _replace(tmp, path)


def write_bytes(path, raw):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_bytes(raw)
    _replace(tmp, path)


class Store:
    def __init__(self, data_root, program):
        self.root = Path(data_root) / "template-catalog" / PROGRAM_DIRS[program]
        self.program = program

    # ---- บัญชี
    def set_account(self, key):
        if key:
            write_json(self.root / "current-account.json", {"account": key})
        else:
            try:
                (self.root / "current-account.json").unlink()
            except OSError:
                pass

    def current_account(self):
        value = read_json(self.root / "current-account.json", {}) or {}
        key = value.get("account")
        return key if isinstance(key, str) and key.startswith(ACCOUNT_DIR) and len(key) == len(ACCOUNT_DIR) + 16 else None

    def dir(self, key):
        return self.root / key

    # ---- รุ่นที่ใช้อยู่
    def active(self, key):
        """manifest ที่ใช้อยู่ของบัญชีนี้ หรือ None (ยังไม่เคยซิงก์สำเร็จ / ไฟล์เสีย)"""
        return self._load(key, "active.json")

    def previous(self, key):
        return self._load(key, "previous.json")

    def _load(self, key, name):
        if not key:
            return None
        pointer = read_json(self.dir(key) / name)
        if not isinstance(pointer, dict) or not isinstance(pointer.get("snapshot"), str):
            return None
        snap = self.dir(key) / "snapshots" / Path(pointer["snapshot"]).name
        data = read_json(snap)
        if not isinstance(data, dict):
            return None
        return {"pointer": pointer, "manifest": data}

    def has_asset(self, key, sha):
        path = self.asset_path(key, sha)
        if not path.exists():
            return False
        return hashlib.sha256(path.read_bytes()).hexdigest() == sha

    @staticmethod
    def asset_name(sha):
        return f"{sha[:32]}.jpg"

    def asset_path(self, key, sha):
        return self.dir(key) / "assets" / self.asset_name(sha)

    def put_asset(self, key, sha, raw):
        write_bytes(self.asset_path(key, sha), raw)

    def activate(self, key, manifest, etag, synced_at):
        """บันทึก snapshot แล้วสลับ active ทีเดียว — รุ่นเดิมกลายเป็น previous"""
        d = self.dir(key)
        name = f"{manifest['releaseId']}-{hashlib.sha256((etag or '').encode()).hexdigest()[:12]}.json"
        write_json(d / "snapshots" / name, manifest)
        old = read_json(d / "active.json")
        if isinstance(old, dict) and old.get("snapshot") != name:
            write_json(d / "previous.json", old)
        pointer = {"releaseId": manifest["releaseId"], "etag": etag, "snapshot": name, "syncedAt": synced_at,
                   "schemaVersion": manifest["schemaVersion"], "mode": manifest["mode"]}
        write_json(d / "active.json", pointer)
        self.cleanup(key)
        return pointer

    def touch(self, key, synced_at):
        """304: ข้อมูลเดิมยังล่าสุด — อัปเดตเวลาตรวจเท่านั้น"""
        d = self.dir(key)
        pointer = read_json(d / "active.json")
        if isinstance(pointer, dict):
            pointer["syncedAt"] = synced_at
            write_json(d / "active.json", pointer)

    def cleanup(self, key):
        """เก็บเฉพาะ snapshot/ภาพที่ active หรือ previous ใช้ · ไม่แตะ pinned/ และไฟล์ชั่วคราวที่ยังเขียนอยู่ของรอบนี้"""
        d = self.dir(key)
        keep_snaps, keep_assets = set(), set()
        for name in ("active.json", "previous.json"):
            pointer = read_json(d / name)
            if not isinstance(pointer, dict):
                continue
            keep_snaps.add(pointer.get("snapshot"))
            snap = read_json(d / "snapshots" / str(pointer.get("snapshot")))
            for a in (snap or {}).get("assets", []):
                keep_assets.add(self.asset_name(str(a.get("sha256"))))
        for folder, keep in (("snapshots", keep_snaps), ("assets", keep_assets)):
            for f in (d / folder).glob("*"):
                if f.name not in keep:
                    try:
                        f.unlink()
                    except OSError:
                        pass

    # ---- งานที่ตรึงแล้ว
    def pin_asset(self, key, sha):
        """คัดลอกภาพไปที่ pinned/ — งานที่ตรึงแล้วยังมีภาพแม้คลังถอนรายการหรือเก็บกวาดภาพ"""
        src = self.asset_path(key, sha)
        dst = self.dir(key) / "pinned" / self.asset_name(sha)
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(f"{dst.name}.{uuid.uuid4().hex[:8]}.tmp")
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
        return dst

    # ---- สถานะ
    def status(self, key):
        return read_json(self.dir(key) / "status.json", {}) if key else {}

    def save_status(self, key, value):
        write_json(self.dir(key) / "status.json", value)
