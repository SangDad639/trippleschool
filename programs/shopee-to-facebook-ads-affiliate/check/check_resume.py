"""Check project resume and template preview in an isolated local server."""
import sys
import threading
from io import BytesIO
from PIL import Image
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import browser, core, sample, scaling, start, studio, workflow


def fake_search(d, stage):
    assert stage == "search"
    core.write(d / "candidates.json", core.offers(sample.catalog("เครื่องใช้ไฟฟ้า")))
    core.update(d, state="choosing", stage="search")


def check(p, port):
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.set_default_timeout(5500)
    p.set_viewport_size(dict(width=1200, height=870))
    services = {key: dict(connected=True) for key in ("ads", "shopee", "meta")}
    services["ads"].update(pages=[dict(name="Test", id="fb")], accounts=["123"])
    p.route("**/connections", lambda r: r.fulfill(json=services))
    p.route("https://**/*", lambda r: r.abort())
    # This journey verifies wizard state and controls; media files have a separate audit.
    fixture = BytesIO()
    Image.new("RGB",(1080,1080),"#b55230").save(fixture,format="JPEG")
    p.route("**/reference/**",lambda r:r.fulfill(body=fixture.getvalue(),content_type="image/jpeg"))
    p.goto(f"http://127.0.0.1:{port}/")
    def click(action):
        p.locator(f'[data-do="{action}"]').first.click()

    click("new")
    click("go:2")
    keyword = p.locator('[data-field="keyword"]')
    keyword.fill("คริสต์มาส")
    p.reload()
    assert keyword.input_value() == "คริสต์มาส"
    click("search")
    click("item:0")
    click("go:3")
    key = p.evaluate("s.id")
    assert len(start.listing()) == 1
    for kind, width in [("carousel", 1200), ("square", 390)]:
        p.set_viewport_size(dict(width=width, height=870))
        click("pick:" + kind)
        picker = p.locator("dialog:has(#popup)")
        assert picker.locator(".magnify").count() >= 10
        assert picker.evaluate("d=>d.scrollWidth<=d.clientWidth+1")
        picker.locator('button.tile[aria-pressed="false"]').first.click()
        chosen = picker.locator('button.tile[aria-pressed="true"]')
        assert chosen.count() == 2
        p.reload()
        picker.wait_for()
        assert chosen.count() == 2
        p.locator("#popup img").evaluate_all("imgs=>imgs.forEach(img=>img.loading='eager')")
        p.evaluate("""async()=>{
          await new Promise(resolve=>requestAnimationFrame(resolve));
          await Promise.all([...document.querySelectorAll('#popup img')].map(img=>new Promise((resolve,reject)=>{
            if(img.complete) return img.naturalWidth ? resolve() : reject(Error(img.src));
            const timer=setTimeout(()=>reject(Error('Image timeout '+img.src)),15000);
            img.addEventListener('load',()=>{clearTimeout(timer);resolve()},{once:true});
            img.addEventListener('error',()=>{clearTimeout(timer);reject(Error(img.src))},{once:true});
          })));
        }""")
        p.evaluate("Promise.all([...document.querySelectorAll('#popup img')].map(img=>img.decode()))")
        if width == 1200:
            picker.screenshot(path="check/multi-picker.jpg", quality=92)
        click("preview:0")
        viewer = p.locator("#viewer")
        viewer.wait_for()
        img = p.locator("#previewImage")
        img.evaluate("img=>img.decode()")
        assert viewer.evaluate("d=>d.scrollWidth<=d.clientWidth+1")
        if width == 1200:
            viewer.screenshot(path="check/multi-preview.jpg", quality=90)
        size = img.bounding_box()["width"]
        assert size > 300
        img.click()
        assert img.bounding_box()["width"] >= size * 1.95
        before = img.get_attribute("src")
        p.reload()
        viewer.wait_for()
        assert img.get_attribute("src") == before and img.bounding_box()["width"] >= size * 1.95
        p.keyboard.press("ArrowRight")
        assert img.get_attribute("src") != before
        p.keyboard.press("ArrowLeft")
        assert img.get_attribute("src") == before
        p.keyboard.press("Escape")
        viewer.wait_for(state="hidden")
        assert chosen.count() == 2
        picker.locator(".picker-actions .hot").click()
        picker.wait_for(state="hidden")
    click("go:4")
    p.locator('[data-field="custom"]').fill("พร้อมแล้ว")
    click("go:5")
    click("adrecipe")
    picker.locator(".recipe-card").wait_for()
    click("newRecipe")
    p.locator("#recipePrompt").fill("แบ่งงบให้สินค้าที่เลือกทั้งหมด")
    with patch.object(studio, "agent", return_value=dict(supported=True, name="แบ่งงบตามสินค้า", description="แบ่งงบครบ", budget_basis="selected")):
        click("generateRecipe")
        p.locator("#recipeName").wait_for()
    click("saveRecipe")
    p.locator(".recipe-title").first.get_by_text("แบ่งงบตามสินค้า", exact=False).wait_for()
    assert p.locator("#allocation").inner_text().find("฿800") >= 0
    click("adrecipe")
    assert picker.locator(".recipe-card").count() == 2
    picker.locator('[data-do="recipe:traffic"]').click()
    start_date = p.locator('[data-field="start_date"]')
    start_time = p.locator('[data-field="start_time"]')
    assert start_time.input_value() == "00:00"
    start_date.fill("2020-01-01")
    click("go:6")
    assert p.locator("#schedule-error").is_visible()
    start_date.fill("2099-05-04")
    start_time.fill("15:43")
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    p.locator("main").screenshot(path="check/ad-settings-mobile.jpg", quality=94)
    p.set_viewport_size(dict(width=1200, height=830))
    click("go:2")
    click("selectAll")
    click("go:5")
    assert p.locator(".recipe-diagram b").all_text_contents() == ["1", "10", "20"]
    p.locator("main").screenshot(path="check/ad-settings.jpg", quality=94)
    click("go:6")
    assert p.locator(".scale-examples b").all_text_contents() == ["ปิดชุดโฆษณา", "฿110", "฿170", "฿230"]
    p.locator("main").screenshot(path="check/scale-settings.jpg", quality=94)
    click("rulerecipe")
    click("newScale")
    p.locator("#scalePrompt").fill("เริ่ม 09:30 เพิ่ม 50 บาททุกชิ้น ตรวจทุก 30 นาที")
    sample_rule = dict(scaling.DEFAULT, supported=True, name="สเกลช่วงเช้า", start_time="09:30", interval_minutes=30, increment=50)
    with patch.object(studio, "agent", return_value=sample_rule):
        click("generateScale")
        p.locator("#scaleName").wait_for()
    p.locator('[data-scale="increment"]').fill("40")
    click("saveScale")
    title = p.locator("main .recipe-title").get_by_text("สเกลช่วงเช้า", exact=False)
    title.wait_for()
    p.reload()
    title.wait_for()
    assert p.locator(".scale-metrics b").all_text_contents() == ["09:30", "30 นาที", "+฿40"]
    p.set_viewport_size(dict(width=390, height=870))
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    click("rulerecipe")
    click("scale:daily")
    p.set_viewport_size(dict(width=1200, height=830))
    click("go:2")
    click("clear")
    click("item:0")
    click("go:5")
    click("timing:immediate")
    p.reload()
    p.locator('[data-do="timing:immediate"][aria-pressed="true"]').wait_for()
    assert not start_time.count()
    click("go:6")
    p.locator("main").get_by_text("เริ่มทันทีเมื่อเผยแพร่", exact=True).wait_for()
    click("go:5")
    click("timing:scheduled")
    assert start_time.input_value() == "15:43"
    p.set_viewport_size(dict(width=390, height=870))
    p.locator('[data-field="budget"]').fill("610")
    click("go:0")
    click("new")
    click("go:2")
    keyword.fill("ปีใหม่")
    click("go:0")
    assert len(start.listing()) == 2
    click("open:" + key)
    budget = p.locator('[data-field="budget"]')
    assert budget.input_value() == "610"
    p.evaluate("flushDraft()")
    p.evaluate("localStorage.clear(); sessionStorage.clear()")
    p.reload()
    assert budget.input_value() == "610"
    assert start_date.input_value() == "2099-05-04" and start_time.input_value() == "15:43"
    click("go:6")
    p.locator("main").get_by_text("15:43", exact=False).wait_for()
    click("go:3")
    assert p.locator(".pick-cover img").count() == 2
    assert p.locator(".pick-cover b").all_text_contents() == ["สุ่มจาก 2 เทมเพลต"] * 2
    assert p.evaluate("count()") == 1
    # Include two extra square templates only in the temporary browser's catalog.
    def expanded_catalog(route):
        data = route.fetch().json()
        extra = [t for t in data["styles"] if t.get("formats") == ["carousel"]][:2]
        for t in extra:
            t["formats"].append("square")
        route.fulfill(json=data)

    p.route("**/jobs", expanded_catalog)
    p.reload()
    click("pick:square")
    amount = picker.locator("#styleCount")
    assert amount.get_attribute("max") == "12"
    assert picker.evaluate("d=>d.scrollWidth<=d.clientWidth+1")
    amount.fill("13")
    click("drawStyles")
    assert chosen.count() == 2 and not amount.evaluate("input=>input.validity.valid")
    amount.fill("11")
    amount.press("Enter")
    assert chosen.count() == 11
    assert len(set(p.evaluate("s.styles.square"))) == 11
    click("useStyles")
    assert p.locator('[data-do="pick:square"] img').count() == 1
    assert p.locator('[data-do="pick:square"] b').inner_text() == "สุ่มจาก 11 เทมเพลต"
    click("pick:carousel")
    assert amount.get_attribute("max") == "10" and amount.input_value() == "2"
    amount.fill("3")
    click("drawStyles")
    assert chosen.count() == 3
    picker.screenshot(path="check/style-count-mobile.jpg", quality=92)
    p.set_viewport_size(dict(width=1200, height=870))
    picker.screenshot(path="check/style-count-desktop.jpg", quality=92)
    click("allStyles")
    assert chosen.count() == 10
    amount.fill("4")
    click("useStyles")
    p.reload()
    p.locator(".creative-cards").wait_for()
    assert p.locator(".pick-cover b").all_text_contents() == ["สุ่มจาก 11 เทมเพลต", "สุ่มจาก 4 เทมเพลต"]
    assert p.locator(".pick-cover img").count() == 2
    p.locator("main").screenshot(path="check/style-count-covers.jpg", quality=92)
    p.unroute("**/jobs", expanded_catalog)
    p.evaluate("""() => {
        s.styles = {square:"0", carousel:["2"]};
        store();
        return flushDraft();
    }""")
    p.reload()
    p.locator(".creative-cards").wait_for()
    images = p.locator(".creative-cards .cover img")
    assert images.count() == 2
    assert all("/reference/" in src for src in images.evaluate_all("imgs=>imgs.map(img=>img.src)"))
    assert p.evaluate("Object.values(s.styles).flat().every(id=>data.styles.find(t=>t.id===id)?.preview)")
    p.evaluate("Promise.all([...document.querySelectorAll('.creative-cards img')].map(img=>img.decode()))")
    p.set_viewport_size(dict(width=1200, height=870))
    p.locator("main").screenshot(path="check/restored-covers.jpg", quality=92)
    click("go:0")
    click("open:" + key)
    p.locator(".creative-cards").wait_for()
    assert all("/reference/" in src for src in images.evaluate_all("imgs=>imgs.map(img=>img.src)"))
    p.reload()
    p.locator(".creative-cards").wait_for()
    assert all("/reference/" in src for src in images.evaluate_all("imgs=>imgs.map(img=>img.src)"))
    click("go:6")
    # Accept configuration in the isolated server, with the creation worker disabled.
    with patch.object(studio, "enqueue", return_value=None):
        with p.expect_response(lambda r: r.url.endswith("/action") and r.request.post_data_json["op"] == "create") as response:
            click("start")
        assert response.value.ok
        saved = core.read(core.project(key) / "job.json")
        assert saved["start_at"] == "2099-05-04T15:43:00+07:00" and saved["recipe"] == "traffic"
        assert saved["autopublish"] is False
        assert saved["review_required"] is True
        assert "publish_request" not in saved
        assert saved["rules"]["increment"] == 30 and saved["scale_recipe"]["id"] == "daily"
    folder = core.project(key)
    core.update(folder, state="running", stage="create", message="สร้างลิงก์")
    request = core.verification_request(folder, "links")
    p.reload()
    p.locator('[data-do="focusShopee"]').wait_for()
    p.screenshot(path="check/shopee-alert.jpg", quality=92)
    with p.expect_response(lambda r: r.url.endswith("/action") and r.request.post_data_json["op"] == "focusShopee"):
        click("focusShopee")
    assert core.read(folder / "shopee-focus.json") == request["id"]
    core.clear_verification(folder)
    p.locator(".verification-note").wait_for(state="detached")
    core.update(folder, state="error", stage="create", message="Meta AI ทำงานไม่สำเร็จ")
    p.reload()
    p.get_by_role("heading", name="รอแก้ไขที่ Meta AI", exact=True).wait_for()
    p.get_by_role("button", name="เปิด Meta AI เพื่อแก้ไข").wait_for()
    quota = p.get_by_role("link", name="จัดการโควตา Meta AI", exact=True)
    assert quota.count() == 0
    core.update(folder, state="error", error_code="meta_quota_exhausted", message="Meta AI โควตาการสร้างสื่อไม่เพียงพอ")
    p.reload()
    quota.wait_for()
    assert quota.get_attribute("href") == "https://accountscenter.meta.com/meta_one"
    assert quota.get_attribute("target") == "_blank"
    p.locator("main").screenshot(path="check/repair-meta.jpg", quality=92)
    assert not p.locator('[data-do="openRepair"]').count()
    core.update(folder, state="error", error_code=None, message="Meta AI ต้องเข้าสู่ระบบ")
    p.reload()
    with patch.object(browser, "login") as opened:
        with p.expect_response(lambda r: r.url.endswith("/action") and r.request.post_data_json["op"] == "openRepair"):
            click("openRepair")
        opened.assert_called_once_with("meta", keep_open=True)
    p.reload()
    p.get_by_role("heading", name="รอแก้ไขที่ Meta AI", exact=True).wait_for()
    assert p.locator(".run-list").count() == 1
    assert not p.locator('[data-do="dismissRepair"]').count()
    p.set_viewport_size(dict(width=390, height=870))
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    p.locator("main").screenshot(path="check/repair-meta-mobile.jpg", quality=92)
    with patch.object(browser, "finish_repair") as closed, patch.object(studio, "enqueue") as queue:
        with p.expect_response(lambda r: r.url.endswith("/action") and r.request.post_data_json["op"] == "retry"):
            click("repairRetry")
        queue.assert_called_once_with(folder, "create")
        closed.assert_called_once_with("meta")
    core.update(folder, state="running", stage="create", message="ทำต่อ")
    p.reload()
    core.verification_request(folder, "search")
    p.locator(".verification-note").wait_for()
    assert "ค้นหา" in p.locator(".verification-note").inner_text()
    core.clear_verification(folder)
    p.locator(".verification-note").wait_for(state="detached")
    assert not errors, errors
    print("Verified resume, zoom, count selection above ten, independent formats, single covers and legacy migration")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, patch.object(core, "DATA", Path(tmp)), \
            patch.object(studio, "DATA", Path(tmp)), patch.object(studio, "enqueue", fake_search), \
            patch.object(workflow, "RECIPES", Path(tmp) / "recipes"), \
            patch.object(scaling, "LIB", Path(tmp) / "scale-recipes"), \
            start.ThreadingHTTPServer(("127.0.0.1", 0), start.Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with browser.session() as page:
                check(page, server.server_port)
        finally:
            server.shutdown()
