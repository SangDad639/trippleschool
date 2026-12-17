"""Exercise the review/approval UI with local fixture images and no external services."""
import sys
import threading
from PIL import Image
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import browser,core,start,studio,workflow,scaling
from test_post_review import PostReview

fixture=PostReview()
fixture.setUp()
def enqueue(d,stage):
    if stage=="regenerate":
        request=core.read(d/"regeneration.json")
        folder=d/"retakes"/request["revision"]
        folder.mkdir(parents=True)
        for i in request["indices"]:
            filename="square.jpg" if request["kind"]=="square" else f"{i+1}.jpg"
            Image.new("RGB",(1080,1080),"blue").save(folder/filename)
        request["state"]="ready"
        core.write(d/"regeneration.json",request)
        core.update(d,state="ready",stage="review",message="Fixture images ready; no Meta AI call")
        return
    assert stage=="publish"
    core.update(d,state="queued",stage="publish",message="Fixture queued; no external publication")
try:
    with patch.object(core,"DATA",fixture.d.parent),patch.object(studio,"DATA",fixture.d.parent), \
            patch.object(studio,"enqueue",enqueue), \
            start.ThreadingHTTPServer(("127.0.0.1",0),start.Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with browser.session() as p:
                errors=[]
                p.on("pageerror",lambda e:errors.append(str(e)))
                p.set_default_timeout(10000)
                p.set_viewport_size(dict(width=1280,height=950))
                states={key:dict(connected=True) for key in ("ads","shopee","meta")}
                states["ads"].update(pages=[dict(id="fb",name="เพจทดสอบ")],accounts=["12345"])
                p.route("**/connections",lambda r:r.fulfill(json=states))
                p.route("https://**/*",lambda r:r.abort())
                p.goto(f"http://127.0.0.1:{server.server_port}/")
                p.locator('[data-do="open:'+fixture.d.name+'"]').click()
                p.locator('[data-do="review"]').click()
                p.get_by_role("heading",name="ตรวจโพสต์ก่อนยิงแอด",exact=True).wait_for()
                assert p.locator('.review-card').count()==2
                assert p.locator('.planned-campaign').count()==1
                assert p.locator('.adset-card').count()==1
                assert p.locator('.review-images button').count()==5
                approve=p.locator('[data-do="approveReview"]')
                browser.expect(approve).to_be_enabled()
                p.locator('[data-do="reviewImage:1,2"]').click()
                browser.expect(p.locator('#previewImage')).to_have_attribute('src',"/media/"+fixture.d.name+"/"+fixture.tag+"/3.jpg")
                p.keyboard.press("Escape")
                p.locator('[data-do="reviewFilter:carousel"]').click()
                assert p.locator('.review-card').count()==1
                p.reload()
                p.get_by_role("heading",name="ตรวจโพสต์ก่อนยิงแอด",exact=True).wait_for()
                assert p.locator('.review-card').count()==1
                p.locator('[data-do="reviewFilter:all"]').click()
                p.locator('[data-do="editPost:0"]').click()
                p.locator('#postHeadline').fill('พาดหัวที่แก้ไข')
                p.locator('#postCaption').fill('แคปชันที่แก้จากหน้าตรวจ')
                p.locator('#postLink').fill('https://s.shopee.co.th/edited')
                upload=fixture.d/'upload.png'
                Image.new('RGB',(800,400),'red').save(upload)
                with p.expect_file_chooser() as chooser:
                    p.locator('[data-do="replaceReviewImage:0"]').click()
                chooser.value.set_files(str(upload))
                p.locator('.post-edit-images img[src^="data:image/"]').wait_for()
                p.locator('[data-do="saveReviewPost"]').click()
                browser.expect(p.locator('dialog:has(#popup)')).not_to_be_visible()
                saved_plan=core.read(fixture.d/'campaign.json')
                assert saved_plan['sets'][0]['ads'][0]['headline']=='พาดหัวที่แก้ไข'
                assert 'https://s.shopee.co.th/edited' in saved_plan['sets'][0]['ads'][0]['caption']
                with Image.open(fixture.d/fixture.tag/'square.jpg') as saved_image:
                    assert saved_image.size==(1080,1080) and saved_image.getpixel((540,540))[0]>240
                p.locator('[data-do="editPost:1"]').click()
                before=(fixture.d/fixture.tag/'2.jpg').read_bytes()
                p.locator('[data-do="moveReviewImage:0,1"]').click()
                p.locator('[data-do="saveReviewPost"]').click()
                browser.expect(p.locator('dialog:has(#popup)')).not_to_be_visible()
                assert (fixture.d/fixture.tag/'1.jpg').read_bytes()==before
                p.locator('[data-do="regenPost:1"]').click()
                p.locator('#regenerationScope').select_option('1')
                p.locator('#regenerationPrompt').fill('ฉากสว่างขึ้น')
                p.locator('[data-do="startRegeneration"]').click()
                p.locator('[data-do="showRetake"]').wait_for()
                browser.expect(approve).to_be_disabled()
                p.locator('[data-do="showRetake"]').click()
                assert p.locator('.retake-pair img').count()==2
                p.locator('[data-do="chooseRetake:use"]').click()
                browser.expect(p.locator('dialog:has(#popup)')).not_to_be_visible()
                browser.expect(approve).to_be_enabled()
                p.locator('main').screenshot(path="check/post-review-desktop.jpg",quality=90)
                p.set_viewport_size(dict(width=390,height=870))
                assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
                p.locator('main').screenshot(path="check/post-review-mobile.jpg",quality=90)
                image=fixture.d/fixture.tag/"square.jpg"
                original=image.read_bytes()
                image.unlink()
                p.locator('[data-do="review"]').click()
                browser.expect(approve).to_be_disabled()
                image.write_bytes(original)
                p.locator('[data-do="review"]').click()
                browser.expect(approve).to_be_enabled()
                approve.click()
                p.locator('[data-do="review"]').wait_for(state="detached")
                saved=core.read(fixture.d/"job.json")
                assert saved['autopublish'] and saved['review_required']
                assert (fixture.d/"post-approval.json").exists()
                assert core.read(fixture.d/"status.json")["state"]=="queued"
                p.locator(".run-notice").wait_for()
                assert not p.locator("footer").is_visible()
                assert p.locator('[data-do="go:8"]').is_disabled()
                core.update(fixture.d,state="running",stage="publish",phase="audit",audited=0,message="ตรวจแบบร่าง Ads Manager ชุด 1 / 1")
                p.get_by_text("กำลังเตรียมเผยแพร่โฆษณา",exact=True).wait_for()
                assert "สร้างโฆษณาใน Meta" in p.locator(".run-list .current").inner_text()
                assert p.locator(".run-list li").count()==5
                assert "ตรวจสินค้า Shopee" not in p.locator("main").inner_text()
                core.update(fixture.d,state="error",phase="audit",message="Ads Manager ต้องตรวจแบบร่าง")
                p.locator('[data-do="backToReview"]').wait_for()
                assert not p.locator('dialog[open]').count()
                assert not p.locator('[data-do="repairRetry"]').count()
                assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
                (fixture.d/"publishing.lock").touch()
                p.reload()
                p.get_by_text("ยังยืนยันผลจาก Meta ไม่ได้").wait_for()
                assert not p.locator('[data-do="preflight"]').count()
                core.write(fixture.d/"published.json",dict(driver="meta-ui"))
                core.update(fixture.d,state="ready",phase="sent")
                p.reload()
                p.locator('main [data-do="go:8"]').click()
                p.get_by_text("ส่งให้ Meta แล้ว · ยังไม่มีรายงาน").wait_for()
                assert not errors,errors
                print("Verified plan hierarchy, compact posts, editing, image order, regeneration comparison, resume and approval. No external generation or publication.")
        finally:
            server.shutdown()
finally:
    fixture.doCleanups()
