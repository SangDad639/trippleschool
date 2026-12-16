"""Verify automatic connection states and migration using isolated account fixtures."""

from pathlib import Path
import json
import tempfile
import threading
from unittest.mock import patch
import core
import studio
import start
import browser
from playwright.sync_api import expect

check = core.ROOT / "check"
check.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as temp:
    with (
        patch.object(core, "DATA", Path(temp)),
        patch.object(studio, "DATA", Path(temp)),
    ):
        hidden = studio.create(dict(mode="sample", keyword="Archived demo"))
        assert start.listing() == []
        try:
            start.view(hidden.name)
        except ValueError:
            pass
        else:
            raise AssertionError("Demo remained accessible")
        with patch.object(studio, "enqueue") as enqueue:
            try:
                start.action(dict(op="new", mode="sample", keyword="blocked"))
            except ValueError:
                pass
            else:
                raise AssertionError("Web accepted demo job")
            enqueue.assert_not_called()
        server = start.ThreadingHTTPServer(("127.0.0.1", 0), start.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        states = {
            key: dict(connected=False, label="ยังไม่เชื่อมต่อ") for key in browser.SERVICES
        }

        def login_account(service):
            states[service] = dict(connected=False, label="รอเข้าสู่ระบบ")

        def make_page(name, bio, category):
            item = dict(id="created", name=name)
            states["ads"]["pages"].append(item)
            states["ads"]["newPage"] = "created"
            return dict(label="สร้างเพจแล้ว", page=item)

        try:
            with (
                patch.object(
                    start.connections, "login", side_effect=login_account
                ) as login,
                patch.object(start.connections, "status", side_effect=lambda: states),
                patch.object(start.page_setup, "run", side_effect=make_page),
                browser.session() as page,
            ):
                page.set_viewport_size(dict(width=1366, height=768))
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.add_init_script(
                    "if (!localStorage.getItem('migration-tested')) {"
                    "localStorage.setItem('affiliate.wizard2', JSON.stringify({"
                    "mode:'sample',n:1,page:'1',account:'Fake account',"
                    "links:{shopee:'fake',ads:'fake',meta:'fake'},"
                    "pages:[{id:'1',name:'Fake page'}]}));"
                    "localStorage.setItem('migration-tested','1');}"
                )
                page.goto(url)
                expect(page.get_by_text("Shopee + Codex", exact=True)).to_be_visible()
                expect(page.get_by_text("Archived demo")).to_have_count(0)
                page.locator('[data-do="new"]').first.click()
                expect(page.locator('[data-field="mode"] option')).to_have_count(2)
                for text in ("โหมดตัวอย่าง", "เชื่อมตัวอย่าง", "Fake page", "Fake account"):
                    expect(page.get_by_text(text, exact=False)).to_have_count(0)
                expect(page.locator('[data-do="login:shopee"]')).to_have_text(
                    "เข้าสู่ระบบ"
                )
                page.screenshot(path=check / "accounts-live.png")
                expect(page.locator('[data-do^="scan:"]')).to_have_count(0)
                expect(page.locator('[data-do="login:all"]')).to_have_count(0)
                expect(page.locator('[data-do="login:meta"]')).to_be_disabled()
                expect(page.locator('[data-do="login:meta"]')).to_have_text(
                    "เชื่อม Facebook ก่อน"
                )
                page.locator('[data-do="login:shopee"]').click()
                expect(page.locator("#toast")).to_contain_text("อัตโนมัติ")
                login.assert_called_with("shopee")
                states["shopee"] = dict(connected=True, label="เชื่อมแล้ว")
                expect(page.locator('[data-status="shopee"]')).to_have_text(
                    "เชื่อมแล้ว", timeout=8000
                )
                expect(page.locator('[data-do="login:shopee"]')).to_have_count(0)
                for service in ("ads", "meta"):
                    if service == "meta":
                        expect(page.locator('[data-do="login:meta"]')).to_be_enabled()
                    page.locator(f'[data-do="login:{service}"]').click()
                    login.assert_called_with(service)
                    states[service] = dict(connected=True, label="เชื่อมแล้ว")
                    if service == "ads":
                        states[service].update(
                            pages=[],
                            accounts=["fixture-account"],
                        )
                    expect(page.locator(f'[data-status="{service}"]')).to_have_text(
                        "เชื่อมแล้ว", timeout=8000
                    )
                states["ads"]["pages"] = [
                    dict(id="fixture-page", name="เพจทดสอบ"),
                    dict(id="second-page", name="เพจที่สอง"),
                ]
                expect(page.locator('[data-do="page:0"]')).to_contain_text(
                    "เพจทดสอบ", timeout=8000
                )
                page.locator('[data-do="page:1"]').click()
                expect(page.locator('[data-do="page:1"]')).to_have_class("on")
                state = json.loads(
                    page.evaluate("localStorage.getItem(projectKey(s.projectId))")
                )["state"]
                assert state["page"] == "second-page"
                page.route(
                    "https://static.xx.fbcdn.net/avatar.jpg",
                    lambda route: route.fulfill(
                        path=str(core.ROOT / "hero.svg"), content_type="image/svg+xml"
                    ),
                )
                states["ads"]["pages"] = [
                    dict(
                        id=f"page-{i}",
                        name=f"เพจลำดับที่ {i + 1}",
                        picture="https://static.xx.fbcdn.net/avatar.jpg",
                    )
                    for i in range(14)
                ]
                expect(page.locator(".page-list button")).to_have_count(
                    14, timeout=8000
                )
                expect(page.locator(".page-avatar img").first).to_be_visible()
                page.locator(".page-avatar img").first.evaluate("i => i.decode()")
                assert page.locator(".page-list").evaluate(
                    "e => e.clientHeight <= 280 && e.scrollHeight > e.clientHeight"
                )
                page.locator('[data-do="page:13"]').click()
                expect(page.locator('[data-do="page:13"]')).to_have_attribute(
                    "aria-pressed", "true"
                )
                assert page.locator(".page-list").evaluate("e => e.scrollTop > 0")
                page.screenshot(path=check / "page-list-scroll.png")
                page.screenshot(path=check / "accounts-auto.png")
                page.locator('[data-do="newPage"]').click()
                for key, value in dict(
                    newName="เพจใหม่", category="สินค้า/บริการ", bio="รวมโปร"
                ).items():
                    page.locator(f'[data-field="{key}"]').fill(value)
                page.locator('[data-do="createPage"]').click()
                page.screenshot(path=check / "page-confirm.png")
                page.locator('[data-do="confirmPage"]').click()
                expect(page.locator('[data-do="page:0"]')).to_contain_text("เพจใหม่")
                expect(page.locator('[data-do="page:0"]')).to_have_class("on")
                page.locator("footer button").last.click()
                expect(page.locator('[data-do="search"]')).to_be_visible()
                candidates = [
                    dict(
                        key="one",
                        name="สินค้า A",
                        price=100,
                        rate=20,
                        sold=5,
                        estimate=20,
                    ),
                    dict(
                        key="two",
                        name="สินค้า B",
                        price=300,
                        rate=10,
                        sold=50,
                        estimate=30,
                    ),
                    dict(
                        key="three",
                        name="สินค้า C",
                        price=200,
                        rate=30,
                        sold=20,
                        estimate=60,
                    ),
                ]
                page.route(
                    "**/action", lambda route: route.fulfill(json=dict(id="aaa123aaa123"))
                )
                page.route(
                    "**/job/aaa123aaa123",
                    lambda route: route.fulfill(
                        json=dict(
                            job=dict(
                                keyword="เครื่องใช้ไฟฟ้า",
                                min_rate=0,
                                extra=False,
                                flash=False,
                            ),
                            status=dict(state="choosing", message="เลือกสินค้า"),
                            keywords=["เครื่องใช้ไฟฟ้า", "คำค้นเบื้องหลัง"],
                            candidates=candidates,
                        )
                    ),
                )
                page.locator('[data-do="search"]').click()
                expect(page.locator(".catalog-main")).not_to_contain_text("คำค้นเบื้องหลัง")
                expect(page.locator(".catalog-main")).not_to_contain_text("/100")
                for sort, name in [
                    ("sold", "สินค้า B"),
                    ("rate", "สินค้า C"),
                    ("price_asc", "สินค้า A"),
                    ("price_desc", "สินค้า B"),
                    ("estimate", "สินค้า C"),
                ]:
                    page.locator('[data-field="sort"]').select_option(sort)
                    expect(page.locator(".product .title").first).to_have_text(name)
                page.locator('[data-field="selection_count"]').fill("2")
                page.locator('[data-field="selection_count"]').press("Tab")
                page.locator('[data-do="best"]').click()
                expect(page.locator(".product button.on")).to_have_count(2)
                page.locator('[data-field="sort"]').select_option("price_asc")
                page.locator('[data-do="item:0"]').click()
                expect(page.locator(".product button.on")).to_have_count(2)
                page.locator('[data-field="selection_count"]').fill("1")
                page.locator('[data-field="selection_count"]').press("Tab")
                expect(page.locator(".product button.on")).to_have_count(1)
                page.locator('[data-field="selection_count"]').fill("99")
                page.locator('[data-field="selection_count"]').press("Tab")
                expect(page.locator('[data-field="selection_count"]')).to_have_value(
                    "10"
                )
                page.locator('[data-field="selection_count"]').fill("1")
                page.locator('[data-field="selection_count"]').press("Tab")
                expect(page.get_by_role("button", name="เลือกครบแล้ว")).to_be_disabled()
                selection_before = page.locator(
                    ".product button.on .title"
                ).inner_text()
                page.locator('[data-field="more_keywords"]').fill("หม้อทอด, เตาอบ")
                candidates.append(
                    dict(
                        key="four",
                        name="สินค้า D",
                        price=250,
                        rate=25,
                        sold=30,
                        estimate=62.5,
                    )
                )
                with page.expect_request(
                    lambda request: (
                        request.method == "POST" and request.url.endswith("/action")
                        and request.post_data_json["op"] == "extend"
                    )
                ) as extension:
                    page.locator('[data-do="extend"]').click()
                assert extension.value.post_data_json["op"] == "extend"
                assert extension.value.post_data_json["keywords"] == ["หม้อทอด", "เตาอบ"]
                expect(page.locator(".product button")).to_have_count(4)
                expect(page.locator(".product button.on .title")).to_have_text(
                    selection_before
                )
                page.locator('[data-do="quantity:up"]').click()
                page.locator('[data-do="best"]').click()
                expect(page.locator(".product button.on")).to_have_count(2)
                expect(page.locator(".basket-items > div").first).to_contain_text(selection_before)
                page.locator('[data-do="scope:picked"]').click()
                expect(page.locator(".product button")).to_have_count(2)
                page.locator('[data-do="remove:0"]').click()
                expect(page.locator(".product button")).to_have_count(1)
                page.locator('[data-do="freshSearch"]').click()
                page.locator('[data-field="keyword"]').fill("ทดสอบ")
                page.locator('[data-do="cancelSearch"]').click()
                expect(page.locator(".product button.on")).to_have_count(1)
                page.locator('[data-do="scope:all"]').click()
                expect(page.locator("main")).not_to_contain_text("/100")
                page.screenshot(path=check / "catalog-desktop.png")
                page.set_viewport_size(dict(width=390, height=844))
                page.screenshot(path=check / "product-sort-mobile.png")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                page.set_viewport_size(dict(width=1366, height=768))
                page.locator('[data-do="go:1"]').first.click()
                states["shopee"] = dict(connected=False, label="รอเข้าสู่ระบบ")
                expect(page.locator('[data-do="login:shopee"]')).to_be_visible(
                    timeout=8000
                )
                page.reload()
                expect(page.locator('[data-field="mode"]')).to_have_value("codex")
                state = json.loads(
                    page.evaluate("localStorage.getItem(projectKey(s.projectId))")
                )["state"]
                assert "links" not in state
                assert not page.evaluate("s.links.shopee")
                page.set_viewport_size(dict(width=390, height=844))
                page.screenshot(path=check / "accounts-live-mobile.png")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                assert not errors, errors
        finally:
            server.shutdown()
            server.server_close()
print(
    "Demo cleared, redundant buttons removed, automatic sign-in, page selection and logout states, desktop and mobile OK"
)
