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
            ads=dict(connected=True,pages=[dict(id="1",name="Page A"),dict(id="2",name="Page B")],accounts=["765"])
            p.route("**/connections",lambda r:r.fulfill(json=dict(ads=ads,meta=dict(connected=True),shopee=dict(connected=True))))
            p.goto(f"http://127.0.0.1:{server.server_port}/")
            def click(cmd):
                p.locator('[data-do="'+cmd+'"]').first.click()
            click("new")
            click("go:9")
            assert "เลือกเพจ" in p.locator("#toast").inner_text()
            click("page:0")
            assert p.locator("#projectName").input_value()=="Page A"
            click("page:1")
            assert p.locator("#projectName").input_value()=="Page B"
            p.locator("[value=file]").check()
            p.locator("#projectName").fill("ชื่อของฉัน")
            p.get_by_text("ดึงข้อมูลเพจ",exact=True).click()
            assert p.locator("#projectName").input_value()=="Page B"
            click("go:0")
            assert not list(core.DATA.glob("*/draft.json"))
            for i in (1,2):
                click("new")
                p.locator('[data-field=account]').wait_for()
                assert p.locator('[data-field=account]').input_value()==""
                assert p.evaluate("!s.page && !s.keyword && !s.keys.length && s.unitBudget===80 && !channelSearch().text")
                p.locator("#projectName").fill("ช่อง "+str(i))
                if i==1:
                    f=io.BytesIO()
                    Image.new("RGB",(400,200),"green").save(f,"PNG")
                    p.locator('[value=file]').check()
                    p.locator("#channelFile").set_input_files(dict(name="cover.png",mimeType="image/png",buffer=f.getvalue()))
                    p.locator("#channelPreview img").wait_for()
                    p.screenshot(path="check/channel.png")
                click("page:1")
                p.locator('[data-field=account]').select_option("765")
                ads["label"]="connected "+str(i)
                p.evaluate("syncConnections()")
                assert p.locator("#projectName").input_value()=="ช่อง "+str(i)
                if i==1:
                    assert p.locator("#channelFile").evaluate("e=>e.files[0].name")=="cover.png"
                    assert p.locator("#channelPreview img").evaluate("async e=>{await e.decode();return e.naturalWidth}") == 400
                    click("page:0")
                    click("go:2")
                    p.locator(".search-controls").wait_for()
                    p.evaluate("async()=>await updateSearch('saveRule',{text:'Rule A'})")
                    first=p.evaluate('s.projectId')
                else:
                    click("go:9")
                    p.locator('[data-check="dailyRun"]').wait_for()
                click("go:0")
                p.locator(".job-tile").first.wait_for()
            p.reload()
            p.locator('.job-tile img[src^="/channel-cover/"]').wait_for()
            assert p.locator('.job-tile img').first.evaluate("async e=>{await e.decode();return e.naturalWidth}") == 320
            click("manage:"+first)
            click("editChannel:"+first)
            assert p.locator("#projectName").input_value()=="ช่อง 1"
            assert p.locator("[value=file]").is_checked()
            p.locator("#projectName").fill("ช่องที่เปลี่ยนชื่อ")
            click("saveProfile")
            p.get_by_role("heading",name="ช่องที่เปลี่ยนชื่อ").wait_for()
            assert p.locator("#channelPreview img").evaluate("async e=>{await e.decode();return e.naturalWidth}") == 320
            click("go:0")
            p.get_by_text("ช่องที่เปลี่ยนชื่อ",exact=True).wait_for()
            click("open:"+first)
            p.locator(".account-layout").wait_for()
            click("go:2")
            p.locator(".search-controls").wait_for()
            assert p.evaluate("s.account==='765' && s.page==='1' && channelSearch().text==='Rule A'")
            assert not errors,errors
            print("Two channels, upload, reload and isolated settings OK")
        server.shutdown()
finally:
    fixture.doCleanups()
