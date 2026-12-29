"""Shopee Video from a clip that already exists: push it, fill the post, pin the exact product, and
save it as a draft or post it — what the task's ``intent`` says, nothing else.

Ported from Triple Bot ``triple_bot_app/phone_runner.py`` (the Shopee Video path only: launch,
gallery, tile check, editor, caption, the paste-a-link product route, the read-back), the selector
table and step order of ``phone_shopee.py``, and ``canonical_product_url``. Triple Bot's search-by-
name route, accessibility writer and learned points are not ported: a product is pinned
by its two ids or not at all, so what goes on the clip is the product the task names.

THE ORDER, and why each check comes where it does:

1. the task: intent, phone, clip file, caption, product link — before the phone is touched;
2. the journal (``tasks/<id>/phone/journal.json``, one entry per kind — "draft", "post"): a send
   that was pressed before is never pressed again — "sent" returns its receipt, "pressing" (the
   program stopped before it saw the result) asks a person to look in the Shopee app, and what they
   say goes through ``forget_press`` or ``confirm_press`` (``journal.py``). A draft
   saved earlier does not stop a later "publish": that is a fresh post of the same clip (Triple
   Bot's โพสต์ใหม่ does the same); the draft stays in the app's drafts box;
3. the phone's lane (``locks.py``) for the whole run, waiting while Triple Bot has it;
4. the phone: on the cable, unlocked, takes taps, has Shopee, can type Thai when the caption is Thai;
5. room: clips of ours whose time is over go (``care.py``), and the phone has space for this one; push
   the clip, and MediaStore says it is the newest video (``media.clip_gate``);
6. Shopee cold-started (its picker caches the media list for the life of the app), Live & Video,
   create, the gallery, and the first tile — whose own length must match the clip's;
7. the publish screen, the caption typed and read back off the box;
8. the product by its link, the imported row read back, then the card on the publish screen;
9. for AI clips, the AI declaration switched on and verified again in the final screenshot;
10. the card and caption read back once more, a last "still wanted?", the journal written
   "pressing", ONE press of แบบร่าง or โพสต์, and the publish screen seen to go away.

Anything that cannot be verified stops the run with the reason (``Refused``: nothing was sent).
Once the send button was pressed, a failure is ``Unsure``: maybe sent, never pressed again.
"""
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path
import re
import time

from errors import ServiceError
import video_artifact

from . import ai_label, care, discovery, ime, media, ui, screen_reader
from .adb import SERIAL, AdbError, AdbMissing
from .input import Device, InputRefused, PhoneGone
from .journal import (confirm_press, driving, forget_press, kept_shots, kind_of,  # noqa: F401  (actions.py calls them)
                      now_text as _now, read as _read, write as _write)
from .locks import PhoneBusy, PhoneLocks
from .ui import (CALIBRATED_ON, EDITOR, GALLERY, PUBLISH, SELECTORS, SHOPEE, asks_something, box_text, control as find,
                 flow_screen, holds, import_button, link_add_count, link_box, link_icon, link_rows, link_titles,
                 on_publish_screen, pick_link_row, picker_open, product_card, tile_is_the_clip, tile_length,
                 window_screen)

SIGNED_OUT = "แอป Shopee บนมือถือยังไม่ได้ล็อกอิน · เปิดแอป Shopee บนมือถือ ล็อกอินบัญชีที่จะโพสต์ แล้วสั่งใหม่"
HOME_ACTIVITY = "com.shopee.app.ui.home.HomeActivity_"
MAX_CAPTION = 150
REMOTE_DUMP = "/sdcard/sa_ui.xml"
OUT_OF_REACH = ("unplugged", "unauthorized", "offline", "same_serial")     # no picture: it may show another phone
INTENTS = ("draft", "publish")
_ID = re.compile(r"[a-f0-9]{32}")


@dataclass(frozen=True)
class Timings:
    settle: float = 5.0
    dump_tries: int = 6
    dump_pause: float = 2.5
    find_reads: int = 12
    gate_looks: int = 20
    gate_pause: float = 3.0
    flow_reads: int = 24
    repress_after: int = 8
    link_polls: int = 6
    confirm_reads: int = 12
    lane_wait: float = 300.0


class Refused(Exception):
    """Stopped before anything was sent. ``wait``: it clears by itself — the phone unplugged or locked
    (``kind`` "phone": the engine holds only this phone's leg until a scan sees it ready again) or
    the phone busy with Triple Bot (``kind`` "technical": try again shortly). ``state``: what the phone
    was seen in, in the scan's words. ``withdrawn``: nobody wants it sent any more."""

    def __init__(self, reason, *, kind="technical", wait=False, state="", withdrawn=False):
        super().__init__(reason)
        self.kind, self.wait, self.state, self.withdrawn = kind, wait, state, withdrawn


class Unsure(Exception):
    """The send button was pressed (or may have been); the result is not known. Never press again."""


# ----- the task --------------------------------------------------------------------------------

@dataclass
class Job:
    task_id: str
    intent: str
    serial: str
    clip: Path
    caption: str
    product_name: str
    product_url: str
    folder: Path
    clip_name: str = ""
    clip_seconds: float = 0.0
    ai_label: bool = False


