"""Drive the local flat-vector cast with the episode's own sets, props and recorded audio."""
import base64
from pathlib import Path
import subprocess

import numpy as np
from playwright.sync_api import sync_playwright

from triple_bot_app.motion_toon import art, render as rt, voice

HERE = Path(__file__).resolve().parent


def encoded(path):
    return base64.b64encode(path.read_bytes()).decode("ascii")


def shot_data(shot, plan):
    beat = shot.beat
    if beat is None:
        beat_data = dict(ending=True, phrases=[dict(sub=plan.cta), dict(sub=voice.END_LINE)])
    else:
        beat_data = beat.model_dump(mode="json")
        for cue in beat_data["cues"]:
            i = cue["at"]
            start = shot.phrase_t[i]
            end = shot.phrase_t[i+1] if i+1 < len(shot.phrase_t) else shot.length
            text = beat.phrases[i].say
            offset = max(0, text.find(cue["word"])) / max(1, len(text))
            cue["time"] = start + min(offset * (end-start), max(0, end-start-.35))
        beat_data["cues"].sort(key=lambda cue: cue["time"])
    return dict(beat_data, start=shot.t0, length=shot.length, stamps=shot.phrase_t)


def render(plan, run, target, rhythm, *, mode='OpusPersonThinking'):
    shots = rt.timeline(plan, run)
    seconds = shots[-1].t0 + shots[-1].length
    track = rt.soundtrack(shots, seconds)
    frames = round(seconds * rt.FPS)
    levels = [min(1.0, float(np.std(chunk))*13) for chunk in
              np.array_split(track[:round(seconds * rt.SR)], frames)]
    payload = dict(mode=mode, shots=[shot_data(s, plan) for s in shots],
                   cast={c.id: c.gender for c in plan.cast}, rhythm=rhythm,
                   levels=levels, fps=rt.FPS, font=encoded(HERE/"Kanit-SemiBold.ttf"))
    images = {f"set_{s.id}": encoded(run/"assets"/f"set_{s.id}.png") for s in plan.sets}
    images.update({f"prop_{p.id}": encoded(run/"parts"/f"prop__{p.id}.png") for p in plan.props})
    pcm = run/"track.f32"
    pcm.write_bytes(track.tobytes())
    cmd = [rt.FFMPEG, "-y", "-v", "error", "-f", "image2pipe", "-c:v", "mjpeg",
           "-framerate", str(rt.FPS), "-i", "-", "-f", "f32le", "-ar", str(rt.SR),
           "-ac", "1", "-i", str(pcm), "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
           "-shortest", "-movflags", "+faststart", str(target)]
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=art.CHROME, headless=True, args=["--disable-gpu"])
            try:
                page = browser.new_page()
                page.context.set_offline(True)
                # Only the shipped scene code runs. Model artwork arrives as raster PNG data.
                if mode == "OpusBoxBot":
                    page.add_script_tag(content=(HERE/"opus/box-rig.js").read_text(encoding="utf8"))
                    images["paper"] = encoded(HERE/"opus/box-paper.webp")
                page.evaluate((HERE/"thinking_stage.js").read_text(encoding="utf8"), dict(payload, images=images))
                with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
                    for index in range(frames):
                        frame = page.evaluate("index => window.paint(index)", index)
                        encoder.stdin.write(base64.b64decode(frame))
                if encoder.returncode:
                    raise subprocess.CalledProcessError(encoder.returncode, cmd)
            finally:
                browser.close()
    finally:
        pcm.unlink(missing_ok=True)
