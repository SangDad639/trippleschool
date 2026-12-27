"""เทสต์ client คลัง Template กลาง — ใช้ HTTP server จำลองในเครื่อง ไม่ต่อ Server จริง

    py -3 -m unittest programs/shared/test_template_catalog.py -v
"""
import hashlib
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from template_catalog import TemplateCatalog, adapters, validate  # noqa: E402
from template_catalog import client as client_module  # noqa: E402
from template_catalog import store as store_module  # noqa: E402

PROGRAM = "affiliate-link-post"
JPEG = b"\xff\xd8\xff\xe0" + b"preview-bytes" * 50
JPEG2 = b"\xff\xd8\xff\xe0" + b"second-image" * 40
SHA = hashlib.sha256(JPEG).hexdigest()
SHA2 = hashlib.sha256(JPEG2).hexdigest()
ASSET = "ast_" + "1" * 24
ASSET2 = "ast_" + "2" * 24


def item(tid="tpl_aaaaaaaaaaaa", revision=1, prompt="จัดสินค้าบนเคาน์เตอร์ไม้", asset=ASSET, sha=SHA, legacy=()):
    payload = {"imagePrompt": prompt, "captionGuide": "เริ่มจากสถานการณ์ในครัว"}
    return {"id": tid, "revision": revision, "name": "ครัวเช้าวันหยุด", "category": "รีวิว", "sortOrder": 100,
            "legacyIds": list(legacy), "checksum": validate.checksum(payload),
            "preview": {"assetId": asset, "sha256": sha, "kind": "reference"}, "payload": payload}


def asset(aid=ASSET, sha=SHA, raw=JPEG):
    return {"assetId": aid, "sha256": sha, "mime": "image/jpeg", "bytes": len(raw), "width": 10, "height": 10,
            "path": f"/api/template-center/v1/catalog/{PROGRAM}/assets/{aid}"}


def manifest(release=1, items=None, assets=None, mode="on"):
    return {"schemaVersion": 1, "program": PROGRAM, "mode": mode, "releaseId": release,
            "items": [item()] if items is None else items, "assets": [asset()] if assets is None else assets}


