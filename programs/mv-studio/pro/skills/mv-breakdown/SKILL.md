---
name: mv-breakdown
description: Break down a music video (or any edited video) shot by shot in detail — every cut with timecodes, shot size, angle, lens feel, camera move, lighting, colour, action, lyric/section, transitions, cut-on-beat timing, plus a summary of story structure, pacing, visual language and colour script, and a "how to get this style" guide for MV Studio / ai-mv-builder. Use when the user says แกะ MV, วิเคราะห์ MV, breakdown, ดูว่า MV นี้ถ่ายยังไง, ตัดกี่ช็อต, อยากได้แบบ MV นี้, or hands over a video file as a reference. Works on a local video file.
---

# MV Breakdown (แกะ MV แบบละเอียด)

Output is for the user (Thai, casual, clear) and for MV production. For MV Studio match jobs,
deliver a complete shot-by-shot production map following PRO.md. Use new footage and the user's cast.

## Input
- A **local video file** (the user's own download/export, a file in Downloads, a project output).
- A YouTube / TikTok / Facebook reel / Instagram link: download it for analysis with exactly
  `<PY> "<MVS>/pro/tools/fetch_ref.py" "<link>" "<out_dir>/ref.mp4"` (user-approved permission rule; pinned,
  SHA-checked yt-dlp, same method as Triple Viral). Use the file for analysis only — never reuse its footage,
  audio or melody. If the download fails (private/age-gated), fall back to oEmbed title + your knowledge, labelled
  "จากความรู้ ไม่ได้ดูไฟล์จริง", and ask the user for the file.
- A Spotify link: title via oEmbed only (no video exists).

## Step 1 — measure (script, ~20–60 s for a 4-min MV)
```
<PY> "<SKILLS>/mv-breakdown/scripts/breakdown.py" <video> <out_dir>
```
(`pip install scenedetect opencv-python librosa` if missing.) Out: `shots.json` (times, duration, measured
camera move, brightness/saturation/warmth, 3-colour palette, cut-on-beat), `stats.json` (shot count, avg/median
length, BPM, % cuts on beat, cuts per 30 s, move counts), `frames/` (first/middle/last frame per shot),
`sheets/sheet_NN.jpg` (20 labelled shots each), `palette.jpg` (colour script strip).
Tuning: too many cuts (flashes/strobes split) → `--threshold 4`; missed cuts → `--threshold 2.2`.
The measured camera move is a hint (first→last frame flow) — confirm it visually. Vertical (9:16) videos get portrait
thumbnails; a video with no cut comes out as one shot.

## Step 2 — look (Claude)
Read every contact sheet. For shots that matter (hooks, chorus hits, transitions, anything unclear) open the
a/b/c frames. Fill these fields per shot (write them into `shots.json` as `"look": {...}`):
- **size**: ECU / CU / MCU / MS / MLS / WS / EWS · **angle**: eye / low / high / top-down / dutch / OTS / POV
- **lens feel**: wide (<24mm) / normal (35–50) / tele (85+), depth of field shallow/deep
- **move**: static, push-in, pull-out, pan, tilt, track/dolly, crane, orbit, handheld, FPV/drone, whip, rack focus, speed ramp
- **light**: key direction, hard/soft, practicals (candles, neon), time of day, contrast
- **subject & action**, **performance vs story** shot, **VFX** (magic, particles, CG), **transition** in (hard cut,
  match cut, flash, whip, dissolve)
- **section**: intro / verse / pre / chorus / bridge / outro (from timing + lyrics/subtitles on screen)
- For MV Studio match jobs, keep single-line text in **size, angle, lens_feel, move, light, subject_action,
  transition, blocking, location, props, wardrobe**. Record gaze, pose, gesture, direction, screen position,
  camera path and speed, light source, set layout, prop state, clothes and changes. Use "none" for absent
  elements. Compare against every source cut and update stats.json if correcting the detection.

**Never skip Step 2** — size / angle / lens / move for EVERY shot is what lets an AI remake the camera style
(skipping it once gave flat eye-level static shots the user rejected). Then write `<out_dir>/camera.md`:
1. Counts: shot sizes, angles, lenses, moves — overall and per section (verse vs chorus vs bridge differ).
2. 5–8 **signature shots** in one line each, with shot numbers: "#12 ECU face, 14mm ultra-wide 20 cm from the
   lens, low angle, fast push-in on the downbeat", "#31 top-down overhead of the formation, slow rotate".
3. A ready **"CAMERA LANGUAGE:"** paragraph (English, for the video prompt header) — e.g. "ultra-wide 14–18mm
   lenses very close to the performers, low angles looking up, top-down overheads of formations, 0.5–1 s
   extreme close-ups of hands, fast push-ins and crane-ups on the beat; almost never static eye-level medium shots."
4. Per-section recipe: "chorus = 40% low-angle ultra-wide push-ins, 25% overhead formation, 20% hand ECU …".

## Step 2b — story pass (the method the user approved on "Forsaken" — follow it exactly)
Pictures are the evidence; timed lyrics and background explain what the pictures mean. Example of the approved
output: `references/story-example-forsaken.md`.
1. **Timed lyrics** (Whisper, CPU, vocal EQ, VAD off — run in background, a few minutes):
   `<PY> "<SKILLS>/mv-breakdown/scripts/lyrics.py" <out_dir>/ref.mp4 <out_dir>/lyrics.json --lang en`
   (`--lang` = the song's language: `th` for Thai, `auto` if unsure; video or audio both work; drop non-lyric
   hallucinations).
2. **Story strips with the sung line on each shot** — big first / middle / last frames, 8 shots per image:
   `<PY> "<SKILLS>/mv-breakdown/scripts/story_strips.py" <out_dir> --lyrics <out_dir>/lyrics.json`
3. **Background** (while Whisper runs): 1–2 WebSearch queries, e.g. `"<artist> <title> music video story meaning director"`
   and `"<artist> "<title>" lyrics meaning"` → who made the MV, what the song is based on (book, film, legend), how
   the director changed it. One line only in the write-up ("ที่มา: …").
4. **Read EVERY `story/strip_NN.jpg` in order** (don't skip). Per shot, from the pictures: who (consistent names:
   ชาย / หญิง / …), where, what they DO first→last frame, expression, what changes (eyes, skin, light colour,
   objects), how it links to the previous shot. Zoom into `frames/sNNN_{a,b,c}.jpg` when unclear.
5. **Write it per act** (group shots → scenes → 4–6 acts), in this exact shape:
   ```
   ## โครงเรื่อง (ดูละเอียดด้วย story strips + เนื้อร้องตามเวลา)
   <one-line premise: who, trapped/wanting what, what happens, how it ends>
   ที่มา: <source + how the director changed it>
   - **องก์ 1 <ชื่อสั้น>** — เห็น: <event> (#7–11) · <event> (#19–25) · … · ร้อง: "<one short lyric line>" · ความหมาย (ตีความ): <what it means>
   - …
   - **จบ** — เห็น: … (#147–152) · ความหมาย: …
   ```
   Rules: every "เห็น" event carries shot numbers; "ร้อง" is ONE short quote per act (never the whole lyrics);
   meaning is always marked as interpretation; prefer "ไม่แน่ใจ" over inventing; the plot comes from what is seen —
   lyrics/background only explain it, never add events that aren't on screen.
6. Put this section into `breakdown.md` (replace the old โครงเรื่อง). In MV Studio, the story gate shows it under
   `## อ้างอิงจาก MV ต้นฉบับ (ดูละเอียดทุกช็อต + เนื้อร้องตามเวลา)` — premise line, ที่มา, the act bullets, then one
   line "ของเรา: …" listing user-requested changes. Keep the original story order and timings by default.

## Step 3 — write the breakdown
Create `<out_dir>/breakdown.md` (Thai, casual) — and if an Artifact/HTML view is wanted, build it from the same data:
1. **ภาพรวม** — length, shots, avg/median shot, BPM, % cuts on beat, ratio performance vs story, live-action vs AI/animation.
2. **โครงเรื่อง** — premise, characters/archetypes and their dynamic, story beats per song section with times.
3. **ภาษาภาพ** — shot-size mix (counts), favourite angles, lenses, signature camera moves, how pacing changes per section
   (use cuts_per_30s), transitions, VFX.
4. **แสงและสี** — palette per act (use palette.jpg), warm/cool split, brightness/saturation trend, grade description.
5. **ตารางช็อต** — every shot: # · เวลา · ยาว · ท่อน · ขนาดภาพ · มุม · กล้องเคลื่อน · แสง · เกิดอะไรขึ้น.
6. **ช็อตเด่น 5–8 ช็อต** — why they work (with the frame images).
7. **สูตรทำ MV สไตล์นี้** — concrete rules for MV Studio: cut lengths per section, shot mix, camera moves, light/colour,
   story beats and motifs. For MV Studio retain every source shot, then apply explicit user choices per role.

Show the user: a short Thai summary in chat (the numbers + 3–5 key takeaways), open `breakdown.md` and the first
contact sheet. If the user is making an MV in MV Studio, save `breakdown.md` into the job folder so the story/shots
steps use it.

## Rules
- Times must come from `shots.json` — never invent timecodes.
- Mark anything you are unsure of with "(น่าจะ)".
- Don't transcribe whole song lyrics from on-screen subtitles into the doc; quote at most a short line to locate a section.
