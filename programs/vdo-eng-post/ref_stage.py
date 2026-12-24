"""Offline Canvas stage and sample-accurate speech timeline for reference films."""
import base64
import hashlib
import json
import io
import subprocess
import time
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


def check_map_image(uri, minimum=256):
    if not isinstance(uri, str) or len(uri) > 12_000_000 or not uri.startswith(
            ("data:image/jpeg;base64,", "data:image/png;base64,")):
        raise ValueError("ภาพแผนที่และภาพสถานที่ต้องเป็น JPEG หรือ PNG ที่บันทึกไว้ในงาน")
    try:
        raw = base64.b64decode(uri.split(",", 1)[1], validate=True)
        with Image.open(io.BytesIO(raw)) as picture:
            if picture.format not in ("JPEG", "PNG") or not all(minimum <= n <= 4096 for n in picture.size):
                raise ValueError("ขนาดภาพแผนที่ไม่ถูกต้อง")
            picture.verify()
            return picture.width * picture.height
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("อ่านภาพแผนที่หรือภาพสถานที่ไม่ได้") from exc


def documentary_assets(geo, drawings, shot_count):
    photos = drawings.get("photos", {})
    if not isinstance(photos, dict) or photos.keys() - geo.pins.keys():
        raise ValueError("ตรวจชื่อหมุดของภาพสถานที่ใน map-assets.json")
    if not photos:
        return {}
    clean, pixels = {}, 0
    def checked_photo(row):
        nonlocal pixels
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                               for k in ("credit", "source", "image")):
            raise ValueError("ภาพสถานที่ต้องระบุภาพ เครดิต และแหล่งที่มา")
        pixels += check_map_image(row["image"], 128)
        if pixels > 48_000_000:
            raise ValueError("ลดขนาดภาพประกอบแผนที่ก่อนทำต่อ")
        return dict(image=row["image"], credit=row["credit"][:100])

    for key, row in photos.items():
        clean[key] = checked_photo(row)
        angles = row.get("angles", [])
        if not isinstance(angles, list) or len(angles) > 20:
            raise ValueError("ตรวจจำนวนภาพถ่ายของแต่ละสถานที่")
        if angles:
            clean[key]["angles"] = [checked_photo(a) for a in angles]

    # Additional views stay attached to their actual location, never create fake pins.
    cuts = drawings.get("cutaways", [])
    if not isinstance(cuts, list) or len(cuts) > shot_count:
        raise ValueError("ตรวจรายการภาพแทรก")
    previous_end = 0
    checked_cuts = []
    for cut in cuts:
        if not isinstance(cut, dict):
            raise ValueError("ตรวจข้อมูลภาพแทรก")
        pin, angle = cut.get("pin"), cut.get("angle", 0)
        start, end = cut.get("start"), cut.get("end")
        layout, label = cut.get("layout", "wide"), cut.get("label", "")
        if (not isinstance(pin, str) or pin not in clean
                or type(angle) is not int or not 0 <= angle <= len(clean[pin].get("angles", []))
                or type(start) is not int or type(end) is not int or not previous_end <= start < end <= shot_count
                or layout not in ("wide", "print", "detail", "fact", "panorama")
                or not isinstance(label, str) or len(label) > 48):
            raise ValueError("ตรวจหมุด ลำดับช็อต และมุมภาพแทรก")
        checked_cuts.append(dict(pin=pin, angle=angle, start=start, end=end, layout=layout, label=label))
        previous_end = end
    zones = drawings.get("zones", [])
    if not isinstance(zones, list) or len(zones) > 100:
        raise ValueError("ขอบเขตพื้นที่แผนที่ไม่ถูกต้อง")
    count = 0
    for polygon in zones:
        if not isinstance(polygon, list) or not polygon:
            raise ValueError("ตรวจข้อมูลพื้นที่แผนที่")
        for ring in polygon:
            if not isinstance(ring, list) or len(ring) < 4 or ring[0] != ring[-1]:
                raise ValueError("ตรวจเส้นขอบเขตแผนที่")
            count += len(ring)
            if count > 100000 or any(not isinstance(p, list) or len(p) != 2 or
                    not all(type(n) in (float, int) and -180 <= n <= 180 for n in p)
                    or abs(p[1]) > 85.05113 for p in ring):
                raise ValueError("ตรวจพิกัดขอบเขตแผนที่")
    labels = {k: drawings.get(k, "") for k in ("hero", "heading", "question", "zoneCredit")}
    if (not all(isinstance(v, str) and len(v) <= 200 for v in labels.values()) or
            (zones and not labels["zoneCredit"].strip()) or labels["hero"] and labels["hero"] not in photos):
        raise ValueError("ตรวจหัวเรื่อง ภาพเปิด และเครดิตขอบเขตแผนที่")
    return dict(photos=clean, zones=zones, cutaways=checked_cuts, **labels)


