"""Stage the Thaimart release made by build.py, then ask for the 🚀 ปล่อยอัพเดท email (like Auto Motion Post).

  py publish.py          dry run: shows what would be uploaded
  py publish.py --go     upload the zip, then the staging manifest, then ask the backend to email the owner
                         "แก้แล้ว · พร้อมปล่อยรุ่น x.y.z". Customers get nothing until that button is pressed:
                         it moves the manifest into program_live_release, which the update feed
                         (GET /api/programs/affiliate-link-post/version, asked by updater.py) and the website's download button read.

Writes  affiliate-link-post/<version>/<sha256>/affiliate-link-post-<version>.zip
        affiliate-link-post/staging/manifest.json

Needs the school backend's S3 settings (env or .env.publish, gitignored): S3_ENDPOINT, S3_REGION,
S3_ACCESS_KEY, S3_SECRET_KEY, S3_BUCKET, and `pip install boto3`; FEEDBACK_ADMIN_KEY for the email
(without it, ask for it later: POST /api/mvstudio/feedback/release-request {version, product:"affiliate-link-post"}).
They live on Railway, so from the linked repo: `railway run --service be py publish.py --go`.
Objects stay private; the backend presigns them per request.
Customers on 0.1.4 or older have no updater: they download this release once from the website, which
serves the released zip too.
"""
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "build"
ENV_FILE = ROOT / ".env.publish"
STAGING_MANIFEST = "affiliate-link-post/staging/manifest.json"
API = os.getenv("THAIMART_API", "https://be-production-0eef4.up.railway.app").rstrip("/")


def load_env_file():
    """Read KEY=VALUE lines from .env.publish into the environment (values never printed)."""
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def plan():
    version = (ROOT / "VERSION").read_text(encoding="utf-8-sig").strip()
    manifest_path = OUT / "manifest.json"
    if not manifest_path.exists():
        sys.exit("build/manifest.json missing: run build.py first")
    m = json.loads(manifest_path.read_text(encoding="utf-8"))
    zip_path = OUT / f"affiliate-link-post-{version}.zip"
    if not zip_path.exists():
        sys.exit(f"{zip_path} missing: run build.py first")
    digest = hashlib.sha256()
    with zip_path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    expected = f"affiliate-link-post/{version}/{digest.hexdigest()}/{zip_path.name}"
    if (m.get("latest") != version or m.get("key") != expected or m.get("sha256") != digest.hexdigest()
            or m.get("size") != zip_path.stat().st_size):
        sys.exit("Stale or mismatched build: run build.py again")
    return version, [(zip_path, m["key"], "application/zip"), (manifest_path, STAGING_MANIFEST, "application/json")]


def request_release(version):
    """Ask the backend to email the owner the release button. Returns a line to print."""
    key = os.environ.get("FEEDBACK_ADMIN_KEY", "")
    if len(key) < 16:
        return "no FEEDBACK_ADMIN_KEY: staged only, ask for the release email later (see the top of this file)"
    req = urllib.request.Request(
        API + "/api/mvstudio/feedback/release-request", method="POST",
        data=json.dumps({"version": version, "product": "affiliate-link-post"}).encode(),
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
    load_env_file()
    go = "--go" in sys.argv
    version, uploads = plan()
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
    for path, key, ctype in uploads:  # already ordered: the zip before the manifest that names it
        s3.upload_file(str(path), os.environ["S3_BUCKET"], key, ExtraArgs={"ContentType": ctype})
        print(f"  ✓ {key}")
    print("staged: customers get nothing yet")
    print(request_release(version))


if __name__ == "__main__":
    main()
