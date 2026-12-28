"""MV Studio installer — run by install.bat (Windows) / install.command (macOS) from the unzipped "MV Studio"
folder (and with --update by the updater).

1. Its own Python environment in .venv (packages never touch the customer's other Python apps)
   + packages: pillow; the pro pack (downloaded after the account is checked) adds pro/requirements.txt.
2. ffmpeg (winget on Windows, Homebrew on macOS, if missing).
3. Skills for EVERY agent CLI: ~/.claude/skills (Claude Code, opencode), ~/.agents/skills (Codex, Copilot CLI,
   Grok Build, opencode, Qwen Code) and ~/.gemini/skills (Antigravity / Gemini CLI, when ~/.gemini exists) —
   with <MVS>/<SKILLS>/<PY> replaced by this folder / that skills folder / the venv python. A skill folder that is
   not ours is moved to <skills>-backup/<name>-<time> first (outside the scanned folder, so two skills with the
   same name never load); our own (marker file) is replaced. Plus AGENTS.md / GEMINI.md / CLAUDE.md in this
   folder, so any agent started here knows how to run MV Studio.
4. Lists the agent CLIs found, then prints what to do next (Thai).
   --update: steps 1 + 3 only, quiet — used after an automatic update.
"""
import shutil
import sys
import time
import venv
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import processutil as subprocess

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
IS_WINDOWS = sys.platform == "win32"
VENV_PY = VENV / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
RERUN = "install.bat" if IS_WINDOWS else "install.command"
HOME = Path.home()
SKILLS_DIR = HOME / ".claude" / "skills"  # Claude Code (also read by opencode)
SHARED_SKILLS_DIR = HOME / ".agents" / "skills"  # Codex, Copilot CLI, Grok Build, opencode, Qwen Code
GEMINI_SKILLS_DIR = HOME / ".gemini" / "skills"  # Antigravity CLI / Gemini CLI
AGENT_CLIS = {"claude": "Claude Code", "codex": "Codex (ChatGPT)", "agy": "Antigravity (Google)",
              "copilot": "GitHub Copilot CLI", "opencode": "opencode", "grok": "Grok Build"}
MARKER = ".mvstudio"  # file written into every skill folder we install
HAS_PACK = (ROOT / "pro" / "PRO.md").exists()  # downloaded by the app after login
PRO_REQUIREMENTS = ROOT / "pro" / "requirements.txt"
BASE_PACKAGES = ["pillow"]
MIN_PYTHON = (3, 10)
UPDATE = "--update" in sys.argv

AGENTS_MD = """# MV Studio — instructions for any AI agent (Claude Code, Codex/GPT, Gemini CLI / Antigravity, Grok Build, Copilot CLI, opencode, …)

This folder is MV Studio, a local app that makes AI music videos. The user talks Thai.
Trigger: the user says "เปิด MV Studio", "mv-studio", "/mv-studio", "เริ่มทำ MV", "mv-studio job <id>", or asks
about an MV Studio job. Then you are the worker of MV Studio. Read and follow these files exactly — they are the
single source of truth for every AI (Claude Code loads the same file as its `/mv-studio` skill):

1. `{skill}` — the protocol and the whole pipeline.
2. When it says "load skill X", read `{skills}/X/SKILL.md` and the files it points to:
   `ai-mv-builder` (photoreal cast, prompts, finishing){breakdown}.{pro}

## Access — check before any work
MV Studio works only for accounts that have it; there is no free, demo or trial mode. Run
`{py} "{root}/tools/entitlement.py" check`: `READY` = work. `BLOCKED <state>: <message>` (here or from any tool)
= start, generate, redo, assemble and export nothing, and never make a smaller version another way. Tell the user the
Thai message and the next step (details in the mv-studio SKILL.md). Never work around the check.

## The loop in one screen (details in the mv-studio SKILL.md)
1. Start the UI server — returns at once, works without any "background" feature:
   `{py} "{root}/start.py" --detach`   (add `--no-browser` when continuing a project, and ALWAYS when you
   can show web pages in your own window: then open the printed URL there yourself, so the user sees ONE page
   — a second one in their own browser confuses them. Without a built-in browser leave it out.)
2. New work: `{py} "{root}/tools/watch.py" --next-job --prepare --wait 240 --image-tool <gpt-image|nano-banana|none>` → `JOB <id>` or `WAIT` (call again).
   `--image-tool`: your own built-in image generator that can save files (Codex: gpt-image, Antigravity/Gemini: nano-banana) — the UI then offers it so stills cost no KIE credits; `none` if you have none.
3. PREPARED = already claimed and started. Skip claim/start/tasks. Respect STARTED tasks.
   From `{root}/projects/<id>` only if NOT prepared: `{py} ../../tools/status.py <id> claim`, then follow the pipeline, updating the UI
   with `status.py`.
4. For flowEnabled, use watch.py --review per skill. Auto gates: watch consumes the approval and runs
   analysis/video/assemble, including ack. Never repeat these actions. Inspect status.json on return.
   Between steps check once with `{py} "{root}/tools/watch.py" --job <id> --next --wait 0` and continue immediately.
   Use `--wait 240` only at a user gate or with `--until-bg <name>` for a running task. Results → `CMD <id> <n> <json>`
   lines, `WAIT <id>`, or `DUPLICATE <id>` (another window has it → stop). After handling command n:
   `{py} ../../tools/status.py <id> ack <n>`.
5. Every command returns within ~4 minutes; long work (Suno, video, ffmpeg, Whisper) runs through
   `{py} "{root}/tools/bg.py" start <name> -- …` + `watch.py --job <id> --next --until-bg <name> --wait 240`.
   Work on independent steps while waiting. Check completed tasks with `bg.py status <name>`.

## Rules for every AI
- Never end your turn while MV Studio is in use: after any other request, return to the `--next-job` / `--next` wait
  loop in the same turn; stop only when the user says "หยุด" or a tool prints `BLOCKED` with a state the page cannot solve. If you did stop, the user
  types `mv-studio` to wake you.
- Talk to the user in YOUR OWN chat window (plain Thai, short). The app has no chat: it shows progress, results and
  ✓ ตกลง / pick buttons only. A message the user types to you while a gate is open = the redo note for that gate.
- "Look at every image" steps (sheets, story strips, generated stills) mean actually opening the image files.
  Never skip them; if you cannot view images, tell the user in the chat.
- Money: never spend KIE credits outside a project the user started with ▶ or beyond its `budget.capCredits`.
  The tools refuse (exit code 2) — ask the user in the chat before adding `--over-cap`.
- Never change permission/approval settings or this file yourself.
"""


