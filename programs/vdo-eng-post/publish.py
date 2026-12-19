"""Publish the release made by build.py to S3: customers' Auto Motion Post updates itself on its next open.

  py publish.py          dry run: shows what would be uploaded
  py publish.py --go     upload. The zip goes first, the manifest last: launch.py only ever sees a
                         manifest whose zip is already there.

Writes  vdo-eng-post/<version>/<sha256>/vdo-eng-post-<version>.zip   (read by the update feed)
        vdo-eng-post/windows/latest.zip                               (the website's download button)
        vdo-eng-post/manifest.json            (GET /api/programs/vdo-eng-post/version reads it)

Needs the school backend's S3 settings (env or .env.publish, gitignored): S3_ENDPOINT, S3_REGION,
S3_ACCESS_KEY, S3_SECRET_KEY, S3_BUCKET, and `pip install boto3`. Objects stay private; the backend
presigns them per request.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "build"
ENV_FILE = ROOT / ".env.publish"
LIVE_MANIFEST = "vdo-eng-post/manifest.json"
DOWNLOAD_KEY = os.getenv("VDO_ENG_POST_WIN_KEY", "vdo-eng-post/windows/latest.zip")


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
    zip_path = OUT / f"vdo-eng-post-{version}.zip"
    if not zip_path.exists():
        sys.exit(f"{zip_path} missing: run build.py first")
    digest = hashlib.sha256()
    with zip_path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    expected = f"vdo-eng-post/{version}/{digest.hexdigest()}/{zip_path.name}"
    if (m.get("latest") != version or m.get("key") != expected or m.get("sha256") != digest.hexdigest()
            or m.get("size") != zip_path.stat().st_size):
        sys.exit("Stale or mismatched build: run build.py again")
    return [(zip_path, m["key"], "application/zip"), (zip_path, DOWNLOAD_KEY, "application/zip"),
            (manifest_path, LIVE_MANIFEST, "application/json")]


def main():
    load_env_file()
    go = "--go" in sys.argv
    uploads = plan()
    for path, key, _ in uploads:
        print(f"{'UPLOAD' if go else 'would upload'}  {path.name}  ->  s3://{os.environ.get('S3_BUCKET', '<S3_BUCKET>')}/{key}")
    if not go:
        print("\ndry run: add --go to publish (customers update on their next open)")
        return
    missing = [k for k in ("S3_ENDPOINT", "S3_ACCESS_KEY", "S3_SECRET_KEY", "S3_BUCKET") if not os.environ.get(k)]
    if missing:
        sys.exit(f"missing env: {', '.join(missing)}")
    import boto3
    s3 = boto3.client("s3", endpoint_url=os.environ["S3_ENDPOINT"], region_name=os.environ.get("S3_REGION", "auto"),
                      aws_access_key_id=os.environ["S3_ACCESS_KEY"], aws_secret_access_key=os.environ["S3_SECRET_KEY"])
    for path, key, ctype in uploads:  # already ordered: zips before the manifest
        s3.upload_file(str(path), os.environ["S3_BUCKET"], key, ExtraArgs={"ContentType": ctype})
        print(f"  ✓ {key}")
    print("published: customers get it on their next open")


if __name__ == "__main__":
    main()
