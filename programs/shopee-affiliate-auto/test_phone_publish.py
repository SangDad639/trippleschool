"""Shopee Video on the phone, against a fake adb that plays the Shopee app's screens.

No phone, no adb process, no Shopee: ``FakeShopee`` answers argv the way adb does (in the style of
test_phone_discovery.FakeCli) and draws each screen as a uiautomator dump.
"""
import base64
from datetime import timedelta
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
import threading
import time
import unittest

import capabilities
from engine import Engine
from errors import ServiceError
import legs
from phones import adb as adb_mod
from phones import discovery, ime, locks, media, publish, ui
from phones.locks import PhoneLocks
from phones.publish import Publisher, Timings
from providers import Provider
from steps import phone as phone_step
import simulate
from test_phone_discovery import FakeCli, phone

SERIAL = "R5CT10"
TASK = "a" * 32
GBOARD = "com.google.android.inputmethod.latin/.LatinIME"
CAPTION = "ขวดน้ำเก็บความเย็น 24 ชม. พกง่าย #ขวดน้ำ"
PRODUCT = "TYESO ขวดน้ำเก็บอุณหภูมิ สแตนเลส 900ml รุ่น TS-8836"
URL = "https://shopee.co.th/product/123456/987654321"
P16 = "com.shopee.th.dfpluginshopee16:id/"
FOCUS = dict(feed="com.shopee.th/com.shopee.app.ui.home.HomeActivity_", camera="com.shopee.th/com.shopee.app.Camera",
             gallery="com.shopee.th/com.shopee.sz.SSZMediaActivity",
             editor="com.shopee.th/com.shopee.sz.SSZMultipleEditActivity",
             publish="com.shopee.th/com.shopee.sz.PublishVideoActivity", picker="com.shopee.th/com.shopee.RN",
             link="com.shopee.th/com.shopee.RN", after="com.shopee.th/com.shopee.app.ui.home.HomeActivity_",
             home="com.miui.home/.launcher.Launcher", dialog="com.shopee.th/com.shopee.app.ui.home.HomeActivity_")


def node(text="", rid="", desc="", cls="android.widget.TextView", box=(0, 0, 10, 10), pkg="com.shopee.th"):
    def esc(v):
        return v.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    x1, y1, x2, y2 = box
    return (f'<node text="{esc(text)}" resource-id="{rid}" content-desc="{esc(desc)}" class="{cls}" '
            f'package="{pkg}" clickable="true" enabled="true" bounds="[{x1},{y1}][{x2},{y2}]" />')


