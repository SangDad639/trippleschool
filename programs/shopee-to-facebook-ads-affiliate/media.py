import subprocess
from contextlib import ExitStack
import urllib.request
from urllib.parse import urlsplit
from PIL import Image, ImageOps
from sample import art


def reference(p, d):
    url = p["image"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not (parsed.hostname or "").endswith(
        ".susercontent.com"
    ):
        raise ValueError("ไม่มีภาพอ้างอิงจาก Shopee")

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    with urllib.request.build_opener(NoRedirect).open(url, timeout=25) as response:
        data = response.read(12_000_001)
    if len(data) > 12_000_000:
        raise ValueError("ภาพสินค้ามีขนาดใหญ่เกินไป")
    from io import BytesIO

    with Image.open(BytesIO(data)) as im:
        im.convert("RGB").save(d / "reference.jpg", quality=95)


def movie(folder):
    # Four 2.5s holds. The exact carousel files are the only video inputs.
    tmp = folder / "temp.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-framerate",
            "2/5",
            "-start_number",
            "1",
            "-i",
            str(folder / "%d.jpg"),
            "-vf",
            "fps=24,format=yuv420p",
            "-frames:v",
            "240",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "4",
            "-preset",
            "veryfast",
            "-crf",
            "19",
            "-movflags",
            "+faststart",
            str(tmp),
        ],
        check=True,
        timeout=100,
    )
    tmp.replace(folder / "video.mp4")


def assemble_motion(folder):
    args = ["ffmpeg", "-v", "error", "-y"]
    filters = []
    for i in range(4):
        args.extend(["-i", str(folder / f"scene{i + 1}.mp4")])
        filters.append(
            f"[{i}:v]scale=1080:1080:force_original_aspect_ratio=decrease,pad=1080:1080:(ow-iw)/2:(oh-ih)/2:white,setsar=1,fps=24,format=yuv420p,setpts=PTS-STARTPTS[v{i}]"
        )
    filters.append("[v0][v1][v2][v3]concat=n=4:v=1:a=0[out]")
    temp = folder / "joined.mp4"
    subprocess.run(
        args
        + [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[out]",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "4",
            "-preset",
            "veryfast",
            "-movflags",
            "+faststart",
            str(temp),
        ],
        check=True,
        timeout=300,
    )
    temp.replace(folder / "video.mp4")


def render(folder, p, page=None):
    folder.mkdir(exist_ok=True)
    with ExitStack() as resources:
        _render_photos(folder, p, page, resources)
    if (
        any(a["kind"] == "video" for a in p["ads"])
        and not (folder / "video.mp4").exists()
    ):
        if p.get("motion"):
            assemble_motion(folder)
        else:
            movie(folder)


def _render_photos(folder, p, page, resources):
    canvas = None
    covers = {a["kind"]: a for a in p["ads"] if a.get("headline")}
    for i in range(5):
        if i not in p.get("frames", range(5)):
            continue
        file = folder / ("square.jpg" if i == 0 else f"{i}.jpg")
        raw = folder / f"raw{i}.png"
        if file.exists() and (page or not raw.exists() or raw.stat().st_mtime_ns < file.stat().st_mtime_ns):
            try:
                with Image.open(file) as current:
                    current.load()
                continue
            except (OSError, ValueError):
                pass
        kind = "square" if i == 0 else "carousel"
        if page:
            page.set_content(art(p, i))
            data = page.screenshot(type="jpeg", quality=94)
            file.write_bytes(data)
        elif i in (0, 1) and kind in covers:
            import lettering
            if canvas is None:
                canvas = resources.enter_context(lettering.canvas())
            ad = covers[kind]
            data = lettering.compose(
                canvas, folder / f"raw{i}.png", p["theme"][kind]["design"],
                ad["headline"], ad["cta"],
            )
            tmp = file.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(file)
        else:
            with Image.open(folder / f"raw{i}.png") as im:
                image = ImageOps.pad(im.convert("RGB"), (1080, 1080), color="white")
                image.save(file, quality=94)
