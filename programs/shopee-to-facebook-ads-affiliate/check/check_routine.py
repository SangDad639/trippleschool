import sys,threading
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import browser,start,core,test_routine
fixture=test_routine.DailyProject()
fixture.setUp()
try:
    fixture.enable(publish=False)
    with start.StudioServer(("127.0.0.1",0),start.Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with browser.session() as p:
            errors=[]
            p.on("pageerror",lambda e:errors.append(str(e)))
            p.route("https://**/*",lambda r:r.abort())
            p.route("**/connections",lambda r:r.fulfill(json={}))
            p.set_viewport_size(dict(width=1366,height=768))
            p.goto(f"http://127.0.0.1:{server.server_port}/")
            p.locator('.job-menu').click()
            p.locator('#projectName').fill("ของขวัญ · ปีใหม่")
            p.locator('[data-do^="rename:"]').click()
            p.get_by_text("ของขวัญ · ปีใหม่").wait_for()
            p.locator('.loop-on').click()
            p.locator('#loopMethod').select_option('rules')
            p.locator('#loopText').fill("ของใช้ในบ้าน ราคา 99–499 บาท คะแนน 4.7 ขึ้นไป")
            p.locator('#loopDup').select_option('never')
            assert not p.locator('#loopDays').is_visible()
            p.locator('#loopPublish').check()
            p.screenshot(path="check/routine.png")
            p.locator('[data-do=saveRoutine]').click()
            p.locator("dialog[open]").wait_for(state="hidden")
            p.reload()
            p.locator('.loop-on').click()
            assert p.locator('#loopPublish').is_checked()
            assert p.locator('#loopDup').input_value()=='never'
            p.set_viewport_size(dict(width=390,height=844))
            assert p.locator("dialog[open]").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            p.locator('[data-do^="pauseRoutine:"]').click()
            p.get_by_text('พักอยู่ · ตั้งค่า').wait_for()
            assert not core.read(fixture.d/"routine.json")["enabled"]
            assert not errors,errors
            print("Daily settings, name, save, reload and pause OK")
        server.shutdown()
finally:
    fixture.doCleanups()


