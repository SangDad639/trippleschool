---
name: mv-studio
description: Open MV Studio and work its jobs ("/mv-studio job <id>" = this window works that one project) — the wizard UI (in the user's browser) collects the inputs for a full AI music video; the AI agent (Claude Code, Codex/GPT, Gemini CLI / Antigravity, Grok Build, Copilot CLI, opencode …) does the work and shows every result back in the UI. Use when the user types /mv-studio, says "mv-studio", "เปิด MV Studio", "เปิดหน้า UI", "เริ่มทำ MV", or wants to continue/fix an MV Studio job or the product itself.
---

# MV Studio

Project `<MVS>/`:
- `start.py` — local server (UI + JSON API). The KIE key lives in `<MVS>/.env` (saved by the UI).
- `ui\index.html` — wizard. It ONLY collects input and shows results.
- `tools\` — `status.py` (update the UI), `watch.py` (events from the UI), `bg.py` (long jobs in the
  background), `kie.py`, `suno.py`, `fetch_song.py`, `clips.py`, `entitlement.py` (access check). More in `<MVS>/pro/tools/`.
  **Always call tools by their full path** (`<PY> "<MVS>/tools/<tool>.py" …`) — you work inside
  `projects\<id>\`, where `tools/` doesn't exist. (`$S` below is the one relative exception.)
- `projects\<id>\` — one folder per job: `job.json` (what the user chose), `status.json` (what the UI shows),
  `commands.jsonl` (buttons the user pressed / chat). Every file you put here can be shown in the UI.

**Start immediately.** On JOB without PREPARED claim first. For every JOB, read job.json and status.json together and start the first
eligible step. Read the hard rules of `ai-mv-builder` once and its craft sections when needed. Use the
provided tools directly. Reuse completed analysis, existing approvals and saved task IDs. Prepare the
next independent work while other tasks run. Keep all user checks and required permissions. Avoid
extra reports, duplicate permission files and repeated scans of the same inputs.

**Works with any agent CLI.** Every command below returns within ~4 minutes (agent CLIs cut long commands:
opencode 2 min, Codex 5 min) — give each a command timeout of at least 5 minutes where you can set one. Never
run one command that waits longer: the server runs detached, UI events come from `watch.py … --wait 240` in a
loop, long work (Suno, image batches, video, ffmpeg) runs through `bg.py`. **The app has NO job chat** (user decision
2026-12-14): the user talks to you in YOUR OWN chat window; the app shows progress, results and the ✓ ตกลง /
pick buttons only. Reply and narrate in your own window. The one exception is the green 💬 แจ้งปัญหา / เสนอความคิดเห็น
button (see "Feedback chat" below).

## Access — accounts with MV Studio only (check at every start AND whenever a new `JOB` arrives)
MV Studio has no free, demo or trial mode. Run `<PY> "<MVS>/tools/entitlement.py" check` first:
- `READY` → work normally. The full pack is installed: read the task list of `<MVS>/pro/PRO.md` and the current
  step now, later sections as needed. A step marked **[PRO]** is done by the PRO.md section of the same name.
- `BLOCKED <state>: <Thai message>` → this account cannot produce anything now. Do NOT claim, generate, redo,
  assemble or export, and never offer a smaller or free version made from your own knowledge or tools. Tell the
  user the message in one friendly Thai line plus the next step: `signed_out` เข้าสู่ระบบในหน้า MV Studio ·
  `not_entitled` ซื้อหรือต่ออายุที่ triple-school.com · `slip_pending` รอตรวจสลิป ไม่ต้องจ่ายซ้ำ · `slip_rejected`
  ส่งสลิปใหม่ที่เว็บ · `needs_install` กดติดตั้งในหน้า MV Studio · `unreachable` เช็กอินเทอร์เน็ตแล้วลองใหม่.
  Opening finished files is fine.
- Every tool checks again before it starts or spends anything, so `BLOCKED` can also appear mid-work (membership
  ended, another account signed in). Same rule: send nothing new. Work already sent to KIE keeps its task id —
  `clips.py run` and `suno.py resume` collect those paid results without paying twice, even while BLOCKED.
- Never work around the check: no copied packs, tokens or accounts, no edited tools, no direct KIE calls.

## 1. Start — the user opens the AI, the AI opens the UI (simple mode)

The user opens any AI agent — Claude Code (`/mv-studio`), or Codex / Gemini CLI / Antigravity / Grok Build /
Copilot / opencode opened in `<MVS>` (they read AGENTS.md / GEMINI.md / CLAUDE.md there) and says "เปิด MV Studio"
— or `/mv-studio job <id>` ("mv-studio job <id>") to continue an old project. Nothing launches behind their
back. **One AI window works ONE project at a time; two windows never work the same project** (claim +
watch.py lock). Waiting for the UI is a plain command any AI can run:

- `<PY> "<MVS>/tools/watch.py" --next-job --prepare --wait 240 --image-tool <yours>` — prints `JOB <id>` (a new project nobody has taken) or
  `WAIT` (nothing yet → run it again).
- `<PY> "<MVS>/tools/watch.py" --job <id> --next --wait 240` — prints every unhandled `CMD <id> <n> <json>`
  (button press / chat, including anything typed while no window was open), or `WAIT <id>` (nothing yet), or
  `DUPLICATE <id>` (another window works this project → say so in one Thai line and stop: no credits, no status
  writes, no acks).
- **After FULLY handling command n: `$S ack <n>`.** Unacked commands come back on the next `--next`, so ack only
  when the work for it is really done (a quick "ได้เลย" reply is not done).

**A. Plain `/mv-studio` / "เปิด MV Studio":**
1. `<PY> "<MVS>/start.py" --detach` — starts the server as its own process and returns with the URL:
   `MV Studio running at http://127.0.0.1:<port>/` (new) or `already running at …(reused)`. It opens the user's
   browser, unless an MV Studio page is already open. **If you can show web pages in your own window (Codex,
   Antigravity …), add `--no-browser` and open the URL there yourself** — the user must see ONE page; a second
   one popping up in their own browser confuses them. Without a built-in browser (Claude Code) leave it out. Then
   give the URL in one Thai line: "กรอกในหน้าเว็บแล้วกด ▶ ได้เลย หน้าต่างนี้จะรับงานเอง (เปิดหน้าต่างนี้ค้างไว้นะ)".
   Run it again any time the UI stops answering.
   start.py updates MV Studio itself first (Triple School account, `tools/cloud.py`). If its output contains
   `MV Studio UPDATED`, the skill files changed: read this SKILL.md, the ai-mv-builder SKILL.md and
   `<MVS>/pro/PRO.md` again and follow the new text.
   The user logs in to Triple School inside the UI (the UI asks first); never ask for their password in chat.
   Then run the access check above. `signed_out`, `needs_install` or `unreachable`: tell the user what to do in
   the page and still wait in the loop below, their ▶ is picked up once it is solved. Other BLOCKED states: tell
   them and end your turn.
2. **Declare your own image tool** (only if YOU have a built-in image generator that can save a file to a path you
   choose, confirmed by the available tool capabilities or a prior successful save; do not generate test images on startup): Codex/ChatGPT → `--image-tool
   gpt-image`, Antigravity/Gemini (Nano Banana) → `--image-tool nano-banana`, otherwise `none` (Claude: none). The UI
   then offers "ภาพผ่าน AI ของคุณ · ไม่เสียเครดิต KIE". Never claim a tool you can't use.
   A line `NOTE <state>: …` before `WAIT` means the user must do something in the page first (log in, install, get
   back online): tell them once in one Thai line, then loop again. Their ▶ is picked up by itself afterwards.
   Loop `watch.py --next-job --prepare --wait 240 --image-tool <yours>` until `JOB <id>` → §2 (skip claim for PREPARED; if a manual claim fails, someone else took it →
   loop again).
3. If the user only wants to work on the product itself (UI/code), skip the loop.
4. **One job per window.** When `--next-job` gives you a NEW job while a job you worked earlier in this window is
   unfinished, first `<PY> "<MVS>/tools/status.py" <old id> pause` (it shows "พักไว้"), then claim the new one only if not PREPARED.
   Never leave two of your jobs "running". Run every long step (clips.py run, Suno, images, ffmpeg) through
   `bg.py start/wait` — never your agent's own background terminal — so a stuck step shows in `work/bg/*.log`.
   Words for the user: "กำลังสร้างวิดีโอ/ภาพ/เพลง" — never "เรนเดอร์", "render", "task", "bg", "queue".
5. **Never end your turn while MV Studio is in use.** Agents like Codex/Gemini stop listening the moment they
   reply — then a pressed ▶ waits forever. After ANY other request (fix, update, question), go back to the
   `--next-job` / `--next` loop in the same turn. End only when the user says stop ("หยุด"). The UI shows
   "ยังไม่มี AI รอรับงาน" when no loop is running, and tells the user to type `mv-studio` to wake you.
   **Exception:** a tool printed `BLOCKED <state>`. `signed_out`, `needs_install`, `unreachable`: tell the user what
   to do in the page and go back to the loop. Any other state (`not_entitled`, `slip_pending`, `slip_rejected`): tell
   the user, end your turn; they type `mv-studio` again after.

**B. `/mv-studio job <id>` (continue a project):** `<PY> "<MVS>/start.py" --detach --no-browser`, claim
(§2 step 0 — "claimed (resumed)" is normal when the old window is gone), read status.json + job.json, then
`watch.py --job <id> --next --wait 0` once to collect pending messages and continue immediately.

**While working a project:**
- Between steps check `watch.py --job <id> --next --wait 0` once. WAIT means continue immediately.
  This updates the heartbeat. Always keep the cursor and handle each pending command once.
- Only block for user input at an open gate. Then loop `--next --wait 240` until a command arrives.
- For a running background task use `watch.py --job <id> --next --until-bg <name> --wait 240`.
  It wakes on CMD, FEEDBACK, DONE or FAILED. Supply multiple names for parallel tasks, remove
  completed names and use `bg.py status <name>` for their logs. On WAIT, check remaining work.
  Prepare independent work first. Never wait on an unrelated background analysis after a decision.
- When the project is done (`$S done`), tell the user in one Thai line, then go back to `watch.py --next-job`
  so the next ▶ is picked up by this same window.
- Only this one project at a time. If the user asks about another project, tell them to finish/pause this one
  or open another AI window and type `/mv-studio job <that id>`.

(Windows + Claude Code only: the server can also open one Claude window per project by itself —
`<MVS>/config.json` `"auto_launch": true` — then the window starts with `/mv-studio job <id>`. Off by default.)

## 2. When `JOB <id>` arrives

Work in `<MVS>/projects/<id>/` (cd there so `kie.py` finds the key). Run `ai-mv-builder` scripts by full path
(`<PY> "<SKILLS>/ai-mv-builder/scripts/<script>.py" …`). Status helper:
`$S` below is shorthand for `<PY> ../../tools/status.py <id>` — **always type it out in full, run from the job
folder** (relative, so a space in the install path cannot break it; shell variables don't survive between
calls; and the UI finds your Claude Code session by the literal text `status.py <id> claim`).

**PREPARED** means Python did steps 0 and 2, including song run. Skip both. Read job.json and status.json
once. If STARTED ref-audio, draft lyrics while measuring. If STARTED own-audio, wait for the files.
Use --until-bg with that name. Never run the same work again. On FAILED inspect the log and existing files.
For flowEnabled and a gate with `auto`, run `watch.py --job <id> --next --wait 240` immediately.
Python consumes a matching approval, acks and starts analysis, video or assemble. Check status.json
after STARTED/WAIT/DONE. If flowStep is queued/running use --until-bg <step>. Never manually replay it.
On FAILED or CMD, inspect existing tasks and handle pending requests first. A changed plan needs a new gate.
Use the manual procedure for non-auto gates, older jobs or explicit redos only.

0. **Claim first (unless PREPARED):** `<PY> ../../tools/status.py <id> claim` (exactly this form). "claimed (resumed)" = you took
   over a project whose old window is gone — carry on. `BLOCKED` → see Access above. If it exits "already claimed by another session", do
   nothing (no credits, no status writes, no acks), tell the user in one Thai line, and go back to `--next-job`.
1. Read `job.json`. Fields: `title, models{music,image,imageId,video,videoRes}, song{mode,…}, cast[{rank,role,name,look,sings,face,outfit}]`
   (face/outfit are URLs like `/library/uploads/x.jpg` → file `<MVS>/library/uploads/x.jpg`; `assets/…` → `<MVS>/ui/assets/…`),
   `scenes{mode,mood,text}, style{cut,grade,subtitles,aspect,videoMode,output,outputSettings,picture}, checkpoints{song,cast,scenes,eachVideo}, budget{capCredits,reserveCredits}`,
   sometimes `artist`. If `style.output` is anything but `story`, or `artist` is there, read `references/editor.md` now:
   other outputs have other steps, and the artist already has faces, outfits and maybe finished sheets.
2. Unless PREPARED: `$S start "<title — invent a short one if empty>" "<genre · theme · res>"`, then define tasks:
   `$S tasks song:เพลง analyze:วิเคราะห์เพลง story:เรื่องราว cast:"นักแสดง + ตัวประกอบ" scenes:ฉาก clips:"วางคลิปทีละบรรทัด" video:"วิดีโอทีละคลิป" finish:"ประกอบ ซับ"`
   (states are kept if you re-run `tasks`). **[PRO]** PRO.md's task list adds props and grading.
3. **Budget.** Pressing ▶ = consent to spend up to `budget.capCredits` on this job (inside MV Studio this replaces
   ai-mv-builder hard rule 1 — don't ask again per step below the cap). Never go over it without a yes:
   - `clips.py run` and `suno.py generate` refuse when credits used + the estimate > cap (exit 2). Then ask in the
     UI chat "เกินงบ … ต่อไหม?" with the extra amount, and rerun with `--over-cap` only after the user approves.
   - Use the dry run for actual planned video seconds. For own songs, re-estimate after reading the actual duration,
     before buying any stills. Check the remaining budget for each batch of images including extras and retries.
   - Check `<PY> "<MVS>/tools/kie.py" credit` before/after each paid step. Log images/songs with
     `$S task <key> done --credits N`; **video credits are logged by clips.py itself** → `$S task video done`
     WITHOUT `--credits` (passing it double-counts).
   - Credits shown to the user are always "N เครดิต (~฿X)" (1 credit = $0.005, ~34 THB/$).

### Pipeline (mark each task `run` → `done`, `--preview <file>` for the newest image/clip)
- **song** — `mode:new`: write lyrics (language/voice/story/genre; `song.language` ไทย/อังกฤษ/ญี่ปุ่น/เกาหลี/จีน = write natural native lyrics in Thai / English / Japanese / Korean Hangul / Mandarin Chinese (Chinese characters, "Mandarin Chinese vocals" in the style; keep original characters in timed lyrics and check subtitle glyphs), not translations, and name the vocal language in the Suno style, e.g. "Korean vocals"), then build the Suno style from the chosen
  genre: describe it (sub-genre, era, instrumentation, vocal type, mood), never artist/song names (Suno blocks
  them). Tag every section in the lyrics (`[Verse 1]`, `[Chorus]` …).
  **[PRO]** For `song.referenceMode=match` or genre "เหมือนเพลงอ้างอิง", use PRO.md "Reference defaults for new jobs"
  and "song — reference song". Measure the full duration before generating. Honour manual length and the selected take.
  Keep supplied lyrics in their original words, language and order. Add section tags separately. If the words
  cannot fit the requested duration or 5,000 characters with tags, ask before shortening them. Plan the intro,
  hook and a complete ending within song.seconds. Select f for หญิง, m for ชาย. For คู่ omit --gender,
  label the two parts and the shared hook, and describe both voices in the style. Use the measured take length
  for the MV and tell the user if it differs from the target. Then run it in the background:
  `<PY> "<MVS>/tools/bg.py" start suno -- <PY> "<MVS>/tools/suno.py" generate song --style "…" --title "…" --lyrics-file lyrics.txt [--gender f|m] --model V6 --duration <song.seconds> --show-picks`
  and use `watch.py --job <id> --next --until-bg suno --wait 240`. Exit codes: **2** = over the budget cap →
  ask "เกินงบ … ต่อไหม?", rerun with `--over-cap` only after a yes. **3** = task created but not downloaded yet
  (timeout/network) → later run the printed `suno.py resume song <taskId>` (downloads without paying; says if the
  task is still running — then wait and resume again). **Never generate again because of a timeout.**
  **[PRO]** `mode:have` (the user's own song) → PRO.md "song — own song".
  When checkpoints.song is enabled, --show-picks opens the first song choice as soon as files are ready.
  Check status.json and pending commands before any status write. If songOffered is true on this first run, keep that gate
  and its answer. Never re-open it automatically. If songCostLogged, Python already logged the first cost. Otherwise log once.
  After DONE analysis, timed words, lines and beat map already exist. Check section tags, ending and timing then go to story. Reuse clips/clips.json.
  If the user picked while Suno finished, check flowStep BEFORE another status write or gate.
  If the gate was not opened (e.g. resume), use this manual **pick gate** when checkpoints.song is enabled: `$S gate song "เลือกเพลง" "ฟังแล้วกดเลือกอันที่ชอบ" song/song_1.mp3 song/song_2.mp3 --labels "เวอร์ชัน 1|เวอร์ชัน 2" --pick`.
  The user's choice arrives as `CMD … "action":"approve","pick":N` → use song_N. `redo` here means "make MORE":
  generate new versions numbered after the existing ones (song_3, song_4 …), keep ALL old ones, and re-gate
  with every version (newest last) so the list grows. Use `--pick` the same way for any "choose one of
  several" step (cast variants, scene variants). Never start another paid round on your own — only when the user asks.
  **Song must END:** suno.py prints `ending=natural|cut` per take (cut = still loud in its last second — Suno
  hard-stopped it, common with `--duration`). Put "· จบไม่สุด" in the pick label of cut takes and tell the user. If
  the user picks a cut take anyway, the finish step MUST fade it (below) — never ship an MV that stops mid-music.
  Going back: if the user asks in chat to re-pick after approving, re-open the same pick gate with all versions.
- **analyze** — turns the picked song into what `clips.py plan` needs (all free):
  1. `cp song/song_N.mp3 song/song.mp3` (N = the picked take).
  2. Words: `<PY> "<MVS>/tools/suno.py" lyrics song N`, then rename `song/lyrics_N.json` → `song/lyrics_words.json`.
  3. **[PRO]** Whisper for non-Suno songs + beat map → PRO.md "analyze" (without a beat map, clips follow the
     sung lines).
- **story** (always gated, free — no credits). **[PRO]** For a reference MV use PRO.md "story — reference MV"
  first. Match every shot, action, camera movement, light, set, prop, outfit and edit. Honour each user's
  explicit outfit per role first. The reference overrides generic openings, clip counts and cut recipes below.
  Without a video, build from `song.story`, lyrics and mood or invent a fitting story.
  Give the opening three seconds one clear action, object or expression that sets up the story. Return to it
  with a change in the hook and a payoff at the end. Give each chorus a new piece of action. Honour the
  user's cast roles, singers, chosen mood, locations and aspect ratio throughout.
  Then write `story/story.md` in casual Thai:
  `# <ชื่อเรื่อง>`, one-line logline, `## ตัวละคร` (each cast member's role in the story, look/vibe in a line),
  `## เรื่องราวตามท่อนเพลง` (bullets per song section with times from the analysis: intro / verse / chorus /
  bridge / outro → what happens, where, the emotion), `## โทนภาพ` (mood, colour, recurring visual motif).
  Short — readable in one minute. Then `$S gate story "ตรวจเรื่องราว" "อ่านแล้วโอเคไหม อยากเปลี่ยนตรงไหนพิมพ์บอกได้" --text-file story/story.md`.
  Redo notes → rewrite and re-gate. The approved story drives cast, scenes and shots. Also `$S output "เรื่องราว" story/story.md`.
- After every approve, update that task's detail to the result (e.g. `--detail "ใช้เวอร์ชัน 2"`, `"ผ่านแล้ว"`), never leave "รอคุณตรวจ".
- **Image model for ALL steps including PRO.** Use `models.imageId`. For older jobs read `models.image`
  (the display name). Codex = `agent-gpt-image`, Antigravity = `agent-nano-banana`. Respect the user's
  choice throughout, including GPT Image when selected. Model names in examples only describe defaults.
  With `agent-nano-banana` / `agent-gpt-image` make EVERY still
  (cast sheets, locations, props) with YOUR built-in image tool instead of `kie.py` (no KIE credits; log 0 credits),
  same prompts, aspect and references (attach the face/outfit photos if your tool accepts images). Save each to the
  exact path the step names and verify it: `<PY> -c "from PIL import Image; Image.open(r'<path>').verify()"`. If your
  tool cannot save files, can't take the face reference, or fails twice, pause. Offer to reconnect or switch,
  quote the additional credits and wait for explicit approval before using any paid replacement.
- **cast** — photoreal per ai-mv-builder: ONE 4-panel photo contact sheet per character (one Nano Banana 4K call, 9 credits) cut + labelled by `compose_sheet.py --split 4`; redo only a wrong panel. Use the user's face/outfit
  images as references. **Also every extra person who appears on screen more than once** — band members
  (guitar, bass, drums, keys), friends, villains, recurring background people — gets their OWN sheet
  (a one-shot sheet; front + close-up `--split 2` is enough for extras), because a person described only in text changes face
  every clip. Find them in the approved story; crowds seen only far away/blurred need no sheet.
  Save each as `design/cast/<name>.jpg` + `design/cast/<name>.txt` (one line: who + look, English, used in the
  prompt). Gate if `checkpoints.cast` (main cast and extras together, labelled). Save approved
  faces/outfits/characters into `<MVS>/library/library.json` (+ images to `<MVS>/library/uploads/`).
- **scenes** — `mode:auto`: use the full source location list for reference MVs, otherwise design 4–6 locations from the story. `custom`: from `scenes.text`. Every location
  ends up as `design/locations/<loc>.jpg` + `design/locations/<loc>.txt` (one line: what the place is).
  **[PRO]** 4-view grid locations → PRO.md "scenes — 4-view locations".
  Gate if `checkpoints.scenes` (redo = regenerate that location only).
- **props** — **[PRO]** → PRO.md "props".
- **clips** — **[PRO]** In match mode use PRO.md "clips — shots, camera and lip-sync" for the shot
  list, audio-relative timings and prompt format. Each clip is a batch of source shots.
  Otherwise the user picks HOW in the app (`job.style.videoMode`):
  - `parts45` (default, "ช่วงละ 45 วิ"): few LONG parts, each one HappyWan call of up to ~44 s holding many
    beat-synced shots (the tested look: continuous light and motion). `<PY> "<MVS>/tools/clips.py" plan . --parts 44`.
    Each part's text covers its actual duration in clips.json ([0.0-2.5s] Shot 1 …), cuts on the beat, the
    sung words per shot. A fix later means redoing the whole part.
  - `clips` ("ทีละท่อน"): SMALL CLIPS, one per sung line (instrumental: every few seconds) — a broken clip is redone
    alone. `<PY> "<MVS>/tools/clips.py" plan .`
  If analysis already created clips/clips.json, reuse it. Replan only if timings changed before shot design.
  Both need the **analyze** outputs (`song/song.mp3` and `song/lyrics_words.json` or `song/lines.json`) and give
  `clips/clips.json` (ids c01…; without `work/beatmap.json` cuts follow the sung lines). Everything after this
  (shot map, checks, confirm gate, all-at-once run, timeline, assemble) is the same for both.
  For EVERY clip fill in clips.json `chars` (design/cast names on screen) and `location` (one design/locations
  name), and write `clips/<id>.txt` (clips mode: ONE shot; parts45: the part's whole shot list) — who, where, what they do, the sung words, the mood. Write
  `clips/_header.txt` once: "Photorealistic live-action music video: real actors, real costumes, real places.
  Neutral, natural colour." clips.py numbers the references (Image1…) and adds each .txt description itself —
  refer to people/places by NAME in the clip text.
  **[PRO]** multi-shot beat-synced clips, props, light and lip-sync → PRO.md "clips — shots, camera and lip-sync"
  (gold-standard format: short plain shot lines; clips.py checks it).
  **Blocking — left/right only where it matters** (a hand with a prop, a bite, an exit, a fall); other shots
  carry no side words:
  - Who is where in the frame: "Yuki screen-left, Jin screen-right, facing each other."
  - One clause, own side + screen side: "Yuki bites the LEFT side of Jin's neck (screen-right)",
    "raises her RIGHT hand (screen-left)" when she faces camera.
  - 180° rule inside a location: once A is screen-left of B, keep it until a shot explicitly moves the camera
    across.
  Check each clip against the approved cast and location sheets. Match the last pose, direction of movement,
  wardrobe, props and light across joins. Keep faces and key actions inside the chosen frame. Leave space
  for captions and the right and bottom interface areas of vertical video. Avoid baked-in text.
  `$S task clips done --detail "<N> คลิป"`.
- **video** — ALL clips in ONE go, after ONE confirmation (user decision 2026-12-14):
  For a fresh plan (also a job you claimed by hand in this window), after completing required visual and prompt checks, use one command:
  `<PY> "<MVS>/tools/watch.py" --job <id> --next --wait 240 --review "<three short Thai timestamped bullets: opening, hook, close>"`.
  This does the dry run, budget check, cast/location previews and confirmation and starts listening.
  Python sends only after approval and rechecks costs and inputs. It assembles after success unless eachVideo
  requires a second approval (run watch again). When final/mv_raw.mp4 exists go to finish. Skip manual steps 1–4.
  Manual workflow for older jobs or recovery with fresh confirmation:
  1. Estimate: `<PY> "<MVS>/tools/clips.py" run . todo --res <videoRes> --dry` (prints clips, seconds, credits).
  2. Before paying for video, create the video folder and write `video/confirm.md`. Start with "# ยืนยันสร้างวิดีโอ" and
     "สร้างวิดีโอทั้งหมด <N> คลิป (<S> วินาที · <videoRes>) ประมาณ <C> เครดิต (~฿<C×0.17>) · ส่งไปสร้างพร้อมกันทั้งหมด
     ใช้เวลาราว 15–40 นาที". Include the aspect, pace, grade and subtitle choice. Add three short Thai bullets
     with song timestamps describing the opening, main hook and closing action. Show the actual approved cast
     and main location sheets in this same gate (replace example paths with real files, no new generation).
     `$S gate video "ยืนยันสร้างวิดีโอ" "กด ✓ ตกลง เพื่อเริ่มสร้างทั้งเพลง" design/cast/<lead>.jpg design/locations/<place>.jpg --labels "นักแสดง|ฉากหลัก" --text-file video/confirm.md` and wait. A note from the user instead of ✓ = change the plan first, re-estimate, re-gate.
  3. After ✓: `<PY> "<MVS>/tools/bg.py" start video -- <PY> "<MVS>/tools/clips.py" run . todo --res <videoRes>`
     (`--parallel` defaults to 0 = every clip sent at once; KIE queues what it can't start yet). Use
     `watch.py --job <id> --next --until-bg video --wait 240` until DONE or FAILED. The UI timeline fills in live
     (green done / orange making / red error). Done and running clips are skipped by default, and a clip with a
     saved task id resumes polling instead of paying again — after a crash/timeout just rerun the same command.
     Failed clips: rerun only them (`clips.py run . c07`). `--redo` regenerates done clips (old takes go to
     `clips/old/`); exit 2 = over the budget cap → ask, then `--over-cap`. Log with `$S task video done` (no
     `--credits` — clips.py logs them).
  4. If `checkpoints.eachVideo`: when all clips are done, `$S gate video "ตรวจวิดีโอ" "ดูคลิปที่ไทม์ไลน์ ตกลงแล้วประกอบเป็น MV
     · อยากแก้คลิปไหนบอกในหน้าต่าง AI"` and wait; otherwise go straight on. Then
  `<PY> "<MVS>/tools/clips.py" assemble .` → `final/mv_raw.mp4` (handles trimmed, on the original song, in the
  job's frame size).
- **finish** — `final/mv_raw.mp4` (already on the original song) + subtitles (`style.subtitles`, from the timed
  lyrics, or the files of `lyric_files.py export .` when `edit/lyrics.json` exists) + aspect. **[PRO]** grade (`style.grade`) → PRO.md "finish — colour grade".
  **Ending:** if the song take is `cut` (check with
  `<PY> -c "import sys;sys.path.insert(0,'<MVS>/tools');import suno;print(suno.ending('song/song_N.mp3'))"`),
  add `-af "afade=t=out:st=<dur-5>:d=5:curve=qsin"` and `-vf "fade=t=out:st=<dur-4>:d=4"` so music and picture end
  together. Long ffmpeg runs go through `bg.py`. Check the finished opening, a verse-to-hook transition,
  each part boundary and the last seconds. Inspect frames for identity, framing and legible subtitles, and
  check actual audio, timing and ending. If any check cannot be performed, say so. Fix assembly issues locally.
  Never buy a replacement take without approval. Keep the frame size of mv_raw through all exports.
  For ไม่ใส่, deliver only `$S output "MV · ไม่มีซับ" final/mv_nosub.mp4 --main` as the video. Otherwise use
  `$S output "MV · มีซับ" final/mv_sub.mp4 --main` in the requested language(s) and
  `$S output "MV · ไม่มีซับ" final/mv_nosub.mp4`. Register the song, sheets and any created .srt.
  Run `$S done` and check the exit code. On failure fix the reported issue before claiming success.
  On success the UI shows "🎉 MV เสร็จแล้ว" with 📁 เปิดโฟลเดอร์ / ▶ ดู MV in the chat
  (the server opens the folder itself; no worker needed).

## 3. Gates and commands

- Put up a gate: `$S task <key> wait --detail "รอคุณตรวจ"` then
  `$S gate <key> "<title>" "<question>" <file> [<file>…] --labels "a|b"`. Files are relative to the project folder
  (images, mp3, mp4 all display). Then STOP and loop `watch.py --job <id> --next --wait 240` until a `CMD` for it
  arrives — do not continue on your own.
- `CMD … "action":"approve"` → `$S ungate`, record the choice, `$S ack <n>`, then continue immediately. Mark a task done only once its work is complete.
- `CMD … "action":"redo","note":"…"` → apply the note (Thai), redo only that step, re-gate with the new files.
  Quote extra credits ("N เครดิต (~฿X)") in `$S say` if it's a paid redo.
- `CMD … "action":"redo_clip","clip":"c07","note":"…"` (pressed on the timeline) → edit only `clips/c07.txt`
  (and its chars/location/props) per the note, say the cost ("N เครดิต (~฿X)", ≈ 1.25 × clip seconds × rate) with
  `$S say`, rerun `clips.py run . c07 --redo` (without `--redo` a done clip is skipped), then `clips.py assemble .`
  + finish again if the MV was already assembled.
- `"action"` `assemble`, `reshoot`, `stills`, `captions`, `inspect` or `cover_ai` (pressed on the storyboard page) →
  read `references/editor.md` the first time and follow its table. That file also says what the owner may have changed
  by hand (cut, words, locks): read it before you change clips of a project that has an `edit/` folder.
- `"action":"open_folder"` → Windows: `explorer.exe "<MVS>/projects/<id>"` with every `/` turned into `\` (Explorer
  ignores forward-slash paths) · macOS: `open "<MVS>/projects/<id>"`.
- Chat commands may carry attachments: `"files":[{"path":"…/library/uploads/x.jpg","url":…,"name":…}]`
  (images, audio, video, docs the user attached or pasted). Open them from `path` (look at images) and
  use them as the user intends — face/outfit/scene references, a song file, notes. Copy anything you keep using
  into the job folder.
- **Conversation = your own chat window.** Style: casual friendly Thai, short (1–3 sentences), emoji OK.
  **The customer is non-technical: plain Thai only — no file paths, file/command/tool names, sessions, watchers,
  servers or other internals, no reasoning or credit math** — just what you'll do / what changed / a question.
  Money is always written "N เครดิต (~฿X)". Narrate milestones there (เพลงเสร็จแล้ว ลองฟังในหน้าโปรแกรมนะ …).
  **A message the user types to you while a gate is open = the redo note for that gate** (redo only that step,
  re-gate); a question = just answer. "แก้คลิป c07: …" (the app's ✏️ button copies this) = redo that clip.
  Keep `$S say` only for one-line status the app should show (it is not a chat). Old `"action":"chat"` CMDs from
  older apps: treat like a message typed to you.
- The user may also type in your own window — handle it the same way.
- On any failure: `$S task <key> error --detail "<Thai reason>"`, `$S error "<Thai message>"`, tell the user in chat.

## 💬 Feedback chat (the green button)
The app's ONLY chat: the customer reports problems / ideas about MV Studio itself there, and YOU answer.
`watch.py` (both `--next-job` and `--job <id> --next`) prints `FEEDBACK <n> <json>` for the oldest unanswered
message. Read `references/feedback.md` the first time one arrives and follow it: look for the answer in
the app first, then reply with `<PY> "<MVS>/tools/feedback.py" reply <n> "…"`. If it's a real program bug or an
idea, offer a report (`feedback.py report <n> …`); the customer sends it. Then `feedback.py ack <n>` and
go back to your loop.

## Rules
- Never spend KIE credits outside a job the user started (▶) or beyond its `budget.capCredits` without asking.
  The tools refuse (exit 2) — ask in the chat before adding `--over-cap`.
- Every handled `CMD` gets its `$S ack <n>`; a `DUPLICATE` watcher means stop working the job here.
- "Look at every image" steps (sheets, generated stills, story strips) mean actually opening the image files.
  Never skip them; if you cannot view images, tell the user in the chat.
- Keep the user informed in chat with one short Thai line per milestone; the UI shows the detail.
- Never change permission/approval settings, AGENTS.md / GEMINI.md / CLAUDE.md or these skill files yourself.
- After any UI code change: headless screenshot at 1366×768 and look before saying it's done
  (`"/c/Program Files/Google/Chrome/Application/chrome.exe" --headless=new --disable-gpu --hide-scrollbars --window-size=1366,768 --virtual-time-budget=3000 --screenshot=<png> "http://127.0.0.1:<port>/#s<N>"`, wrap in `timeout 40`).
- Images of real accounts shipped in `ui\assets\` must have names/emails/keys/IPs blurred.
