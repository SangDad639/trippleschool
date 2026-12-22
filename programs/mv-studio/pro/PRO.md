# MV Studio — full edition (ตัวเต็ม)

This file exists only in the paid edition. The free skills (`mv-studio`, `ai-mv-builder`) mark steps
**[PRO]**; for each one, do the section of the same name below INSTEAD of the free version.
**Placeholders in this folder** (not filled in by the installer): `<MVS>` = the MV Studio folder that contains
this `pro/` folder; `<PY>` = its Python, `"<MVS>/.venv/Scripts/python.exe"` on Windows or
`"<MVS>/.venv/bin/python"` on macOS; `<SKILLS>` = the skills folder the mv-studio skill was loaded from.
PREPARED jobs already have the task list and song running. STARTED ref-audio covers download + both
measurements. STARTED own-audio covers the user's song and analysis. DONE analysis covers the selected
take, timed lyrics and beat map. Reuse them, verify sections, correct missing tags/lines as needed.
Reuse a precomputed clips/clips.json unless timings changed. Respect auto gates in the main skill. Don't duplicate charges, downloads, analysis, or assembly.

Task list (replaces the free one): `$S tasks song:เพลง analyze:วิเคราะห์เพลง story:เรื่องราว cast:"นักแสดง + ตัวประกอบ" scenes:"ฉาก 4 มุม" props:พร็อพ clips:"วางคลิปทีละบรรทัด" video:"วิดีโอทีละคลิป" finish:"ประกอบ เกรดสี ซับ"`.
Paths: pro tools `<MVS>/pro/tools/` (`song_analysis.py`, `stems.py`, `sheet.py`, `fetch_ref.py`), craft scripts +
templates `<MVS>/pro/craft/` (`beatmap.py`, `transcribe.py`, `finalize.py`, `compose_locations.py`,
`beat_parts.py`, `lipsync_prompts.py`, `song-style-recipes.md`, `templates/`), skill `mv-breakdown`.
Every script prints its arguments with `-h`. Long runs (stems, Whisper, demucs, Suno, ffmpeg) go through
`<PY> "<MVS>/tools/bg.py" start <name> -- …` like in the free skill.
Extra Python packages (installed by the installer for the full edition): librosa, numpy, opencv-python,
faster-whisper, demucs, soundfile.

## Reference defaults for new jobs
When `song.referenceMode=match`, use the reference workflow below regardless of the genre card.
The instructions for matching a video take priority over default story, scene count, shot count, speed,
grade and downbeat recipes. Keep the user's explicit choices, including their cast, face, wardrobe,
story changes and duration. A preselected UI style is not a reason to change the reference.
Never replace a chosen song, open another project or pay for a new take to make the picture fit.

## song — reference song ("เหมือนเพลงอ้างอิง")
For new jobs with songForm=reference, read reference/form.json after ref-audio.
Listen at possibleRepeats and recurringPhrase to verify the actual return of the melody.
Map verse, pre-chorus, hook, turnaround, bridge and ending before writing lyrics.
Scale the confirmed order to the chosen duration. Exclude dialogue, credits and
story-only time from the music plan. The default is 180s. Only lengthMode=reference
requests the full file length. Repeat each short [Chorus] in full. Preserve user lyrics.
Check the resulting takes for melodic returns and flag timing or melody drift.
Energy sections describe instrumentation and may span several verses.
`song.referenceTitle` is the song the user wants to sound like. **Measure the reference, don't guess it:**
1. Get it locally — `song.referenceFile`, or download the link with exactly
   `<PY> "<MVS>/pro/tools/fetch_ref.py" "<link>" "<MVS>/projects/<id>/reference/ref.mp4"`
   (Spotify has no file → knowledge only).
