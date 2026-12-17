"""Build a local distribution archive from the public program files."""
from io import BytesIO
from pathlib import Path
from base64 import b64encode
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
VIRAL = ROOT.parent.parent.parent / "trippleviral"
REVISION = "origin/feat/merge-1.2"
KIE_IMAGES = ("kie_g1_signup.jpg", "kie_g2_explore.jpg", "kie_g3_billing.jpg", "kie_g4_topup.jpg", "kie_g5a_apikeys.jpg", "kie_g5_newkey.jpg", "kie_g6_name.jpg", "kie_g7_days.jpg", "kie_g8_anyip.jpg", "kie_g9_create.jpg", "kie_g10_paste.jpg")
PREVIEWS = tuple(sorted((ROOT / "previews").glob("*.gif")))
FILES = (
    "thinking_stage.py", "thinking_stage.js", "skills/story-direction/SKILL.md", "skills/story-direction/SOURCES.md",
    "opus_stages.py", "opus/LICENSE", "opus/THIRD_PARTY_NOTICES.md", "opus/SOURCES.md", "motion_style.py", "visual_story.py", "video_library.py", "approved-paper.png", "cut_renderer.py", "toon-room.jpg", "toon-stage.jpg", "reference_style.py", "studio_steps.py",
    "VERSION", "README.md", "story-guide.md", "requirements.txt", "install.ps1", "VDO ENG Post.cmd",
    "start.py", "engine.py", "browser.py", "shared_facebook.py", "facebook_accounts.py", "chat_agent.py", "chat_clip.py", "concept_library.py", "core.py", "page_setup.py", "accounts.py", "providers.py", "index.html", "app.js", "style.css", "studio.css",
    "Kanit-OFL.txt", "Kanit-Regular.ttf", "Kanit-Medium.ttf", "Kanit-SemiBold.ttf",
    "hero.svg",
) + tuple("opus/" + p.name for p in sorted((ROOT / "opus").glob("*.webp"))) + KIE_IMAGES + ("previews/picks1.png", "previews/picks2.png") + tuple("previews/" + p.name for p in PREVIEWS) + tuple("samples/" + p.name for p in (ROOT / "samples").glob("*.mp3"))


def offline_demo():
    template = (ROOT / "index.html").read_text(encoding="utf-8-sig")
    style = (ROOT / "style.css").read_text(encoding="utf-8-sig") + "\n" + (ROOT / "studio.css").read_text(encoding="utf-8-sig")
    for font in ("Kanit-Regular.ttf", "Kanit-Medium.ttf", "Kanit-SemiBold.ttf"):
        encoded = b64encode((ROOT / font).read_bytes()).decode("ascii")
        style = style.replace("/" + font, "data:font/ttf;base64," + encoded)
    script = (ROOT / "app.js").read_text(encoding="utf-8-sig")
    import json
    import providers  # Loads the same bundled Triple Viral runtime as the app.
    from concept_library import VOICE_CHOICES
    script = script.replace("/*OFFLINE_VOICES*/[]", json.dumps(VOICE_CHOICES, ensure_ascii=False))
    samples = {v["id"]: "data:audio/mpeg;base64," + b64encode((ROOT / "samples" / (v["id"] + ".mp3")).read_bytes()).decode("ascii") for v in VOICE_CHOICES}
    script = script.replace("/*LOCAL_AUDIO*/{}", json.dumps(samples))
    # The renderer needs the reference boards, but the offline gallery only needs
    # approved samples. Keep retired prompt text for recognizing old saved settings.
    before, rest = script.split("/*LOOKS_START*/", 1)
    catalogue, after = rest.split("/*LOOKS_END*/", 1)
    looks = []
    previews = {}
    for row in json.loads(catalogue):
        item = {"text": row["text"]}
        if number := row.get("sampleGif"):
            item.update(name=row["name"], sampleGif=number)
            if row.get("category"):
                item["category"] = row["category"]
            path = ROOT / "previews" / f"{number}.gif"
            previews[str(number)] = "data:image/gif;base64," + b64encode(path.read_bytes()).decode("ascii")
        looks.append(item)
    script = before + json.dumps(looks, ensure_ascii=False) + after
    script = script.replace("/*MOTION_PREVIEWS*/{}", json.dumps(previews))
    hero = b64encode((ROOT / "hero.svg").read_bytes()).decode("ascii")
    script = script.replace('src="hero.svg"', f'src="data:image/svg+xml;base64,{hero}"')
    for name in KIE_IMAGES:
        encoded = b64encode((ROOT / name).read_bytes()).decode("ascii")
        script = script.replace('"' + name + '"', '"data:image/jpeg;base64,' + encoded + '"')
    notices = "\n".join((ROOT / "opus" / name).read_text(encoding="utf8")
                        for name in ("LICENSE", "THIRD_PARTY_NOTICES.md", "SOURCES.md"))
    template = template.replace("</body>", "<!-- Opus Motion\n" + notices.replace("--", "- -") + "\n--></body>")
    return template.replace('<link rel="stylesheet" href="/studio.css">', '').replace('<link rel="stylesheet" href="/style.css">', f"<style>{style}</style>").replace(
        '<script src="/app.js"></script>', f"<script>{script}</script>")


def main():
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    version = (ROOT / "VERSION").read_text(encoding="utf-8-sig").strip()
    target = build / f"vdo-eng-post-{version}.zip"
    demo = build / "VDO ENG Post Demo.html"
    demo.write_text(offline_demo(), encoding="utf-8")
    source = subprocess.run(["git", "-C", str(VIRAL), "archive", "--format=zip",
                             REVISION, "app/triple_bot_app"], check=True, capture_output=True).stdout
    revision = subprocess.check_output(["git", "-C", str(VIRAL), "rev-parse", REVISION], text=True).strip()
    with ZipFile(BytesIO(source)) as engine, ZipFile(target, "w", ZIP_DEFLATED) as archive:
        archive.write(demo, "vdo-eng-post/" + demo.name)
        for name in FILES:
            archive.write(ROOT / name, "vdo-eng-post/" + name)
        prefix = "vdo-eng-post/runtime/"
        archive.writestr(prefix + "TRIPLE-VIRAL-REVISION", revision + "\n")
        for member in engine.infolist():
            if not member.is_dir():
                archive.writestr(prefix + member.filename, engine.read(member))
    print(target)


if __name__ == "__main__":
    main()
