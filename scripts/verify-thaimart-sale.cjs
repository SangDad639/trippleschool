const assert = require('node:assert/strict');
const { chromium } = require('playwright');

(async () => {
  const { preview } = await import('vite');
  const web = await preview({ preview: { host:'127.0.0.1', port: 0 } });
  const base = 'http://127.0.0.1:'+web.httpServer.address().port;
  const browser = await chromium.launch({ channel:'chrome', headless:true });
  try {
    for (const mode of ['guest', 'missing', 'buyer', 'pending', 'rejected', 'owned', 'annual']) {
      const mobile = ['guest','buyer','annual'].includes(mode);
      const page = await browser.newPage({viewport:{width:mobile?390:1280,height:850}});
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      page.setDefaultTimeout(7000);
      if (mode !== 'guest') await page.addInitScript(()=>localStorage.setItem('auth_token','local-test'));
      let downloads=0;
      const paid = ['owned','annual'].includes(mode);
      await page.route('**/*',async route=>{
        const u=new URL(route.request().url());
        if(u.origin!==base)return route.abort();
        if(!u.pathname.startsWith('/api/'))return route.continue();
        let json={};
        if (u.pathname==='/api/auth/me') json={id:42,email:'buyer@example.com',isApproved:true,isYearlyMember:mode==='annual'};
        if(u.pathname.endsWith('/affiliate-link-post/product')) json={slug:'affiliate-link-post',courseId:75,name:'Thaimart Affiliate Auto',price:2000,discountPrice:990,owned:paid,isFree:false,autoApprove:true,downloadReady:mode!=='missing',enrollment:['pending','rejected'].includes(mode)?{status:mode}:null};
        if(u.pathname.endsWith('/affiliate-link-post/download')){downloads++;json={url:base+'/mock-download'};}
        if(u.pathname.endsWith('/subscription/plans'))json={plans:[]};
        if(u.pathname==='/api/courses')json=[];
        if(u.pathname.includes('/enrollments/') && route.request().method()==='POST') errors.push('unexpected enrollment');
        return route.fulfill({json});
      });
      await page.goto(base+'/programs/affiliate-link-post#pricing');
      const area=page.locator('#pricing');
      if(mode==='missing'){
        await area.getByText(/ยังไม่พร้อมเปิดขาย/).waitFor();
        assert.equal(await area.locator('button,a').count(),0);
      } else {
        await area.getByText(/1,059.30/).waitFor();
        assert.match(await area.innerText(),/2,000/);
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
        if(paid){
          await area.getByRole('button',{name:'ดาวน์โหลดสำหรับ Windows'}).click();
          await page.waitForURL('**/mock-download');
        }else if(['pending','rejected'].includes(mode)){
          await area.getByRole('button',{name:'ส่งสลิปใหม่'}).waitFor();
        }else{
          await area.getByRole('button',{name:'ซื้อขาด 990 บาท'}).click();
          if(mode==='guest') await page.waitForURL('**/login?redirect=**');
          else {
            const dialog=page.getByRole('dialog');
            await dialog.getByText(/ปลดล็อก Thaimart Affiliate Auto/).waitFor();
            assert.match(await dialog.innerText(),/1,059.30/);
          }
        }
      }
      assert.equal(downloads,paid?1:0);
      assert.deepEqual(errors,[]);
      console.log('PASS',mode);
      await page.close();
    }
  }finally{await browser.close();web.httpServer.close(); }
})().catch(e=>{console.error(e);process.exit(1)});