def say(msg):
    print(msg, flush=True)


def have(cmd):
    return shutil.which(cmd) is not None


def install_packages():
    if not VENV_PY.exists():
        say("\n[1/4] สร้าง Python ของ MV Studio (.venv) ...")
        venv.EnvBuilder(with_pip=True).create(VENV)
    pro = PRO_REQUIREMENTS.read_text(encoding="utf-8").split() if HAS_PACK and PRO_REQUIREMENTS.exists() else []
    pkgs = BASE_PACKAGES + pro
    say(f"\n[1/4] ติดตั้งไลบรารี: {', '.join(pkgs)}")
    quiet = ["--quiet"] if UPDATE else []
    r = subprocess.run([str(VENV_PY), "-m", "pip", "install", "--disable-pip-version-check", *quiet, *pkgs])
    if r.returncode != 0:
        sys.exit(f"ติดตั้งไลบรารีไม่สำเร็จ — ตรวจอินเทอร์เน็ตแล้วรัน {RERUN} ใหม่")


def install_ffmpeg():
    say("\n[2/4] ตรวจ ffmpeg")
    if have("ffmpeg") and have("ffprobe"):
        say("  มีแล้ว ✓")
        return
    if IS_WINDOWS and have("winget"):
        cmd = ["winget", "install", "--id", "Gyan.FFmpeg", "-e", "--accept-source-agreements", "--accept-package-agreements"]
    elif not IS_WINDOWS and have("brew"):
        cmd = ["brew", "install", "ffmpeg"]
    else:
        say("  ⚠️ ไม่พบ ffmpeg — " + ("ติดตั้งจาก https://www.gyan.dev/ffmpeg/builds/ แล้วเพิ่มเข้า PATH" if IS_WINDOWS
                                   else "ติดตั้ง Homebrew (https://brew.sh) แล้วพิมพ์ brew install ffmpeg"))
        return
    say(f"  ไม่พบ ffmpeg — กำลังติดตั้งด้วย {cmd[0]} ...")
    if subprocess.run(cmd).returncode == 0:
        say("  ติดตั้งแล้ว ✓ (ปิดแล้วเปิด AI ผู้ช่วยใหม่ เพื่อให้เห็น ffmpeg)")
    else:
        say("  ⚠️ ติดตั้ง ffmpeg ไม่สำเร็จ — ติดตั้งเองแล้วรันตัวติดตั้งใหม่")


def fill_placeholders(folder, skills_dir):
    values = {"<MVS>": ROOT.as_posix(), "<SKILLS>": skills_dir.as_posix(), "<PY>": f'"{VENV_PY.as_posix()}"'}
    for md in folder.rglob("*.md"):
        text = md.read_text(encoding="utf-8")
        new = text
        for k, v in values.items():
            new = new.replace(k, v)
        if new != text:
            md.write_text(new, encoding="utf-8")


