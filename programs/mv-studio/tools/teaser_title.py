"""Create an animated title over footage from the finished MV."""
from array import array
from math import cos, exp, hypot, pi, sin
from random import Random

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps

import processutil as subprocess
import reviews
from timeline_ops import FPS

SIZE = (1280, 720)
PLATE = (640, 360)
DARK = (4, 10, 13)


def ease(first, last, at):
    amount = min(1, max(0, (at - first) / (last - first)))
    return amount ** 2 * (3 - 2 * amount)


def pictures(film, start, count, *, letterbox=False):
    seek = max(0, start // FPS - 1)
    skip = start - seek * FPS
    fit = ("scale=640:360:force_original_aspect_ratio=decrease:force_divisible_by=2,"
           "pad=640:360:(ow-iw)/2:(oh-ih)/2:color=0x050e10" if letterbox else
           "scale=640:360:force_original_aspect_ratio=increase:force_divisible_by=2,crop=640:360")
    graph = f"fps={FPS}:start_time=0,trim=start_frame={skip}:end_frame={skip + count},{fit}"
    result = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(seek), "-threads", "2", "-i", str(film),
                             "-an", "-filter_threads", "2", "-vf", graph, "-pix_fmt", "rgb24", "-c:v", "rawvideo",
                             "-threads:v", "1", "-f", "rawvideo", "pipe:1"], capture_output=True, timeout=50)
    stride = PLATE[0] * PLATE[1] * 3
    if result.returncode or len(result.stdout) < stride:
        raise reviews.Blocked("เปิดภาพสำหรับไตเติลไม่ได้ ลองเปลี่ยนเวลาของฉากหลัง")
    return [Image.frombytes("RGB", PLATE, result.stdout[offset:offset + stride])
            for offset in range(0, len(result.stdout) - stride + 1, stride)]


def accent_frame(film, plan, count):
    """Locate a bass or drum attack on the same source clock as the export."""
    fallback = min(count - 1, round(count * .19))
    if count < 24:
        return fallback
    at = (plan["startFrame"] + plan["titleFrame"]) / FPS
    duration = min(31, count * 2 // 5) / FPS
    try:
        result = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(at), "-i", str(film), "-t", str(duration),
                                 "-vn", "-af", "lowpass=f=140", "-ac", "1", "-ar", "2400", "-f", "s16le", "pipe:1"],
                                capture_output=True, timeout=12)
    except subprocess.TimeoutExpired:
        return fallback
    data = array("h", result.stdout)
    if result.returncode or len(data) < 1200:
        return fallback
    levels = [sum(sample * sample for sample in data[i:i + 100]) ** .5 for i in range(0, len(data) - 99, 100)]
    attacks = {i: levels[i] - sum(levels[i - 4:i]) / 4 for i in range(5, len(levels))}
    frame = max(attacks, key=attacks.get)
    return frame if attacks[frame] > max(levels) * .24 else fallback


