"""ตัวตรวจฝั่งโปรแกรมสำหรับการทดสอบซิงก์สามโปรแกรม (run_e2e.py เรียก) — รันใน "โฟลเดอร์ของโปรแกรมนั้น"
ด้วย interpreter ของโปรแกรมนั้น และใช้โค้ดจริงของโปรแกรม (template_center.py, catalog, pin, ขั้นเตรียมสื่อ)
AI/Meta/Facebook ถูกแทนด้วยตัวจำลอง — ไม่สร้างสื่อจริง ไม่โพสต์ ไม่ยิงโฆษณา

    python program_probe.py <sync|items|pin ID LABEL|prep LABEL|status>
env: TC_E2E_DATA, TC_E2E_TOKEN, TC_E2E_DEVICE, TC_E2E_USER, TRIPLE_TEMPLATE_CENTER_URL
พิมพ์ JSON หนึ่งก้อน
"""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

APP = Path.cwd()
sys.path.insert(0, str(APP))
if (APP / ".deps").is_dir():
    sys.path.insert(1, str(APP / ".deps"))
PROGRAM = APP.name
DATA = Path(os.environ["TC_E2E_DATA"])
DATA.mkdir(parents=True, exist_ok=True)
PINS = DATA / "e2e-pins"
CREDS = {"token": os.environ["TC_E2E_TOKEN"], "device_id": os.environ["TC_E2E_DEVICE"], "user_id": os.environ["TC_E2E_USER"]}


class Account:
    """แทน DesktopAccount ของโปรแกรม (ล็อกอินแล้ว สิทธิ์ full)"""
    device = CREDS["device_id"]
    user = {"id": int(CREDS["user_id"]), "email": "customer@sandbox.local", "edition": "full"}

    def allowed(self):
        return True

    def token(self):
        return CREDS["token"]