2. As soon as the reference is local, start both measurements in one background task:
   `<PY> "<MVS>/tools/bg.py" start ref-audio -- <PY> "<MVS>/pro/tools/stems.py" layers reference/ref.mp4 reference/layers.json --sections reference/song.json --analyze`
   Read recipes and draft the lyrics during measurement. Run independent visual breakdown while Suno works.
   BPM, key/mode, sections and energy go to song.json. `$S output "วิเคราะห์เพลงอ้างอิง" reference/song.json`.
   If both results already exist for this input, reuse them. Layers per section: vocals / drums / bass / other, how much they play, character (deep sub vs mid bass, sparse vs
   busy drums, dark/bright sustained pad vs plucky synth) and a ready `tag` line. Use it in step 3:
   - **Lyric section tags carry the instruments**, not just the section name — copy each measured section's
     layers into the tag at the matching place: `[Intro - 4 bars: bright high vocal only, no drums, no bass, no synths]`,
     `[Verse 1: steady snappy light drums, mid bass line, warm sustained pad]`, `[Pre-Chorus: drop to vocal only]`.
     Vocal-only breaks and "drums enter at 0:08" matter more than any genre word.
   - **Negative tags** (`--negative`): every instrument family the reference does NOT use (from layers + your
     knowledge — e.g. "acoustic guitar, electric guitar, piano, strings, brass, choir, big EDM supersaw lead"),
     plus `--style-weight 0.8`.
3. **Read `<MVS>/pro/craft/song-style-recipes.md` first** (approved recipes + the measurement→texture table; the
   Forsaken recipe is the approved template). Describe the measured TEXTURE, not the genre cliché.
   Write the Suno style = your knowledge of that song (sub-genre, era, instrumentation, vocal type/delivery,
   production, mood) **+ the measured numbers verbatim** ("108 BPM, D minor, …"), WITHOUT artist/song names
   (Suno blocks them). Mirror the measured structure in the lyric tags: same section order and lengths
   (`[Intro - 8 bars, soft]`, `[Chorus - 16 bars, explosive]` …, using `sections[].bars` and `energy_word`),
   For `lengthMode=reference`, recommend and target the full measured `reference/song.json.duration`
   rounded to the nearest second. The UI's provisional estimate (often 180) is not a cap. For
   `lengthMode=manual` use the user's seconds. For legacy jobs keep the agreed length.
   Before charging, show measured mm:ss, target, revised cost and any shortfall. Respect the project cap.
   If duration is unavailable or outside 30–480 seconds, obtain a manual target or a usable file first.
   With audio only, analyse music and explain that visual matching needs the MV. Never infer unseen shots.
