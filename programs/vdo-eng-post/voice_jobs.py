"""One durable KIE receipt per narration line in the existing render fingerprint."""
import asyncio
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import uuid

import httpx

import core

CREDITS_PER_THOUSAND = 15
RATE = CREDITS_PER_THOUSAND / 1000


class Refused(ValueError):
    """The provider explicitly declined the request without assigning a task."""


def character_limit(seconds):
    return seconds * 11 * 105 // 100


def estimate(seconds):
    # The UI shows the ceiling for the same text budget enforced before submission.
    return math.ceil(character_limit(seconds) * CREDITS_PER_THOUSAND / 100) / 10


def has_progress(run: Path) -> bool:
    vox = run / "voice"
    return any(vox.glob("*.job.json")) or any(vox.glob("*.mp3"))


def audio_digest(path, text=""):
    """Validate before replacing the live file. ffprobe alone accepts truncated MP3s."""
    from triple_bot_app.motion_toon.timing import FFMPEG
    if not path.is_file() or not 0 < path.stat().st_size <= 25 * 1024 * 1024:
        return None
    decoded = subprocess.run(
        [FFMPEG, "-v", "error", "-nostdin", "-xerror", "-f", "mp3", "-i", str(path),
         "-map", "0:a:0", "-ac", "1", "-ar", "8000", "-t", "181", "-f", "s16le", "-"],
        capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if decoded.returncode or not 800 <= len(decoded.stdout) < 181 * 16000:
        return None
    # A decodable MP3 can contain silence or only a short fragment of a long line.
    # Allow fast speech and pauses. This is a sanity check, not word alignment.
    import numpy as np
    samples = np.frombuffer(decoded.stdout, dtype="<i2")
    # Count 20 ms windows containing sound so a click followed by silence
    # cannot pass as a complete phrase solely because the file is long.
    windows = samples[:len(samples) // 160 * 160].reshape(-1, 160)
    active = np.count_nonzero(np.count_nonzero((windows > 64) | (windows < -64), axis=1) >= 8)
    characters = sum(ch.isalnum() for ch in text)
    if active < 4 or characters > 8 + 22 * len(samples) / 8000 or characters > 8 + 35 * active / 50:
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass
class Line:
    path: Path
    model: str
    payload: dict
    task_id: str = ""

    @property
    def receipt(self):
        return self.path.with_suffix(".job.json")

    @property
    def text(self):
        return self.payload["dialogue"][0]["text"]

    @property
    def fingerprint(self):
        request = json.dumps([self.model, self.payload], sort_keys=True).encode()
        return hashlib.sha256(request).hexdigest()

    def inspect(self):
        """Return True if no further work is needed. Legacy MP3s have no receipt."""
        saved = {}
        if self.receipt.exists():
            try:
                saved = core.read(self.receipt)
            except (OSError, ValueError):
                saved = None
            if not isinstance(saved, dict) or saved.get("request") != self.fingerprint:
                raise ValueError(f"ใบรับงานเสียง {self.path.stem} ไม่ตรงกับบท กรุณาตรวจงานเดิมก่อน")
            self.task_id = saved.get("taskId")
            if not isinstance(self.task_id, str) or not self.task_id.strip():
                raise ValueError(f"ยังไม่ทราบผลการส่งเสียง {self.path.stem} ตรวจใน KIE ก่อน ระบบไม่ส่งซ้ำ")
        if not self.path.exists():
            return False
        digest = audio_digest(self.path, self.text)
        if digest and saved.get("sha256", digest) == digest:
            return True
        if not self.task_id:
            raise ValueError(f"ไฟล์เสียงเดิม {self.path.stem} เสียและไม่มีรหัส KIE กรุณาตรวจก่อนสร้างใหม่")
        return False

    async def submit(self, client):
        # Exclusive reservation survives timeouts, power loss and cancellation before taskId arrives.
        try:
            with self.receipt.open("x", encoding="utf8") as f:
                json.dump({"request": self.fingerprint}, f)
                f.flush()
                os.fsync(f.fileno())
        except FileExistsError:
            raise ValueError(f"มีงานเสียง {self.path.stem} อยู่แล้ว กรุณาตรวจงานเดิม") from None
        try:
            self.task_id = await client.create_task(self.model, self.payload)
            if not isinstance(self.task_id, str) or not self.task_id.strip():
                raise ValueError("missing task id")
            core.write(self.receipt, dict(request=self.fingerprint, taskId=self.task_id))
        except Refused:
            self.receipt.unlink()
            raise
        except Exception as exc:
            raise ValueError(f"ไม่ทราบผลการส่งเสียง {self.path.stem} ตรวจใน KIE ก่อน ระบบไม่ส่งซ้ำ") from exc

    async def collect(self, client, http):
        from triple_bot_app.kie import KieTaskFailed
        tmp = self.path.with_suffix("." + uuid.uuid4().hex + ".part")
        try:
            result = await client.poll_task(self.task_id)
            async with http.stream("GET", result.media_url) as response:
                response.raise_for_status()
                with tmp.open("xb") as f:
                    async for chunk in response.aiter_bytes():
                        if f.tell() + len(chunk) > 25 * 1024 * 1024:
                            raise ValueError("oversize voice line")
                        f.write(chunk)
            digest = await asyncio.to_thread(audio_digest, tmp, self.text)
            if not digest:
                raise ValueError("invalid MP3")
            core.write(self.receipt, dict(request=self.fingerprint, taskId=self.task_id, sha256=digest))
            tmp.replace(self.path)
        except KieTaskFailed as exc:
            raise ValueError(f"KIE แจ้งว่างานเสียง {self.path.stem} ล้มเหลว โปรดตรวจงานเดิมก่อนส่งใหม่") from exc
        except Exception as exc:
            raise ValueError(f"รับเสียง {self.path.stem} ไม่สำเร็จ ลองอีกครั้งเพื่อดึงงาน KIE เดิม") from exc
        finally:
            tmp.unlink(missing_ok=True)


async def make_voice(client, lines, run, speaker, seconds, get_balance, stopped, *, transport=None):
    from triple_bot_app.motion_toon import voice
    vox = run / "voice"
    vox.mkdir(exist_ok=True)
    resumed, fresh = [], []
    for stem, text in lines:
        line = Line(vox / f"{stem}.mp3", voice.TTS_MODEL, dict(
            stability=0.5, language_code="th", dialogue=[dict(text=text, voice=speaker)]))
        if not await asyncio.to_thread(line.inspect):
            (resumed if line.task_id else fresh).append(line)
    if not resumed and not fresh:
        return

    async with httpx.AsyncClient(timeout=120, follow_redirects=True, transport=transport) as http:
        async def one(line):
            if not line.task_id:
                await line.submit(client)
            await line.collect(client, http)

        async def collect_group(group):
            # Drain accepted jobs before returning control to the render worker.
            for i in range(0, len(group), voice.AT_ONCE):
                if stopped():
                    raise ValueError("หยุดสร้างเสียงแล้ว")
                results = await asyncio.gather(*(one(item) for item in group[i:i+voice.AT_ONCE]),
                                               return_exceptions=True)
                for result in results:
                    if isinstance(result, BaseException):
                        raise result

        await collect_group(resumed)
        if not fresh:
            return
        if stopped():
            raise ValueError("หยุดสร้างเสียงแล้ว")
        if sum(len(text) for _, text in lines) > character_limit(seconds):
            raise ValueError("บทพากย์เกินงบความยาว กรุณาย่อบทก่อนสร้างเสียง")
        due = sum(len(item.text) for item in fresh) * RATE
        balance = await get_balance()
        if not math.isfinite(balance) or balance < due:
            raise ValueError("เครดิต KIE ไม่พอสำหรับเสียงพากย์")
        await collect_group(fresh)
