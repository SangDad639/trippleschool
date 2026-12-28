# Auto Motion Post — for AI agents

The customer talks Thai. Show them ONE copy of the app: a second page popping up in their own browser
confuses them, and they end up working in the wrong one.

- Open the app: if you can show web pages in your own window (Codex, Antigravity …), run
  `"VDO ENG Post.cmd" --no-browser` and open http://127.0.0.1:8863/ there yourself.
  Without a built-in browser run `"VDO ENG Post.cmd"`: it opens the customer's browser.
- The app opens no second page while one is already open, and a page left open reloads itself after an update.
- Customer data lives in `%LOCALAPPDATA%\TripleSchool\VdoEngPost`, not in this folder. Never delete it.

## On a Mac (trial)

Same zip, macOS 13.5 or later, Apple or Intel chip. The customer needs Google Chrome and the Codex app, signed in.

- Keep the program in `/Applications/vdo-eng-post`, or in `~/Applications/vdo-eng-post` when this user may not
  write there. Not in Downloads, Desktop or Documents: macOS restricts programs that read those.
- Open the app with `bash "VDO ENG Post.command" --no-browser` and show http://127.0.0.1:8863/ in your own window.
  Without a built-in browser leave out `--no-browser`. The first run installs Python, FFmpeg and the packages:
  allow it 20 minutes.
- Run it outside your sandbox, after asking the customer. Inside the sandbox it stops with exit code 3: it needs
  the internet, the Keychain and `~/Library/Application Support`.
- Nothing here needs the Mac's password. Do not use `sudo`, `xattr` or `spctl`, and do not switch off any of
  macOS's protections.
- To open the service after sign-in: `bash install.command --start-at-login`.
- Customer data lives in `~/Library/Application Support/TripleSchool/VdoEngPost`, exported clips in `~/Movies`.
  Saved keys and logins open only with the Keychain item `com.triple-school.auto-motion-post`. Never delete them.
- After moving the folder, run `bash install.command` once more: the icon on the Desktop names the old place.
- If it does not open, read the message in the terminal and `build/server.log` in this folder; after an in-app
  update also `build/update.log`.
