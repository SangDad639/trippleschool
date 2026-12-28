---
name: ai-mv-builder
description: Build an AI music video (MV) for a Suno song with photoreal original characters using KIE.ai (Nano Banana 3 / GPT Image 2.6 for stills, HappyWan for video) — the craft used by MV Studio. Use when the user wants to make an MV / music video / มิวสิควิดีโอ / ทำ MV จากเพลง, or character / location pictures for an MV.
---

# AI MV Builder (KIE.ai + HappyWan)

The user is Thai and judges by looking. Talk Thai, short status lines, and **open every
result for them** (Windows: `explorer.exe "<folder>"`, `cmd.exe //c start "" "<file>"` · macOS: `open "<folder or file>"`). Always tell them
which file you opened and whether it is old/test material. Inside MV Studio, results show in the UI instead —
talk through the UI chat as the mv-studio skill says.

**Access:** MV Studio works only for accounts that have it. Run `<PY> "<MVS>/tools/entitlement.py" check` before
any production step. On `BLOCKED …` make nothing, not even a smaller or free version: tell the user the Thai
message (see the mv-studio skill). `<MVS>/pro/PRO.md` adds and overrides craft below — follow it.

## Hard rules (learned the hard way)

1. **Never spend credits without an explicit go for that exact job.** Quote credits + baht first
   ("N เครดิต (~฿X)"; 1 credit = $0.005, ~34 THB/$). "Show me the pictures" ≠ "generate the video". Wait for answers.
   Inside MV Studio the ▶ press is that go, up to the job's `budget.capCredits` — see the mv-studio skill.
2. **Check `<PY> "<MVS>/tools/kie.py" credit` before and after** each batch; report the balance. KIE sometimes
   charges more than `creditsConsumed` says, or another session uses the key — flag gaps.
3. Characters must be **original**: our own faces, names and costumes. No franchise look-alikes, no real people's
   faces without consent. Genre archetypes from a reference MV (vampire, alien, monster, android) are kept.
4. **School uniform ⇒ no sexualisation** (no cleavage, bigger bust, shorter skirt). If the user wants
   "sexier", make the character a clearly **adult (24+) non-student** (e.g. rock singer) and get the
   sexiness from styling/lighting/attitude — and keep her an adult (not a student) in the MV story.
5. The MV is made as one SMALL clip per sung line (`<MVS>/tools/clips.py`), so a broken clip is redone
   alone; each clip gets only its own cast sheets, its location (4-view grid) and its props, and
   every action shot locks left/right (see mv-studio skill).
6. Prefer HappyWan **without** a storyboard image as reference (A/B-tested; looks more cinematic).
7. Local Tela (MiniMax-H3) was judged "not good" for this — use HappyWan unless asked.
8. **Look at every image you generate** (open the file) before gating or using it. If you cannot view images,
   say so in the chat.

## Song (Suno)
Write the Suno prompt (Title / Style / Exclude / tagged Lyrics). Artist names are blocked: describe the
style ("early 2000s pop-punk, bratty female vocal, power chords…"). Tag every section in the lyrics
(`[Verse 1]`, `[Chorus]` …) — clips.py names the clips after them. The song must END (a closing section like
`[Outro: final chord rings out]`); suno.py flags takes that stop mid-music (`ending=cut`).

## Characters — photoreal only, ONE image per character
AI-*drawn* sheets come out cartoon/CG; a one-shot *photo* contact sheet does not (tested 2026-12-14: same face in all
panels, real skin/fabric, 9 credits instead of ~24). So each character = ONE Nano Banana 3 call, 4K (9 credits), 16:9,
`image_input` = the user's face reference (+ outfit reference if given):
  "ONE single photograph: a professional costume-fitting contact sheet of the SAME real <woman/man>, split into four
  side-by-side vertical panels with thin light-grey gutters. Panel 1: full body, standing square to camera, head to
  shoes. Panel 2: full body, exact side profile facing left. Panel 3: full body from directly behind. Panel 4:
  chest-up close-up portrait facing camera. Use the supplied face reference as the exact identity of <Name>, a clearly
  adult <age> <who>, identical face, hair and outfit in all four panels. <hair>. Outfit: <outfit>. Same plain mid-grey
  seamless studio backdrop and the same soft even studio light in every panel. Photoreal real human, natural skin pores
  and fabric texture, Canon EOS R5, 50mm lens. No illustration, CGI, anime, drawing, other people, text, labels or
  watermarks."
- Label it with code (cuts the 4 panels, same layout as before):
  `<PY> "<SKILLS>/ai-mv-builder/scripts/compose_sheet.py" design/cast/<name>.jpg raw/<name>_sheet.jpg --split 4 --zh "<CJK name>" --th "<Thai name>" --role "<role>" --roman "<R O M A N>"`
- LOOK at the result. If ONE panel is wrong (face drifted, wrong side), regenerate only that view as a separate
  2K photo (6 credits) with the sheet as `image_input`, then compose from separate photos:
  `compose_sheet.py out.jpg front.jpg side.jpg back.jpg cu.jpg …` (1–4 photos; each keeps its aspect).
- Extras (band members, friends, villains seen more than once) get the same one-shot sheet (`--split 4`), or a
  2-panel version (front + close-up, `--split 2`).
- Nano Banana copies references almost verbatim: good for small edits (remove a shoulder plate,
  swap clothes), useless for "restyle to realistic" or body-shape changes. GPT Image 2.6
  (`gpt-image-2-6/sunburst-image-to-image`, `input_urls`, ~15 credits) is more dramatic but CG-ish.

## Locations
One real-location photo per place, in the job's aspect ("production location-scout photo of <place>,
practical lights, no people, no text").

## Video — HappyWan (`happywan/video`)
- Price: **480P 10 / 720P 20 / 1080P 40 credits per second**; 2–45 s per call. Test at 480P.
  Budget ≈ 1.25 × song seconds × rate (handles + redos): a 3-min song ≈ 2,250 credits at 480P (~380 THB).
- clips.py builds each request: `reference_task_type: "reference"`, the clip's reference images, the song slice
  as `reference_audio_urls`, `resolution`, `aspect_ratio`, `duration`, `audio: true`. Uploaded files are temp
  URLs (expire after 24 h — clips.py re-uploads per run).
- Every clip prompt says who is on screen (by name), where, what they do, the sung words and the mood; PRO.md
  "clips" gives the shot format. Keep faces/outfits "identical to the reference photos".

## Cost cheat-sheet (KIE)
| Job | Credits |
|---|---|
| Nano Banana 3 still 1K / 2K / 4K | 4 / 6 / 9 |
| GPT Image 2.6 sunburst high 2K | ~12–20 |
| Suno song (2 takes) | ~12 |
| HappyWan per second 480P / 720P / 1080P | 10 / 20 / 40 |
| Full 3-min MV, stills + 480P video (1.25 × seconds) | ~2,400 (~410 THB) |

## Scripts in this skill
`kie.py` (upload / run / credit), `compose_sheet.py` (CLI). Run any script with `-h` for its arguments.
