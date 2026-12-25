"""MP4 upload and playback: real file checks, server-chosen names, HTTP Range. Local files only."""
import json
from pathlib import Path
import struct
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from features import media
from start import build_server
from test_engine import FakeProvider


def box(kind, body):
    return struct.pack(">I4s", 8 + len(body), kind) + body


def mp4(seconds=12.0, version=0, moov_last=True, scale=1000):
    """A tiny MP4: ftyp, an mdat of filler and moov/mvhd with the length."""
    if version == 1:
        mvhd = bytes([1, 0, 0, 0]) + struct.pack(">QQIQ", 0, 0, scale, int(seconds * scale)) + b"\0" * 80
    else:
        mvhd = bytes([0, 0, 0, 0]) + struct.pack(">IIII", 0, 0, scale, int(seconds * scale)) + b"\0" * 80
    ftyp = box(b"ftyp", b"isom" + struct.pack(">I", 512) + b"isomiso2mp41")
    moov = box(b"moov", box(b"mvhd", mvhd))
    mdat = box(b"mdat", b"\x00" * 4096)
    return ftyp + (mdat + moov if moov_last else moov + mdat)


class ProbeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def file(self, raw):
        path = self.dir / "x.mp4"
        path.write_bytes(raw)
        return path

    def test_reads_the_length_of_a_real_mp4_wherever_moov_is(self):
        self.assertEqual(media.probe(self.file(mp4(12.5)))["seconds"], 12.5)
        self.assertEqual(media.probe(self.file(mp4(30, moov_last=False)))["seconds"], 30)
        self.assertEqual(media.probe(self.file(mp4(45, version=1)))["seconds"], 45)

    def test_anything_that_is_not_an_mp4_is_refused(self):
        for raw in (b"", b"hello world, not a video at all", b"\x89PNG\r\n\x1a\n" + b"\0" * 64,
                    box(b"ftyp", b"isom") + box(b"mdat", b"\0" * 32),            # no length anywhere
                    mp4()[:-20],                                                  # cut short
                    struct.pack(">I4s", 4, b"ftyp") + b"\0" * 32):                # a box smaller than its header
            with self.assertRaises(media.NotMp4, msg=raw[:16]):
                media.probe(self.file(raw))

    def test_an_id_is_never_a_path(self):
        for bad in ("../x", "a" * 31, "A" * 32, "", None, "a" * 32 + "/.."):
            with self.assertRaises(ValueError):
                media.folder(self.dir, bad)


class UploadCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.server = build_server(0, temp.name, account_factory=lambda data, port: Mock(),
                                   provider_factory=lambda engine: FakeProvider(), scanner_factory=lambda: Mock())
        self.server.account.allowed.return_value = True
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.stop, thread)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def stop(self, thread):
        self.server.shutdown()
        self.server.server_close()
        thread.join()
        self.server.engine.close()

    def call(self, path, body=None, headers=None):
        try:
            with urlopen(Request(self.base + path, data=body, headers=headers or {})) as response:
                return response.status, response.read(), response.headers
        except HTTPError as error:
            return error.code, error.read(), error.headers

    def upload(self, raw, token=True, name="คลิปของฉัน.mp4"):
        headers = {"Content-Type": "video/mp4", "X-File-Name": name.encode("utf8").decode("latin-1")}
        if token:
            headers["X-App-Token"] = self.server.token
        status, body, _ = self.call("/api/upload", raw, headers)
        return status, json.loads(body or b"{}")

    def folders(self):
        tasks = self.root / "tasks"
        return sorted(p.name for p in tasks.iterdir()) if tasks.is_dir() else []


