"""Inspect the encoded video before it can become a ready clip."""
import json
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageChops, ImageStat
from visual_story import TEXT_MODES, visual_mode, blocking_issues

VERSION = "review-1"


def validate_duration(actual_seconds, target_seconds):
    """Allow natural pacing, never truncate the closing beat to fit the request."""
    if not math.isfinite(actual_seconds) or actual_seconds <= 0 or target_seconds <= 0:
        raise ValueError("ตรวจความยาววิดีโอไม่ได้")
    if abs(actual_seconds - target_seconds) > target_seconds * .1:
        raise ValueError(f"คลิปยาว {actual_seconds:.1f} วินาที ต่างจากเป้าหมาย {target_seconds} วินาทีเกิน 10% "
                         "กรุณาปรับความยาวบทก่อนเผยแพร่")


def storyboard(plan, template, seconds, rhythm):
    mode = visual_mode(template)
    issues = blocking_issues(plan, mode, seconds, rhythm)
    if mode in ("Story", "Doc"):
        from visual_story import visual_issues
        issues += visual_issues(plan, mode, seconds, rhythm)
    return sorted(set(issues))


def inspect_video(plan, run, video, template, seconds, rhythm):
    """Read actual encoded frames, keeping subtitles outside the comparison."""
    from triple_bot_app.motion_toon import render as rt
    mode = visual_mode(template)
    shots = rt.timeline(plan, run)
    report = dict(version=VERSION, template=template, mode=mode, beats=len(plan.beats),
                  sets=len({b.set for b in plan.beats}), frames=[], issues=[])
    timeline_seconds = shots[-1].t0 + shots[-1].length
    actual_seconds = rt.dur(video)
    if not math.isfinite(actual_seconds) or not actual_seconds > 0:
        raise ValueError("ไฟล์วิดีโอไม่มีความยาว")
    try:
        validate_duration(actual_seconds, seconds)
    except ValueError as exc:
        report["issues"].append(str(exc))
    report["targetSeconds"] = seconds
    # Final encoding can adjust playback speed. Sample the corresponding encoded time.
    time_scale = actual_seconds / timeline_seconds
    report["seconds"] = actual_seconds
    samples = run / "review"
    samples.mkdir(exist_ok=True)
    frames = []
    previous = None
    changes = 0
    for index, shot in enumerate(shots[:-1]):
        at = (shot.t0 + min(shot.length * .45, 1.25)) * time_scale
        output = samples / f"shot-{index:03}.jpg"
        subprocess.run([rt.FFMPEG, "-v", "error", "-y", "-ss", str(at), "-i", str(video),
                        "-frames:v", "1", "-vf", "scale=180:320", str(output)], check=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        with Image.open(output) as source:
            image = source.convert("RGB")
        frames.append(image)
        # Covers the scene and characters, excludes the high and low subtitle bands.
        centre = image.crop((15, 66, 165, 232)).resize((40, 40))
        if previous is not None and sum(ImageStat.Stat(ImageChops.difference(centre, previous)).mean) / 3 > 4:
            changes += 1
        previous = centre
        report["frames"].append(dict(at=round(at, 3), file=output.relative_to(run).as_posix()))
    if mode not in TEXT_MODES and changes < min(3, max(1, len(frames) // 4)):
        report["issues"].append("ภาพที่เรนเดอร์เปลี่ยนน้อยเกินไป ตรวจฉากและภาพแทรก")
    report["visualChanges"] = changes
    columns = min(5, max(1, len(frames)))
    sheet = Image.new("RGB", (columns * 180, ((len(frames) + columns - 1) // columns) * 320), "#181b20")
    for i, frame in enumerate(frames):
        sheet.paste(frame, (i % columns * 180, i // columns * 320))
    sheet.save(samples / "contact.jpg", quality=90)
    (samples / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    if report["issues"]:
        raise ValueError(" ".join(report["issues"]))
    return report
