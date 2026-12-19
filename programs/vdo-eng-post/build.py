"""Build the Windows release zip + build/manifest.json for publish.py (in-app updates, like MV Studio).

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
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
BASE_VERSION = "0.3.6"
BASE = ROOT / f"build/vdo-eng-post-{BASE_VERSION}.zip"
BASE_SHA256 = "71882b80e0df6f42e746db3561b4dae4f94915976e5bd0032ad84c6d9bf24e22"
PREFIX = "vdo-eng-post/"
DEMO = "VDO ENG Post Demo.html"
# Tracked here but never shipped: build/release tooling, tests, developer tools, provenance notes.
DEV_ONLY = {".gitignore", "build.py", "publish.py", "account-source.json"}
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


def program_files():
    if git("status", "--porcelain", "--", ".").strip():
        raise SystemExit("Uncommitted changes in programs/vdo-eng-post: commit them before building")
    return FILES


def baseline():
    if hashlib.sha256(BASE.read_bytes()).hexdigest() != BASE_SHA256:
        raise ValueError(f"Unexpected Auto Motion Post {BASE_VERSION} archive")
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
    with baseline() as source, ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for name in source.namelist():
            if name.startswith(PREFIX + "runtime/") or name == PREFIX + DEMO:
                archive.writestr(name, source.read(name))
        for name in files:
            archive.write(ROOT / name, PREFIX + name)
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
