---
name: ai-mv-builder
description: Build an AI music video (MV) for a Suno song with photoreal original characters using KIE.ai (Nano Banana 3 / GPT Image 2.6 for stills, HappyWan for video) — the craft used by MV Studio. Use when the user wants to make an MV / music video / มิวสิควิดีโอ / ทำ MV จากเพลง, or character / location pictures for an MV.
---

# AI MV Builder (KIE.ai + HappyWan)

The user is Thai and judges by looking. Talk Thai, short status lines, and **open every
result for them** (Windows: `explorer.exe "<folder>"`, `cmd.exe //c start "" "<file>"` · macOS: `open "<folder or file>"`). Always tell them
which file you opened and whether it is old/test material.

**Edition:** if `<MVS>/pro/PRO.md` exists (ตัวเต็ม), it adds and overrides craft below — follow it. In the free
edition do only what this file says.

## Hard rules (learned the hard way)

1. **Never spend credits without an explicit go for that exact job.** Quote credits + baht first
   (1 credit = $0.005, ~34 THB/$). "Show me the pictures" ≠ "generate the video". Wait for answers.
2. **Check `<PY> "<MVS>/tools/kie.py" credit` before and after** each batch; report the balance. KIE sometimes
   charges more than `creditsConsumed` says, or another session uses the key — flag gaps.
3. Characters must be **original**. No franchise look-alikes, no real people's faces without consent.
4. **School uniform ⇒ no sexualisation** (no cleavage, bigger bust, shorter skirt). If the user wants
   "sexier", make the character a clearly **adult (24+) non-student** (e.g. rock singer) and get the
   sexiness from styling/lighting/attitude — and keep her an adult (not a student) in the MV story.
5. The MV is made as one SMALL clip per sung line (`<MVS>/tools/clips.py`), so a broken clip is redone
   alone; each clip gets only its own cast sheets + its location, and every action shot locks left/right
   (see mv-studio skill).
6. Prefer HappyWan **without** a storyboard image as reference (A/B-tested; looks more cinematic).
7. Local Tela (MiniMax-H3) was judged "not good" for this — use HappyWan unless asked.

## Song (Suno)
Write the Suno prompt (Title / Style / Exclude / tagged Lyrics). Artist names are blocked: describe the
style ("early 2000s pop-punk, bratty female vocal, power chords…"). Tag every section in the lyrics
(`[Verse 1]`, `[Chorus]` …) — clips.py names the clips after them.

## Characters — photoreal only
AI-drawn "character sheets" come out cartoon/CG and users hate that. Instead:
- Generate **separate real-photo shots** with Nano Banana 3 (`nano-banana-3`, 2K = 6 credits):
  front full body, side, back, close-up. Prompt as a **costume-fitting photo on a plain mid-grey
  seamless backdrop, Canon EOS R5 50mm, real skin pores, real fabric, no illustration/CGI/anime/text**.
  Use the user's face reference as `image_input`; for side/back pass the front + close-up you made.
- Compose the sheet with code (no AI redraw): copy `scripts/compose_sheet.py` to `work/`, then
  `<PY> work/compose_sheet.py out.jpg "<CJK name>" "<Thai name>" "<role>" "<R O M A N>" front side back cu`.
- Nano Banana copies references almost verbatim: good for small edits (remove a shoulder plate,
  swap clothes), useless for "restyle to realistic" or body-shape changes. GPT Image 2.6
  (`gpt-image-2-6/sunburst-image-to-image`, `input_urls`, ~15 credits) is more dramatic but CG-ish.

## Locations
One real-location photo per place (16:9, "production location-scout photo of <place>, practical lights,
no people, no text").

## Video — HappyWan (`happywan/video`)
- Price: **480P 10 / 720P 20 / 1080P 40 credits per second**; 2–45 s per call. Test at 480P.
- clips.py builds each request: `reference_task_type: "reference"`, the clip's reference images, the song slice
  as `reference_audio_urls`, `resolution`, `aspect_ratio`, `duration`, `audio: true`. Uploaded files are temp
  URLs (expire after 24 h — clips.py re-uploads per run).
- Free edition prompt per clip: who is on screen (by name), where, what they do, the sung words, the mood —
  one shot. Keep faces/outfits "identical to the reference photos".

## Cost cheat-sheet (KIE)
| Job | Credits |
|---|---|
| Nano Banana 3 still 1K / 2K / 4K | 4 / 6 / 9 |
| GPT Image 2.6 sunburst high 2K | ~12–20 |
| HappyWan per second 480P / 720P / 1080P | 10 / 20 / 40 |
| Full 3-min MV, stills + 480P video | ~2,000 (~340 THB) |

## Scripts in this skill
`kie.py` (upload / run / credit), `compose_sheet.py`.
