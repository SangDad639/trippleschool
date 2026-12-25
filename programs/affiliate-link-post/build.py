"""Create the Thaimart Affiliate Auto download from shipped files only.

auth-config.local.json (the public installed Google client Auto Motion Post also uses) goes into the zip,
so the Google button shows on a customer's machine. It is read from this folder, else from
../vdo-eng-post/, like desktop_google does in a development checkout. Accounts, sessions and data/ never ship.
"""
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import desktop_google

ROOT = Path(__file__).resolve().parent
SLUG = "affiliate-link-post"
DOCS = {"README.md", "VERSION", "requirements.txt", "AGENTS.md", "USER_PREFERENCES.md", "catalog.json"}
SHIPPED = {".py", ".html", ".css", ".js", ".cmd", ".ps1"}
SKIPPED = ("test_", "verify_", "build.py")


def files():
    for path in sorted(ROOT.iterdir()):
        if path.is_file() and not path.name.startswith(SKIPPED) and (path.name in DOCS or path.suffix in SHIPPED):
            yield path
    for path in sorted((ROOT / "assets").rglob("*")):
        if path.is_file():
            yield path


def public_client():
    config_path = desktop_google.GOOGLE_CONFIG
    if not config_path.exists():
        config_path = ROOT.parent / "vdo-eng-post" / config_path.name
    data = json.loads(config_path.read_text(encoding="utf-8-sig"))
    if data.get("schema_version") != 1 or data.get("client_type") != "google-desktop-public":
        raise ValueError("Expected a Google public desktop OAuth configuration")
    keys = ("schema_version", "client_type", "google_desktop_client_id", "google_desktop_client_secret")
    config = {k: data[k] for k in keys}
    if not (desktop_google._CLIENT_ID_RE.fullmatch(config["google_desktop_client_id"])
            and desktop_google._CLIENT_SECRET_RE.fullmatch(config["google_desktop_client_secret"])):
        raise ValueError("Invalid public client configuration")
    return json.dumps(config, sort_keys=True).encode("utf-8")


def main():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid VERSION")
    client = public_client()
    dist = ROOT / "build"
    dist.mkdir(exist_ok=True)
    target = dist / f"{SLUG}-{version}.zip"
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for path in files():
            archive.write(path, Path(SLUG) / path.relative_to(ROOT))
        archive.writestr(f"{SLUG}/auth-config.local.json", client)
    print(target)


if __name__ == "__main__":
    main()