class FakeShopee:
    """adb for one phone with the Shopee app. Faults are attributes the test sets."""

    def __init__(self, serial=SERIAL, **probe):
        self.serial = serial
        self.p = phone(helper=True, **probe)
        self.plugged = True
        self.calls, self.sent, self.typed, self.errors = [], [], [], []
        self.screen, self.mode = "home", ""
        self.ime = GBOARD
        self.settings = {"stay_on_while_plugged_in": "0", "window_animation_scale": "1.0",
                         "transition_animation_scale": "1.0", "animator_duration_scale": "1.0"}
        self.rows = [dict(name="VID_old.mp4", data="/storage/emulated/0/DCIM/Camera/VID_old.mp4", duration=30000,
                          added=1700000000, modified=1700000000, taken=1700000000000)]
        self.clip_ms, self.tile = 15000, None
        self.caption, self.link_text, self.focused = "", "", ""
        self.imported, self.ticked, self.attached = [], set(), []
        self.import_title = PRODUCT[:40] + "…"
        self.drop_card = False           # เพิ่ม(1) lands on the publish screen with no product
        self.stay_after_send = False
        self.after_dialog = False        # the press brings up a question instead of finishing
        self.first_is_photo = False      # the first tile has no length: a photo
        self.unplug_when = None          # fn(command) -> bool, checked before each answer
        self.fail_on = None              # a command prefix that raises
        self.on_push = None
        self.full = False                # the push itself runs out of room
        self.old = []                    # names in the push folder that `find -mtime` calls old
        self.clock = 1800000000

    # ----- adb ---------------------------------------------------------------------------------
    def __call__(self, argv, **kwargs):
        try:
            return self.answer(argv)
        except (AssertionError, KeyError, ValueError, IndexError) as exc:
            self.errors.append(f"{' '.join(argv[3:])}: {exc!r}")      # a fault of the fake, never of the code
            raise

    def answer(self, argv):
        assert argv[1:3] == ["-P", "15037"], argv
        args = argv[3:]
        serial = ""
        if args[:1] == ["-s"]:
            serial, args = args[1], args[2:]
        self.calls.append(" ".join(args))
        if args == ["start-server"]:
            return self.done()
        if args == ["devices", "-l"]:
            return self.done("List of devices attached\n" + self.listed() + "\n")
        command = " ".join(args[1:]) if args[:1] == ["shell"] else " ".join(args)
        if self.unplug_when and self.unplug_when(command):
            self.plugged = False
        if not self.plugged or serial != self.serial:
            return self.done(err=f"error: device '{serial}' not found", rc=1)
        if self.fail_on and command.startswith(self.fail_on):
            raise RuntimeError("fake adb broke on " + command)
        if args[:2] == ["exec-out", "screencap"]:
            return subprocess.CompletedProcess(argv, 0, simulate.png((30, 30, 30)), b"")
        if args[0] == "push":
            if self.full:
                return self.done(err="adb: error: failed to copy: remote write failed: No space left on device", rc=1)
            return self.push(args[2])
        if args[0] == "install":
            return self.done("Success")
        return self.shell(args[1])

    def listed(self):
        return f"{self.serial}  {self.p['state']} usb:1-1 model:Redmi_Note_12 transport_id:1" if self.plugged else ""

    @staticmethod
    def done(out="", err="", rc=0):
        return subprocess.CompletedProcess([], rc, out.encode(), err.encode())

    def files(self):
        """What is in the push folder, as the phone's own paths."""
        return [r["name"] for r in self.rows]

    def push(self, remote):
        name = remote.rsplit("/", 1)[1]
        self.clock += 100
        self.rows = [r for r in self.rows if r["name"] != name]     # a push over the same path replaces it
        self.rows.append(dict(name=name, data="/storage/emulated/0/DCIM/Camera/" + name, duration=self.clip_ms,
                              added=self.clock, modified=self.clock, taken=None))
        if self.on_push:
            self.on_push()
        return self.done(f"{remote}: 1 file pushed")

    def media_out(self):
        def v(x):
            return "NULL" if x is None else str(x)
        return "\n".join(f"Row: {i} _id={i + 1}, _data={r['data']}, _display_name={r['name']}, duration={v(r['duration'])}, "
                         f"date_added={v(r['added'])}, date_modified={v(r['modified'])}, datetaken={v(r['taken'])}"
                         for i, r in enumerate(self.rows))

    def shell(self, cmd):
        if cmd == discovery.PROBE:
            return self.done(FakeCli.probe(self.p))
        if cmd == "input keyevent KEYCODE_UNKNOWN":
            if self.p["denied"]:
                return self.done(err="SecurityException: requires INJECT_EVENTS permission", rc=1)
            return self.done()
        if cmd == f"pm path {ime.PACKAGE}":
            return self.done("package:/data/app/tbime/base.apk") if self.p["helper"] else self.done(rc=1)
        if cmd == "settings get secure default_input_method":
            return self.done(self.ime + "\n")
        if cmd.startswith("ime enable "):
            return self.done("Input method enabled")
        if cmd.startswith("ime set "):
            self.ime = cmd.split()[-1]
            return self.done(f"Input method {self.ime} selected for user #0")
        if cmd.startswith("ime disable "):
            if self.ime == ime.IME_ID:
                self.ime = GBOARD
            return self.done("Input method disabled")
        if cmd.startswith("settings get global "):
            return self.done(self.settings.get(cmd.split()[-1], "null") + "\n")
        if cmd.startswith("settings put global "):
            _, _, _, key, value = cmd.split()
            self.settings[key] = value
            return self.done()
        if cmd.startswith("settings delete global "):
            self.settings.pop(cmd.split()[-1], None)
            return self.done()
        if cmd == "svc power stayon true":
            self.settings["stay_on_while_plugged_in"] = "15"
            return self.done()
        if cmd.startswith(("rm -f ", "ls ")):
            name = shlex.split(cmd)[-1].rsplit("/", 1)[1]
            if cmd.startswith("rm"):
                self.rows = [r for r in self.rows if r["name"] != name]
                return self.done()
            return self.done(name) if name in self.files() else self.done(err="ls: No such file or directory", rc=1)
        if cmd == media.FIND_OLD:
            return self.done("\n".join(f"{media.PUSH_DIR}/{n}" for n in self.old if n in self.files()))
        if cmd == "df -k /sdcard":
            return self.done(FakeCli.df(self.p["free"]))
        if cmd == "cmd statusbar collapse" or cmd.startswith("touch "):
            return self.done()
        if cmd.startswith("am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE"):
            return self.done("Broadcast completed: result=0")
        if cmd.startswith("am broadcast -a " + ime.ACTION_TEXT):
            return self.ime_text(cmd)
        if cmd.startswith("content query --uri " + media.MEDIA_URI):
            return self.done(self.media_out())
        if cmd == "am force-stop com.shopee.th":
            # A cold start drops the post being made. The link screen's import list keeps its history.
            self.screen, self.mode, self.focused = "home", "", ""
            self.caption, self.link_text, self.attached, self.ticked = "", "", [], set()
            return self.done()
        if cmd.startswith("am start -W -n com.shopee.th/"):
            self.screen = "feed"
            return self.done("Starting: Intent\nStatus: ok\n")
        if cmd.startswith("uiautomator dump"):
            return self.done("UI hierchary dumped to: " + publish.REMOTE_DUMP)
        if cmd == "cat " + publish.REMOTE_DUMP:
            return self.done(self.xml())
        if cmd.startswith("input swipe "):
            x, y = (int(v) for v in cmd.split()[2:4])
            self.tap(x, y)
            return self.done()
        if cmd.startswith("input text "):
            return self.input_text(shlex.split(cmd)[2])
        if cmd.startswith("input keyevent "):
            return self.done()
        if cmd == "dumpsys input_method | grep -m1 mInputShown":
            return self.done("  mInputShown=false")
        if cmd == "dumpsys window | grep -E 'mCurrentFocus'":
            return self.done(f"  mCurrentFocus=Window{{1a2b u0 {FOCUS[self.screen]}}}")
        if cmd.startswith("dumpsys window displays"):
            return self.done("Display: mDisplayId=0\n  init=1080x2400 440dpi cur=1080x2400 app=1080x2270")
        if cmd == "wm density":
            return self.done("Physical density: 440")
        raise AssertionError("unexpected shell command " + cmd)

    def ime_text(self, cmd):
        text = base64.b64decode(cmd.split()[-1]).decode("utf-8")
        if self.ime != ime.IME_ID:
            return self.done("Broadcast completed: result=0")
        if self.focused != "caption":
            return self.done("Broadcast completed: result=2")
        self.caption += text
        self.typed.append(text)
        return self.done("Broadcast completed: result=1")

    def input_text(self, value):
        if self.focused == "link":
            self.link_text += value
        elif self.focused == "caption":
            self.caption += value
        self.typed.append(value)
        return self.done()

    # ----- screens -----------------------------------------------------------------------------
    def nodes(self):
        """[(xml, action)] for the screen in front."""
        s, out = self.screen, []
        if s == "home":
            out.append((node("Shopee", box=(100, 100, 300, 300), pkg="com.miui.home"), None))
        elif s == "dialog":
            out += [(node("บันทึกการเปลี่ยนแปลงไหม", box=(100, 1000, 980, 1100)), None),
                    (node("ยกเลิก", box=(100, 1200, 500, 1300)), None), (node("ยืนยัน", box=(580, 1200, 980, 1300)), None)]
        elif s in ("feed", "after"):
            out += [(node(desc="tab_bar_button_video_and_live", box=(580, 2200, 680, 2290)), "nav"),
                    (node(desc="click top right create icon", cls="android.widget.ImageView",
                          box=(980, 120, 1040, 190)), "create")]
        elif s == "camera":
            out.append((node("คลังภาพ", rid="com.shopee.th:id/ll_gallery_entrance", box=(100, 2100, 250, 2250)), "gallery"))
        elif s == "gallery":
            newest = max(self.rows, key=lambda r: r["modified"])
            seconds = round(newest["duration"] / 1000)
            tile = self.tile or f"00:{seconds:02d}"
            out += [(node("วิดีโอ", box=(400, 200, 500, 260)), None),
                    (node(rid="com.shopee.th:id/ll_check", cls="android.widget.FrameLayout", box=(20, 300, 120, 400)), "tick"),
                    *([] if self.first_is_photo else
                      [(node(tile, rid="com.shopee.th:id/tv_duration", box=(20, 500, 200, 540)), None)]),
                    (node(rid="com.shopee.th:id/ll_check", cls="android.widget.FrameLayout", box=(380, 300, 480, 400)), None),
                    (node("00:30", rid="com.shopee.th:id/tv_duration", box=(380, 500, 560, 540)), None),
                    (node("ถัดไป (1)" if self.mode == "ticked" else "ถัดไป", rid="com.shopee.th:id/tv_pick_top_next",
                          box=(900, 100, 1060, 180)), "gallery_next")]
        elif s == "editor":
            out.append((node("ถัดไป", rid="com.shopee.th:id/tv_compress", box=(900, 100, 1060, 180)), "editor_next"))
        elif s == "publish":
            out.append((node(self.caption or "เพิ่มแคปชั่นในวิดีโอของคุณ", rid=P16 + "et_caption",
                             cls="android.widget.EditText", box=(40, 400, 1040, 600)), "caption"))
            if self.mode == "caption":
                out.append((node("ตกลง", box=(900, 100, 1040, 180)), "ok"))
            out += [(node("แตะเพื่อเพิ่มสินค้า", box=(40, 800, 900, 880)), None),
                    (node(rid=P16 + "iv_right_arrow", cls="android.widget.ImageView", box=(960, 800, 1040, 880)), "picker")]
            for i, title in enumerate(self.attached):
                out.append((node(title, box=(40, 900 + 100 * i, 1040, 980 + 100 * i)), None))
            out += [(node("แบบร่าง", rid=P16 + "tv_drafts_box", box=(40, 2200, 500, 2300)), "draft"),
                    (node("โพสต์", rid=P16 + "btn_post", box=(560, 2200, 1040, 2300)), "post")]
        elif s == "picker":
            out += [(node("เพิ่มสินค้า", box=(400, 100, 700, 180)), None),
                    (node(cls="android.widget.ImageView", box=(970, 121, 1036, 187)), "link"),
                    (node("Affiliate", box=(40, 220, 300, 300)), None),
                    (node("ค้นหาสินค้า", cls="android.widget.EditText", box=(40, 320, 1040, 400)), None)]
        elif s == "link":
            out += [(node("กรอกลิงก์สินค้า", box=(300, 100, 800, 180)), None),
                    (node(self.link_text or "รองรับเฉพาะลิงก์สินค้าใน Shopee", cls="android.widget.EditText",
                          box=(40, 220, 800, 300)), "link_box"),
                    (node("นำเข้า" if self.link_text else "วางลิงก์", box=(820, 220, 1040, 300)), "import"),
                    (node("รายการสินค้า", box=(40, 350, 400, 400)), None)]
            for i, title in enumerate(self.imported):
                top = 420 + 300 * i
                out += [(node(title, box=(200, top, 1040, top + 60)), None),
                        (node("฿199", box=(200, top + 80, 400, top + 130)), None),
                        (node(cls="android.widget.CheckBox", box=(20, top, 90, top + 130)), f"row:{i}")]
            count = len(self.ticked)
            out += [(node("เลือกทั้งหมด", box=(100, 2200, 400, 2280)), "select_all"),
                    (node(f"เพิ่ม({count})" if count else "เพิ่ม", box=(700, 2200, 1040, 2280)), "add")]
        return out

    def xml(self):
        inner = "".join(x for x, _ in self.nodes())
        return ('<?xml version="1.0" encoding="UTF-8"?><hierarchy rotation="0">'
                + node(cls="android.widget.FrameLayout", box=(0, 0, 1080, 2400)) + inner + "</hierarchy>")

    def tap(self, x, y):
        hits = []
        for xml, action in self.nodes():
            box = [int(v) for v in xml.split('bounds="[')[1].rstrip('"/> ').replace("][", ",").rstrip("]").split(",")]
            if action and box[0] <= x < box[2] and box[1] <= y < box[3]:
                hits.append(((box[2] - box[0]) * (box[3] - box[1]), action))
        if hits:
            action = min(hits)[1]
            if action.startswith("row:"):
                self.ticked ^= {int(action[4:])}
            else:
                getattr(self, "on_" + action)()

    def on_nav(self):
        pass

    def on_create(self):
        self.screen = "camera"

    def on_gallery(self):
        self.screen = "gallery"

    def on_tick(self):
        self.mode = "ticked"

    def on_gallery_next(self):
        if self.mode == "ticked":
            self.screen, self.mode = "editor", ""

    def on_editor_next(self):
        self.screen = "publish"

    def on_caption(self):
        self.focused, self.mode = "caption", "caption"

    def on_ok(self):
        self.focused, self.mode = "", ""

    def on_picker(self):
        if self.mode != "caption":
            self.screen = "picker"

    def on_link(self):
        self.screen = "link"

    def on_link_box(self):
        self.focused = "link"

    def on_import(self):
        if self.link_text == URL:
            self.imported.append(self.import_title)

    def on_select_all(self):
        self.ticked = set() if len(self.ticked) == len(self.imported) else set(range(len(self.imported)))

    def on_add(self):
        if self.ticked:
            self.attached = [] if self.drop_card else [self.imported[i] for i in sorted(self.ticked)]
            self.screen, self.focused = "publish", ""

    def on_draft(self):
        self.sent.append("draft")
        if self.after_dialog:
            self.screen = "dialog"
        elif not self.stay_after_send:
            self.screen = "after"

    def on_post(self):
        self.sent.append("post")
        if not self.stay_after_send:
            self.screen = "after"

    def device_calls(self):
        return [c for c in self.calls if c not in ("start-server", "devices -l")]


