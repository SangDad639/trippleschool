---
name: ai-mv-builder
description: Build a full AI music video (MV) for a Suno song with photoreal original characters, beat-synced fast cuts, lip-sync prompts, teal-orange colour grade and burned-in subtitles — using KIE.ai (Nano Banana 3 / GPT Image 2.6 for stills, HappyWan for video). Use when the user wants to make an MV / music video / มิวสิควิดีโอ / ทำ MV จากเพลง, character sheets or location sheets for an MV.
---

# AI MV Builder (KIE.ai + HappyWan)

The user is Thai and judges by looking. Talk Thai, short status lines, and **open every
result for them** (`explorer.exe "<folder>"`, `cmd.exe //c start "" "<file>"`). Always tell them
which file you opened and whether it is old/test material.

## Hard rules (learned the hard way)

1. **Never spend credits without an explicit go for that exact job.** Quote credits + baht first
   (1 credit = $0.005, ~34 THB/$). "Show me the pictures" ≠ "generate the video". Wait for answers.
2. **Check `py work/kie.py credit` before and after** each batch; report the balance. KIE sometimes
   charges more than `creditsConsumed` says, or another session uses the key — flag gaps.
3. Characters must be **original**. No franchise look-alikes, no real people's faces without consent.
4. **School uniform ⇒ no sexualisation** (no cleavage, bigger bust, shorter skirt). If the user wants
   "sexier", make the character a clearly **adult (24+) non-student** (e.g. rock singer) and get the
   sexiness from styling/lighting/attitude — and keep her an adult (not a student) in the MV story.
