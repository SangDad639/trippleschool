"""Download a REFERENCE video (YouTube / TikTok / Facebook reel / Instagram) for style analysis only.

  py tools/fetch_ref.py <url> <out.mp4>

Same method as Triple Viral (trippleviral/app/triple_bot_app/drama/pageclone/download.py): the standalone,
version-pinned yt-dlp executable, SHA-256 checked, run as a subprocess; ffmpeg merges video+audio.
The file is used ONLY to analyse style (mv-breakdown) — never as footage, song or Suno input in an MV.
"""
import hashlib
import os
import shutil
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import processutil as subprocess

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

YTDLP_VERSION = "2026.10.26"
YTDLP_SHA256 = {  # from the yt-dlp release SHA2-256SUMS (same pin as Triple Viral)
    "yt-dlp.exe": "f5389d3698ecde4ef06f4e6b1ce0294fe9ac1396228c8990b8d3416d6d177a7d",
    "yt-dlp_macos": "0f922c15ccc0b83eefa1c8bc9104e434318c4bf16e408e1ee93b7745a6efe0aa",
    "yt-dlp_linux": "767ba9dce7052aa196f8b12652f433d76de128ba168966fa84b6394d5e6c6795",
}
ASSET = "yt-dlp.exe" if os.name == "nt" else ("yt-dlp_macos" if sys.platform == "darwin" else "yt-dlp_linux")
BIN_DIR = Path(__file__).resolve().parent.parent / "bin"
HOSTS = ("youtube.com", "youtu.be", "tiktok.com", "instagram.com", "facebook.com")
MAX_FILESIZE = "300M"
TIMEOUT_S = 600


def ytdlp():
    """A verified yt-dlp: env MV_YTDLP, Triple Viral's managed copy, or our own pinned download."""
    candidates = [os.environ.get("MV_YTDLP", ""), str(Path(os.environ.get("LOCALAPPDATA", "")) / "TripleViral" / "bin" / "yt-dlp.exe"),
                  str(BIN_DIR / ASSET)]
    for c in candidates:
        if c and Path(c).is_file() and hashlib.sha256(Path(c).read_bytes()).hexdigest() == YTDLP_SHA256[ASSET]:
            return c
    BIN_DIR.mkdir(exist_ok=True)
    url = f"https://github.com/yt-dlp/yt-dlp/releases/download/{YTDLP_VERSION}/{ASSET}"
    tmp = BIN_DIR / (ASSET + ".tmp")
    urllib.request.urlretrieve(url, tmp)
    if hashlib.sha256(tmp.read_bytes()).hexdigest() != YTDLP_SHA256[ASSET]:
        tmp.unlink(missing_ok=True)
        sys.exit("yt-dlp download failed the SHA-256 check")
    dest = BIN_DIR / ASSET
    tmp.replace(dest)
    if os.name != "nt":
        dest.chmod(0o755)
    return str(dest)


def allowed(url):
    """https only, and the REAL host (urlsplit, so user@host / ports / look-alikes can't fool it) is on the list."""
    try:
        parts = urllib.parse.urlsplit(url.strip())
        host = (parts.hostname or "").rstrip(".")
    except ValueError:
        return False
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in HOSTS)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    url, out = sys.argv[1], Path(sys.argv[2])
    if not allowed(url):
        sys.exit(f"unsupported link: {url}")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".dl.mp4")
    args = [ytdlp(), "--no-playlist", "--no-progress", "--no-part", "--quiet", "--no-warnings",
            "-f", "bv*[height<=1080]+ba/b[height<=1080]/b", "--merge-output-format", "mp4",
            "-S", "vcodec:h264,acodec:aac", "--max-filesize", MAX_FILESIZE, "-o", str(tmp)]
    ff = shutil.which("ffmpeg")
    if ff:
        args += ["--ffmpeg-location", str(Path(ff).parent)]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        r = subprocess.run(args + ["--", url], capture_output=True, text=True, timeout=TIMEOUT_S, creationflags=flags)
    except subprocess.TimeoutExpired:
        tmp.unlink(missing_ok=True)
        sys.exit("download timed out")
    if r.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        sys.exit("download failed: " + (r.stderr.strip().splitlines() or ["unknown error"])[-1])
    tmp.replace(out)
    print(f"saved {out} ({out.stat().st_size // 1_000_000} MB)")


if __name__ == "__main__":
    main()
