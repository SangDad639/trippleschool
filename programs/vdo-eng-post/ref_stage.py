"""Offline Canvas stage and sample-accurate speech timeline for reference films."""
import base64
import io
import subprocess
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from PIL import Image, ImageStat
from playwright.sync_api import sync_playwright
from triple_bot_app.motion_toon import art, timing

HERE = Path(__file__).resolve().parent
FPS, SR = 30, timing.SR


def encoded(data):
    return base64.b64encode(data).decode("ascii")


def artwork(film, drawings):
    result = {}
    for name in [*film.sets, *film.props]:
        raw = drawings.get(name) if isinstance(drawings, dict) else None
        if not isinstance(raw, str) or len(raw) > 80000 or "<!" in raw:
            raise ValueError(f"ข้อมูลภาพ {name} ไม่ถูกต้อง")
        clean = art.clean_svg(raw)
        if not clean.strip():
            raise ValueError(f"ภาพ {name} ว่างเปล่า")
        w, h = (720, 1280) if name in film.sets else (400, 400)
        xml = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{clean}</svg>'
        result[name] = "data:image/svg+xml;base64," + encoded(xml.encode())
    return result


@contextmanager
def stage(film, drawings, shots, levels):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=art.CHROME, headless=True, args=["--disable-gpu"])
        try:
            page = browser.new_page(offline=True)
            page.set_content('<canvas id="art" width="720" height="1280"></canvas>')
            page.add_script_tag(content=(HERE / "ref_stage.js").read_text(encoding="utf-8-sig"))
            page.evaluate("data => window.prepare(data)", dict(
                cast=film.model_dump()["cast"], shots=shots, levels=levels,
                font=encoded((HERE / "Kanit-Bold.ttf").read_bytes()), art=artwork(film, drawings)))

            def frame(n, index):
                return base64.b64decode(page.evaluate("([n,i]) => window.renderShot(n,i)", [n, index]))

            yield frame
        finally:
            browser.close()