def artwork(film, drawings):
    if film.mode == "cartoon" and isinstance(drawings, dict) and drawings.get("_referenceStyle") == "heartbreak":
        import heartbreak_preset
        if drawings != heartbreak_preset.layout(film):
            raise ValueError("ลำดับภาพวิชาคนอกหักไม่ตรงกับบท")
        return {}
    if film.mode == "map":
        film.map.validate_geo()
        if not isinstance(drawings, dict) or drawings.get("bounds") != list(film.map.bounds):
            raise ValueError("ขอบเขตภาพแผนที่ไม่ตรงกับแผนคลิป")
        uri = drawings.get("image", "")
        check_map_image(uri)
        return dict(background=uri, **documentary_assets(film.map, drawings, len(film.shots())))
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
    if (isinstance(drawings, dict) and drawings.get("_referenceStyle") == "rural-family"
            and "_ruralBackgrounds" in drawings):
        backdrops = drawings["_ruralBackgrounds"]
        if (not isinstance(backdrops, dict) or set(backdrops) != set(film.sets)
                or not all(isinstance(uri, str) for uri in backdrops.values())
                or sum(map(len, backdrops.values())) > 32_000_000):
            raise ValueError("ข้อมูลภาพฉากชนบทไม่ตรงกับแผน")
        for name, uri in backdrops.items():
            try:
                check_map_image(uri)
            except ValueError:
                raise ValueError("ภาพฉากต้องเป็นข้อมูล PNG หรือ JPEG ที่ตรวจสอบได้") from None
            result[name] = uri
    return result


@contextmanager
def stage(film, drawings, shots, levels):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=art.CHROME, headless=True, args=["--disable-gpu"])
        try:
            page = browser.new_page(offline=True)
            page.set_content('<canvas id="art" width="720" height="1280"></canvas>')
            assets = artwork(film, drawings)
            documentary = film.mode == "map" and bool(assets.get("photos"))
            reference_style = "body-infographic" if film.mode == "infographic" else drawings.get("_referenceStyle")
            if film.mode == "infographic":
                import health_preset
                health_preset.validate(film)
            paper = film.mode == "cartoon" and reference_style in ("thai-paper", "thai-paper-motion", "thai-legend-paper")
            legend = paper and reference_style == "thai-legend-paper"
            business = film.mode == "cartoon" and reference_style in ("business-vector", "business-template")
            script = ("ref_heartbreak.js" if film.mode == "cartoon" and reference_style == "heartbreak" else
                      "ref_map_documentary.js" if documentary else
                      "ref_map_stage.js" if film.mode == "map" else
                      "ref_paper_stage.js" if paper else "ref_stage.js")
            page.add_script_tag(content=(HERE / script).read_text(encoding="utf-8-sig"))
            if film.mode == "infographic":
                page.add_script_tag(content=(HERE / "ref_body_stage.js").read_text(encoding="utf8"))
            if film.mode == "cartoon" and reference_style == "pet-story":
                page.add_script_tag(content=(HERE / "ref_pet_story.js").read_text(encoding="utf8"))
            if film.mode == "cartoon" and reference_style == "rural-family":
                page.add_script_tag(content=(HERE / "ref_rural_stage.js").read_text(encoding="utf8"))
            if paper and reference_style != "thai-paper":
                page.add_script_tag(content=(HERE / "ref_paper_motion.js").read_text(encoding="utf-8-sig"))
            if legend:
                page.add_script_tag(content=(HERE / "ref_legend_stage.js").read_text(encoding="utf-8-sig"))
            if business:
                page.add_script_tag(content=(HERE / "ref_business_stage.js").read_text(encoding="utf-8-sig"))
                if reference_style == "business-template":
                    page.add_script_tag(content=(HERE / "ref_business_template.js").read_text(encoding="utf-8-sig"))
            payload = dict(
                cast=film.model_dump()["cast"], shots=shots, levels=levels,
                font=encoded((HERE / "Kanit-Bold.ttf").read_bytes()), art={} if film.mode == "map" else assets)
            if reference_style == "heartbreak":
                payload["layout"] = drawings
            if film.mode == "infographic":
                payload["referenceStyle"] = "body-infographic"
            if reference_style == "thai-folk-mystery":
                payload["referenceStyle"] = reference_style
            if paper:
                payload["referenceStyle"] = "thai-paper-motion" if legend else reference_style
            if legend:
                payload["directionPreset"] = "legend"
            if business:
                payload["referenceStyle"] = "business-vector"
                if reference_style == "business-template":
                    payload["directionPreset"] = "business"
            if film.mode == "map":
                payload.update(map=film.map.model_dump(), referenceEdit=drawings.get("referenceEdit") is True, **assets)
            if documentary:
                payload.update(font=encoded((HERE / "Kanit-SemiBold.ttf").read_bytes()),
                               small=encoded((HERE / "Kanit-Medium.ttf").read_bytes()))
            page.evaluate("data => window.prepare(data)", payload)

            def frame(n, index):
                return base64.b64decode(page.evaluate("([n,i]) => window.renderShot(n,i)", [n, index]))

            yield frame
        finally:
            browser.close()


