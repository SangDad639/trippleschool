"""Verify saving rules independently of searching with isolated product fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

import browser
from playwright.sync_api import expect
import core
import discovery
import start
import studio
from test_discovery import BRIEF, fake_agent, fake_feed


def verify():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        accounts = {k: dict(connected=True, label="เชื่อมแล้ว") for k in browser.SERVICES}
        accounts["ads"].update(pages=[dict(id="test", name="เพจทดสอบ")], accounts=["test"])
        with (
            patch.object(core, "DATA", root/"projects"),
            patch.object(studio, "DATA", root/"projects"),
            patch.object(start, "ROOT", root),
            patch.object(studio, "ROOT", root),
            patch.object(start.connections, "status", return_value=accounts),
            patch.object(studio, "agent", side_effect=fake_agent),
            patch.object(studio, "triple", side_effect=fake_feed),
            start.ThreadingHTTPServer(("127.0.0.1", 0), start.Handler) as server,
            browser.session() as page,
        ):
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.set_viewport_size(dict(width=1366, height=900))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator('[data-do="new"]').first.click()
                page.locator("#projectName").fill("ทดสอบกฎ")
                page.locator('[data-do="page:0"]').click()
                page.locator('[data-field="account"]').select_option("test")
                page.locator('[data-do="go:2"]').first.click()
                page.locator('[data-do="searchTab:rules"]').click()
                editor = page.locator('[data-field="discoveryText"]')
                save = page.get_by_role("button", name="บันทึกกฎ", exact=True)
                run = page.get_by_role("button", name="หาเลย", exact=True)
                expect(editor).to_be_visible()
                expect(save).to_have_count(1)
                expect(page.locator('[data-do="exampleDiscovery"]')).to_have_count(0)
                save.click()
                expect(page.locator("#toast")).to_contain_text("กรอกกฎการเลือกสินค้าก่อน")
                assert not list((root/"projects").glob("*/job.json"))
                # Only existing search-only schedules expose the legacy time editor.
                expect(page.locator('[data-do="toggleDiscoveryTime"]')).to_have_count(0)
                key = page.evaluate("s.projectId")
                discovery.save(core.project(key), dict(text=BRIEF, enabled=True, at="07:00"), core.now())
                page.reload()
                expect(editor).to_have_value(BRIEF)
                page.locator('[data-do="toggleDiscoveryTime"]').click()
                page.locator('[data-field="discoveryTime"]').fill("23:50")
                page.locator('[data-do="scheduleDiscovery"]').click()
                expect(page.locator(".loop-info")).to_contain_text("23:50")
                saved = next((root/"projects").glob("*/product-search.json"))
                schedule = core.read(saved)
                editor.fill(BRIEF + " ของใช้ประจำ")
                page.locator('[data-check="rule_extra"]').check()
                page.locator('[data-check="rule_flash"]').check()
                page.locator('[data-field="rule_min_rate"]').fill("8.5")
                save.click()
                expect(page.locator("#toast")).to_contain_text("บันทึกกฎแล้ว")
                assert not list((root/"projects").glob("*/job.json"))
                summary=page.locator(".discovery-summary")
                for label in ("กฎที่บันทึกไว้","99","499","1,000","4.7","10%","15/ชิ้น","Extra Comm","Flash Sale","8.5%"):
                    expect(summary).to_contain_text(label)
                assert core.read(saved)["text"] == BRIEF + " ของใช้ประจำ"
                assert core.read(saved)["query"] == schedule["query"]
                assert core.read(saved)["rule_filters"] == dict(extra=True, flash=True, min_rate=8.5)
                page.reload()
                expect(editor).to_have_value(BRIEF + " ของใช้ประจำ")
                expect(page.locator('[data-check="rule_extra"]')).to_be_checked()
                expect(page.locator('[data-check="rule_flash"]')).to_be_checked()
                expect(page.locator('[data-field="rule_min_rate"]')).to_have_value("8.5")
                run.click()
                expect(page.locator(".product .offer")).to_have_count(1)
                expect(editor).to_be_visible()
                expect(editor).to_have_value(BRIEF + " ของใช้ประจำ")
                expect(page.locator(".discovery-summary")).to_contain_text("กฎของผลรอบนี้")
                expect(page.locator(".discovery-summary")).to_contain_text("★ ≥ 4.7")
                expect(page.locator(".discovery-summary")).to_contain_text("Extra Comm")
                expect(page.locator(".discovery-summary")).to_contain_text("Flash Sale")
                expect(page.locator(".discovery-summary")).to_contain_text("คอมขั้นต่ำ 8.5%")
                expect(page.locator(".discovery-summary .line")).to_have_count(1)
                assert core.read(saved)["text"] == BRIEF + " ของใช้ประจำ"
                assert core.read(saved)["query"] == schedule["query"]
                assert core.read(saved)["at"] == "23:50"
                assert len(list((root/"projects").glob("*/job.json"))) == 1
                page.reload()
                expect(editor).to_have_value(BRIEF + " ของใช้ประจำ")
                expect(run).to_be_visible()
                page.screenshot(path=root/"rules-simple.png", full_page=True)
                page.set_viewport_size(dict(width=390, height=850))
                expect(editor).to_be_visible()
                expect(run).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not errors, errors
            finally:
                page.goto("about:blank")
                server.shutdown()
    print("Compact rule editor passed")


if __name__ == "__main__":
    verify()
