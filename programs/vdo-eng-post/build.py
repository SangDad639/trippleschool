"""Build the Windows patch using 0.3.3's verified offline demo and patched Triple Viral runtime.

Place vdo-eng-post-0.3.3.zip in build/ and provide the public installed client
in auth-config.local.json. No account state or developer overrides are packaged.
"""
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "build/vdo-eng-post-0.3.3.zip"
BASE_SHA256 = "4e35c89037cb5f6cbe508a518f6ef36186ed47955189bed34e3c4b6aedfff752"
PREFIX = "vdo-eng-post/"
DEMO = "VDO ENG Post Demo.html"
KIE_IMAGES = ("kie_g1_signup.jpg", "kie_g2_explore.jpg", "kie_g3_billing.jpg", "kie_g4_topup.jpg", "kie_g5a_apikeys.jpg", "kie_g5_newkey.jpg", "kie_g6_name.jpg", "kie_g7_days.jpg", "kie_g8_anyip.jpg", "kie_g9_create.jpg", "kie_g10_paste.jpg")
PREVIEWS = tuple(sorted((ROOT / "previews").glob("*.gif")))
FILES = (
    "account-view.html", "account.js", "account.css", "account-source.json", "desktop_auth.py", "desktop_google.py",
    "operations.py", "operations.js", "operations.css", "support_chat.py", "support.js",
    "ref_director.py", "ref_flow.py", "ref_stage.js", "ref_stage.py", "kie_reference.py",
    "render_review.py", "voice_jobs.py", "opus/box-rig.js", "Kanit-Bold.ttf",
    "thinking_stage.py", "thinking_stage.js", "skills/story-direction/SKILL.md", "skills/story-direction/SOURCES.md",
    "opus_stages.py", "opus/LICENSE", "opus/THIRD_PARTY_NOTICES.md", "opus/SOURCES.md", "motion_style.py", "visual_story.py", "video_library.py", "approved-paper.png", "cut_renderer.py", "toon-room.jpg", "toon-stage.jpg", "reference_style.py", "studio_steps.py",
    "VERSION", "README.md", "story-guide.md", "requirements.txt", "install.ps1", "VDO ENG Post.cmd",
    "start.py", "engine.py", "browser.py", "shared_facebook.py", "facebook_accounts.py", "chat_agent.py", "chat_clip.py", "concept_library.py", "core.py", "page_setup.py", "accounts.py", "providers.py", "index.html", "app.js", "style.css", "studio.css",
    "Kanit-OFL.txt", "Kanit-Regular.ttf", "Kanit-Medium.ttf", "Kanit-SemiBold.ttf",
    "hero.svg",
) + tuple("opus/" + p.name for p in sorted((ROOT / "opus").glob("*.webp"))) + KIE_IMAGES + ("previews/picks1.png", "previews/picks2.png") + tuple("previews/" + p.name for p in PREVIEWS) + tuple("samples/" + p.name for p in (ROOT / "samples").glob("*.mp3"))


def baseline():
    if hashlib.sha256(BASE.read_bytes()).hexdigest() != BASE_SHA256:
        raise ValueError("Unexpected Auto Motion Post 0.3.3 archive")
    return ZipFile(BASE)


def offline_demo():
    with baseline() as archive:
        return archive.read(PREFIX + DEMO).decode("utf-8-sig").replace("\r\n", "\n")


def public_client():
    import desktop_google
    data = json.loads(desktop_google.GOOGLE_CONFIG.read_text(encoding="utf-8-sig"))
    if data.get("schema_version") != 1 or data.get("client_type") != "google-desktop-public":
        raise ValueError("Expected a Google public desktop OAuth configuration")
    config = {k: data[k] for k in ("schema_version", "client_type", "google_desktop_client_id", "google_desktop_client_secret")}
    if not (desktop_google._CLIENT_ID_RE.fullmatch(config["google_desktop_client_id"])
            and desktop_google._CLIENT_SECRET_RE.fullmatch(config["google_desktop_client_secret"])):
        raise ValueError("Invalid public client configuration")
    return json.dumps(config, sort_keys=True).encode("utf-8")


def main():
    version = (ROOT / "VERSION").read_text(encoding="utf-8-sig").strip()
    if version == "0.3.3":
        raise ValueError("Cannot overwrite the baseline")
    target = ROOT / "build" / f"vdo-eng-post-{version}.zip"
    config = public_client()
    with baseline() as source, ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for name in source.namelist():
            if name.startswith(PREFIX + "runtime/") or name == PREFIX + DEMO:
                archive.writestr(name, source.read(name))
        for name in FILES:
            archive.write(ROOT / name, PREFIX + name)
        archive.writestr(PREFIX + "auth-config.local.json", config)
        if set(source.namelist()) - set(archive.namelist()):
            raise ValueError("Release is missing files from the previous version")
    print(target, hashlib.sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