def out(value):
    sys.stdout.write(json.dumps(value, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- Thaimart

def thaimart():
    import template_center
    from providers import Provider
    provider = Provider(SimpleNamespace(root=DATA, snapshot=lambda: {"settings": {}}))
    provider.center.credentials = template_center.credentials(Account())
    return provider


def thaimart_items(p):
    return [dict(id=t["id"], centralId=t["centralId"], revision=t["revision"], prompt=t["prompt"], albumScenes=t.get("albumScenes"))
            for t in p.catalog()["templates"] if t.get("source") == "template-center"]


def thaimart_prep(p, pin):
    from creative_plan import create_creative
    from render_plan import compile_render_plan
    task = dict(id="e" * 32, design=pin["designId"], style="เพื่อนบอกต่อ", templatePin=pin, config={"custom": "", "rule": ""},
                product={"name": "หม้อทอดไร้น้ำมัน", "price": 1290})
    folder = DATA / "tasks" / task["id"]
    seen = {}

    def fake_ai(request, _folder):
        seen.update(request)
        return {"headline": "ชี้เป้าหม้อทอด", "caption": "x", "prompt": "x"}
    template = p.task_template(task)
    try:
        create_creative(task, template, {"name": "เพื่อนบอกต่อ", "text": "ใครกำลังหา{สินค้า}"}, fake_ai, folder)
    except (ValueError, RuntimeError):
        pass
    task["creative"] = {"headline": "ชี้เป้าหม้อทอด"}
    import shutil
    shutil.copyfile(template["previewFile"], folder / "reference.jpg")
    image = p.template_reference(template, folder)
    plan = compile_render_plan(task, template, folder / "reference.jpg", image)
    prepared = {"creativeRequestTemplate": seen["template"], "renderPromptHasTemplate": template["prompt"] in plan["prompt"],
                "renderTemplateId": plan["templateId"], "revision": pin["revision"]}
    try:
        import album
    except ImportError:       # Thaimart ก่อน 0.1.4 ไม่มีชุด 4 ภาพ
        return prepared
    plans = album.compile_plans(dict(task, format="album"), template, folder, image)
    return {**prepared, "coverIsSinglePlan": plans[1] == plan, "albumPrompts": [plans[shot]["prompt"] for shot in sorted(plans)]}


# ---------------------------------------------------------------- Shopee Affiliate Auto

def shopee():
    import template_center
    from providers import Provider
    provider = Provider(SimpleNamespace(root=DATA))
    provider.center.credentials = template_center.credentials(Account())
    return provider


def shopee_items(p):
    return [dict(id=t["id"], centralId=t["centralId"], revision=t["revision"], hook=t["hook"])
            for t in p.catalog()["templates"] if t.get("source") == "template-center"]


def shopee_task(design, label):
    return dict(id=label.encode().hex()[:32].ljust(32, "0"), design=design, style="เพื่อนบอกต่อ",
                product={"name": "หม้อทอดไร้น้ำมัน 5 ลิตร", "price": 1290},
                config={"designs": [design], "length": "auto", "custom": "", "styles": ["เพื่อนบอกต่อ"]})


def shopee_pin(p, design, label):
    import creative_plan
    task = shopee_task(design, label)
    frozen = creative_plan.ensure_style_set(task, p.catalog(), DATA / "tasks" / task["id"])
    style = next(s for s in frozen["styles"] if s["id"] == design)
    return {"designId": design, "revision": style.get("revision"), "hook": style.get("hook"), "taskId": task["id"]}


def shopee_prep(p, pin):
    import creative_plan
    task = shopee_task(pin["designId"], "")
    task["id"] = pin["taskId"]
    folder = DATA / "tasks" / task["id"]
    creative_plan.ensure_style_set(task, p.catalog(), folder)       # ใช้ชุดที่ตรึงไว้ใน style-set.json
    request = creative_plan.build_request(task, p.catalog())
    sent = next(s for s in request["enabledStyles"] if s["id"] == pin["designId"])
    return {"enabledStyle": sent, "revision": pin["revision"], "allowedIds": [s["id"] for s in request["enabledStyles"]]}


# ---------------------------------------------------------------- Shopee to Facebook Ads

def ads():
    import template_center
    import templates
    from template_catalog import TemplateCatalog
    templates.LIB = DATA / "library"          # ไม่แตะ library/ ของเครื่องนักพัฒนา
    templates.LIB.mkdir(exist_ok=True)
    template_center._center = TemplateCatalog(template_center.PROGRAM, DATA, lambda: dict(CREDS, user_id="customer@sandbox.local"),
                                              track_account=False)
    return template_center


def ads_items(tc):
    import templates
    return [dict(id=t["id"], centralId=t["centralId"], revision=t["revision"], directions=t["directions"])
            for t in templates.library() if t.get("hub")]


def ads_pin(tc, design):
    import templates
    theme = next(t for t in templates.library() if t["id"] == design)
    caption = templates.resolve_captions([design])[0] if any(c["id"] == design for c in tc.hub_captions()) else None
    return {"designId": design, "revision": theme["revision"], "theme": theme, "caption": caption}


def ads_prep(tc, pin):
    import templates
    import workflow
    product = {"theme": {"square": pin["theme"], "carousel": pin["theme"]}}
    title, text = templates.caption_text(pin["caption"]) if pin["caption"] else ("", "")
    return {"squarePrompt": workflow.photo_prompt(product, 0, "Hero."), "carouselPrompt": workflow.photo_prompt(product, 1, "Detail."),
            "caption": text, "revision": pin["revision"]}


PROBES = {
    "affiliate-link-post": (thaimart, thaimart_items, lambda p, d, label: p.pin_template(d), thaimart_prep),
    "shopee-affiliate-auto": (shopee, shopee_items, shopee_pin, shopee_prep),
    "shopee-to-facebook-ads-affiliate": (ads, ads_items, lambda tc, d, label: ads_pin(tc, d), ads_prep),
}


def main():
    make, items, pin, prep = PROBES[PROGRAM]
    target = make()
    center = target.center if hasattr(target, "center") and not callable(target.center) else target.center()
    cmd = sys.argv[1]
    if cmd == "sync":
        r = center.sync(manual=True)
        return out({"program": PROGRAM, "sync": {k: r.get(k) for k in ("ok", "changed", "releaseId", "message", "code")},
                    "items": items(target), "status": center.status()})
    if cmd == "items":
        return out({"program": PROGRAM, "items": items(target), "status": center.status()})
    if cmd == "status":
        return out({"program": PROGRAM, "status": center.status()})
    if cmd == "pin":
        value = pin(target, sys.argv[2], sys.argv[3])
        PINS.mkdir(parents=True, exist_ok=True)
        (PINS / f"{sys.argv[3]}.json").write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return out({"program": PROGRAM, "pinned": bool(value), "revision": value.get("revision") if value else None})
    if cmd == "prep":
        value = json.loads((PINS / f"{sys.argv[2]}.json").read_text(encoding="utf-8"))
        return out({"program": PROGRAM, "prep": prep(target, value)})
    raise SystemExit(f"unknown command {cmd}")


if __name__ == "__main__":
    main()
