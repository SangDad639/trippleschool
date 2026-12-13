---
name: mv-studio
description: Open MV Studio and work its jobs — the wizard UI (in the user's browser) collects the inputs for a full AI music video; Claude does the work and shows every result back in the UI. Use when the user types /mv-studio, says "เปิด MV Studio", "เปิดหน้า UI", "เริ่มทำ MV", or wants to continue/fix an MV Studio job or the product itself.
---

# MV Studio

Project `<MVS>/`:
- `start.py` — local server (UI + JSON API). The KIE key lives in `<MVS>/.env` (saved by the UI).
- `ui\index.html` — wizard. It ONLY collects input and shows results.
- `tools\` — `status.py` (update the UI), `watch.py` (events from the UI), `kie.py`, `suno.py`, `fetch_song.py`.
- `projects\<id>\` — one folder per job: `job.json` (what the user chose), `status.json` (what the UI shows),
  `commands.jsonl` (buttons the user pressed). Every file you put here can be shown in the UI.

**The craft (prompts, photoreal cast, beat-synced shots, grade, subs) is in skill `ai-mv-builder` — load it
when a job starts and follow it.** This skill is only the UI ↔ Claude protocol.

## 1. Start (every time /mv-studio runs)

1. `py <MVS>/start.py` with Bash `run_in_background: true` and `timeout: 7200000`. Read its output
   for the URL: `MV Studio running at http://127.0.0.1:<port>/` (new server) or `already running at …(reused)` —
   there is only ever ONE server; an outdated one is replaced automatically. It opens the browser; give the user
   the URL in one Thai line. If the server task ends (time limit), run start.py again.
2. Arm the event watcher: Monitor, `timeout_ms: 1800000`, command
   `py -u <MVS>/tools/watch.py`, description "MV Studio jobs/commands". Re-arm when it expires
   while a job is open. Events: `JOB <id>` (new job), `CMD <id> {"gate","action","note"}` (button press).
3. Tell the user (Thai, short): fill the wizard and press ▶ เริ่มสร้าง MV; keep this Claude window open.
   If a job is already `running`/`waiting` in `projects\`, resume it (read its status.json + job.json).

## 2. When `JOB <id>` arrives

Work in `<MVS>/projects/<id>/` (cd there so `kie.py` finds the key). Copy the
`ai-mv-builder` scripts you need into `projects\<id>\work\`. Status helper:
`S="py <MVS>/tools/status.py <id>"`.

**Several jobs at once:** the newest ▶ is what the user wants — the UI shows them the job they started last.
Several `JOB` events / queued jobs → take the NEWEST. A `JOB` arriving while you work an older job: if the older
one has spent 0 credits, drop it (`py <MVS>/tools/status.py <old> error "ถูกแทนด้วยงานใหม่"`) and
start the new one without asking; if it already spent credits, ask in the NEW job's chat (`status.py <new> say …`)
— never ask in the old job's chat, the user isn't looking there. (The UI also points a queued job to the job
you are busy with.)

0. **Claim first:** `$S claim`. If it says "already claimed", another Claude session owns the job — do nothing
   (no credits, no status writes) and tell the user which session should handle it. Resuming your own job after a
   restart: the `.claimed` file exists from before — check status.json and continue only if you are sure no other
   session is working it.
1. Read `job.json`. Fields: `title, models{music,image,video,videoRes}, song{mode,…}, cast[{rank,role,name,look,sings,face,outfit}]`
   (face/outfit are URLs like `/library/uploads/x.jpg` → file `<MVS>/library/uploads/x.jpg`; `assets/…` → `ui\assets\…`),
   `scenes{mode,mood,text}, style{cut,grade,subtitles,aspect}, checkpoints{song,cast,scenes,eachVideo}, budget{capCredits}`.
2. `$S start "<title — invent a short one if empty>" "<genre · theme · res>"`, then define tasks:
   `$S tasks song:เพลง analyze:วิเคราะห์เพลง story:เรื่องราว cast:"นักแสดง + ตัวประกอบ" scenes:"ฉาก 4 มุม" props:พร็อพ clips:"วางคลิปทีละบรรทัด" video:"วิดีโอทีละคลิป" finish:"ประกอบ เกรดสี ซับ"`
   (states are kept if you re-run `tasks`).
3. Pressing ▶ in the UI = consent to spend up to `budget.capCredits`. Never exceed it; if a redo would, put up a
   gate asking first. Check `py tools/kie.py credit` before/after each paid step and log credits with
   `$S task <key> done --credits N`.

### Pipeline (mark each task `run` → `done`, `--preview <file>` for the newest image/clip)
- **song** — `mode:new`: write lyrics (language/voice/story/genre), then build the Suno style. Reference handling
  (`genre` may be "เหมือนเพลงอ้างอิง"): `song.referenceTitle` is the song the user wants to sound like.
  **Measure the reference, don't guess it:**
  1. Get it locally — `song.referenceFile`, or download the link with exactly
     `py <MVS>/tools/fetch_ref.py "<link>" "<MVS>/projects/<id>/reference/ref.mp4"`
     (Spotify has no file → knowledge only).
  2. `py tools/song_analysis.py analyze reference/ref.mp4 reference/song.json` → BPM, key/mode, sections with
     times + energy, brightness, drum drive, dynamics, density, energy curve. `$S output "วิเคราะห์เพลงอ้างอิง" reference/song.json`.
  3. **Read `references/song-style-recipes.md` first** (approved recipes + the measurement→texture table; the
     Forsaken recipe is the template the user approved). Describe the measured TEXTURE, not the genre cliché.
     Write the Suno style = your knowledge of that song (sub-genre, era, instrumentation, vocal type/delivery,
     production, mood) **+ the measured numbers verbatim** ("108 BPM, D minor, …"), WITHOUT artist/song names
     (Suno blocks them) — like the Avril-style prompt in ai-mv-builder. Mirror the measured structure in the lyric
     tags: same section order and lengths (`[Intro - 8 bars, soft]`, `[Chorus - 16 bars, explosive]` …, using
     `sections[].bars` and `energy_word`), and set `--duration` ≈ reference length (capped by the user's length).
     Pass `--style-weight 0.8` if suno.py supports it.
  4. Generate, then follow **THE METHOD** in `references/song-style-recipes.md` (side-by-side `table` of the
     reference and every take → ask the user which is closest → fix style text AND lyric section tags → re-table).
     Also score every take: `py tools/song_analysis.py compare reference/song.json song/song_1.mp3 song/song_2.mp3 …`
     (writes reference/compare.json: score 0–100 + the biggest differences). Put the score in the pick-gate labels
     (`"เวอร์ชัน 1 · ใกล้ต้นฉบับ 72%"`). If every take scores < 65 and budget allows, fix the style using the
     differences (e.g. "BPM 136 vs 108" → restate BPM, add "half-time feel"; wrong key → restate key) and generate
     once more BEFORE showing the gate; tell the user the scores in chat.
  5. When the user says a take sounds right, append a new recipe to `references/song-style-recipes.md`
     (reference, measurements, winning style text verbatim, losing styles + why, scores).
  Never feed the reference audio to Suno cover/upload/extend — melody and lyrics are always new. If `story` is
  empty, invent one that fits the reference's mood. Then `py tools/suno.py generate song --style … --title … --lyrics-file lyrics.txt --gender f|m --model V6`.
  `mode:have`: `py tools/fetch_song.py <link> song/song_1.mp3` or copy `song.file`. `$S output "เพลง" song/song_1.mp3`.
  Gate if `checkpoints.song` as a **pick gate**: `$S gate song "เลือกเพลง" "ฟังแล้วกดเลือกอันที่ชอบ" song/song_1.mp3 song/song_2.mp3 --labels "เวอร์ชัน 1|เวอร์ชัน 2" --pick`.
  The user's choice arrives as `CMD … "action":"approve","pick":N` → use song_N. `redo` here means "make MORE":
  generate new versions numbered after the existing ones (song_3, song_4 …), keep ALL old ones, and re-gate
  with every version (newest last) so the list grows. Use `--pick` the same way for any "choose one of
  several" step (cast variants, scene variants).
  **Song must END:** suno.py prints `ending=natural|cut` per take (cut = still loud in its last second — Suno
  hard-stopped it, common with `--duration`). Put "· จบไม่สุด" in the pick label of cut takes and tell the user. If
  the user picks a cut take anyway, the finish step MUST fade it (below) — never ship an MV that stops mid-music. Going back: if the user asks in chat to re-pick after
  approving, re-open the same pick gate with all versions.
- **analyze** — Suno: `py tools/suno.py lyrics song 1`; else Whisper (ai-mv-builder transcribe.py). Beat map. Vocals stem if available.
- **story** (always gated, free — no credits). **If there is a reference song, the MV follows the reference MV's
  style too, not just its music** — from what you know of that official video (by `referenceTitle`; you can't
  watch it): its story genre/premise type (e.g. vampire seduction, heist, breakup), character archetypes and
  their dynamic, setting world, visual style (animation vs live action, palette, lighting, era), pacing and
  camera language, and its signature mood. Start story.md with `## อ้างอิงจาก MV ต้นฉบับ` listing those points
  in 3–5 bullets, then build OUR story on the same premise type and vibe with original characters, original
  scenes and original shots — never a scene-by-scene remake, never its characters' names/designs/logos.
  If you don't know the video, say so in one line and ask the user to describe it in the chat.
  **Get the reference MV as a local file:** if `song.referenceFile` is a video, use it; else if `song.reference`
  is a YouTube/TikTok/Facebook/Instagram link, download it for analysis with exactly
  `py <MVS>/tools/fetch_ref.py "<link>" "<MVS>/projects/<id>/reference/ref.mp4"`
  (keep that exact command form — it is the user-approved permission rule; same yt-dlp method as Triple Viral).
  The downloaded file is for style analysis ONLY: never use its footage, audio or melody in the MV, never feed it
  to Suno. **Then run skill `mv-breakdown` on it — including its Step 2b story pass exactly (Whisper timed
  lyrics → story strips with lyric labels → 1–2 web searches for the source → read every strip in order → per act
  "เห็น (#shots) · ร้อง "…" · ความหมาย (ตีความ)" + premise line + ที่มา); the plot quality depends on it**
  (`<job>/reference/`), and base the reference bullets, story pacing and later the shot plan (cut lengths per
  section, shot-size mix, camera moves, light/colour) on that measured breakdown instead of memory. Mention in
  the chat that you analysed N shots. Add `$S output "แกะ MV อ้างอิง" reference/breakdown.md`.
  Then write `story/story.md` in casual Thai:
  `# <ชื่อเรื่อง>`, one-line logline, `## ตัวละคร` (each cast member's role in the story, look/vibe in a line),
  `## เรื่องราวตามท่อนเพลง` (bullets per song section with times from the analysis: intro / verse / chorus /
  bridge / outro → what happens, where, the emotion), `## โทนภาพ` (mood, colour, recurring visual motif).
  Short — readable in one minute. Then `$S gate story "ตรวจเรื่องราว" "อ่านแล้วโอเคไหม อยากเปลี่ยนตรงไหนพิมพ์บอกได้" --text-file story/story.md`.
  Redo notes → rewrite and re-gate. The approved story drives cast, scenes and shots. Also `$S output "เรื่องราว" story/story.md`.
- After every approve, update that task's detail to the result (e.g. `--detail "ใช้เวอร์ชัน 2"`, `"ผ่านแล้ว"`), never leave "รอคุณตรวจ".
- **cast** — photoreal per ai-mv-builder (separate fitting photos, compose sheets). Use the user's face/outfit
  images as references. **Also every extra person who appears on screen more than once** — band members
  (guitar, bass, drums, keys), friends, villains, recurring background people — gets their OWN sheet
  (front full body + close-up is enough for extras), because a person described only in text changes face
  every clip. Find them in the approved story; crowds seen only far away/blurred need no sheet.
  Save each as `design/cast/<name>.jpg` + `design/cast/<name>.txt` (one line: who + look, English, used in the
  prompt). Gate if `checkpoints.cast` (main cast and extras together, labelled). Save approved
  faces/outfits/characters into `<MVS>/library/library.json` (+ images to `library\uploads\`).
- **scenes** — `mode:auto`: design 4–6 locations from the story; `custom`: from `scenes.text`. **Each location =
  ONE image generated in ONE call that already contains a 2×2 grid of four views from the same spot** (so
  every object keeps its direction — a mini 3D world). Nano Banana 3, 4K (9 credits), 16:9:
  "One single photograph sheet split into a 2x2 grid of four equal 16:9 photos of the SAME real location,
  all taken from the same standing spot at eye level, 24mm lens, same moment and same lighting. Top-left:
  looking forward (FRONT). Top-right: camera turned 90 degrees right (RIGHT). Bottom-left: turned 180
  degrees (BACK). Bottom-right: turned 90 degrees left (LEFT). Objects at the edge of one view continue into
  the neighbouring view. FRONT shows …; RIGHT shows …; BACK shows …; LEFT shows …. Production location-scout
  photos, Sony A7S III, practical lights, no people, no text, no labels, thin black gutters."
  Label it with code: `py <MVS>/tools/sheet.py grid raw.jpg design/locations/<loc>.jpg --title "<ชื่อฉาก>"`
  and write `design/locations/<loc>.txt` = the layout in one line ("Layout: iron door FRONT, brass machine
  RIGHT, chair with cables BACK, light window LEFT; wet iron floor; light comes from the window").
  Gate if `checkpoints.scenes` (redo = regenerate that location only).
- **props** — every object the story needs to look the same each time (weapon, vessel, letter, ring, a
  distinctive instrument, the vehicle…): one photo each, Nano Banana 2K (6 credits), "product reference photo
  of <prop> on a plain mid-grey seamless backdrop, real materials, 50mm, soft key light, no text" →
  `design/props/<prop>.jpg` + `.txt` (one-line description + size). **A prop that changes** (crystal heart →
  black stone, clean → bloody, whole → broken): generate state 1, then each later state with the previous one
  as `image_input` ("the same object, now …"), combine with
  `py <MVS>/tools/sheet.py states design/props/<prop>.jpg s1.jpg s2.jpg --labels "ก่อน|หลัง" --title "<ชื่อ>"`
  and say in the .txt which state is left/right. Gate together with scenes when `checkpoints.scenes` is on.
- **clips** — the MV is generated as SMALL CLIPS, one per sung line (instrumental: every 4 bars), never
  45-second parts — a broken clip is redone alone, and clips run in parallel. Needs `song/song.mp3` (the
  picked take), `song/lyrics_words.json` (Suno words: `py tools/suno.py lyrics song N`, rename `lyrics_N.json`)
  or `song/lines.json` (Whisper lines), and `work/beatmap.json` with `sections` (ai-mv-builder beatmap.py). Then
  `py <MVS>/tools/clips.py plan .` → `clips/clips.json` (ids c01…, start/end snapped to beats).
  For EVERY clip fill in clips.json `chars` (design/cast names on screen), `location` (one design/locations
  name) and `props`, and write `clips/<id>.txt`: 1–3 shots with times relative to the clip
  (`[0.0-2.5s] Shot 1: …`), the sung words, camera, light. Write `clips/_header.txt` once (photoreal block,
  colour script, "Neutral, natural Rec.709 colour", lip-sync block). clips.py numbers the references
  (Image1…) and adds each .txt description itself — refer to people/places/props by NAME in the clip text.
  **Blocking — lock left/right in every shot with action:**
  - Who is where in the frame: "Yuki screen-left, Jin screen-right, facing each other."
  - Body sides always twice — the character's own side AND the screen side — plus a negative:
    "Yuki bites the LEFT side of Jin's neck (his left = screen-right in this shot), not the right side."
  - Hands, looks, exits, falls the same way: "raises her RIGHT hand (screen-left)", "falls to screen-left".
  - 180° rule inside a location: once A is screen-left of B, keep it until a shot explicitly moves the camera
    across. Say which grid view the camera faces ("camera faces the FRONT view: iron door behind Jin").
  - Props: where they start and end ("the heart rests in his LEFT palm").
  `$S task clips done --detail "<N> คลิป"`.
- **video** — `py <MVS>/tools/clips.py run . section:<name> --res <videoRes> --parallel 4`
  (Bash `run_in_background`; `--dry` first prints the credit estimate and refs per clip). It mirrors every
  clip's state into status.json, so the timeline under the UI preview fills in live (green done / orange
  running / red error). A failed clip doesn't stop the others — rerun only it: `clips.py run . c07`. Old takes
  stay in `clips/old/`. Go section by section in song order. If `checkpoints.eachVideo`: after each section
  `$S gate video "ตรวจท่อน <name>" "ดูทีละคลิปที่ไทม์ไลน์ ผ่านแล้วทำท่อนต่อไป หรือกดคลิปที่อยากแก้" clips/c05.mp4 clips/c06.mp4 …`
  and wait; otherwise run the whole song (`clips.py run . todo`). Then
  `py <MVS>/tools/clips.py assemble .` → `final/mv_raw.mp4` (handles trimmed, on the original song).
- **finish** — `final/mv_raw.mp4` (already on the original song) + grade (`style.grade`: teal = muted-sharp teal-orange file, none/warm/bw)
  + subtitles (`style.subtitles`) + aspect. **Ending:** if the song take is `cut` (check with
  `py -c "import sys;sys.path.insert(0,'<MVS>/tools');import suno;print(suno.ending('song/song_N.mp3'))"`),
  add `-af "afade=t=out:st=<dur-5>:d=5:curve=qsin"` and `-vf "fade=t=out:st=<dur-4>:d=4"` so music and picture end
  together; plan the last shot as a closing image. Outputs:
  `$S output "MV · มีซับ" final/mv_sub.mp4 --main`, `$S output "MV · ไม่มีซับ" final/mv_nosub.mp4`, plus song,
  sheets, .srt. Then `$S done` — the UI then shows "🎉 MV เสร็จแล้ว" with 📁 เปิดโฟลเดอร์ / ▶ ดู MV in the chat
  (the server opens the folder itself; no worker needed).

## 3. Gates and commands

- Put up a gate: `$S task <key> wait --detail "รอคุณตรวจ"` then
  `$S gate <key> "<title>" "<question>" <file> [<file>…] --labels "a|b"`. Files are relative to the project folder
  (images, mp3, mp4 all display). Then STOP and wait for a `CMD` event — do not continue on your own.
- `CMD … "action":"approve"` → `$S ungate`, mark task done, continue.
- `CMD … "action":"redo","note":"…"` → apply the note (Thai), redo only that step, re-gate with the new files.
  Quote extra credits in `$S message` if it's a paid redo.
- `CMD … "action":"redo_clip","clip":"c07","note":"…"` (pressed on the timeline) → edit only `clips/c07.txt`
  (and its chars/location/props) per the note, say the cost (seconds × rate) with `$S say`, rerun
  `clips.py run . c07`, then `clips.py assemble .` + finish again if the MV was already assembled.
- `"action":"open_folder"` → `explorer.exe "<MVS>/projects/<id>"`.
- Chat commands may carry attachments: `"files":[{"path":"D:\\…\\library\\uploads\\x.jpg","url":…,"name":…}]`
  (images, audio, video, docs the user attached or pasted). Open them from `path` (Read images to see them) and
  use them as the user intends — face/outfit/scene references, a song file, notes. Copy anything you keep using
  into the job folder.
- **`"action":"chat","note":"…"` = the user typed in the UI chat box. This is the main conversation channel —
  answer THERE, not only in the Claude window:** `$S say "<reply>"`. Reply within a minute (even a quick
  "ได้เลย เดี๋ยวจัดให้นะ" before long work, then another `say` when done). Style: casual friendly Thai like
  chatting with a friend, short (1–3 sentences), emoji OK; never show reasoning, file paths, commands, credits
  math or internal steps — just what you'll do / what changed / a question. If the message is a change request
  for the current gate, treat it like `redo` with that note; if it's a question, just answer.
  Everything you write to the user in the Claude window in Thai is ALSO mirrored into the UI chat automatically
  (the server reads this session's transcript; English/code is filtered out) — so narrate in short, casual Thai
  ("ต่อไปทำนักแสดงนะ ดูรูปหน้าอ้างอิงก่อน"), no paths/commands/credit math, and don't duplicate it with `say`.
  Run long KIE/ffmpeg work with `run_in_background` so you stay free to answer the chat while it runs.
  Write a short Thai line at each milestone (เพลงเสร็จแล้ว ลองฟังดูนะ / ภาพนักแสดงมาแล้ว …) — it shows in the UI.
  Use `say` only when you can't write to the window right now (e.g. a reply from inside a background step).
- The user may also type in the Claude window — handle it the same way.
- On any failure: `$S task <key> error --detail "<Thai reason>"`, `$S error "<Thai message>"`, tell the user in chat.

## Rules
- Never spend KIE credits outside a job the user started (▶) or beyond its cap without asking.
- Keep the user informed in chat with one short Thai line per milestone; the UI shows the detail.
- After any UI code change: headless screenshot at 1366×768 and look before saying it's done
  (`"/c/Program Files/Google/Chrome/Application/chrome.exe" --headless=new --disable-gpu --hide-scrollbars --window-size=1366,768 --virtual-time-budget=3000 --screenshot=<png> "http://127.0.0.1:<port>/#s<N>"`, wrap in `timeout 40`).
- Design decisions for the UI are in memory note `mv-studio-product` — don't re-litigate them.
- Images of real accounts shipped in `ui\assets\` must have names/emails/keys/IPs blurred.