def task(intent="draft", caption=CAPTION, **extra):
    found = dict(id=TASK, intent=intent, stage="publish", config=dict(dest=dict(ph=dict(on=True, account="p1"))),
                 legs=dict(ph=dict(state="wait", attempts=0)), creative=dict(captions=dict(ph=caption)),
                 product=dict(name=PRODUCT, shopId="123456", itemId="987654321"), video=dict(file="clip.mp4"))
    found.update(extra)
    return found


STATE = dict(accounts=[dict(id="p1", service="ph", name="มือถือร้าน", serial=SERIAL)], tasks=[])


class PublishCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "data"
        (self.root / "tasks" / TASK).mkdir(parents=True)
        (self.root / "tasks" / TASK / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 64)
        self.tb = Path(temp.name) / "TripleBot"
        self.tb.mkdir()
        self.fake = FakeShopee()
        self.locks = PhoneLocks(self.root / "phone-locks", folders=[self.tb], sleep=lambda s: None)
        self.publisher = Publisher(adb_mod.Adb(exe="adb.exe", runner=self.fake), self.root, locks=self.locks,
                                   sleep=lambda s: None, timings=Timings(lane_wait=0))
        self.addCleanup(lambda: self.assertEqual(self.fake.errors, [], "the fake was asked something it does not know"))

    def run_task(self, t=None, leg=None):
        t = t or task()
        return self.publisher.run(t, STATE, leg or t["legs"]["ph"])

    def journal(self):
        path = self.root / "tasks" / TASK / "phone" / "journal.json"
        return json.loads(path.read_text("utf-8")) if path.exists() else {}

    def assert_nothing_sent(self):
        self.assertEqual(self.fake.sent, [])
        self.assertEqual(self.journal(), {})
        self.assertTrue(self.locks.free(SERIAL), "the phone's lane must be let go")


