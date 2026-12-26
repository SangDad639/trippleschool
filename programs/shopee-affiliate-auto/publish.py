"""Stage the release made by tools/package.py, then ask for the 🚀 ปล่อยอัพเดท email (like Thaimart's publish.py).

  python publish.py          dry run: checks the build and shows what would be uploaded
  python publish.py --go     upload the zip and the installer, then the staging manifest, then ask the backend to email the owner
                             "แก้แล้ว · พร้อมปล่อยรุ่น x.y.z". Customers get nothing until that button is pressed:
                             it moves the manifest into program_live_release, which the update feed
                             (GET /api/programs/shopee-affiliate-auto/version, asked by updater.py) reads.

Only a package built with ``tools/package.py --channel final`` is accepted; a test build (rc) is refused, in a dry run too.

Writes  shopee-affiliate-auto/<version>/<sha256>/shopee-affiliate-auto-<version>.zip      (what updater.py takes)
        shopee-affiliate-auto/<version>/<sha256>/ShopeeAffiliateAuto-Setup-<version>.exe  (what a new customer downloads)
        shopee-affiliate-auto/staging/manifest.json

Needs the school backend's S3 settings (env, or publish.local.env beside this file: gitignored and never packaged):
S3_ENDPOINT, S3_REGION, S3_ACCESS_KEY, S3_SECRET_KEY, S3_BUCKET, and `pip install boto3`; FEEDBACK_ADMIN_KEY for the
email (without it, ask for it later: POST /api/mvstudio/feedback/release-request {version, product:"shopee-affiliate-auto"}).
They live on Railway, so from the linked repo: `railway run --service be py publish.py --go`.
Objects stay private; the backend presigns them per request.
The backend must know this slug first: its update feed and its release-request list (Thaimart's are the pattern).
"""
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "dist"
ENV_FILE = ROOT / "publish.local.env"
NAME = "shopee-affiliate-auto"
STAGING_MANIFEST = NAME + "/staging/manifest.json"
API = os.getenv("SHOPEE_AUTO_API", "https://be-production-0eef4.up.railway.app").rstrip("/")


def load_env_file():
    """Read KEY=VALUE lines from publish.local.env into the environment (values never printed)."""
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def plan():
    version = (ROOT / "VERSION").read_text(encoding="utf-8-sig").strip()
    manifest_path = OUT / "manifest.json"
    if not manifest_path.exists():
        sys.exit(f"{manifest_path} missing: run tools/package.py first")
    m = json.loads(manifest_path.read_text(encoding="utf-8"))
    zip_path = OUT / f"{NAME}-{version}.zip"
    if not zip_path.exists():
        sys.exit(f"{zip_path} missing: run tools/package.py first")
    if m.get("latest") != version or not _matches(m, zip_path, version):
        sys.exit("Stale or mismatched build: run tools/package.py again")
    uploads = [(zip_path, m["key"], "application/zip")]
    setup = m.get("setup")
    if setup:
        setup_path = OUT / Path(str(setup.get("name"))).name
        if not setup_path.is_file() or not _matches(setup, setup_path, version):
            sys.exit("Stale or mismatched installer: run tools/package.py again")
        uploads.append((setup_path, setup["key"], "application/vnd.microsoft.portable-executable"))
    return version, uploads + [(manifest_path, STAGING_MANIFEST, "application/json")]


def _matches(entry, path, version):
    """The manifest names exactly this file."""
    digest = file_sha256(path)
    return (entry.get("sha256") == digest and entry.get("size") == path.stat().st_size
            and entry.get("key") == f"{NAME}/{version}/{digest}/{path.name}")


def release_blockers(version, uploads):
    """Why customers must not get this package. Read from the build.json inside the zip, not from a file beside it."""
    zip_path = uploads[0][0]
    try:
        with zipfile.ZipFile(zip_path) as archive:
            stamp = json.loads(archive.read(f"{NAME}/build.json"))
        if not isinstance(stamp, dict):
            raise ValueError("not an object")
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as err:
        return [f"{zip_path.name}: build.json cannot be read ({err})"]
    problems = []
    if stamp.get("channel") != "final":
        problems.append(f"{zip_path.name}: build.json says channel {stamp.get('channel')!r}, only 'final' may be released "
                        "(tools/package.py --channel final)")
    if stamp.get("edition") != "sold" or stamp.get("version") != version:
        problems.append(f"{zip_path.name}: build.json is not the sold build of {version}")
    problems += [f"{zip_path.name}: built without {part}" for part in ("adb", "ffmpeg", "typingHelper") if not stamp.get(part)]
    if len(uploads) < 3:
        problems.append("the installer is missing: build again without --no-setup")
    return problems


def request_release(version):
    """Ask the backend to email the owner the release button. Returns a line to print."""
    key = os.environ.get("FEEDBACK_ADMIN_KEY", "")
    if len(key) < 16:
        return "no FEEDBACK_ADMIN_KEY: staged only, ask for the release email later (see the top of this file)"
    req = urllib.request.Request(
        API + "/api/mvstudio/feedback/release-request", method="POST",
        data=json.dumps({"version": version, "product": NAME}).encode(),
        headers={"Content-Type": "application/json", "X-Feedback-Key": key})
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            res.read()
    except urllib.error.HTTPError as err:
        return f"release email refused ({err.code}): {err.read().decode('utf-8', 'replace')[:300]}"
    except (urllib.error.URLError, OSError, ValueError) as err:
        return f"release email failed: {err}"
    return "release email sent: press 🚀 ปล่อยอัพเดท to give it to customers"


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # ✓ and Thai on a cp874 console
    go = "--go" in sys.argv
    version, uploads = plan()
    blockers = release_blockers(version, uploads)      # before any credential is read
    if blockers:
        sys.exit("NOT RELEASED, nothing was uploaded:\n  " + "\n  ".join(blockers))
    load_env_file()
    for path, key, _ in uploads:
        print(f"{'UPLOAD' if go else 'would upload'}  {path.name}  ->  s3://{os.environ.get('S3_BUCKET', '<S3_BUCKET>')}/{key}")
    if not go:
        print("\ndry run: add --go to stage it and get the release email")
        return
    missing = [k for k in ("S3_ENDPOINT", "S3_ACCESS_KEY", "S3_SECRET_KEY", "S3_BUCKET") if not os.environ.get(k)]
    if missing:
        sys.exit(f"missing env: {', '.join(missing)}")
    import boto3
    s3 = boto3.client("s3", endpoint_url=os.environ["S3_ENDPOINT"], region_name=os.environ.get("S3_REGION", "auto"),
                      aws_access_key_id=os.environ["S3_ACCESS_KEY"], aws_secret_access_key=os.environ["S3_SECRET_KEY"])
    for path, key, ctype in uploads:  # already ordered: the files before the manifest that names them
        s3.upload_file(str(path), os.environ["S3_BUCKET"], key, ExtraArgs={"ContentType": ctype})
        print(f"  ✓ {key}")
    print("staged: customers get nothing yet")
    print(request_release(version))


if __name__ == "__main__":
    main()
