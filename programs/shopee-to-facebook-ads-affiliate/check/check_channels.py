"""Exercise two independent channels without contacting third-party services."""
import io,sys,threading
from pathlib import Path
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import browser,start,core,test_routine

fixture=test_routine.DailyProject()
fixture.setUp()
try:
    with start.StudioServer(("127.0.0.1",0),start.Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with browser.session() as p:
            p.set_default_timeout(4000)
            errors=[]
            p.on("pageerror",lambda e:errors.append(str(e)))
            p.route("https://**/*",lambda r:r.abort())
            ads=dict(connected=True,pages=[dict(id="1",name="Page A")],accounts=["765"])
            p.route("**/connections",lambda r:r.fulfill(json=dict(ads=ads,meta=dict(connected=True),shopee=dict(connected=True))))
            p.goto(f"http://127.0.0.1:{server.server_port}/")
            def click(cmd):
                p.locator('[data-do="'+cmd+'"]').first.click()
            for i in (1,2):
                click("new")
                p.locator("#projectName").fill("ช่อง "+str(i))
                if i==1:
                    f=io.BytesIO()
                    Image.new("RGB",(400,200),"green").save(f,"PNG")
                    p.locator('[value=file]').check()
                    p.locator("#channelFile").set_input_files(dict(name="cover.png",mimeType="image/png",buffer=f.getvalue()))
                    p.locator("#channelPreview img").wait_for()
                    p.screenshot(path="check/channel.png")
                click("createChannel")
                p.locator('[data-field=account]').wait_for()
                assert p.locator('[data-field=account]').input_value()==""
                assert p.evaluate("!s.page && !s.keyword && !s.keys.length && s.budget===800 && !channelSearch().text")
                if i==1:
                    click("page:0")
                    p.locator('[data-field=account]').select_option("765")
                    click("go:2")
                    p.evaluate("async()=>await updateSearch('saveRule',{text:'Rule A'})")
                    first=p.evaluate('s.projectId')
                click("go:0")
                p.locator(".job-tile").first.wait_for()
            p.reload()
            p.locator('.job-tile img[src^="/channel-cover/"]').wait_for()
            assert p.locator('.job-tile img').first.evaluate("async e=>{await e.decode();return e.naturalWidth}") == 320
            click("open:"+first)
            p.locator(".search-controls").wait_for()
            assert p.evaluate("s.account==='765' && s.page==='1' && channelSearch().text==='Rule A'")
            assert not errors,errors
            print("Two channels, upload, reload and isolated settings OK")
        server.shutdown()
finally:
    fixture.doCleanups()
