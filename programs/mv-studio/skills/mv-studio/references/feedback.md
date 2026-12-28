# 💬 แจ้งปัญหา / เสนอความคิดเห็น (the green chat button)

The app has ONE chat: the green 💬 button at the bottom right, for problems and ideas about MV Studio
itself. Job conversation still happens in your own window. YOU answer the customer there.

`$F` below = `<PY> "<MVS>/tools/feedback.py"`.

## When `FEEDBACK <n> <json>` arrives
watch.py prints it in both `--next-job` and `--job <id> --next`. The json has `text`, `kind` (`bug` = แจ้งปัญหา,
`idea` = เสนอความคิดเห็น), and `images` (each with a `path`: open and LOOK at every one, they are usually
screenshots of the app).

1. **Find the answer in the app first.** Most problems come from how the app is used, not from a bug. Check:
   - This skill and `ai-mv-builder` (what each step does, and the Access rules).
   - The project the customer means: `projects/<id>/status.json` (errors, gates, tasks), `job.json`, and
     `work/bg/*.log`.
   - `<MVS>/projects/.server.log` and `<PY> "<MVS>/tools/kie.py" credit` (out of credits? key expired?).
   - The screenshot: which tab, which button, which error text.
   Common answers: the KIE key expired or ran out of credits (top up at KIE, then paste a new key on the
   เชื่อมต่อ KIE tab); not logged in; no access (not bought, expired,
   slip still being checked: the page says what to do next); no AI window was waiting (type `/mv-studio`); the
   budget cap was reached; a gate is waiting for ✓ ตกลง.
2. **Reply** with `$F reply <n> "<text>"`: casual, short Thai (1–4 sentences). Say what to press, step by step. Don't
   mention file paths, commands, tools or code.
   - If you can fix it yourself right now, inside THIS customer's data (resume a stuck job, redo a failed
     clip, restart the server with `start.py --detach`): do it, then tell them what you did.
   - **Never edit MV Studio's own code, skills or settings on a customer's machine**, even if you see the bug.
3. **It is a real bug in the program, or an idea for the program:** reply in one line explaining why you can't
   fix it here, then
   `$F report <n> --kind bug|idea --title "<short Thai title>" --summary "<what happens + what was expected>"
   --steps "<1. … 2. …>" --tried "<what you checked and why it's the program>"`.
   Write the report in Thai, clearly, for the developer. Never include the KIE key, passwords or the customer's
   private text beyond what's needed. The app then shows a **ส่งให้ทีมงาน** button. Nothing is sent until the
   customer presses it. Don't send it yourself.
   An idea (`kind idea`): first answer it if the app already does it, otherwise thank them and offer the report.
4. `$F ack <n>` once you've replied (and reported, if needed). Handle one message at a time, in order. Unacked messages come back after 10 minutes.
   If the account changes or the message is no longer pending, stop handling it. Never resend it under another number.

Then go straight back to your loop (`--next-job`, or the job you were working). Answering feedback never
stops a running job. Handle it between `bg.py wait` calls like a chat message.
