import sys,threading
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import browser,start
with patch.object(start,"listing",return_value=[]),start.StudioServer(("127.0.0.1",0),start.Handler) as server:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    with browser.session() as p:
        errors=[]
        p.on("pageerror",lambda e:errors.append(str(e)))
        p.route("https://**/*",lambda r:r.abort())
        p.route("**/connections",lambda r:r.fulfill(json={}))
        p.route("**/action",lambda r:r.fulfill(json={"ok":True}))
        p.set_viewport_size(dict(width=1366,height=768))
        p.goto(f"http://127.0.0.1:{server.server_port}/")
        p.locator('nav button').first.wait_for()
        p.evaluate("""()=>{Object.assign(s,{n:5,keys:['1','2','3'],start_mode:'scheduled'});render(false)}""")
        assert p.locator('[data-field=unitBudget]').input_value()=="80"
        assert "฿240" in p.locator("#allocation").inner_text()
        p.locator('[data-field=unitBudget]').fill("90")
        assert p.locator("#budget").inner_text()=="฿270"
        assert p.locator("#campaignBudget").inner_text()=="฿270"
        p.locator('[data-field=start_time]').click()
        wheels=p.locator(".clock-wheel")
        wheels.first.press("ArrowDown")
        wheels.last.press("End")
        p.locator("[data-accept]").click()
        assert p.locator('[data-field=start_time]').input_value()=="01:59"
        assert not p.locator('[data-field=campaignOpen]').count()
        p.locator('[data-do="hours:on"]').click()
        assert p.locator('[data-field=campaignClose]').input_value()=='20:00'
        p.locator('[data-field=campaignOpen]').click()
        wheels.first.hover()
        p.mouse.wheel(0,204)
        p.wait_for_function("document.querySelector('.clock-wheel').scrollTop>0")
        p.wait_for_timeout(350)
        p.locator("[data-accept]").click()
        assert p.locator('[data-field=campaignOpen]').input_value()!="00:00"
        assert "วันถัดไป" in p.locator("#hoursNote").inner_text()
        p.locator('[data-field=cpcMax]').fill('2.75')
        assert p.evaluate("cpcRules().maximum")==2.75
        p.locator('[data-check=cpcNoMin]').check()
        assert p.evaluate("cpcRules().minimum") is None
        assert p.locator('[data-field=cpcMin]').is_disabled()
        p.locator("main").screenshot(path="check/cpc-screen.png")
        p.locator('[data-field=campaignClose]').click()
        p.screenshot(path="check/cpc-time.png")
        wheels.last.press("Escape")
        p.locator(".clock-pop").wait_for(state="hidden")
        assert p.locator('[data-field=campaignClose]').input_value()=='20:00'
        p.set_viewport_size(dict(width=390,height=844))
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        p.locator("main").screenshot(path="check/cpc-mobile.png")
        p.locator('[data-check=cpcNoMin]').uncheck()
        assert p.evaluate("cpcRules().minimum")==20
        p.locator('[data-do="hours:off"]').click()
        assert not p.evaluate("cpcRules().scheduled")
        p.evaluate("s.start_mode='immediate'")
        p.evaluate("""()=>{job={job:{keyword:'ทดสอบ'},status:{state:'error',stage:'publish'},campaign:{sets:[],initial:800},publish_pending:true,ads_draft:{campaign:'456'}};go(7)}""")
        p.locator('[data-do="go:6"]').last.click()
        p.locator('[data-do=attachCpc]').wait_for()
        assert not p.locator('[data-do=start]').count()
        assert not errors, errors
        print('CPC UI OK')
    server.shutdown()
