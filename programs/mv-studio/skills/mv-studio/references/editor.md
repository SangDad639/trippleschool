# The storyboard page, other outputs, artists and release files

The owner edits the cut, the words and the release files in the page. You only do what the page asks you to with a
`CMD`. Everything below keeps the rules of SKILL.md: nothing paid without a price the owner saw, `$S ack <n>` after the
work is really done, plain Thai to the owner.

## What the owner may have changed (read before you touch a clip)
- `edit/timeline.json` is the cut the owner sees. It is written by the page only: never edit it, `clips/clips.json` rows
  of clips that exist, or `clips/units.json` by hand. `clips.py assemble` follows it.
- While a clip is not made yet, the page writes the owner's changes into `clips/clips.json` and `clips/<id>.txt`. Read
  them again before you write a prompt. Never `clips.py plan --force` over a board the owner edited: ask first.
- A locked shot stays. `clips.py run … --redo` refuses a clip whose shots are all locked: tell the owner, do not unlock.
- `edit/lyrics.json` holds the words the owner corrected (`names` = spelling that must not change). When it exists it is
  the truth for subtitles, prompts and post texts. `<PY> "<MVS>/tools/lyric_files.py" export .` writes
  `final/lyrics/lyrics.srt`, `.lrc` and `.ass` from it: use these for the finish step instead of making new subtitles.
- `budget.reserveCredits` in job.json is money the owner keeps for fixes. The price question already leaves out
  what remakes did not use of it yet.

## Commands from the page
| action | what to do |
|---|---|
| `assemble` | The owner checked the cut. `clips.py assemble .`, then the finish step again (grade, subtitles, outputs, `$S done`). No gate. |
| `reshoot` with `unit` (r01 …) | The owner agreed to this price already. Rewrite `clips/<unit>.txt` so it does what `note` says: same people, place, light and lens as the shot it replaces, keep the time marks. Then `bg.py start reshoot -- <PY> "<MVS>/tools/clips.py" reshoot . <unit>`. Never raise the length or resolution. When it is done tell the owner to compare it in the page. The cut changes only when they press "ใช้ภาพใหม่". |
| `stills` with clip ids in `note` | Make one picture per id with the image model of the job, in the frame of the job, from the clip text and its sheets, and save it as `clips/<id>_still.jpg`. Images cost credits: log them. If an older price question is open run `$S ungate`, then ask the new price: `watch.py --job <id> --next --wait 240 --review "<three Thai bullets>"`. |
| `captions` | Write better post texts from the song, its words and the story. Save `{"youtube": "…", "short": "…", "tags": "#… #…"}` to a file and run `<PY> "<MVS>/tools/release_pack.py" texts . <file.json>`. No invented facts, awards, dates or view numbers. |
| `inspect` | Look, do not repair. `<PY> "<MVS>/tools/quality.py" sheet .` prints the picture files: open every one. Compare faces, outfits, hands, mouths and continuity with `design/cast/`. Save `{"looked": ["face","outfit","hands","mouth","continuity"], "items": [{"start": 12.4, "end": 13.0, "kind": "hands", "text": "มือขวามีหกนิ้ว"}]}` and run `quality.py add . <file.json>`. Put only kinds you really looked at in `looked`. |
| `cover_ai` | `note` names the picture (cover or poster) and the highest price. Make one picture without any text in it, tell the owner the credits, and save it into `final/release/`. More versions only after a yes. |

## Messages that need care
- **No answer after a song was ordered** (`suno.py generate` prints "อาจคิดเครดิตไปแล้ว"): look at the KIE log together
  with the owner. The task is there: `suno.py resume song <taskId>`. It is not there: the same command with `--checked`.
- **Price question is old.** If the owner changes the plan while the price question is open, the tools refuse to send and
  the page offers "คิดราคาใหม่". Do not send with an old approval and do not edit `status.json`.
- **A clip with no answer from KIE** (`clips.py` prints that it may be billed): it is not sent again. Look for the task in
  the owner's KIE history together with them. Found: `clips.py adopt . <id> <task id>` and `run` collects it free. Not
  there: `--resend`, only after the owner agrees that it may cost twice. For a reshoot (`r01`) the owner can also press
  “ตรวจแล้วไม่พบงานนี้” in the shot tab, which gives the order up. A picture from `kie.py run` that says
  “อาจคิดเครดิตไปแล้ว” is the same case: look first, never repeat it by yourself.
- **Hook first.** When the owner chose a hook, the price question covers only the hook. It is assembled as
  `final/hook.mp4` and shown at a gate; after ✓ the rest is priced and asked for separately. Clips of the hook are used
  again, never made twice.

## Kinds of output (`style.output` in job.json)
Run `<PY> "<MVS>/tools/modes.py" brief .` when `style.output` is not `story`. It prints the choices and the steps.
- `live`, `studio`, `animation`: the normal pipeline with the rules of the brief.
- `short`, `teaser`: after the analysis run `modes.py cut .` before planning. Only those seconds are filmed.
- `lyric`, `visualizer`: no story, cast, clips or video step. Use the owner's `style.picture`
  (`/library/uploads/x.jpg` is `<MVS>/library/uploads/x.jpg`), else make one picture that fits `scenes`. If
  `checkpoints.scenes` is on, gate the picture. Words first, then `outputs.py`, then
  `$S output "<name>" <file> --main` and `$S done`. With an own song and an own picture nothing is bought, so a missing KIE key is no problem.

## Artist profile (`artist` in job.json)
A copy of the profile as it was when the job began, with its pictures in `design/artist/`. Use only this copy: never read
or write `<MVS>/library/artists/`.
- `cast` in job.json is what the owner finally chose on the page. Where the two differ, `cast` wins.
- `members[].sheet` is the character sheet of an earlier song. Reuse it as `design/cast/<name>.jpg` when the outfit is the
  same (no credits) and tell the owner. Another outfit: make a new sheet with `face` and the old sheet as references.
- Follow `hair`, `body`, `personality`, `colors` and `note` in sheets, story and clip texts, `music` in the Suno style.

## A project that continues on a new version of the song (id ends in `-master`)
The old pictures are already on the new song and the old project is untouched. Do not analyse, plan or clone again.
- Shots without a picture are new parts: write `clips/<id>.txt` for them (the neighbours show people, place and light),
  then ask the price with `--review`. Only those are paid for.
- `message` in status.json says how many sung shots sound different. Ask the owner to look at the mouths in the page;
  a fix is a reshoot from there.

## Finished files on this computer (no credits)
The page makes them by itself. On request you can too: `<PY> "<MVS>/tools/outputs.py" <sub|clip|canvas|lyric|visualizer|review> . key=value …`,
for example `outputs.py clip . shape=9:16 start=42 end=57 lyrics=true`. `review` is a small copy with shot numbers for the
owner's own customer: when notes come back ("ช็อต 7 …") the number is the shot number of the page at that time. Nothing is ever posted anywhere by MV Studio.
The timeline files (`final/timeline/`) follow the FCP7 XML and EDL formats. They are not tested in Premiere or DaVinci
Resolve: never promise that they open there.