class CaptionReadbackTests(PublishCase):
    def test_android_decimal_emoji_passes_both_caption_checks(self):
        caption = "ข้าวสวยร้อน ๆ กับน้ำพริกกากหมู 🌶️ สูตรโฮมเมด #น้ำพริกกากหมู"
        original = self.fake.xml
        self.fake.xml = lambda: original().replace("🌶", "&#127798;")
        self.assertEqual(self.run_task(task("publish", caption))["state"], "done")
        self.assertEqual(self.fake.caption, caption)
        self.assertEqual(self.fake.sent, ["post"])

    def test_changed_emoji_after_attaching_product_still_stops(self):
        original = self.fake.xml
        self.fake.xml = lambda: original().replace("🌶", "&#127799;" if self.fake.attached else "&#127798;")
        with self.assertRaisesRegex(publish.Refused, "แคปชันบนหน้าโพสต์ไม่ตรง"):
            self.run_task(task("publish", "น้ำพริก 🌶️ #อร่อย"))
        self.assert_nothing_sent()

    def test_truncated_caption_still_stops_before_attaching_product(self):
        original = self.fake.xml
        self.fake.xml = lambda: original().replace("🌶️ #อร่อย", "&#127798;&#65039;")
        with self.assertRaisesRegex(publish.Refused, "แคปชันไม่ลงช่อง"):
            self.run_task(task("publish", "น้ำพริก 🌶️ #อร่อย"))
        self.assertFalse(self.fake.attached)
        self.assert_nothing_sent()

    def test_xml_decodes_each_reference_once_in_text_and_description(self):
        xml = node("ไทย 🌶️ & &#127798; &lt;", desc="👩‍🍳").replace("🌶️", "&#x1F336;&#65039;")
        xml = xml.replace("👩‍🍳", "&#128105;&#x200D;&#127859;")
        item, = ui.parse_nodes(xml)
        self.assertEqual(item.text, "ไทย 🌶️ & &#127798; &lt;")
        self.assertEqual(item.content_desc, "👩‍🍳")

    def test_invalid_references_are_never_dropped_or_replaced_with_an_emoji(self):
        for bad in ("&#0;", "&#xD800;", "&#x110000;", "&#127798", "&#xZZ;", "&#" + "9" * 5000 + ";"):
            item, = ui.parse_nodes(node("raw").replace("raw", bad))
            self.assertEqual(item.text, bad)


