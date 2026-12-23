"""Build beat-synced HappyWan requests for the 4 parts of the song (cuts written into the prompt)."""
import json
import pathlib
import subprocess
import os
import sys

sys.path.insert(0, "work")
import kie

ROOT = pathlib.Path(__file__).resolve().parent.parent  # <project>/work/<script>
BM = json.load(open(ROOT / "work/beatmap.json"))
DOWN = BM["downbeats"]
SONG_END = 178.8
# section start (s), name, bars per cut
SECTIONS = [(0.0, "intro/verse 1", 2), (19.4, "pre-chorus", 1), (29.1, "chorus", 1), (55.0, "verse 2", 2),
            (69.6, "pre-chorus", 1), (78.4, "chorus", 1), (104.0, "bridge", 4), (118.5, "breakdown", 1),
            (128.0, "final chorus", 1), (156.0, "outro", 4)]
PARTS = [(0.0, 45.0), (45.0, 90.0), (90.0, 135.0), (135.0, SONG_END)]

YUKI = ("YUKI (adult woman, age 24, lead singer: black-to-silver-white ombre blunt bob with bangs, black-and-grey faux-fur wolf-ear headband and wolf tail, "
        "dark berry lipstick, winged eyeliner, black leather cropped corset top with buckles, studded fingerless gloves with grey fur cuffs, black tartan pleated "
        "mini skirt with studded belt and chains, fishnet tights, black thigh-high boots)")
JIN = ("JIN (tattooed delinquent: messy top-knot with blonde streaks, nose scar, oni neck tattoo, silver chain, open black gakuran with gold buttons over a black "
       "tank top, wide black trousers)")
WORLD = ("World: Ravenhold, an original rainy gothic castle academy at night — towers, stained glass, candlelit library, great hall with floating candles, "
         "cloister courtyard with a band stage, battlements. Photorealistic: real actors, real costumes, real sets, real rain, ARRI Alexa 35, anamorphic lenses, "
         "24 fps, film grain. Cold cyan moonlight for Yuki, warm ember orange for Jin. World-class cinematography.")

