"""Download a song from a share link.   py tools/fetch_song.py <url> <out.mp3>

Supports Suno song pages, Google Drive file links, Dropbox links and direct audio URLs.
YouTube / Spotify links are style references only and are refused (terms of service).
"""
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

MIN_AUDIO_BYTES = 50_000
MAX_BYTES = 300 * 1024 * 1024
CHUNK = 1 << 16
TIMEOUT_S = 120
REFUSED = ("youtube.com", "youtu.be", "youtube-nocookie.com", "spotify.com")


def host_of(url):
    try:
        return (urllib.parse.urlsplit(url).hostname or "").rstrip(".")
    except ValueError:
        return ""


def on(host, domain):
    return host == domain or host.endswith("." + domain)


def dropbox_direct(url):
    """Same link with dl=1 (and no raw=), keeping rlkey / st / everything else."""
    parts = urllib.parse.urlsplit(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k not in ("dl", "raw")]
    q.append(("dl", "1"))
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(q)))


def resolve(url):
    """Share link -> direct download URL (or SystemExit for refused/unsupported links)."""
    parts = urllib.parse.urlsplit(url)
    host = host_of(url)
    if parts.scheme not in ("http", "https") or not host:
        sys.exit(f"not a web link: {url}")
    if any(on(host, h) for h in REFUSED):
        sys.exit("YouTube/Spotify links can only be used as a style reference, not downloaded")
    if on(host, "suno.com") or on(host, "suno.ai"):
        m = re.search(r"/song/([0-9a-f-]{36})", parts.path)
        if m:
            return f"https://cdn1.suno.ai/{m.group(1)}.mp3"
    if host == "drive.google.com":
        m = re.search(r"/file/d/([\w-]+)", parts.path)
        file_id = m.group(1) if m else dict(urllib.parse.parse_qsl(parts.query)).get("id")
        if file_id:
            return f"https://drive.google.com/uc?export=download&id={file_id}"
    if on(host, "dropbox.com"):
        return dropbox_direct(url)
    return url


def download(url, out):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    size = 0
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            ctype = r.headers.get("Content-Type", "")
            length = int(r.headers.get("Content-Length") or 0)
            if ctype.startswith("text/html"):
                sys.exit(f"link did not return an audio file ({ctype}) - ask the user for a direct/shared link")
            if length > MAX_BYTES:
                sys.exit(f"file too large ({length // 1_000_000} MB > {MAX_BYTES // 1_000_000} MB)")
            with open(part, "wb") as f:
                while True:
                    chunk = r.read(CHUNK)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise SystemExit(f"file too large (> {MAX_BYTES // 1_000_000} MB), stopped")
                    f.write(chunk)
        if size < MIN_AUDIO_BYTES:
            sys.exit(f"link did not return an audio file ({ctype}, {size} bytes) - ask the user for a direct/shared link")
        os.replace(part, out)
    except OSError as e:  # URLError / HTTPError / timeouts / disk
        sys.exit(f"download failed: {e}")
    finally:
        part.unlink(missing_ok=True)
    print(f"saved {out} ({size // 1024} KB, {ctype})")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        sys.exit(__doc__)
    download(resolve(argv[0].strip()), argv[1])


if __name__ == "__main__":
    main()