class HappyPathTests(PublishCase):
    def test_a_draft_is_saved_with_the_thai_caption_and_the_exact_product(self):
        held = []
        self.fake.on_push = lambda: held.append(self.locks.free(SERIAL))
        result = self.run_task()
        self.assertEqual(result["state"], "draft")
        self.assertEqual(result["receipt"]["kind"], "draft")
        self.assertEqual(result["receipt"]["product"], URL)
        self.assertEqual(self.fake.sent, ["draft"])
        self.assertEqual(self.fake.caption, CAPTION)
        self.assertEqual(self.fake.attached, [self.fake.import_title])
        self.assertEqual(held, [False], "the lane is held while the phone is driven")
        self.assertTrue(self.locks.free(SERIAL))
        self.assertEqual(self.fake.ime, GBOARD, "the person's keyboard is back")
        self.assertEqual(self.fake.settings["window_animation_scale"], "1.0")
        self.assertEqual(self.journal()["draft"]["phase"], "sent")
        folder = self.root / "tasks" / TASK / "phone"
        self.assertEqual(result["evidence"], result["receipt"]["evidence"])
        self.assertEqual([n.rsplit("-", 1)[-1] for n in result["evidence"]], ["send.png", "send.png"])
        for name in result["evidence"]:
            self.assertTrue((self.root / "tasks" / TASK / name).is_file(), name)
        steps = json.loads((folder / "run.json").read_text("utf-8"))["steps"]
        self.assertIn("ตรวจก่อนส่ง", [s["step"] for s in steps])
        self.assertTrue(any(c.startswith("push ") and c.endswith(media.clip_name(TASK)) for c in self.fake.calls))

    def test_publish_posts_and_reports_done(self):
        result = self.run_task(task("publish"))
        self.assertEqual(result["state"], "done")
        self.assertEqual(result["receipt"]["kind"], "post")
        self.assertEqual(self.fake.sent, ["post"])

    def test_the_step_hands_the_engine_a_draft_never_a_done(self):
        result = phone_step.perform(StubProvider(self.root, self.publisher), task(), STATE, "ph")
        self.assertEqual(result["state"], "draft")