4. Generate (`suno.py generate song --style "…" --title "…" --lyrics-file lyrics.txt --gender f|m --model V6
   --duration <s> --negative "…" --style-weight 0.8 --show-picks`, through `bg.py`; exit 2/3 as in the free skill).
   Offer playback immediately per the main skill. Run comparison in the background during listening. Continue
   with the user's choice immediately, even when scoring is still running. For a requested revision follow
   **THE METHOD** in `song-style-recipes.md` (side-by-side `table` of the reference and every take → ask the user
   which is closest → fix style text AND lyric section tags → re-table).
   Also score every take: `<PY> "<MVS>/pro/tools/song_analysis.py" compare reference/song.json song/song_1.mp3 song/song_2.mp3 …`
   (writes reference/compare.json: score 0–100 + the biggest differences; with reference/layers.json present it
   also splits each take and scores "เครื่องดนตรีทีละช่วง" — e.g. "กลองน้อยกว่าต้นฉบับ (26% ของเพลง)" — fix those
   exact sections' tags for the next round). Share scores when available in one message, preserving
   the open player and any selection. Do not wait for scores before exposing the tracks. **Never generate another round on your own** — not even when every score
   is low: show the takes with their scores, tell the user in plain words what differs, and ask; a new round only
   when the user asks for one (then fix the style/tags from the differences, e.g. "BPM 136 vs 108" → restate BPM +
   "half-time feel").
5. When the user says a take sounds right, append a new recipe to `song-style-recipes.md`
   (reference, measurements, winning style text verbatim, losing styles + why, scores).
Never feed the reference audio to Suno cover/upload/extend. Use new melody and lyrics or user-supplied lyrics.
If a video exists, derive the narrative from its measured shots before writing the song and story.

## song — own song (`mode:have`)
`<PY> "<MVS>/tools/fetch_song.py" <link> song/song_1.mp3` or copy `song.file`. `$S output "เพลง" song/song_1.mp3`.
Timed lyrics come from Whisper (see **analyze**).

## analyze
1. `cp song/song_N.mp3 song/song.mp3` (N = the picked take; `mode:have` → song_1).
2. Words: Suno song → `<PY> "<MVS>/tools/suno.py" lyrics song N`, then rename `song/lyrics_N.json` →
   `song/lyrics_words.json`. Not a Suno song → Whisper (through `bg.py`):
   `<PY> "<MVS>/pro/craft/transcribe.py" song/song.mp3 song/lines.json --lang <th|en|…>` — the song's language
   (job.song.language -> code: ไทย th, อังกฤษ en, ญี่ปุ่น ja, เกาหลี ko, จีน zh; Thai and Korean songs MUST pass it; `auto` only if unsure). Subtitles pick a font per line by alphabet (Korean = Malgun Gothic). faster-whisper large-v3, **CPU int8**. Whisper misses
   vocals under loud guitars and hallucinates at the end ("Thanks for watching") — fix lines from the written
   lyrics if you have them.
3. Beat map (always) with THIS song's measured BPM and THIS song's section names/starts (from the lyric tags +
   word times):
   `<PY> "<MVS>/pro/craft/beatmap.py" song/song.mp3 work/beatmap.json --bpm <measured> --sections "0=intro,12.4=verse1,31.0=chorus1,…"`
   — these names are exactly what `clips.py run . section:<name>` selects later. Put section starts on the first
   downbeat at/after the vocal pickup. A reference edit keeps the source cuts, including off-beat cuts.

## story — reference MV
For a reference MV follow every measured scene and shot in source order from the opening to the last frame.
Preserve cause and effect, reveals, repeats, choreography, performer positions and ending. Start
story.md with the reference section in EXACTLY the format of mv-breakdown Step 2b.6:
`## อ้างอิงจาก MV ต้นฉบับ (ดูละเอียดทุกช็อต + เนื้อร้องตามเวลา)` — premise line, ที่มา, the act bullets, then one
line "ของเรา: …" listing only user-requested substitutions and timing changes. Map roles to the user's cast.
Include a Thai timeline with source shot numbers and output times. Do not substitute another plot or set.
Use new footage. Keep original cast designs for any roles requiring adaptation, without logos.
Keep the source acts, roles, scale, key events and ending. Label each section with the corresponding
reference act and check every event before the story gate. Use the approved example in
`<MVS>/pro/skills/mv-breakdown/references/story-example-ours-forsaken.md` for formatting only.
**Get the reference MV as a local file:** if `song.referenceFile` is a video, use it; else if `song.reference`
is a YouTube/TikTok/Facebook/Instagram link, download it for analysis with exactly
`<PY> "<MVS>/pro/tools/fetch_ref.py" "<link>" "<MVS>/projects/<id>/reference/ref.mp4"`
(keep that exact command form — it is the user-approved permission rule).
The downloaded file is for analysis ONLY (plot + style): never use its footage, audio or melody in the MV, never feed it
to Suno. **Then run skill `mv-breakdown` on it — including Step 2 (camera.md, never skipped) and its Step 2b
story pass exactly (Whisper timed lyrics → story strips with lyric labels → 1–2 web searches for the source →
read every strip in order → per act "เห็น (#shots) · ร้อง "…" · ความหมาย (ตีความ)" + premise line + ที่มา); the
plot quality depends on it** (`<job>/reference/`; for a Thai song run its lyrics step with `--lang th`), and base
the reference section, story pacing and later the shot plan (cut lengths per section, shot-size mix, camera
moves, light/colour) on that measured breakdown instead of memory. Mention in the chat that you analysed N shots.
Add `$S output "แกะ MV อ้างอิง" reference/breakdown.md`.
If video access fails, request the source file for visual matching. Do not claim a match based on the title.

### Required for matched videos before cast, scenes, props and clips
Review each shot's beginning, middle, end and motion. Correct missed and false cuts in shots.json and stats.json.
Fill every `look` with single-line strings for `size, angle, lens_feel, move, subject_action, blocking,
light, location, props, wardrobe, transition`. Include pose, gesture, gaze, expression, movement path,
camera direction/speed/start and end framing, light direction, colour, contrast, time of day, landmarks,
prop state and hand, outfit changes and exact transition. Use "none" for genuinely absent elements.
Lens feel is wide, normal or tele. Optional lens_mm includes the mm suffix and is an estimate unless measured.
Make a scene/prop/wardrobe list keyed by source shots. Use however many distinct sets the MV shows.
For EACH role, an uploaded or selected outfit or explicit clothing description wins. Otherwise match
the corresponding source role's cut, fabric, colours, shoes, accessories and changes per shot.
Keep the face the user chose. Before spending on video, visually compare source frames and design sheets side by side for
each set and wardrobe change. Show a local comparison to the user at review, flag differences and
fix unintended mismatches before video approval. Do not send source frames to the generation service.

## scenes — 4-view locations
**Which locations: the story's SET-PIECES, one per act / key event — 4–6 of them, including the spectacle**
(example only, for Forsaken — use YOUR story's own events: drain cell with CRT wall · rooftop garden with a dead tree · sea of moonlit clouds under an
enormous full moon · golden temple roofs and neon city seen from the sky · total solar eclipse with the crown-of-
thorns mothership · dawn meadow). Sky, clouds, a city from above, the inside of a ship are locations too. Never
several rooms of one building when the reference travels, and never "no dramatic / no fantasy" in a location
prompt — dramatic light and scale are the point (still photoreal).
**Each location = ONE image generated in ONE call that already contains a 2×2 grid of four views from the same
spot** (so every object keeps its direction — a mini 3D world). Nano Banana 3, 4K (9 credits), in the job's
aspect (`style.aspect`; for 9:16 write "four equal 9:16 photos", for 1:1 "four equal square photos"):
"One single photograph sheet split into a 2x2 grid of four equal 16:9 photos of the SAME real location,
all taken from the same standing spot at eye level, 24mm lens, same moment and same lighting. Top-left:
looking forward (FRONT). Top-right: camera turned 90 degrees right (RIGHT). Bottom-left: turned 180
degrees (BACK). Bottom-right: turned 90 degrees left (LEFT). Objects at the edge of one view continue into
the neighbouring view. FRONT shows …; RIGHT shows …; BACK shows …; LEFT shows …. Production location-scout
photos, Sony A7S III, practical lights, no people, no text, no labels, thin black gutters."
Label it with code: `<PY> "<MVS>/pro/tools/sheet.py" grid raw.jpg design/locations/<loc>.jpg --title "<ชื่อฉาก>"`
and write `design/locations/<loc>.txt` = the layout in one line ("Layout: iron door FRONT, brass machine
RIGHT, chair with cables BACK, light window LEFT; wet iron floor; light comes from the window").
Look at every grid before gating.

## props
For checkpoints.propSides generate two actual opposite views of one object per
state. Reference the first view, rotate the camera 180 degrees around the object.
Keep asymmetric details on the same physical side. Never mirror a photo.
Inspect both views, especially screens, letters and stickers. Keep pairs outside
design/props and use this command instead of states below.

    <PY> "<MVS>/pro/tools/sheet.py" sides design/props/helmet.jpg left1.png right1.png left2.png right2.png --axis lr --title "หมวก" --labels "ก่อน|หลัง" --anchor "Sticker on wearer's left only in row 2. Right side blank."

Use --axis fb for front/back objects. Supply the .txt description as usual.
Specify the row and which physical side faces camera per shot. Check actual video.
Budget both views for every state before generation. Show paired sheets at scene review.

Legacy projects without checkpoints.propSides only:
Every object the story needs to look the same each time (weapon, vessel, letter, ring, a distinctive
instrument, the vehicle…): one photo each, Nano Banana 2K (6 credits), "product reference photo of <prop> on a
plain mid-grey seamless backdrop, real materials, 50mm, soft key light, no text" → `design/props/<prop>.jpg` +
`.txt` (one-line description + size). **A prop that changes** (crystal heart → black stone, clean → bloody,
whole → broken): generate state 1, then each later state with the previous one as `image_input` ("the same
object, now …"), combine with
`<PY> "<MVS>/pro/tools/sheet.py" states design/props/<prop>.jpg s1.jpg s2.jpg --labels "ก่อน|หลัง" --title "<ชื่อ>"`
and say in the .txt which state is left/right. Gate together with scenes when `checkpoints.scenes` is on.

## clips — shots, camera and lip-sync
For checkpoints.vocalTiming use song/lyrics_words.json or song/lines.json.
Choose face-forward performances spanning actual phrases. Use local [start-ends]
times including the handle and sings: "exact words". Use narrative cutaways for
fragments below 1.5s. Never fit a whole line into a shorter shot. Validate all cues before sending the entire approved batch.

**For projects without a matched MV, use the gold standard for the FORMAT (user-approved "โครตดี"; copy its shape, pacing and plain wording — never its content into another song): `<MVS>/pro/craft/templates/prompt_part_gold_forsaken.txt` (intro +
verse) and `prompt_part_gold_forsaken_chorus.txt` (chorus). Read both before writing any clip and write in the
same shape: short plain shot lines, one clear action each, the story's big events shown literally.**
Use `work/beatmap.json` (with sections) from analyze. For `style.videoMode=parts45` run
`<PY> "<MVS>/tools/clips.py" plan . --parts 44`. Use the full timed shot list for each long part.
For `clips` run `<PY> "<MVS>/tools/clips.py" plan .`. Without a reference use 1–3 shots per short clip.
For a video in match mode, analysis defers the plan until all looks are complete. Plan once as above.
It writes `clips/_shotmap.txt` and JSON. Clip boundaries group calls, not story beats. The whole source
timeline scales to the actual chosen audio, retaining every cut in order. A long take crossing a call
boundary continues seamlessly. If a batch needs several sets, give location as a list of approved names.
Keep within the image limit by splitting batches at existing cuts and rebuilding the map before review.
Copy each timed Shot line into its clip file exactly through the closing `):`. Keep every labelled field,
apply approved role, wardrobe and set overrides in its values, then add the actual sung words if relevant.
Use the reference transition at each timestamp. No extra cuts, downbeat snapping or automatic hard cuts.
Check rendered cuts and motion against the map shot by shot, including fast inserts, lighting and continuity.
Fix deviations locally where possible, disclose unresolved differences and get approval before paid retries.
Fill in clips.json chars, location and props. Keep one concise action per shot. Retain the source
performance and camera motion. Put sung words only on matching face-forward performance shots.
Keep the singing rule once in _header.txt. Use source transitions and lighting in that header.

### Other projects (without a matched MV)
- **`clips/_header.txt`** (once, sent with every clip — keep it ≤ ~1.5 KB, in this order, like the gold file):
  1. pacing line: "HARD CUT exactly at each timestamp below — cuts land on the beat of Audio1 (<feel>, about
     <BPM> BPM). Pacing: verses about 3 s per shot, choruses about 1.5 s per shot, solo 2–3 s. No dissolves."
  2. the singing rule ONCE: "Audio1 is <SINGER>'s own lead vocal over the band. When a shot says <SINGER> sings,
     her/his mouth is DRIVEN BY Audio1 — open on sung words, closed in gaps — and singing shots are face-forward
     close-ups or medium shots. <OTHER> never sings."
  3. "World: …" one or two sentences of the story world (the reference's spectacle included), then the photoreal
     kit: "Photorealistic live action: real actors, real sets, real rain, ARRI Alexa 35, anamorphic lenses, 24 fps,
     film grain." + a light colour script per act + "Neutral, natural Rec.709 colour, no stylised grade."
  4. ONE camera sentence ("Camera mostly locked-off or slow dolly and slow lateral track, no shaky handheld; many
     close-ups of eyes, hands and lips intercut with big wide shots.") — from `reference/camera.md`, summarised.
  Characters are described automatically from `design/cast/<name>.txt` — make those .txt full (age, hair, face
  marks, tattoos, every garment, aura) like the gold file's Image1/Image2 lines.
- **Shot line** (exactly this shape, 10–25 words of action):
  `[a-b s] Shot k (<section>): <size word> <what happens>, <light>.` e.g. `[26.01-27.52s] Shot 12 (chorus):
  Extreme close-up: Yuki's fangs at Jin's neck, she bites.` Singing shots add ONLY:
  ` <Name> sings: "<real lyric words in that window>" — lips match Audio1 word for word.`
  Story/insert/wide shots carry NO lyric, mouth, "instrumental" or "off-screen voice" text. No `ref #`, no lens mm,
  no angle labels on every line, no negatives ("no gore…") — say a camera move only when it matters ("slow push-in").
- **Pacing (seconds, not bars):** intro/verse ≈ 3 s per shot, pre-chorus 2 s, chorus ≈ 1.5 s, solo/bridge 2–3 s,
  outro ≤ 4 s, rounded to the beat map. A 45-s part has ~15–25 shots (gold: 16 in the intro part, 24–25 in chorus
  parts). Times relative to Audio1 including the lead-in handle (up to 0.3 s). `style.cut` slow = ×1.5, fast = ×0.75.
- **Singing shots:** in every sung section at least HALF the shots are the singer performing face-forward (CU/MCU),
  every sung line gets at least one; never put sung words on a wide, back-view or insert shot.
- **The story's big events go on screen literally,** one per shot, in the reference's order (bite, black veins,
  feet lift off, flying over a city, mothership beam, hands slip apart, explosion of light…). Spectacle shots are
  wides; emotion is close-ups of eyes, hands, lips.
- **Camera from the reference (guide, not a cage):** with a reference MV, `<PY> "<MVS>/pro/tools/shotmap.py" .`
  writes `clips/_shotmap.txt` — use it for the shot-size mix, the kind of moves and the rhythm of each section.
  The story beat and the singing rule decide each shot, never the map.
- **Left / right only where it matters** (a hand holding a prop, who bites which side, an exit): one clause,
  "her RIGHT hand (screen-left)" when she faces camera; seen from behind it is screen-right. `clips.py` refuses
  self-contradicting sides. Other shots: no side words.
- **`clips/_continuity.txt`** (optional, ≤ 3 short lines, ≤ 400 characters): positive facts only — who holds what,
  who stands on which side, wardrobe state. NEVER a list of things that must not happen, never anything that limits
  the story (`clips.py` refuses "no vampires/flight/blood…").
- HappyWan has **no real lip-sync mode**; the words per singing shot + the singing rule are the best inside it.
  True sync needs a separate pass (KIE "Volcengine Video-to-Video Lip Sync", 8 credits/s, with the vocals stem) —
  offer only if the user asks.
- Request example: `templates/happywan_request_example.json`. Older 45-s-part builders: `beat_parts.py`,
  `lipsync_prompts.py`.

## finish — colour grade
For a matched MV with `style.matchGrade=true`, use the shot-by-shot source palette, contrast and light
levels instead of applying a generic grade. If the user chose a grade, keep it.
`style.grade`: teal = **`<MVS>/pro/craft/templates/grade_teal_orange_muted_sharp.txt`** (teal shadows, warm
skin/orange pop, saturation 0.68, lowered highlights, vignette, Lanczos scaling + unsharp + light
grain); `grade_teal_orange.txt` is the less muted 480p version; none/warm/bw otherwise.
The template includes a fixed 1280:720 scale. Keep the assembled size for all ratios including 1080P.
`F=$(tr -d '\n' < <grade file> | sed 's/scale=1280:720/scale=iw:ih/g'); ffmpeg -i final/mv_raw.mp4 -vf "$F" -c:v libx264 -crf 18 -c:a copy final/mv_graded.mp4`
(through `bg.py`), then burn subs on the graded file (the ending fade from the free skill still applies). Always
A/B a few frames side by side first (`split[a][b];[b]$F[g];[a][g]hstack`); keep faces readable. Grain + crf 15
≈ 750 MB for 3 min; use crf 18–20.