S = True  # singing / lip-sync shot
SHOTS = {
    0: None,  # part 1 uses work/beat_prompt.py
    1: [
        ("Handheld close-up on the courtyard stage: Yuki beltsre the one that I want' into the mic, rain flying.", S),
        ("Low angle: the drummer smashes the cymbals, water exploding off them in slow motion.", False),
        ("Over-the-shoulder from Jin in the crowd watching Yuki on stage, his jaw tight.", False),
        ("Wide crane over the stage in the storm, Yuki at the mic in a pool of cold light.", S),
        ("Extreme close-up of Yuki's lips at the mic, breath fogging in the cold.", S),
        ("Yuki kicks the mic stand, it spins, she catches it and keeps singing.", S),
        ("Slow-motion: Yuki swings her hair back at the mic, rain spraying off it in a halo of stage light.", S),
        ("Tracking shot: two adult women bandmates in black leather lean in and whisper to Yuki backstage, warning her, candlelight.", S),
        ("Insert: Jin flips a silver coin, catches it, tosses back his hair, cocky grin, ember rim light.", False),
        ("Dolly-in: Yuki scribbles 'NEVER LET YOU WIN' in a notebook in the library, then crosses it out.", S),
        ("Slow push on Jin calling her name from across the corridor; Yuki freezes, her heart skips, frost blooms on the window beside her.", False),
        ("Medium shot: Yuki sings to herself in the rain under a stone arch, conflicted.", S),
        ("Steadicam arc: Yuki back on stage, leaning into the mic.", S),
        ("Split screen-like composition: Jin on the left in orange light, Yuki on the right in cyan, both staring.", False),
        ("Handheld close-up: Yuki singsm not your princess' straight into the lens.", S),
        ("Jin steps through a curtain of rain toward her, embers hissing on his knuckles.", False),
        ("Dolly zoom on Yuki as ice crawls up the stone pillars around her.", S),
        ("Crash zoom into Yuki's eyes, a flicker of cyan light in them.", False),
        ("Great hall: Yuki and Jin circle each other on the frozen floor, frost vs fire trails following their steps.", False),
        ("Crane drop from floating candles to Yuki belting on the staircase.", S),
        ("Extreme close-up: Jin's tattooed fist ignites, sparks spray toward the lens.", False),
        ("Snorricam on Yuki storming through the hall, ice walls shattering behind her, singing.", S),
        ("Whip pan to Jin laughing as a wall of frost stops inches from his face.", False),
        ("Handheld close-up: Yuki screams the chorus into the mic, lightning behind her.", S),
        ("Top-down: the whole hall floor splits into fire on one side and ice on the other, the two of them in the middle.", False),
        ("Low angle on the stage: guitarist jumps, sparks shower down in the rain.", False),
        ("Close-up: Yuki sings straight into the lens, hair whipping.", S),
    ],
    2: [
        ("Handheld close-up: Yuki belts the chorus at the mic on the rain-soaked stage.", S),
        ("Fire vs ice duel in the great hall: Jin throws an arc of embers, Yuki blocks with a wall of frost.", False),
        ("Crane over the stage, the band in full swing, rain lit by stage lights.", S),
        ("Close-up: Jin smirks through falling sparks.", False),
        ("Yuki on top of a guitar amp, singing to the storm.", S),
        ("Slow-motion: frost and flame collide between them, a burst of steam.", False),
        ("Close-up: Yuki singsre the one that I want', eyes locked on Jin.", S),
        ("Low angle: the drummer's sticks crash down, water spraying.", False),
        ("Handheld: Yuki throws her head back, singing, lightning splits the sky.", S),
        ("BRIDGE, quiet: wide, slow — Yuki alone in the empty rainy courtyard, the stage dark, she drops a small silver crown into a puddle, ripples.", S),
        ("BRIDGE: slow dolly-in on Yuki's face in the rain, singing, vulnerable.", S),
        ("BRIDGE: sky split in two — cyan storm on one side, ember-orange sunset glow on the other — Jin and Yuki face each other under it, foreheads almost touching.", False),
        ("BREAKDOWN: extreme close-up of drumsticks clicking 'one, two, three, four', strobe lightning flash.", False),
        ("BREAKDOWN: the great hall doors blast open in a burst of wind and rain, strobe flash.", False),
        ("BREAKDOWN: Yuki snaps her eyes open, cyan glow, strobe flash.", False),
        ("BREAKDOWN: Jin's fist ignites, strobe flash.", False),
        ("BREAKDOWN: every candle in the hall reignites at once, strobe flash.", False),
        ("BREAKDOWN: Yuki grabs the mic stand and pulls it toward the lens, strobe flash.", False),
        ("FINAL CHORUS: castle battlements in a thunderstorm, Yuki and Jin back to back, she sings, explosive.", S),
        ("FINAL CHORUS: a tornado of frost and embers spirals around the two of them on the battlements.", False),
        ("FINAL CHORUS: handheld close-up, Yuki screams the chorus into the lens, rain and sparks.", S),
        ("FINAL CHORUS: top-down drone rising fast over the battlements, lightning.", S),
        ("FINAL CHORUS: Jin laughs into the storm, embers swirling around his tattoos.", False),
        ("FINAL CHORUS: Yuki on stage, crowd of rockers moshing in the rain below.", S),
    ],
    3: [
        ("FINAL CHORUS: Yuki on the stage edge beltingm the ice queen, babe, and I'm burning tonight', fire and frost behind her.", S),
        ("Crowd of rockers moshing in the rain, slow motion splashes.", False),
        ("Close-up: Yuki screams into the mic, fist raised.", S),
        ("Jin leaps onto the stage beside her, embers trailing.", False),
        ("Wide: the whole courtyard ablaze with cyan and orange light, band at full power.", S),
        ("Extreme close-up: Yuki's lips at the mic, singing.", S),
        ("The guitarist and drummer hit the final accents, sparks raining.", False),
        ("Handheld: Yuki and Jin sing the last chorus line face to face, grinning.", S),
        ("Crane rising over the castle as fire and ice erupt into the sky like fireworks.", False),
        ("Close-up: Yuki singsre the only one that I want' straight into the lens.", S),
        ("Slow-motion: Yuki throws the mic stand down, water splashes.", False),
        ("Top-down: Yuki and Jin standing in the middle of a frozen-burning circle.", False),
        ("Close-up: Yuki holds the last note, eyes closed, lightning flash.", S),
        ("Wide: the storm suddenly stops, silence, smoke and steam drifting across the courtyard.", False),
        ("OUTRO: Yuki walks away from Jin in the wet courtyard, glances back and says with a smirk 'I don't love you...'", S),
        ("OUTRO: close-up, she adds 'not even a little', then turns away; Jin laughs and shakes his head.", S),
        ("OUTRO: dawn breaks over the castle, rain easing, the two silhouettes on the battlements, guitar feedback ringing.", False),
        ("OUTRO: final wide shot of the castle at dawn, her silver crown glinting in a puddle, cut to black.", False),
    ],
}