class RefusalTests(PublishCase):
    def test_a_locked_phone_waits_and_touches_nothing(self):
        self.fake.p["locked"] = True
        with self.assertRaises(publish.Refused) as caught:
            self.run_task()
        self.assertTrue(caught.exception.wait)
        self.assertFalse(any(c.startswith("push") or "input swipe" in c for c in self.fake.calls))
        self.assert_nothing_sent()

    def test_a_locked_phone_is_a_phone_wait_for_the_engine(self):
        self.fake.p["locked"] = True
        with self.assertRaises(phone_step.PhoneWait) as caught:
            phone_step.perform(StubProvider(self.root, self.publisher), task(), STATE, "ph")
        self.assertTrue(caught.exception.nothing_sent)
        self.assertEqual(caught.exception.kind, "phone", "only this phone's leg waits, until it is ready again")

    def test_unplugged_mid_way_stops_with_nothing_sent(self):
        self.fake.unplug_when = lambda c: c.startswith("input text ")      # while pasting the link
        with self.assertRaises(publish.Refused) as caught:
            self.run_task()
        self.assertTrue(caught.exception.wait)
        self.assert_nothing_sent()
        self.assertEqual(self.fake.ime, GBOARD)

    def test_a_product_that_is_not_pinned_is_never_sent(self):
        self.fake.drop_card = True
        with self.assertRaises(publish.Refused) as caught:
            self.run_task()
        self.assertIn("สินค้า", str(caught.exception))
        self.assertFalse(caught.exception.wait)
        self.assert_nothing_sent()

    def test_a_link_that_imports_another_product_is_never_sent(self):
        self.fake.import_title = "เสื้อยืดคอกลม ผ้าฝ้าย 100% สีดำ ไซซ์ XL"
        with self.assertRaises(publish.Refused) as caught:
            self.run_task()
        self.assertIn("คนละตัว", str(caught.exception))
        self.assertEqual(self.fake.attached, [])
        self.assert_nothing_sent()

    def test_a_first_tile_of_another_length_is_not_picked(self):
        self.fake.tile = "00:42"
        with self.assertRaises(publish.Refused) as caught:
            self.run_task()
        self.assertIn("คนละคลิป", str(caught.exception))
        self.assert_nothing_sent()

    def test_a_newer_video_of_the_person_blocks_the_clip(self):
        self.fake.rows.append(dict(name="VID_new.mp4", data="/storage/emulated/0/DCIM/Camera/VID_new.mp4",
                                   duration=9000, added=1900000000, modified=1900000000, taken=None))
        with self.assertRaises(publish.Refused) as caught:
            self.run_task()
        self.assertIn("ใหม่กว่า", str(caught.exception))
        self.assertFalse(any("rm -f /storage" in c for c in self.fake.calls), "a person's video is never deleted")
        self.assert_nothing_sent()

    def test_a_thai_caption_without_the_typing_helper_stops_before_the_push(self):
        self.fake.p["helper"] = False
        with self.assertRaises(publish.Refused) as caught:
            self.run_task()
        self.assertEqual(caught.exception.kind, "phone")
        self.assertFalse(any(c.startswith("push") for c in self.fake.calls))
        self.assertFalse(any(c.startswith("install") for c in self.fake.calls), "a post never installs")

    def test_a_missing_intent_is_refused_before_the_phone(self):
        for intent in (None, "hold", "preview"):
            with self.assertRaises(ServiceError) as caught:
                phone_step.perform(StubProvider(self.root, self.publisher), task(intent), STATE, "ph")
            self.assertTrue(caught.exception.nothing_sent)
        self.assertEqual(self.fake.calls, [])

    def test_a_build_without_the_capability_refuses(self):
        provider = StubProvider(self.root, self.publisher, caps=capabilities.production())
        with self.assertRaises(ServiceError) as caught:
            phone_step.perform(provider, task(), STATE, "ph")
        self.assertTrue(caught.exception.nothing_sent)
        self.assertEqual(self.fake.calls, [])

    def test_a_task_cancelled_before_the_press_is_not_sent(self):
        with self.assertRaises(publish.Refused) as caught:
            self.publisher.run(task(), STATE, {}, still_wanted=_wanted_until_send(self.fake))
        self.assertIn("ยกเลิก", str(caught.exception))
        self.assert_nothing_sent()


