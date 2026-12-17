from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import browser

with browser.session() as p:
    p.set_viewport_size(dict(width=1210,height=890))
    p.route("**/connections", lambda r: r.fulfill(json={}))
    errors=[]
    p.on("pageerror",lambda e: errors.append(str(e)))
    p.goto("http://127.0.0.1:8862/?v=4")
    p.locator("main .hero").wait_for()
    p.evaluate("s.n=3; render()")
    for kind in ("square","carousel","video"):
        p.locator('[data-do="pick:'+kind+'"]').click()
        imgs=p.locator('dialog .cover img[src^="/reference/c0aee1"]')
        assert imgs.count()==2
        for i in range(2):
            img=imgs.nth(i)
            img.evaluate("img=>img.decode()")
            rect=img.bounding_box()
            print(kind,img.get_attribute('src'),rect['width'],rect['height'])
            assert abs(rect['width']-rect['height'])<=1
        if kind=="video":
            p.locator('[data-do="style:c0aee1000002"]').click()
        else:
            p.locator('[data-do="close"]').click()
        p.locator("dialog").wait_for(state="hidden")
    p.locator("main .cols").screenshot(path="check/cover-cards.jpg",quality=94)
    assert not errors, errors
    p.set_viewport_size(dict(width=820,height=820))
    p.set_content('<style>body{margin:0;background:#151515;display:grid;grid-template-columns:1fr 1fr;gap:8px}img{width:406px}</style>'+''.join(
        f'<img src="http://127.0.0.1:8862/reference/c0aee100000{i}.jpg">' for i in [4,3,1,2]))
    p.evaluate("Promise.all([...document.images].map(img=>img.decode()))")
    p.screenshot(path="library/originals/shopee-v2/preview.jpg",quality=96)