def proof(film, drawings, path):
    shots = [dict(s.model_dump(), start=0) for s in film.shots()]
    sheet = Image.new("RGB", (3*252, 3*448))
    with stage(film, drawings, shots, []) as frame:
        for i, idx in enumerate(np.linspace(0, len(shots)-1, 9, dtype=int)):
            with Image.open(io.BytesIO(frame(19, int(idx)))) as picture:
                sheet.paste(picture.resize((252,448)), (i%3*252, i//3*448))
    sheet.save(path, quality=91)


def tempo(pcm, speed):
    audio = subprocess.run([timing.FFMPEG, "-v", "error", "-f", "f32le", "-ar", str(SR),
                            "-ac", "1", "-i", "-", "-af", f"atempo={speed}", "-f", "f32le", "-"],
                           input=pcm.tobytes(), capture_output=True, check=True)
    return np.frombuffer(audio.stdout, np.float32)


def effect(track, offset, sound):
    if sound == "none":
        return
    freq, sweep, decay = {"pop":(380, 3600, 27), "ding":(1140, 0, 8), "tick":(1640, 0, 85),
                          "drop":(540, -1100, 11), "paper":(0, 0, 23)}[sound]
    dst = track[offset:offset+SR//2]
    t = np.arange(len(dst))/SR
    wave = (np.random.default_rng(offset).normal(0, .32, len(dst)) if sound == "paper"
            else np.sin(2*np.pi*(freq*t + sweep*t*t/2)))
    dst += .095*wave*np.exp(-decay*t)*np.minimum(t*500, 1)


def timeline(film, run, seconds):
    audio = [timing.pcm(run / "voice" / (stem+".mp3")) for stem, _ in film.lines()]
    if any(len(a) < SR//5 or np.max(np.abs(a)) < .001 for a in audio):
        raise ValueError("พบช่วงเสียงพากย์ที่สั้นหรือเงียบผิดปกติ")
    target = seconds*SR
    pad = min(1.9, seconds*.04)
    speed = sum(map(len,audio)) / (target-pad*SR)
    if not .78 <= speed <= 1.24:
        raise ValueError(f"เสียงพากย์ยาว {sum(map(len,audio))/SR:.1f} วิ ไม่พอดีกับ {seconds} วิ กรุณาปรับบท")
    parts = [tempo(a, speed) for a in audio]
    remaining = target - sum(map(len, parts))
    if remaining < SR*.3:
        raise ValueError("เสียงพากย์เกินเวลา จึงหยุดก่อนตัดคำท้าย")
    track = np.zeros(target, np.float32)
    onset = int(remaining*.06)
    shots = []
    for section, pcm in zip(film.sections, parts):
        track[onset:onset+len(pcm)] = pcm
        starts = timing.phrase_starts(pcm, [s.say for s in section.shots])
        for shot, start in zip(section.shots, starts):
            shots.append(dict(shot.model_dump(), start=onset/SR+start))
        onset += len(pcm) + int(remaining*.12)
    levels = np.sqrt((track.reshape(seconds*FPS, -1)**2).mean(axis=1))
    levels = np.minimum(1, levels/max(.01, np.percentile(levels, 89)))
    for shot in shots:
        effect(track, round(shot["start"]*SR), shot["sound"])
    track *= .96/max(.1, np.max(np.abs(track)))
    return shots, levels.tolist(), track, speed


def encode(film, drawings, run, seconds, stopped):
    shots, levels, track, speed = timeline(film, run, seconds)
    partial = run / "partial.mp4"
    raw = run / "mix.f32"
    track.tofile(raw)
    cmd = [timing.FFMPEG, "-v", "error", "-y", "-f", "image2pipe", "-vcodec", "mjpeg",
           "-framerate", str(FPS), "-i", "-", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", str(raw),
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(partial)]
    try:
        with stage(film, drawings, shots, levels) as frame, subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            index = 0
            with proc.stdin:
                for n in range(seconds*FPS):
                    if n % FPS == 0 and stopped():
                        raise ValueError("หยุดสร้างวิดีโอแล้ว")
                    while index+1 < len(shots) and shots[index+1]["start"] <= n/FPS:
                        index += 1
                    proc.stdin.write(frame(n, index))
            if proc.wait():
                raise ValueError("เข้ารหัสคลิปไม่สำเร็จ")
    finally:
        raw.unlink(missing_ok=True)
    actual = verify_time(partial, seconds)
    review = run / "review" / "contact.jpg"
    starts = [s["start"] for s in shots]+[seconds]
    samples = [int(FPS*(a+b)/2) for a,b in zip(starts,starts[1:])]
    if len(set(samples)) != len(samples):
        raise ValueError("มีช็อตสั้นเกินไป ตรวจจังหวะเสียงอีกครั้ง")
    filt = "+".join(f"eq(n,{n})" for n in samples)
    subprocess.run([timing.FFMPEG, "-v", "error", "-y", "-i", str(partial), "-vf",
                    f"select='{filt}',scale=180:320,tile=5x{(len(samples)+4)//5}", "-frames:v", "1",
                    "-q:v", "2", str(review)], check=True)
    with Image.open(review) as sheet:
        for i in range(len(samples)):
            x,y = i%5*180,i//5*320
            if ImageStat.Stat(sheet.crop((x,y,x+180,y+320)).convert("L")).stddev[0] < 8:
                raise ValueError("ตรวจพบภาพว่างในวิดีโอ")
    return dict(seconds=actual, target=seconds, tempo=speed, shots=starts[:-1], fps=FPS)


def verify_time(path, seconds):
    actual = timing.dur(path)
    if not np.isfinite(actual) or abs(actual-seconds) > .001:
        raise ValueError(f"เวลาคลิป {actual:.3f} วิ ไม่ตรงกับเป้าหมาย {seconds} วิ")
    return actual
