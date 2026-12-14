# MV Studio — full edition (ตัวเต็ม)

This file exists only in the paid edition. The free skills (`mv-studio`, `ai-mv-builder`) mark steps
**[PRO]**; for each one, do the section of the same name below INSTEAD of the free version.
Task list (replaces the free one): `$S tasks song:เพลง analyze:วิเคราะห์เพลง story:เรื่องราว cast:"นักแสดง + ตัวประกอบ" scenes:"ฉาก 4 มุม" props:พร็อพ clips:"วางคลิปทีละบรรทัด" video:"วิดีโอทีละคลิป" finish:"ประกอบ เกรดสี ซับ"`.
Video requests are built from the reference song slice: HappyWan pacing rules and old 45-s-part builders are in
`<MVS>/pro/craft/` (`beat_parts.py`, `lipsync_prompts.py`, `finalize.py`, `compose_locations.py`).
Paths: pro tools `<MVS>/pro/tools/`, craft scripts + templates `<MVS>/pro/craft/`, skill `mv-breakdown`.
Extra Python packages (installed by the installer for the full edition): librosa, numpy, opencv-python, faster-whisper.

## song — reference song ("เหมือนเพลงอ้างอิง")
`song.referenceTitle` is the song the user wants to sound like. **Measure the reference, don't guess it:**
1. Get it locally — `song.referenceFile`, or download the link with exactly
   `<PY> "<MVS>/pro/tools/fetch_ref.py" "<link>" "<MVS>/projects/<id>/reference/ref.mp4"`
   (Spotify has no file → knowledge only).
2. `<PY> "<MVS>/pro/tools/song_analysis.py" analyze reference/ref.mp4 reference/song.json` → BPM, key/mode, sections with
   times + energy, brightness, drum drive, dynamics, density, energy curve. `$S output "วิเคราะห์เพลงอ้างอิง" reference/song.json`.