5. The user **rejected post-production re-cutting** of one clip into beat cuts — put fast,
   beat-synced cuts **into the HappyWan prompt** instead. Only concat parts afterwards.
   MV Studio (Dec 14 2026, user's request) generates one SMALL clip per sung line instead of 45 s parts —
   `<MVS>/tools/clips.py` — so a broken clip is redone alone; each clip gets only its own cast
   sheets + the location's 4-view grid + props, and every action shot locks left/right (see mv-studio skill).
6. Prefer HappyWan **without** a storyboard image as reference (user A/B-tested; looks more cinematic).
7. Local Tela (MiniMax-H3) was judged "not good" for this — use HappyWan unless asked.

## Project layout

```
<project>/
  .env                 KIE_API_KEY=...   (gitignored; never echo the key)
  audio/song.mp3       the Suno song
  design/ref/          user reference images (faces, outfits, grade reference)
  design/img/<cast>/   generated stills + composed sheets
  design/img/locations/
  req/                 every KIE request JSON (reproducible)
  output/              clips + finals
  work/                scripts (copy from this skill's scripts/)
```
Set up: copy `scripts/*.py` → `<project>/work/`, create `.env`, open it in VS Code for the user to paste
the key (`code .env`). Run everything from the project root: `py work/<script>.py`.

## Pipeline

### 1. Song (Suno)
- Write the Suno prompt (Title / Style / Exclude / tagged Lyrics). Artist names are blocked: describe
  the style ("early 2000s pop-punk, bratty female vocal, power chords, 152 BPM…").
- Ask for the **Vocals stem** too (Suno ⋯ → Download → Stems).
- `py work/transcribe.py audio/song.mp3 work/lyrics.json` — faster-whisper large-v3, **CPU int8**
  (GPU fails: cublas64_12.dll missing). Whisper misses vocals under loud guitars and hallucinates
  at the end ("Thanks for watching") — fix lines by hand from the written lyrics.
- `py work/beatmap.py` — librosa beats/downbeats → `work/beatmap.json`. Edit `SECTIONS`
  (start seconds from lyrics, section name, cut length). Snap section changes to the first downbeat
  at/after the vocal pickup.

### 2. Characters — photoreal only
AI-drawn "character sheets" come out cartoon/CG and the user hates that. Instead:
- Generate **separate real-photo shots** with Nano Banana 3 (`nano-banana-3`, 2K = 6 credits):
  front full body, side, back, close-up. Prompt as a **costume-fitting photo on a plain mid-grey
  seamless backdrop, Canon EOS R5 50mm, real skin pores, real fabric, no illustration/CGI/anime/text**.
  Use the user's face reference as `image_input`; for side/back pass the front + close-up you made.
- Compose the sheet with code (no AI redraw): `py work/compose_sheet.py out.jpg "<CJK name>" "<Thai name>" "<role>" "<R O M A N>" front side back cu`.
- Nano Banana copies references almost verbatim: good for small edits (remove a shoulder plate,
  swap clothes), useless for "restyle to realistic" or body-shape changes. GPT Image 2.6
  (`gpt-image-2-6/sunburst-image-to-image`, `input_urls`, ~15 credits) is more dramatic but CG-ish.
- Locations: one real-location photo per set (16:9, "production location-scout photo, Sony A7S III,
  practical lights, no people") → `py work/compose_locations.py`.

### 3. Video — HappyWan (`happywan/video`)
- Price: **480P 10 / 720P 20 / 1080P 40 credits per second**; 2–45 s per call. Test at 480P.
  A full 3-min song = 4 parts ≈ 1,800 credits at 480P (~300 THB), ≈ 3,600 at 720P.
- Request (see `templates/happywan_request_example.json`): `reference_task_type: "reference"`,
  `reference_image_urls: [heroine sheet, hero sheet]`, `reference_audio_urls: [song slice of that part]`,
  `resolution`, `aspect_ratio: "16:9"`, `duration`, `audio: true`. Upload files with `kie.upload`
  (temp URLs expire after 24 h — re-upload for new runs). Run parts in parallel; ~13–17 min each.
- Build prompts with `work/beat_parts.py` (edit `SECTIONS`, `SHOTS`, character text, `WORLD`), then
  `work/lipsync_prompts.py` to add lip-sync lines. Prompt structure that worked:
  1. `"A 45-second live-action pop-punk rock music video with N shots. HARD CUT exactly at each timestamp — every cut lands on a drum downbeat of Audio1 (152 BPM)…"`
  2. Image1/Image2 character descriptions + "Keep both faces and outfits identical to the reference photos in every shot."
  3. **Lip-sync block**: "Audio1 is <name>'s own lead vocal… mouth DRIVEN BY Audio1 … closed when no vocal … singing shots are face-forward close-ups."
  4. World + photoreal block (real actors/sets/rain, ARRI Alexa 35, anamorphic, film grain, cyan vs ember light).
  5. **"Neutral, natural Rec.709 colour, no stylised grade"** — we grade afterwards (do NOT ask for S-Log: AI 8-bit 480p has no real latitude; fake log just bands).
  6. One line per shot: `[a-b s] Shot k (section): camera move, lens f-stop — action. <Name> sings: "<real lyric words in that window>" — lips match Audio1 word for word.`
- Pacing that read well: verse 2 bars/shot, pre-chorus & chorus 1 bar (~1.55 s @152), bridge 4 bars,
  breakdown 1 bar + "strobe lightning on every beat", outro 4 bars. HappyWan delivered ~70 real cuts
  for 89 requested over 3 min. Half-bar (0.8 s) cuts are too fast for it.
- Lip-sync reality: HappyWan has **no real lip-sync mode** (docs silent; it ignored "mouth closed"
  in tests). Writing the actual words per shot is the best you can do inside HappyWan. True sync needs
  a separate pass (KIE "Volcengine Video-to-Video Lip Sync", 8 credits/s, with the vocals stem) — the
  user declined it once; offer only if they ask.

### 4. Finish
- `py work/finalize.py` — trims parts to exact lengths, concats, lays the **original song** over the
  whole thing, writes `lyrics.ass`. Default subtitles: **English only**, Georgia 21, bottom
  (the user removed Thai subs). Fill `LYRICS` with (start, end, en, th) from `lyrics.json`.
- Colour grade = **`templates/grade_teal_orange_muted_sharp.txt`** (user's final pick: teal shadows, warm skin/orange pop,
  saturation 0.68, lowered highlights, vignette, lanczos upscale to 1280x720 + unsharp + light grain). The older
  `grade_teal_orange.txt` is the less muted 480p version. Matches the user's "Elysium Zion" reference. Copy to `work/grade.txt`:
  `F=$(tr -d '\n' < work/grade.txt); ffmpeg -i in.mp4 -vf "$F" -c:v libx264 -crf 16 -c:a copy out.mp4`
  then burn subs on the graded file. Always A/B a few frames side by side first
  (`split[a][b];[b]$F[g];[a][g]hstack`); first try was too dark — keep faces readable.
- Grain + crf 15 makes ~750 MB for 3 min; use crf 18–20 for sharing.
- Deliver `<Title>_MV_<res>_graded_EN.mp4` + `_graded_nosub.mp4`, open them, report credits used/left.

## Cost cheat-sheet (KIE)
| Job | Credits |
|---|---|
| Nano Banana 3 still 1K / 2K / 4K | 4 / 6 / 9 |
| GPT Image 2.6 sunburst high 2K | ~12–20 |
| HappyWan per second 480P / 720P / 1080P | 10 / 20 / 40 |
| Lip-sync V2V (Volcengine) per second | 8 |
| Full 3-min MV, stills + 480P video | ~2,000 (~340 THB) |

## Scripts in this skill
`kie.py` (upload / run / credit), `transcribe.py`, `beatmap.py`, `beat_parts.py` (prompt + request
builder per part — contains the Ice Queen shot lists as a template), `lipsync_prompts.py`,
`finalize.py` (concat + song + ASS subs; contains the Ice Queen lyrics as a template),
`compose_sheet.py`, `compose_locations.py`. Templates: grade, an example HappyWan request, an example
part-1 prompt.
