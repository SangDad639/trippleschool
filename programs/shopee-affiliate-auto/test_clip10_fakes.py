"""บริการจำลองสำหรับเทสต์ "วิดีโอ 10 วิ" (ไม่เรียก Meta/AI จริง ไม่ถูกบรรจุในโปรแกรม)

ภาพและคลิปสังเคราะห์ด้วย FFmpeg: พื้นหลังเรียบ กล่อง "หน้า" และกล่อง "ฉลาก" แทนคนและสินค้า
"""
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

# ตำแหน่งในพิกัด 1080x1920
FACE_BOX = (370, 470, 710, 870)
LABEL_BOX = (290, 1010, 790, 1400)

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def _scene(width, height):
    def box(area, colour):
        x0, y0, x1, y1 = (round(v * width / 1080) for v in area)
        return f"drawbox=x={x0}:y={y0}:w={x1 - x0}:h={y1 - y0}:color={colour}:t=fill"
    return f"{box(FACE_BOX, '0xd9a37c')},{box(LABEL_BOX, '0x2f6f4f')}"


def make_image(out: Path, width=720, height=1280) -> bytes:
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x9aa7b5:s={width}x{height}",
                    "-vf", _scene(width, height), "-frames:v", "1", str(out)], check=True)
    return Path(out).read_bytes()


def make_video(out: Path, seconds=10.24, speech=8.6, width=720, height=1280, audio=True) -> bytes:
    """เสียง "พูด" เป็นโทนจนถึง ``speech`` วินาทีแล้วเงียบ เหมือนคลิปที่โชว์สินค้าต่อหลังพูดจบ"""
    args = [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x9aa7b5:s={width}x{height}:r=24"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=330:sample_rate=44100:duration={speech}", "-af", "apad"]
    args += ["-vf", _scene(width, height), "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast",
             "-pix_fmt", "yuv420p"]
    args += ["-c:a", "aac"] if audio else []
    subprocess.run(args + [str(out)], check=True)
    return Path(out).read_bytes()


class FakeMeta:
    """สัญญาเดียวกับ ChromeMetaPage เก็บแชทไว้ข้ามการเปิดหน้า

    ``fail`` = คิวของความล้มเหลวที่จะเกิดครั้งถัดไป: "signed_out", "not_sent", "pending", "refused", "quota",
    "crash_after_send"
    """

    def __init__(self, errors, video: bytes, image: bytes):
        self.errors, self.video, self.image = errors, video, image
        self.chats: dict[str, list] = {}
        self.sent: list[tuple[str, list]] = []
        self.fail: list[str] = []
        self.current = None

    def _take(self, name):
        if self.fail and self.fail[0] == name:
            self.fail.pop(0)
            return True
        return False

    def open(self, chat=None):
        if self._take("signed_out"):
            raise self.errors.MetaSignedOut("signed out")
        self.current = chat

    def chat(self):
        return self.current

    def look(self):
        turns = self.chats.get(self.current, [])
        return {"mine": len(turns), "images": [t for t in turns if t == "image"][:0], "videos": [], "busy": False}

    def send(self, text, files=()):
        if self._take("not_sent"):
            raise self.errors.MetaNotSent("not sent")
        self.current = self.current or f"https://www.meta.ai/prompt/fake{len(self.chats) + 1}"
        self.chats.setdefault(self.current, []).append(text)
        self.sent.append((text, [str(f) for f in files]))
        if self._take("crash_after_send"):
            raise ConnectionError("network lost")

    def wait(self, kind, before, timeout):
        if self._take("pending"):
            raise self.errors.MetaPending("still working")
        if self._take("refused"):
            raise self.errors.MetaRefused("refused")
        if self._take("quota"):
            raise self.errors.MetaQuota("quota")
        return kind

    def download(self, src):
        return self.video if src == "video" else self.image

    @contextmanager
    def pages(self, *_args):
        yield self


DRAFT = {"headline": "ล้างหม้อง่ายขึ้น", "subline": "AGATE กระดาษรองหม้อทอด", "ribbon": "เก็บเศษอาหาร",
         "script": "ใครใช้หม้อทอดไร้น้ำมัน ลองกระดาษรองของ AGATE ค่ะ เก็บเศษอาหารง่ายขึ้น "
                   "ล้างหม้อก็ง่ายขึ้นด้วยค่ะ"}
PRODUCT = {"name": "AGATE กระดาษรองหม้อทอด", "brand": "AGATE", "category": "กระดาษรองหม้อทอด",
           "facts": "ใช้รองในหม้อทอดไร้น้ำมัน เก็บเศษอาหาร ล้างหม้อง่าย โปสเตอร์ระบุ 50 แผ่น",
           "labelText": "100 ชิ้น", "verifiedBadge": ""}


class FakeAI:
    def __init__(self, *answers):
        self.answers = list(answers) or [dict(DRAFT)]
        self.requests = []

    def __call__(self, request, folder):
        self.requests.append(request)
        return dict(self.answers.pop(0) if len(self.answers) > 1 else self.answers[0])