def _caption_of(task):
    creative = task.get("creative") if isinstance(task.get("creative"), dict) else {}
    captions = task.get("captions") if isinstance(task.get("captions"), dict) else {}
    nested = creative.get("captions") if isinstance(creative.get("captions"), dict) else {}
    for value in (captions.get("ph"), nested.get("ph"), task.get("caption"), creative.get("caption")):
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _clip_of(task, root):
    """The same checked file every destination sends (video_artifact.py)."""
    try:
        return video_artifact.resolve(root, task)
    except ServiceError as exc:
        raise Refused(str(exc)) from exc


def product_url(product):
    """The canonical page Shopee's link importer takes, from the product's own ids. "" otherwise."""
    shop, item = str(product.get("shopId") or ""), str(product.get("itemId") or "")
    if shop.isdigit() and item.isdigit() and len(shop) >= 3 and len(item) >= 3:
        return f"https://shopee.co.th/product/{shop}/{item}"
    return ""


def job_from(task, state, root):
    """Everything one run needs, checked. Raises Refused before any phone is touched."""
    from features.queue import requires_ai_label

    task_id = str(task.get("id") or "")
    if not _ID.fullmatch(task_id):
        raise Refused("รหัสงานไม่ถูกต้อง")
    intent = task.get("intent")
    if intent not in INTENTS:
        raise Refused("งานนี้ยังไม่ได้เลือกว่าจะบันทึกแบบร่างหรือโพสต์ จึงไม่ส่งอะไรไปที่มือถือ")
    config = task.get("config") if isinstance(task.get("config"), dict) else {}
    dest = config.get("dest") if isinstance(config.get("dest"), dict) else {}
    ph = dest.get("ph") if isinstance(dest.get("ph"), dict) else {}
    account = next((a for a in state.get("accounts", []) if ph.get("account") and a.get("id") == ph.get("account")
                    and a.get("service") == "ph"), None)
    serial = str((account or {}).get("serial") or "")
    if not SERIAL.match(serial) or serial.startswith("usb:"):
        raise Refused("ยังไม่ได้เลือกมือถือที่ตรวจพบจริงให้งานนี้ เลือกเครื่องที่หน้า “เชื่อมต่อมือถือ” ก่อน", kind="phone")
    folder = Path(root) / "tasks" / task_id
    clip = _clip_of(task, root)
    caption = _caption_of(task)
    if not caption:
        raise Refused("งานนี้ยังไม่มีแคปชัน Shopee Video")
    if len(caption) > MAX_CAPTION or any(c in caption for c in "\r\n"):
        raise Refused(f"แคปชัน Shopee Video ต้องเป็นบรรทัดเดียว ไม่เกิน {MAX_CAPTION} ตัวอักษร")
    product = task.get("product") if isinstance(task.get("product"), dict) else {}
    url, name = product_url(product), str(product.get("name") or "").strip()
    if not url or not name:
        raise Refused("งานนี้ไม่มีสินค้าที่ระบุตัวได้ (ต้องมีชื่อและรหัสร้าน/สินค้า) จึงไม่ส่งคลิปที่ไม่มีสินค้า")
    return Job(task_id, intent, serial, clip, caption, name, url, folder / "phone",
               clip_name=media.clip_name(task_id), ai_label=requires_ai_label(root, state, task))


# ----- one run ----------------------------------------------------------------------------------

