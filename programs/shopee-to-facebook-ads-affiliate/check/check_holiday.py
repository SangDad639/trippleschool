from install_holiday import entries,lib,out,gen
import browser,media,sys,json,tempfile,shutil
from pathlib import Path

live='live' in sys.argv
with browser.session() as p:
    p.set_viewport_size(dict(width=1200,height=900))
    p.route("**/connections", lambda r: r.fulfill(json={}))
    p.route("**/action", lambda r: r.fulfill(json={"ok": True}))
    if not live:
        styles=[json.loads(f.read_text(encoding='utf8')) for f in out.glob('*.json')]
        p.route("**/jobs",lambda r:r.fulfill(json=dict(items=[],styles=styles,daily={},captions=[])))
        p.route("**/reference/*",lambda r:r.fulfill(path=out/r.request.url.split('/')[-1]))
    errors=[]
    p.on("pageerror",lambda e: errors.append(str(e)))
    p.add_init_script("localStorage.setItem('affiliate.wizard2', JSON.stringify({mode:'codex',motion:true,formats:['square','carousel','video']}))")
    p.goto('http://127.0.0.1:8862/?v=4')
    p.locator("main .hero").wait_for()
    p.evaluate("s.n=3;s.keys=Array(10).fill('test');render()")
    assert p.evaluate("numAds()")==20 and not p.locator('[data-do*=":video"]').count()
    assert p.locator('.locked-video').is_visible()
    p.locator('main').screenshot(path='check/holiday-cards.jpg',quality=93)
    for width in [1200,390]:
        p.set_viewport_size(dict(width=width,height=965))
        for kind in ('square','carousel'):
            p.locator('[data-do="pick:'+kind+'"]').click()
            tiles=p.locator('dialog .tile')
            if live: assert tiles.count()==10
            p.evaluate("Promise.all([...document.querySelectorAll('dialog img')].map(img=>img.decode()))")
            picker = p.locator('dialog:has(#popup)')
            print(kind,width,tiles.count(),picker.evaluate("d=>[d.clientWidth,d.scrollWidth,d.clientHeight,d.scrollHeight]"),flush=True)
            assert picker.evaluate("d=>d.scrollWidth<=d.clientWidth+1")
            if width==1200:
                picker.screenshot(path='check/holiday-'+kind+'.jpg',quality=95)
            tiles.last.click()
            picker.locator(".picker-actions .hot").click()
            picker.wait_for(state='hidden')
    assert not errors,errors
    p.locator('[data-do="toggle:square"]').click()
    assert p.evaluate('numAds()')==10
    p.locator('[data-do="toggle:carousel"]').click()
    assert p.evaluate('numAds()')==10

with tempfile.TemporaryDirectory() as tmp:
    target=Path(tmp)
    for i in range(5):
        shutil.copyfile(lib/'originals'/'holiday-photos'/(entries[i][0][0]+'.png'),target/f'raw{i}.png')
    product=dict(frames=list(range(5)),theme=dict(square=dict(design='candy'),carousel=dict(design='ice')),
        ads=[dict(kind=k,headline='เปิดลิสต์โปรของขวัญ',cta='รีบเก็บเข้าตะกร้า') for k in ('square','carousel')])
    media.render(target,product)
    assert {f.name for f in target.glob('*.jpg')}=={'square.jpg','1.jpg','2.jpg','3.jpg','4.jpg'}
    assert not list(target.glob('*.mp4'))
    for f in target.glob('*.jpg'):
        with gen.Image.open(f) as im:
            assert im.size==(1080,1080)
    print('Verified production photo renderer and video lock')