class Fake:
    """Server จำลอง: ตั้งค่า manifest/รูป/สถานะได้ระหว่างเทสต์ และนับคำขอ"""

    def __init__(self):
        self.manifest = manifest()
        self.images = {ASSET: JPEG, ASSET2: JPEG2}
        self.status = 200
        self.raw = None
        self.requests = []
        self.users = {"t1": 1, "t2": 2}
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                fake.requests.append((self.path, dict(self.headers)))
                user = fake.users.get(self.headers.get("Authorization", "").replace("Bearer ", ""))
                if not user or self.headers.get("X-Device-Id") != "d" * 64:
                    return self.send(401, b'{"error":"no","code":"UNAUTHORIZED"}')
                if fake.status != 200:
                    return self.send(fake.status, json.dumps({"error": "ไม่มีสิทธิ์", "code": "NOT_ENTITLED"}).encode())
                if self.path.split("?")[0] == f"/api/template-center/v1/catalog/{PROGRAM}":
                    body = fake.raw if fake.raw is not None else json.dumps(fake.manifest, ensure_ascii=False).encode()
                    etag = '"' + hashlib.sha256(body).hexdigest()[:20] + '"'
                    if self.headers.get("If-None-Match") == etag:
                        return self.send(304, b"")
                    return self.send(200, body, {"ETag": etag})
                for aid, raw in fake.images.items():
                    if self.path.endswith("/assets/" + aid):
                        return self.send(200, raw, {"Content-Type": "image/jpeg"})
                if self.path == "/redirect":
                    return self.send(302, b"", {"Location": "https://evil.example/"})
                return self.send(404, b"{}")

            def send(self, code, body, headers=None):
                self.send_response(code)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def catalog_calls(self):
        return [p for p, _ in self.requests if p.split("?")[0].endswith(PROGRAM)]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class FileClashTests(unittest.TestCase):
    """Windows ไม่ให้แทนที่ไฟล์ที่อีก thread กำลังอ่านหรือเขียน: หน้าเว็บกับตัวซิงก์แตะไฟล์เดียวกันได้ตอนเปิดโปรแกรม"""

    def test_writers_and_readers_share_a_file_without_errors(self):
        import time
        with tempfile.TemporaryDirectory() as root:
            path, errors, until = Path(root) / "a.json", [], time.monotonic() + 1.5
            store_module.write_json(path, {"a": 1})

            def run(step):
                while time.monotonic() < until:
                    try:
                        step()
                    except Exception as e:
                        errors.append(repr(e))
                    time.sleep(0.001)

            def read():
                assert store_module.read_json(path) == {"a": 1}, "อ่านไฟล์ไม่ได้ระหว่างที่อีกฝั่งเขียน"

            threads = [threading.Thread(target=run, args=(s,)) for s in (lambda: store_module.write_json(path, {"a": 1}), read) * 2]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(errors[:3], [])
            self.assertEqual([p.name for p in Path(root).iterdir()], ["a.json"])

    def test_sync_reports_a_disk_error_and_can_run_again(self):
        with tempfile.TemporaryDirectory() as root:
            catalog = TemplateCatalog("affiliate-link-post", root, credentials=lambda: {"token": "t", "device_id": "d", "user_id": 7})
            catalog.store.set_account = lambda key: (_ for _ in ()).throw(PermissionError("locked"))
            for _ in range(2):
                result = catalog.maybe_sync()
                self.assertFalse(result["ok"])
                self.assertEqual(result["code"], "DISK")


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fake = Fake()
        self.clock = Clock()
        self.creds = {"token": "t1", "device_id": "d" * 64, "user_id": 1}
        self.cat = self.make()

    def tearDown(self):
        self.fake.stop()
        self.tmp.cleanup()

    def make(self, creds=True):
        return TemplateCatalog(PROGRAM, self.tmp.name, (lambda: self.creds) if creds else None,
                               server=self.fake.url, clock=self.clock)

    def test_first_sync_activates_and_downloads_preview(self):
        r = self.cat.sync(manual=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual([i["id"] for i in self.cat.items()], ["tpl_aaaaaaaaaaaa"])
        path = self.cat.preview_file(self.cat.items()[0])
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), SHA)
        s = self.cat.status()
        self.assertEqual(s["releaseId"], 1)
        self.assertFalse(s["usingFallback"])
        self.assertEqual(s["lastSuccessAt"], 1000.0)

    def test_not_modified_does_not_download_again(self):
        self.cat.sync()
        before = len(self.fake.requests)
        self.clock.t += 400
        self.assertTrue(self.cat.maybe_sync()["ok"])
        self.assertEqual(len(self.fake.requests) - before, 1, "ได้ 304 ต้องไม่โหลดภาพซ้ำ")
        self.assertIn("If-None-Match", self.fake.requests[-1][1])

    def test_maybe_sync_waits_interval(self):
        self.cat.sync()
        self.assertIsNone(self.cat.maybe_sync(), "ยังไม่ครบ 5 นาทีต้องไม่ซิงก์")
        self.clock.t += 301
        self.assertIsNotNone(self.cat.maybe_sync())

    def test_network_down_keeps_previous_and_backs_off(self):
        self.cat.sync()
        self.fake.stop()
        self.clock.t += 400
        r = self.cat.maybe_sync()
        self.assertFalse(r["ok"])
        self.assertEqual(len(self.cat.items()), 1, "เน็ตหลุดต้องใช้คลังเดิมต่อ")
        self.assertIn("ใช้คลังเดิมต่อ", self.cat.status()["reason"])
        self.clock.t += 301
        self.assertFalse(self.cat.maybe_sync()["ok"])
        self.clock.t += 301
        self.assertIsNone(self.cat.maybe_sync(), "ล้มสองครั้งต้องเว้นช่วงยาวขึ้น (600 วิ)")
        self.assertFalse(self.cat.sync(manual=True)["ok"], "ปุ่มอัปเดตคลังข้ามการเว้นช่วงได้")
        self.fake = Fake()  # tearDown ต้องมี server ให้ปิด

    def test_corrupt_manifest_and_asset_are_rejected(self):
        self.cat.sync()
        self.fake.raw = b'{"schemaVersion":1, broken'
        self.assertEqual(self.cat.sync(manual=True)["code"], "CORRUPT")
        self.fake.raw = None
        bad = manifest(2, items=[item(prompt="แก้แล้ว")])
        bad["items"][0]["checksum"] = "sha256:" + "0" * 64
        self.fake.manifest = bad
        self.assertEqual(self.cat.sync(manual=True)["code"], "INVALID")
        self.fake.manifest = manifest(3, items=[item(asset=ASSET2, sha=SHA2)], assets=[asset(ASSET2, SHA2, JPEG2)])
        self.fake.images[ASSET2] = b"\xff\xd8\xff not the promised bytes"
        self.assertEqual(self.cat.sync(manual=True)["code"], "ASSET_CORRUPT")
        self.assertEqual(self.cat.status()["releaseId"], 1, "ไฟล์เสียต้องไม่สลับคลัง")
        self.assertEqual(self.cat.items()[0]["payload"]["imagePrompt"], "จัดสินค้าบนเคาน์เตอร์ไม้")

    def test_local_corruption_is_repaired_on_next_sync(self):
        self.cat.sync()
        key = self.cat.account()
        self.cat.store.asset_path(key, SHA).write_bytes(b"\xff\xd8\xff broken on disk")
        self.clock.t += 400
        self.assertTrue(self.cat.sync(manual=True)["ok"])
        self.assertTrue(self.cat.store.has_asset(key, SHA), "ภาพที่เสียในเครื่องถูกโหลดใหม่แม้ Server ตอบ 304")
        snap = self.cat.store.dir(key) / "snapshots" / self.cat.store.active(key)["pointer"]["snapshot"]
        tampered = json.loads(snap.read_text(encoding="utf-8"))
        tampered["items"][0]["payload"]["imagePrompt"] = "ถูกแก้ในเครื่อง"
        snap.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.cat.items(), [], "snapshot ที่ checksum ไม่ตรงห้ามใช้")
        self.assertTrue(self.cat.sync(manual=True)["changed"], "ไม่ส่ง ETag เดิมเมื่อไฟล์ในเครื่องเสีย → ได้คลังเต็มกลับมา")
        self.assertEqual(self.cat.items()[0]["payload"]["imagePrompt"], "จัดสินค้าบนเคาน์เตอร์ไม้")

    def test_slow_older_response_never_overwrites_newer(self):
        self.fake.manifest = manifest(5, items=[item(revision=2, prompt="รุ่นใหม่")])
        self.cat.sync()
        self.fake.manifest = manifest(4, items=[item(revision=1, prompt="รุ่นเก่า")])
        self.assertEqual(self.cat.sync(manual=True)["code"], "STALE")
        self.assertEqual(self.cat.items()[0]["payload"]["imagePrompt"], "รุ่นใหม่")

    def test_newer_schema_asks_for_program_update(self):
        self.fake.manifest = dict(manifest(), schemaVersion=validate.SCHEMA_VERSION + 1)
        r = self.cat.sync()
        self.assertIn("อัปเดตโปรแกรม", r["message"])
        self.assertTrue(self.cat.status()["usingFallback"])

    def test_updated_program_syncs_at_start_despite_the_old_wait(self):
        self.fake.manifest = dict(manifest(), schemaVersion=3)
        self.cat.maybe_sync()                       # รุ่นเก่าอ่านไม่ได้ แล้วจดเวลารอไว้
        self.fake.manifest = manifest()
        self.assertIsNone(self.cat.maybe_sync(), "โปรแกรมเดิมยังรอตามเวลา")
        self.cat._asked = None                      # เปิดโปรแกรมใหม่
        self.assertTrue(self.cat.maybe_sync()["ok"])
        self.assertIsNone(self.cat.maybe_sync(), "หลังรอบแรกกลับไปทุก 5 นาที")

    # ---- ข้อมูลรุ่น 2 (ฉากชุด 4 ภาพ)

    def album(self, scenes=("ใกล้", "ใช้งาน", "กว้าง"), version=2):
        entry = item()
        entry["payload"] = dict(entry["payload"], albumScenes=list(scenes))
        entry["checksum"] = validate.checksum(entry["payload"])
        return dict(manifest(items=[entry]), schemaVersion=version)

    def test_client_asks_for_schema_3_and_keeps_scenes(self):
        self.fake.manifest = self.album()
        self.assertTrue(self.cat.sync()["ok"])
        self.assertTrue(self.fake.catalog_calls()[0].endswith("?schema=3"))
        template = adapters.thaimart_template(self.cat.items()[0], None, lambda i: "")
        self.assertEqual(template["albumScenes"], ["ใกล้", "ใช้งาน", "กว้าง"])
        self.assertEqual(self.cat.pin(self.cat.items()[0]["id"])["payload"]["albumScenes"], ["ใกล้", "ใช้งาน", "กว้าง"])

    def test_schema_1_answer_and_old_cache_still_work(self):
        self.assertTrue(self.cat.sync()["ok"], "Server ที่ยังไม่อัปเดตตอบรุ่น 1")
        self.fake.status = 500
        self.cat.sync(manual=True)
        self.assertEqual(len(self.cat.items()), 1, "cache รุ่น 1 ใช้ต่อได้ตอนออฟไลน์หลังอัปเดตโปรแกรม")
        self.assertNotIn("albumScenes", adapters.thaimart_template(self.cat.items()[0], None, lambda i: ""))

    def test_album_only_template_is_marked_and_checked(self):
        good = self.album()
        entry = good["items"][0]
        entry["payload"]["photoFormat"] = "album"
        entry["checksum"] = validate.checksum(entry["payload"])
        validate.manifest(good, PROGRAM)
        self.assertEqual(adapters.thaimart_template(entry, None, lambda i: "")["photoFormat"], "album")
        for broken in (dict(entry["payload"], photoFormat="single"), {k: v for k, v in entry["payload"].items() if k != "albumScenes"}):
            bad = dict(good, items=[dict(entry, payload=broken, checksum=validate.checksum(broken))])
            with self.assertRaises(validate.InvalidCatalog):
                validate.manifest(bad, PROGRAM)

    def test_scenes_must_be_three_texts_and_only_in_schema_2(self):
        for bad in (self.album(("หนึ่ง", "สอง")), self.album(("ก", "ข", " ")), self.album(("ก", "ข", "ค" * 601)), self.album(version=1)):
            with self.assertRaises(validate.InvalidCatalog):
                validate.manifest(bad, PROGRAM)

    def test_revoked_access_stops_central_items_until_restored(self):
        self.cat.sync()
        self.fake.status = 403
        self.assertFalse(self.cat.sync(manual=True)["ok"])
        self.assertEqual(self.cat.items(), [], "ถูกถอนสิทธิ์ห้ามใช้ cache แทนการตรวจสิทธิ์")
        self.fake.status = 200
        self.assertTrue(self.cat.sync(manual=True)["ok"])
        self.assertEqual(len(self.cat.items()), 1)

    def test_cache_is_per_account(self):
        self.cat.sync()
        self.creds = {"token": "t2", "device_id": "d" * 64, "user_id": 2}
        self.assertEqual(self.cat.items(), [], "บัญชีอื่นต้องไม่เห็น cache ของบัญชีแรก")
        self.creds = None
        worker = self.make(creds=False)
        self.assertEqual(worker.items(), [], "ออกจากระบบแล้ว worker ใช้ current-account ล่าสุด (บัญชี 2 ยังไม่ซิงก์)")
        self.creds = {"token": "t1", "device_id": "d" * 64, "user_id": 1}
        self.cat.sync(manual=True)
        self.assertEqual(len(self.make(creds=False).items()), 1, "worker อ่าน cache ของบัญชีที่ล็อกอินล่าสุด")

    def test_withdrawn_item_disappears_but_pin_keeps_data_and_image(self):
        self.cat.sync()
        pin = self.cat.pin("tpl_aaaaaaaaaaaa")
        self.assertEqual(pin["revision"], 1)
        self.fake.manifest = manifest(2, items=[], assets=[])
        self.assertTrue(self.cat.sync(manual=True)["ok"])
        self.assertEqual(self.cat.items(), [], "ถอนแล้วต้องหายจากรายการใหม่ (items ว่าง ≠ โหลดล้ม)")
        self.fake.manifest = manifest(3, items=[], assets=[])
        self.cat.sync(manual=True)  # previous ไม่อ้างภาพแล้ว → ภาพใน assets ถูกเก็บกวาด
        self.assertFalse(self.cat.store.asset_path(self.cat.account(), SHA).exists())
        self.assertTrue(Path(pin["previewFile"]).is_file(), "ภาพที่งานตรึงไว้ต้องยังอยู่")
        self.assertEqual(pin["payload"]["imagePrompt"], "จัดสินค้าบนเคาน์เตอร์ไม้")

    def test_mode_off_falls_back_without_deleting_cache(self):
        self.cat.sync()
        self.fake.manifest = manifest(2, items=[], assets=[], mode="off")
        self.cat.sync(manual=True)
        self.assertTrue(self.cat.status()["usingFallback"])
        self.assertTrue((self.cat.store.dir(self.cat.account()) / "previous.json").is_file())

    def test_single_flight(self):
        self.cat._flight.acquire()
        try:
            self.assertTrue(self.cat.sync()["busy"])
        finally:
            self.cat._flight.release()

    def test_limits_redirects_and_foreign_paths(self):
        self.fake.raw = b"{" + b" " * (client_module.MAX_MANIFEST_BYTES + 10) + b"}"
        self.assertEqual(self.cat.sync()["code"], "TOO_LARGE")
        self.fake.raw = None
        with self.assertRaises(client_module.SyncError):
            self.cat._request("/redirect", self.creds)
        foreign = manifest()
        foreign["assets"][0]["path"] = "https://evil.example/x.jpg"
        with self.assertRaises(validate.InvalidCatalog):
            validate.manifest(foreign, PROGRAM)
        with self.assertRaises(ValueError):
            client_module.server_url("http://example.com")
        self.assertEqual(client_module.server_url("https://api.example.com/"), "https://api.example.com")

    def test_merge_keeps_legacy_ids_and_appends_new(self):
        base = [{"id": "c0aee1000004", "name": "เดิม", "prompt": "p", "preview": "assets/c0aee1000004.jpg"},
                {"id": "c0aee1000003", "name": "อีกตัว", "prompt": "q", "preview": "assets/x.jpg"}]
        replacement = item(tid="tpl_bbbbbbbbbbbb", legacy=["c0aee1000004"])
        new = item(tid="tpl_cccccccccccc")
        merged = adapters.merge(base, [replacement, new], lambda it, lid: adapters.thaimart_template(it, lid, lambda x: "/p.jpg"))
        self.assertEqual([m["id"] for m in merged], ["c0aee1000004", "c0aee1000003", "tpl_cccccccccccc"])
        self.assertEqual(merged[0]["centralId"], "tpl_bbbbbbbbbbbb")
        self.assertEqual(merged[0]["prompt"], "จัดสินค้าบนเคาน์เตอร์ไม้")
        self.assertEqual(merged[1], base[1])

    def test_legacy_id_survives_when_the_program_ships_no_templates(self):
        items = [item(tid="tpl_bbbbbbbbbbbb", legacy=["c0aee1000004"]), item(tid="tpl_cccccccccccc", legacy=["c0aee1000004"]), item(tid="tpl_dddddddddddd")]
        merged = adapters.merge([], items, lambda it, lid: adapters.thaimart_template(it, lid, lambda x: "/p.jpg"))
        self.assertEqual([m["id"] for m in merged], ["c0aee1000004", "tpl_cccccccccccc", "tpl_dddddddddddd"],
                         "Flow ที่เลือกรหัสเดิมไว้ต้องไม่หลุด และรหัสไม่ซ้ำ")
        own = [{"id": "mine", "name": "ของลูกค้า", "prompt": "p", "preview": "https://x.example/a.jpg"}]
        merged = adapters.merge(own, items[:1], lambda it, lid: adapters.thaimart_template(it, lid, lambda x: "/p.jpg"))
        self.assertEqual([m["id"] for m in merged], ["mine", "tpl_bbbbbbbbbbbb"], "คลัง URL ของลูกค้า: แถวที่บันทึก id กลางไว้ต้องไม่หลุด")


if __name__ == "__main__":
    unittest.main()
