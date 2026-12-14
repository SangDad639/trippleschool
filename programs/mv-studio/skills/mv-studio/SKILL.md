---
name: mv-studio
description: Open MV Studio and work its jobs — the wizard UI (in the user's browser) collects the inputs for a full AI music video; the AI agent (Claude Code, Codex, Antigravity, Copilot CLI, opencode …) does the work and shows every result back in the UI. Use when the user types /mv-studio, says "เปิด MV Studio", "เปิดหน้า UI", "เริ่มทำ MV", or wants to continue/fix an MV Studio job or the product itself.
---

# MV Studio

Project `<MVS>/`:
- `start.py` — local server (UI + JSON API). The KIE key lives in `<MVS>/.env` (saved by the UI).
- `ui\index.html` — wizard. It ONLY collects input and shows results.
- `tools\` — `status.py` (update the UI), `wait_event.py` (next event from the UI), `bg.py` (long jobs in the
  background), `kie.py`, `suno.py`, `fetch_song.py`.
- `projects\<id>\` — one folder per job: `job.json` (what the user chose), `status.json` (what the UI shows),
  `commands.jsonl` (buttons the user pressed). Every file you put here can be shown in the UI.

**The craft (prompts, photoreal cast, video requests, subs) is in skill `ai-mv-builder` — load it
when a job starts and follow it.** This skill is only the UI ↔ agent protocol.

**Works with any agent CLI.** Every command below finishes within ~4 minutes (agent CLIs cut long commands:
opencode 2 min, Codex 5 min). Never run one command that waits longer: the server runs detached, UI events
come from `wait_event.py` in a loop, long work runs through `bg.py`. The user sees your replies in the UI chat
(`$S say`), whatever agent you are.

## Edition — free or full (check at every start AND whenever a new `JOB` arrives — a buyer can unlock mid-session)
- `<MVS>/pro/PRO.md` exists → **full edition (ตัวเต็ม)**: read it now. Every step below marked **[PRO]** is done
  the way the same-named section of PRO.md says, instead of the free version written here.
- Missing → **free edition (ตัวฟรี)**: do the free version of each step. The UI already locks the full-edition
  options (🔒). Do NOT add full-edition craft from your own knowledge: no beat-synced multi-shot cutting, no
  word-by-word lip-sync lines, no camera move / lens / f-stop / lighting direction, no 4-view location grids, no
  prop sheets, no colour grade, no reference song/MV analysis, no own-song upload. If the user asks for one,
  say in one friendly Thai line that it is in ตัวเต็ม (กดปุ่ม 🔒 ปลดล็อก ในหน้าโปรแกรม) and continue the free way.

## 1. Start (every time /mv-studio runs, or the user says "เปิด MV Studio")

1. `<PY> "<MVS>/start.py" --detach` — starts the server as its own process and returns within seconds with the
   URL: `MV Studio running at http://127.0.0.1:<port>/` (new) or `already running at …(reused)`. It opens the
   browser; give the user the URL in one Thai line. Run it again any time the UI stops answering.
   start.py updates MV Studio itself first (Triple School account, `tools/cloud.py`). If its output contains
   `MV Studio UPDATED`, the skill files changed: read this SKILL.md, the ai-mv-builder SKILL.md (and
   `<MVS>/pro/PRO.md` if it exists) again and follow the new text.
   The user logs in to Triple School inside the UI (the UI asks first); never ask for their password in chat.
2. **Event loop:** run `<PY> "<MVS>/tools/wait_event.py"` (returns within 4 min). It prints `JOB <id>` (new job),
   `CMD <id> {"gate","action","note"}` (button press / chat) or `NO_EVENT`. Handle what it printed, then run it
   again — keep looping while the user works in the UI (also between and during job steps, so chat gets answered).
   Claude Code may instead arm Monitor on `<PY> -u "<MVS>/tools/watch.py"` (same events, streamed).
3. Tell the user (Thai, short): fill the wizard and press ▶ เริ่มสร้าง MV; keep this AI window open.
   If a job is already `running`/`waiting` in `projects\`, resume it (read its status.json + job.json).

## 2. When `JOB <id>` arrives

Work in `<MVS>/projects/<id>/` (cd there so `kie.py` finds the key). Copy the
`ai-mv-builder` scripts you need into `projects\<id>\work\`. Status helper:
`$S` below is shorthand for `<PY> ../../tools/status.py <id>` — **always type it out in full, run from the job
folder** (relative, so a space in the install path cannot break it; shell variables don't survive between
Bash calls; and the UI finds your session by the literal text `status.py <id>` to mirror your chat).

**Several jobs at once:** the newest ▶ is what the user wants — the UI shows them the job they started last.
Several `JOB` events / queued jobs → take the NEWEST. A `JOB` arriving while you work an older job: if the older
one has spent 0 credits, drop it (`<PY> "<MVS>/tools/status.py" <old> error "ถูกแทนด้วยงานใหม่"`) and
start the new one without asking; if it already spent credits, ask in the NEW job's chat (`status.py <new> say …`)
— never ask in the old job's chat, the user isn't looking there. (The UI also points a queued job to the job
you are busy with.)

0. **Claim first:** `<PY> ../../tools/status.py <id> claim` (exactly this form — the claim records your session by it). If it says "already claimed", another Claude session owns the job — do nothing
   (no credits, no status writes) and tell the user which session should handle it. Resuming your own job after a
   restart: the `.claimed` file exists from before — check status.json and continue only if you are sure no other
   session is working it.
1. Read `job.json`. Fields: `title, models{music,image,video,videoRes}, song{mode,…}, cast[{rank,role,name,look,sings,face,outfit}]`
   (face/outfit are URLs like `/library/uploads/x.jpg` → file `<MVS>/library/uploads/x.jpg`; `assets/…` → `ui\assets\…`),
   `scenes{mode,mood,text}, style{cut,grade,subtitles,aspect}, checkpoints{song,cast,scenes,eachVideo}, budget{capCredits}`.
2. `$S start "<title — invent a short one if empty>" "<genre · theme · res>"`, then define tasks:
   `$S tasks song:เพลง analyze:วิเคราะห์เพลง story:เรื่องราว cast:"นักแสดง + ตัวประกอบ" scenes:ฉาก clips:"วางคลิปทีละบรรทัด" video:"วิดีโอทีละคลิป" finish:"ประกอบ ซับ"`
   (states are kept if you re-run `tasks`). Full edition: PRO.md's task list adds props and grading.
3. Pressing ▶ in the UI = consent to spend up to `budget.capCredits`. Never exceed it; if a redo would, put up a
   gate asking first. Check `<PY> ../../tools/kie.py credit` before/after each paid step and log credits with
   `$S task <key> done --credits N`.

### Pipeline (mark each task `run` → `done`, `--preview <file>` for the newest image/clip)
- **song** — `mode:new`: write lyrics (language/voice/story/genre), then build the Suno style from the chosen
  genre: describe it (sub-genre, era, instrumentation, vocal type, mood), never artist/song names (Suno blocks them).
  **[PRO]** `genre` "เหมือนเพลงอ้างอิง" (match a reference song) → PRO.md "song — reference song".
  Then `<PY> "<MVS>/tools/suno.py" generate song --style … --title … --lyrics-file lyrics.txt --gender f|m --model V6`.
  **[PRO]** `mode:have` (the user's own song) → PRO.md "song — own song". Free edition: Suno songs only.
  Gate if `checkpoints.song` as a **pick gate**: `$S gate song "เลือกเพลง" "ฟังแล้วกดเลือกอันที่ชอบ" song/song_1.mp3 song/song_2.mp3 --labels "เวอร์ชัน 1|เวอร์ชัน 2" --pick`.
  The user's choice arrives as `CMD … "action":"approve","pick":N` → use song_N. `redo` here means "make MORE":
  generate new versions numbered after the existing ones (song_3, song_4 …), keep ALL old ones, and re-gate
  with every version (newest last) so the list grows. Use `--pick` the same way for any "choose one of
  several" step (cast variants, scene variants).
  **Song must END:** suno.py prints `ending=natural|cut` per take (cut = still loud in its last second — Suno
  hard-stopped it, common with `--duration`). Put "· จบไม่สุด" in the pick label of cut takes and tell the user. If
  the user picks a cut take anyway, the finish step MUST fade it (below) — never ship an MV that stops mid-music. Going back: if the user asks in chat to re-pick after
  approving, re-open the same pick gate with all versions.
- **analyze** — timed lyrics from Suno: `<PY> "<MVS>/tools/suno.py" lyrics song N` → rename to `song/lyrics_words.json`.
  **[PRO]** Whisper for non-Suno songs + beat map → PRO.md "analyze". Free edition: no beat map.
- **story** (always gated, free — no credits). Build it from `song.story`, the lyrics and the mood; if empty,
  invent one that fits. **[PRO]** a reference song/MV → PRO.md "story — reference MV" (runs before writing story.md).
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
- **scenes** — `mode:auto`: design 4–6 locations from the story; `custom`: from `scenes.text`. Free edition: ONE
  real-location photo per location, Nano Banana 3, 2K (6 credits), 16:9: "production location-scout photo of
  <place>, practical lights, no people, no text" → `design/locations/<loc>.jpg` + `design/locations/<loc>.txt`
  (one line: what the place is). **[PRO]** 4-view grid locations → PRO.md "scenes — 4-view locations".
  Gate if `checkpoints.scenes` (redo = regenerate that location only).
- **props** — **[PRO]** → PRO.md "props". Free edition: no prop images; describe objects in the clip text.
- **clips** — the MV is generated as SMALL CLIPS, one per sung line (instrumental: every few seconds), never
  45-second parts — a broken clip is redone alone, and clips run in parallel. Needs `song/song.mp3` (the
  picked take) and `song/lyrics_words.json` (or `song/lines.json`). Then
  `<PY> "<MVS>/tools/clips.py" plan .` → `clips/clips.json` (ids c01…; without `work/beatmap.json` cuts follow the sung lines).
  For EVERY clip fill in clips.json `chars` (design/cast names on screen) and `location` (one design/locations
  name), and write `clips/<id>.txt`: ONE shot — who, where, what they do, the sung words, the mood. Write
  `clips/_header.txt` once: "Photorealistic live-action music video: real actors, real costumes, real places.
  Neutral, natural colour." clips.py numbers the references (Image1…) and adds each .txt description itself —
  refer to people/places by NAME in the clip text.
  **[PRO]** multi-shot beat-synced clips with camera, lens, light and lip-sync → PRO.md "clips — shots, camera and lip-sync".
  **Blocking — lock left/right in every shot with action:**
  - Who is where in the frame: "Yuki screen-left, Jin screen-right, facing each other."
  - Body sides always twice — the character's own side AND the screen side — plus a negative:
    "Yuki bites the LEFT side of Jin's neck (his left = screen-right in this shot), not the right side."
  - Hands, looks, exits, falls the same way: "raises her RIGHT hand (screen-left)", "falls to screen-left".
  - 180° rule inside a location: once A is screen-left of B, keep it until a shot explicitly moves the camera
    across.
  `$S task clips done --detail "<N> คลิป"`.
- **video** — `<PY> "<MVS>/tools/clips.py" run . section:<name> --res <videoRes> --parallel 4`
  — long: run it as `<PY> "<MVS>/tools/bg.py" start video_<section> -- <PY> "<MVS>/tools/clips.py" run . section:<name> --res <videoRes> --parallel 4`,
  then alternate `bg.py wait video_<section>` with `wait_event.py --timeout 30` (answer chat) until DONE
  (`--dry` first, directly, prints the credit estimate and refs per clip). It mirrors every
  clip's state into status.json, so the timeline under the UI preview fills in live (green done / orange
  running / red error). A failed clip doesn't stop the others — rerun only it: `clips.py run . c07`. Old takes
  stay in `clips/old/`. Go section by section in song order. If `checkpoints.eachVideo`: after each section
  `$S gate video "ตรวจท่อน <name>" "ดูทีละคลิปที่ไทม์ไลน์ ผ่านแล้วทำท่อนต่อไป หรือกดคลิปที่อยากแก้" clips/c05.mp4 clips/c06.mp4 …`
  and wait; otherwise run the whole song (`clips.py run . todo`). Then
  `<PY> "<MVS>/tools/clips.py" assemble .` → `final/mv_raw.mp4` (handles trimmed, on the original song).
- **finish** — `final/mv_raw.mp4` (already on the original song) + subtitles (`style.subtitles`, from the timed
  lyrics) + aspect. Free edition: no colour grade. **[PRO]** grade (`style.grade`) → PRO.md "finish — colour grade". **Ending:** if the song take is `cut` (check with
  `<PY> -c "import sys;sys.path.insert(0,'<MVS>/tools');import suno;print(suno.ending('song/song_N.mp3'))"`),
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
- `"action":"open_folder"` → Windows: `explorer.exe "<MVS>/projects/<id>"` with every `/` turned into `\` (Explorer
  ignores forward-slash paths) · macOS: `open "<MVS>/projects/<id>"`.
- Chat commands may carry attachments: `"files":[{"path":"D:\\…\\library\\uploads\\x.jpg","url":…,"name":…}]`
  (images, audio, video, docs the user attached or pasted). Open them from `path` (Read images to see them) and
  use them as the user intends — face/outfit/scene references, a song file, notes. Copy anything you keep using
  into the job folder.
- **`"action":"chat","note":"…"` = the user typed in the UI chat box. This is the main conversation channel —
  answer THERE:** `$S say "<reply>"`. Reply within a minute (even a quick
  "ได้เลย เดี๋ยวจัดให้นะ" before long work, then another `say` when done). Style: casual friendly Thai like
  chatting with a friend, short (1–3 sentences), emoji OK; never show reasoning, file paths, commands, credits
  math or internal steps — just what you'll do / what changed / a question. If the message is a change request
  for the current gate, treat it like `redo` with that note; if it's a question, just answer.
  **Narrate milestones with `$S say`** (เพลงเสร็จแล้ว ลองฟังดูนะ / ภาพนักแสดงมาแล้ว …) — one short Thai line each.
  (Claude Code only: Thai text you write in the Claude window is also mirrored into the UI chat automatically, so
  there you may narrate in the window instead of `say` — never both.)
  **Long work (anything that can take over ~2 min: Suno, image batches, video, ffmpeg finish) goes through
  `bg.py`:** `<PY> "<MVS>/tools/bg.py" start <name> -- <command…>`, then loop `bg.py wait <name>` and
  `wait_event.py --timeout 30` so you keep answering the chat while it runs.
- The user may also type in your own window — handle it the same way.
- On any failure: `$S task <key> error --detail "<Thai reason>"`, `$S error "<Thai message>"`, tell the user in chat.

## Rules
- Never spend KIE credits outside a job the user started (▶) or beyond its cap without asking.
- Keep the user informed in chat with one short Thai line per milestone; the UI shows the detail.
- After any UI code change: headless screenshot at 1366×768 and look before saying it's done
  (`"/c/Program Files/Google/Chrome/Application/chrome.exe" --headless=new --disable-gpu --hide-scrollbars --window-size=1366,768 --virtual-time-budget=3000 --screenshot=<png> "http://127.0.0.1:<port>/#s<N>"`, wrap in `timeout 40`).
- Design decisions for the UI are in memory note `mv-studio-product` — don't re-litigate them.
- Images of real accounts shipped in `ui\assets\` must have names/emails/keys/IPs blurred.
