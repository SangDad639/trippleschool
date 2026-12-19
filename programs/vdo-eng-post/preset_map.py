"""Prepare attributed, offline assets for public places in the map preset."""
import base64
import html
import io
import json
import math
import re
from urllib.parse import urlsplit

import httpx
from PIL import Image

import ref_stage

IMAGERY = "https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export"
ROUTER = "https://router.project-osrm.org/route/v1/driving/"
WIKI = "https://th.wikipedia.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"


def fetch(client, url, limit=1_000_000, **params):
    with client.stream("GET", url, params=params, follow_redirects=False) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes(65536):
            if len(data) + len(chunk) > limit:
                raise ValueError("ไฟล์แผนที่หรือข้อมูลสถานที่ใหญ่เกินกำหนด")
            data.extend(chunk)
        return bytes(data)


def jpeg(client, url, **params):
    data = fetch(client, url, 6_000_000, **params)
    uri = "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
    ref_stage.check_map_image(uri)
    with Image.open(io.BytesIO(data)) as image:
        if image.format != "JPEG" or ("size" in params and params["size"] != "%d,%d" % image.size):
            raise ValueError("ภาพแผนที่หรือภาพสถานที่ผิดรูปแบบ")
        image.load()
    return uri


def terrain(client, bounds):
    west, south, east, north = bounds
    x1, x2 = map(math.radians, (west, east))
    y1, y2 = (math.asinh(math.tan(math.radians(y))) for y in (south, north))
    ratio = (x2-x1)/(y2-y1)
    width, height = round(2048*min(ratio, 1)), round(2048*min(1/ratio, 1))
    if min(width, height) < 512:
        raise ValueError("ขยายขอบเขตด้านแคบของแผนที่ให้เห็นพื้นที่รอบเส้นทาง")
    bbox = ",".join(str(n*6378137) for n in (x1, y1, x2, y2))
    return jpeg(client, IMAGERY, bbox=bbox, bboxSR=3857, imageSR=3857, size=f"{width},{height}",
                adjustAspectRatio="false", format="jpg", f="image")


def wiki(client, url, **params):
    data = fetch(client, url, action="query", format="json", formatversion=2, **params)
    return json.loads(data)["query"]["pages"]


def photo(client, name):
    info = wiki(client, COMMONS, titles="File:"+name, prop="imageinfo",
                iiprop="url|extmetadata", iiurlwidth=960)[0]["imageinfo"][0]
    meta = info["extmetadata"]
    license_name = meta["LicenseShortName"]["value"]
    if not re.fullmatch(r"CC0|Public domain|CC BY [1-4]\.0", license_name):
        raise ValueError("ให้ตรวจสิทธิ์ภาพสถานที่ก่อนใช้")
    author = html.unescape(re.sub(r"<[^>]*>", "", meta.get("Artist", {}).get("value", "")))
    author = " ".join(author.split())
    credit = re.match(r"This Photo was taken by (.{1,64}?)\. ", author, re.I)
    if credit:
        author = credit[1]
    if not author or len(author) > 68:
        raise ValueError("ต้องตรวจเครดิตผู้ถ่ายภาพก่อนใช้")
    url = urlsplit(info["thumburl"])
    if (url.scheme != "https" or url.netloc not in ("upload.wikimedia.org", "thumb.wikimedia.org")
            or not url.path.startswith("/wikipedia/commons/thumb/") or not url.path.lower().endswith(".jpg")):
        raise ValueError("ต้องตรวจแหล่งที่มาของภาพสถานที่")
    image = jpeg(client, info["thumburl"])
    return dict(image=image, credit=f"{author} · {license_name}", source=info["descriptionurl"],
                license=meta.get("LicenseUrl", {}).get("value", ""), changes="crop and zoom")


