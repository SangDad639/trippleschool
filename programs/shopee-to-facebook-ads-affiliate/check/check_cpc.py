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
        p.evaluate("""()=>{Object.assign(s,{n:6,keys:['1','2'],start_mode:'immediate'});render(false)}""")
        assert not p.locator('[data-field=campaignOpen]').count()
        p.locator('[data-check=campaignHours]').check()
        assert p.locator('[data-field=campaignClose]').input_value()=='20:00'
        p.locator('[data-field=cpcMax]').fill('2.75')
        assert p.evaluate("cpcRules().maximum")==2.75
        p.screenshot(path="check/cpc-screen.png")
        p.set_viewport_size(dict(width=390,height=844))
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        p.locator('[data-check=campaignHours]').uncheck()
        assert not p.evaluate("cpcRules().scheduled")
        p.evaluate("""()=>{job={job:{keyword:'ทดสอบ'},status:{state:'error',stage:'publish'},campaign:{sets:[],initial:800},publish_pending:true,ads_draft:{campaign:'456'}};go(7)}""")
        p.locator('[data-do="go:6"]').last.click()
        p.locator('[data-do=attachCpc]').wait_for()
        assert not p.locator('[data-do=start]').count()
        assert not errors, errors
        print('CPC UI OK')
    server.shutdown()