class LockTests(PublishCase):
    def test_triple_bot_holding_the_lane_means_wait_and_no_device_command(self):
        fd = locks.try_lock(self.tb / locks.lane_name(SERIAL))
        self.addCleanup(locks.unlock, fd)
        with self.assertRaises(publish.Refused) as caught:
            self.run_task()
        self.assertTrue(caught.exception.wait)
        self.assertEqual(caught.exception.kind, "technical", "a busy phone is tried again, not held")
        self.assertEqual(self.fake.device_calls(), [])

    def test_the_run_goes_on_once_triple_bot_lets_go(self):
        fd = locks.try_lock(self.tb / locks.lane_name(SERIAL))
        waits = []

        def sleep(seconds):
            waits.append(seconds)
            locks.unlock(fd)

        self.publisher.locks = PhoneLocks(self.root / "phone-locks", folders=[self.tb], sleep=sleep)
        self.publisher.timings = Timings(lane_wait=60)
        self.assertEqual(self.run_task()["state"], "draft")
        self.assertEqual(waits, [locks.POLL_S])

    def test_the_lane_is_let_go_when_the_run_breaks(self):
        self.fake.fail_on = "am start"
        with self.assertRaises(publish.Refused):
            self.run_task()
        fd = locks.try_lock(self.tb / locks.lane_name(SERIAL))
        self.assertIsNotNone(fd)
        locks.unlock(fd)
        self.assert_nothing_sent()

    def test_a_send_recorded_while_waiting_for_the_phone_is_not_made_again(self):
        fd = locks.try_lock(self.tb / locks.lane_name(SERIAL))
        folder = self.root / "tasks" / TASK / "phone"

        def sleep(seconds):         # another run of this task finished while this one waited
            publish._write(folder / "journal.json", dict(draft=dict(phase="sent", receipt=dict(kind="draft", n=1))))
            locks.unlock(fd)

        self.publisher.locks = PhoneLocks(self.root / "phone-locks", folders=[self.tb], sleep=sleep)
        self.publisher.timings = Timings(lane_wait=60)
        self.assertEqual(self.run_task()["receipt"], dict(kind="draft", n=1))
        self.assertEqual(self.fake.device_calls(), [])

    def test_the_lane_is_let_go_on_an_error_nobody_expected(self):
        def boom(*a, **k):
            raise KeyboardInterrupt
        self.publisher._drive = boom
        with self.assertRaises(KeyboardInterrupt):
            self.run_task()
        self.assertTrue(self.locks.free(SERIAL))


class RestartTests(PublishCase):
    def test_a_second_run_after_success_reports_the_same_receipt_and_sends_nothing(self):
        first = self.run_task()
        before = list(self.fake.calls)
        second = self.run_task()
        self.assertEqual(second, {k: v for k, v in first.items() if k != "evidence"},
                         "the same receipt; its evidence is not added to the leg twice")
        self.assertEqual(self.fake.sent, ["draft"])
        self.assertEqual(self.fake.calls, before)

    def test_unplugged_after_the_press_is_unsure_and_never_pressed_again(self):
        self.fake.unplug_when = lambda c: bool(self.fake.sent)
        with self.assertRaises(publish.Unsure):
            self.run_task()
        self.assertEqual(self.journal()["draft"]["phase"], "pressing")
        self.fake.plugged, self.fake.unplug_when = True, None
        self.fake.calls.clear()
        with self.assertRaises(publish.Unsure):
            self.run_task(leg=dict(state="retry", submitted=True))
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.fake.sent, ["draft"])

    def test_a_draft_posted_later_is_one_fresh_post(self):
        self.assertEqual(self.run_task()["state"], "draft")
        posted = self.run_task(task("publish"), leg=dict(state="retry", draftReceipt={"kind": "draft"}))
        self.assertEqual(posted["state"], "done")
        self.assertEqual(self.fake.sent, ["draft", "post"])
        self.assertEqual(self.run_task(task("publish"))["receipt"], posted["receipt"])
        self.assertEqual(self.run_task()["state"], "draft")
        self.assertEqual(self.fake.sent, ["draft", "post"], "neither is ever pressed twice")

    def test_unsure_reaches_the_engine_as_possibly_sent(self):
        self.fake.stay_after_send = True
        with self.assertRaises(ServiceError) as caught:
            phone_step.perform(StubProvider(self.root, self.publisher), task(), STATE, "ph")
        self.assertFalse(caught.exception.nothing_sent)
        self.assertEqual(caught.exception.kind, "phone")
        self.assertEqual(self.fake.sent, ["draft"])

    def test_a_cut_off_run_that_never_pressed_starts_clean(self):
        self.fake.unplug_when = lambda c: c.startswith("am start")
        with self.assertRaises(publish.Refused):
            self.run_task()
        self.fake.plugged, self.fake.unplug_when = True, None
        self.assertEqual(self.run_task(leg=dict(state="retry", submitted=True))["state"], "draft")
        self.assertEqual(self.fake.sent, ["draft"])

    def test_check_only_without_a_press_is_absent(self):
        self.assertEqual(self.run_task(leg=dict(checkOnly=True, submitted=True)), dict(state="absent"))
        self.assertEqual(self.fake.calls, [])


