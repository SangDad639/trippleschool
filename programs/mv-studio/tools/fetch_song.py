"""Download a song from a share link.   py tools/fetch_song.py <url> <out.mp3>

Supports Suno song pages, Google Drive file links, Dropbox links and direct audio URLs.
YouTube / Spotify links are style references only and are refused (terms of service).
"""
import re
import sys
import urllib.request

MIN_AUDIO_BYTES = 50_000

url, out = sys.argv[1], sys.argv[2]
if re.search(r"youtu\.?be|spotify\.com", url):
    sys.exit("YouTube/Spotify links can only be used as a style reference, not downloaded")
m = re.search(r"suno\.(?:com|ai)/song/([0-9a-f-]{36})", url)
if m:
    url = f"https://cdn1.suno.ai/{m.group(1)}.mp3"
m = re.search(r"drive\.google\.com/(?:file/d/|open\?id=)([\w-]+)", url)
if m:
    url = f"https://drive.google.com/uc?export=download&id={m.group(1)}"
if "dropbox.com" in url:
    url = re.sub(r"[?&]dl=0", "", url)
    url += ("&" if "?" in url else "?") + "dl=1"

req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req, timeout=120) as r:
    ctype = r.headers.get("Content-Type", "")
    data = r.read()
if ctype.startswith("text/html") or len(data) < MIN_AUDIO_BYTES:
    sys.exit(f"link did not return an audio file ({ctype}, {len(data)} bytes) - ask the user for a direct/shared link")
with open(out, "wb") as f:
    f.write(data)
print(f"saved {out} ({len(data) // 1024} KB, {ctype})")