def proof_indices(film):
    """Include short signature shots that uniform sampling can skip."""
    shots = film.shots()
    indices = {0, len(shots)-1}
    def include(predicate):
        for i, shot in enumerate(shots):
            if predicate(shot):
                indices.add(i)
                break
    if film.mode == "map":
        indices.add(1)
        if len(shots) >= 10:
            indices.add(2)
        include(lambda s: s.focus and s.view != "wide")
    else:
        include(lambda s: s.place == "travel")
        include(lambda s: s.close and s.place != "travel" and not (s.left and s.right) and not s.prop)
        include(lambda s: s.left and s.right and not s.close)
        include(lambda s: s.prop)
    if len(shots) < 9:
        return np.linspace(0, len(shots)-1, 9, dtype=int)
    while len(indices) < 9:
        indices.add(max(range(len(shots)), key=lambda i: min(abs(i-j) for j in indices)))
    return sorted(indices)


def check_map_frame(picture, idx):
    # Ignore captions and titles so they cannot hide a blank background.
    region = picture.crop((0, picture.height // 4, picture.width, picture.height * 3 // 5))
    light = region.resize((96, 64)).convert("L")
    if ImageStat.Stat(light).stddev[0] < 3:
        raise ValueError(f"แผนที่ช็อตที่ {idx+1} ภาพกลางเฟรมว่าง ตรวจภาพดาวเทียมและรูปหมุดก่อนพากย์")


def proof(film, drawings, path):
    shots = [dict(s.model_dump(), start=0) for s in film.shots()]
    indices = proof_indices(film)
    linked = film.mode == "map" and drawings.get("referenceEdit") is True
    if linked:
        cuts = [c["start"] for c in drawings.get("cutaways", [])]
        stops = {}
        for i, s in enumerate(shots):
            if s["focus"] and s["view"] != "wide":
                stops.setdefault(s["focus"], i)
        indices = sorted({*indices, *stops.values(), *cuts})
        # Complete the last row so a reviewer never sees a blank black cell.
        while len(indices) % 3 and len(indices) < min(len(shots), 18):
            indices.append(max(range(len(shots)), key=lambda i: min(abs(i-j) for j in indices)))
        indices.sort()
        if len(indices) > 18:
            indices = [indices[i] for i in np.linspace(0, len(indices)-1, 18, dtype=int)]
    if len(indices) % 3:
        indices = [indices[i] for i in np.linspace(0, len(indices)-1, len(indices)//3*3, dtype=int)]
    sheet = Image.new("RGB", (3*252, 448*(len(indices)//3)))
    with stage(film, drawings, shots, []) as frame:
        for idx in (range(len(shots)) if linked else sorted(set(indices))):
            with Image.open(io.BytesIO(frame(19, int(idx)))) as picture:
                if linked:
                    check_map_frame(picture, idx)
                for i, sample in enumerate(indices):
                    if sample == idx:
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


def audio_step(operation, *args):
    # Retry local decoding/tempo only. No provider submission or new storyboard.
    for delay in (.5, 1.5):
        try:
            return operation(*args)
        except subprocess.CalledProcessError:
            time.sleep(delay)
    return operation(*args)


def phrase_cues(path, pcm, words, speed):
    # A reviewed timing file applies only to the exact recording and text.
    cues = path.with_suffix(".cues.json")
    if cues.is_file():
        data = json.loads(cues.read_text(encoding="utf8"))
        if (data.get("words") == words and
                data.get("sha256") == hashlib.sha256(path.read_bytes()).hexdigest()):
            starts = [float(t)/speed for t in data["starts"]]
            if (len(starts) != len(words) or not starts or starts[0] != 0
                    or not all(a < b for a, b in zip(starts, starts[1:]+[len(pcm)/SR]))):
                raise ValueError("ตรวจเวลาซับให้เรียงตามเสียงพากย์และอยู่ในช่วงของไฟล์เสียง")
            return starts
    return timing.phrase_starts(pcm, words)


def timeline(film, run, seconds):
    audio = [audio_step(timing.pcm, run / "voice" / (stem+".mp3")) for stem, _ in film.lines()]
    if any(len(a) < SR//5 or np.max(np.abs(a)) < .001 for a in audio):
        raise ValueError("พบช่วงเสียงพากย์ที่สั้นหรือเงียบผิดปกติ")
    target = seconds*SR
    pad = min(1.9, seconds*.04)
    speed = sum(map(len,audio)) / (target-pad*SR)
    if not .78 <= speed <= 1.24:
        raise ValueError(f"เสียงพากย์ยาว {sum(map(len,audio))/SR:.1f} วิ ไม่พอดีกับ {seconds} วิ กรุณาปรับบท")
    parts = [audio_step(tempo, a, speed) for a in audio]
    remaining = target - sum(map(len, parts))
    if remaining < SR*.3:
        raise ValueError("เสียงพากย์เกินเวลา จึงหยุดก่อนตัดคำท้าย")
    track = np.zeros(target, np.float32)
    onset = int(remaining*.06)
    shots = []
    for (stem, _), section, pcm in zip(film.lines(), film.sections, parts):
        track[onset:onset+len(pcm)] = pcm
        starts = phrase_cues(run / "voice" / (stem+".mp3"), pcm, [s.say for s in section.shots], speed)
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