def prepare(geo):
    """Use public landmark names only. Never follow a URL supplied by the plan."""
    geo.validate_geo()
    labels = [pin.label for pin in geo.pins.values()]
    if len(set(labels)) != len(labels) or any(not re.fullmatch(r"[\w\u0e00-\u0e7f ().-]+", s) for s in labels):
        raise ValueError("ตรวจชื่อสถานที่บนแผนที่ให้ชัดเจนและไม่ซ้ำกัน")
    label = ""
    try:
        with httpx.Client(timeout=15, headers={"User-Agent": "AutoMotionPost (https://www.triple-school.com)"}) as client:
            pages = wiki(client, WIKI, titles="|".join(labels), prop="pageimages|coordinates", piprop="name")
            names = {}
            for key, pin in geo.pins.items():
                label = pin.label
                page = next(p for p in pages if p["title"] == label and p["ns"] == 0)
                coords = page["coordinates"][0]
                if math.hypot(pin.lat-coords["lat"], pin.lon-coords["lon"]) > .005:
                    raise ValueError("พิกัดหมุดไม่ตรงกับสถานที่")
                names[key] = page["pageimage"]
            if len(set(names.values())) != len(names):
                raise ValueError("หลายหมุดใช้รูปเดียวกัน")
            label = "เส้นทาง"
            order = sorted(geo.pins, key=lambda k: min(range(len(geo.route)), key=lambda i:
                           math.dist(geo.route[i], (geo.pins[k].lon, geo.pins[k].lat))))
            points = ";".join(f"{geo.pins[k].lon:.6f},{geo.pins[k].lat:.6f}" for k in order)
            route = json.loads(fetch(client, ROUTER+points, overview="simplified", geometries="geojson"))
            if any(w["distance"] > 500 for w in route["waypoints"]):
                raise ValueError("แนวถนนอยู่ห่างจากหมุดเกินไป")
            path = route["routes"][0]["geometry"]["coordinates"]
            updated = type(geo).model_validate(dict(geo.model_dump(), route=path,
                attribution="Esri · Maxar · Earthstar Geographics / OSRM © OpenStreetMap contributors"))
            updated.validate_geo()
            if len(set(updated.route)) < 2:
                raise ValueError("ไม่พบเส้นทางระหว่างหมุด")
            photos = {}
            for key, name in names.items():
                label = geo.pins[key].label
                photos[key] = photo(client, name)
            label = "ภาพดาวเทียม"
            return dict(bounds=list(geo.bounds), locations=geo.model_dump()["pins"],
                        image=terrain(client, geo.bounds), photos=photos,
                        road=updated.route, attribution=updated.attribution)
    except (httpx.HTTPError, LookupError, TypeError, ValueError, StopIteration, OSError, ArithmeticError) as exc:
        reason = str(exc)[:110] if type(exc) is ValueError else "ตรวจแหล่งข้อมูล พิกัด ภาพและเครดิต"
        raise ValueError(f"เตรียมแผนที่ {label} ไม่ครบ · {reason} · ส่งให้แชทตรวจต่อ") from exc


def needed_views(film, seconds):
    shots = film.shots()
    total = sum(len(s.say) for s in shots) or 1
    for pin in film.map.pins:
        share = sum(len(s.say) for s in shots if s.focus == pin) / total
        yield pin, min(6, max(1, math.ceil(seconds * share / 12)))


def check_coverage(film, assets, seconds):
    used_sources, used_images = set(), set()
    shots = film.shots()
    visible = {}
    for cut in assets.get("cutaways", []):
        # The renderer reserves both ends of the loop for the hero image.
        start, end = max(1, cut["start"]), min(len(shots)-1, cut["end"])
        if start >= end:
            continue
        if any(s.focus and s.focus != cut["pin"] for s in shots[start:end]):
            raise ValueError(f"แผนที่ ภาพแทรกช็อตที่ {start+1} ไม่ตรงหมุดที่กำลังเล่า")
        visible.setdefault(cut["pin"], set()).add(cut.get("angle", 0))
    for pin, required in needed_views(film, seconds):
        base = assets.get("photos", {}).get(pin)
        used = {0} if base else set()
        used.update(visible.get(pin, ()))
        views = [base, *base.get("angles", [])] if base else []
        count = 0
        for i in sorted(used):
            view = views[i]
            if view["source"] not in used_sources and view["image"] not in used_images:
                count += 1
                used_sources.add(view["source"])
                used_images.add(view["image"])
        if count < required:
            label = film.map.pins[pin].label
            raise ValueError(f"แผนที่ {label} ใช้ภาพต่างกัน {count}/{required} มุม เพิ่มภาพจริงพร้อมเครดิตใน angles "
                             "และจัด cutaways แบบ print หรือ panorama ให้ตรงหมุดก่อนพากย์")