3. **Read `<MVS>/pro/craft/song-style-recipes.md` first** (approved recipes + the measurement→texture table; the
   Forsaken recipe is the approved template). Describe the measured TEXTURE, not the genre cliché.
   Write the Suno style = your knowledge of that song (sub-genre, era, instrumentation, vocal type/delivery,
   production, mood) **+ the measured numbers verbatim** ("108 BPM, D minor, …"), WITHOUT artist/song names
   (Suno blocks them). Mirror the measured structure in the lyric tags: same section order and lengths
   (`[Intro - 8 bars, soft]`, `[Chorus - 16 bars, explosive]` …, using `sections[].bars` and `energy_word`),
   and set `--duration` ≈ reference length (capped by the user's length). Pass `--style-weight 0.8` if suno.py supports it.
4. Generate, then follow **THE METHOD** in `song-style-recipes.md` (side-by-side `table` of the reference and every
   take → ask the user which is closest → fix style text AND lyric section tags → re-table).
   Also score every take: `<PY> "<MVS>/pro/tools/song_analysis.py" compare reference/song.json song/song_1.mp3 song/song_2.mp3 …`
   (writes reference/compare.json: score 0–100 + the biggest differences). Put the score in the pick-gate labels
   (`"เวอร์ชัน 1 · ใกล้ต้นฉบับ 72%"`). If every take scores < 65 and budget allows, fix the style using the
   differences (e.g. "BPM 136 vs 108" → restate BPM, add "half-time feel"; wrong key → restate key) and generate
   once more BEFORE showing the gate; tell the user the scores in chat.
5. When the user says a take sounds right, append a new recipe to `song-style-recipes.md`
   (reference, measurements, winning style text verbatim, losing styles + why, scores).
Never feed the reference audio to Suno cover/upload/extend — melody and lyrics are always new. If `story` is
empty, invent one that fits the reference's mood.

## song — own song (`mode:have`)
`<PY> "<MVS>/tools/fetch_song.py" <link> song/song_1.mp3` or copy `song.file`. `$S output "เพลง" song/song_1.mp3`.
Timed lyrics come from Whisper (see **analyze**).

## analyze
- Not a Suno song: `<PY> "<MVS>/pro/craft/transcribe.py" song/song.mp3 song/lines.json` — faster-whisper large-v3,
  **CPU int8** (GPU often fails: cublas64_12.dll missing). Whisper misses vocals under loud guitars and
  hallucinates at the end ("Thanks for watching") — fix lines by hand from the written lyrics.
- Beat map (always): copy `<MVS>/pro/craft/beatmap.py` to `work/`, `<PY> work/beatmap.py` — librosa
  beats/downbeats → `work/beatmap.json`. Edit `SECTIONS` (start seconds from lyrics, section name, cut length).
  Snap section changes to the first downbeat at/after the vocal pickup. clips.py then snaps every cut to a beat.
- Vocals stem if available (Suno ⋯ → Download → Stems).

## story — reference MV
**If there is a reference song, the MV follows the reference MV's style too, not just its music** — its story
genre/premise type (e.g. vampire seduction, heist, breakup), character archetypes and their dynamic, setting
world, visual style (animation vs live action, palette, lighting, era), pacing and camera language, and its
signature mood. Start story.md with `## อ้างอิงจาก MV ต้นฉบับ` listing those points in 3–5 bullets, then build
OUR story on the same premise type and vibe with original characters, original scenes and original shots —
never a scene-by-scene remake, never its characters' names/designs/logos.
**Get the reference MV as a local file:** if `song.referenceFile` is a video, use it; else if `song.reference`
is a YouTube/TikTok/Facebook/Instagram link, download it for analysis with exactly
`<PY> "<MVS>/pro/tools/fetch_ref.py" "<link>" "<MVS>/projects/<id>/reference/ref.mp4"`.
The downloaded file is for style analysis ONLY: never use its footage, audio or melody in the MV, never feed it
to Suno. **Then run skill `mv-breakdown` on it — including its Step 2b story pass exactly (Whisper timed
lyrics → story strips with lyric labels → 1–2 web searches for the source → read every strip in order → per act
"เห็น (#shots) · ร้อง "…" · ความหมาย (ตีความ)" + premise line + ที่มา); the plot quality depends on it**
(`<job>/reference/`), and base the reference bullets, story pacing and later the shot plan (cut lengths per
section, shot-size mix, camera moves, light/colour) on that measured breakdown instead of memory. Mention in
the chat that you analysed N shots. Add `$S output "แกะ MV อ้างอิง" reference/breakdown.md`.
If you can't get the video and don't know it, say so in one line and ask the user to describe it in the chat.

## scenes — 4-view locations
**Each location = ONE image generated in ONE call that already contains a 2×2 grid of four views from the same
spot** (so every object keeps its direction — a mini 3D world). Nano Banana 3, 4K (9 credits), 16:9:
"One single photograph sheet split into a 2x2 grid of four equal 16:9 photos of the SAME real location,
all taken from the same standing spot at eye level, 24mm lens, same moment and same lighting. Top-left:
looking forward (FRONT). Top-right: camera turned 90 degrees right (RIGHT). Bottom-left: turned 180
degrees (BACK). Bottom-right: turned 90 degrees left (LEFT). Objects at the edge of one view continue into
the neighbouring view. FRONT shows …; RIGHT shows …; BACK shows …; LEFT shows …. Production location-scout
photos, Sony A7S III, practical lights, no people, no text, no labels, thin black gutters."
Label it with code: `<PY> "<MVS>/pro/tools/sheet.py" grid raw.jpg design/locations/<loc>.jpg --title "<ชื่อฉาก>"`
and write `design/locations/<loc>.txt` = the layout in one line ("Layout: iron door FRONT, brass machine
RIGHT, chair with cables BACK, light window LEFT; wet iron floor; light comes from the window").
In clip text say which grid view the camera faces ("camera faces the FRONT view: iron door behind Jin").

## props
Every object the story needs to look the same each time (weapon, vessel, letter, ring, a distinctive
instrument, the vehicle…): one photo each, Nano Banana 2K (6 credits), "product reference photo of <prop> on a
plain mid-grey seamless backdrop, real materials, 50mm, soft key light, no text" → `design/props/<prop>.jpg` +
`.txt` (one-line description + size). **A prop that changes** (crystal heart → black stone, clean → bloody,
whole → broken): generate state 1, then each later state with the previous one as `image_input` ("the same
object, now …"), combine with
`<PY> "<MVS>/pro/tools/sheet.py" states design/props/<prop>.jpg s1.jpg s2.jpg --labels "ก่อน|หลัง" --title "<ชื่อ>"`
and say in the .txt which state is left/right. Gate together with scenes when `checkpoints.scenes` is on.
In clip text say where props start and end ("the heart rests in his LEFT palm").

## clips — shots, camera and lip-sync
`<PY> "<MVS>/tools/clips.py" plan .` WITH `work/beatmap.json` → cuts snapped to beats. For every clip write
`clips/<id>.txt`: **1–3 shots** with times relative to the clip (`[0.0-2.5s] Shot 1: …`), the sung words,
camera, light. `clips/_header.txt` once: photoreal block, colour script, "Neutral, natural Rec.709 colour",
lip-sync block.
- **Beat-synced cuts live in the prompt, never in post** (post-production re-cutting looked bad). Every cut on a
  drum downbeat of Audio1: "HARD CUT exactly at each timestamp — every cut lands on a drum downbeat of Audio1
  (<BPM> BPM)". Pacing that read well: verse 2 bars/shot, pre-chorus & chorus 1 bar, bridge 4 bars, breakdown
  1 bar + "strobe lightning on every beat", outro 4 bars. HappyWan delivers ~80 % of requested cuts; half-bar
  (0.8 s) cuts are too fast for it.
- **Shot line:** `[a-b s] Shot k: camera move, lens f-stop — action, light. <Name> sings: "<real lyric words in
  that window>" — lips match Audio1 word for word.` Mix sizes per section (wide establishing → mid → close-up
  for sung lines); moves: FPV drone dive, dolly-in, Steadicam arc / backing away, slow orbit, whip pan, rack
  focus, speed ramp, low-angle; lenses 14–24mm wide f/8 for scale, 35–50mm f/2–2.8 for action, 85mm f/1.4 for
  faces; light from a named source (moonlight, lantern rim light, backlit rain, practicals, flares).
- **World + photoreal header:** real actors, real costumes, real sets, real weather, ARRI Alexa 35, anamorphic
  lenses, 24 fps, film grain; one light colour per character (e.g. cold cyan for her, warm ember for him).
  **"Neutral, natural Rec.709 colour, no stylised grade"** — we grade afterwards (do NOT ask for S-Log: AI 8-bit
  480p has no real latitude; fake log just bands).
- **Lip-sync block:** "Audio1 is <name>'s own lead vocal… mouth DRIVEN BY Audio1 … closed when no vocal …
  singing shots are face-forward close-ups." HappyWan has **no real lip-sync mode**; writing the actual words
  per shot is the best you can do inside it. True sync needs a separate pass (KIE "Volcengine Video-to-Video
  Lip Sync", 8 credits/s, with the vocals stem) — offer only if the user asks.
- Worked example: `<MVS>/pro/craft/templates/prompt_part1_example.txt`, request
  `templates/happywan_request_example.json`. Older 45-s-part builders: `beat_parts.py`, `lipsync_prompts.py`.

## finish — colour grade
`style.grade`: teal = **`<MVS>/pro/craft/templates/grade_teal_orange_muted_sharp.txt`** (teal shadows, warm
skin/orange pop, saturation 0.68, lowered highlights, vignette, lanczos upscale to 1280x720 + unsharp + light
grain); `grade_teal_orange.txt` is the less muted 480p version; none/warm/bw otherwise.
`F=$(tr -d '\n' < <grade file>); ffmpeg -i final/mv_raw.mp4 -vf "$F" -c:v libx264 -crf 18 -c:a copy final/mv_graded.mp4`
then burn subs on the graded file. Always A/B a few frames side by side first
(`split[a][b];[b]$F[g];[a][g]hstack`); keep faces readable. Grain + crf 15 ≈ 750 MB for 3 min; use crf 18–20.