@dataclass
class Run:
    device: Device
    job: Job
    timings: Timings
    sleep: object
    still_wanted: object
    steps: list = field(default_factory=list)
    evidence: list = field(default_factory=list)
    pressed: bool = False
    kept: frozenset = frozenset()       # pictures of a press a person set aside: their names stay theirs
    seen: list = field(default_factory=list)        # the last screen that could be read
    reader: object = field(default=None, init=False)

    # -- record --
    def record(self, name, detail="", ok=True):
        self.steps.append(dict(step=name, ok=ok, detail=detail[:300], at=_now()))
        _write(self.job.folder / "run.json", dict(intent=self.job.intent, steps=self.steps,
                                                    evidence=self.evidence, updatedAt=_now()))

    def shot(self, label, data=None):
        """A screenshot in tasks/<id>/ (``phone-NN-label.png``, the engine's evidence names). Best
        effort, except that a phone gone is said."""
        try:
            if data is None:
                data = self.device.screencap()
        except PhoneGone:
            raise
        except Exception:
            return ""
        names = (f"phone-{n:02d}-{label}.png" for n in count(len(self.evidence) + 1))
        name = next(n for n in names if n not in self.kept and not (self.job.folder.parent / n).exists())
        (self.job.folder.parent / name).write_bytes(data)
        self.evidence.append(name)
        return name

    def stop(self, reason, **kw):
        if not kw and ui.sign_in_page(self.seen):
            reason, kw = SIGNED_OUT, dict(kind="phone", state="signedOut")
        self.record("หยุด", reason, ok=False)
        raise Refused(reason, **kw)

    # -- the screen --
    def dump(self, tries=None):
        last = ""
        if self.reader is None:
            self.reader = screen_reader.Reader(self.device)
        for attempt in range(tries or self.timings.dump_tries):
            self.check_wanted()
            self.device.shell(f"rm -f {REMOTE_DUMP}")
            flag = "" if attempt % 2 == 0 else "--compressed "
            _, out, err = self.device.shell(f"uiautomator dump {flag}{REMOTE_DUMP}", timeout=45.0)
            last = "\n".join(s for s in (out, err) if s).strip()
            if ui.dump_written(out):
                _, xml, _ = self.device.shell(f"cat {REMOTE_DUMP}", timeout=45.0)
                nodes = ui.parse_nodes(xml)
                if nodes:
                    self.seen = nodes
                    return nodes
            # Same fallback as Triple Bot: video playback may prevent uiautomator from
            # ever reaching idle. Ask the window list immediately, in each mode once.
            if attempt < 2:
                nodes = self.reader.read(REMOTE_DUMP, compressed=bool(flag))
                if nodes:
                    self.seen = nodes
                    return nodes
            self.sleep(self.timings.dump_pause)
        raise Refused("อ่านหน้าจอมือถือไม่ได้ · " + (last.splitlines() or ["uiautomator ไม่ตอบ"])[0][:120])

    def check_wanted(self):
        if not self.pressed and not self.still_wanted():
            raise Refused("งานนี้ถูกพักหรือยกเลิกก่อนส่ง จึงไม่ส่ง", withdrawn=True)

    def wait_for(self, key, reads=None, prefer="smallest", tries=None, timeout=None):
        """The control and its tree, or None when it never came."""
        deadline = time.monotonic() + timeout if timeout is not None else None
        for _ in range(reads or self.timings.find_reads):
            self.check_wanted()
            if deadline is not None and time.monotonic() >= deadline:
                break
            try:
                nodes = self.dump(tries)
            except Refused as exc:
                if exc.withdrawn:
                    raise
                nodes = []
            hit = find(nodes, key, prefer)
            if hit is not None:
                return hit, nodes
            self.sleep(self.timings.settle)
        return None, []

    def need(self, key, **kw):
        hit, nodes = self.wait_for(key, **kw)
        if hit is None:
            self.stop(f"ไม่พบ “{SELECTORS[key].what}” บนหน้าจอ · แอป Shopee อาจเปลี่ยนหน้าตา หรือมีหน้าอื่นทับอยู่")
        return hit, nodes

    def press(self, node):
        self.device.tap(node)
        self.sleep(self.timings.settle)

    def press_or_point(self, key):
        """Off the tree when it can be read; the calibrated point when it cannot (the live feed never
        idles). The next screen is what proves the press."""
        hit, _ = self.wait_for(key, reads=2, tries=3)
        if hit is not None:
            self.press(hit)
            return f"กด “{SELECTORS[key].what}”"
        self.device.tap_calibrated(SELECTORS[key].point, CALIBRATED_ON)
        self.sleep(self.timings.settle)
        return f"กด “{SELECTORS[key].what}” (อ่านหน้าจอไม่ได้ จึงใช้พิกัดที่วัดไว้)"

    def hide_keyboard(self):
        if self.device.keyboard_up():
            self.device.key("back")
            self.sleep(1.5)

    def where(self):
        try:
            nodes = self.dump(3)
        except Refused as exc:
            if exc.withdrawn:
                raise
            nodes = []
        return flow_screen(nodes) or window_screen(self.device.focus()), nodes

    # -- the steps --
    def find_phone(self):
        try:
            found = [state for serial, state, _ in self.device.adb.devices() if serial == self.job.serial]
        except AdbMissing as exc:
            self.stop(f"{exc} · {exc.fix}", kind="phone", wait=True)
        except AdbError as exc:
            self.stop(f"{exc} · จะลองใหม่เอง", wait=True)
        if not found:
            self.stop("ไม่พบมือถือของงานนี้บนสาย USB · เสียบสายแล้วจะทำต่อเอง", kind="phone", wait=True,
                      state="unplugged")
        if len(found) > 1:
            self.stop(" · ".join(discovery.TEXT["same_serial"]), kind="phone", wait=True, state="same_serial")
        if found[0] != "device":
            self.stop("มือถือยังไม่อนุญาต USB debugging หรือไม่ตอบ · ปลดล็อกแล้วกดอนุญาตบนมือถือ", kind="phone",
                      wait=True, state="unauthorized" if found[0] == "unauthorized" else "offline")

    def check_phone(self):
        self.find_phone()
        _, out, _ = self.device.shell(discovery.PROBE, timeout=discovery.PROBE_TIMEOUT)
        facts, checks, away = discovery.read_probe(out)
        if away:
            self.stop(discovery.TEXT[away][0] + " · ปลดล็อกหน้าจอมือถือแล้วจะทำต่อเอง (โปรแกรมไม่ปลดล็อกให้)", kind="phone",
                      wait=True, state=away)
        app = next(c for c in checks if c["key"] == "shopeeApp")
        if app["status"] != "pass":
            self.stop("ไม่พบแอป Shopee บนมือถือเครื่องนี้ · ติดตั้งและล็อกอินแอป Shopee ก่อน", kind="phone")
        typed = discovery.input_check(*self.device.shell("input keyevent KEYCODE_UNKNOWN"))
        if typed["status"] == "fail":
            self.stop(discovery.TEXT["no_input"][1], kind="phone")
        if not self.job.caption.isascii() and not ime.installed(self.device):
            self.stop(ime.NOT_INSTALLED, kind="phone")
        screen = next(c for c in checks if c["key"] == "screen")
        self.record("ตรวจมือถือ", f"{facts.get('model') or 'มือถือ'} · {screen['text']} · รับคำสั่งแตะได้ · {app['text']}")

    def make_room(self, book):
        """Our own clips whose time is over go first; then this clip must fit, before a byte is sent."""
        gone = care.tidy(self.device, book, keep=self.job.clip_name)
        if gone:
            self.record("ลบคลิปเก่าของโปรแกรม", f"{len(gone)} คลิป")
        problem = media.space_problem(media.free_bytes(self.device), self.job.clip.stat().st_size)
        if problem:
            self.stop(problem, kind="phone")

    def push_and_gate(self, book):
        book.note(self.job.clip_name, "pushed")
        try:
            media.push(self.device, self.job.clip, self.job.clip_name)
        except media.PhoneFull as exc:
            self.stop(str(exc), kind="phone")
        self.record("ส่งคลิปเข้ามือถือ", f"{media.PUSH_DIR}/{self.job.clip_name}")
        verdict = None
        for look in range(1, self.timings.gate_looks + 1):
            rows = media.read_rows(self.device)
            verdict = media.clip_gate(rows, self.job.clip_name)
            if verdict["ok"]:
                break
            if verdict["blockers"]:
                gone = media.delete_own(self.device, verdict["blockers"], {self.job.clip_name})
                if not gone:
                    break
                self.record("ลบคลิปเก่าของโปรแกรม", f"{len(gone)} คลิป")
                continue
            if not verdict["wait"]:
                break
            if look % 3 == 0:
                media.rescan(self.device, self.job.clip_name)
            self.sleep(self.timings.gate_pause)
        if not verdict or not verdict["ok"]:
            self.stop(verdict["reason"] if verdict else "ตรวจคลิปในมือถือไม่ได้")
        self.job.clip_seconds = verdict["row"]["duration"] / 1000.0
        self.record("ตรวจว่าคลิปอยู่ลำดับแรก", f"ยาว {self.job.clip_seconds:.0f} วินาที ใหม่ที่สุดในเครื่อง")

    def launch(self):
        self.device.shell(f"am force-stop {SHOPEE}", timeout=30.0)
        self.sleep(1.5)
        rc, out, err = self.device.shell(f"am start -W -n {SHOPEE}/{HOME_ACTIVITY}", timeout=90.0)
        if rc != 0 or "Error" in (out or ""):
            self.stop("เปิดแอป Shopee ไม่ได้ · " + ((err or out or "am start").strip().splitlines() or [""])[0][:120])
        self.sleep(self.timings.settle * 2)
        self.record("เปิดแอป Shopee", "ปิดสนิทแล้วเปิดใหม่ เพื่อให้เห็นคลิปที่เพิ่งส่ง")
        self.dismiss_promos()

    def dismiss_promos(self):
        # Recognised promotions only. Never BACK on an unrecognised camera/editor.
        for _ in range(3):
            try:
                nodes = self.dump(1)
            except Refused as exc:
                if exc.withdrawn:
                    raise
                return
            if any(n.package == "com.android.systemui" for n in nodes):
                self.device.shell("cmd statusbar collapse")
                continue
            if not ui.promo_on_feed(nodes):
                return
            self.device.key("back")
            self.sleep(self.timings.settle)
            self.record("ปิด popup", "ปิดหน้าต่างโปรโมชัน Shopee")

    def open_gallery(self):
        self.record("ไปที่แท็บวิดีโอ", self.press_or_point("nav_video"))
        self.dismiss_promos()
        self.record("กดปุ่มสร้าง", self.press_or_point("create_entry"))
        for press in range(2):
            hit, _ = self.wait_for("gallery", reads=6, tries=1, timeout=30)
            if hit is not None:
                self.press(hit)
                self.record("เปิดคลังภาพ", "")
                break
            focus = self.device.focus()
            if press or "HomeActivity" not in focus:
                self.stop(f"ไม่พบ “{SELECTORS['gallery'].what}” หลังกดปุ่มสร้าง · หน้าจอ {focus[:120]}")
            again, _ = self.wait_for("create_entry", reads=2, tries=1, timeout=10)
            if again is None:
                self.stop(f"ไม่พบ “{SELECTORS['gallery'].what}” หลังกดปุ่มสร้าง · อ่านปุ่มสร้างซ้ำไม่ได้")
            self.press(again)
        tab, _ = self.wait_for("gallery_tab_video", reads=1, tries=3)
        if tab is not None:
            self.press(tab)

    def pick_clip(self):
        node, nodes = self.need("gallery_item", prefer="first")
        tile = tile_length(nodes, node)
        if not tile_is_the_clip(tile, self.job.clip_seconds):
            self.stop(f"คลิปช่องแรกในคลังภาพยาว {tile or 'ไม่ทราบ'} แต่คลิปของงานนี้ยาว "
                      f"{int(round(self.job.clip_seconds))} วินาที · ไม่ส่ง เพราะอาจเป็นคนละคลิป")
        self.press(node)
        self.record("เลือกคลิปของงานนี้", f"ช่องแรกยาว {tile} ตรงกับคลิป")

    def reach_publish(self):
        presses, unchanged, last = {}, 0, ""
        for _ in range(self.timings.flow_reads):
            screen, nodes = self.where()
            if screen == PUBLISH:
                self.record("ไปหน้าโพสต์", "")
                return
            unchanged = unchanged + 1 if screen == last else 0
            last = screen
            button = None
            if screen == GALLERY:
                button = ui.find(nodes, ids=SELECTORS["gallery_next"].ids)
            elif screen == EDITOR:
                button = find(nodes, "editor_next")
            done = presses.get(screen, 0)
            if button is not None and (done == 0 or (done == 1 and unchanged >= self.timings.repress_after)):
                self.device.tap(button)
                presses[screen] = done + 1
                unchanged = 0
            self.sleep(self.timings.settle)
        self.stop("กดถัดไปแล้วหน้าโพสต์ไม่ขึ้น · ค้างอยู่ที่" + (last or "หน้าที่ไม่รู้จัก"))

    def leave_caption_editor(self):
        for _ in range(3):
            nodes = self.dump()
            done = ui.find(nodes, texts=("ตกลง", "Done"))
            if done is None:
                return
            self.device.tap(done)
            self.sleep(1.5)
        self.stop("ออกจากโหมดแก้แคปชันไม่ได้ จึงไม่ส่ง")

    def type_caption(self, book):
        sel = SELECTORS["caption_input"]
        self.hide_keyboard()
        nodes = self.dump()
        box = ui.find_editable(nodes, ids=sel.ids, hints=sel.texts)
        if box is None:
            self.stop(f"ไม่พบ “{sel.what}”")
        self.device.tap(box)
        self.sleep(1.0)
        how = "พิมพ์"
        try:
            if self.job.caption.isascii():
                self.device.text(self.job.caption)
            else:
                with ime.ImeSession(self.device, remember=lambda previous: book.save(keyboard=previous)):
                    ime.type_text(self.device, self.job.caption, self.sleep)
                how = "พิมพ์ภาษาไทยผ่านตัวช่วยพิมพ์ไทย"
        except (ime.ImeError, InputRefused) as exc:
            self.stop("พิมพ์แคปชันไม่ได้ · " + str(exc), kind="phone" if isinstance(exc, ime.ImeRefused) else "technical")
        self.sleep(1.5)
        self.hide_keyboard()
        self.leave_caption_editor()
        nodes = self.dump()
        box = ui.find_editable(nodes, ids=sel.ids, hints=sel.texts)
        if not holds(box_text(box, sel.texts), self.job.caption):
            self.stop("แคปชันไม่ลงช่องตามที่พิมพ์ จึงไม่ส่ง")
        self.record("พิมพ์แคปชัน", how + " · อ่านกลับจากช่องแล้วตรงกัน")

    def open_picker(self):
        self.leave_caption_editor()
        sel, presses = SELECTORS["add_product"], 0
        for _ in range(4):
            nodes = self.dump()
            if picker_open(nodes):
                self.record("เปิดหน้าเพิ่มสินค้า", "")
                return
            if presses and not on_publish_screen(nodes):
                self.hide_keyboard()
                self.sleep(self.timings.settle)
                continue
            if presses >= 2:
                break
            arrow, row = ui.find(nodes, ids=sel.ids), ui.find(nodes, texts=sel.texts)
            if arrow is not None:
                self.device.tap(arrow)
            elif row is not None:
                self.device.tap_px(round(0.95 * (ui.screen_width(nodes) - 1)), row.center[1])
            else:
                break
            presses += 1
            self.sleep(self.timings.settle)
        self.stop(f"กด “{sel.what}” แล้วหน้าเพิ่มสินค้าไม่เปิด")

    def open_link_screen(self):
        for _ in range(2):
            self.hide_keyboard()
            try:
                icon = link_icon(self.dump(3))
            except Refused as exc:
                if exc.withdrawn:
                    raise
                icon = None
            if icon is not None:
                self.device.tap(icon)
            else:
                self.device.tap_calibrated(SELECTORS["product_link_entry"].point, CALIBRATED_ON)
            self.sleep(self.timings.settle)
            hit, nodes = self.wait_for("product_link_screen", reads=4)
            if hit is not None:
                return nodes
        self.stop("กดปุ่มลิงก์แล้วหน้ากรอกลิงก์สินค้าไม่เปิด")

    def fill_link(self, nodes):
        url, hints = self.job.product_url, SELECTORS["product_link_input"].texts
        box = link_box(nodes)
        if box is None:
            self.stop("ไม่พบช่องวางลิงก์สินค้า")
        self.device.tap(box)
        self.sleep(1.0)
        self.device.text(url)
        self.sleep(1.5)
        self.hide_keyboard()
        _, tree = self.wait_for("product_link_import", reads=3)
        button = import_button(tree)
        if button is None:
            self.stop("วางลิงก์แล้วปุ่มนำเข้าไม่ขึ้น · ลิงก์อาจไม่ลงช่อง")
        if box_text(link_box(tree), hints) != url:
            self.stop("ลิงก์ในช่องไม่ตรงกับลิงก์สินค้าของงาน จึงไม่กดนำเข้า")
        return button, tree

    def press_import(self, button, tree, before):
        nodes, titles = tree, list(before)
        for go in range(2):
            if go:
                self.sleep(self.timings.settle)
                nodes = self.dump()
                titles = link_titles(nodes)
                if titles and titles != before:
                    break
                button = import_button(nodes)
                if button is None:
                    break
            self.device.tap(button)
            self.sleep(1.0)
            for _ in range(self.timings.link_polls):
                nodes = self.dump()
                titles = link_titles(nodes)
                if titles and titles != before:
                    return nodes, titles
                self.sleep(2.5)
        return nodes, titles

    def tick_only(self, target, many):
        nodes = []
        for _ in range(3):
            nodes = self.dump()
            count = link_add_count(nodes)
            if count is None:
                self.stop("ไม่พบปุ่มเพิ่มใต้รายการสินค้าที่นำเข้า")
            if count == 0:
                break
            foot = find(nodes, "product_link_select_all")
            if foot is None:
                self.stop("ไม่พบ “เลือกทั้งหมด” ใต้รายการสินค้าที่นำเข้า")
            self.device.tap(foot)
            self.sleep(1.5)
        else:
            self.stop("เอาเครื่องหมายออกจากสินค้าที่นำเข้าไว้ก่อนหน้าไม่ได้")
        if not many:
            foot = find(nodes, "product_link_select_all")
            if foot is None:
                self.stop("ไม่พบ “เลือกทั้งหมด” ใต้รายการสินค้าที่นำเข้า")
            self.device.tap(foot)
        else:
            row = next(((n, b) for n, b in link_rows(nodes) if (n.label or "").strip() == target), None)
            if row is None:
                self.stop("สินค้าที่นำเข้าหายจากรายการระหว่างเลือก")
            node, bottom = row
            foot = find(nodes, "product_link_select_all")
            x = foot.bounds[0] // 2 if foot is not None else int(ui.screen_width(nodes) * 0.055)
            self.device.tap_px(x, (node.bounds[1] + bottom) // 2)
        self.sleep(2.0)

    def attach_product(self):
        nodes = self.open_link_screen()
        button, tree = self.fill_link(nodes)
        before = link_titles(tree)
        nodes, titles = self.press_import(button, tree, before)
        arrived = bool(titles) and titles != before
        pick = 0 if arrived and len(titles) == 1 else pick_link_row(self.job.product_name, before, titles)
        if pick is None:
            self.stop("กดนำเข้าลิงก์แล้วบอกไม่ได้ว่าสินค้าตัวไหนคือสินค้าของงานนี้ จึงไม่ปัก")
        shown = titles[pick]
        if ui.match_strength(self.job.product_name, shown) == ui.MATCH_NONE:
            self.stop(f"ลิงก์นำเข้าได้สินค้าคนละตัว (ได้ “{shown[:40]}”) จึงไม่ส่ง")
        self.tick_only(shown, many=len(titles) > 1)
        add, _ = self.wait_for("product_link_add", reads=3)
        if add is None:
            self.stop("เลือกสินค้าที่นำเข้าแล้วปุ่มเพิ่ม(1) ไม่ขึ้น")
        self.press(add)
        self.record("ปักสินค้าด้วยลิงก์", f"นำเข้าได้ “{shown[:60]}”")

    def check_content(self, nodes):
        card = product_card(nodes, self.job.product_name, self.job.caption)
        if not card:
            self.stop("หน้าโพสต์ไม่แสดงสินค้าของงานนี้ จึงไม่ส่งคลิปที่ไม่มีสินค้า")
        sel = SELECTORS["caption_input"]
        box = ui.find_editable(nodes, ids=sel.ids, hints=sel.texts)
        if not holds(box_text(box, sel.texts), self.job.caption):
            self.stop("แคปชันบนหน้าโพสต์ไม่ตรงกับที่พิมพ์ จึงไม่ส่ง")
        return card

    def verify_ready(self):
        """The publish screen, the caption, and the product's card."""
        for _ in range(4):
            try:
                nodes = self.dump(3)
            except Refused as exc:
                if exc.withdrawn:
                    raise
                nodes = []
            if on_publish_screen(nodes):
                card = self.check_content(nodes)
                self.record("ตรวจก่อนส่ง", f"สินค้าปักอยู่: “{card[:60]}” · แคปชันตรง")
                return card, nodes
            self.sleep(2.5)
        self.stop("หลังปักสินค้าไม่เห็นหน้าโพสต์ จึงไม่ส่ง")

    def read_ai_label(self, nodes):
        self.check_wanted()
        switch = ai_label.switch_on_page(nodes)
        if switch is None:
            # A compressed dump can omit a custom View with no text. Read the
            # entire window once, including the send bar, before trusting a tap.
            nodes = self.reader.read(REMOTE_DUMP, compressed=False)
            switch = ai_label.switch_on_page(nodes)
        if switch is None:
            self.stop("ไม่พบสวิตช์ป้ายกำกับ AI ที่กดได้อย่างปลอดภัยบนหน้าโพสต์ จึงไม่ส่ง")
        self.check_content(nodes)
        focus = self.device.focus()
        if SHOPEE + "/" not in focus or window_screen(focus) != PUBLISH:
            self.stop("มีหน้าต่างอื่นบังหน้าโพสต์ จึงตรวจป้ายกำกับ AI ไม่ได้และไม่ส่ง")
        png = self.device.screencap()
        enabled = ai_label.state(png, switch.bounds)
        if enabled is None or self.device.focus() != focus:
            self.stop("อ่านสถานะป้ายกำกับ AI ไม่ชัดเจน จึงไม่ส่ง")
        return nodes, switch, enabled, png

    def ensure_ai_label(self, nodes):
        for attempt in range(3):
            _, switch, enabled, _ = self.read_ai_label(nodes)
            if enabled:
                self.record("ป้ายกำกับ AI", "เปิดอยู่แล้ว" if not attempt else "เปิดและตรวจแล้ว")
                return
            if attempt < 2:
                self.check_wanted()
                self.device.tap(switch)
                self.sleep(2.0)
                nodes = self.dump(2)
        self.stop("เปิดป้ายกำกับ AI ไม่สำเร็จ จึงไม่ส่งคลิปนี้")

    def send(self, journal, book):
        key = "save_draft" if self.job.intent == "draft" else "post"
        nodes = self.dump(3)         # a fresh look: the button is pressed where it is now
        png = None
        if self.job.ai_label:
            nodes, _, enabled, png = self.read_ai_label(nodes)
            if not enabled:
                self.stop("ป้ายกำกับ AI ปิดอยู่ตอนตรวจครั้งสุดท้าย จึงไม่ส่ง")
        button = find(nodes, key)
        if button is None or button.package != SHOPEE:
            self.stop(f"ไม่พบ “{SELECTORS[key].what}” คู่กับสินค้าที่ปักไว้บนหน้าโพสต์ จึงไม่ส่ง")
        self.check_content(nodes)
        self.shot("before-send", data=png)
        if not self.still_wanted():
            self.stop("งานนี้ถูกพักหรือยกเลิกก่อนส่ง จึงไม่ส่ง", withdrawn=True)
        book.note(self.job.clip_name, "unclear")
        journal[kind_of(self.job.intent)] = dict(phase="pressing", at=_now(), serial=self.job.serial)
        _write(self.job.folder / "journal.json", journal)
        self.pressed = True
        self.device.tap(button)
        self.record("บันทึกแบบร่าง" if key == "save_draft" else "โพสต์", "กดปุ่มแล้ว 1 ครั้ง")

    def confirm_sent(self):
        for _ in range(self.timings.confirm_reads):
            self.sleep(self.timings.settle)
            try:
                nodes = self.dump(2)
            except Refused:
                nodes = None        # the next screen may play a video too: its window still says where
            focus = self.device.focus()
            if SHOPEE not in focus or window_screen(focus) == PUBLISH:
                continue        # another app or a dialog in front, or still the publish screen
            if nodes is None or (not on_publish_screen(nodes) and not asks_something(nodes)):
                return
        raise Unsure("กดส่งแล้ว แต่หน้าโพสต์ยังไม่ปิด · ตรวจในแอป Shopee ว่า"
                     + ("บันทึกแบบร่าง" if self.job.intent == "draft" else "โพสต์") + "แล้วหรือยัง ก่อนสั่งใหม่")


# ----- the whole thing -------------------------------------------------------------------------

def _answer(receipt, url=""):
    """A draft is never reported as a post: ``state`` "draft" for a saved draft, "done" for a post."""
    kind = receipt.get("kind") if isinstance(receipt, dict) else ""
    return dict(state="draft" if kind == "draft" else "done", receipt=receipt, url=url)


class Publisher:
    def __init__(self, adb, root, locks=None, sleep=time.sleep, timings=Timings(), wall=time.time):
        self.adb, self.root = adb, Path(root)
        self.locks = locks or PhoneLocks(self.root / "phone-locks")
        self.sleep, self.timings, self.wall = sleep, timings, wall

    def run(self, task, state, leg=None, still_wanted=lambda: True):
        """``{"state": "draft" | "done" | "absent", "receipt": ...}``. Raises Refused (nothing sent)
        or Unsure (maybe sent)."""
        leg = leg or {}
        task_id = str(task.get("id") or "")
        if not _ID.fullmatch(task_id):
            raise Refused("รหัสงานไม่ถูกต้อง")
        with driving(self.root, task_id):
            return self._run(task, task_id, state, leg, still_wanted)

    def _run(self, task, task_id, state, leg, still_wanted):
        journal, known = self._journal(task_id, task.get("intent"), leg)
        if known:
            return known
        job = job_from(task, state, self.root)
        try:
            lane = self.locks.take(job.serial, wait=self.timings.lane_wait, cancelled=lambda: not still_wanted())
        except PhoneBusy as exc:
            raise Refused(str(exc), wait=True) from None
        with lane:
            # Looked at again with the phone held: another run of this task may have pressed meanwhile.
            journal, known = self._journal(task_id, task.get("intent"), leg)
            return known or self._drive(job, journal, still_wanted)

    def _journal(self, task_id, intent, leg):
        """(journal, answer): an answer when this task needs no new press. Raises Unsure when a press
        may have happened, or when the journal is there but cannot be read."""
        path = self.root / "tasks" / task_id / "phone" / "journal.json"
        journal = _read(path)
        if journal is None and path.exists():
            raise Unsure("อ่านบันทึกการส่งของงานนี้ไม่ได้ จึงไม่กดส่ง · ตรวจในแอป Shopee ก่อน")
        journal = journal if isinstance(journal, dict) else {}
        entry = journal.get(kind_of(intent)) or {}
        if entry.get("phase") == "sent" and entry.get("receipt"):
            return journal, _answer(entry["receipt"])
        if entry.get("phase"):
            raise Unsure("เคยกดส่งไปแล้วแต่โปรแกรมไม่ทันเห็นผล · ตรวจในแอป Shopee ก่อน ระบบจะไม่กดส่งซ้ำ")
        if leg.get("receipt"):
            return journal, _answer(leg["receipt"], leg.get("url", ""))
        if leg.get("checkOnly"):
            return journal, dict(state="absent")
        return journal, None

    def _drive(self, job, journal, still_wanted):
        device, book = Device(self.adb, job.serial), care.Book(self.root, job.serial, self.wall)
        run = Run(device, job, self.timings, self.sleep, still_wanted, kept=frozenset(kept_shots(job.folder)))
        job.folder.mkdir(parents=True, exist_ok=True)
        restore = []
        try:
            run.check_phone()
            self._prepare(device, book, restore)
            run.make_room(book)
            run.push_and_gate(book)
            run.launch()
            run.open_gallery()
            run.pick_clip()
            run.reach_publish()
            run.type_caption(book)
            run.open_picker()
            run.attach_product()
            card, nodes = run.verify_ready()
            if job.ai_label:
                run.ensure_ai_label(nodes)
            run.send(journal, book)
            run.confirm_sent()
            book.note(job.clip_name, "draft" if job.intent == "draft" else "sent")
            self._failure_shot(run, "after-send")      # sent and seen: a lost picture changes nothing
        except PhoneGone as exc:
            if run.pressed:
                raise Unsure("กดส่งแล้วมือถือหลุด · ตรวจในแอป Shopee ก่อนสั่งใหม่ · " + str(exc)) from None
            run.record("หยุด", str(exc), ok=False)
            raise Refused(str(exc) + " · เสียบสายแล้วจะทำต่อเอง ยังไม่ได้ส่งอะไร", kind="phone", wait=True,
                          state="unplugged") from None
        except (Refused, Unsure) as exc:
            if getattr(exc, "state", "") not in OUT_OF_REACH:
                self._failure_shot(run)
            raise
        except Exception as exc:
            if run.pressed:
                raise Unsure("กดส่งแล้วเกิดข้อผิดพลาด · ตรวจในแอป Shopee ก่อนสั่งใหม่ · " + str(exc)[:150]) from None
            run.record("หยุด", str(exc)[:200], ok=False)
            raise Refused("ขั้นตอนบนมือถือผิดพลาด ยังไม่ได้ส่ง · " + str(exc)[:150]) from None
        finally:
            self._leave(run, book, restore)
        receipt = dict(kind="draft" if job.intent == "draft" else "post", clip=job.clip_name, product=job.product_url,
                       productTitle=card[:120], phone=job.serial[-4:], at=_now(),
                       evidence=list(run.evidence), aiLabel=job.ai_label)
        try:
            journal[kind_of(job.intent)] = dict(phase="sent", receipt=receipt)
            _write(job.folder / "journal.json", journal)
            run.record("เสร็จ", "บันทึกแบบร่างใน Shopee แล้ว (ยังไม่ได้โพสต์)" if job.intent == "draft" else "โพสต์แล้ว")
        except OSError:
            pass        # the journal stays "pressing": a later run asks a person, it never presses again
        return dict(_answer(receipt), evidence=list(run.evidence))

    @staticmethod
    def _failure_shot(run, label="stopped"):
        try:
            run.shot(label)
        except Exception:
            pass

    @staticmethod
    def _prepare(device, book, before):
        """Keep the screen awake and animations off for the run. What the phone had is in ``before`` and in the
        phone's book ahead of the first change, so a run cut off anywhere still gets everything put back. A
        book that still holds values from a run cut off earlier knows the person's own; the phone no longer does."""
        care.keyboard_back(device, book)
        known = {(space, key): value for space, key, value in book.read()["settings"]}
        for key in ("stay_on_while_plugged_in", "window_animation_scale", "transition_animation_scale",
                    "animator_duration_scale"):
            if ("global", key) not in known:
                rc, out, _ = device.shell(f"settings get global {key}")
                if rc == 0:         # one that cannot be read is not changed: it could not be put back
                    known["global", key] = (out or "").strip()
        before += [[space, key, value] for (space, key), value in known.items()]
        book.save(settings=before)
        for _, key, _ in before:
            device.shell("svc power stayon true" if key == "stay_on_while_plugged_in" else f"settings put global {key} 0")

    @staticmethod
    def _leave(run, book, before):
        """Whatever happened: the person's settings back, our screen dump gone, and the clip too when nothing was
        sent. What a phone already unplugged could not take stays in its book for ``care.look_after``."""
        if not before:
            return          # stopped before anything on the phone was changed
        care.keyboard_back(run.device, book)
        if care.put_back(run.device, before):       # from memory: the note may never have reached the disk
            book.save(settings=[])
        try:
            run.device.shell(f"rm -f {REMOTE_DUMP}")
            name = run.job.clip_name
            if not run.pressed and name in book.expired() and media.remove(run.device, name):
                book.gone(name)
        except Exception:
            pass