def other_views(client, pin, existing, count):
    # Adjacent attractions are not interchangeable. Require membership of the
    # landmark's own article plus a name match or nearby camera coordinates.
    pages = wiki(client, WIKI, titles=pin.label, prop="images|coordinates", imlimit=50)
    page = next((p for p in pages if p.get("title") == pin.label and p.get("ns") == 0), None)
    if not page or not page.get("coordinates"):
        return
    pt = page["coordinates"][0]
    if math.hypot(pin.lat-pt["lat"], pin.lon-pt["lon"]) > .005:
        return
    files = [i["title"].partition(":")[2] for i in page.get("images", [])
             if i.get("ns") == 6 and re.search(r"\.jpe?g$", i["title"], re.I)]
    if not files:
        return
    rows = wiki(client, COMMONS, titles="|".join("File:" + f for f in files), prop="coordinates")
    for row in rows[:30]:
        name = row["title"].partition(":")[2]
        if not name or "missing" in row:
            continue
        coords = row.get("coordinates")
        if coords:
            if math.hypot(pin.lat-coords[0]["lat"], pin.lon-coords[0]["lon"]) > .004:
                continue
        elif pin.label.split(" (")[0] not in name:
            continue
        try:
            view = photo(client, name)
        except (KeyError, IndexError, ValueError, OSError):
            continue
        if any(a["image"] == view["image"] or a["source"] == view["source"] for a in existing):
            continue
        yield view
        count -= 1
        if count <= 0:
            return


def arrange(film, assets, seconds):
    photos = assets.get("photos", {})
    shots = film.shots()
    if not photos:
        raise ValueError("แผนที่ขาดภาพจริงของหมุด")
    if not assets.get("cutaways"):
        cuts = []
        existing = [v for base in photos.values() for v in (base, *base.get("angles", []))]
        for pin, required in needed_views(film, seconds):
            if pin not in photos:
                continue
            indices = [i for i, s in enumerate(shots) if s.focus == pin]
            if not indices or required == 1:
                continue
            views = photos[pin].setdefault("angles", [])
            need = required - 1 - len(views)
            if need > 0:
                try:
                    with httpx.Client(timeout=12, headers={"User-Agent": "AutoMotionPost (https://www.triple-school.com)"}) as client:
                        for v in other_views(client, film.map.pins[pin], existing, need):
                            views.append(v)
                            existing.append(v)
                except (httpx.HTTPError, LookupError, TypeError, ValueError, OSError) as exc:
                    raise ValueError(f"แผนที่ยังขาดภาพจริงของ {film.map.pins[pin].label} ต้องใช้รวม {required} มุม") from exc
            # Keep the introduction, first arrival, route transitions and recap visible.
            safe = [i for i in indices[1:] if 2 < i < len(shots)-3 and shots[i].view != "wide"
                    and shots[i+1].focus == pin]
            n = min(len(safe), len(views), required-1)
            for j in range(n):
                start = safe[int((j+.5)*len(safe)/n)]
                cuts.append(dict(pin=pin, angle=j+1, start=start, end=start+1,
                                 layout="panorama" if j%2 else "print", label=film.map.pins[pin].label))
        assets["cutaways"] = sorted(cuts, key=lambda c:c["start"])
    assets["referenceEdit"] = True