def lettering(folder, words, raster, width, height, metal, gold):
    mask = raster(folder, words, True, metal=metal)
    ratio = min(width / mask.width, height / mask.height)
    mask = mask.resize((max(1, round(mask.width * ratio)), max(1, round(mask.height * ratio))),
                       Image.Resampling.LANCZOS)
    if not metal:
        layer = Image.new("RGBA", mask.size, "#f7ead7")
        layer.putalpha(mask)
        return layer
    mask = ImageOps.expand(mask, 5)
    surface = mask.filter(ImageFilter.GaussianBlur(2))
    bevel = ImageChops.subtract(ImageChops.offset(surface, 2, 2),
                                ImageChops.offset(surface, -2, -2), scale=.92, offset=128)
    low = (max(2, mask.width // 12), max(2, mask.height // 10))
    random = Random(571)
    texture = Image.new("L", low)
    texture.putdata([max(0, min(255, round(random.gauss(145, 31)))) for _ in range(low[0] * low[1])])
    bands = Image.new("L", (1, mask.height))
    bands.putdata([round(158 + 43 * cos(.75 + 9 * y / mask.height)) for y in range(mask.height)])
    face = Image.blend(bands.resize(mask.size), texture.resize(mask.size, Image.Resampling.BICUBIC), .49)
    face = ImageChops.add(face, bevel, offset=-128)
    cracks = Image.new("L", mask.size)
    pen = ImageDraw.Draw(cracks)
    for _ in range(max(9, mask.width // 12)):
        x, y = random.uniform(0, mask.width), random.uniform(0, mask.height)
        direction = random.uniform(0, 2 * pi)
        points = [(x, y)]
        for _ in range(random.randint(4, 11)):
            angle, distance = direction + random.uniform(-1, 1), random.uniform(1, 7)
            x, y = x + distance * cos(angle), y + distance * sin(angle)
            points.append((x, y))
        pen.line(points, fill=random.randint(53, 150))
    edge = ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(3)))
    face = ImageChops.add(ImageChops.subtract(face, cracks), edge)
    layer = ImageOps.colorize(face, "#18100a" if gold else "#121b24",
                              "#fff0ac" if gold else "#fcfcf2").convert("RGBA")
    layer.putalpha(mask)
    return layer


def layout(folder, title, secondary, closing, style, raster):
    metal = style == "metal"
    layer = Image.new("RGBA", SIZE)

    def put(line, centre, width, height, gold=False):
        if line:
            letters = lettering(folder, line, raster, width, height, metal, gold)
            layer.alpha_composite(letters, (640 - letters.width // 2, centre - letters.height // 2))

    main = title.upper() if metal and title.isascii() else title
    if metal and main.startswith("THE ") and len(main) < 28:
        put("T H E", 238 if secondary else 234, 167, 42, True)
        main = main[4:]
    put(main, 345 if secondary else 360, 1024, 137 if main.isascii() else 192)
    put(secondary, 486, 730, 82, False)
    put(closing, 583 if secondary else (555 if title else 360), 862, 39, metal)
    return layer


def zoom(image, amount):
    width, height = image.size
    return image.transform(SIZE, Image.Transform.AFFINE,
                           (width / SIZE[0] / amount, 0, width * (1 - 1 / amount) / 2,
                            0, height / SIZE[1] / amount, height * (1 - 1 / amount) / 2),
                           Image.Resampling.BICUBIC)


def amber(image, mask, intensity=1):
    halo = mask.resize((320, 180)).filter(ImageFilter.GaussianBlur(2.5))
    light = ImageChops.add(mask.point(lambda value: value * intensity), halo.resize(SIZE), scale=.75)
    return ImageChops.screen(image, ImageOps.colorize(light, "black", "#ff9632"))


def moving_light(image, title, at, beat, anchor, particles, ornament_y):
    arrive = ease(max(0, beat - 10), beat + 4, at)
    settled = ease(max(0, beat - 5), beat + 7, at)
    ornaments = Image.new("L", SIZE)
    pen = ImageDraw.Draw(ornaments)
    if title.getbbox():
        for radius in (269, 277, 289):
            for first, last in ((-82, 6), (22, 106), (129, 262)):
                pen.arc((640 - radius, 360 - radius, 640 + radius, 360 + radius),
                        first + at * .40, last + at * .40, fill=round(85 * settled))
        pen.line((385, ornament_y, 895, ornament_y), fill=round(160 * settled))
        pen.polygon([(640, ornament_y - 16), (650, ornament_y), (640, ornament_y + 16), (630, ornament_y)],
                    outline=round(230 * settled), width=2)
    image = amber(image, ornaments)
    if arrive:
        stamp = zoom(title, 1 + .51 * (1 - settled) ** 2)
        stamp.putalpha(stamp.getchannel("A").point(lambda p: p * arrive))
        image.paste(stamp, (0, 0), stamp)
        cursor = 1760 * ease(beat - 7, beat + 24, at) - 175
        scan = Image.new("L", (1280, 1))
        scan.putdata([round(127 * exp(-((x - cursor) / 57) ** 2)) for x in range(1280)])
        image = amber(image, ImageChops.multiply(scan.resize(SIZE), stamp.getchannel("A")))
    spark = Image.new("L", SIZE)
    draw = ImageDraw.Draw(spark)
    for dx, dy, drag, glow, life in particles:
        if at >= life:
            continue
        distance = (at + 1) * (1 + drag * at)
        x, y = anchor[0] + dx * distance, anchor[1] + dy * distance + .055 * at ** 2
        draw.line((x, y, x + dx * .48, y + dy * .48), fill=round(glow * (1 - ease(2, life, at))),
                  width=2 if glow > 158 else 1)
    if at < 10:
        radius = 6 + 3 * at
        draw.ellipse((anchor[0] - radius, anchor[1] - radius, anchor[0] + radius, anchor[1] + radius),
                     fill=round(252 * (1 - ease(1, 10, at))))
        draw.line((anchor[0] - 350, anchor[1], anchor[0] + 350, anchor[1]),
                  fill=round(135 * (1 - ease(1, 8, at))))
    return amber(image, spark, 1.28)


def lead_light(image, anchor, at):
    spark = Image.new("L", SIZE)
    draw = ImageDraw.Draw(spark)
    x, y = anchor
    reach = 12 + 138 * at
    direction = -1 if x > 640 else 1
    for strand in range(4):
        points = [(x + direction * reach * p / 28,
                   y + sin(pi * p / 28) * (strand * 3 + 5 * sin(p / 6 + at * 5)))
                  for p in range(29)]
        draw.line(points, fill=round((88 + 50 * strand) * at), width=2 if strand == 2 else 1)
    dot = 2 + 8 * at ** 3
    draw.ellipse((x - dot, y - dot, x + dot, y + dot), fill=round(232 * at))
    return amber(image, spark, 1.17)


def make(film, folder, plan, title, secondary, closing, style, plate, source_frames, lead_frames, raster, report):
    count = plan["frames"] - plan["titleFrame"]
    last = plan["shots"][-1] if plan["shots"] else None
    end = last["source"] + last["end"] - last["frame"] - 1 if last else plan["startFrame"]
    limit = source_frames or max(end + 1, plan["startFrame"] + plan["frames"])
    start = min(limit - 1, end + (style != "metal")) if plate is None else plate
    metal = style == "metal"
    background = pictures(film, start, min(limit - start, count)) if plate is not None or not metal else []
    lead_pictures = pictures(film, end - max(0, lead_frames - 1), max(1, lead_frames), letterbox=True) if metal else []
    opening = lead_pictures[-1] if metal else None
    title_layer = layout(folder, title, secondary, closing, style, raster) if style != "none" else None
    has_text = title_layer is not None and bool(title_layer.getbbox())
    dark = Image.new("RGB", SIZE, DARK)
    beat = accent_frame(film, plan, count) * 91 / max(1, count - 1) if metal else 0
    if metal:
        vignette = Image.new("L", (160, 90))
        vignette.putdata([round(11 + 119 * exp(-((x - 80) / 63) ** 2 - ((y - 45) / 37) ** 2))
                          for y in range(90) for x in range(160)])
        vignette = vignette.resize(SIZE, Image.Resampling.BICUBIC)
        small = opening.resize((80, 45))
        pixels = small.load()
        x, y = max(((x, y) for y in range(7, 38) for x in range(12, 68)),
                   key=lambda p: max(0, pixels[p][0] - pixels[p][2]) *
                   (1 - hypot((p[0] - 40) / 80, (p[1] - 22) / 45)))
        anchor = (x * 16 + 8, y * 16 + 8)
        random = Random(332)
        particles = []
        for _ in range(620):
            angle, speed = random.uniform(0, 2 * pi), random.uniform(4, 64)
            particles.append((cos(angle) * speed, sin(angle) * speed * .73, random.uniform(.008, .036),
                              random.randint(72, 255), random.uniform(13, 48)))
        lead = zoom(opening, 1)
        for idx in range(lead_frames):
            frame = lead_pictures[min(idx, len(lead_pictures) - 1)]
            image = lead_light(zoom(frame, 1), anchor, ease(0, lead_frames, idx + 1))
            image.save(folder / f"card-{idx:03d}.png", compress_level=1)
    ornament_y = 548 if secondary else 520
    for idx in range(count):
        at = idx * 91 / (count - 1) if count > 1 else 58
        frame = background[min(idx, len(background) - 1)] if background else opening
        if metal:
            moving_plate = zoom(frame, 1.064 + .18 * (1 - ease(0, 47, at)))
            image = Image.composite(moving_plate, dark, vignette)
            image = Image.blend(lead, image, ease(0, 11, at))
            image = moving_light(image, title_layer, at, beat, anchor, particles, ornament_y)
        else:
            image = zoom(frame, 1)
            if has_text:
                image = ImageEnhance.Brightness(image).enhance(1 - .44 * ease(0, 17, at))
                image.paste(title_layer, (0, 0), title_layer.getchannel("A").point(
                    lambda value: value * ease(0, 19, at)))
        if count > 1:
            image = Image.blend(image, dark, ease(78 if metal else 83, 91, at))
        image.save(folder / f"card-{idx + lead_frames:03d}.png", compress_level=1)
        if idx % 8 == 0:
            report(.25 * (idx + 1) / count, "กำลังสร้างไตเติลตอนจบ")
