"""Build the release zip + build/manifest.json for publish.py (in-app updates, like MV Studio).
One zip serves Windows and the Mac.

  py build.py      -> build/vdo-eng-post-<VERSION>.zip and build/manifest.json

The program files are exactly what git tracks in this folder (minus the developer-only files below),
so a release can never drift from the repo again (0.3.5-0.3.6 were edited in the installed folder
and never committed). Uncommitted changes in this folder stop the build.

From the verified 0.3.6 release in build/ (the zip customers downloaded; its runtime/ matches the
installed copy file for file) it still takes the offline demo page and the patched Triple
Viral runtime/. auth-config.local.json must hold the public installed Google client; no account
state or developer overrides are packaged.
"""
import hashlib
from base64 import b64encode
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
KIE_IMAGES = ("kie_g1_signup.jpg", "kie_g2_explore.jpg", "kie_g3_billing.jpg", "kie_g4_topup.jpg", "kie_g5a_apikeys.jpg", "kie_g5_newkey.jpg", "kie_g6_name.jpg", "kie_g7_days.jpg", "kie_g8_anyip.jpg", "kie_g9_create.jpg", "kie_g10_paste.jpg")
BASE_VERSION = "0.3.6"
BASE = ROOT / f"build/vdo-eng-post-{BASE_VERSION}.zip"
BASE_SHA256 = "71882b80e0df6f42e746db3561b4dae4f94915976e5bd0032ad84c6d9bf24e22"
PREFIX = "vdo-eng-post/"
DEMO = "VDO ENG Post Demo.html"
# Tracked here but never shipped: build/release tooling, tests, developer tools, provenance notes.
DEV_ONLY = {".gitignore", ".gitattributes", "build.py", "publish.py", "account-source.json"}
DEV_DIRS = {"tools"}
S3_PREFIX = "vdo-eng-post"


def shipped(name):
    path = PurePosixPath(name)
    return (name not in DEV_ONLY and path.parts[0] not in DEV_DIRS
            and not (len(path.parts) == 1 and path.name.startswith("test_") and path.suffix == ".py"))


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


# What a release ships (test_program.py reads this too).
FILES = tuple(name for name in git("ls-files", "-z", "--", ".").split("\0") if name and shipped(name))


def add(archive, name):
    """Add a program file. A Mac opens a .command file only when the zip marks it as runnable."""
    path = ROOT / name
    if path.suffix != ".command":
        archive.write(path, PREFIX + name)
        return
    data = path.read_bytes()
    if b"\r" in data:
        raise SystemExit(f"{name} has Windows line ends: a Mac cannot run it (see .gitattributes)")
    info = ZipInfo.from_file(path, PREFIX + name)
    info.create_system = 3  # Unix: without this the mode below is not read
    info.external_attr = 0o100755 << 16
    archive.writestr(info, data, ZIP_DEFLATED)


def program_files():
    if git("status", "--porcelain", "--", ".").strip():
        raise SystemExit("Uncommitted changes in programs/vdo-eng-post: commit them before building")
    return FILES


def baseline():
    if hashlib.sha256(BASE.read_bytes()).hexdigest() != BASE_SHA256:
        raise ValueError(f"Unexpected Auto Motion Post {BASE_VERSION} archive")
    return ZipFile(BASE)


def offline_demo():
    template = (ROOT / "index.html").read_text(encoding="utf-8-sig")
    for asset in ('<script src="/account.js"></script>', '<script src="/operations.js"></script>',
                  '<link rel="stylesheet" href="/operations.css">'):
        template = template.replace(asset, "")
    style = (ROOT / "style.css").read_text(encoding="utf-8-sig") + "\n" + (ROOT / "studio.css").read_text(encoding="utf-8-sig")
    for font in ("Kanit-Regular.ttf", "Kanit-Medium.ttf", "Kanit-SemiBold.ttf"):
        encoded = b64encode((ROOT / font).read_bytes()).decode("ascii")
        style = style.replace("/" + font, "data:font/ttf;base64," + encoded)
    script = (ROOT / "app.js").read_text(encoding="utf-8-sig")
    # Preserve the verified baseline's public sample voices without importing
    # the production engine or accessing account data during a build.
    with baseline() as archive:
        previous = archive.read(PREFIX + DEMO).decode("utf-8-sig")
    voice_text = previous.split("let voiceChoices=", 1)[1].lstrip()
    voices, _ = json.JSONDecoder().raw_decode(voice_text)
    script = script.replace("/*OFFLINE_VOICES*/[]", json.dumps(voices, ensure_ascii=False))
    samples = {v["id"]: "data:audio/mpeg;base64," + b64encode((ROOT / "samples" / (v["id"] + ".mp3")).read_bytes()).decode("ascii") for v in voices}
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
    notices += "\n" + (ROOT / "previews/NOTICE.md").read_text(encoding="utf8")
    template = template.replace("</body>", "<!-- Opus Motion\n" + notices.replace("--", "- -") + "\n--></body>")
    return template.replace('<link rel="stylesheet" href="/studio.css">', '').replace('<link rel="stylesheet" href="/style.css">', f"<style>{style}</style>").replace(
        '<script src="/app.js"></script>', f"<script>{script}</script>").replace(
        '<script src="/support.js"></script>',
        "<script>" + (ROOT / "support.js").read_text(encoding="utf-8-sig") + "</script>")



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


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    version = (ROOT / "VERSION").read_text(encoding="utf-8-sig").strip()
    if version == BASE_VERSION:
        raise ValueError("Cannot overwrite the baseline")
    files = program_files()
    if not {"VERSION", "start.py", "launch.py"} <= set(files):
        raise SystemExit("VERSION, start.py and launch.py must be committed")
    target = ROOT / "build" / f"vdo-eng-post-{version}.zip"
    config = public_client()
    demo = offline_demo()
    (ROOT / "build" / DEMO).write_text(demo, encoding="utf-8", newline="\n")
    with baseline() as source, ZipFile(target, "w", ZIP_DEFLATED) as archive:
        archive.writestr(PREFIX + DEMO, demo)
        for name in source.namelist():
            if name.startswith(PREFIX + "runtime/"):
                archive.writestr(name, source.read(name))
        for name in files:
            add(archive, name)
        archive.writestr(PREFIX + "auth-config.local.json", config)
        if set(source.namelist()) - set(archive.namelist()):
            raise ValueError("Release is missing files from the previous version")
    digest = sha256(target)
    manifest = {
        "latest": version, "key": f"{S3_PREFIX}/{version}/{digest}/{target.name}", "sha256": digest,
        "signature": "", "notes": "", "mandatory": False, "min_supported_version": None,
        "size": target.stat().st_size, "platform": "win-x64",
        "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (ROOT / "build" / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(target, digest)


if __name__ == "__main__":
    main()
