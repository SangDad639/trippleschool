# Song-style recipes (approved by the user)

(`<MVS>`, `<PY>`: see the top of `<MVS>/pro/PRO.md`.)

How to turn a reference song into a Suno style that actually sounds like it. Read this before writing any
reference-based style. Add a new recipe here every time the user says a take is right ("แกะได้ดี").

## THE METHOD (how versions 7–8 of Forsaken were found — the user said "ต้องแกะแบบนี้")
1. **Measure the reference** from the real file: `<PY> "<MVS>/pro/tools/song_analysis.py" analyze reference/ref.mp4 reference/song.json`.
2. **Generate a first pair** from knowledge + measured numbers (BPM, key) + the texture table below.
3. **Put the reference and EVERY take side by side** — this is the step that finds the real difference:
   `<PY> "<MVS>/pro/tools/song_analysis.py" table reference/song.json song/song_1.mp3 song/song_2.mp3 …`
   Each row: length, BPM, key/mode, brightness, onsets/s (busy vs sustained), `heavy@` (seconds until the song
   reaches full intensity), after-peak shape, and a 15-second energy sparkline `|▃▇▆▇▇█…|`.
   Read it like a mixing engineer: *when* does each take get heavy, does it stay flat or ramp, is it busier
   (more onsets/s) than the reference, is the key/tempo right.
4. **Ask the user which take is closest and what feels different** (one short chat question, with each take's
   `compare` score) before spending another round. Combine their ear with the table. Never start a new Suno
   round on your own — not even when every score is low; the user decides.
5. **Fix the specific differences, in BOTH places:**
   - the style text (texture words — e.g. "hits full intensity within 10 seconds and stays loud and dense the
     entire song, no quiet verses", "long ringing chords rather than busy riffs", restate BPM/key);
   - the **lyric section tags**, which steer arrangement strongly — e.g. `[Intro: 8-second dark piano motif,
     then full heavy band crashes in]`, `[Melodic Guitar Solo over full band]`, `[Outro: full band, final chord
     rings out]`. Remove tags that pull the wrong way (odd-meter runs, shred trades, soft breakdowns).
6. **Re-run the table** on the new takes and tell the user in plain words what moved
   ("ต้นฉบับหนักตั้งแต่ 12 วิ เวอร์ชัน 6 ต้องรอถึง 40 วิ เวอร์ชัน 7–8 หนักตั้งแต่ 5–10 วิแล้ว").
Each round costs ~12 credits; the side-by-side table + one question usually saves 2–3 blind rounds.

Forsaken table that proved it:
```
ref.wav     5.6m 107.7 BPM D min  onsets/s 1.9  heavy@12.1s  |▃▇▆▇▇▇█▇▇▇▇████████▇▇▆▁|
song_6.mp3  3.0m 161.5 BPM G min  onsets/s 3.5  heavy@40.6s  |▄▄▄▅▆▆▆▇▇▇█▆▁|   ← ramps up slowly: wrong
song_7.mp3  3.0m 107.7 BPM D min  onsets/s 3.5  heavy@10.3s  |▄▆▅▆▇▇▇▇▇███▃|   ← approved
song_8.mp3  3.0m 107.7 BPM G min  onsets/s 4.2  heavy@ 5.5s  |▄▆▆▇▇▇▇▇▇██▃|    ← approved
```

## Core lesson
**Describe the TEXTURE you measured, not the genre stereotype.** Genre words alone ("progressive metal")
pull Suno toward the cliché of that genre (busy riffs, shred, odd meters), which is usually NOT what the
reference song sounds like. Translate every measured word from `song_analysis.py` into texture language:

| Measured (song.json) | Write in the style |
|---|---|
| `dynamics_word`: อัดแน่นเท่ากันตลอด | "stays loud and dense the entire song, no quiet verses, wall of sound" |
| `dynamics_word`: เบาสุดถึงดังสุด ต่างกันมาก | "quiet intimate verses that explode into huge choruses, dramatic dynamic shifts" |
| `busy_word`: โล่ง (low onset density) | "wide sustained power chords and long ringing chords rather than busy riffs", "long legato vocal melodies with sustained notes", "lush pads under everything" |
| `busy_word`: แน่นถี่ | "busy syncopated riffs, fast picking, dense drum fills" |
| `drive_word`: สมดุล | "steady pounding drums" (not "complex fills / double-kick showcase") |
| `drive_word`: กลองหนัก ดุดัน | "driving heavy drums, relentless double kick" |
| `brightness_word`: ทุ้ม มืด | "dark low-end heavy mix, downtuned" |
| `brightness_word`: สว่าง แหลม | "bright crisp mix, shimmering highs" |
| measured BPM ≈ ½ or ⅔ of the song's known tempo | write the known tempo + "with a heavy half-time feel" (e.g. "160 BPM with a heavy half-time feel" when the meter reads ~108) |

Always also: exact key/mode ("D minor"), era, the intro shape (e.g. "short dark piano intro then the whole
band hits"), vocal type and delivery, mood words from the story, "polished big modern production".
Never artist or song names (Suno blocks them).

## Recipe 1 — Dream Theater "Forsaken" (late-2000s melodic prog-metal ballad), 2026-12-12
Measured: ~108 BPM read (song is ~160 with half-time feel), D minor, dynamics อัดแน่นเท่ากันตลอด,
density โล่ง, drive สมดุล, brightness กลาง.

❌ Batch 2 (score ~42): generic "power ballad, 84 BPM half-time, double-kick, guitar solo" — wrong tempo, too generic.
❌ Batch 3 (score ~42): "intricate unison runs, odd-meter 7/8, virtuosic shred, busy progressive drumming" —
   the genre cliché; far denser and busier than the real song.
✅ **Batch 4 → versions 7 & 8 (scores 62 / 66, user: "แกะได้ดี")** — style used:

```
melodic progressive metal, late-2000s, D minor, 160 BPM with a heavy half-time feel, short dark piano intro
then the whole band hits at full intensity and stays loud and dense the entire song, no quiet verses, wall of
sound, wide sustained downtuned guitar power chords and long ringing chords rather than busy riffs, lush
symphonic keyboard pads and string layers under everything, steady pounding drums, long legato soaring vocal
melodies with sustained notes, epic melancholic anthem, dark gothic romantic mood, emotional powerful female
lead vocal, polished big modern production
```
Why it worked: every texture phrase comes from a measurement (dense + loud throughout, sparse onsets →
sustained chords/legato, balanced drive → steady drums, half-time feel fixes the tempo), and it explicitly
says what NOT to do ("rather than busy riffs", "no quiet verses").

## Scoring notes
- `compare` score ≥ 60 with BPM 100 and key ≥ 60 matched the user's ear in recipe 1; < 45 always sounded off.
- The density sub-score is unreliable for dense mixes (all takes scored ~0–13 even the approved ones) —
  don't reject a take on density alone; trust BPM, key, energy curve and the user's ear.
