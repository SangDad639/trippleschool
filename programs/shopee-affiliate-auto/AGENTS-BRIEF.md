# Brief for the parallel agents (phases 3–9)

Program folder: `D:\Github\content-scheduler-extension\trippleschool\programs\shopee-affiliate-auto` (below: `./`).
Read first: `PLAN.md` (your phase and its "ผ่านเมื่อ"), `README.md`, `CLAUDE-HANDOFF.md`, then the code you touch.
Python: `./.venv/Scripts/python.exe` (unittest, not pytest). Seven agents edit this folder AT THE SAME TIME and it is
not in Git, so there is no worktree and no undo: stay inside the files you own.

## Hard rules (every agent)
1. Never post, comment, publish, generate with Meta AI / Codex, create an affiliate link, or send anything to a real
   phone app as a test. Build it, test it offline with fakes. Real tests are for the user, later, one at a time.
2. Never edit `../../../Triple-Bot/` (TB = `../../../Triple-Bot/app/triple_bot_app/`, tests `../../../Triple-Bot/app/tests/`).
   Read it as the reference and port only what you need, noting the source file at the top of yours. Never import it.
3. Never read or write `dev-data/`, real Chrome profiles, cookies or tokens. Tests use `tempfile` folders only.
4. Do not stop, restart or kill any process (a `dev.py` runs on port 8877; leave it). Do not run `git commit`.
5. Edit only files you own (listed in your task). If you need a change in someone else's file, do NOT make it:
   write it under "Needs from others" in your final report with the exact change.
6. Simulated data must never look like a real connected/ready status. Unknown results read "ยังไม่ได้ตรวจ".
7. UI text is Thai, short, and says what to do. Every dynamic string in HTML goes through `esc()`.
   Look and feel: the existing Thaimart cards (`social-account-card`, `block`, `connection-*`, tokens in
   `assets/automotion-style.css`). Use app.js helpers: `$ $$ esc icon button opt field popup notify request act
   refresh state tab draw cap capNote firstOff`.
8. Keep the queue rules in PLAN.md "กติกาที่ต้องรักษา" (30/day, intents recorded once and atomically before sending,
   no double post, 2-hour lateness rule, pause stops new steps, …). Keep every existing test passing.
9. Capabilities: do NOT edit `capabilities.py` unless you own it. In your report list which capability keys your
   work makes real (e.g. `render`, `publishFb`) and in which modes; the lead flips them after review. Your own tests
   may use a provider whose `capabilities()` returns `capabilities.simulation()` or patch it.

## Seams already in place (use them; don't add branches to start.py / providers.py)
- Server commands: `features/<name>.py` exposes `ACTIONS`, `GETS`, `STREAMS` (raw-body POST, e.g. upload),
  `REFUSALS`, optional `public(server, state) -> dict` merged into `/api/state`. Contract in `features/__init__.py`.
  The server object gives `server.engine`, `server.phones`, `server.token`. Slow work goes to a background thread;
  never touch a device/Chrome/AI while holding `engine.lock`.
- Queue steps: `steps/creative.py`, `steps/render.py`, `steps/facebook.py`, `steps/youtube.py`, `steps/phone.py`,
  each `perform(provider, task, state, step)` with the contract in the `providers.py` docstring
  (`submitted`/`checkOnly`/`receipt`, `ServiceError(..., nothing_sent=True)` only when certain).
- Pages: `assets/features.js` registry — `featureTabs.push({key, order, icon, label, view, click, watch})`.
  Your page file and css are already loaded by `index.html`. Add icons with `Object.assign(icons, {...})`
  (Lucide SVG, like `assets/phones.js`).
- Phones: `phones/adb.py` (`Adb.run/shell`, port 15037, never kill-server), `phones/discovery.py`,
  `phones/service.py` (saved phone = `ph` account with `serial`; `server.phones.live`).

## Report back (final message, under 500 words)
Files created/changed · test command and pass/fail counts · capability keys made real · "Needs from others"
(exact edits) · what still needs a real device/account/permission · anything you could not finish.