class UploadTests(UploadCase):
    def test_an_mp4_is_kept_under_a_name_the_server_chose(self):
        status, answer = self.upload(mp4(20))
        self.assertEqual(status, 200, answer)
        clip = answer["clip"]
        self.assertRegex(clip["id"], r"^[a-f0-9]{32}$")
        self.assertEqual(clip["seconds"], 20)
        self.assertEqual(self.folders(), [clip["id"]])
        kept = sorted(p.name for p in (self.root / "tasks" / clip["id"]).iterdir())
        self.assertEqual(kept, ["clip.json", "clip.mp4"])
        self.assertEqual(media.info(self.root, clip["id"])["size"], len(mp4(20)))

    def test_a_file_that_is_not_an_mp4_leaves_nothing_behind(self):
        status, answer = self.upload(b"MZ" + b"\0" * 4000)
        self.assertEqual(status, 400)
        self.assertTrue(answer["error"])
        self.assertEqual(self.folders(), [])

    def test_too_long_and_too_big_are_refused(self):
        status, _ = self.upload(mp4(seconds=media.MAX_SECONDS + 5))
        self.assertEqual(status, 400)
        with patch.object(media, "MAX_BYTES", 100):
            status, answer = self.upload(mp4(10))
        self.assertEqual(status, 400)
        self.assertIn("MB", answer["error"])
        self.assertEqual(self.folders(), [])

    def test_upload_needs_the_token_and_a_sign_in(self):
        status, _ = self.upload(mp4(), token=False)
        self.assertEqual(status, 403)
        self.server.account.allowed.return_value = False
        status, _ = self.upload(mp4())
        self.assertEqual(status, 401)
        self.assertEqual(self.folders(), [])

    def test_a_path_in_json_is_not_a_way_in(self):
        body = json.dumps({"action": "queueAdd", "clip": "../../state.sqlite"}).encode()
        status, raw, _ = self.call("/api/action", body, {"X-App-Token": self.server.token})
        self.assertEqual(status, 400)
        self.assertEqual(self.folders(), [])


class PlaybackTests(UploadCase):
    def setUp(self):
        super().setUp()
        self.raw = mp4(15)
        self.clip = self.upload(self.raw)[1]["clip"]["id"]

    def test_the_whole_clip_and_a_range_of_it(self):
        status, body, headers = self.call("/api/clip?id=" + self.clip)
        self.assertEqual((status, body, headers["Content-Type"]), (200, self.raw, "video/mp4"))
        self.assertEqual(headers["Accept-Ranges"], "bytes")
        status, body, headers = self.call("/api/clip?id=" + self.clip, headers={"Range": "bytes=4-11"})
        self.assertEqual((status, body), (206, self.raw[4:12]))
        self.assertEqual(headers["Content-Range"], f"bytes 4-11/{len(self.raw)}")
        status, body, _ = self.call("/api/clip?id=" + self.clip, headers={"Range": "bytes=-10"})
        self.assertEqual((status, body), (206, self.raw[-10:]))
        status, body, _ = self.call("/api/clip?id=" + self.clip, headers={"Range": f"bytes={len(self.raw) - 3}-"})
        self.assertEqual((status, body), (206, self.raw[-3:]))

    def test_a_range_past_the_end_is_refused(self):
        status, _, headers = self.call("/api/clip?id=" + self.clip, headers={"Range": f"bytes={len(self.raw) + 5}-"})
        self.assertEqual(status, 416)
        self.assertEqual(headers["Content-Range"], f"bytes */{len(self.raw)}")

    def test_only_ids_open_files(self):
        for ident in ("../state.sqlite", "b" * 32, "", "%2e%2e%2fstate.sqlite"):
            status, _, _ = self.call("/api/clip?id=" + ident)
            self.assertEqual(status, 404, ident)
        self.server.account.allowed.return_value = False
        status, _, _ = self.call("/api/clip?id=" + self.clip)
        self.assertEqual(status, 401)


class AdoptTests(unittest.TestCase):
    def test_a_rendered_clip_is_checked_and_kept_in_its_task(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "made.mp4"
            source.write_bytes(mp4(9))
            data = media.adopt(folder, "c" * 32, source)
            self.assertEqual((data["seconds"], data["source"]), (9, "render"))
            self.assertEqual([c["id"] for c in media.listing(folder)], ["c" * 32])
            source.write_bytes(b"not a clip")
            with self.assertRaises(media.NotMp4):
                media.adopt(folder, "d" * 32, source)


if __name__ == "__main__":
    unittest.main()
