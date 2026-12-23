# Auto Motion Post — for AI agents

The customer talks Thai. Show them ONE copy of the app: a second page popping up in their own browser
confuses them, and they end up working in the wrong one.

- Open the app: if you can show web pages in your own window (Codex, Antigravity …), run
  `"VDO ENG Post.cmd" --no-browser` and open http://127.0.0.1:8863/ there yourself.
  Without a built-in browser run `"VDO ENG Post.cmd"`: it opens the customer's browser.
- The app opens no second page while one is already open, and a page left open reloads itself after an update.
- Customer data lives in `%LOCALAPPDATA%\TripleSchool\VdoEngPost`, not in this folder. Never delete it.
