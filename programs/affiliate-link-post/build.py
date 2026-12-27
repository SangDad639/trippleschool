"""Create the Thaimart Affiliate Auto download from shipped files only.

auth-config.local.json (the public installed Google client Auto Motion Post also uses) goes into the zip,
so the Google button shows on a customer's machine. It is read from this folder, else from
../vdo-eng-post/, like desktop_google does in a development checkout. Accounts, sessions and data/ never ship.
"""
import hashlib
import json
import re
import sys
import os
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import desktop_google

ROOT = Path(__file__).resolve().parent
SLUG = "affiliate-link-post"
DOCS = {"CHANGELOG.md", "ORIGINAL.json", "VERSION", "requirements.txt", "catalog.json", "เริ่มใช้งาน.txt"}
APP_FILES = set("""
album.py app.js chrome_session.py creative_plan.py desktop_auth.py desktop_google.py engine.py
facebook_pages.py facebook_receipts.py feedback_cli.py feedback_host.py feedback_service.py
folder_lock.py index.html install.ps1 product_relevance.py product_rules.py providers.py
render_plan.py shared_accounts.py start.py style.css template_center.py thaimart_affiliate.py updater.py worker.py
""".split()) | {"เปิด Affiliate Link Post.cmd", "เปิด Thaimart Affiliate Auto.cmd"}

# Only the import closure used by the image worker, never the sibling projects' data or settings.
META_MODULES = """
__init__ age_guard agent_length argon_clone/__init__ argon_clone/caption_sticker argon_clone/clip_prompt
argon_clone/models argon_clone/parsers argon_clone/person_swap argon_clone/product_swap blocked_terms
cdp_login cdp_meta_ai cdp_publish chrome_clean_exit chrome_temp chrome_window_icon config drawn_words
face_id facebook_cdp_dom facebook_reel_schedule ffmpeg_trim flow_auth flow_rpc flow_wire grok_api
idol_dance image_prep labs labs_generate launcher llm mac_chrome meta_ai_api meta_ai_backend meta_ai_wire
meta_run_on models net_words permissions phone_clip phone_models phone_shopee product prompt_think
protocol publish_dest review_compact_prompt season_banner shot_beats social_comment speech_close
speech_guard speech_length speech_natural_guard speech_rewrite style_assembly style_options style_prompts
text_cut text_overlay text_sanitize tiein_prompt tiein_templates tiktok_basket_words tiktok_confirm
tiktok_continue_watch tiktok_post_flow tiktok_post_truth tiktok_schedule veggie_assets veggie_models veggie_voice
""".split()


def require_request_receipts(source):
    """ตัวรับภาพต้องจดคำขอก่อนรอผล ไม่เช่นนั้นโปรแกรมที่ปิดกลางทางจะสั่งภาพซ้ำและเสียโควตา"""
    if "frame_file" not in source.read_text(encoding="utf-8"):
        raise SystemExit(f"{source} เป็นรุ่นเก่าที่ไม่จดคำขอสร้างภาพ ใช้รุ่นจาก Shopee to Facebook Ads 0.2.20 ขึ้นไปก่อน build")


def runtime_files():
    from facebook_pages import auto_dom
    from providers import TRIPLE, SHOPEE
    if explicit := os.getenv("TRIPLE_BOT_APP"):
        TRIPLE = Path(explicit)
    if not TRIPLE:
        raise FileNotFoundError("Triple-Bot/app is required on the build machine")
    meta = TRIPLE / "triple_bot_app"
    for filename in [*(name + ".py" for name in META_MODULES), "style_prompts.json"]:
        yield meta / filename, "triple_bot_app/" + filename
    facebook = Path(auto_dom().__file__).parent
    for name in ("facebook_cdp_dom.py", "facebook_reel_schedule.py"):
        yield facebook / name, "facebook/" + name
    require_request_receipts(SHOPEE / "meta_media.py")
    for name in ("meta_media.py", "core.py"):
        yield SHOPEE / name, name


def files():
    for name in sorted(APP_FILES | DOCS):
        yield ROOT / name
    for path in sorted((ROOT / "assets").rglob("*")):
        if path.is_file():
            yield path
    for path in sorted((ROOT / "feedback_original").glob("*.py")):
        yield path
    yield from catalog_client()
    yield from catalog_client('meta_clip10')


def catalog_client(package='template_catalog'):
    """client คลัง Template กลาง (สำเนาจาก programs/shared/template_catalog) — ตรวจ checksum ก่อนบรรจุ"""
    folder = ROOT / package
    source = json.loads((folder / "SOURCE.json").read_text(encoding="utf-8"))
    for name, digest in sorted(source["files"].items()):
        path = folder / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"template_catalog/{name} ไม่ตรง SOURCE.json — รัน programs/shared/vendor_template_catalog.py")
        yield path
    yield folder / "SOURCE.json"


def public_client():
    config_path = Path(override) if (override := os.getenv("THAIMART_PUBLIC_OAUTH_CONFIG")) else desktop_google.GOOGLE_CONFIG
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
    temporary = target.with_suffix(".zip.part")
    with ZipFile(temporary, "w", ZIP_DEFLATED) as archive:
        for path in files():
            archive.write(path, Path(SLUG) / path.relative_to(ROOT))
        tool_source = ROOT.parent / "shopee-affiliate-auto"
        if (tool_source / "tools" / "ffmpeg_bundle.py").is_file():
            sys.path.append(str(tool_source))
            from tools import ffmpeg_bundle
            if ffmpeg_bundle.installed():
                for filename in ffmpeg_bundle.names():
                    archive.write(ffmpeg_bundle.DEST / filename, Path(SLUG) / "bin" / "ffmpeg" / filename)
        archive.writestr(f"{SLUG}/auth-config.local.json", client)
        for source, name in runtime_files():
            data = source.read_bytes()
            # Transitive imports for other media backends. Thaimart only uses Meta AI.
            if name in ("triple_bot_app/labs.py", "triple_bot_app/flow_auth.py"):
                data, count = re.subn(rb'(?m)^((?:FLOW|LABS)_API_KEY) = .*$', rb'\1 = ""', data)
                if count != 1:
                    raise ValueError(f"Review upstream API configuration in {name}")
            archive.writestr(f"{SLUG}/runtime/{name}", data)
        guide = (ROOT / "AGENTS.md").read_text(encoding="utf8").split("## รับข้อความแจ้งปัญหา Thaimart", 1)[1]
        archive.writestr(f"{SLUG}/AGENTS.md", "# รับข้อความแจ้งปัญหา Thaimart" + guide)
    temporary.replace(target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".zip.sha256").write_text(f"{digest}  {target.name}\n", encoding="ascii")
    # publish.py stages this; the 🚀 ปล่อยอัพเดท email makes it what updater.py and the website read.
    manifest = {
        "latest": version, "key": f"{SLUG}/{version}/{digest}/{target.name}", "sha256": digest,
        "signature": "", "notes": "", "mandatory": False, "min_supported_version": None,
        "size": target.stat().st_size, "platform": "win-x64",
        "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (dist / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main()