def snap(t):
    return min(d for d in DOWN if d >= t - 0.5)


def bounds_for(t0, t1):
    marks = {t0, t1}
    for i, (start, _, bars) in enumerate(SECTIONS):
        end = SECTIONS[i + 1][0] if i + 1 < len(SECTIONS) else SONG_END
        if end <= t0 or start >= t1:
            continue
        s = snap(start) if start > 0 else 0.0
        e = snap(end) if i + 1 < len(SECTIONS) else SONG_END
        sec_downs = [d for d in DOWN if s <= d < e]
        marks.update(d for d in sec_downs[::bars] if t0 < d < t1)
        if t0 < s < t1:
            marks.add(s)
    b = sorted(round(m, 2) for m in marks)
    return [x for i, x in enumerate(b) if i in (0, len(b) - 1) or (x - b[i - 1] > 0.6 and b[-1] - x > 0.6)]


def section_at(t):
    name = SECTIONS[0][1]
    for start, nm, _ in SECTIONS:
        if snap(start) - 0.01 <= t if start > 0 else True:
            name = nm
    return name


def build(idx):
    t0, t1 = PARTS[idx]
    b = bounds_for(t0, t1)
    n = len(b) - 1
    pool = SHOTS[idx]
    if n > len(pool):
        raise SystemExit(f"part {idx + 1}: {n} slots > {len(pool)} shots")
    pool = pool[:n - 1] + [pool[-1]]
    lines = [f"[{a - t0:.2f}-{z - t0:.2f}s] Shot {k + 1} ({section_at(a)}): {c}{' Lip-sync to Audio1.' if sing else ''}"
             for k, ((a, z), (c, sing)) in enumerate(zip(zip(b, b[1:]), pool))]
    dur = t1 - t0
    head = (f"A {dur:.0f}-second live-action pop-punk rock music video segment with {n} shots. HARD CUT exactly at each timestamp below — every cut lands on a "
            f"drum downbeat of Audio1 (152 BPM). Cut speed follows the song: verses two bars per shot, pre-chorus and chorus one bar per shot, bridge long and slow, "
            f"breakdown one bar per shot with strobe lightning on every beat. No dissolves.\nImage1 is {YUKI}. Image2 is {JIN}. Keep both faces and outfits identical "
            f"to the reference photos in every shot. Yuki sings the lyrics of Audio1 with accurate lip-sync whenever she is singing on screen.\n{WORLD}\n")
    return head + "\n".join(lines), n


def main():
    sheet_yuki = kie.upload(ROOT / "design/img/jp/sheet_heroine_rock_v3.jpg")
    sheet_jin = kie.upload(ROOT / "design/img/jp/sheet_hero.jpg")
    for idx, (t0, t1) in enumerate(PARTS):
        if idx == 0:
            prompt = (ROOT / "work/prompt_beat_0-45.txt").read_text(encoding="utf-8")
        else:
            prompt, n = build(idx)
            (ROOT / f"work/prompt_beat_part{idx + 1}.txt").write_text(prompt, encoding="utf-8")
            print(f"part {idx + 1}: {n} shots")
        audio = ROOT / f"audio/part{idx + 1}_beat.mp3"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0}", "-t", f"{t1 - t0:.3f}", "-i", str(ROOT / "audio/song.mp3"),
                        "-c:a", "libmp3lame", "-b:a", "192k", str(audio)], check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        body = {"model": "happywan/video", "input": {
            "prompt": prompt, "reference_image_urls": [sheet_yuki, sheet_jin], "reference_audio_urls": [kie.upload(audio)],
            "reference_task_type": "reference", "resolution": "480P", "aspect_ratio": "16:9",
            "duration": min(45, round(t1 - t0 + 0.4)), "audio": True}}
        (ROOT / f"req/hw_beat_part{idx + 1}.json").write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