class EngineProvider(Provider):
    def capabilities(self):
        return capabilities.simulation()

    def incident(self, task, kind):
        pass


class EngineTests(PublishCase):
    """The real queue engine, with this phone step behind it and only adb faked."""

    def setUp(self):
        super().setUp()
        self.engine = Engine(self.root, None)
        self.addCleanup(self.engine.close)
        self.engine.provider = provider = EngineProvider(self.engine)
        provider.phone_publisher = self.publisher
        now = self.engine.clock()
        dest = dict(fb=dict(on=False, account=""), yt=dict(on=False, account=""), ph=dict(on=True, account="p1"))
        config = dict(id="", name="", sp="", ai="", dest=dest, schedule=dict(times=[], lead=0, jitter=0),
                      length="auto", designs=[], styles=[], custom="", productRules=None, active=False)
        queued = task()
        queued.update(key="manual:test", kind="manual", row="", name="คลิป", at=now.isoformat(), start=now.isoformat(),
                      slot=None, go=True, test=False, publish=False, config=config, attempts=0, retryAt=0,
                      running=False, design=None, style=None, events=[],
                      legs=legs.new_legs(config, (now + timedelta(hours=2)).timestamp()))
        with self.engine.lock:
            state = self.engine.get("state")
            state["accounts"].append(dict(id="p1", service="ph", name="มือถือร้าน", serial=SERIAL, pages=[]))
            state["tasks"].append(queued)
            self.engine.commit(state)

    def drain(self):
        for _ in range(4):
            self.engine.tick()
            deadline = time.time() + 5
            while (self.engine.busy or self.engine.jobs) and time.time() < deadline:
                time.sleep(.01)

    def queued(self):
        return self.engine.snapshot()["tasks"][0]

    def test_a_draft_ends_as_drafted_with_its_evidence_and_no_public_receipt(self):
        self.drain()
        done = self.queued()
        leg = done["legs"]["ph"]
        self.assertEqual((done["stage"], leg["state"]), ("drafted", "draft"))
        self.assertNotIn("receipt", leg)
        self.assertEqual(leg["draftReceipt"]["kind"], "draft")
        self.assertEqual(len(leg["evidence"]), 2)
        self.assertEqual(self.fake.sent, ["draft"])

    def test_a_locked_phone_holds_only_the_phone_leg_and_nothing_is_marked_sent(self):
        self.fake.p["locked"] = True
        self.drain()
        leg = self.queued()["legs"]["ph"]
        self.assertEqual(leg["state"], "hold")
        self.assertFalse(leg.get("submitted"))
        self.assertEqual(self.fake.sent, [])


class ReviewTests(PublishCase):
    def test_a_first_tile_without_a_length_is_not_judged_by_its_neighbour(self):
        self.fake.first_is_photo = True
        with self.assertRaises(publish.Refused) as caught:
            self.run_task()
        self.assertIn("คนละคลิป", str(caught.exception))
        self.assert_nothing_sent()

    def test_an_unreadable_journal_never_means_nothing_was_pressed(self):
        folder = self.root / "tasks" / TASK / "phone"
        folder.mkdir(parents=True)
        (folder / "journal.json").write_text("{trunc", encoding="utf-8")
        with self.assertRaises(publish.Unsure):
            self.run_task()
        self.assertEqual(self.fake.calls, [])

    def test_a_question_after_the_press_is_not_taken_for_success(self):
        self.fake.after_dialog = True
        with self.assertRaises(publish.Unsure) as caught:
            self.run_task()
        self.assertIn("หน้าโพสต์ยังไม่ปิด", str(caught.exception))
        self.assertEqual(self.fake.sent, ["draft"])

    def test_a_serial_that_is_not_adb_shaped_is_refused(self):
        state = dict(accounts=[dict(id="p1", service="ph", serial="bad;rm -rf")])
        with self.assertRaises(publish.Refused):
            self.publisher.run(task(), state, {})
        broken = task(config=dict(dest=dict(ph=None)))
        with self.assertRaises(publish.Refused):
            self.publisher.run(broken, STATE, {})
        self.assertEqual(self.fake.calls, [])


def _wanted_until_send(fake):
    """Wanted while the run goes, cancelled at the last check before the press."""
    def wanted():
        return fake.screen != "publish" or not fake.attached
    return wanted


class StubEngine:
    def __init__(self, root, state):
        self.root, self.state = root, state
        self.lock, self.closed, self.allowed = threading.RLock(), threading.Event(), None

    def get(self, key):
        return self.state


class StubProvider:
    def __init__(self, root, publisher, caps=None):
        self.engine = StubEngine(root, dict(STATE, tasks=[task()]))
        self.phone_publisher, self.caps = publisher, caps or capabilities.simulation()

    def capabilities(self):
        return self.caps


if __name__ == "__main__":
    unittest.main()
