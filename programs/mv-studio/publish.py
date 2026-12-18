"""Publish the release made by build.py to S3 — customers' MV Studio updates itself on its next start.

  py publish.py            dry run: shows what would be uploaded
  Direct live writes are disabled. The backend promotes one verified pair after email confirmation.
  py publish.py --go --staging   manifests go to mvstudio/<channel>/staging/manifest.json instead: customers don't
                           get it until the owner presses 🚀 ปล่อยอัพเดท in the email (fixes.py release-request)

Needs the same S3 settings as the school backend (env): S3_ENDPOINT, S3_REGION, S3_ACCESS_KEY, S3_SECRET_KEY,
S3_BUCKET, and `pip install boto3`. Objects stay private; the backend presigns them per request.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "build"
ENV_FILE = ROOT / ".env.publish"  # S3_* lines copied from Railway (service be → Variables); gitignored


def load_env_file():
    """Read KEY=VALUE lines from .env.publish into the environment (values never printed)."""
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main():
    load_env_file()
    go = "--go" in sys.argv
    if go and "--staging" not in sys.argv:
        sys.exit("Use --go --staging, then fixes.py release-request <version>")
    staging = "/staging"
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    plan = []
    build_id = None
    for channel in ("app", "pro"):
        m = json.loads((OUT / f"{channel}-manifest.json").read_text(encoding="utf-8"))
        if not m.get("build_id") or (build_id and m["build_id"] != build_id):
            sys.exit("App and Pro must come from the same build")
        build_id = m["build_id"]
        zip_path = OUT / Path(m["key"]).name
        if not zip_path.exists():
            sys.exit(f"{zip_path} missing — run build.py first")
        name = f"MV-Studio-{'Pro-' if channel == 'pro' else ''}{version}.zip"
        with zip_path.open('rb') as stream:
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1 << 20), b''):
                digest.update(chunk)
        expected = f"mvstudio/{channel}/{version}/{digest.hexdigest()}/{name}"
        if (m.get("latest") != version or m.get("key") != expected or m.get("sha256") != digest.hexdigest()
                or m.get("size") != zip_path.stat().st_size):
            sys.exit(f"Stale or mismatched {channel} build — run build.py again")
        plan.append((zip_path, m["key"], "application/zip"))
        plan.append((OUT / f"{channel}-manifest.json", f"mvstudio/{channel}{staging}/manifest.json", "application/json"))
    for path, key, _ in plan:
        print(f"{'UPLOAD' if go else 'would upload'}  {path.name}  ->  s3://{os.environ.get('S3_BUCKET', '<S3_BUCKET>')}/{key}")
    if not go:
        print("\ndry run — add --go --staging to upload for approval")
        return
    missing = [k for k in ("S3_ENDPOINT", "S3_ACCESS_KEY", "S3_SECRET_KEY", "S3_BUCKET") if not os.environ.get(k)]
    if missing:
        sys.exit(f"missing env: {', '.join(missing)}")
    import boto3
    s3 = boto3.client("s3", endpoint_url=os.environ["S3_ENDPOINT"], region_name=os.environ.get("S3_REGION", "auto"),
                      aws_access_key_id=os.environ["S3_ACCESS_KEY"], aws_secret_access_key=os.environ["S3_SECRET_KEY"])
    for path, key, ctype in sorted(plan, key=lambda x: x[1].endswith("manifest.json")):  # zips before manifests
        s3.upload_file(str(path), os.environ["S3_BUCKET"], key, ExtraArgs={"ContentType": ctype})
        print(f"  ✓ {key}")
    print("uploaded to STAGING — run fixes.py release-request <version>")


if __name__ == "__main__":
    main()
