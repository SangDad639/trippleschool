"""Delete only a temporary local project through its typed confirmation dialog."""
import sys
import threading
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import browser,core,start
import test_project_delete

fixture=test_project_delete.ProjectDeletion()
fixture.setUp()
try:
    with start.ThreadingHTTPServer(("127.0.0.1",0),start.Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with browser.session() as page:
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.route("https://**/*",lambda r:r.abort())
                page.route("**/connections",lambda r:r.fulfill(json={}))
                page.set_viewport_size(dict(width=1200,height=850))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.get_by_role("button",name="หน้าแรก",exact=True).click()
                tile=page.locator(".job-tile")
                tile.get_by_role("button",name="ลบ",exact=True).click()
                field=page.locator("#deleteConfirmation")
                field.wait_for()
                confirm=page.locator('[data-do="confirmDeleteProject"]')
                browser.expect(confirm).to_be_disabled()
                field.fill("ลบ")
                browser.expect(confirm).to_be_disabled()
                page.get_by_role("button",name="ยกเลิก",exact=True).click()
                browser.expect(tile).to_have_count(1)
                tile.get_by_role("button",name="ลบ",exact=True).click()
                phrase=page.locator(".delete-challenge").inner_text()
                field.fill(phrase)
                browser.expect(confirm).to_be_enabled()
                page.set_viewport_size(dict(width=390,height=850))
                assert page.locator('dialog[open]').evaluate("d=>d.scrollWidth<=d.clientWidth+1")
                page.locator('dialog[open]').screenshot(path="check/project-delete-dialog.png")
                confirm.click()
                browser.expect(tile).to_have_count(0)
                page.reload()
                browser.expect(tile).to_have_count(0)
                assert not fixture.d.exists()
                assert len(list((core.DATA/".trash").iterdir()))==1
                assert not errors,errors
                print("Verified typed confirmation, cancel, deletion, mobile dialog and no resurrection after reload. Only a temporary fixture was removed.")
        finally:
            server.shutdown()
finally:
    fixture.doCleanups()