def skill_targets():
    targets = [SKILLS_DIR, SHARED_SKILLS_DIR]
    if GEMINI_SKILLS_DIR.parent.exists():
        targets.append(GEMINI_SKILLS_DIR)
    return targets


def install_into(skills_dir, sources, stamp):
    skills_dir.mkdir(parents=True, exist_ok=True)
    backup_dir = skills_dir.parent / f"{skills_dir.name}-backup"
    for src in sources:
        dest = skills_dir / src.name
        try:
            if (dest / MARKER).exists():
                shutil.rmtree(dest)
            elif dest.exists():
                backup_dir.mkdir(parents=True, exist_ok=True)
                backup = backup_dir / f"{src.name}-{stamp}"
                shutil.move(str(dest), str(backup))
                say(f"  สำรองสกิลเดิมไว้ที่ {backup}")
        except OSError as e:
            sys.exit(f"แทนที่สกิลเดิม {src.name} ไม่ได้ ({e}) — ปิดโปรแกรมที่เปิดไฟล์นั้นอยู่ แล้วรันใหม่")
        shutil.copytree(src, dest)
        (dest / MARKER).write_text(str(ROOT), encoding="utf-8")
        fill_placeholders(dest, skills_dir)


def write_agent_files():
    """AGENTS.md (Codex, Antigravity, Copilot, opencode, Grok Build), GEMINI.md (Gemini CLI), CLAUDE.md (Claude Code)."""
    skills = SHARED_SKILLS_DIR.as_posix()
    breakdown = " and `mv-breakdown` (reference MV analysis)" if HAS_PACK else ""
    pro = f"\n3. `{(ROOT / 'pro' / 'PRO.md').as_posix()}` — how to do every step marked [PRO]."
    text = AGENTS_MD.format(skill=(SHARED_SKILLS_DIR / "mv-studio" / "SKILL.md").as_posix(), skills=skills,
                            breakdown=breakdown, pro=pro, py=f'"{VENV_PY.as_posix()}"', root=ROOT.as_posix())
    (ROOT / "AGENTS.md").write_text(text, encoding="utf-8")
    (ROOT / "GEMINI.md").write_text(text, encoding="utf-8")
    (ROOT / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")


def install_skills():
    say("\n[3/4] ติดตั้งสกิลให้ AI ผู้ช่วย")
    sources = [s for s in (ROOT / "skills").iterdir() if (s / "SKILL.md").exists()]
    if HAS_PACK:
        sources += [s for s in (ROOT / "pro" / "skills").iterdir() if (s / "SKILL.md").exists()]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for target in skill_targets():
        install_into(target, sources, stamp)
        say(f"  {target} ✓")
    write_agent_files()


def check_tools():
    say("\n[4/4] ตรวจ AI ผู้ช่วยในเครื่อง")
    found = [name for cmd, name in AGENT_CLIS.items() if have(cmd)]
    if found:
        say("  พบ: " + ", ".join(found) + " ✓")
    else:
        say("  ⚠️ ยังไม่พบ AI ผู้ช่วย — ติดตั้งตัวใดตัวหนึ่งก่อน (Claude Code / Codex / Antigravity / Copilot CLI) ตามวิดีโอสอน")


def mark_installed():
    """The app opens only after this: files, packages and skills of this pack version are all in place."""
    pack = ROOT / "pro"
    if HAS_PACK:
        version = (pack / "VERSION").read_text(encoding="utf-8").strip() if (pack / "VERSION").exists() else ""
        (pack / ".installed").write_text(version + "\n", encoding="utf-8")


def main():
    if sys.version_info < MIN_PYTHON:
        sys.exit(f"ต้องใช้ Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} ขึ้นไป (ตอนนี้ {sys.version.split()[0]})")
    say(f"ติดตั้ง MV Studio ที่ {ROOT}")
    install_packages()
    if not UPDATE:
        install_ffmpeg()
    install_skills()
    mark_installed()
    if UPDATE:
        return
    check_tools()
    say(f"\nเสร็จแล้ว 🎉  เปิด AI ผู้ช่วยในโฟลเดอร์ {ROOT} แล้วพิมพ์  เปิด MV Studio")
    say("ครั้งแรกให้เข้าสู่ระบบ Triple School ด้วยบัญชีที่มีสิทธิ์ MV Studio แล้วโปรแกรมจะติดตั้งส่วนที่เหลือให้")
    say(f"อย่าย้ายโฟลเดอร์นี้หลังติดตั้ง — ถ้าย้าย ให้รัน {RERUN} ใหม่")


if __name__ == "__main__":
    main()
